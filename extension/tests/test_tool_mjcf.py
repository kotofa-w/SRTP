"""Exercise the editable SRTP end effectors with the pinned MuJoCo solver."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from srtp_lekiwi.pushing import object_contacts, prepare_push_scene
from srtp_lekiwi.simulation import Simulation
from srtp_lekiwi.tool_mjcf import COMPLIANT_MOUNT, COMPRESSION_JOINT, MOVING_MASS_FRACTION, TCP_SITE
from srtp_lekiwi import tools
from srtp_lekiwi.tools import ToolSpec, load_tool_profiles, resolve_tool


class ToolMJCF(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory(prefix='srtp-tool-mjcf-')
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def test_legacy_models_no_added_site_and_same_dimensions(self):
        for name, dims, jaw in (('claw', (23, 21, 0), True), ('plate', (22, 20, 0), False)):
            with self.subTest(tool=name):
                sim = Simulation(self.root / name, tool=name)
                self.assertEqual((sim.model.nq, sim.model.nv, sim.model.na), dims)
                self.assertEqual(sim.tool_site, -1)
                self.assertEqual(len(sim.arm_actuators), 6 if jaw else 5)
                self.assertEqual(sim.model.joint('Wrist_Roll').name, 'Wrist_Roll')
                prepare_push_scene(sim)
                self.assertAlmostEqual(sim.tcp_pose('base')[0, 3], sim.tool.reach_m, places=3)

    def test_compliant_tcp_mass_geometry_and_no_actuator(self):
        sim = Simulation(self.root / 'compliant', tool='compliant')
        spec = sim.tool
        spring = spec.profile.compliance
        joint = sim.model.joint(COMPRESSION_JOINT).id
        qadr = sim.model.jnt_qposadr[joint]
        dadr = sim.model.jnt_dofadr[joint]
        self.assertEqual(sim.model.jnt_type[joint], mujoco.mjtJoint.mjJNT_SLIDE)
        np.testing.assert_array_equal(sim.model.jnt_axis[joint], [-1, 0, 0])
        np.testing.assert_allclose(sim.model.jnt_range[joint], [0., spring.travel_m])
        self.assertAlmostEqual(sim.model.jnt_stiffness[joint], spring.stiffness_n_m)
        self.assertAlmostEqual(sim.model.dof_damping[dadr], spring.damping_n_s_m)
        self.assertFalse(np.any(sim.model.actuator_trnid[:, 0] == joint))
        self.assertEqual(len(sim.arm_actuators), 5)
        self.assertNotIn(qadr, sim.arm_qpos)
        np.testing.assert_allclose(sim.model.geom_size[sim.tool_geom],
                                   np.array([spec.thickness_m, spec.width_m, spec.height_m]) / 2)
        np.testing.assert_allclose(sim.model.geom_friction[sim.tool_geom],
                                   [spec.friction, spec.profile.friction_spin, spec.profile.friction_roll])
        self.assertEqual(spec.contact_bodies, frozenset({sim.model.body(sim.tool_body).name}))
        self.assertEqual(sim.tool_site, sim.model.site(TCP_SITE).id)
        carrier = sim.model.body(COMPLIANT_MOUNT).id
        self.assertAlmostEqual(sim.model.body_mass[carrier] + sim.model.body_mass[sim.tool_body], spec.mass_kg)
        self.assertAlmostEqual(sim.model.body_mass[sim.tool_body], spec.mass_kg * MOVING_MASS_FRACTION)
        for geom in range(sim.model.ngeom):
            if sim.model.geom_bodyid[geom] == carrier:
                self.assertEqual(sim.model.geom_contype[geom], 0)
                self.assertEqual(sim.model.geom_conaffinity[geom], 0)
        home = sim.tcp_pose()
        delta, rate = .003, .075
        sim.data.qpos[qadr] = delta
        sim.data.qvel[dadr] = rate
        mujoco.mj_forward(sim.model, sim.data)
        compressed = sim.tcp_pose()
        np.testing.assert_allclose(compressed[:3, 3]-home[:3, 3], -delta*home[:3, 0], atol=1e-12)
        np.testing.assert_array_equal(compressed[:3, :3], home[:3, :3])
        self.assertAlmostEqual(sim.data.qfrc_passive[dadr], -(spring.stiffness_n_m*delta + spring.damping_n_s_m*rate))
        self.assertEqual(sim.send_action([0, 0, 0, 0, 0, 23, 0, 0, 0])[5], 0.)
        self.assertEqual(sim.get_observation()['state'][5], 0.)

    def test_custom_mount_face_tensor_and_tcp_reach_the_model(self):
        payload = json.loads(Path(tools.__file__).with_name("tool_profiles.json").read_text(encoding="utf-8"))
        mount_offset = (0.006, -0.004, 0.003)
        tcp_offset = (0.001, 0.003, -0.002)
        inertia = (0.00022, 0.00015, 0.00013)
        for name in ("plate", "compliant"):
            row = payload["tools"][name]
            row.update(mount_xyz_m=mount_offset, mount_rpy_deg=(0, 0, 15),
                       tcp_offset_m=tcp_offset, inertia_kg_m2=inertia,
                       friction_spin=.008, friction_roll=.0002)
        custom_path = self.root / "profiles.json"
        custom_path.write_text(json.dumps(payload), encoding="utf-8")
        loaded = load_tool_profiles(custom_path)
        with patch.object(tools, "TOOL_PROFILES", loaded):
            for name in ("plate", "compliant"):
                with self.subTest(tool=name):
                    tool = ToolSpec(name, .10, .04, .012, .10, .76)
                    sim = Simulation(self.root / name, tool=tool)
                    is_compliant = name == "compliant"
                    mount = sim.model.body(COMPLIANT_MOUNT).id if is_compliant else sim.tool_body
                    wrist_rot = sim.data.xmat[mount].reshape(3, 3)
                    angle = np.radians(15.)
                    c, d = np.cos(angle), np.sin(angle)
                    expected_rotation = wrist_rot @ np.array([[c, -d, 0.], [d, c, 0.], [0., 0., 1.]]) @ tool.tcp_axes
                    expected_centre = (sim.data.xpos[mount] + wrist_rot @ np.array(mount_offset)
                                       + expected_rotation @ [0.039 - tool.thickness_m / 2, 0., -0.107])
                    np.testing.assert_allclose(sim.data.geom_xpos[sim.tool_geom], expected_centre, atol=2e-12)
                    np.testing.assert_allclose(sim.data.geom_xmat[sim.tool_geom].reshape(3, 3), expected_rotation, atol=2e-12)
                    np.testing.assert_allclose(sim.model.geom_friction[sim.tool_geom], [.76, .008, .0002])
                    np.testing.assert_allclose(sim.tcp_pose()[:3, 3], expected_centre +
                                               expected_rotation @ (np.array(tcp_offset) + (.006, 0., 0.)), atol=2e-12)
                    bodies = [mount, sim.tool_body] if is_compliant else [mount]
                    self.assertAlmostEqual(sim.model.body_mass[bodies].sum(), tool.mass_kg)
                    np.testing.assert_allclose(sim.model.body_inertia[bodies].sum(axis=0), inertia, rtol=1e-12)

    def test_generated_spring_force_release_and_travel_limit(self):
        sim = Simulation(self.root / 'fixture', tool='compliant')
        spec = sim.tool.profile.compliance
        arm = ET.parse(self.root / 'fixture' / 'compliant-arm.xml')
        original = arm.find(f".//body[@name='{COMPLIANT_MOUNT}']")
        fixture = deepcopy(original)
        for element in list(fixture):
            if element.get('name') == 'Wrist_Roll':
                fixture.remove(element)
        model_xml = ET.Element('mujoco')
        ET.SubElement(model_xml, 'option', gravity='0 0 0', timestep='.001')
        ET.SubElement(model_xml, 'worldbody').append(fixture)
        model = mujoco.MjModel.from_xml_string(ET.tostring(model_xml, encoding='unicode'))
        data = mujoco.MjData(model)
        self.assertEqual(model.nv, 1)
        self.assertEqual(model.nu, 0)
        for force, expected in ((1.2, 1.2/spec.stiffness_n_m), (8., spec.travel_m)):
            mujoco.mj_resetData(model, data)
            data.qfrc_applied[0] = force
            samples = []
            for _ in range(450):
                mujoco.mj_step(model, data)
                samples.append(float(data.qpos[0]))
            self.assertAlmostEqual(samples[-1], expected, delta=.00035)
            self.assertLessEqual(max(samples), spec.travel_m+.0005)
            data.qfrc_applied[0] = 0.
            mujoco.mj_step(model, data, nstep=450)
            self.assertAlmostEqual(data.qpos[0], 0., delta=.0002)
            self.assertTrue(np.isfinite(data.qvel[0]))

    def test_contact_at_matched_world_start_and_finite_measured_compression(self):
        by_tool = {}
        for name in ('plate', 'compliant'):
            sim = Simulation(self.root / ('matched-'+name), tool=name)
            prepare_push_scene(sim)
            joint = mujoco.mj_name2id(sim.model,mujoco.mjtObj.mjOBJ_JOINT,COMPRESSION_JOINT)
            qadr = sim.model.jnt_qposadr[joint] if joint >= 0 else None
            if qadr is not None:
                sim.data.qpos[qadr] = 0.
            obj = sim.model.jnt_qposadr[sim.model.body_jntadr[sim.object]]
            sim.data.qpos[obj:obj+7] = [.4598, .0, sim.object_start_z, 1., 0., 0., 0.]
            sim.data.qvel[:] = 0.
            mujoco.mj_forward(sim.model, sim.data)
            origin = sim.data.xpos[sim.object].copy()
            tip = sim.tcp_pose()
            contacts = set()
            contacted_peak = 0.
            sim.send_action(np.r_[sim.tool.pose, .044, 0., 0.])
            for _ in range(165):
                sim.step(.03)
                for _, body in object_contacts(sim):
                    if body in sim.tool.contact_bodies:
                        contacts.add(body)
                        if qadr is not None:
                            contacted_peak = max(contacted_peak, float(sim.data.qpos[qadr]))
            by_tool[name] = dict(origin=origin, tip=tip, contacts=contacts, compression=contacted_peak,
                                 dx=float(sim.data.xpos[sim.object, 0]-origin[0]))
        plate, soft = by_tool['plate'], by_tool['compliant']
        np.testing.assert_array_equal(plate['origin'], soft['origin'])
        np.testing.assert_allclose(plate['tip'], soft['tip'], atol=.00075)
        self.assertEqual(plate['contacts'], {'PushPlate'})
        self.assertEqual(soft['contacts'], {'CompliantFace'})
        self.assertGreater(plate['dx'], .02)
        self.assertGreater(soft['dx'], .02)
        self.assertGreater(soft['compression'], 0.00005)
        self.assertLessEqual(soft['compression'], resolve_tool('compliant').profile.compliance.travel_m+.0005)


if __name__ == '__main__':
    unittest.main()
