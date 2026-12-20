"""Kinematics of the simulated LeKiwi, independent of controllers and contact policies.

A homogeneous transform T_A_B maps coordinates from B into A. Distances are
meters; geometric joint coordinates and angular errors are radians. Scratch
poses never move or step the reference simulation, including its passive tool.
"""
from dataclasses import dataclass

import mujoco
import numpy as np

from .simulation import ARM_JOINTS
from .tool_mjcf import _mount_rotation


CAMERA_GL_FROM_CV = np.diag([1., -1., -1., 1.])
_ARM_NAMES = ARM_JOINTS[:-1]  # Jaw changes grasp opening, not the fixed TCP.
_FIXED_REFERENCE = ('world', 'base', 'arm')


def _array(x, shape, name):
    a = np.asarray(x, dtype=float)
    if a.shape != shape or not np.isfinite(a).all():
        raise ValueError(f'{name} must be finite and have shape {shape}')
    return a


def _rotation(x):
    x = _array(x, (3, 3), 'Rotation')
    if not np.allclose(x.T @ x, np.eye(3), atol=1e-7, rtol=0.) or abs(np.linalg.det(x) - 1.) > 1e-7:
        raise ValueError('Expected a right-handed orthonormal rotation')
    return x


def _pose(x):
    a = _array(x, (4, 4), 'Pose')
    if not np.allclose(a[3], [0., 0., 0., 1.], atol=1e-10, rtol=0.):
        raise ValueError('Expected an SE(3) matrix with homogeneous last row')
    _rotation(a[:3, :3])
    return a


def _matrix(position, rotation):
    a = np.eye(4)
    a[:3, :3] = np.asarray(rotation).reshape(3, 3)
    a[:3, 3] = position
    return a


def invert_transform(pose):
    """Inverse of a rigid transformation (not a generic matrix inverse)."""
    pose = _pose(pose)
    rotation = pose[:3, :3].T
    return _matrix(-rotation @ pose[:3, 3], rotation)


def rotation_error(target, current):
    """Shortest target-current rotation vector expressed in their reference frame."""
    relative = _rotation(target) @ _rotation(current).T
    quat, output = np.empty(4), np.empty(3)
    mujoco.mju_mat2Quat(quat, relative.ravel())
    if quat[0] < 0.:
        quat *= -1.
    mujoco.mju_quat2Vel(output, quat, 1.)
    return output


def world_camera_pose(model, data, camera, *, axes='opencv'):
    """Return T_world_camera for an actual named/numbered MuJoCo model camera."""
    if axes not in ('opencv', 'opengl'):
        raise ValueError('Camera axes must be opencv or opengl')
    try:
        index = model.camera(camera).id if isinstance(camera, str) else camera
        if isinstance(index, bool) or not isinstance(index, (int, np.integer)) or not 0 <= index < model.ncam:
            raise ValueError('Camera index outside the model')
    except KeyError as error:
        raise ValueError(f'No camera named {camera!r} in the model') from error
    transform = _matrix(data.cam_xpos[index], data.cam_xmat[index])
    return transform @ CAMERA_GL_FROM_CV if axes == 'opencv' else transform


def predict_planar_base(base_pose, body_velocity, dt):
    """Integrate commanded body-frame vx, vy (m/s), yaw rate (rad/s) for a short step."""
    base_pose = _pose(base_pose)
    vx, vy, omega = _array(body_velocity, (3,), 'Base velocity')
    if not np.isfinite(dt) or not 0. <= dt <= .25:
        raise ValueError('Prediction interval must be within 0–0.25 s')
    start_rot = base_pose[:3, :3]
    yaw = np.arctan2(start_rot[1, 0], start_rot[0, 0])
    turn = omega * dt
    cosine, sine = np.cos(turn), np.sin(turn)
    rotation = np.array([[cosine, -sine, 0.], [sine, cosine, 0.], [0., 0., 1.]])
    # Exact constant twist over the interval; continued smoothly at omega=0.
    sinc = np.sinc(turn / np.pi)
    cosc = .5 * turn * np.sinc(turn / (2. * np.pi))**2
    dx, dy = dt * np.array([sinc * vx - cosc * vy, cosc * vx + sinc * vy])
    c, s = np.cos(yaw), np.sin(yaw)
    return _matrix(base_pose[:3, 3] + [c*dx - s*dy, s*dx + c*dy, 0.], rotation @ start_rot)


@dataclass(frozen=True)
class Dexterity:
    rank: int
    expected_rank: int
    smallest: float
    singular: bool
    near_limit: tuple[str, ...]


@dataclass(frozen=True)
class IKResult:
    q_rad: np.ndarray
    converged: bool
    position_error_m: float
    orientation_error_rad: float | None
    iterations: int
    reason: str
    dexterity: Dexterity


class Kinematics:
    """Evaluate a compiled Simulation in separate MuJoCo MjData; one per worker."""

    def __init__(self, simulation):
        self.simulation = simulation
        self.model = m = simulation.model
        self.work = mujoco.MjData(m)
        self.ids = np.array([m.joint(name).id for name in _ARM_NAMES])
        self.position_ids = m.jnt_qposadr[self.ids]
        self.dofs = m.jnt_dofadr[self.ids]
        self.arm = m.body('Base').id
        self.wrist = int(m.jnt_bodyid[m.joint('Wrist_Roll').id])
        base_joint = int(m.body_jntadr[simulation.base])
        if (base_joint < 0 or m.body_jntnum[simulation.base] != 1
                or m.jnt_type[base_joint] != mujoco.mjtJoint.mjJNT_FREE):
            raise ValueError('Expected a free-joint LeKiwi base')
        self.base_qpos = int(m.jnt_qposadr[base_joint])
        if not np.all(m.jnt_type[self.ids] == mujoco.mjtJoint.mjJNT_HINGE):
            raise ValueError('Expected five geometric hinge joints')
        actuator_limits = m.actuator_ctrlrange[simulation.arm_actuators[:len(self.ids)]]
        joint_limits = m.jnt_range[self.ids].copy()
        joint_limits[~m.jnt_limited[self.ids].astype(bool)] = [-np.inf, np.inf]
        self.limits = np.column_stack((np.maximum(joint_limits[:, 0], actuator_limits[:, 0]),
                                       np.minimum(joint_limits[:, 1], actuator_limits[:, 1])))
        if not np.isfinite(self.limits).all() or np.any(self.limits[:, 1] <= self.limits[:, 0]):
            raise ValueError('No finite joint and actuator limit intersection')
        self.wrist_to_mount = _matrix(simulation.tool.profile.mount_xyz_m,
                                      _mount_rotation(simulation.tool.profile.mount_rpy_deg))

    @property
    def joint_positions(self):
        return self.simulation.data.qpos[self.position_ids].copy()

    def _seed(self, base_pose):
        self.work.qpos[:] = self.simulation.data.qpos
        if base_pose is not None:
            base_pose = _pose(base_pose)
            address = self.base_qpos
            self.work.qpos[address:address + 3] = base_pose[:3, 3]
            mujoco.mju_mat2Quat(self.work.qpos[address + 3:address + 7], base_pose[:3, :3].ravel())

    def _refresh(self, q, *, camera=False):
        self.work.qpos[self.position_ids] = q
        # Minimal MuJoCo position pipeline required by mj_jac. No dynamical step.
        mujoco.mj_kinematics(self.model, self.work)
        mujoco.mj_comPos(self.model, self.work)
        if camera:
            mujoco.mj_camlight(self.model, self.work)

    def _relative_tcp(self, reference):
        if reference not in _FIXED_REFERENCE:
            raise ValueError('FK/IK reference must be world, base, or arm')
        return self.simulation.tcp_pose(reference, data=self.work)

    def _body(self, index):
        return _matrix(self.work.xpos[index], self.work.xmat[index])

    def frames(self, q=None, *, base_pose=None, goal=None, camera=None, camera_axes='opencv'):
        """Return a new mapping of T_world_frame matrices (target/camera optional)."""
        q = self.joint_positions if q is None else _array(q, (len(self.ids),), 'Arm joints')
        self._seed(base_pose)
        self._refresh(q, camera=camera is not None)
        wrist = self._body(self.wrist)
        result = {'world': np.eye(4), 'base': self._body(self.simulation.base), 'arm': self._body(self.arm),
                  'wrist': wrist, 'mount': wrist @ self.wrist_to_mount,
                  'tcp': self._relative_tcp('world'), 'object': self._body(self.simulation.object)}
        if goal is not None:
            result['target'] = _pose(goal).copy()
        if camera is not None:
            result['camera'] = world_camera_pose(self.model, self.work, camera, axes=camera_axes)
        return result

    def transform(self, source, destination, **options):
        """Return T_destination_source for two named frames in the same snapshot."""
        frames = self.frames(**options)
        if source not in frames or destination not in frames:
            raise ValueError('Unknown frame or its pose was not supplied')
        return invert_transform(frames[destination]) @ frames[source]

    def forward(self, q=None, *, reference='world', base_pose=None):
        q = self.joint_positions if q is None else _array(q, (len(self.ids),), 'Arm joints')
        self._seed(base_pose)
        self._refresh(q)
        return self._relative_tcp(reference)

    def _tcp_jacobian(self, reference, angular):
        if reference not in _FIXED_REFERENCE:
            raise ValueError('Jacobian reference must be world, base, or arm')
        linear = np.empty((3, self.model.nv))
        rotation = np.empty_like(linear) if angular else None
        tcp_pos = self._relative_tcp('world')[:3, 3].copy()
        mujoco.mj_jac(self.model, self.work, linear, rotation, tcp_pos, self.simulation.tool_body)
        to_ref = (np.eye(3) if reference == 'world' else
                  self.work.xmat[self.simulation.base if reference == 'base' else self.arm].reshape(3, 3).T)
        a = to_ref @ linear[:, self.dofs]
        return np.vstack((a, to_ref @ rotation[:, self.dofs])) if angular else a

    def jacobian(self, q=None, *, reference='world', base_pose=None, angular=True):
        """Rows vx,vy,vz then wx,wy,wz; columns the five geometric arm joints."""
        q = self.joint_positions if q is None else _array(q, (len(self.ids),), 'Arm joints')
        self._seed(base_pose)
        self._refresh(q)
        return self._tcp_jacobian(reference, angular)

    def _dexterity(self, jacobian, q):
        # Numerical threshold with weighted translational units (m/rad).
        sv = np.linalg.svd(jacobian, compute_uv=False)
        rank, maximum = int(np.sum(sv > 1e-3)), min(jacobian.shape)
        near = np.any(np.abs(q[:, None] - self.limits) <= np.radians(.5), axis=1)
        return Dexterity(rank, maximum, float(sv[-1]), rank < maximum,
                         tuple(name for name, hit in zip(_ARM_NAMES, near) if hit))

    def diagnose(self, q=None, *, orientation_scale=.10):
        if not np.isfinite(orientation_scale) or orientation_scale <= 0.:
            raise ValueError('Orientation scaling must be positive')
        q = self.joint_positions if q is None else _array(q, (len(self.ids),), 'Arm joints')
        jac = self.jacobian(q)
        jac[3:] *= orientation_scale
        return self._dexterity(jac, q)

    def solve(self, position, rotation=None, *, reference='world', q=None, base_pose=None,
              max_iterations=80, position_tolerance_m=1e-4, orientation_tolerance_rad=.006,
              orientation_scale=.10):
        """Projected damped least squares with line search; impossible targets are not success."""
        target = _array(position, (3,), 'Target XYZ')
        orientation = None if rotation is None else _rotation(rotation)
        orientation_enabled = orientation is not None
        if type(max_iterations) is not int or not 0 <= max_iterations <= 500:
            raise ValueError('Invalid maximum iteration count')
        for value in (position_tolerance_m, orientation_tolerance_rad, orientation_scale):
            if not np.isfinite(value) or value <= 0.:
                raise ValueError('Tolerances and orientation scaling must be finite and positive')
        q = self.joint_positions if q is None else _array(q, (len(self.ids),), 'Arm joints')
        low, high = self.limits.T
        q = np.clip(q, low, high)
        self._seed(base_pose)

        def evaluate(candidate):
            self._refresh(candidate)
            pose = self._relative_tcp(reference)
            delta = target - pose[:3, 3]
            pos_error = float(np.linalg.norm(delta))
            if orientation_enabled:
                angular = rotation_error(orientation, pose[:3, :3])
                return np.r_[delta, orientation_scale * angular], pos_error, float(np.linalg.norm(angular))
            return delta, pos_error, None

        residual, p, a = evaluate(q)
        reason = 'iteration_limit'
        for i in range(max_iterations + 1):
            jac = self._tcp_jacobian(reference, orientation_enabled)
            if orientation_enabled:
                jac[3:] *= orientation_scale
            if p <= position_tolerance_m and (a is None or a <= orientation_tolerance_rad):
                reason = 'converged'
                break
            if i == max_iterations:
                break
            damping = .003
            update = jac.T @ np.linalg.solve(jac @ jac.T + damping**2 * np.eye(len(residual)), residual)
            update /= max(1., float(np.max(np.abs(update))) / .3)
            cost = float(residual @ residual)
            improved = False
            for exponent in range(9):
                trial = np.clip(q + .5**exponent * update, low, high)
                if np.max(np.abs(trial - q)) < 1e-9:
                    continue
                e, np_, na = evaluate(trial)
                if float(e @ e) < cost - max(1e-13, cost * 1e-8):
                    q, residual, p, a = trial, e, np_, na
                    improved = True
                    break
            if not improved:
                self._refresh(q)
                reason = 'joint_limit_or_stalled' if self._dexterity(jac, q).near_limit else 'stalled'
                break
        return IKResult(q.copy(), reason == 'converged', p, a, i, reason, self._dexterity(jac, q))

    def compensate(self, target_world, body_velocity, dt, *, keep_orientation=False, **solve_options):
        """Target the same world TCP after anticipated base motion; no action is sent."""
        if solve_options.pop('reference', 'world') != 'world':
            raise ValueError("Base compensation requires reference='world'")
        target_world = _pose(target_world)
        predicted = predict_planar_base(self.frames()['base'], body_velocity, dt)
        return self.solve(target_world[:3, 3], target_world[:3, :3] if keep_orientation else None,
                          reference='world', base_pose=predicted, **solve_options)

    def workspace(self, samples=1024, *, seed=0, reference='arm'):
        """Finite sampled geometric workspace, without obstacle or dynamics claims."""
        if type(samples) is not int or not 1 <= samples <= 100_000:
            raise ValueError('Expected 1–100000 workspace samples')
        q = np.random.default_rng(seed).uniform(*self.limits.T, size=(samples, len(self.ids)))
        points = np.empty((samples, 3))
        self._seed(None)
        for i, joints in enumerate(q):
            self._refresh(joints)
            points[i] = self._relative_tcp(reference)[:3, 3]
        return q, points
