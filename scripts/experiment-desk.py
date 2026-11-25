"""Local Windows experiment desk for the existing LeKiwi WSL commands."""

import argparse
import json
import math
import os
import re
import socket
import subprocess
import threading
import uuid
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


SCRIPTS = Path(__file__).resolve().parent
DISTRO = "Ubuntu-24.04"
HOST = "127.0.0.1"
PORT = 48766
IDENTITY = str(SCRIPTS)
DEFAULTS = dict(target_distance=0.05, lateral_tolerance=0.02, seed=0,
                trial_seconds=30)
OUTPUT_LABELS = {
    "evaluation": "评价报告", "model": "BC 模型", "training": "训练报告",
    "dataset_dir": "LeRobot 数据集目录", "dataset": "数据集导出报告",
    "dataset_info": "数据集信息", "trajectory": "采集轨迹",
    "roundtrip": "导出回读轨迹",
    "trial_log": "试采报告", "evaluate_log": "评价日志",
    "export_log": "导出日志", "train_log": "训练日志",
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

    def __init__(self):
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
            raise RuntimeError("找不到 LeKiwi 的 WSL 运行目录。")
        self.root = self.runs / "experiment-desk"
        self.root.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.active = None
        self.closing = False

    def wsl_value(self, *args):
        """Read a path from WSL without starting a console."""
        return subprocess.check_output(
            [*self.wsl, *args], encoding="utf-8", timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).strip()

    def linux_path(self, path):
        """Convert a local file under the WSL runs directory to a CLI path."""
        return str(self.linux_runs / path.relative_to(self.runs).as_posix())

    def trajectories(self):
        """Find finalized input trajectories with their provenance sidecars."""
        patterns = ("*/demonstrations.npz", "*/trajectory.npz",
                    "human-trials/*/trajectory.npz", "*/episode-*/trajectory.npz",
                    "experiment-desk/*/trial-*/trajectory.npz")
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
                    record = load_json(self.manifest(path.parent.parent.name))
                    if record.get("trajectory") == relative_path:
                        label = record["label"]
                except (OSError, ValueError):
                    pass
            yield {
                "id": relative_path,
                "label": label,
                "source": source,
                "scene": scene or ("push" if source == "scripted" else None),
                "frames": metadata.get("frames"),
                "episodes": metadata.get("episodes", 1),
                "parameters": metadata.get("metadata", {}),
                "speeds_m_s": metadata.get("speeds_m_s"),
            }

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
        same_minute = (
            load_json(path) for path in self.root.glob("*/record.json")
            if RECORD_ID.fullmatch(path.parent.name) and path.parent.name != record["id"]
        )
        sequence = 1 + max((
            item.get("capture_sequence", 1) for item in same_minute
            if item.get("capture_stamp") == minute
        ), default=0)
        label = "键盘采集 " + when.strftime("%Y-%m-%d %H:%M")
        if sequence > 1:
            label += f" · {sequence:02d}"
        record.update(label=label, capture_stamp=minute, capture_sequence=sequence)

    def artifacts(self, record):
        """Expose paths and download links only for named job products."""
        for key, label in OUTPUT_LABELS.items():
            relative = record["files"].get(key)
            if not relative:
                continue
            path = self.root / record["id"] / relative
            if path.is_file():
                yield {"label": label, "path": self.linux_path(path),
                       "url": f"/api/artifact/{record['id']}/{key}"}
            elif key == "dataset_dir" and path.is_dir():
                yield {"label": label, "path": self.linux_path(path),
                       "url": None}

    def state(self):
        """List finished trajectories and newest-first experiment records."""
        with self.lock:
            records = []
            for path in sorted(self.root.glob("*/record.json"), reverse=True):
                if not RECORD_ID.fullmatch(path.parent.name):
                    continue
                record = load_json(path)
                if record["status"] == "running" and record["id"] != self.active:
                    record.update(status="interrupted", error="上次运行中断，可继续。")
                record["artifacts"] = list(self.artifacts(record))
                records.append(record)
            return {"busy": self.active is not None, "error": None,
                    "trajectories": list(self.trajectories()), "records": records}

    def start(self, request):
        """Start one experiment operation and return its persistent record ID."""
        action = request.get("action")
        if action not in ("trial", "evaluate", "train", "pipeline"):
            raise ValueError("未知操作。")
        with self.lock:
            if self.active or self.closing:
                raise RuntimeError("实验台正忙，请等当前操作结束。")
            if request.get("record_id"):
                record = load_json(self.manifest(request["record_id"]))
                if action == "trial" or not record["trajectory"]:
                    raise ValueError("该记录没有可用轨迹，请重新试采或选择已有轨迹。")
                if not (self.runs / record["trajectory"]).is_file():
                    raise ValueError("原始轨迹不存在。")
            else:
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
        command = ["pwsh.exe", "-NoProfile", "-File",
                   str(SCRIPTS / "start-lekiwi-trial.ps1"),
                   "-Distro", DISTRO, "-RunDir", self.linux_path(output),
                   "-Seconds", str(record["params"]["trial_seconds"]), "-NoPrompt"]
        result = subprocess.run(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
        trajectory = output / "trajectory.npz"
        if trajectory.is_file() and trajectory.with_suffix(".json").is_file():
            saved = datetime.fromtimestamp(trajectory.stat().st_mtime).astimezone()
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
            record["trajectory_metadata"] = load_json(trajectory.with_suffix(".json"))
        report = output / "trial-result.json"
        report.write_text(json.dumps(dict(
            exit_code=result.returncode, trajectory_saved=bool(record["trajectory"])
        ), indent=2), encoding="utf-8")
        record["files"]["trial_log"] = report.relative_to(parent).as_posix()
        if result.returncode or not record["trajectory"]:
            raise RuntimeError("试采未正常完成，请检查交互终端与已保存的轨迹。")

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
            options = ["--seed", str(param["seed"])]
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

    def send_bytes(self, data, content_type, status=HTTPStatus.OK):
        """Send a non-cacheable response."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload, status=HTTPStatus.OK):
        """Write JSON with human-readable Chinese error text."""
        self.send_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        "application/json; charset=utf-8", status)

    def do_GET(self):
        """Serve only the known page, API routes and named artifacts."""
        if self.headers.get("Host") != self.server.authority:
            self.send_json({"error": "无效访问地址。"}, HTTPStatus.FORBIDDEN)
            return
        desk = self.server.desk
        try:
            if self.path == "/":
                self.send_bytes((SCRIPTS / "experiment-desk.html").read_bytes(),
                                "text/html; charset=utf-8")
            elif self.path == "/api/identity":
                self.send_json({"project": IDENTITY})
            elif self.path == "/api/state":
                self.send_json(desk.state())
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
        except (BrokenPipeError, ConnectionResetError):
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
            elif self.path == "/api/open-folder":
                desk.open_folder(data.get("record_id"))
                self.send_json({"opened": True})
            elif self.path == "/api/shutdown":
                with desk.lock:
                    if desk.active:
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
        if identity != {"project": IDENTITY}:
            raise SystemExit(f"实验台端口 {PORT} 已被其他程序使用。")
        if not args.no_browser:
            webbrowser.open(url)
        return
    with server:
        server.authority, server.url = authority, url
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
            pass


if __name__ == "__main__":
    main()
