"""Qt event-path tests for import discovery and workflow routing (fake backend only)."""
from copy import deepcopy
from importlib.util import find_spec
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class DeskStub:
    live = live_capture = active = None
    push_tool = "claw"

    def __init__(self):
        self.records = []
        self.inputs = []
        self.requests = []
        self.problem = None
        self.busy = False

    def state(self):
        return dict(busy=self.busy, records=deepcopy(self.records), trajectories=[])

    def import_artifact(self, path, kind):
        self.inputs.append((path, kind))
        if self.problem:
            raise ValueError(self.problem)
        key = f"20261216-123456-{len(self.inputs):08d}"
        record = dict(id=key, label="隔离导入示例", status="completed", created_at="2026-12-16T12:34:56",
                      source="scripted", scene="push", tool={"name": "claw"}, files={}, results={},
                      imported={"kind": kind, "filename": path.name}, params={})
        if kind == "model":
            record["files"]["model"] = "example.pt"
            record["trajectory"] = None
        else:
            record["trajectory"] = "example.npz"
            if kind == "dataset":
                record["results"]["dataset"] = {"episodes": 2, "frames": 42}
        self.records.insert(0, record)
        return key

    def start(self, request):
        self.requests.append(request)
        return request["record_id"]


@unittest.skipUnless(all(find_spec(name) for name in ("PySide6", "mujoco", "numpy", "OpenGL", "psutil")),
                     "Needs the native desktop dependencies")
class DesktopImportUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            import desktop_desk
            import desktop_experiment
        from PySide6.QtCore import QSettings
        cls.settings_folder = TemporaryDirectory(prefix="srtp-ui-test-")
        cls.addClassCleanup(cls.settings_folder.cleanup)
        cls.original_settings = desktop_experiment.QSettings
        cls.config = patch.object(desktop_experiment, "QSettings",
                                  lambda *_: cls.original_settings(str(Path(cls.settings_folder.name) / "test.ini"),
                                                                   QSettings.Format.IniFormat))
        cls.config.start()
        cls.addClassCleanup(cls.config.stop)
        cls.app = desktop_desk.QApplication.instance() or desktop_desk.QApplication([])
        cls.Window = desktop_desk.Window
        cls.dialog = desktop_experiment.QFileDialog

    def setUp(self):
        self.desk = DeskStub()
        self.window = self.Window(self.desk)
        self.addCleanup(self.window.close)
        self.page = self.window.pages.widget(2)
        self.window.show()
        self.window.select(2)
        self.wait_for(lambda: self.page.state is not None and not self.window.busy)

    def wait_for(self, predicate):
        limit = monotonic() + 3
        while monotonic() < limit:
            self.app.processEvents()
            if predicate():
                return
            sleep(.01)
        self.fail("Desktop operation did not resolve")

    def choose(self, index, path, *, folder=False):
        method = "getExistingDirectory" if folder else "getOpenFileName"
        with patch.object(self.dialog, method, return_value=path if folder else (path, "")) as choose:
            self.page.import_menu.actions()[index].trigger()
            choose.assert_called_once()

    def test_visible_choices_cancel_and_select(self):
        self.assertTrue(self.page.import_button.isVisible())
        self.assertTrue(self.page.import_button.isEnabled())
        for index, (kind, path) in enumerate((("record", "record.json"), ("trajectory", "example.npz"),
                                               ("dataset", "example-dataset"), ("model", "example.pt"))):
            self.choose(index, path, folder=kind == "dataset")
            self.wait_for(lambda: len(self.desk.records) == index + 1 and not self.window.busy)
            self.assertEqual(self.desk.inputs[-1], (Path(path), kind))
            self.assertEqual(self.page.selected, self.desk.records[0]["id"])
            self.assertIn("已导入", self.page.message.text())
        self.choose(3, "")
        self.assertEqual(len(self.desk.records), 4)
        self.assertFalse(self.desk.requests, "Import must not train or run a model automatically")

    def test_model_only_and_dataset_actions(self):
        self.choose(3, "example.pt")
        self.wait_for(lambda: bool(self.page.selected) and not self.window.busy)
        self.assertFalse(self.page.actions["train"].isVisible())
        self.assertFalse(self.page.actions["evaluate"].isVisible())
        self.assertIn("没有关联轨迹", self.page.trajectory.currentText())
        self.assertTrue(self.page.actions["rollout"].isVisible())
        self.assertTrue(self.page.actions["rollout"].isEnabled())
        self.page.actions["rollout"].click()
        self.wait_for(lambda: bool(self.desk.requests) and not self.window.busy)
        self.assertEqual(self.desk.requests[-1], {"action": "rollout", "record_id": self.page.selected})
        self.choose(2, "example-dataset", folder=True)
        self.wait_for(lambda: len(self.desk.records) == 2 and not self.window.busy)
        self.assertTrue(self.page.actions["evaluate"].isEnabled())
        self.assertTrue(self.page.actions["train"].isEnabled())
        self.assertEqual(self.page.actions["train"].text(), "GPU 训练")
        self.assertFalse(self.page.actions["rollout"].isVisible())

    def test_error_and_busy_state(self):
        self.desk.problem = "检查点与项目状态维度不符"
        self.choose(3, "unsupported.pt")
        self.wait_for(lambda: "检查点与项目状态维度不符" in self.window.message.text())
        self.assertFalse(self.desk.records)
        self.assertTrue(self.page.import_button.isEnabled())
        self.desk.busy = True
        self.page.render(self.desk.state())
        self.assertFalse(self.page.import_button.isEnabled())
