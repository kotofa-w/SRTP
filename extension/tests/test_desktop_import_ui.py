"""Qt event-path tests for import discovery and workflow routing (fake backend only)."""
from copy import deepcopy
from importlib.util import find_spec
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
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
        self.assertFalse(self.page.trajectory_input.isVisible())
        self.assertIn("没有关联轨迹", self.page.trajectory_info.text())
        self.assertTrue(self.page.actions["rollout"].isVisible())
        self.assertTrue(self.page.actions["rollout"].isEnabled())
        self.assertEqual(self.page.actions["rollout"].text(), "用此模型试跑")
        self.assertEqual(self.page.model_replay.text(), "回放模型试跑")
        self.assertTrue(self.page.model_replay.isVisible())
        self.assertFalse(self.page.model_replay.isEnabled())
        self.assertIn("先用此模型试跑", self.page.model_replay.toolTip())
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

    @staticmethod
    def library_samples(n=1200):
        rows = [
            dict(id=f"20261214-210000-{i:08d}", label="键盘采集 2026-12-14 21:00", source="keyboard",
                 saved_at="2026-12-14T21:00:00", created_at="2026-12-14T21:00:00",
                 status="completed", live_session_id="live-many", trajectory=f"runs/capture-{i}.npz",
                 files={}, results={}) for i in range(n)
        ]
        rows[0]["label"] += " · 尾部旧轨迹"
        legacy = dict(id="20261213-210000-abc01234", label="旧版试采", saved_at="2026-12-13T21:00:00",
                      status="completed", trajectory="old/legacy.npz", files={}, results={})
        selection = dict(id="20261216-211000-abcd1234", label="多初态推物 · 模拟 44+40", source="scripted",
                         scene="push", created_at="2026-12-16T21:10:00", status="completed",
                         tool={"name": "plate"}, trajectory="combined.npz",
                         files={"model": "bc.pt", "rollout_trajectory": "rollout.npz",
                                "rollout": "rollout.json"},
                         results={"training": {}, "rollout": {"auto_stop": {"task_passed": False}}},
                         review_export={"records": [dict(id=rows[0]["id"], label=rows[0]["label"]),
                                                    dict(id="missing-source", label="已迁出的原回合")]})
        model = dict(id="20261216-210000-abcd7890", label="多初态推物 · 模拟 44+40", source="imported",
                     created_at="2026-12-16T21:00:00", status="completed", tool={"name": "plate"},
                     files={"model": "imported/model.pt"}, results={}, imported={"kind": "model"})
        dataset = dict(id="20261216-210001-abcd7891", label="LeRobot 数据集", status="completed",
                       trajectory="imported/trajectory.npz", files={}, results={},
                       imported={"kind": "dataset"})
        unknown = dict(id="20261216-210002-abcd7892", label="回合选集 · 标题不能作为来源证据", status="completed",
                       trajectory="imported/unknown.npz", files={}, results={}, imported={"kind": "record"})
        return rows + [legacy, selection, model, dataset, unknown]

    def catalog(self, current=None, recent=()):
        module = sys.modules["desktop_records"]
        status = sys.modules["desktop_experiment"]._status
        dialogue = module.RecordLibrary(self.window, self.library_samples(), current=current,
                                        recent=recent, status_text=status)
        self.addCleanup(dialogue.close)
        return dialogue

    def test_catalog_large_results_and_exact_identity(self):
        dialog = self.catalog()
        catalog = dialog.catalog
        cap = catalog.matches(group="capture")
        self.assertEqual(len(cap), 1201)
        self.assertEqual(sum(x.subgroup == "native:live-many" for x in cap), 1200)
        self.assertEqual(sum(x.subgroup.startswith("date:") for x in cap), 1)
        duplicates = catalog.matches("多初态推物")
        self.assertEqual({x.group for x in duplicates}, {"experiment", "model"})
        self.assertEqual(len({x.key for x in duplicates}), 2)
        self.assertEqual(len(catalog.matches(capability="model", tool="plate")), 2)
        tried = catalog.matches(capability="trial", tool="plate", status="unmet")
        self.assertEqual(len(tried), 1)
        related = catalog.related(tried[0])
        self.assertTrue(any(key == cap[-2].key for _, key, detail in related if not detail))
        self.assertIn(("来源回合 · 已迁出的原回合（原记录未入库）", None, None), related)
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        dialog.resize(630, 490)
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.current_group, "experiment")
        dialog.nav_buttons["capture"].click()
        self.assertIn("1201 个回合", dialog.note.text())
        self.assertEqual(dialog.tree.topLevelItemCount(), 2)
        self.assertFalse(dialog.more.isVisible())
        session = dialog.tree.topLevelItem(0)
        self.assertEqual(session.data(0, int(Qt.ItemDataRole.UserRole) + 1), "native:live-many")
        self.assertIn("未记录会话", dialog.tree.topLevelItem(1).text(0))
        QTest.mouseClick(dialog.tree.viewport(), Qt.MouseButton.LeftButton,
                         pos=dialog.tree.visualItemRect(session).center())
        self.assertEqual(dialog.session, "native:live-many")
        self.assertIsNone(dialog.selection)
        self.assertEqual(dialog.tree.topLevelItemCount(), 200)
        self.assertTrue(dialog.more.isVisible())
        dialog.more.click()
        self.assertEqual(dialog.tree.topLevelItemCount(), 400)
        dialog.search.setText("尾部旧轨迹")
        QTest.qWait(140)
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        self.assertEqual(dialog.tree.topLevelItem(0).data(0, Qt.ItemDataRole.UserRole)[0],
                         "20261214-210000-00000000")
        dialog.back.click()
        self.assertIsNone(dialog.session)
        dialog.search.clear()
        QTest.qWait(140)
        self.assertEqual(dialog.tree.topLevelItemCount(), 2)
        self.assertFalse(self.desk.requests)

    def test_catalog_keyboard_and_current_restore(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        dialog = self.catalog(current="20261216-211000-abcd1234",
                              recent=("20261216-211000-abcd1234", "20261216-210000-abcd7890",
                                      "20261216-211000-abcd1234", "nonexistent"))
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.current_group, "recent")
        self.assertEqual(dialog.tree.topLevelItemCount(), 2)
        self.assertTrue(dialog.tree.topLevelItem(0).text(0).startswith("当前 · "))
        dialog.search.setText("20261214-210000-00000000")
        QTest.keyClick(dialog.search, Qt.Key.Key_Return)
        self.assertIsNone(dialog.selection, "Searching must not change the active record")
        self.assertTrue(dialog.tree.hasFocus())
        self.assertTrue(dialog.choose_button.isEnabled())
        QTest.keyClick(dialog.tree, Qt.Key.Key_Return)
        self.assertEqual(dialog.selection, ("20261214-210000-00000000", None))
        dialog = self.catalog()
        dialog.show()
        dialog.search.setText("无匹配记录xyz")
        QTest.qWait(180)
        self.assertFalse(dialog.choose_button.isEnabled())
        QTest.keyClick(dialog.search, Qt.Key.Key_Escape)
        self.assertIsNone(dialog.selection)

    def test_sidebar_scope_filters_and_detail_open(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        dialog = self.catalog()
        dialog.resize(630, 495)
        dialog.show()
        self.app.processEvents()
        self.assertEqual([button.accessibleName() for button in dialog.nav_buttons.values()],
                         ["最近使用", "全部记录", "实验与选集", "采集会话", "独立数据集", "独立模型"])
        self.assertFalse(dialog.choose_button.isEnabled())
        self.assertFalse(dialog.clear_filters.isVisible())
        dialog.nav_buttons["model"].click()
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        self.assertEqual(dialog.tree.topLevelItem(0).data(0, Qt.ItemDataRole.UserRole)[0],
                         "20261216-210000-abcd7890")
        dialog.nav_buttons["dataset"].click()
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        self.assertEqual(dialog.tree.topLevelItem(0).text(0), "LeRobot 数据集")
        dialog.search.setText("多初态")
        QTest.qWait(140)
        self.assertEqual(dialog.tree.topLevelItemCount(), 0)
        self.assertTrue(dialog.empty_panel.isVisible())
        self.assertEqual(dialog.empty_title.text(), "没有匹配的记录")
        self.assertEqual(dialog.clear_search_and_filters.text(), "清除搜索")
        dialog.filter_actions["tool"]["plate"].trigger()
        self.assertEqual(dialog.clear_search_and_filters.text(), "清除搜索和筛选")
        dialog.clear_search_and_filters.click()
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        self.assertFalse(dialog.empty_panel.isVisible())
        dialog.search.setText("多初态")
        dialog.nav_buttons["all"].click()
        self.assertEqual(dialog.tree.topLevelItemCount(), 2)
        module = sys.modules["desktop_records"]
        self.assertTrue(all("编号" in dialog.tree.topLevelItem(i).data(0, module.META_ROLE) for i in range(2)))
        dialog.filter_actions["capability"]["trial"].trigger()
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        self.assertTrue(dialog.clear_filters.isVisible())
        dialog.nav_buttons["experiment"].click()
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        dialog.clear_filters.click()
        self.assertFalse(dialog.clear_filters.isVisible())
        entry = dialog.tree.topLevelItem(0)
        QTest.mouseClick(dialog.tree.viewport(), Qt.MouseButton.LeftButton,
                         pos=dialog.tree.visualItemRect(entry).center())
        self.assertEqual(self.page.selected, "")
        self.assertIsNone(dialog.selection)
        self.assertTrue(dialog.choose_button.isEnabled())
        self.assertEqual(dialog.tree.horizontalScrollBar().maximum(), 0)
        self.assertFalse(dialog.detail_frame.isVisible())
        dialog.details_toggle.click()
        self.app.processEvents()
        self.assertTrue(dialog.detail_frame.isVisible())
        self.assertEqual(dialog.width(), 630)
        self.assertTrue(dialog.details.isVisible())
        self.assertEqual(dialog.details.horizontalScrollBar().maximum(), 0)
        links = [dialog.details.topLevelItem(i) for i in range(dialog.details.topLevelItemCount())]
        self.assertTrue(any("原记录未入库" in node.text(0) and node.data(0, Qt.ItemDataRole.UserRole) is None
                            for node in links))
        model = next(node for node in links if node.text(0) == "BC 模型")
        dialog.details.setCurrentItem(model)
        self.assertIsNone(dialog.selection)
        QTest.keyClick(dialog.details, Qt.Key.Key_Return)
        self.assertEqual(dialog.selection, ("20261216-211000-abcd1234", "model"))
        self.assertFalse(self.desk.requests)

    def test_page_does_not_select_latest_on_refresh_and_persists_only_explicit(self):
        self.desk.records = self.library_samples(3)
        self.page.settings.remove("experiment/record")
        self.page.settings.remove("experiment/recent-records")
        self.page.render(self.desk.state())
        self.assertEqual(self.page.selected, "")
        self.assertTrue(self.page.trajectory_input.isVisible())
        self.assertEqual(self.page.record.text(), "打开记录库…")
        self.assertFalse(self.page.record_current.isVisible())
        self.assertEqual(self.page.actions["trial"].text(), "在独立窗口试录")
        chosen = "20261216-211000-abcd1234"

        def activate(dialog):
            dialog.selection = (chosen, None)
            return 1

        with patch.object(sys.modules["desktop_records"].RecordLibrary, "exec", activate):
            self.page.record.click()
        self.assertEqual(self.page.selected, chosen)
        self.assertEqual(self.page.settings.value("experiment/record"), chosen)
        self.assertFalse(self.page.trajectory_input.isVisible())
        self.assertTrue(self.page.record_current.isVisible())
        self.assertEqual(self.page.record.text(), "切换记录…")
        self.assertEqual(self.page.record_current.text(), "当前：多初态推物 · 模拟 44+40")
        latest = dict(self.desk.records[-1], id="20261217-000000-12345678")
        self.desk.records.insert(0, latest)
        self.page.render(self.desk.state())
        self.assertEqual(self.page.selected, chosen)
        with patch.object(sys.modules["desktop_records"].RecordLibrary, "exec", lambda dialog: 0):
            self.page.record.click()
        self.assertEqual(self.page.selected, chosen)
        self.page.new_button.click()
        self.assertEqual(self.page.selected, "")
        self.assertEqual(self.page.record.text(), "打开记录库…")
        self.assertFalse(self.page.record_current.isVisible())
        self.assertIn(chosen, self.page.recent)
        self.assertTrue(self.page.trajectory_input.isVisible())
        self.assertFalse(self.desk.requests)

    def test_existing_trial_names_and_replay_appears_only_once_available(self):
        record = self.library_samples(1)[-4]
        self.desk.records = [record]
        self.page.render(self.desk.state())
        self.page.select_record(record["id"])
        self.wait_for(lambda: self.page.selected == record["id"] and not self.window.busy)
        self.assertTrue(self.page.model_replay.isEnabled())
        self.assertEqual(self.page.status.text(), "试跑已完成")
        module = sys.modules["desktop_experiment"]
        self.assertIn(("固定起点试跑是否达标", "未通过"), list(module._metrics(record["results"])))
        self.assertEqual(self.page.actions["rollout"].text(), "用此模型试跑")
        self.assertEqual(self.page.model_replay.text(), "回放模型试跑")
        self.assertEqual(self.page.detail.findChild(sys.modules["desktop_experiment"].QPushButton,
                                                  "record_product_trajectory").text(), "回放实验记录")
        with patch.object(self.page, "_replay") as replay:
            self.page.model_replay.click()
        replay.assert_called_once_with(self.page.records[record["id"]], True)
        self.assertFalse(self.desk.requests)


    def test_capture_and_review_action_labels(self):
        capture = self.window.capture
        capture.tick.stop()
        capture.refresh()
        self.assertEqual(capture.scene_name.text(), "夹爪 · 推物（80 mm 方块）")
        self.assertEqual(capture.scene.text(), "切换到夹持（30 mm 方块）")
        self.assertEqual(capture.buttons["continue"].text(), "从当前位置录新一段")
        self.assertEqual(capture.buttons["replay"].text(), "回看")
        self.desk.live = SimpleNamespace(exited=False, record_id=None,
                                         snapshot=lambda: {"state": {"phase": "ready"}})
        try:
            capture.refresh()
            self.assertEqual(capture.buttons["replay"].text(), "关闭仿真并回看")
        finally:
            self.desk.live = None
        capture.refresh()
        self.assertEqual(capture.buttons["replay"].text(), "回看")

        review = self.window.pages.widget(1)
        self.assertEqual(review.custom.text(), "选择要导出的回合")
        self.assertEqual(review.export.text(), "导出所有已保留回合（0）")
        review.sessions = {"session-label-test": {"records": []}}
        review.update_selection()
        review.custom.click()
        self.assertEqual(review.custom.text(), "退出回合选择")
        self.assertEqual(review.export.text(), "导出已选回合（0）")
        buttons = {button.text() for button in review.replay.findChildren(
            sys.modules["desktop_experiment"].QPushButton)}
        self.assertTrue({"取消全选", "清除循环范围"}.issubset(buttons))
