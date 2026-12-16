"""Headless checks for native recording replay, no WSL/physical robot or GUI display."""
from importlib.util import find_spec
import json
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

if not find_spec("PySide6"):
    raise unittest.SkipTest("Requires the native Qt dependencies")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from desktop_replay import (
    EpisodeReplay, ReplayData, envelope_indices, gap_mask, load_record_replay,
    load_replay, playback_times,
)
from srtp_lekiwi.data import tool_marker
from srtp_lekiwi.replay_labels import GROUPS
from srtp_lekiwi.tools import resolve_tool


CLOCK = np.array([0., .04, .10, 3.2, 3.25, 3.29, 0., .03, .08])
KEYS = np.array([5] * 6 + [8] * 3)


def fixture(path, *, tool="plate", timeline=CLOCK, groups=KEYS, sidecar=True):
    n = len(timeline)
    states = np.linspace(0, .8, n * 15).reshape(n, 15)
    actions = np.linspace(-.8, 0, n * 9).reshape(n, 9)
    if tool == 'plate':
        states[:, 5] = actions[:, 5] = 0
    arrays = dict(states=states, actions=actions, timestamps=timeline, episode_index=groups,
                  object_quat=np.tile([1., 0, 0, 0], (n, 1)))
    if sidecar:
        arrays["srtp_tool_json"] = tool_marker(tool)
    np.savez(path, **arrays)
    if sidecar:
        path.with_suffix(".json").write_text(json.dumps({"metadata": {"tool": resolve_tool(tool).to_dict()}}), encoding="utf-8")
    return states, actions


class ReplaySamples(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_multi_episode_reads_exact_values_and_does_not_touch_original(self):
        path = self.root / "trace.npz"
        states, acts = fixture(path)
        contents = path.read_bytes()
        replay = load_record_replay(SimpleNamespace(runs=self.root), {
            "trajectory": "trace.npz", "trajectory_metadata": {"metadata": {"tool": resolve_tool("plate").to_dict()}}})
        self.assertEqual([e.key for e in replay.episodes], [5, 8])
        self.assertEqual(replay.tool, "plate")
        np.testing.assert_array_equal(replay.episodes[0].elapsed, CLOCK[:6])
        np.testing.assert_array_equal(replay.episodes[1].elapsed, CLOCK[6:])
        np.testing.assert_array_equal(replay.episodes[1].states, states[6:])
        np.testing.assert_array_equal(replay.episodes[0].actions, acts[:6])
        self.assertFalse(replay.episodes[0].states.flags.writeable)
        self.assertEqual(path.read_bytes(), contents)

    def test_legacy_missing_provenance_and_bad_groups(self):
        p = self.root / "legacy.npz"
        fixture(p, tool="claw", sidecar=False)
        self.assertEqual(load_replay(p).tool, "claw")
        with self.assertRaisesRegex(ValueError, "末端"):
            load_replay(p, "plate")
        p = self.root / "bad.npz"
        fixture(p, groups=np.array([5, 8, 5, 5, 5, 5, 8, 8, 8]))
        with self.assertRaisesRegex(ValueError, "连续"):
            load_replay(p)
        p = self.root / "tagged.npz"
        fixture(p)
        p.with_suffix(".json").unlink()
        with self.assertRaisesRegex(ValueError, "tool metadata"):
            load_replay(p)
        with self.assertRaisesRegex(ValueError, "本地轨迹"):
            load_record_replay(SimpleNamespace(runs=self.root), {"trajectory": "../outside.npz"})

    def test_optional_pose_reader_matches_exact_clock_and_keeps_invalid_3d_separate(self):
        p = self.root / "with-poses.npz"
        time = np.array([2.0, 2.045, 2.13])
        states, actions = fixture(p, timeline=time, groups=np.array([0, 0, 0]))
        sidecar = p.with_suffix(".json")
        info = json.loads(sidecar.read_text(encoding="utf-8"))
        info["metadata"]["replay3d"] = {"format": "srtp-pose-replay-v1"}
        sidecar.write_text(json.dumps(info), encoding="utf-8")
        module = ModuleType("replay3d_data")
        exact = SimpleNamespace(timestamps=time)
        with patch.dict(sys.modules, {"replay3d_data": module}):
            module.load_pose_replay = lambda _: exact
            self.assertIs(load_replay(p).pose, exact)
            module.load_pose_replay = lambda _: SimpleNamespace(timestamps=time + 1)
            fallback = load_replay(p)
        self.assertIsNone(fallback.pose)
        self.assertTrue(fallback.pose_error)
        np.testing.assert_array_equal(fallback.episodes[0].states, states)
        np.testing.assert_array_equal(fallback.episodes[0].actions, actions)

    def test_gap_preserves_source_clock_and_peak_envelope(self):
        original = CLOCK[:6].copy()
        mask, cadence = gap_mask(original)
        np.testing.assert_array_equal(np.flatnonzero(mask), [2])
        raw = playback_times(original, skip_gaps=False)
        skipped = playback_times(original)
        np.testing.assert_array_equal(raw, CLOCK[:6])
        np.testing.assert_array_equal(original, CLOCK[:6])
        self.assertAlmostEqual(skipped[3] - skipped[2], cadence)
        self.assertAlmostEqual(playback_times(original, frame_axis=True)[-1], 5 * cadence)
        y = np.zeros(50000)
        y[15999], y[28614] = 11, -7
        ids = envelope_indices(y, 250)
        self.assertTrue({0, len(y)-1, 15999, 28614}.issubset(set(ids)))
        self.assertLess(len(ids), 800)

    def test_single_frame_and_invalid_shapes(self):
        one = self.root / "single.npz"
        fixture(one, timeline=np.array([4.0]), groups=np.array([0]))
        np.testing.assert_array_equal(load_replay(one).episodes[0].elapsed, [0.])
        bad = self.root / "wrong.npz"
        fixture(bad, timeline=np.array([0., -.1, 1.]), groups=np.array([0, 0, 1]))
        with self.assertRaisesRegex(ValueError, "不倒退"):
            load_replay(bad)


class ReplayQt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "trace.npz"
        fixture(path)
        self.view = EpisodeReplay()
        self.view.resize(1240, 650)
        self.view.load(load_replay(path))
        self.view.show()
        self.app.processEvents()
        self.addCleanup(self.view.close)

    def test_four_groups_cursor_and_episode_switch(self):
        w = self.view
        counts = []
        for i in range(4):
            w.groups.setCurrentIndex(i)
            self.app.processEvents()
            counts.append(w.key_box.count())
        self.assertEqual(counts, [6, 6, 3, 9])
        self.assertEqual(sum(counts), 24)
        w.seek(2)
        self.assertEqual((w.index, w.map.index, w.plot.index), (2, 2, 2))
        self.assertIn("0.100", w.position.text())
        w._select_channels(False)
        self.app.processEvents()
        self.assertFalse(w.plot.trace[-1])
        w._select_channels(True)
        self.app.processEvents()
        self.assertEqual(len(w.plot.trace[-1]), len(GROUPS[3][1]))
        w.episodes.setCurrentIndex(1)
        self.assertEqual((w.episode.key, w.count, w.index), (8, 3, 0))
        w.axes.setCurrentIndex(1)
        w.slider.setValue(2)
        self.assertEqual(w.index, 2)
        self.assertIn("3/3 帧", w.position.text())

    def test_xy_and_plot_gestures_and_control_stop(self):
        w = self.view
        area = w.plot.plot_rect()
        QTest.mouseClick(w.plot, Qt.MouseButton.LeftButton, pos=QPoint(int(area.right()) - 2, int(area.center().y())))
        self.assertEqual(w.index, 5)
        start = QPoint(int(area.center().x()), int(area.center().y()))
        QTest.mousePress(w.plot, Qt.MouseButton.RightButton, pos=start)
        QTest.mouseMove(w.plot, start + QPoint(50, 10))
        QTest.mouseRelease(w.plot, Qt.MouseButton.RightButton, pos=start + QPoint(50, 10))
        self.assertIsNotNone(w.plot.x_view)
        QTest.mouseDClick(w.plot, Qt.MouseButton.LeftButton, pos=start)
        self.assertIsNone(w.plot.x_view)
        w.seek(0); w.toggle()
        self.assertTrue(w.timer.isActive())
        w.hide()
        self.assertFalse(w.timer.isActive())

    def test_3d_view_tracks_original_frame_and_switches_without_losing_2d(self):
        class Surface(QObject):
            failed_render = Signal()

            def __init__(self, pose):
                super().__init__()
                self.pose = pose
                self.indices = []
                self.resets = 0
                self.closed = False

            def make_container(self):
                return QWidget()

            def present(self, index):
                self.indices.append(index)

            def reset_camera(self):
                self.resets += 1

            def dispose(self):
                self.closed = True

        w = self.view
        data = w.data
        self.assertEqual(w.view_choice.currentData(), "2d")
        self.assertFalse(w.view_choice.model().item(0).isEnabled())
        module = ModuleType("desktop_replay3d")
        module.ReplayViewport = Surface
        exact = ReplayData((data.episodes[0],), data.tool, pose=object())
        with patch.dict(sys.modules, {"desktop_replay3d": module}):
            w.load(exact)
            self.app.processEvents()
            surface = w.view3d
            self.assertIsNotNone(surface)
            self.assertEqual(w.view_choice.currentData(), "3d")
            w.seek(3)
            self.assertEqual((w.index, w.map.index, w.plot.index, surface.indices[-1]), (3, 3, 3, 3))
            w._reset_camera()
            self.assertEqual(surface.resets, 1)
            w.view_choice.setCurrentIndex(1)
            w.seek(5)
            self.assertEqual(surface.indices[-1], 3)
            w.view_choice.setCurrentIndex(0)
            self.assertEqual(surface.indices[-1], 5)
            # Loading a different 3D trajectory while its view selector already
            # points to 3D still has to mount the new viewport at frame 0.
            w.load(exact)
            self.app.processEvents()
            new = w.view3d
            self.assertIsNot(new, surface)
            self.assertTrue(surface.closed)
            self.assertEqual(new.indices, [0])
            new.failed_render.emit()
            self.app.processEvents()
            self.assertTrue(new.closed)
            self.assertIn("三维视口未能启动", w.info.text())
            self.assertEqual(w.view_choice.currentData(), "2d")
            w.seek(4)
            self.assertEqual((w.map.index, w.plot.index), (4, 4))
            w.clear()
            self.assertIsNone(w.view3d)

    def test_loop_faster_and_explicit_reload(self):
        w = self.view
        w.seek(1); w._set_bound(0)
        w.seek(4); w._set_bound(1)
        w.speed.setCurrentIndex(w.speed.findData(2))
        w.seek(1)
        w.toggle()
        w.clock = SimpleNamespace(elapsed=lambda: 50)
        w.tick()
        self.assertTrue(w.timer.isActive())
        self.assertTrue(1 <= w.index <= 4)
        start, end = w.bounds
        edge = (w.play_axis[end] - w.origin) / 2 * 1000
        w.clock = SimpleNamespace(elapsed=lambda: edge + 1)
        w.tick()
        self.assertEqual(w.index, end)
        tail = (w.play_axis[end + 1] - w.play_axis[end]) / 2 * 1000
        w.clock = SimpleNamespace(elapsed=lambda: edge + tail + 1)
        w.tick()
        self.assertEqual(w.index, start)
        w.clear()
        self.assertFalse(w.timer.isActive())
        self.assertIsNone(w.episode)


if __name__ == "__main__":
    unittest.main()
