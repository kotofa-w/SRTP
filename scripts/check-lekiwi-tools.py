"""Local-only simulated tool acceptance: controls → demonstration → replay → LeRobot → BC."""
import argparse
import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path
import sys

os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('HF_DATASETS_OFFLINE', '1')
os.environ.setdefault('RERUN_ANALYTICS_ENABLED', 'false')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))

import torch

from srtp_lekiwi.data import collect_scripted, export_lerobot
from srtp_lekiwi.evaluation import evaluate
from srtp_lekiwi.learning import train
from srtp_lekiwi.review_view import export_replay
from srtp_lekiwi.rollout import rollout_checkpoint
from srtp_lekiwi.simulation import control_check
from srtp_lekiwi.tools import resolve_tool, tool_names


def check_one(directory, name, device):
    tool = resolve_tool(name).to_dict()
    control = control_check(directory / 'control', tool=tool)
    demo = collect_scripted(directory / 'demo', tool=tool)
    source = Path(demo['npz'])
    evaluated = evaluate(source, directory / 'evaluation.json')
    replay = export_replay(source.parent / 'episode-0' / 'trajectory.npz', directory / 'replay')
    replay_bytes = (directory / 'replay' / 'replay.rrd').stat().st_size
    dataset = export_lerobot(source, directory / 'lerobot')
    if not (replay_bytes > 0 and replay['frames'] == evaluated['episodes'][0]['frames']
            and dataset['readback_matches'] and not dataset['uploaded']
            and demo['frames'] == evaluated['frames'] == dataset['frames']
            and demo['episodes'] == evaluated['episode_count'] == dataset['episodes'] == 3):
        raise RuntimeError(f'{name}: record/replay/LeRobot agreement failed')
    fit = train(dataset['roundtrip_npz'], directory / 'bc', device=device, seed=0, steps=200)
    # These three speeds share one fixed start. They cannot supply independent validation.
    if not (fit['train_episodes'] == [0, 1, 2] and not fit['validation_episodes']
            and fit['status'] == 'training-only' and fit['validation_normalized_mse'] is None
            and len(set(fit['initial_groups'].values())) == 1
            and fit['reviewed_sources_verified'] and fit['reload_verified']):
        raise RuntimeError(f'{name}: fixed-start demo must stay together and reload correctly')
    checkpoint = Path(fit['model'])
    digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    wrong = next(candidate for candidate in tool_names() if candidate != name)
    try:
        rollout_checkpoint(checkpoint, directory / 'wrong-tool', tool=wrong)
    except ValueError as exc:
        if 'Checkpoint and requested tool differ' not in str(exc):
            raise
    else:
        raise RuntimeError('An incompatible checkpoint was accepted')
    trial = rollout_checkpoint(checkpoint, directory / 'closed-loop', estimated_alignment=True)
    if not (trial['metadata']['checkpoint_sha256'] == digest and
            all(item['tool'] == tool for item in (
                demo['metadata'], evaluated, replay, dataset, fit, trial['metadata']))):
        raise RuntimeError(f'{name}: dataset or checkpoint identity changed')
    return {
        'tool': tool, 'control': control,
        'scripted': {
            'speeds_m_s': demo['speeds_m_s'], 'frames': demo['frames'],
            'episodes': demo['episodes'], 'minimum_push_m': demo['minimum_push_m'],
            'sampled_progress_m': [e['forward_progress_m'] for e in evaluated['episodes']],
            'source_sha256': evaluated['dataset_sha256'],
        },
        'replay': {'frames': replay['frames'], 'kind': replay['replay_kind'], 'rrd_bytes': replay_bytes},
        'lerobot': {k: dataset[k] for k in ('frames', 'episodes', 'readback_matches', 'uploaded')},
        'bc': {k: fit[k] for k in (
            'device', 'gpu_verified', 'steps', 'width', 'batch_size', 'seed', 'train_frames',
            'validation_frames', 'train_episodes', 'validation_episodes', 'initial_train_normalized_mse',
            'train_normalized_mse', 'validation_normalized_mse', 'reload_max_abs_error')},
        'wrong_tool_rejected': True,
        'closed_loop': {
            'checkpoint_sha256': digest, 'estimated_alignment': True, 'inference': trial['metadata']['device'],
            'sampled_progress_m': trial['planar']['forward_progress_m'],
            'sampled_max_lateral_m': trial['planar']['max_abs_lateral_offset_m'],
            'physics': trial['physics'], 'auto_stop': trial['auto_stop'],
            'frames': trial['frames'], 'physics_steps': trial['physics_steps'],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New local directory')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu', help='BC training only')
    parser.add_argument('--tools', nargs='+', choices=tool_names(), default=('claw', 'plate'),
                        help='Tools to validate; omit for the unchanged R3 two-tool run')
    args = parser.parse_args()
    names = tuple(dict.fromkeys(args.tools))
    torch.set_num_threads(1)
    args.output.mkdir(parents=True, exist_ok=False)
    summary = {
        'scope': 'Fixed TCP-relative initial pose, scripted simulated episodes only. '
                 'Not human data, a generalization study or a hardware test.',
        'versions': {pkg: version(pkg) for pkg in ('mujoco', 'numpy', 'lerobot', 'torch', 'rerun-sdk')},
        'python': sys.version.split()[0],
    }
    for name in names:
        print(f'Checking {name} ...', flush=True)
        summary[name] = check_one(args.output / name, name, args.device)
        print(name, summary[name]['closed_loop']['auto_stop'], flush=True)
    path = args.output / 'summary.json'
    path.write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(path)
    if not all(summary[name]['closed_loop']['auto_stop']['task_passed'] for name in names):
        raise SystemExit('Closed-loop task threshold missed. Inspect summary.json.')


if __name__ == '__main__':
    main()
