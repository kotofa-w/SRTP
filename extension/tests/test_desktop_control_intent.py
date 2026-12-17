"""Exercise real CapturePage callbacks with deferred grants and no actuator."""
from concurrent.futures import Future
from importlib.util import find_spec
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if not all(find_spec(name) for name in ("PySide6", "mujoco", "OpenGL", "numpy", "psutil")):
    raise unittest.SkipTest("Requires native desktop dependencies")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "extension")]
from desktop_capture import CapturePage
from desktop_render_backend import configure_renderer


class Commands:
    def submit(self, work):
        result = Future()
        try:
            result.set_result(work())
        except Exception as exc:
            result.set_exception(exc)
        return result


class View:
    render_error = None

    def __init__(self, generation):
        self.source = SimpleNamespace(generation=generation, sample=lambda _: self.last_pose)
        self.last_pose = (generation, 1)
        self.reset_camera = Mock()


class Page:
    for method in ('action', 'release', 'send', '_view_generation', '_settle_control',
                   '_invalidate_control', '_send_control', '_cpu_failed', '_unarmed_message', 'poll'):
        locals()[method] = getattr(CapturePage, method)

    def __init__(self):
        self.changing = self.control_wait = self.owner = self.axes = None
        self.owner_session = self.owner_generation = None
        self.control_epoch = 0
        self.held = {}
        self.pad = SimpleNamespace(poll=lambda _: (None, (), "", False))
        self.pad_status = SimpleNamespace(setText=Mock())
        self.next_ui = float('inf')
        self.focused = self.visible = self.fresh_frame = True
        self.view = View(10)
        self.desk = SimpleNamespace(live=SimpleNamespace(id="srtp-original", record_id="record-a", exited=False),
                                    live_capture=None, live_action=self.live_action)
        self.saved = {"id": "record-a"}
        self.requests = []
        self.remote_owner = {}
        self.messages = []
        self.timeout_after_grant = False
        self.select_start = None
        self.action_error = self.control_error = SimpleNamespace(emit=Mock())
        self.commands = Commands()
        self.save_failed = False
        self.setFocus = self.refresh = self.update_mark = Mock()
        self.notify = self.inform = self.messages.append

    def mount(self, *, force_native):
        assert force_native
        self._invalidate_control()
        self.view = View(self.view.source.generation)

    def fresh(self):
        return self.fresh_frame

    def isVisible(self):
        return self.visible

    def window(self):
        return SimpleNamespace(isActiveWindow=lambda: self.focused)

    def _active_start(self):
        return self.select_start

    def live_action(self, request):
        self.requests.append(request.copy())
        action, owner, session = (request[k] for k in ('action', 'owner', 'session_id'))
        if action == "release":
            if self.remote_owner.get(session) == owner:
                self.remote_owner.pop(session)
            return {}
        if action in ("heartbeat", "input"):
            return {}
        self.remote_owner[session] = owner
        if action in ('start_and_control', 'record_next'):
            self.desk.live_capture = ("already-authorized-record", request)
        if self.timeout_after_grant:
            raise RuntimeError('acknowledgment lost')
        return {"session": {"id": session, "state": {"controller": owner}}}

    def submit(self, work, done):
        self.work, self.done = work, done
        return True

    @property
    def releases(self):
        return [r for r in self.requests if r['action'] == "release"]


class DelayedGrantTest(unittest.TestCase):
    def tearDown(self):
        configure_renderer("auto")

    def test_cpu_fallback_cannot_adopt_any_delayed_grant(self):
        for action in ('acquire', 'start_and_control', 'record_next', 'continue', 'retry'):
            with self.subTest(action=action), patch('desktop_render_backend.cpu_available', return_value=True):
                page = Page()
                configure_renderer("cpu")
                page.action(action)
                delayed = page.work()
                session = delayed['session']['id']
                owner = delayed['session']['state']['controller']
                active_record = page.desk.live_capture
                page._cpu_failed(page.view)
                self.assertIsNone(page.owner)
                page.done(delayed)
                self.assertIsNone(page.owner)
                page.poll()
                self.assertIsNone(page.owner)
                self.assertIs(page.desk.live_capture, active_record)
                self.assertEqual(page.releases, [dict(action='release', owner=owner, session_id=session)])
                self.assertNotIn(session, page.remote_owner)
                self.assertEqual([row['action'] for row in page.requests].count("heartbeat"), 0)

    def test_new_explicit_click_can_acquire_after_invalidated_response(self):
        page = Page()
        page.action("acquire")
        old = page.work()
        page.release()
        page.done(old)
        self.assertIsNone(page.owner)
        page.action("acquire")
        new = page.work()
        page.done(new)
        self.assertEqual(page.owner, new['session']['state']['controller'])
        self.assertNotEqual(page.owner, old['session']['state']['controller'])
        self.assertEqual(page.owner_session, "srtp-original")
        self.assertEqual(page.owner_generation, 10)

    def test_replaced_session_or_new_generation_is_not_armed(self):
        for altered in ("session", "generation", "hidden", "focus", "stale"):
            with self.subTest(altered=altered):
                page = Page()
                page.action("acquire")
                delayed = page.work()
                old_owner = delayed['session']['state']['controller']
                if altered == "session":
                    page.desk.live = SimpleNamespace(id="srtp-replacement", exited=False)
                    page.remote_owner["srtp-replacement"] = "replacement-owner"
                if altered == "generation":
                    page.view.source.generation = 11
                    page.view.last_pose = (11, 1)
                if altered == "hidden":
                    page.visible = False
                if altered == "focus":
                    page.focused = False
                if altered == "stale":
                    page.fresh_frame = False
                page.done(delayed)
                self.assertIsNone(page.owner)
                self.assertEqual((page.releases[-1]['owner'], page.releases[-1]['session_id']),
                                 (old_owner, 'srtp-original'))
                if altered == "session":
                    self.assertEqual(page.remote_owner["srtp-replacement"], "replacement-owner")

    def test_expected_reset_generation_waits_until_new_frame_then_arms(self):
        for kind in ('record_next', 'start_and_control'):
            with self.subTest(kind=kind):
                page = Page()
                if kind == 'start_and_control':
                    page.select_start = "verified-start"
                page.action(kind)
                granted = page.work()
                page.view.source.generation = 11
                page.done(granted)
                self.assertIsNone(page.owner)
                self.assertIsNotNone(page.control_wait)
                page.view.last_pose = (11, 2)
                page.poll()
                self.assertEqual(page.owner, granted['session']['state']['controller'])
                self.assertEqual(page.owner_generation, 11)
                self.assertEqual(page.releases, [])

    def test_late_reset_frame_releases_grant_and_leaves_record_untouched(self):
        page = Page()
        page.action("record_next")
        granted = page.work()
        page.done(granted)
        wait, _ = page.control_wait
        page.control_wait = wait, 0.
        page.view.source.generation = 11
        page.view.last_pose = (11, 3)
        page.poll()
        self.assertIsNone(page.owner)
        self.assertTrue(page.desk.live_capture)
        self.assertEqual(page.releases[0]['owner'], granted['session']['state']['controller'])

    def test_ack_timeout_releases_specific_possible_grant(self):
        page = Page()
        page.action("acquire")
        page.timeout_after_grant = True
        with self.assertRaisesRegex(RuntimeError, "acknowledgment lost"):
            page.work()
        self.assertEqual(len(page.releases), 1)
        self.assertEqual(page.requests[0]['owner'], page.releases[0]['owner'])
        self.assertFalse(page.remote_owner)
        self.assertIsNone(page.owner)
