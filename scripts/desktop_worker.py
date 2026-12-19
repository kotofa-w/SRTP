"""Connect the experiment desk to a manual WSL session and native pose stream."""
from io import TextIOWrapper
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import threading
from time import monotonic
from types import SimpleNamespace

from desktop_stream import RUNTIME, Source, start_source
from desktop_tool_context import encode_tool_spec, resolve_tool
from experiment_desk_live import LiveWorker


class NativeWorker(LiveWorker):
    """Use LiveWorker's ordered commands, deadlines and desk snapshot contract."""

    def __init__(self, wsl, run_script, directory, linux_path, *, mode="grasp", push_tool="claw"):
        self.id = directory.name
        self.state = self.viewer_uri = self.record_id = self.error = None
        self.captures = []
        self.manual_contact_received = 0.
        self.pending = set()
        self.replies = {}
        self.changed = threading.Condition()
        self.commands = threading.Lock()
        self.exited = False
        self.source = self.process = None
        RUNTIME.mkdir(parents=True, exist_ok=True)
        tool = resolve_tool(push_tool if mode == "push" else "claw")
        args = SimpleNamespace(mode=mode, tool=tool.name,
                               tool_spec=encode_tool_spec(tool) if tool != resolve_tool(tool.name) else None,
                               live=True, benchmark=False, input_test=False)
        try:
            with tempfile.TemporaryDirectory(dir=RUNTIME) as folder:
                self.process = start_source(
                    Path(folder), args, wsl=wsl, project=str(PurePosixPath(run_script).parents[1]),
                    session_output=linux_path,
                )
                # Only commands are text. Source drains binary poses and JSON replies.
                self.process.stdin = TextIOWrapper(self.process.stdin, encoding="utf-8", newline="\n")
                self.source = Source(Path(folder), self.process, on_message=self.receive)
                if self.exited or not self.state:
                    raise RuntimeError("WSL 原生仿真未就绪。")
                info = self.source.info
                if (info.get("mode") != mode or info.get("tool") != tool.to_dict()
                        or self.state.get("tool") != info["tool"]):
                    raise RuntimeError("WSL 场景或末端与所选配置不一致。")
                saved = self.call("list_starts")
                self.starts = saved["starts"]
                self.start_names = saved["names"]
        except BaseException:
            if self.process:
                self.finish()
            raise

    def receive(self, message):
        """Route live acknowledgements to waiters without accumulating history."""
        with self.changed:
            if message is None:
                self.exited = True
                if (self.state or {}).get("phase") != "closed":
                    self.error = "WSL 原生仿真连接已中断。"
            else:
                self.state = message.get("state", self.state)
                if (message.get("state") or {}).get("manual_route") is not None:
                    self.manual_contact_received = monotonic()
                if message["type"] == "reply" and message.get("id") in self.pending:
                    self.replies[message["id"]] = message
            self.changed.notify_all()

    def finish(self):
        """Let the session finish its save and drain both streams before closing."""
        with self.changed:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
        try:
            self.process.wait(timeout=18 if self.source else 2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=6)
        if self.source:
            self.source.reply_thread.join(timeout=2)
            self.source.pose_thread.join(timeout=2)
        self.process.stdout.close()
        self.process.stderr.close()
