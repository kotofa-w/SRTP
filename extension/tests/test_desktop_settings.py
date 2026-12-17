"""Actual Qt widgets and isolated user settings; no runtime renderer or experiment access."""
import os
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if not all(find_spec(name) for name in ("PySide6", "mujoco", "OpenGL", "numpy", "psutil")):
    raise unittest.SkipTest("Requires native Qt dependencies")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "extension")]
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import desktop_desk
import desktop_experiment
import desktop_render_backend as render_backend
from desktop_experiment_state import RECORD_KEY, RECENT_KEY, RecordContext
from desktop_settings import RENDER_MODE_KEY, RESTORE_RECORD_KEY, Values, WorkbenchPreferences


class DeskStub:
    live = live_capture = active = None
    push_tool = "claw"

    def __init__(self):
        self.requests = []
        self.review = SimpleNamespace(state=lambda: dict(sessions=[], exports=[], busy=False))

    def state(self):
        return dict(busy=False, records=[], trajectories=[])

    def start(self, request):
        self.requests.append(request)
        raise AssertionError("settings must never start work")


class NativeSettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(desktop_desk.STYLE)

    def setUp(self):
        folder = TemporaryDirectory(prefix="srtp-settings-ui-")
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "isolated.ini")
        self.store = QSettings(self.path, QSettings.Format.IniFormat)
        self.prefs = WorkbenchPreferences(self.store)
        self.status = dict(requested="auto", renderer=None, cpu_supported=False)
        replace = patch.object(desktop_experiment, "QSettings", return_value=self.store)
        replace.start()
        self.addCleanup(replace.stop)
        self.desk = DeskStub()
        self.window = desktop_desk.Window(
            self.desk, preferences=self.prefs, render_status=lambda: self.status.copy())
        self.addCleanup(self.window.close)
        self.window.resize(1260, 820)
        self.window.show()
        self.app.processEvents()
        self.settings = self.window.settings_page

    def _open(self):
        self.window.settings_button.click()
        self.app.processEvents()
        self.assertIs(self.window.pages.currentWidget(), self.settings)

    def test_native_gear_above_exit_tab_activation_history_and_narrow_order(self):
        window = self.window
        gear = window.settings_button
        exit_button = window.exit_button
        self.assertEqual(window.menu.indexOf(gear) + 1, window.menu.indexOf(exit_button))
        self.assertLess(gear.geometry().bottom(), exit_button.geometry().top())
        self.assertEqual(gear.accessibleName(), "设置")
        self.assertFalse(gear.icon().isNull())
        self.assertEqual(gear.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        gear.setFocus()
        QTest.keyClick(gear, Qt.Key.Key_Space)
        self.assertIs(window.pages.currentWidget(), self.settings)
        self.assertTrue(gear.isChecked())
        window.navigate(-1)
        self.assertIs(window.pages.currentWidget(), window.capture)
        self.assertFalse(gear.isChecked())
        window.navigate(1)
        self.assertIs(window.pages.currentWidget(), self.settings)
        window.resize(820, 650)
        self.app.processEvents()
        self.assertEqual(window.width(), 820)
        self.assertLess(gear.geometry().right(), exit_button.geometry().left())
        self.assertEqual(gear.accessibleName(), "设置")
        self.assertTrue(self.settings.apply.isVisible())

    def test_only_save_persists_and_in_process_renderer_stays_unchanged(self):
        self._open()
        page = self.settings
        self.assertEqual(self.prefs.read(), Values())
        self.assertIn("尚未检测", page.renderer.text())
        self.assertFalse(page.mode.model().item(page.mode.findData("cpu")).isEnabled())
        changed_mode = "auto" if Values().render_mode == "rtx" else "rtx"
        page.mode.setCurrentIndex(page.mode.findData(changed_mode))
        page.restore.setChecked(False)
        self.assertTrue(page.apply.isEnabled())
        self.assertEqual(self.prefs.read(), Values())
        self.assertIn("自动", page.active_request.text())
        page.apply.click()
        reread = WorkbenchPreferences(QSettings(self.path, QSettings.Format.IniFormat))
        self.assertEqual(reread.read(), Values(changed_mode, False))
        self.assertIn("重新启动", page.feedback.text())
        self.assertIn("自动", page.active_request.text())
        self.assertFalse(page.apply.isEnabled())
        self.assertEqual(self.desk.requests, [])
        page.reset.click()
        self.assertEqual(reread.read(), Values(changed_mode, False))
        page.apply.click()
        self.assertEqual(reread.read(), Values())

    def test_available_cpu_can_be_saved_then_detected_only_on_restart(self):
        self._open()
        self.status.update(requested="rtx", cpu_supported=True)
        page = self.settings
        page.refresh()
        choice = page.mode.findData("cpu")
        self.assertTrue(page.mode.model().item(choice).isEnabled())
        page.mode.setCurrentIndex(choice)
        page.apply.click()
        self.assertEqual(WorkbenchPreferences(QSettings(
            self.path, QSettings.Format.IniFormat)).read().render_mode, "cpu")
        self.assertIn("RTX", page.active_request.text())
        self.assertIn("尚未检测", page.renderer.text())
        with patch.object(render_backend, "cpu_available", return_value=True):
            startup = render_backend.configure_renderer(self.prefs.read().render_mode)
            self.assertEqual((startup["requested"], startup["launch"], startup["effective"]),
                             ("cpu", "cpu", "pending"))
            actual = render_backend.record_context("Mesa", "llvmpipe CPU", "4.5")
            self.assertEqual(actual["effective"], "software")
            self.assertIn("实际 MuJoCo", actual["reason"])
        render_backend.configure_renderer("auto")

    def test_status_is_device_not_requested_mode_and_refreshes(self):
        self._open()
        page = self.settings
        self.status.update(requested="rtx", renderer="Mesa llvmpipe",
                           reason="没有检测到 RTX。")
        page.refresh()
        self.assertIn("RTX", page.active_request.text())
        self.assertIn("llvmpipe", page.renderer.text())
        self.assertIn("没有检测到 RTX", page.backend_notice.text())
        self.window.capture.view = SimpleNamespace(render_error="GPU context init failed")
        page.refresh()
        self.assertIn("未初始化成功", page.renderer.text())
        self.assertNotIn("llvmpipe", page.renderer.text())
        self.window.capture.view = None

    def test_active_recording_blocks_navigation_and_saves(self):
        self.desk.live_capture = "sample"
        self.window.settings_button.click()
        self.assertIs(self.window.pages.currentWidget(), self.window.capture)
        self.assertIn("结束并保存", self.window.message.text())
        self.assertFalse(self.window.settings_button.isChecked())
        self.desk.live_capture = None
        self._open()
        changed_mode = "auto" if Values().render_mode == "rtx" else "rtx"
        self.settings.mode.setCurrentIndex(self.settings.mode.findData(changed_mode))
        self.desk.active = "background-job"
        self.settings._save()
        self.assertEqual(self.prefs.read(), Values())
        self.settings.refresh()
        self.assertFalse(self.settings.apply.isEnabled())
        self.desk.active = None

    def test_records_optout_keeps_existing_recent_history_and_current_selection(self):
        self.store.setValue(RECORD_KEY, "old")
        self.store.setValue(RECENT_KEY, ["old", "older"])
        self.prefs.write(Values("auto", False))
        context = RecordContext(self.desk, lambda *_a, **_kw: False, settings=self.store)
        self.assertIsNone(context.selection_pending)
        self.assertEqual(context.recent, ("old", "older"))
        context.apply_snapshot(dict(records=[dict(id="new")], trajectories=[]))
        context.select_record("new")
        self.assertEqual(context.selected, "new")
        self.assertEqual(self.store.value(RECORD_KEY), "old")
        self.assertEqual(context.recent, ("new", "old", "older"))

    def test_invalid_mode_is_safe_default_and_write_failure_stays_a_draft(self):
        self.store.setValue(RENDER_MODE_KEY, "made-up")
        self.store.setValue(RESTORE_RECORD_KEY, "off")
        self.assertEqual(self.prefs.read(), Values(Values().render_mode, False))
        with self.assertRaises(ValueError):
            self.prefs.write(Values("invalid", True))
        self._open()
        changed_mode = "auto" if Values().render_mode == "rtx" else "rtx"
        self.settings.mode.setCurrentIndex(self.settings.mode.findData(changed_mode))
        with patch.object(self.prefs, "write", side_effect=OSError("示例权限错误")):
            self.settings.apply.click()
        self.assertIn("未保存", self.settings.feedback.text())
        self.assertTrue(self.settings.apply.isEnabled())


class RendererPreferenceTest(unittest.TestCase):
    def tearDown(self):
        render_backend.configure_renderer("auto")

    def test_preferred_rtx_is_not_reported_before_actual_context(self):
        with (patch.object(render_backend.sys, "platform", "win32"),
              patch.object(render_backend, "cpu_available", return_value=False),
              patch.dict(render_backend.os.environ, {})):
            pending = render_backend.configure_renderer("rtx")
            self.assertEqual(render_backend.os.environ["QT_OPENGL"], "desktop")
        self.assertEqual(pending["requested"], "rtx")
        self.assertEqual(pending["effective"], "pending")
        self.assertIsNone(pending["renderer"])
        actual = render_backend.record_context("Mesa", "llvmpipe", "4.5")
        self.assertEqual(actual["effective"], "software")
        self.assertIn("未取得可验证的 RTX", actual["reason"])
        actual = render_backend.record_context("NVIDIA Corporation", "NVIDIA GeForce RTX 5060 Laptop GPU", "4.6")
        self.assertEqual(actual["effective"], "rtx")
        self.assertIn("实际 MuJoCo 三维视口确认", actual["reason"])

    def test_unsupported_saved_cpu_is_reported_as_auto_fallback_not_cpu(self):
        with (patch.object(render_backend, "cpu_available", return_value=False),
              patch.dict(render_backend.os.environ, {})):
            previous = render_backend.os.environ.get("QT_OPENGL")
            status = render_backend.configure_renderer("cpu")
            self.assertEqual(previous, render_backend.os.environ.get("QT_OPENGL"))
        self.assertEqual((status["requested"], status["launch"], status["effective"]),
                         ("cpu", "auto", "pending"))
        self.assertIn("本次启动使用自动", status["reason"])
        render_backend.record_context_failure()
        result = render_backend.renderer_status()
        self.assertEqual(result["effective"], "error")
        self.assertIsNone(result["renderer"])
