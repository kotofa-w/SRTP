"""Native scene editor and saved-start click-path checks, using the real tool schema."""
from importlib import import_module
from importlib.util import find_spec
import os
from pathlib import Path
import sys
from threading import RLock
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
START_A = "20261216-120000-123456"
START_B = "20261216-121000-654321"
START_NEW = "20261216-122000-123455"


class Worker:
    id = "live-scene-qa"
    exited = False
    record_id = None

    def __init__(self):
        self.starts = [START_A, START_B]
        self.start_names = {START_A: "直线起点", START_B: "靠边起点"}
        self.state = {"phase": "ready", "controller": None}

    def snapshot(self):
        return {"state": dict(self.state)}


@unittest.skipUnless(all(find_spec(name) for name in ("PySide6", "mujoco", "numpy", "OpenGL")),
                     "Needs the native desktop and geometry dependencies")
class SceneConfigQt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        with patch.object(sys, "path", [str(ROOT / "scripts"), str(ROOT / "extension"), *sys.path]):
            import desktop_desk
            import desktop_capture
            import desktop_tool_context
            cls.backend = import_module("experiment-desk")
        cls.desktop = desktop_desk
        cls.capture_class = desktop_capture.CapturePage
        cls.tools = desktop_tool_context
        cls.app = desktop_desk.QApplication.instance() or desktop_desk.QApplication([])
        cls.addClassCleanup(cls.app.setStyleSheet, cls.app.styleSheet())
        cls.app.setStyleSheet(desktop_desk.STYLE)

    def setUp(self):
        real_apply = self.backend.Desk.apply_scene_configuration

        class Desk:
            def __init__(self):
                self.live_mode = "push"
                self.push_tool = "claw"
                self.live = self.live_capture = self.active = None
                self.live_opening = self.closing = False
                self.lock, self.live_lock = RLock(), RLock()
                self.applies = []
                self.requests = []

            def apply_scene_configuration(self, mode, value):
                result = real_apply(self, mode, value)
                self.applies.append(result)
                return result

            def live_action(self, request):
                self.requests.append(request)
                if request["action"] == "save_start":
                    self.live.starts.insert(0, START_NEW)
                    self.live.start_names[START_NEW] = ""
                    return {"start_id": START_NEW}
                if request["action"] == "rename_start":
                    self.live.start_names[request["start_id"]] = request["name"]
                    return {"start_id": request["start_id"]}
                return {"session": {"state": self.live.state}}

        self.desk = Desk()
        self.notes = []

        def submit(work, done, **options):
            done(work())
            return True

        self.capture = self.capture_class(self.desk, submit, self.notes.append)
        self.capture.fresh = lambda: bool(self.desk.live and not self.desk.live.exited)
        self.capture.resize(820, 640)
        self.capture.show()
        self.addCleanup(self.capture.commands.shutdown)
        self.addCleanup(self.capture.close)
        self.app.processEvents()

    def open(self):
        self.capture.refresh()
        self.capture.scene.click()
        self.app.processEvents()
        dialog = self.capture.scene_dialog
        self.assertIsNotNone(dialog)
        self.assertTrue(dialog.isVisible())
        return dialog

    @staticmethod
    def choose(combo, value):
        row = combo.findData(value)
        assert row >= 0
        combo.setCurrentIndex(row)

    def test_cancel_and_apply_real_configuration_without_start(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QScrollArea
        dialog = self.open()
        self.assertEqual(self.capture.scene.text(), "场景与末端")
        self.assertEqual([dialog.tabs.tabText(i) for i in range(2)], ["末端配置", "初始位置"])
        self.assertTrue(dialog.oem_note.isVisible())
        self.assertFalse(dialog.shape_panel.isVisible())
        self.choose(dialog.tool_choice, "compliant")
        self.assertTrue(dialog.shape_panel.isVisible())
        self.assertTrue(dialog.compliance_panel.isVisible())
        old_normal = dialog.contact_normal.text()
        dialog.fields["mount_rpy_deg.2"].setValue(20)
        dialog.fields["width_m"].setValue(103)
        dialog.fields["mass_kg"].setValue(97)
        dialog.fields["stiffness_n_m"].setValue(625)
        self.assertNotEqual(dialog.contact_normal.text(), old_normal)
        self.assertIn("51.50", dialog.contact_area.text())
        self.assertFalse(self.desk.applies)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.tools.resolve_tool(self.desk.push_tool).name, "claw")
        self.assertFalse(self.desk.requests)

        dialog = self.open()
        self.choose(dialog.tool_choice, "compliant")
        dialog.fields["mount_rpy_deg.2"].setValue(20)
        dialog.fields["width_m"].setValue(103)
        dialog.fields["mass_kg"].setValue(97)
        dialog.fields["stiffness_n_m"].setValue(625)
        dialog.advanced_toggle.setChecked(True)
        self.assertTrue(dialog.advanced_panel.isVisible())
        self.assertTrue(dialog.auto_inertia.isChecked())
        before = dialog.fields["inertia_kg_m2.0"].value()
        dialog.fields["mass_kg"].setValue(101)
        self.assertGreater(dialog.fields["inertia_kg_m2.0"].value(), before)
        scroll = dialog.findChild(QScrollArea, "sceneConfigurationScroll")
        self.app.processEvents()
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
        dialog.apply_button.click()
        self.assertEqual(len(self.desk.applies), 1)
        tool = self.tools.resolve_tool(self.desk.push_tool)
        self.assertEqual(tool.name, "compliant")
        self.assertAlmostEqual(tool.width_m, .103)
        self.assertAlmostEqual(tool.mass_kg, .101)
        self.assertEqual(tool.profile.mount_rpy_deg[2], 20)
        self.assertEqual(tool.profile.compliance.stiffness_n_m, 625)
        self.assertIn("已应用", dialog.feedback.text())
        self.assertIsNone(self.desk.live)
        self.assertFalse(self.desk.requests)
        self.assertTrue(self.capture.using_plate())

    def test_grasp_keeps_push_spec_and_live_disables_configuration(self):
        self.desk.push_tool = self.tools.configure_tool(
            "plate", dimensions={"mass_kg": .095}, profile_updates={"mount_xyz_m": [0, .003, 0]}).to_dict()
        old = self.desk.push_tool.copy()
        dialog = self.open()
        self.choose(dialog.scene_choice, "grasp")
        self.assertEqual(dialog.tool_choice.count(), 1)
        self.assertFalse(dialog.tool_choice.isEnabled())
        dialog.apply_button.click()
        self.assertEqual(self.desk.live_mode, "grasp")
        self.assertEqual(self.desk.applies[-1]["tool"]["name"], "claw")
        self.assertEqual(self.desk.push_tool, old)
        self.assertFalse(self.desk.requests)
        dialog.close()
        self.desk.live = Worker()
        dialog = self.open()
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertIn("先关闭仿真", dialog.hint.text())
        dialog.tabs.setCurrentIndex(1)
        self.assertTrue(self.capture.start_choice.isVisible())
        self.assertTrue(self.capture.buttons["save_start"].isEnabled())
        self.desk.live_capture = {"id":"in-session"}
        self.capture.refresh()
        self.assertFalse(self.capture.buttons["save_start"].isEnabled())
        self.assertFalse(self.capture.scene.isEnabled())
        self.assertFalse(self.desk.requests)

    def test_preview_and_selected_start_are_distinct(self):
        self.desk.live = Worker()
        dialog = self.open()
        dialog.tabs.setCurrentIndex(1)
        choice = self.capture.start_choice
        self.choose(choice, START_A)
        self.assertIsNone(self.capture._active_start())
        self.assertFalse(self.desk.requests)
        self.capture.buttons["preview_start"].click()
        self.assertEqual(self.desk.requests[-1]["action"], "reset")
        self.assertEqual(self.desk.requests[-1]["start_id"], START_A)
        self.assertIsNone(self.capture._active_start())
        self.assertFalse(dialog.isVisible())
        dialog = self.open()
        self.assertEqual(dialog.tabs.currentIndex(), 1)
        self.assertEqual(choice.currentData(), START_A)
        self.capture.buttons["apply_start"].click()
        self.assertEqual(self.capture._active_start(), START_A)
        self.assertEqual(len(self.desk.requests), 1)
        self.assertEqual(self.capture.buttons["reset"].text(), "回到起点")
        self.choose(choice, START_B)
        self.assertEqual(self.capture._active_start(), START_A)
        dialog.close()
        dialog = self.open()
        dialog.tabs.setCurrentIndex(1)
        self.assertEqual(choice.currentData(), START_A)
        self.choose(choice, None)
        self.capture.buttons["apply_start"].click()
        self.assertIsNone(self.capture._active_start())
        self.assertEqual(len(self.desk.requests), 1)
        self.assertEqual(self.capture.buttons["reset"].text(), "仅复位")

    def test_existing_save_rename_reset_and_current_position_recording(self):
        self.desk.live = Worker()
        dialog = self.open()
        dialog.tabs.setCurrentIndex(1)
        self.capture.buttons["save_start"].click()
        self.assertEqual(self.capture.start_choice.currentData(), START_NEW)
        self.assertTrue(self.capture.start_editor.isVisible())
        self.assertIsNone(self.capture._active_start())
        self.capture.start_editor.setText("已命名的采集起点")
        self.capture.start_editor.editingFinished.emit()
        self.capture.commands.submit(lambda: None).result(timeout=2)
        self.app.processEvents()
        self.assertEqual(self.capture.start_choice.currentText(), "已命名的采集起点")
        self.assertEqual(self.desk.requests[-1]["action"], "rename_start")
        self.capture.buttons["apply_start"].click()
        dialog.close()
        self.capture.buttons["reset"].click()
        self.assertEqual(self.desk.requests[-1]["start_id"], START_NEW)
        # The real continuation requires a mounted, fresh view. This test
        # verifies the request and does not start a renderer or simulation.
        self.capture.view = SimpleNamespace(
            last_pose=(1, 2), presented=monotonic(), render_error=None,
            camera=None, reset_camera=lambda: None,
            source=SimpleNamespace(generation=1, sample=lambda _: (1, 2)))
        self.capture.action("continue")
        request = next(item for item in self.desk.requests if item["action"] == "start_and_control")
        self.assertNotIn("start_id", request)

    def test_invalid_inertia_shows_error_and_retains_scene(self):
        dialog = self.open()
        self.choose(dialog.tool_choice, "plate")
        dialog.advanced_toggle.setChecked(True)
        dialog.auto_inertia.setChecked(False)
        for i, value in enumerate((100, 1, 1)):
            dialog.fields[f"inertia_kg_m2.{i}"].setValue(value)
        dialog.apply_button.click()
        self.assertIn("主惯量", dialog.feedback.text())
        self.assertFalse(self.desk.applies)
        self.assertEqual(self.tools.resolve_tool(self.desk.push_tool).name, "claw")
        dialog.auto_inertia.setChecked(True)
        dialog.apply_button.click()
        self.assertEqual(self.tools.resolve_tool(self.desk.push_tool).name, "plate")


if __name__ == "__main__":
    unittest.main()
