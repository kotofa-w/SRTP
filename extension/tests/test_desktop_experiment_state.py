"""Regression of one native source model across the new page boundaries."""
import os
from pathlib import Path
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from PySide6.QtWidgets import QApplication
from desktop_experiment_state import (
    RecordContext, RECORD_KEY, RECENT_KEY, replay_products, training_actions,
)


class MemorySettings:
    def __init__(self, values=None):
        self.values = values or {}
        self.writes = []
    def value(self, key, default=None):
        return self.values.get(key, default)
    def setValue(self, key, value):
        self.writes.append((key, value))
        self.values[key] = value


def row(key, **values):
    return dict(id=key, status="completed", files={}, results={}, **values)


def snapshot(*records, busy=False):
    return dict(records=list(records), trajectories=[{"id": "recorded.npz"}], busy=busy, error=None)


class QueuedDesk:
    def __init__(self):
        self.queue, self.starts, self.reads = [], [], 0
        self.value = snapshot()
    def state(self):
        self.reads += 1
        if isinstance(self.value, Exception):
            raise self.value
        return self.value
    def start(self, request):
        self.starts.append(request)
        raise AssertionError("reading and selecting may not submit a Desk job")
    def submit(self, work, done, quiet=False):
        self.queue.append((work, done, quiet))
        return True
    def resolve(self):
        work, done, quiet = self.queue.pop(0)
        assert quiet
        done(work())


class RecordContextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_one_snapshot_and_current_without_implicit_writes(self):
        desk, preferences = QueuedDesk(), MemorySettings({RECORD_KEY: "a", RECENT_KEY: ["a", "a"]})
        ctx = RecordContext(desk, desk.submit, preferences)
        views = [[], []]
        for events in views:
            ctx.changed.connect(lambda events=events: events.append(ctx.selected))
        ctx.set_active(True)
        self.assertTrue(ctx.poll.isActive())
        ctx.set_active(True)
        self.assertFalse(ctx.refresh())
        self.assertEqual(len(desk.queue), 1)
        desk.value = snapshot(row("a"), row("b"))
        desk.resolve()
        self.assertEqual(ctx.current["id"], "a")
        self.assertEqual(ctx.recent, ("a",))
        self.assertEqual(views, [["a"], ["a"]])
        self.assertFalse(preferences.writes)
        ctx.refresh()
        desk.resolve()
        self.assertEqual(views, [["a"], ["a"]])
        ctx.select_record("b")
        self.assertEqual(ctx.current["id"], "b")
        self.assertEqual(views, [["a", "b"], ["a", "b"]])
        self.assertEqual(preferences.writes, [(RECORD_KEY, "b"), (RECENT_KEY, ["b", "a"])])
        ctx.select_record("b")
        self.assertEqual(len(preferences.writes), 2)
        ctx.set_active(False)
        self.assertFalse(ctx.poll.isActive())
        self.assertFalse(desk.starts)

    def test_import_snapshot_preserves_selection_until_explicit_confirm(self):
        desk, settings = QueuedDesk(), MemorySettings()
        ctx = RecordContext(desk, desk.submit, settings)
        ctx.apply_snapshot(snapshot(row("existing")))
        ctx.select_record("existing", remember=False)
        ctx.apply_snapshot(snapshot(row("existing"), row("from-import")))
        self.assertEqual(ctx.current["id"], "existing")
        self.assertEqual(settings.writes, [])
        ctx.select_record("from-import")
        self.assertEqual(ctx.current["id"], "from-import")
        self.assertEqual(settings.writes[0], (RECORD_KEY, "from-import"))

    def test_pending_new_record_never_exposes_previous_actions(self):
        desk, settings = QueuedDesk(), MemorySettings()
        ctx = RecordContext(desk, desk.submit, settings)
        ctx.apply_snapshot(snapshot(row("a")))
        ctx.select_record("a", remember=False)
        ctx.refresh()  # already in flight when the user chooses exactly "new"
        ctx.select_record("new")
        self.assertIsNone(ctx.current)
        self.assertEqual(ctx.selection_pending, "new")
        desk.value = snapshot(row("a"))
        desk.resolve()
        self.assertIsNone(ctx.current)
        self.assertEqual(ctx.selection_pending, "new")  # older read cannot reject the choice
        self.assertFalse(settings.writes)
        ctx.refresh()
        desk.value = snapshot(row("a"), row("new"))
        desk.resolve()
        self.assertEqual(ctx.current["id"], "new")
        self.assertIsNone(ctx.selection_pending)
        self.assertEqual(settings.writes[0], (RECORD_KEY, "new"))

    def test_missing_requested_id_is_honest_and_never_saved(self):
        desk, settings = QueuedDesk(), MemorySettings({RECORD_KEY: "a"})
        ctx = RecordContext(desk, desk.submit, settings)
        desk.value = snapshot(row("a"))
        ctx.apply_snapshot(desk.value)
        self.assertEqual(ctx.selected, "a")
        ctx.select_record("missing")
        self.assertIsNone(ctx.current)
        desk.resolve()
        self.assertIsNone(ctx.current)
        self.assertEqual(ctx.unavailable_record, "missing")
        self.assertIsNone(ctx.selection_pending)
        self.assertFalse(settings.writes)

    def test_error_releases_the_shared_read_slot(self):
        desk = QueuedDesk()
        ctx = RecordContext(desk, desk.submit, MemorySettings())
        desk.value = OSError("temporarily unavailable")
        self.assertTrue(ctx.refresh())
        with self.assertRaisesRegex(OSError, "temporarily"):
            desk.resolve()
        desk.value = snapshot(row("recovered"))
        self.assertTrue(ctx.refresh())
        desk.resolve()
        self.assertIn("recovered", ctx.records)

    def test_training_and_replay_permissions_are_distinct(self):
        s = snapshot()
        bare = row("a", trajectory="recorded.npz")
        self.assertEqual(replay_products(bare), (True, False))
        self.assertTrue(training_actions(s, bare, None)["pipeline"])
        self.assertFalse(training_actions(s, bare, None)["trial"])
        self.assertTrue(training_actions(s, None, None)["trial"])
        self.assertFalse(training_actions(s, None, None)["train"])
        self.assertTrue(training_actions(s, None, {"id": "recorded.npz"})["pipeline"])
        model = dict(row("m"), files={"model": "weights.pt"})
        self.assertEqual(replay_products(model), (False, False))
        self.assertTrue(training_actions(s, model, None)["rollout"])
        self.assertFalse(training_actions(s, model, None)["train"])
        self.assertFalse(training_actions(s, dict(model, scene="grasp"), None)["rollout"])
        self.assertFalse(any(training_actions(snapshot(busy=True), model, None).values()))
        finished = dict(model, files={"model":"weights.pt", "rollout_trajectory":"trajectory.npz"})
        self.assertEqual(replay_products(finished), (False, True))
        self.assertEqual(replay_products(dict(finished, artifacts=[])), (False, False))
        self.assertFalse(training_actions(s, dict(finished, artifacts=[]), None)["rollout"])
