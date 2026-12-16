"""Qt event-path tests for import discovery and workflow routing (fake backend only)."""
from copy import deepcopy
from importlib.util import find_spec
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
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
        self.trajectories = []
        self.inputs = []
        self.requests = []
        self.problem = None
        self.busy = False
        self.state_reads = 0

    def state(self):
        self.state_reads += 1
        return dict(busy=self.busy, records=deepcopy(self.records), trajectories=deepcopy(self.trajectories))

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
        from PySide6.QtCore import QSettings
        self.original_settings(str(Path(self.settings_folder.name) / "test.ini"), QSettings.Format.IniFormat).clear()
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

    def library(self):
        library = self.page._record_library()
        library.resize(630, 500)
        library.show()
        self.addCleanup(library.close)
        self.app.processEvents()
        return library

    def choose(self, library, index, path, *, folder=False):
        method = "getExistingDirectory" if folder else "getOpenFileName"
        with patch.object(self.dialog, method, return_value=path if folder else (path, "")) as choose:
            library.import_menu.actions()[index].trigger()
            choose.assert_called_once()
            self.assertIs(choose.call_args.args[0], library)

    def test_visible_choices_cancel_and_preview_without_switch(self):
        from PySide6.QtCore import Qt
        self.assertFalse(hasattr(self.page, "import_button"))
        old = self.library_samples(1)[-4]
        self.desk.records = [old]
        self.desk.trajectories = [dict(id="runs/user-source.npz", label="未改的原输入",
                                       scene="push", source="keyboard", frames=34, episodes=1)]
        self.page.render(self.desk.state())
        self.page._select(old["id"], remember=True)
        self.page.trajectory.setCurrentIndex(1)
        library = self.library()
        self.assertTrue(library.import_button.isVisible())
        self.assertTrue(library.import_button.isEnabled())
        self.assertEqual([action.data() for action in library.import_menu.actions()],
                         ["record", "trajectory", "dataset", "model"])
        self.assertEqual(library.width(), 630)
        self.assertFalse(library.tree.horizontalScrollBar().maximum())
        recent = self.page.recent[:]
        for index, (kind, path, scope) in enumerate((("record", "record.json", "experiment"),
                ("trajectory", "example.npz", "capture"), ("dataset", "example-dataset", "dataset"),
                ("model", "example.pt", "model"))):
            library.search.setText("会遮住导入新条目的关键词")
            library.filter_actions["tool"]["plate"].trigger()
            self.choose(library, index, path, folder=kind == "dataset")
            self.wait_for(lambda: len(self.desk.records) == index + 2 and not library.import_running)
            key = self.desk.records[0]["id"]
            self.assertEqual(self.desk.inputs[-1], (Path(path), kind))
            self.assertEqual(library.current_group, scope)
            self.assertEqual(library.preview_key, key)
            self.assertEqual(library.tree.currentItem().data(0, Qt.ItemDataRole.UserRole), (key, None))
            self.assertFalse(library.search.text())
            self.assertEqual(set(library.filters.values()), {"all"})
            self.assertIsNone(library.selection)
            self.assertIn("已导入并定位", library.import_note.text())
            self.assertEqual(self.page.selected, old["id"])
            self.assertEqual(self.page.settings.value("experiment/record"), old["id"])
            self.assertEqual(self.page.trajectory.currentData(), "runs/user-source.npz")
            self.assertEqual(self.page.recent, recent)
        chosen = library.preview_key
        self.choose(library, 3, "")
        self.assertEqual(len(self.desk.records), 5)
        self.assertIsNone(library.selection)
        self.assertEqual(library.preview_key, chosen)
        self.assertFalse(self.desk.requests, "Import must not train or run a model automatically")

    def test_model_only_and_dataset_actions(self):
        library = self.library()
        self.choose(library, 3, "example.pt")
        self.wait_for(lambda: library.preview_key is not None and not library.import_running)
        model_id = library.preview_key
        self.assertNotEqual(self.page.selected, model_id)
        library.choose_button.click()
        self.assertEqual(library.selection, (model_id, None))
        self.page.select_record(model_id)
        self.wait_for(lambda: self.page.selected == model_id and not self.window.busy)
        self.assertFalse(self.page.actions["train"].isVisible())
        self.assertFalse(self.page.actions["evaluate"].isVisible())
        self.assertFalse(self.page.trajectory_input.isVisible())
        self.assertIn("没有关联轨迹", self.page.trajectory_info.text())
        self.assertTrue(self.page.actions["rollout"].isVisible())
        self.assertTrue(self.page.actions["rollout"].isEnabled())
        self.assertEqual(self.page.actions["rollout"].text(), "用此模型试跑")
        # Merely viewing a model without a saved run cannot animate it or invoke a job.
        self.assertTrue(self.window.select(3))
        playback = self.window.playback
        self.assertEqual(playback.selected, model_id)
        self.assertFalse(playback.open_button.isEnabled())
        self.assertIn("没有已保存", playback.detail.text())
        self.assertEqual(self.desk.requests, [])
        self.assertTrue(self.window.select(2))
        self.page.actions["rollout"].click()
        self.wait_for(lambda: bool(self.desk.requests) and not self.window.busy)
        self.assertEqual(self.desk.requests[-1], {"action": "rollout", "record_id": model_id})
        library = self.library()
        self.choose(library, 2, "example-dataset", folder=True)
        self.wait_for(lambda: library.preview_key != model_id and not library.import_running)
        self.page.select_record(library.preview_key)
        self.wait_for(lambda: self.page.selected == library.preview_key and not self.window.busy)
        self.assertTrue(self.page.actions["evaluate"].isEnabled())
        self.assertTrue(self.page.actions["train"].isEnabled())
        self.assertEqual(self.page.actions["train"].text(), "GPU 训练")
        self.assertFalse(self.page.actions["rollout"].isVisible())

    def test_import_error_and_busy_keep_modal_recoverable(self):
        library = self.library()
        self.desk.problem = "检查点与项目状态维度不符"
        library.search.setText("保留筛选内容")
        library.filter_actions["tool"]["plate"].trigger()
        self.choose(library, 3, "unsupported.pt")
        self.wait_for(lambda: "检查点与项目状态维度不符" in library.import_note.text())
        self.assertFalse(self.desk.records)
        self.assertTrue(library.import_note.isVisible())
        self.assertTrue(library.import_button.isEnabled())
        self.assertEqual(library.search.text(), "保留筛选内容")
        self.assertEqual(library.filters["tool"], "plate")
        self.desk.busy = True
        self.page.render(self.desk.state())
        with patch.object(self.dialog, "getOpenFileName") as picker:
            library.import_menu.actions()[3].trigger()
            picker.assert_not_called()
        self.assertIn("实验台正忙", library.import_note.text())
        self.desk.busy = False
        self.desk.problem = None
        self.page.render(self.desk.state())
        self.choose(library, 3, "compatible.pt")
        self.wait_for(lambda: "已导入并定位" in library.import_note.text())
        self.assertTrue(library.isVisible())
        self.assertIsNone(library.selection)

    def test_replay_library_shares_import_preview_without_switching(self):
        record = self.library_samples(1)[-4]
        self.desk.records = [record]
        self.page.render(self.desk.state())
        self.page.select_record(record["id"])
        self.assertTrue(self.window.select(3))
        playback = self.window.playback
        self.assertIs(playback.context, self.page.context)
        dialog = playback.library_factory(playback)
        dialog.show()
        self.addCleanup(dialog.close)
        self.app.processEvents()
        self.assertIs(dialog.parent(), playback)
        self.choose(dialog, 3, "replay-source.pt")
        self.wait_for(lambda: bool(dialog.preview_key) and not dialog.import_running and len(self.desk.records) == 2)
        self.assertEqual(dialog.current_group, "model")
        self.assertNotEqual(dialog.preview_key, record["id"])
        self.assertEqual(playback.selected, record["id"])
        self.assertEqual(self.page.settings.value("experiment/record"), record["id"])
        self.assertEqual(self.desk.requests, [])

    def test_pending_import_guards_close_duplicate_and_open(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        old = self.library_samples(1)[-4]
        self.desk.records = [old]
        self.page.render(self.desk.state())
        self.page._select(old["id"], remember=True)
        library = self.library()
        gate = Event()
        real = self.desk.import_artifact

        def delayed(path, kind):
            gate.wait(2)
            return real(path, kind)

        with patch.object(self.desk, "import_artifact", delayed):
            self.choose(library, 3, "compatible.pt")
            try:
                self.assertTrue(library.import_running)
                self.assertFalse(library.import_button.isEnabled())
                self.assertFalse(library.cancel_button.isEnabled())
                self.assertFalse(library.choose_button.isEnabled())
                QTest.keyClick(library.search, Qt.Key.Key_Escape)
                self.assertTrue(library.isVisible())
                self.assertFalse(library.close())
                self.assertTrue(library.isVisible())
                self.assertIsNone(library.selection)
                with patch.object(self.dialog, "getOpenFileName") as duplicate:
                    library.import_menu.actions()[3].trigger()
                    duplicate.assert_not_called()
            finally:
                gate.set()
            self.wait_for(lambda: not library.import_running and len(self.desk.inputs) == 1)
        self.assertEqual(self.page.selected, old["id"])
        self.assertTrue(library.cancel_button.isEnabled())
        self.assertTrue(library.choose_button.isEnabled())
        self.assertIsNone(library.selection)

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

    def test_existing_model_and_original_use_same_read_only_playback(self):
        record = self.library_samples(1)[-4]
        self.desk.records = [record]
        self.page.render(self.desk.state())
        self.page.select_record(record["id"])
        self.wait_for(lambda: self.page.selected == record["id"] and not self.window.busy)
        module = sys.modules["desktop_experiment"]
        self.assertIn(("固定起点试跑是否达标", "未通过"), list(module._metrics(record["results"])))
        self.assertEqual(self.page.actions["rollout"].text(), "用此模型试跑")
        before_reads = self.desk.state_reads
        before_recents = self.page.recent[:]
        self.assertTrue(self.window.select(3))
        playback = self.window.playback
        self.assertIs(playback.context, self.page.context)
        self.assertEqual(playback.selected, self.page.selected)
        self.assertEqual(self.desk.state_reads, before_reads)
        self.assertEqual(self.page.recent, before_recents)
        self.assertEqual([playback.part_box.itemData(i) for i in range(playback.part_box.count())],
                         ["trajectory", "rollout_trajectory"])
        self.assertFalse(playback.view_frame.isVisible(), "Entering the page must not load or play a track")
        self.assertEqual(playback.open_button.text(), "回放实验记录")
        with patch.object(playback, "_load") as load:
            playback.open_button.click()
            load.assert_called_once_with(record, "trajectory")
        playback.part_box.setCurrentIndex(playback.part_box.findData("rollout_trajectory"))
        self.assertEqual(playback.open_button.text(), "回放模型试跑")
        with patch.object(playback, "_load") as load:
            playback.open_button.click()
            load.assert_called_once_with(record, "rollout_trajectory")
        self.assertFalse(self.desk.requests)

    def test_ready_audit_selection_has_one_explicit_evaluate_and_train_action(self):
        key = "20261216-220000-aabbcc10"
        selection = dict(id=key, label="审核选集", status="completed", trajectory="selected.npz",
                         files={}, results={"dataset": {"episodes": 2}}, review_export={"records": []})
        ordinary = dict(id="20261216-220000-aabbcc11", label="旧轨迹", status="completed",
                        trajectory="original.npz", files={}, results={})
        self.desk.records = [selection, ordinary]
        self.page.render(self.desk.state())
        self.page.select_record(key)
        self.assertTrue(self.page.actions["pipeline"].isEnabled())
        self.assertEqual(self.page.actions["pipeline"].text(), "评价 → GPU 训练")
        self.assertEqual(self.page.actions["pipeline"].objectName(), "primary")
        self.assertNotEqual(self.page.actions["evaluate"].objectName(), "primary")
        self.page.select_record(ordinary["id"])
        self.assertEqual(self.page.actions["evaluate"].objectName(), "primary")
        self.assertFalse(self.desk.requests)

    def test_confirming_related_report_opens_exact_product_in_either_page(self):
        key = "20261216-221500-aabbcc12"
        artifact = {"label": "评价报告", "url": f"/api/artifact/{key}/evaluation", "path": "report.json"}
        record = dict(id=key, label="已有实验", status="completed", trajectory="legacy.npz",
                      files={"evaluation": "report.json"}, results={}, artifacts=[artifact])
        self.desk.records = [record]
        self.page.render(self.desk.state())
        library_cls = sys.modules["desktop_records"].RecordLibrary

        def choose_related(dialog):
            dialog.selection = (key, "evaluation")
            return 1

        with patch.object(library_cls, "exec", choose_related), patch.object(self.window, "open_artifact",
                                                                              return_value=True) as open_report:
            self.page.record.click()
            open_report.assert_called_once_with(key, artifact)
            open_report.reset_mock()
            self.assertTrue(self.window.select(3))
            self.window.playback.record_button.click()
            open_report.assert_called_once_with(key, artifact)
        self.assertIs(self.page.context.current, self.window.playback.context.current)
        self.assertFalse(self.desk.requests)

    def test_closing_window_stops_shared_poll_before_pool_shutdown(self):
        context = self.window.experiment_context
        self.assertTrue(context.poll.isActive())
        self.assertTrue(self.window.close())
        self.app.processEvents()
        self.assertFalse(context.poll.isActive())
        self.assertFalse(self.desk.requests)

    def test_capture_and_review_action_labels(self):
        capture = self.window.capture
        capture.tick.stop()
        capture.refresh()
        self.assertEqual(capture.scene_name.text(), "夹爪 · 推物（80 mm 方块）")
        self.assertEqual(capture.scene.text(), "场景与末端")
        self.assertTrue(self.window.select(0))
        capture.scene.click()
        config = capture.scene_dialog
        self.assertTrue(config.isVisible())
        self.assertEqual([config.tabs.tabText(index) for index in range(2)], ["末端配置", "初始位置"])
        self.assertEqual(config.scene_choice.currentData(), "push")
        config.scene_choice.setCurrentIndex(config.scene_choice.findData("grasp"))
        self.assertEqual(config.tool_choice.currentData(), "claw")
        self.assertEqual(self.desk.live_mode, "push", "Drafting a scene must not switch it")
        config.close_button.click()
        self.assertFalse(config.isVisible())
        self.assertFalse(self.desk.requests)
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
        buttons = {button.text() for button in self.window.playback.replay.findChildren(
            sys.modules["desktop_experiment"].QPushButton)}
        self.assertTrue({"取消全选", "清除循环范围"}.issubset(buttons))
