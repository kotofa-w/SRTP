"""Tool identity, safe local transport and native next-run configuration."""
import importlib
import json
from pathlib import Path
import sys
import threading
import unittest

import numpy as np

from srtp_lekiwi.data import tool_marker, trajectory_tool
from srtp_lekiwi.tools import configure_tool, decode_tool_spec, encode_tool_spec, resolve_tool, tool_names

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


class EndEffectorConfigTests(unittest.TestCase):
    def test_legacy_and_new_marker_shapes(self):
        self.assertEqual(tool_names(), ("claw", "plate", "compliant"))
        self.assertEqual(resolve_tool().to_dict(), {"name": "claw"})
        self.assertEqual(resolve_tool("plate").to_dict(), dict(
            name="plate", width_m=.090, height_m=.050, thickness_m=.008, mass_kg=.080, friction=.8))
        self.assertIsNone(resolve_tool().contact_area_m2)
        soft = resolve_tool("compliant")
        self.assertAlmostEqual(soft.contact_area_m2, .0045)
        self.assertAlmostEqual(soft.effective_inertia_kg_m2[0], .08 * (.09**2 + .05**2) / 12)
        self.assertFalse(soft.supports_grasp)
        self.assertIn("profile_sha256", soft.to_dict())
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            resolve_tool({"name":"compliant"})
        with self.assertRaisesRegex(ValueError, "canonical"):
            trajectory_tool({"metadata":{"tool":"compliant"}})
        with self.assertRaisesRegex(ValueError, "grasp"):
            trajectory_tool({"metadata":{"tool":soft.to_dict(),"scene":"grasp"}})

    def test_variant_preserves_exact_other_edits_and_roundtrips(self):
        original = configure_tool("compliant", dimensions={"width_m":.10123456789}, profile_updates={
            "mount_xyz_m":[.00123456789,0.,0.], "compliance":{"stiffness_n_m":475.0},
            "control":{"reach_m":.3456789}})
        changed = configure_tool("compliant", base=original, profile_updates={"compliance":{"damping_n_s_m":7.5}})
        self.assertEqual(changed.width_m, original.width_m)
        self.assertEqual(changed.profile.mount_xyz_m, original.profile.mount_xyz_m)
        self.assertEqual(changed.control.reach_m, original.control.reach_m)
        self.assertEqual(changed.profile.compliance.stiffness_n_m, original.profile.compliance.stiffness_n_m)
        self.assertNotEqual(changed.to_dict()["profile_sha256"], original.to_dict()["profile_sha256"])
        self.assertEqual(decode_tool_spec(encode_tool_spec(changed)), changed)
        with self.assertRaisesRegex(ValueError, "different"):
            configure_tool("plate", base=changed)

    def test_identity_detects_wrong_metadata_same_name(self):
        plate = configure_tool("plate", profile_updates={"tcp_offset_m":[.002,0.,0.]})
        changed = configure_tool("plate", base=plate, profile_updates={"control":{"reach_m":.371}})
        edited = changed.to_dict()
        stored = {"srtp_tool_json": np.array(tool_marker(plate))}
        self.assertEqual(trajectory_tool({"metadata":{"tool":plate.to_dict()}}, stored), plate.to_dict())
        with self.assertRaisesRegex(ValueError, "mismatched tool metadata"):
            trajectory_tool({"metadata":{"tool":edited}}, stored)
        edited["profile_sha256"] = plate.to_dict()["profile_sha256"]
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            resolve_tool(edited)
        with self.assertRaisesRegex(ValueError, "editable"):
            configure_tool("plate", profile_updates={"tcp_geom":"invalid"})
        with self.assertRaisesRegex(ValueError, "orthogonal"):
            configure_tool("plate", profile_updates={"normal":[0,0,1], "lateral":[0,0,1]})
        with self.assertRaisesRegex(ValueError, "fixed"):
            configure_tool("claw", profile_updates={"mount_xyz_m":[.001,0,0]})

    def test_legacy_sibling_plate_starts_are_filtered_without_migration(self):
        from tempfile import TemporaryDirectory
        from srtp_lekiwi.live_session import LiveSession
        with TemporaryDirectory() as directory:
            parent=Path(directory)
            a_dir,b_dir=parent/"standard",parent/"wider"
            a_dir.mkdir()
            b_dir.mkdir()
            a=LiveSession(a_dir,mode="push",tool="plate",preview=False)
            b=LiveSession(b_dir,mode="push",tool=configure_tool("plate",dimensions={"width_m":.104}),preview=False)
            try:
                x,y=a.save_start("原板起点"),b.save_start("宽板起点")
                self.assertEqual(a.start_folder,b.start_folder)
                self.assertEqual(a.list_starts(),[x])
                self.assertEqual(b.list_starts(),[y])
                self.assertEqual(len(list(a.start_folder.glob("*.json"))),2)
                for session,wrong in ((a,y),(b,x)):
                    with self.assertRaisesRegex(ValueError,"不一致"):
                        session.load_start(wrong)
                self.assertEqual(len(a.load_start(x)[1]),6)
                self.assertEqual(len(b.load_start(y)[1]),6)
            finally:
                a.close("test")
                b.close("test")

    def test_native_rollout_pins_known_end_effector_before_physics(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        backend = importlib.import_module("experiment-desk")
        desk = backend.Desk.__new__(backend.Desk)
        desk.wsl = ["wsl.exe", "--exec"]
        desk.run_script = "/repo/run-lekiwi.sh"
        desk.linux_path = lambda path: path.as_posix()
        desk.save = lambda record: None
        known = configure_tool("compliant", profile_updates={"compliance":{"damping_n_s_m":7.5}})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            checkpoint = root / "checkpoint.pt"
            checkpoint.write_bytes(b"unchanged")
            desk.artifact_path = lambda *_: checkpoint
            for label, metadata in (("known", {"metadata":{"tool":known.to_dict()}}), ("legacy", {})):
                parent = root / label
                attempt = parent / "rollout-01"
                attempt.mkdir(parents=True)
                desk.attempt = lambda *_: (parent, attempt)
                record = {"id":label, "files":{}, "results":{}, "trajectory_metadata":metadata,
                          "params":{"target_distance":.05, "lateral_tolerance":.02}}
                with patch.object(backend.subprocess, "CREATE_NO_WINDOW", 0, create=True), patch.object(
                    backend.subprocess, "run", return_value=SimpleNamespace(returncode=1)
                ) as command:
                    with self.assertRaisesRegex(RuntimeError,"闭环验证"):
                        desk.rollout(record)
                args = command.call_args.args[0]
                if label == "known":
                    self.assertEqual(decode_tool_spec(args[args.index("--tool-spec") + 1]), known)
                else:
                    self.assertNotIn("--tool-spec", args)
                self.assertNotIn("rollout", record["results"])
                self.assertEqual(checkpoint.read_bytes(), b"unchanged")

    def test_native_apply_is_atomic_and_does_not_touch_live_run(self):
        backend = importlib.import_module("experiment-desk")
        desk = backend.Desk.__new__(backend.Desk)
        desk.lock = threading.RLock()
        desk.live_lock = threading.Lock()
        desk.live_mode = "push"
        desk.push_tool = resolve_tool("plate").to_dict()
        desk.active = desk.live = desk.live_capture = None
        desk.live_opening = desk.closing = False
        old = desk.push_tool.copy()
        soft = configure_tool("compliant",profile_updates={"compliance":{"damping_n_s_m":8}})
        with self.assertRaisesRegex(ValueError, "夹持"):
            desk.apply_scene_configuration("grasp", soft.to_dict())
        self.assertEqual((desk.live_mode, desk.push_tool), ("push", old))
        for flag, value in (("live", object()), ("live_opening",True), ("live_capture",object()), ("active","job"), ("closing",True)):
            before = getattr(desk,flag)
            setattr(desk,flag,value)
            try:
                with self.assertRaisesRegex(RuntimeError,"关闭仿真"):
                    desk.apply_scene_configuration("push", soft.to_dict())
                self.assertEqual((desk.live_mode, desk.push_tool), ("push", old))
            finally:
                setattr(desk,flag,before)
        reply=desk.apply_scene_configuration("push",soft.to_dict())
        self.assertEqual(reply["tool"],soft.to_dict())
        reply["tool"].clear()
        self.assertEqual(desk.push_tool,soft.to_dict())
        grasp=desk.apply_scene_configuration("grasp")
        self.assertEqual(grasp["tool"],{"name":"claw"})
        self.assertEqual(grasp["push_tool"],soft.to_dict())
