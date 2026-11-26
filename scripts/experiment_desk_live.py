"""Windows process and asset adapter for the WSL experiment session."""

import base64
import hashlib
import json
import socket
import subprocess
import tarfile
import threading
import uuid
from pathlib import Path
from urllib.request import urlopen


VERSION = "0.26.2"
TARBALL = f"rerun-io-web-viewer-{VERSION}.tgz"
VIEWER_FILES = {
    "index.js": "text/javascript; charset=utf-8",
    "re_viewer.js": "text/javascript; charset=utf-8",
    "re_viewer_bg.wasm": "application/wasm",
}
INTEGRITY = ("8sYFF8ns4RNym/UI4dso1kJnspT3183pemddBeJ6zRTdCFDQ"
             "+wiKv2kNoVb6dW0NPBCi1QymBFMvA9jHLRRgkQ==")
RUNTIME = Path(__file__).resolve().parent.parent / "work" / "experiment-desk-runtime"
ASSETS = RUNTIME / f"rerun-{VERSION}"


def ensure_viewer():
    """Use pinned, local viewer assets, obtaining the public package once."""
    if all((ASSETS / name).is_file() for name in VIEWER_FILES):
        return
    RUNTIME.mkdir(exist_ok=True)
    package = RUNTIME / TARBALL
    if not package.is_file():
        url = f"https://registry.npmjs.org/@rerun-io/web-viewer/-/web-viewer-{VERSION}.tgz"
        with urlopen(url, timeout=30) as response:
            data = response.read(48 * 1024 * 1024 + 1)
        if len(data) > 48 * 1024 * 1024:
            raise RuntimeError("Rerun 查看器包超出预期大小。")
        digest = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
        if digest != INTEGRITY:
            raise RuntimeError("Rerun 查看器包校验失败。")
        temporary = package.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(package)
    digest = base64.b64encode(hashlib.sha512(package.read_bytes()).digest()).decode("ascii")
    if digest != INTEGRITY:
        raise RuntimeError("本地 Rerun 查看器包校验失败。")
    ASSETS.mkdir(exist_ok=True)
    with tarfile.open(package, "r:gz") as archive:
        for name in VIEWER_FILES:
            member = archive.getmember(f"package/{name}")
            if not member.isfile():
                raise RuntimeError("Rerun 查看器包内容无效。")
            with archive.extractfile(member) as source:
                temporary = ASSETS / f"{name}.tmp"
                temporary.write_bytes(source.read())
                temporary.replace(ASSETS / name)


class LiveWorker:
    """Request/reply channel to the single WSL physics owner."""

    def __init__(self, wsl, run_script, directory, linux_path):
        self.id = directory.name
        self.state = None
        self.viewer_uri = None
        self.record_id = None
        self.captures = []
        self.error = None
        self.replies = {}
        self.changed = threading.Condition()
        self.commands = threading.Lock()
        self.exited = False
        with socket.socket() as candidate:
            candidate.bind(("127.0.0.1", 0))
            port = candidate.getsockname()[1]
        with (directory / "session.log").open("xb") as log:
            self.process = subprocess.Popen(
                [*wsl, "bash", run_script, "live-session",
                 "--output", linux_path, "--grpc-port", str(port)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        threading.Thread(target=self.read, daemon=True).start()
        with self.changed:
            ready = self.changed.wait_for(lambda: self.viewer_uri or self.exited, 25)
        if not ready or not self.viewer_uri:
            self.finish()
            raise RuntimeError(f"WSL 仿真未就绪，请查看 {directory.name}/session.log。")

    def read(self):
        """Consume state and acknowledgements independently of the HTTP requests."""
        try:
            for line in self.process.stdout:
                message = json.loads(line)
                with self.changed:
                    self.state = message.get("state", self.state)
                    if message["type"] == "ready":
                        self.viewer_uri = message["viewer_uri"]
                    elif message["type"] == "reply" and message.get("id"):
                        self.replies[message["id"]] = message
                    self.changed.notify_all()
        except (OSError, ValueError, KeyError) as exc:
            self.error = f"仿真状态连接异常：{exc}"
        finally:
            with self.changed:
                self.exited = True
                self.changed.notify_all()

    def call(self, action, **payload):
        """Send one ordered command and wait for the physics loop to apply it."""
        with self.commands:
            with self.changed:
                if self.exited:
                    raise RuntimeError(self.error or "仿真会话已结束。")
                request_id = uuid.uuid4().hex
                message = dict(payload, id=request_id, action=action)
                self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
                self.process.stdin.flush()
                limit = 1 if action == "input" else 18
                if not self.changed.wait_for(
                    lambda: request_id in self.replies or self.exited, limit
                ):
                    raise RuntimeError("仿真未在期限内确认操作。")
                reply = self.replies.pop(request_id, None)
                if not reply:
                    raise RuntimeError(self.error or "仿真未完成当前操作。")
                if not reply["ok"]:
                    raise RuntimeError(reply["error"])
                return reply

    def snapshot(self):
        """Copy the latest snapshot without waiting on the physics loop."""
        with self.changed:
            state = dict(self.state or {})
            if self.exited:
                state.update(phase="closed", controller=None, base_command=[0, 0, 0])
            error = self.error
            if self.exited and (self.state or {}).get("phase") != "closed":
                error = error or "仿真进程已退出；可查看会话日志。"
            return dict(id=self.id, viewer_uri=self.viewer_uri, state=state,
                        record_id=self.record_id, captures=list(self.captures),
                        error=error)

    def finish(self):
        """Close the input pipe, then wait for WSL to save and recycle its child."""
        self.process.stdin.close()
        try:
            self.process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=6)
        self.process.stdout.close()
