"""Persistent review labels and local replay/export jobs for desk recordings."""

import hashlib
import json
import re
import subprocess
import threading
import uuid
from datetime import datetime

from desktop_tool_context import tool_label as registered_tool_label

REVIEW_VALUES = {"pending", "keep", "exclude"}
REPLAY_VERSION = 3


_LEGACY_TOOL = {"name": "claw"}


def record_tool(record, *, default=_LEGACY_TOOL):
    """Use saved provenance; only historical callers opt into the claw fallback."""
    metadata = record.get("trajectory_metadata") or record
    params = metadata.get("metadata") or metadata.get("parameters") or {}
    dataset = (record.get("results") or {}).get("dataset") or {}
    return params.get("tool", record.get("tool", dataset.get("tool", default)))


def tool_label(record):
    return registered_tool_label(record_tool(record))


def capture_order(record):
    return (record.get("saved_at") or record["created_at"],
            record.get("capture_sequence", 0), record["id"])


class ReviewDesk:
    """Reuse the existing desk job lock, record store and WSL environment."""

    def __init__(self, desk, read_json):
        self.desk = desk
        self.read_json = read_json
        self.cached = None

    def epochs(self):
        """Yield existing experiment manifests, newest first."""
        for path in sorted(self.desk.root.glob("*/record.json"), reverse=True):
            try:
                if self.desk.manifest(path.parent.name) == path:
                    yield self.read_json(path)
            except (OSError, ValueError):
                continue

    def capture(self, record_id):
        """Resolve only a saved desk capture with its original trajectory."""
        record = self.read_json(self.desk.manifest(record_id))
        if not record.get("live_session_id") or not record.get("trajectory"):
            raise ValueError("这条记录没有可审核的单窗采集。")
        if not (self.desk.runs / record["trajectory"]).is_file():
            raise ValueError("原始轨迹文件已不可用。")
        return record

    def replay_file(self, record_id):
        """Return the local RRD registered for this capture."""
        record = self.capture(record_id)
        if (record.get("replay") or {}).get("version") != REPLAY_VERSION:
            raise FileNotFoundError
        path = record.get("files", {}).get("replay")
        if not path or not re.fullmatch(r"replay-[0-9a-f]{8}/replay\.rrd", path):
            raise FileNotFoundError
        return self.desk.root / record_id / path

    def replay_signals(self, record_id):
        """Resolve only the fixed Chinese-player sidecar next to a registered RRD."""
        return self.replay_file(record_id).with_name("replay-signals.json")

    def state(self):
        """Project review and export manifests into the browser workspace."""
        with self.desk.lock:
            live = self.desk.live_active()
            job = self.desk.active is not None or self.desk.closing
            worker = self.desk.live
            occupancy = {
                "busy": job or live, "background_busy": job, "live_busy": live,
                "active_session_id": worker.id if live and worker else None,
                "closed_session_id": self.desk.last_closed_live.get("capture_session_id"),
            }
            if self.cached is not None:
                return dict(self.cached, **occupancy)
            sessions, exports, order = {}, [], {}
            active = self.desk.active
            for record in self.epochs():
                record_id = record["id"]
                if record.get("review_export"):
                    status = record["status"]
                    if status == "running" and record_id != active:
                        status = "interrupted"
                    exports.append({
                        "id": record_id, "record_id": record_id, "label": record["label"],
                        "status": status, "source_count": len(record["review_export"]["records"]),
                        "tool": record_tool(record),
                        "stage": record.get("stage"), "dataset_ready": bool(record.get("trajectory")),
                        "trained": bool(record.get("results", {}).get("training")),
                        "artifacts": list(self.desk.artifacts(record)), "error": record.get("error"),
                    })
                    continue
                session_id = record.get("live_session_id")
                if not session_id or not record.get("trajectory"):
                    continue
                if session_id not in sessions:
                    stamp = (record.get("saved_at") or record["created_at"])[:16].replace("T", " ")
                    sessions[session_id] = {
                        "id": session_id, "label": f"{stamp} · {session_id[-6:]}", "records": [],
                    }
                metadata = record.get("trajectory_metadata") or {}
                details = metadata.get("metadata") or {}
                frames, hz = metadata.get("frames"), details.get("control_hz")
                seconds = record.get("duration_seconds")
                approximate = seconds is None and isinstance(frames, int) and isinstance(hz, (int, float)) and hz > 0
                if approximate:
                    seconds = max(0, frames - 1) / hz
                replay = record.get("replay") or {}
                replay_state, error = replay.get("status", "idle"), replay.get("error")
                if replay_state == "running" and record_id != active:
                    replay_state, error = "failed", "上次生成回看时中断，可以重试。"
                replay_url = None
                if replay_state == "ready":
                    try:
                        if self.replay_file(record_id).is_file() and self.replay_signals(record_id).is_file():
                            replay_url = f"/live/preview?record={record_id}"
                    except (OSError, ValueError):
                        pass
                    if not replay_url:
                        replay_state, error = "failed", "回看文件已不可用，可以重新生成。"
                sessions[session_id]["records"].append({
                    "id": record_id, "label": record["label"], "source": record["source"],
                    "tool": record_tool(record),
                    "frames": frames, "seconds": seconds, "seconds_approximate": approximate,
                    "termination": details.get("termination"),
                    "review": (record.get("review") or {}).get("state", "pending"),
                    "replay_state": replay_state, "replay_url": replay_url, "error": error,
                })
                order[record_id] = capture_order(record)
            for session in sessions.values():
                session["records"].sort(key=lambda item: order[item["id"]])
            sessions = sorted(sessions.values(), key=lambda item: order[item["records"][-1]["id"]], reverse=True)
            self.cached = {"sessions": sessions, "exports": exports}
            return dict(self.cached, **occupancy)

    def action(self, request):
        """Persist a review label or start one asynchronous job."""
        action = request.get("action")
        with self.desk.lock:
            if action == "mark":
                record = self.capture(request.get("record_id"))
                value = request.get("review")
                if not isinstance(value, str) or value not in REVIEW_VALUES:
                    raise ValueError("未知的审核状态。")
                record["review"] = {
                    "state": value, "updated_at": datetime.now().astimezone().isoformat(),
                }
                self.desk.save(record)
                return record["id"]
            if self.desk.active or self.desk.closing or self.desk.live_active():
                raise RuntimeError("请先关闭仿真或等待当前任务完成。")
            if action == "replay":
                record = self.capture(request.get("record_id"))
                if request.get("session_id", record["live_session_id"]) != record["live_session_id"]:
                    raise ValueError("回合不属于所选采集会话。")
                try:
                    if (self.replay_file(record["id"]).is_file()
                            and self.replay_signals(record["id"]).is_file()):
                        return record["id"]
                except FileNotFoundError:
                    pass
                parent, output = self.desk.attempt(dict(id=record["id"]), "replay")
                record["replay"] = {"status": "running", "error": None}
                record["files"]["replay_log"] = (output / "run.log").relative_to(parent).as_posix()
                self.desk.save(record)
                work = self.build_replay
            elif action == "export":
                record, output = self.start_export(request)
                work = self.export
            else:
                raise ValueError("未知的审核操作。")
            self.desk.active = record["id"]
            threading.Thread(target=self.run, args=(work, record, output)).start()
            return record["id"]

    def start_export(self, request):
        """Freeze the reviewed IDs, their order and the original bytes."""
        ids = request.get("record_ids")
        if (not isinstance(ids, list) or not ids or len(ids) > 100
                or any(not isinstance(item, str) for item in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("请选择 1–100 个不同的保留回合。")
        session_id = request.get("session_id")
        captures = sorted((self.capture(record_id) for record_id in ids), key=capture_order)
        sources = []
        for capture in captures:
            if capture["live_session_id"] != session_id:
                raise ValueError("请选择同一采集会话的回合。")
            if (capture.get("review") or {}).get("state") != "keep":
                raise ValueError("只有已标记为保留的回合可以导出。")
            if sources and record_tool(capture) != sources[0]["tool"]:
                raise ValueError("不能合并不同末端配置的回合。")
            path = self.desk.runs / capture["trajectory"]
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            sources.append(dict(
                id=capture["id"], label=capture["label"], source=capture["source"],
                trajectory=self.desk.linux_path(path), sha256=digest,
                params=capture["params"], review=capture["review"], tool=record_tool(capture),
            ))
        now = datetime.now().astimezone()
        record_id = now.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
        self.desk.manifest(record_id).parent.mkdir()
        record = {
            "id": record_id, "created_at": now.isoformat(timespec="seconds"),
            "label": now.strftime("回合选集 %Y-%m-%d %H:%M"),
            "source": sources[0]["source"], "scene": captures[0].get("scene") or "push",
            "tool": sources[0]["tool"],
            "params": captures[0]["params"], "trajectory": None,
            "status": "running", "files": {}, "results": {}, "error": None,
            "review_export": {"records": sources, "session_id": session_id},
        }
        parent, output = self.desk.attempt(record, "export")
        selection = output / "selection.json"
        selection.write_text(json.dumps(record["review_export"], ensure_ascii=False, indent=2),
                             encoding="utf-8")
        record["files"]["export_log"] = (output / "run.log").relative_to(parent).as_posix()
        self.desk.save(record)
        return record, output

    def run(self, work, record, output):
        """Release the shared WSL slot even if a step fails."""
        try:
            work(record, output)
        except Exception as exc:
            with self.desk.lock:
                current = self.read_json(self.desk.manifest(record["id"]))
                if current.get("review_export"):
                    current.update(status="failed", error=str(exc))
                else:
                    current["replay"] = {"status": "failed", "error": str(exc)}
                self.desk.save(current)
        finally:
            with self.desk.lock:
                self.desk.active = None

    def call(self, command, output, *options):
        """Run a named SRTP worker with local-only data flags."""
        with (output / "run.log").open("xb") as log:
            result = subprocess.run(
                [*self.desk.wsl, "env", "HF_HUB_OFFLINE=1", "HF_DATASETS_OFFLINE=1",
                 "HF_HUB_DISABLE_TELEMETRY=1", "bash", self.desk.run_script, command,
                 "--output", self.desk.linux_path(output), *options],
                stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        if result.returncode:
            raise RuntimeError(f"本地处理退出码 {result.returncode}，请查看该记录的运行日志。")

    def build_replay(self, record, output):
        """Prepare one immutable RRD from the captured state and action arrays."""
        path = self.desk.runs / record["trajectory"]
        self.call("review-view", output, "--dataset", self.desk.linux_path(path))
        replay = output / "replay.rrd"
        if not replay.is_file() or not (output / "replay-signals.json").is_file():
            raise RuntimeError("回看文件未生成。")
        with self.desk.lock:
            manifest = self.desk.manifest(record["id"])
            current = self.read_json(manifest)
            current["files"]["replay"] = replay.relative_to(manifest.parent).as_posix()
            current["replay"] = {"status": "ready", "version": REPLAY_VERSION, "error": None}
            self.desk.save(current)

    def export(self, record, output):
        """Register the merged NPZ and the existing LeRobot export products."""
        self.call("review-batch", output, "--selection",
                  self.desk.linux_path(output / "selection.json"))
        parent = self.desk.manifest(record["id"]).parent
        names = {
            "dataset": "lerobot.json", "dataset_info": "lerobot/meta/info.json",
            "roundtrip": "lerobot-roundtrip.npz", "batch_report": "batch.json",
            "trajectory": "selected.npz",
        }
        for key, name in names.items():
            path = output / name
            if not path.is_file():
                raise RuntimeError(f"批量导出缺少产物 {name}。")
            record["files"][key] = path.relative_to(parent).as_posix()
        record["files"]["dataset_dir"] = (output / "lerobot").relative_to(parent).as_posix()
        record["trajectory"] = (output / "selected.npz").relative_to(self.desk.runs).as_posix()
        record["results"]["dataset"] = self.read_json(output / "lerobot.json")
        record["status"], record["stage"] = "completed", None
        self.desk.save(record)
