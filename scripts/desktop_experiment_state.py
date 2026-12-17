"""One read snapshot and one selected record for native training and playback."""
from PySide6.QtCore import QObject, QSettings, QTimer, Signal

from desktop_records import RECENT_LIMIT, has_record_product
from desktop_settings import restore_last_record


RECORD_KEY = "experiment/record"
RECENT_KEY = "experiment/recent-records"
ACTIONS = ("trial", "evaluate", "train", "pipeline", "rollout")


def replay_products(record):
    """Original and policy-run playback have different sources and expectations."""
    if not record:
        return False, False
    recorded = bool(record.get("trajectory")) and (
        "trajectory" not in record.get("files", {}) or has_record_product(record, "trajectory"))
    return recorded, has_record_product(record, "rollout_trajectory")


def training_actions(state, record, trajectory):
    """Project readiness from the existing Desk schema without side effects."""
    allowed = dict.fromkeys(ACTIONS, False)
    if not state or state.get("busy") or (record and record.get("status") == "running"):
        return allowed
    if not record:
        return dict(trial=True, evaluate=bool(trajectory), train=bool(trajectory),
                    pipeline=bool(trajectory), rollout=False)
    results = record.get("results") or {}
    ready, _ = replay_products(record)
    allowed["evaluate"] = ready and "evaluation" not in results
    allowed["train"] = ready and "training" not in results
    allowed["pipeline"] = allowed["evaluate"] and allowed["train"]
    allowed["rollout"] = record.get("scene") != "grasp" and has_record_product(record, "model")
    return allowed


class RecordContext(QObject):
    """The native pages observe this context instead of loading/storing separate selections."""

    changed = Signal()

    def __init__(self, desk, submit, settings=None, parent=None):
        super().__init__(parent)
        self.desk, self.submit = desk, submit
        self.settings = QSettings("SRTP", "ExperimentDesk") if settings is None else settings
        self.restore_last = restore_last_record(self.settings)
        previous = self.settings.value(RECORD_KEY, "") if self.restore_last else ""
        stored = self.settings.value(RECENT_KEY, [])
        if isinstance(stored, str):
            stored = [stored]
        self.recent = tuple(dict.fromkeys(
            item for item in (stored or []) if isinstance(item, str) and item))[:RECENT_LIMIT]
        self.state = None
        self.records = {}
        self.trajectories = {}
        self.selected = ""
        self.unavailable_record = None
        self._pending = (previous, False, 1) if isinstance(previous, str) and previous else None
        self._read_number = 0
        self._inflight = False
        self.poll = QTimer(self, interval=2000)
        self.poll.timeout.connect(self.refresh)

    @property
    def current(self):
        return self.records.get(self.selected)

    @property
    def selection_pending(self):
        return self._pending[0] if self._pending else None

    def _observed(self):
        return self.state, self.selected, self.recent, self.selection_pending, self.unavailable_record

    def set_active(self, active):
        """Poll only while one of the two consumers is visible; never read twice for a switch."""
        if active:
            if not self.poll.isActive():
                self.poll.start()
                self.refresh()
        else:
            self.poll.stop()

    def refresh(self, *, quiet=True):
        """Request the same database-free Desk snapshot for both pages."""
        if self._inflight:
            return False
        self._inflight = True
        self._read_number += 1
        read_number = self._read_number

        def read():
            try:
                return self.desk.state(), None
            except Exception as error:
                # Deliver application errors back on the GUI thread after releasing the read slot.
                return None, error

        def receive(result):
            self._inflight = False
            state, error = result
            if error is not None:
                raise error
            self.apply_snapshot(state, read_number=read_number)

        try:
            accepted = self.submit(read, receive, quiet=quiet)
        except Exception:
            self._inflight = False
            raise
        if not accepted:
            self._inflight = False
        return bool(accepted)

    def apply_snapshot(self, state, *, read_number=None):
        """Project the current state, including the snapshot after a library import."""
        before = self._observed()
        if self.state != state:
            self.state = state
            self.records = {record["id"]: record for record in state["records"]}
            self.trajectories = {item["id"]: item for item in state["trajectories"]}
        if self.selected and self.selected not in self.records:
            self.unavailable_record = self.selected
            self.selected = ""
        if self._pending:
            key, remember, minimum_read = self._pending
            if key in self.records:
                self._pending = None
                self.unavailable_record = None
                self._remember(key, remember)
            elif read_number is not None and read_number >= minimum_read:
                self._pending = None
                self.unavailable_record = key
        if before != self._observed():
            self.changed.emit()

    def _remember(self, key, remember):
        self.selected = key
        if not remember:
            return
        if self.restore_last and self.settings.value(RECORD_KEY, "") != key:
            self.settings.setValue(RECORD_KEY, key)
        if key:
            recent = tuple(dict.fromkeys((key, *self.recent)))[:RECENT_LIMIT]
            if recent != self.recent:
                self.recent = recent
                self.settings.setValue(RECENT_KEY, list(recent))

    def select_record(self, record_id, *, remember=True):
        """Explicitly choose an exact record; wait for a newly created ID to appear."""
        if not record_id:
            return self.clear(remember=remember)
        before = self._observed()
        self.unavailable_record = None
        pending = record_id not in self.records
        if pending:
            # An exact open request must never leave actions aimed at the previous record.
            self.selected = ""
            self._pending = (record_id, remember, self._read_number + 1)
        else:
            self._pending = None
            self._remember(record_id, remember)
        if before != self._observed():
            self.changed.emit()
        if pending:
            self.refresh()

    def clear(self, *, remember=True):
        before = self._observed()
        self._pending = None
        self.unavailable_record = None
        self._remember("", remember)
        if before != self._observed():
            self.changed.emit()
