"""Read this project's portable behavior-cloning checkpoints without executing code."""
import hashlib
import os
import pickle
from pathlib import Path
from zipfile import BadZipFile, ZipFile


# The default 64-wide policy is about 28 KiB. These are import limits, not
# constraints on training; the two limits also bound compressed input size.
MAX_MODEL_BYTES = 64 * 1024 * 1024
MAX_WIDTH = 2048


def inspect_model(path):
    """Return JSON-safe identity for a loadable SRTP BC state_dict."""
    import torch

    from .learning import ACTION_NAMES, FEATURES, STATE_NAMES, make_model, normalize_state
    from .tools import resolve_tool

    path = Path(path)
    if path.suffix.lower() != '.pt' or not path.is_file() or path.is_symlink():
        raise ValueError('请选择本项目保存的 .pt 行为克隆权重文件。')
    with path.open('rb') as stream:
        if not 0 < os.fstat(stream.fileno()).st_size <= MAX_MODEL_BYTES:
            raise ValueError('导入模型必须非空，且不超过 64 MiB。')
        try:
            # torch.save uses this container for both the current and older
            # SRTP schemas. Do not dispatch scripted modules or extract files.
            with ZipFile(stream) as archive:
                members = archive.infolist()
                names = {item.filename for item in members}
                roots = {item.filename.partition('/')[0] for item in members}
                if len(roots) != 1 or len(names) != len(members):
                    raise ValueError('不是本项目支持的权重文件。')
                root = roots.pop()
                if (f'{root}/data.pkl' not in names or f'{root}/version' not in names
                        or f'{root}/constants.pkl' in names
                        or sum(item.file_size for item in members) > MAX_MODEL_BYTES):
                    raise ValueError('不支持的模型容器或解压后的权重超过 64 MiB。')
            stream.seek(0)
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            stream.seek(0)
            checkpoint = torch.load(stream, map_location='cpu', weights_only=True)
        except (BadZipFile, EOFError, pickle.UnpicklingError, RuntimeError, TypeError) as exc:
            raise ValueError('无法以仅权重模式读取模型，请选择本项目保存的 BC 权重。') from exc

    if (not isinstance(checkpoint, dict) or checkpoint.get('state_names') != STATE_NAMES
            or checkpoint.get('action_names') != ACTION_NAMES):
        raise ValueError('模型的状态或动作字段不符合本项目的行为克隆格式。')
    width = checkpoint.get('width')
    features = checkpoint.get('features', 'raw')
    if type(width) is not int or not 1 <= width <= MAX_WIDTH or features not in ('raw', FEATURES):
        raise ValueError('模型宽度或输入特征版本不受支持。')
    if 'tool' in checkpoint and checkpoint['tool'] is None:
        raise ValueError('模型的末端工具信息缺失。')
    tool = resolve_tool(checkpoint.get('tool')).to_dict()

    def require_tensor(value, shape, name):
        if (not isinstance(value, torch.Tensor) or value.layout != torch.strided
                or value.dtype != torch.float32 or value.shape != shape
                or not torch.isfinite(value).all().item()):
            raise ValueError(f'无效的模型参数：{name}')

    for key, size in (('state_mean', 15), ('state_std', 15),
                      ('action_mean', 9), ('action_std', 9)):
        values = checkpoint.get(key)
        require_tensor(values, (size,), key)
        if key.endswith('_std') and not (values > 0).all().item():
            raise ValueError(f'模型标准化尺度必须大于零：{key}')

    model = make_model(width).eval()
    expected = model.state_dict()
    saved = checkpoint.get('state_dict')
    if not isinstance(saved, dict) or saved.keys() != expected.keys():
        raise ValueError('模型层结构与本项目的行为克隆网络不一致。')
    for key, expected_value in expected.items():
        require_tensor(saved[key], expected_value.shape, key)
    model.load_state_dict(saved)
    with torch.inference_mode():
        result = model(normalize_state(torch.zeros(15), checkpoint))
        action = result * checkpoint['action_std'] + checkpoint['action_mean']
        if not torch.isfinite(action).all().item():
            raise ValueError('模型不能生成有限的仿真动作。')
    return {'tool': tool, 'sha256': digest, 'width': width, 'features': features}
