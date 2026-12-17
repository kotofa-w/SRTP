"""Exercise actual Qt painting with a controlled worker and no simulation controls."""
import os
from importlib.util import find_spec
from pathlib import Path
import sys
from time import perf_counter
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if not all(find_spec(name) for name in ("PySide6", "mujoco")):
    raise unittest.SkipTest("Requires native Qt dependencies")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from desktop_cpu_view import CpuLiveViewport, CpuReplayViewport, HEIGHT, WIDTH
from desktop_render_backend import configure_renderer


class Worker(QObject):
    image_ready = Signal(object, object)
    failed = Signal(str)

    def __init__(self, model, parent):
        super().__init__(parent)
        self.identity = dict(vendor="Mesa", renderer="llvmpipe CPU", version="4.5")
        self.available = False
        self.pending = None
        self.count = self.disposals = 0

    def start(self):
        self.available = True

    def send(self, frame, source_time, camera):
        self.available = False
        self.pending = frame[0], source_time
        self.count += 1
        return True

    def finish(self, image):
        self.available = True
        self.image_ready.emit(self.pending, image)
        self.pending = None

    def dispose(self):
        self.available = False
        self.disposals += 1


class Source:
    model = generation = 0

    def __init__(self):
        self.record(1)

    def record(self, seq, *, age=0):
        self.received = perf_counter() - age
        self.latest = (self.generation, seq, seq / 60, [])

    def sample(self, _):
        return self.latest if self.latest[0] >= self.generation else None


class CpuViewportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        configure_renderer('auto')
        self.image = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
        self.image.fill(0xffa9d4ee)

    def show(self, view):
        view.resize(700, 500)
        view.show()
        self.app.processEvents()
        self.addCleanup(view.close)
        self.addCleanup(view.dispose)
        return view

    def test_live_becomes_fresh_only_after_new_pose_was_painted(self):
        source = Source()
        view = self.show(CpuLiveViewport(source, worker_class=Worker))
        with patch('desktop_cpu_view.record_context') as report:
            view._request()
            self.assertFalse(view.frame_fresh())
            view.worker.finish(self.image)
            self.assertFalse(view.frame_fresh(), 'receiving JPEG is not presentation')
            report.assert_not_called()
            view.grab()  # Qt actually calls paintEvent
            self.assertTrue(view.frame_fresh())
            report.assert_called_once()
        old_paint = view.presented
        view.reset_camera()
        view._request()
        view.worker.finish(self.image)
        view.grab()
        self.assertEqual(view.presented, old_paint, 'camera redraw cannot refresh a pose')
        self.assertEqual(view.last_pose, (0, 1))

    def test_one_inflight_uses_latest_and_rejects_prior_generation(self):
        source = Source()
        view = self.show(CpuLiveViewport(source, worker_class=Worker))
        view._request()
        source.generation = 1
        source.record(3)
        view._request()
        self.assertEqual(view.worker.count, 1)
        view.worker.finish(self.image)
        view.grab()
        self.assertFalse(view.frame_fresh())
        self.assertIsNone(view.last_pose)
        source.record(4)
        view._request()
        self.assertEqual(view.worker.pending[0], (1, 4))
        view.worker.finish(self.image)
        view.grab()
        self.assertTrue(view.frame_fresh())
        source.generation = 2
        self.assertFalse(view.frame_fresh())
        view._request()
        self.assertIsNone(view.image)

    def test_late_reply_or_late_paint_cannot_refresh_control(self):
        source = Source()
        view = self.show(CpuLiveViewport(source, worker_class=Worker))
        view._request()
        token, started = view.worker.pending
        view.worker.pending = token, started - .7
        view.worker.finish(self.image)
        view.grab()
        self.assertFalse(view.frame_fresh())
        self.assertIsNone(view.last_pose)
        source.record(2)
        view._request()
        view.worker.finish(self.image)
        with patch('desktop_cpu_view.perf_counter', return_value=perf_counter() + .7):
            view.grab()
        self.assertFalse(view.frame_fresh())
        self.assertIsNone(view.last_pose)

    def test_replay_never_displays_stale_scrub_under_current_time(self):
        sample = SimpleNamespace(model=object(), timestamps=list(range(50)), frame=lambda _: [])
        view = self.show(CpuReplayViewport(sample, worker_class=Worker))
        view.present(2, playing=True)
        view._request()
        view.present(5, playing=True)
        view.worker.finish(self.image)
        view.grab()
        self.assertEqual(view.presented_index, 2)
        self.assertIn("第 3 帧", view._caption())
        view._request()
        view.present(25)
        view.worker.finish(self.image)
        view.grab()
        self.assertFalse(view._image_current())
        view._request()
        view.worker.finish(self.image)
        view.grab()
        self.assertEqual(view.presented_index, 25)
        self.assertTrue(view._image_current())
        self.assertIn("第 26 帧", view._caption())
        view.dispose()
        view.dispose()
        self.assertEqual(view.worker.disposals, 1)

    def test_discarded_replay_reply_is_retryable_after_scrub_back(self):
        sample = SimpleNamespace(model=object(), timestamps=list(range(50)), frame=lambda _: [])
        view = self.show(CpuReplayViewport(sample, worker_class=Worker))
        view.present(8)
        view._request()
        view.present(30)
        view.worker.finish(self.image)
        self.assertIsNone(view.presented_index)
        view.present(8)
        view._request()
        self.assertEqual(view.worker.pending[0], 8)
        view.worker.finish(self.image)
        view.grab()
        self.assertEqual(view.presented_index, 8)

    def test_jpeg_round_trip_uses_supported_qt_decoder(self):
        jpeg = QByteArray()
        output = QBuffer(jpeg)
        output.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(self.image.save(output, "JPEG"))
        result = QImage.fromData(bytes(jpeg), "JPEG")
        self.assertEqual((result.width(), result.height()), (WIDTH, HEIGHT))
