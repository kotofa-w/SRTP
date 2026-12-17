"""Native training/playback workflow, using temporary saved traces and actual Qt widgets."""
from copy import deepcopy
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

import numpy as np

if not all(find_spec(name) for name in ("PySide6", "mujoco", "OpenGL", "psutil")):
    raise unittest.SkipTest("Requires native Qt dependencies")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "extension")]
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
import desktop_desk
import desktop_experiment
from desktop_playback import TRACK, TRIAL
from srtp_lekiwi.data import tool_marker
from srtp_lekiwi.tools import resolve_tool


def save_trace(path, count=71):
    path.parent.mkdir(parents=True, exist_ok=True)
    time = np.arange(count) * .04
    states = np.zeros((count, 15))
    states[:, 0] = np.sin(time)
    states[:, 6] = time / 12
    states[:, 7] = np.sin(time) / 18
    states[:, 9] = (time / 10) + .1
    states[:, 10] = np.cos(time) / 20
    np.savez(path, timestamps=time, states=states, actions=np.zeros((count, 9)),
             srtp_tool_json=tool_marker("claw"))
    details = {"frames": count, "episodes": 1, "metadata": {"tool": resolve_tool("claw").to_dict()}}
    path.with_suffix(".json").write_text(json.dumps(details), encoding="utf-8")
    return details


class DeskStub:
    live = live_capture = active = None
    push_tool = "claw"

    def __init__(self, root):
        self.runs = root
        self.records = []
        self.requests = []
        self.reads = 0
        self.review = type("AuditStub", (), {"state": lambda _: dict(sessions=[], exports=[], busy=False)})()

    def state(self):
        self.reads += 1
        return dict(busy=False, records=deepcopy(self.records), trajectories=[])

    def start(self, request):
        self.requests.append(request)
        return request.get("record_id", "new")

    def artifact_path(self, key, kind):
        return self.runs / next(r for r in self.records if r["id"] == key)["files"][kind]

    def add(self, key, *, trial=True, name="示例 · 夹爪推物 · 第 03 组"):
        src = f"{key}/trajectory.npz"
        metadata = save_trace(self.runs / src)
        out = self.runs / key / "trial-001" / "trajectory.npz"
        if trial:
            save_trace(out, 92)
        record = dict(id=key, label=name, created_at="2026-12-16T16:17:18Z", source="scripted",
                      scene="push", status="completed", tool=resolve_tool("claw").to_dict(),
                      trajectory=src, trajectory_metadata=metadata, files={"model":"model.pt"},
                      results={"training":{"steps":80}})
        if trial:
            record["files"][TRIAL] = out.relative_to(self.runs).as_posix()
            record["results"]["rollout"] = {"auto_stop":{"task_passed":True}}
        self.records.append(record)
        return record


class NativePlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(desktop_desk.STYLE)

    def setUp(self):
        self.folder = TemporaryDirectory(prefix="srtp-workflow-")
        self.addCleanup(self.folder.cleanup)
        settings_path = str(Path(self.folder.name) / "settings.ini")
        mock = patch.object(desktop_experiment, "QSettings",
                            lambda *_: QSettings(settings_path, QSettings.Format.IniFormat))
        mock.start()
        self.addCleanup(mock.stop)
        self.desk = DeskStub(Path(self.folder.name))
        self.record = self.desk.add("examples")
        self.window = desktop_desk.Window(self.desk)
        self.addCleanup(self.window.close)
        self.window.resize(1260, 820)
        self.window.show()
        self.train = self.window.training
        self.page = self.window.playback
        self.context = self.window.experiment_context

    def until(self, predicate):
        deadline = monotonic() + 3.
        while monotonic() < deadline:
            self.app.processEvents()
            if predicate() and not self.window.busy:
                return
            QTest.qWait(9)
        self.fail(f"GUI operation did not finish: {self.page.notice.text()}")

    def _choose_training(self):
        self.assertTrue(self.window.select(2))
        self.until(lambda: self.context.state is not None)

    def _screens(self, name):
        if out := os.getenv("SRTP_DESKTOP_PROOF"):
            d = Path(out)
            self.app.processEvents()
            assert self.window.grab().save(str(d / (name + ".png")), "PNG")

    def test_distinct_pages_and_narrow_first_actions(self):
        self._choose_training()
        self.assertEqual([b.accessibleName() for b in self.window.nav],
                         ["采集", "审核与导出", "训练", "回看", "设置"])
        self.assertEqual(self.train.record.objectName(), "primary")
        self.assertTrue(self.train.record.isVisible())
        self.assertFalse(self.train.results_card.isVisible())
        self._screens("1260-training-entry")
        self.window.resize(820, 680)
        self.app.processEvents()
        self.assertEqual(self.window.width(), 820)
        self.assertTrue(self.train.record.isVisibleTo(self.train))
        self._screens("820-training-entry")
        self.context.select_record(self.record["id"])
        self.assertEqual(self.train.actions["rollout"].objectName(), "primary")
        self.assertTrue(self.train.actions["rollout"].isVisible())
        self.assertTrue(self.train.model_replay.isVisible())
        self._screens("820-training-model")
        self.window.resize(1260, 820)
        self.app.processEvents()
        self._screens("1260-training-model")
        reads = self.desk.reads
        self.assertTrue(self.window.select(3))
        self.until(lambda: self.page.selected == self.record["id"])
        self.assertEqual(reads, self.desk.reads, "switch must not launch a second independent record scan")
        self.assertIsNone(self.page.loaded)
        self.assertTrue(self.page.open_button.isVisible())
        self.assertEqual(self.page.open_button.objectName(), "primary")
        self.assertFalse(self.desk.requests)
        self._screens("1260-playback-entry")
        self.page.open_button.click()
        self.until(lambda: self.page.loaded is not None)
        self.assertEqual(self.page.replay.index, 0)
        self.assertFalse(self.page.replay.timer.isActive())
        self.assertTrue(self.page.replay.play.isVisible())
        self._screens("1260-playback-paused")
        self.window.resize(820, 680)
        self.app.processEvents()
        self.assertEqual(self.window.width(), 820)
        location = self.page.replay.play.mapTo(self.page.scroll.viewport(), QPoint(0, 0))
        self.assertTrue(self.page.scroll.viewport().rect().contains(location), location)
        self._screens("820-playback-paused")
        self.assertFalse(self.desk.requests)

    def test_explicit_link_to_recent_capture_and_back(self):
        self._choose_training()
        self.context.select_record(self.record["id"])
        fresh = self.desk.add("just_saved", trial=False, name="刚保存的采集回合")
        self.window.show_replay(fresh["id"])
        self.until(lambda: self.page.loaded is not None)
        self.assertEqual(self.page.loaded[:2], (fresh["id"], TRACK))
        self.assertFalse(self.page.replay.timer.isActive())
        self.window.navigate(-1)
        self.assertIs(self.window.pages.currentWidget(), self.train)
        self.assertEqual(self.train.selected, fresh["id"])
        self.window.navigate(1)
        self.assertIs(self.window.pages.currentWidget(), self.page)
        self.assertFalse(self.page.replay.timer.isActive())
        self.assertFalse(self.desk.requests)

    def test_stale_trial_result_invalidates_and_uses_latest_saved_file(self):
        self._choose_training()
        key = self.record["id"]
        self.context.select_record(key)
        self.train.model_replay.click()
        self.until(lambda: self.page.loaded is not None)
        self.assertEqual(self.page.loaded[:2], (key, TRIAL))
        self.assertIn("固定起点试跑：已达标", self.page.detail.text())
        self.page.part_box.setCurrentIndex(self.page.part_box.findData(TRACK))
        self.assertNotIn("固定起点", self.page.detail.text())
        self.assertIsNone(self.page.loaded)
        self.page.part_box.setCurrentIndex(self.page.part_box.findData(TRIAL))
        self.page.open_button.click()
        self.until(lambda: self.page.loaded is not None)
        replacement = f"{key}/trial-002/trajectory.npz"
        save_trace(self.desk.runs / replacement, 45)
        self.record["files"][TRIAL] = replacement
        self.context.refresh()
        self.until(lambda: self.page.loaded is None)
        self.assertTrue(self.page.open_button.isEnabled())
        self.page.open_button.click()
        self.until(lambda: self.page.loaded is not None)
        self.assertEqual(self.page.loaded[2], replacement)
        self.assertEqual(self.page.replay.count, 45)
        self.assertFalse(self.desk.requests)

    def test_corrupt_saved_trace_keeps_replay_available_for_retry(self):
        self._choose_training()
        target = self.desk.runs / self.record[TRACK]
        target.write_bytes(b"PK\x03\x04not-a-complete-npz")
        self.window.show_replay(self.record["id"])
        self.until(lambda: "未能读取回放" in self.page.notice.text())
        self.assertIsNone(self.page.inflight)
        self.assertTrue(self.page.open_button.isEnabled())
        save_trace(target)
        self.page.open_button.click()
        self.until(lambda: self.page.loaded is not None)
        self.assertFalse(self.page.replay.timer.isActive())
        self.assertFalse(self.desk.requests)
