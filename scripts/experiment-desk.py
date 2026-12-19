"""Local Windows experiment desk for the existing LeKiwi WSL commands."""

import argparse
import json
import math
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
import uuid
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from shutil import copyfileobj, rmtree
from urllib.error import URLError
from urllib.parse import parse_qs
from urllib.request import ProxyHandler, build_opener

from experiment_desk_live import ASSETS, VIEWER_FILES, LiveWorker, ensure_viewer
from experiment_desk_review import ReviewDesk, record_tool
from desktop_tool_context import encode_tool_spec, resolve_tool


SCRIPTS = Path(__file__).resolve().parent
DISTRO = os.environ.get("SRTP_WSL_DISTRO") or "Ubuntu-24.04"
HOST = "127.0.0.1"
PORT = 48766
IDENTITY = str(SCRIPTS)
DESK_VERSION = 28
STATE_CACHE_TTL = 10
DEFAULTS = dict(target_distance=0.05, lateral_tolerance=0.02, seed=0,
                trial_seconds=30)
OUTPUT_LABELS = {
    "evaluation": "评价报告", "model": "BC 模型", "training": "训练报告",
    "dataset_dir": "LeRobot 数据集目录", "dataset": "数据集导出报告",
    "dataset_info": "数据集信息", "trajectory": "采集轨迹",
    "roundtrip": "导出回读轨迹",
    "trial_log": "试采报告", "evaluate_log": "评价日志",
    "export_log": "导出日志", "train_log": "训练日志",
    "replay": "状态回看", "replay_log": "回看日志", "batch_report": "回合选集与来源",
    "import_report": "导入来源", "source_record": "原实验记录（只读副本）", "rollout": "闭环验证报告",
    "rollout_trajectory": "闭环轨迹", "rollout_log": "闭环日志",
}
RECORD_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}")


def load_json(path):
    """Read an experiment JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def parameters(request):
    """Validate editable values before they reach a CLI."""
    result = {key: request.get(key, default) for key, default in DEFAULTS.items()}
    for key in ("target_distance", "lateral_tolerance"):
        value = result[key]
        if type(value) not in (int, float) or not 0 <= value < math.inf:
            raise ValueError("评价距离必须是有限的非负数。")
    if result["target_distance"] == 0:
        raise ValueError("目标距离必须大于零。")
    if type(result["seed"]) is not int or not 0 <= result["seed"] < 2**32:
        raise ValueError("训练种子须为 0 到 4294967295 的整数。")
    seconds = result["trial_seconds"]
    if type(seconds) is not int or not 1 <= seconds <= 600:
        raise ValueError("试采时长须为 1 到 600 秒的整数。")
    return result


class Desk:
    """Keep experiment manifests with their existing WSL artifacts."""

    def __init__(self, *, worker_factory=None):
        self.worker_factory = worker_factory
        self.wsl = ["wsl.exe", "-d", DISTRO, "--exec"]
        self.run_script = self.wsl_value(
            "wslpath", "-a", (SCRIPTS / "run-lekiwi.sh").as_posix()
        )
        self.linux_runs = PurePosixPath(self.wsl_value(
            "bash", "-c", 'printf "%s" "${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}/runs"'
        ))
        self.runs = Path(rf"\\wsl.localhost\{DISTRO}").joinpath(
            *self.linux_runs.parts[1:]
        )
        if not self.linux_runs.is_absolute() or not self.runs.is_dir():
            raise RuntimeError("找不到 WSL 运行目录。请用同一个发行版和用户执行 bash scripts/setup-lekiwi.sh，详见 docs/INSTALL.md。")
        self.root = self.runs / "experiment-desk"
        self.root.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self._directory_scan_lock = threading.Lock()
        self._directory_version = 0
        self._directory_snapshot = None
        self._capture_index = {}
        self.active = None
        self.last_closed_live = {}
        self.closing = False
        self.live = None
        self.live_mode = "grasp"
        self.manual_route_id = None
        self.live_capture = None
        self.live_opening = False
        self.live_lock = threading.Lock()
        self.review = ReviewDesk(self, load_json)

    def wsl_value(self, *args):
        """Read a path from WSL without starting a console."""
        return subprocess.check_output(
            [*self.wsl, *args], encoding="utf-8", timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).strip()

    def linux_path(self, path):
        """Convert a local file under the WSL runs directory to a CLI path."""
        return str(self.linux_runs / path.relative_to(self.runs).as_posix())

    def trajectories(self, manifests=None):
        """Find finalized input trajectories with their provenance sidecars."""
        patterns = ("*/demonstrations.npz", "*/trajectory.npz",
                    "human-trials/*/trajectory.npz", "*/episode-*/trajectory.npz",
                    "experiment-desk/*/trial-*/trajectory.npz",
                    "experiment-desk/*/imported/trajectory.npz")
        paths = sorted({path for pattern in patterns for path in self.runs.glob(pattern)})
        for path in paths:
            if not path.is_file() or not path.with_suffix(".json").is_file():
                continue
            try:
                metadata = load_json(path.with_suffix(".json"))
            except (OSError, ValueError):
                continue
            source = metadata.get("source", "unspecified")
            scene = metadata.get("metadata", {}).get("scene")
            relative_path = path.relative_to(self.runs).as_posix()
            label = path.parent.relative_to(self.runs).as_posix()
            if path.parent.parent.parent == self.root:
                try:
                    manifest = self.manifest(path.parent.parent.name)
                    record = manifests.get(manifest) if manifests is not None else None
                    if record is None:
                        record = load_json(manifest)
                    if record.get("trajectory") == relative_path:
                        label = record["label"]
                except (OSError, ValueError):
                    pass
            yield {
                "id": relative_path,
                "label": label,
                "source": source,
                "scene": scene or ("push" if source == "scripted" and path.parent.name != "imported" else None),
                "frames": metadata.get("frames"),
                "episodes": metadata.get("episodes", 1),
                "parameters": metadata.get("metadata", {}),
                "speeds_m_s": metadata.get("speeds_m_s"),
            }

    def import_source(self, path):
        path = Path(path)
        if not path.is_absolute() or not path.exists():
            raise ValueError("请选择本机已有的文件或目录。")
        shares = (rf"\\wsl.localhost\{DISTRO}", rf"\\wsl$\{DISTRO}")
        if path.drive.casefold() in {share.casefold() for share in shares}:
            return str(PurePosixPath("/", *path.parts[1:]))
        if os.name != "nt":
            return str(path)
        if not re.fullmatch(r"[A-Za-z]:", path.drive):
            raise ValueError("请从 Windows 本地磁盘或当前 WSL 发行版选择材料。")
        return self.wsl_value("wslpath", "-a", path.as_posix())

    def import_artifact(self, path, kind):
        """Validate and copy a desktop-picked SRTP artifact; do not alter the source."""
        if kind not in ("trajectory", "dataset", "model", "record"):
            raise ValueError("未知导入类型。")
        now = datetime.now().astimezone()
        key = now.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
        parent = self.manifest(key).parent
        with self.lock:
            if self.active or self.closing or self.live_active():
                raise RuntimeError("实验台正忙；请结束当前操作后再导入。")
            self.active = key
        try:
            source = self.import_source(path)
            with tempfile.TemporaryDirectory(prefix=".import-", dir=self.root) as temporary:
                staged = Path(temporary) / "imported"
                staged.mkdir()
                proc = subprocess.run(
                    [*self.wsl, "env", "HF_HUB_OFFLINE=1", "HF_DATASETS_OFFLINE=1",
                     "HF_HUB_DISABLE_TELEMETRY=1", "bash", self.run_script, "import-assets",
                     "--kind", kind, "--source", source, "--output", self.linux_path(staged)],
                    capture_output=True, encoding="utf-8", errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if proc.returncode:
                    lines = proc.stderr.strip().splitlines()
                    detail = lines[-1] if lines else f"导入处理退出码为 {proc.returncode}"
                    raise ValueError(detail[:1000])
                info = load_json(staged / "import.json")
                relative = "imported/trajectory.npz" if info.get("trajectory") else None
                record = {
                    "id": key, "created_at": now.isoformat(timespec="seconds"),
                    "label": "导入 · " + info["label"], "source": info.get("source", "imported"),
                    "scene": info.get("scene"), "tool": info["tool"],
                    "trajectory": (parent / relative).relative_to(self.runs).as_posix() if relative else None,
                    "trajectory_metadata": load_json(staged / "trajectory.json") if relative else None,
                    "imported": {"kind": kind, "filename": info["filename"]},
                    "params": parameters(info.get("params", {})), "status": "completed", "stage": None,
                    "last_action": "import", "error": None, "results": {},
                    "files": {"import_report": "imported/import.json"},
                }
                if relative:
                    record["files"]["trajectory"] = relative
                if info.get("model"):
                    record["files"]["model"] = "imported/model.pt"
                if info.get("source_manifest"):
                    record["files"]["source_record"] = "imported/source-record.json"
                parent.mkdir()
                try:
                    staged.rename(parent / "imported")
                    self.save(record)
                except OSError:
                    rmtree(parent, ignore_errors=True)
                    raise
            return key
        finally:
            with self.lock:
                self.active = None

    def artifact_path(self, record_id, product):
        """Resolve an existing product of one managed record, never a source path."""
        manifest = self.manifest(record_id)
        name = load_json(manifest).get("files", {}).get(product)
        if not isinstance(name, str) or not name or "\\" in name or ":" in name:
            raise ValueError("该记录没有可用产物。")
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("产物路径不在实验记录中。")
        path = manifest.parent.joinpath(*relative.parts)
        if not path.is_file() or not path.resolve().is_relative_to(manifest.parent.resolve()):
            raise ValueError("该记录的产物文件不存在。")
        return path

    def manifest(self, record_id):
        """Locate a desk record using only IDs generated by the desk."""
        if not isinstance(record_id, str) or not RECORD_ID.fullmatch(record_id):
            raise ValueError("实验记录不存在。")
        return self.root / record_id / "record.json"

    def save(self, record):
        """Replace the manifest atomically when job status changes."""
        path = self.manifest(record["id"])
        temporary = path.with_suffix(".tmp")
        with self.lock:
            temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
            temporary.replace(path)
            self._directory_version += 1
            self._directory_snapshot = None
            self._capture_index.pop(path, None)
            if record.get("review_export") or record.get("live_session_id"):
                self.review.cached = None

    def open_folder(self, record_id):
        """Open only an existing generated record's Windows-accessible folder."""
        with self.lock:
            path = self.manifest(record_id)
            if not path.is_file():
                raise FileNotFoundError("实验记录不存在。")
            os.startfile(str(path.parent))

    def mark_capture(self, record, when):
        """Persist a readable minute label, disambiguated within that minute."""
        minute = when.strftime("%Y%m%d-%H%M")
        sequence = self._next_capture_sequence(record["id"], minute)
        source_label = {"gamepad": "手柄采集", "keyboard-gamepad": "键盘＋手柄采集"}
        label = source_label.get(record.get("source"), "键盘采集") + when.strftime(" %Y-%m-%d %H:%M")
        if sequence > 1:
            label += f" · {sequence:02d}"
        record.update(label=label, capture_stamp=minute, capture_sequence=sequence)

    def _next_capture_sequence(self, record_id, minute):
        manifest_name = os.path.normcase("record.json")
        while True:
            with self.lock:
                cached = self._capture_index.copy()
                version = self._directory_version

            index = {}
            with os.scandir(self.root) as folders:
                for folder in folders:
                    if (folder.name == record_id or not RECORD_ID.fullmatch(folder.name)
                            or not folder.is_dir()):
                        continue
                    try:
                        entries = os.scandir(folder.path)
                    except FileNotFoundError:
                        continue
                    with entries:
                        for entry in entries:
                            if os.path.normcase(entry.name) != manifest_name:
                                continue
                            path = Path(entry.path)
                            stat = entry.stat()
                            fingerprint = (stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns,
                                           getattr(stat, "st_birthtime_ns", None))
                            mark = cached.get(path)
                            if mark is None or mark[0] != fingerprint:
                                record = load_json(path)
                                mark = fingerprint, record.get("capture_stamp"), record.get("capture_sequence", 1)
                            index[path] = mark

            with self.lock:
                if version == self._directory_version:
                    self._capture_index = index
                    break

        return 1 + max((sequence for _, stamp, sequence in index.values() if stamp == minute), default=0)

    def artifacts(self, record):
        """Expose paths and download links only for named job products."""
        for key, label in OUTPUT_LABELS.items():
            relative = record["files"].get(key)
            if not relative:
                continue
            path = self.root / record["id"] / relative
            if path.is_file():
                if key == "trajectory" and record.get("review_export"):
                    label = "合并轨迹"
                yield {"label": label, "path": self.linux_path(path),
                       "url": f"/api/artifact/{record['id']}/{key}"}
            elif key == "dataset_dir" and path.is_dir():
                yield {"label": label, "path": self.linux_path(path),
                       "url": None}

    def catalog_origin(self, parent, record):
        """Classify an imported manifest from its managed copy, never by filename labels."""
        imported = record.get("imported") or {}
        if imported.get("kind") != "record" or record.get("files", {}).get("source_record") != "imported/source-record.json":
            return None
        path = parent / "imported" / "source-record.json"
        try:
            if (path.is_symlink() or not path.resolve(strict=True).is_relative_to(parent.resolve())
                    or path.stat().st_size > 2 * 1024**2):
                return None
            source = load_json(path)
        except (OSError, ValueError):
            return None
        if not isinstance(source, dict):
            return None
        export = source.get("review_export")
        if isinstance(export, dict) or imported.get("filename") == "batch.json":
            members = (export if isinstance(export, dict) else source).get("records")
            members = [dict(id=item["id"], label=item.get("label") or item["id"]) for item in members[:100]
                       if isinstance(item, dict) and isinstance(item.get("id"), str)] if isinstance(members, list) else []
            return dict(kind="selection", records=members)
        if isinstance(source.get("id"), str) and RECORD_ID.fullmatch(source["id"]):
            session = source.get("live_session_id")
            session = session if isinstance(session, str) and session else None
            stamp = source.get("saved_at")
            if session or isinstance(stamp, str):
                day = stamp[:10] if isinstance(stamp, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp[:10]) else None
                return dict(kind="capture", session=session, date=day)
            return dict(kind="experiment")
        return None

    def state(self):
        """List finished trajectories and newest-first experiment records."""
        with self._directory_scan_lock:
            while True:
                with self.lock:
                    snapshot = self._directory_snapshot
                    if snapshot is not None and time.monotonic() < snapshot[0]:
                        _, records, trajectories = snapshot
                        live_capture = self.live_capture
                        active = self.active
                        busy = active is not None or self.live_active()
                        break
                    version = self._directory_version

                records = {}
                for path in sorted(self.root.glob("*/record.json"), reverse=True):
                    if not RECORD_ID.fullmatch(path.parent.name):
                        continue
                    record = load_json(path)
                    record["artifacts"] = list(self.artifacts(record))
                    if origin := self.catalog_origin(path.parent, record):
                        record["catalog_origin"] = origin
                    records[path] = record
                trajectories = list(self.trajectories(records))
                records = list(records.values())
                with self.lock:
                    # A manifest saved during the scan invalidates its results.
                    if version == self._directory_version:
                        self._directory_snapshot = time.monotonic() + STATE_CACHE_TTL, records, trajectories

        active_capture = live_capture and live_capture[0]["id"]
        current_records = []
        for record in records:
            if record["status"] == "running":
                if record["id"] == active:
                    # A step can create its run log after saving its manifest.
                    record = dict(record, artifacts=list(self.artifacts(record)))
                elif record["id"] != active_capture:
                    record = dict(record, status="interrupted", error="上次运行中断，可继续。")
            current_records.append(record)
        return {"busy": busy, "error": None, "trajectories": trajectories, "records": current_records}

    def apply_scene_configuration(self, mode, tool=None):
        """Stage native settings atomically, only before creating a new simulation."""
        if mode not in ("push", "grasp"):
            raise ValueError("请选择推物或夹持场景。")
        candidate = resolve_tool(tool) if tool is not None else None
        if mode == "grasp" and candidate is not None and candidate != resolve_tool("claw"):
            raise ValueError("夹持场景继续使用原装夹爪。")
        with self.live_lock, self.lock:
            if self.live is not None or self.live_opening or self.live_capture or self.active or self.closing:
                raise RuntimeError("请先保存录制、关闭仿真并等任务结束，再更改场景与末端。")
            previous = resolve_tool(getattr(self, "push_tool", "claw"))
            push = candidate if mode == "push" and candidate is not None else previous
            effective = push if mode == "push" else resolve_tool("claw")
            self.push_tool = push.to_dict()
            self.live_mode = mode
            return {"mode": mode, "tool": effective.to_dict(), "push_tool": push.to_dict()}

    def apply_manual_route(self, value, session_id=None, *, start_id=None):
        """Native presentation setting. Never restart or interrupt an existing capture."""
        from srtp_lekiwi.manual_routes import route_key
        key = route_key(value)
        with self.live_lock:
            worker = self.live
            if (self.worker_factory is None or self.live_mode != 'push' or self.live_opening
                    or self.active or self.closing or self.live_capture):
                raise RuntimeError('请先完成采集，并在推物场景中设置路线。')
            if session_id != (worker.id if worker else None):
                raise RuntimeError('仿真实例已变化，请重试。')
            if worker:
                state = worker.snapshot()['state']
                if worker.exited or state.get('phase') != 'ready' or state.get('controller'):
                    raise RuntimeError('请先结束采集并释放控制。')
                worker.call('select_manual_route', route_id=key, start_id=start_id)
            self.manual_route_id = key
            return key

    def apply_push_configuration(self, tool):
        return self.apply_scene_configuration("push", tool)["push_tool"]

    def live_active(self):
        """Prevent another CLI task from modifying the shared runtime during capture."""
        return self.live_opening or bool(self.live and not self.live.exited)

    def live_state(self):
        """Expose the currently active WSL session and its latest capture."""
        worker = self.live
        session = worker.snapshot() if worker else None
        if session:
            session["capture_pending"] = self.live_capture is not None
        return {"session": session, "scene_mode": self.live_mode,
                "gamepad_supported": True, "camera_supported": True,
                **(self.last_closed_live if not worker else {})}

    def live_action(self, request):
        """Connect browser transport commands to the current session."""
        action = request.get("action")
        if action in ("acquire", "heartbeat", "input", "release"):
            worker = self.live
            if not worker:
                raise RuntimeError("请先打开仿真。")
            if request.get("session_id", worker.id) != worker.id:
                raise ValueError("仿真实例已变化，请刷新后重试。")
            arguments = {"owner": request.get("owner")}
            if action == "input":
                arguments.update(seq=request.get("seq"), keys=request.get("keys"),
                                 expires_at_ms=request.get("expires_at_ms"), gamepad=request.get("gamepad"),
                                 camera=request.get("camera"), drag=request.get("drag"))
            worker.call(action, **arguments)
            return self.live_state()
        with self.live_lock:
            if action == "open":
                self.open_live()
                return self.live_state()
            if action == "set_scene":
                self.set_live_scene(request)
                return self.live_state()
            worker = self.live
            if not worker:
                raise RuntimeError("请先打开仿真。")
            if request.get("session_id", worker.id) != worker.id:
                raise ValueError("仿真实例已变化，请刷新后重试。")
            start_id = request.get("start_id")
            if start_id is not None and (not isinstance(start_id, str)
                                         or start_id not in getattr(worker, "starts", ())):
                raise ValueError("请选择当前场景的录制起点。")
            if action in ("save_start", "rename_start") and hasattr(worker, "starts"):
                if self.live_capture:
                    raise RuntimeError("请先完成当前回合的保存。")
                label = request.get("name", "")
                key = worker.call(action, name=label, start_id=start_id)["start_id"]
                if action == "save_start":
                    worker.starts.insert(0, key)
                worker.start_names[key] = label.strip()
                return dict(self.live_state(), start_id=key)
            if action == "reset":
                if self.live_capture:
                    raise RuntimeError("请先完成当前回合的保存。")
                worker.call(action, **({"start_id": start_id} if start_id else {}))
            elif action == "start_recording":
                self.start_live_capture(worker, parameters(request))
            elif action in ("start_and_control", "record_next"):
                if self.live_capture:
                    raise RuntimeError("请先完成当前回合的保存。")
                owner = request.get("owner")
                if worker.snapshot()["state"].get("controller") not in (None, owner):
                    raise RuntimeError("另一个页面正在控制仿真。")
                if action == "record_next":
                    previous = request.get("previous_record")
                    if not previous or previous != worker.record_id:
                        raise ValueError("上一段记录已变化，请刷新后重试。")
                    if request.get("exclude") is True:
                        self.review.action(dict(action="mark", record_id=previous, review="exclude"))
                self.start_live_capture(worker, DEFAULTS.copy(),
                                        reset=action == "record_next" or start_id is not None,
                                        owner=owner, take_control=True,
                                        **({"start_id": start_id} if start_id else {}))
            elif action in ("pause_recording", "resume_recording"):
                worker.call(action, owner=request.get("owner"))
            elif action == "stop_recording":
                if not self.live_capture:
                    raise RuntimeError("当前没有正在录制的回合。")
                self.save_live_capture(worker)
            elif action == "close":
                if request.get("require_saved") and self.live_capture:
                    raise RuntimeError("请先完成当前回合的保存。")
                return self.close_live()
            else:
                raise ValueError("未知的仿真操作。")
            return self.live_state()

    def set_live_scene(self, request):
        """Select the next scene or rebuild an idle scene with a new cube."""
        mode = request.get("mode")
        if mode not in ("push", "grasp"):
            raise ValueError("请选择推物或夹持场景。")
        worker = self.live
        if request.get("session_id") != (worker.id if worker else None):
            raise ValueError("仿真实例已变化，请刷新后重试。")
        if mode == self.live_mode:
            return
        if not worker:
            self.live_mode = mode
            return
        state = worker.snapshot()["state"]
        if self.live_capture or state.get("phase") not in ("ready", "closed"):
            raise RuntimeError("请先结束并保存当前回合。")
        if state.get("controller") not in (None, request.get("owner")):
            raise RuntimeError("另一个页面正在控制仿真。")
        with self.lock:
            if self.active or self.closing:
                raise RuntimeError("请等当前实验任务完成再切换仿真。")
            self.live_opening = True
        try:
            self.close_live()
            self.live_mode = mode
            self.open_live()
        finally:
            self.live_opening = False

    def open_live(self):
        """Start one persistent WSL session without opening its own window."""
        if self.live and not self.live.exited:
            return
        if self.live:
            self.close_live()
        with self.lock:
            if self.active or self.closing:
                raise RuntimeError("请等当前实验任务完成再打开仿真。")
            self.live_opening = True
        try:
            if self.worker_factory is None:
                ensure_viewer()
            directory = self.root / f"live-{uuid.uuid4().hex[:12]}"
            directory.mkdir()
            factory = self.worker_factory or LiveWorker
            worker = factory(self.wsl, self.run_script, directory,
                             self.linux_path(directory), mode=self.live_mode)
            try:
                if self.worker_factory is not None and self.live_mode == 'push' and getattr(self, "manual_route_id", None):
                    worker.call('select_manual_route', route_id=self.manual_route_id)
            except Exception:
                worker.finish()
                raise
            self.live = worker
        finally:
            self.live_opening = False

    def start_live_capture(self, worker, params, **options):
        """Allocate a new record and its own output before the worker records."""
        if self.live_capture:
            raise RuntimeError("请先结束并保存当前回合。")
        now = datetime.now().astimezone()
        record_id = now.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
        self.manifest(record_id).parent.mkdir()
        record = {
            "id": record_id, "created_at": now.isoformat(timespec="seconds"),
            "label": "键盘采集（未保存）", "source": "keyboard", "scene": self.live_mode,
            "trajectory": None, "trajectory_metadata": None, "params": params,
            "status": "running", "stage": "trial", "last_action": "trial",
            "live_session_id": worker.id, "results": {}, "files": {}, "error": None,
        }
        parent, output = self.attempt(record, "trial")
        record["pending_capture"] = output.relative_to(parent).as_posix()
        self.live_capture = record, output
        self.save(record)
        try:
            worker.call("start_recording", output=self.linux_path(output), **options)
        except (OSError, RuntimeError) as exc:
            record.update(status="failed", error=str(exc))
            self.save(record)
            self.live_capture = None
            raise

    def save_live_capture(self, worker):
        """Finish the worker save before publishing the receipt, allowing a retry."""
        if worker.snapshot()["state"].get("phase") != "ready":
            worker.call("stop_recording")
        self.finish_live_capture(worker)

    def finish_live_capture(self, worker):
        """Register the completed WSL files using the established naming rule."""
        record, output = self.live_capture
        if not record["trajectory"]:
            output = self.register_trajectory(record, output)
            if not record["trajectory"]:
                raise RuntimeError("本回合没有完整的轨迹与来源文件。")
        capture = worker.snapshot()["state"].get("capture") or {}
        record.update(status="completed", stage=None, error=None,
                      duration_seconds=capture.get("seconds"))
        record.pop("pending_capture", None)
        self.save(record)
        worker.record_id = record["id"]
        receipt = {key: record[key] for key in ("id", "label", "saved_at")}
        metadata = record["trajectory_metadata"]
        receipt.update(frames=metadata.get("frames"), seconds=capture.get("seconds"),
                       key_events=(metadata.get("metadata") or {}).get("key_event_count"),
                       gamepad_events=(metadata.get("metadata") or {}).get("gamepad_event_count"))
        worker.captures.append(receipt)
        self.live_capture = None

    def close_live(self):
        """Close the worker, retaining a recording saved while closing."""
        worker = self.live
        if not worker:
            return self.live_state()
        if self.live_capture:
            if not worker.exited:
                self.save_live_capture(worker)
            else:
                try:
                    self.finish_live_capture(worker)
                except (OSError, ValueError, RuntimeError) as exc:
                    record, _ = self.live_capture
                    record.update(status="interrupted", error=str(exc))
                    self.save(record)
                    self.live_capture = None
        try:
            if not worker.exited:
                worker.call("close")
        finally:
            worker.finish()
            self.last_closed_live = {
                "capture_session_id": worker.id, "record_id": worker.record_id,
                "captures": list(worker.captures),
            }
            self.live = None
        return self.live_state()

    def start(self, request):
        """Start one experiment operation and return its persistent record ID."""
        action = request.get("action")
        if action not in ("trial", "evaluate", "train", "pipeline", "rollout"):
            raise ValueError("未知操作。")
        with self.lock:
            if self.active or self.closing or self.live_active():
                raise RuntimeError("实验台正忙，请等当前操作结束。")
            if request.get("record_id"):
                record = load_json(self.manifest(request["record_id"]))
                if action == "rollout":
                    if record.get("scene") == "grasp":
                        raise ValueError("闭环验证只支持推物场景。")
                    self.artifact_path(record["id"], "model")
                else:
                    if action == "trial" or not record["trajectory"]:
                        raise ValueError("该记录没有可用轨迹，请重新试采或选择已有轨迹。")
                    if not (self.runs / record["trajectory"]).is_file():
                        raise ValueError("原始轨迹不存在。")
            else:
                if action == "rollout":
                    raise ValueError("请选择已有模型的实验记录。")
                params = parameters(request)
                entry = None
                if action != "trial":
                    entry = next((item for item in self.trajectories()
                                  if item["id"] == request.get("trajectory_id")), None)
                    if not entry:
                        raise ValueError("请选择一条已有轨迹。")
                now = datetime.now().astimezone()
                record_id = now.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
                self.manifest(record_id).parent.mkdir()
                record = {
                    "id": record_id, "created_at": now.isoformat(timespec="seconds"),
                    "label": entry["label"] if entry else "键盘采集（未保存）",
                    "trajectory": entry["id"] if entry else None,
                    "scene": entry["scene"] if entry else "push",
                    "source": entry["source"] if entry else "keyboard",
                    "trajectory_metadata": entry if entry else None,
                    "params": params, "results": {}, "files": {},
                }
            record.update(status="running", last_action=action, stage={"pipeline": "evaluate",
                          "train": "export"}.get(action, action), error=None)
            self.save(record)
            self.active = record["id"]
            threading.Thread(target=self.run, args=(record, action)).start()
            return record["id"]

    def run(self, record, action):
        """Keep successful steps when a later step fails."""
        try:
            if action == "trial":
                self.trial(record)
            elif action == "rollout":
                self.rollout(record)
            else:
                if action in ("evaluate", "pipeline"):
                    self.step(record, "evaluate", "evaluation")
                if action in ("train", "pipeline"):
                    self.step(record, "export", "dataset")
                    self.step(record, "train", "training")
            record.update(status="completed", stage=None)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            record.update(status="failed", error=str(exc))
        finally:
            with self.lock:
                try:
                    self.save(record)
                finally:
                    self.active = None

    def attempt(self, record, stage):
        """Use a new directory for each attempt, even when retrying a stage."""
        record["stage"] = stage
        parent = self.root / record["id"]
        output = parent / f"{stage}-{uuid.uuid4().hex[:8]}"
        output.mkdir()
        return parent, output

    def trial(self, record):
        """Use the existing interactive Windows and WSLg trial entry point."""
        parent, output = self.attempt(record, "trial")
        self.save(record)
        configured = getattr(self, "push_tool", "claw")
        # Separately maintained V28 still runs from regular Windows Python.
        tool = resolve_tool(configured) if not isinstance(configured, str) else None
        command = ["pwsh.exe", "-NoProfile", "-File",
                   str(SCRIPTS / "start-lekiwi-trial.ps1"),
                   "-Distro", DISTRO, "-RunDir", self.linux_path(output),
                   "-Seconds", str(record["params"]["trial_seconds"]),
                   "-Tool", tool.name if tool else configured, "-NoPrompt"]
        if tool and tool != resolve_tool(tool.name):
            command.extend(["-ToolSpec", encode_tool_spec(tool)])
        result = subprocess.run(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
        output = self.register_trajectory(record, output)
        report = output / "trial-result.json"
        report.write_text(json.dumps(dict(
            exit_code=result.returncode, trajectory_saved=bool(record["trajectory"])
        ), indent=2), encoding="utf-8")
        record["files"]["trial_log"] = report.relative_to(parent).as_posix()
        if result.returncode or not record["trajectory"]:
            raise RuntimeError("试采未正常完成，请检查交互终端与已保存的轨迹。")

    def register_trajectory(self, record, output):
        """Mark any saved trial and associate its original data with the record."""
        parent = self.manifest(record["id"]).parent
        trajectory = output / "trajectory.npz"
        if trajectory.is_file() and trajectory.with_suffix(".json").is_file():
            metadata = load_json(trajectory.with_suffix(".json"))
            saved = datetime.fromtimestamp(trajectory.stat().st_mtime).astimezone()
            if record.get("live_session_id"):
                record["source"] = metadata.get("source", record["source"])
            self.mark_capture(record, saved)
            record["saved_at"] = saved.isoformat(timespec="seconds")
            marked_output = parent / f"trial-{record['capture_stamp']}-{record['capture_sequence']:02d}"
            try:
                output = output.rename(marked_output)
            except OSError:
                # The trajectory is already saved; keep it attached if Windows
                # is still holding a handle to the capture directory.
                pass
            trajectory = output / "trajectory.npz"
            record["trajectory"] = trajectory.relative_to(self.runs).as_posix()
            record["files"]["trajectory"] = trajectory.relative_to(parent).as_posix()
            record["trajectory_metadata"] = metadata
        return output

    def rollout(self, record):
        """Run the repository's fixed-start push evaluation on a known checkpoint."""
        checkpoint = self.artifact_path(record["id"], "model")
        expected = record_tool(record, default=None)
        # Untagged standalone legacy weights infer their own identity in the loader.
        tool_args = ["--tool-spec", encode_tool_spec(expected)] if expected is not None else []
        parent, attempt = self.attempt(record, "rollout")
        output = attempt / "result"
        log_path = attempt / "run.log"
        record["files"]["rollout_log"] = log_path.relative_to(parent).as_posix()
        self.save(record)
        params = record["params"]
        with log_path.open("xb") as log:
            command = [*self.wsl, "env", "HF_HUB_OFFLINE=1", "HF_DATASETS_OFFLINE=1",
                       "bash", self.run_script, "rollout", "--record-3d",
                       "--checkpoint", self.linux_path(checkpoint), "--output", self.linux_path(output),
                       "--target-distance", str(params["target_distance"]),
                       "--lateral-tolerance", str(params["lateral_tolerance"]), *tool_args]
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        report, trajectory = output / "rollout.json", output / "trajectory.npz"
        if result.returncode or not report.is_file() or not trajectory.is_file():
            raise RuntimeError("闭环验证未正常完成，请查看运行日志。")
        record["files"].update(rollout=report.relative_to(parent).as_posix(),
                               rollout_trajectory=trajectory.relative_to(parent).as_posix())
        record["results"]["rollout"] = load_json(report)

    def step(self, record, stage, product):
        """Run the project's original CLI and read its durable result."""
        if product in record["results"]:
            parent = self.root / record["id"]
            expected = ("dataset", "roundtrip") if stage == "export" else (
                ("training", "model") if stage == "train" else ("evaluation",)
            )
            if all((parent / record["files"][key]).is_file() for key in expected):
                return
            record["results"].pop(product)
        parent, output = self.attempt(record, stage)
        param = record["params"]
        source = self.runs / record["trajectory"]
        if stage == "evaluate":
            options = ["--target-distance", str(param["target_distance"]),
                       "--lateral-tolerance", str(param["lateral_tolerance"])]
            products = {"evaluation": "evaluation.json"}
        elif stage == "export":
            options = []
            products = {"dataset": "lerobot.json", "dataset_info": "lerobot/meta/info.json",
                        "roundtrip": "lerobot-roundtrip.npz"}
        else:
            source = parent / record["files"]["roundtrip"]
            options = ["--seed", str(param["seed"]), "--device", os.environ.get("SRTP_TRAIN_DEVICE") or "cuda"]
            products = {"training": "bc/training_metrics.json", "model": "bc/bc_model.pt"}
        log_path = output / "run.log"
        record["files"][stage + "_log"] = log_path.relative_to(parent).as_posix()
        self.save(record)
        with log_path.open("xb") as log:
            result = subprocess.run(
                [*self.wsl, "env", "HF_HUB_OFFLINE=1", "HF_DATASETS_OFFLINE=1",
                 "HF_HUB_DISABLE_TELEMETRY=1", "bash", self.run_script,
                 "dataset" if stage == "export" else stage, "--dataset",
                 self.linux_path(source), "--output", self.linux_path(output), *options],
                stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        if result.returncode:
            raise RuntimeError(f"当前步骤退出码为 {result.returncode}，请查看运行日志。")
        for key, name in products.items():
            path = output / name
            if not path.is_file():
                raise RuntimeError(f"步骤结束，但缺少产物 {name}。")
            record["files"][key] = path.relative_to(parent).as_posix()
        if stage == "export":
            record["files"]["dataset_dir"] = (output / "lerobot").relative_to(parent).as_posix()
        record["results"][product] = load_json(output / products[product])
        self.save(record)


class RequestHandler(BaseHTTPRequestHandler):
    """Serve the one local page and its small JSON API."""

    def send_bytes(self, data, content_type, status=HTTPStatus.OK, *, embeddable=False,
                   isolated_preview=False):
        """Send a non-cacheable response."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if not isolated_preview:
            self.send_header("X-Frame-Options", "SAMEORIGIN" if embeddable else "DENY")
        if content_type.startswith("text/html"):
            ancestors = self.server.url if isolated_preview else "'self'" if embeddable else "'none'"
            # Chromium puts the preview's different loopback site in a separate renderer.
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; connect-src 'self' http://127.0.0.1:*; "
                "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                f"worker-src 'self' blob:; frame-src 'self' http://{self.server.preview_authority}; "
                f"frame-ancestors {ancestors}",
            )
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            self.close_connection = True

    def send_json(self, payload, status=HTTPStatus.OK):
        """Write JSON with human-readable Chinese error text."""
        self.send_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        "application/json; charset=utf-8", status)

    def do_GET(self):
        """Serve only the known page, API routes and named artifacts."""
        host = self.headers.get("Host")
        isolated_preview = host == self.server.preview_authority
        path, _, query = self.path.partition("?")
        preview_route = path == "/live/preview"
        viewer_asset = self.path.startswith("/live/rerun/")
        # The second loopback name serves only the live player and its static assets.
        if host != self.server.authority and not (isolated_preview and (
            viewer_asset or (preview_route and "record" not in parse_qs(query, keep_blank_values=True))
        )):
            self.send_json({"error": "无效访问地址。"}, HTTPStatus.FORBIDDEN)
            return
        desk = self.server.desk
        try:
            if self.path == "/":
                self.send_bytes((SCRIPTS / "experiment-desk.html").read_bytes(),
                                "text/html; charset=utf-8")
            elif self.path == "/api/identity":
                self.send_json({"project": IDENTITY, "version": DESK_VERSION})
            elif self.path == "/api/state":
                self.send_json(desk.state())
            elif self.path == "/api/live":
                self.send_json(desk.live_state())
            elif self.path == "/api/review":
                self.send_json(desk.review.state())
            elif self.path == "/experiment-desk-review.js":
                self.send_bytes((SCRIPTS / "experiment-desk-review.js").read_bytes(),
                                "text/javascript; charset=utf-8")
            elif self.path == "/experiment-desk-live.js":
                self.send_bytes((SCRIPTS / "experiment-desk-live.js").read_bytes(),
                                "text/javascript; charset=utf-8")
            elif preview_route:
                options = parse_qs(query, keep_blank_values=True)
                if "record" in options and options.get("viewer") == ["rerun"]:
                    try:
                        ensure_viewer()
                    except (OSError, RuntimeError):
                        self.send_json({"error": "英文 Rerun 查看器尚未准备好，请返回中文回看。"},
                                       HTTPStatus.SERVICE_UNAVAILABLE)
                        return
                page = ("experiment-desk-replay.html" if "record" in options and options.get("viewer") != ["rerun"]
                        else "experiment-desk-preview.html")
                self.send_bytes((SCRIPTS / page).read_bytes(), "text/html; charset=utf-8",
                                embeddable=True, isolated_preview=isolated_preview)
            elif self.path == "/experiment-desk-replay.js":
                self.send_bytes((SCRIPTS / "experiment-desk-replay.js").read_bytes(),
                                "text/javascript; charset=utf-8")
            elif signals := re.fullmatch(r"/live/replay-data/([0-9]{8}-[0-9]{6}-[a-f0-9]{8})\.json", self.path):
                with desk.lock:
                    data_path = desk.review.replay_signals(signals[1])
                with data_path.open("rb") as stream:
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    copyfileobj(stream, self.wfile)
            elif replay := re.fullmatch(r"/live/replay/([^/]+)\.rrd", self.path):
                with desk.lock:
                    path = desk.review.replay_file(replay[1])
                self.send_bytes(path.read_bytes(), "application/octet-stream")
            elif viewer_asset:
                name = self.path.removeprefix("/live/rerun/")
                # The pinned npm module uses an extensionless ESM import.
                if name == "re_viewer":
                    name = "re_viewer.js"
                if name not in VIEWER_FILES:
                    raise FileNotFoundError
                self.send_bytes((ASSETS / name).read_bytes(), VIEWER_FILES[name])
            elif match := re.fullmatch(r"/api/artifact/([^/]+)/([a-z_]+)", self.path):
                record_id, key = match.groups()
                with desk.lock:
                    record = load_json(desk.manifest(record_id))
                relative = record["files"].get(key)
                if not relative:
                    raise FileNotFoundError
                relative_path = PurePosixPath(relative)
                if relative_path.is_absolute() or ".." in relative_path.parts or "\\" in relative:
                    raise FileNotFoundError
                path = desk.root / record_id / relative
                with path.open("rb") as data:
                    self.send_response(HTTPStatus.OK)
                    content_type = {
                        ".json": "application/json; charset=utf-8",
                        ".log": "text/plain; charset=utf-8",
                    }.get(path.suffix, "application/octet-stream")
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(os.fstat(data.fileno()).st_size))
                    if content_type == "application/octet-stream":
                        name = path.name
                        if key == "trajectory" and record.get("capture_stamp"):
                            name = (f"trajectory-{record['capture_stamp']}-"
                                    f"{record['capture_sequence']:02d}.npz")
                        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    copyfileobj(data, self.wfile)
            else:
                self.send_json({"error": "入口不存在。"}, HTTPStatus.NOT_FOUND)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except (FileNotFoundError, ValueError):
            self.send_json({"error": "记录或产物不可用。"}, HTTPStatus.NOT_FOUND)
        except OSError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)

    def do_POST(self):
        """Accept small JSON actions from the local page only."""
        if (self.headers.get("Host") != self.server.authority
                or self.headers.get("Origin") not in (None, self.server.url)
                or self.headers.get("X-SRTP-Desk") != "1"):
            self.send_json({"error": "无效的页面请求。"}, HTTPStatus.FORBIDDEN)
            return
        desk = self.server.desk
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError("无效的实验操作参数。")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("无效的实验操作参数。")
            if self.path == "/api/run":
                self.send_json({"id": desk.start(data)}, HTTPStatus.ACCEPTED)
            elif self.path == "/api/live":
                self.send_json(desk.live_action(data))
            elif self.path == "/api/review":
                self.send_json({"id": desk.review.action(data)})
            elif self.path == "/api/open-folder":
                desk.open_folder(data.get("record_id"))
                self.send_json({"opened": True})
            elif self.path == "/api/shutdown":
                with desk.lock:
                    if desk.active or desk.live_active():
                        raise RuntimeError("请等待当前操作完成再关闭实验台。")
                    desk.closing = True
                self.send_json({"stopped": True})
                threading.Thread(target=self.server.shutdown).start()
            else:
                self.send_json({"error": "入口不存在。"}, HTTPStatus.NOT_FOUND)
        except (ValueError, FileNotFoundError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.CONFLICT)
        except OSError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)


class LocalServer(ThreadingHTTPServer):
    """Reserve the loopback port without Windows socket sharing."""

    allow_reuse_address = False

    def server_bind(self):
        """Use exclusive address ownership when Windows supports it."""
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    """Bind on Windows loopback and open or reuse the experiment desk."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    authority = f"{HOST}:{PORT}"
    url = f"http://{authority}"
    try:
        server = LocalServer((HOST, PORT), RequestHandler)
    except OSError as bind_error:
        try:
            local = build_opener(ProxyHandler({}))
            with local.open(f"{url}/api/identity", timeout=3) as response:
                identity = json.load(response)
        except (ValueError, URLError) as exc:
            raise SystemExit(f"实验台端口 {PORT} 无法使用：{bind_error}") from exc
        if identity.get("project") != IDENTITY:
            raise SystemExit(f"实验台端口 {PORT} 已被其他程序使用。")
        if identity.get("version") != DESK_VERSION:
            raise SystemExit("旧版实验台仍在运行，请先在旧页面退出，再双击启动。")
        if not args.no_browser:
            webbrowser.open(url)
        return
    with server:
        server.authority, server.url = authority, url
        server.preview_authority = f"localhost:{PORT}"
        try:
            server.desk = Desk()
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            raise SystemExit(f"实验台无法连接 {DISTRO}：{exc}") from exc
        print(f"SRTP 实验台：{url}", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            if server.desk.live:
                server.desk.close_live()


if __name__ == "__main__":
    main()
