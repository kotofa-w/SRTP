"""MuJoCo adapter using the upstream model and mobile-base kinematics.

Actions match upstream LeRobot units: six arm positions in degrees, followed
by body-frame vx/vy in m/s and yaw rate in degrees/s.
"""
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from lekiwi_sim.kinematics import LeKiwiMobileBase
from lekiwi_sim.standalone_mujoco_sim import get_scene_path
from .tool_mjcf import TCP_SITE, install_tool
from .tools import TCP_AXES, resolve_tool

ARM_JOINTS = ('Rotation', 'Pitch', 'Elbow', 'Wrist_Pitch', 'Wrist_Roll', 'Jaw')
ACTION_NAMES = ('arm_shoulder_pan.pos', 'arm_shoulder_lift.pos', 'arm_elbow_flex.pos',
                'arm_wrist_flex.pos', 'arm_wrist_roll.pos', 'arm_gripper.pos',
                'x.vel', 'y.vel', 'theta.vel')
STATE_NAMES = ACTION_NAMES[:6] + ('base.x', 'base.y', 'base.yaw',
               'object.x', 'object.y', 'object.z') + ACTION_NAMES[6:]
GRASP_CUBE_SIDE_M = .03
PUSH_CUBE_SIDE_M = .08


class Simulation:
    def __init__(self, run_dir: Path, *, cube_side_m=PUSH_CUBE_SIDE_M, tool=None):
        self.tool = resolve_tool(tool)
        run_dir.mkdir(parents=True, exist_ok=True)
        original = Path(get_scene_path())
        root = ET.parse(original).getroot()
        robot = original.parent / 'lekiwi' / 'lekiwi.xml'
        robot = install_tool(robot, run_dir, self.tool)
        root.find('include').set('file', str(robot))
        world = root.find('worldbody')
        for name in ('blue_cube', 'green_cube'):
            world.remove(world.find(f"body[@name='{name}']"))
        cube = world.find("body[@name='red_cube']")
        cube.set('name', 'object')
        half_side = cube_side_m / 2
        floor_z = float(world.find("geom[@name='floor']").get('pos').split()[2])
        self.object_start_z = round(floor_z + half_side + .001, 9)
        cube.set('pos', f'0.35 0 {self.object_start_z}')
        geom = cube.find('geom')
        geom.set('name', 'object')
        geom.set('size', ' '.join([str(half_side)] * 3))
        geom.set('mass', '0.08')
        geom.set('friction', '0.5 0.005 0.0001')
        scene = run_dir / 'scene.xml'
        ET.ElementTree(root).write(scene)
        self.model = mujoco.MjModel.from_xml_path(str(scene))
        self.model.opt.timestep = .001
        self.data = mujoco.MjData(self.model)
        self._pose_data = mujoco.MjData(self.model)
        self.base = self.model.body('base_plate_layer_1_link').id
        self.object = self.model.body('object').id
        self.object_geom = self.model.geom('object').id
        joints = ARM_JOINTS if self.tool.profile.gripper else ARM_JOINTS[:-1]
        self.arm_joint_ids = np.array([self.model.joint(j).id for j in joints])
        self.arm_qpos = self.model.jnt_qposadr[self.arm_joint_ids]
        self.arm_actuators = np.array([self.model.actuator(j).id for j in joints])
        self.tool_body = self.model.body(self.tool.body).id
        self.tool_geom = self.model.geom(self.tool.tcp_geom).id
        self.tool_site = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, TCP_SITE)
        self.wheel_actuators = np.array([self.model.actuator('base_' + w + '_wheel').id for w in ('left', 'right', 'back')])
        self.wheel_dofs = np.array([self.model.jnt_dofadr[self.model.joint('base_' + w + '_wheel_joint').id] for w in ('left', 'right', 'back')])
        self.kinematics = LeKiwiMobileBase(.05, .125)
        self.action = np.zeros(9)
        mujoco.mj_forward(self.model, self.data)

    def current_poses(self):
        """Borrow geometry at current qpos, without replacing the last solver contacts."""
        scratch = self._pose_data
        scratch.qpos[:] = self.data.qpos
        scratch.time = self.data.time
        mujoco.mj_kinematics(self.model, scratch)
        return scratch

    def tcp_pose(self, frame='world', *, data=None):
        """Current TCP transform. Pass solver data explicitly for contact-time geometry."""
        data = self.current_poses() if data is None else data
        result = np.eye(4)
        if self.tool_site >= 0:
            result[:3, :3] = data.site_xmat[self.tool_site].reshape(3, 3)
            result[:3, 3] = data.site_xpos[self.tool_site]
        else:
            # Preserve the baseline TCP arithmetic for OEM claw and old plate.
            result[:3, :3] = data.xmat[self.tool_body].reshape(3, 3) @ TCP_AXES
            result[:3, 3] = data.geom_xpos[self.tool_geom]
            if self.tool.profile.surface_tcp:
                result[:3, 3] += result[:3, 0] * (self.tool.thickness_m / 2)
        if frame != 'world':
            if frame not in ('base', 'arm'):
                raise ValueError('Expected world, base or arm frame')
            body = self.base if frame == 'base' else self.model.body('Base').id
            rotation = data.xmat[body].reshape(3, 3).T
            result[:3, 3] = rotation @ (result[:3, 3] - data.xpos[body])
            result[:3, :3] = rotation @ result[:3, :3]
        return result

    def send_action(self, action):
        if isinstance(action, dict):
            action = [action.get(name, self.action[i] if i < 6 else 0.) for i, name in enumerate(ACTION_NAMES)]
        action = np.asarray(action, dtype=float)
        if action.shape != (9,) or not np.isfinite(action).all():
            raise ValueError('Expected nine finite action values')
        self.action = action.copy()
        n = len(self.arm_actuators)
        targets = np.radians(action[:n])
        limits = self.model.actuator_ctrlrange[self.arm_actuators]
        self.data.ctrl[self.arm_actuators] = np.clip(targets, limits[:, 0], limits[:, 1])
        velocity = np.array([np.clip(action[6], -.1, .1), np.clip(action[7], -.1, .1), np.radians(np.clip(action[8], -30, 30))])
        wheels = self.kinematics.inverse_kinematics(velocity)
        limits = self.model.actuator_ctrlrange[self.wheel_actuators]
        self.data.ctrl[self.wheel_actuators] = np.clip(wheels, limits[:, 0], limits[:, 1])
        self.action[5] = 0.
        self.action[:n] = np.degrees(self.data.ctrl[self.arm_actuators])
        self.action[6:] = np.r_[velocity[:2], np.degrees(velocity[2])]
        return self.action.copy()

    def step(self, seconds=1/30):
        mujoco.mj_step(self.model, self.data, nstep=max(1, round(seconds/self.model.opt.timestep)))
        if not np.isfinite(self.data.qpos).all():
            raise RuntimeError('Non-finite simulation state')

    def get_observation(self, *, pose_data=None):
        """Current state. Frozen studies may explicitly supply their original pose cache."""
        poses = self.current_poses() if pose_data is None else pose_data
        quat = poses.xquat[self.base]
        w, x, y, z = quat
        yaw = np.arctan2(2*(w*z+x*y), 1-2*(y*y+z*z))
        velocity = self.kinematics.forward_kinematics(self.data.qvel[self.wheel_dofs])
        arm = np.zeros(6)
        arm[:len(self.arm_qpos)] = np.degrees(self.data.qpos[self.arm_qpos])
        state = np.r_[arm, poses.xpos[self.base, :2], yaw,
                      poses.xpos[self.object], velocity[:2], np.degrees(velocity[2])]
        return {'state': state.copy(), 'object_quat': poses.xquat[self.object].copy(),
                'timestamp': float(self.data.time)}


def control_check(run_dir, *, tool=None):
    results = {}
    for name, index, target in [('forward', 6, .08), ('lateral', 7, .08), ('turn', 8, 20.), ('arm', 0, 25.)]:
        sim = Simulation(run_dir / name, tool=tool)
        sim.step(.5)
        before = sim.get_observation()['state']
        action = np.zeros(9)
        action[index] = target
        sim.send_action(action)
        sim.step(2.)
        after = sim.get_observation()['state']
        observed_index = {'forward': 6, 'lateral': 7, 'turn': 8, 'arm': 0}[name]
        delta = float(after[observed_index] - before[observed_index])
        threshold = {'forward': .015, 'lateral': .015, 'turn': .1, 'arm': 5.}[name]
        results[name] = {'delta': delta, 'minimum_magnitude': threshold, 'passed': abs(delta) > threshold}
    if not all(item['passed'] for item in results.values()):
        raise RuntimeError(f'Physical control check failed: {results}')
    return results
