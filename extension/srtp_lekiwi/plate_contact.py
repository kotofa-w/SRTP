"""Passive plate measurements at the solver clock, independent of controller and score."""
import mujoco
import numpy as np


SAMPLE = np.dtype([
    ("time_s", "f8"), ("face_offset_m", "f8"), ("normal_load_n", "f8"),
    ("load_center_y_m", "f8"), ("slip_m_s", "f8"),
    ("force_world_n", "f8", 3), ("moment_world_nm", "f8", 3),
    ("plate_cube_mu", "f8"), ("floor_cube_mu", "f8"),
])
POINT = np.dtype([
    ("step", "i8"), ("pos_world_m", "f8", 3), ("lever_world_m", "f8", 3),
    ("normal_world", "f8", 3), ("normal_load_n", "f8"), ("rear_y_m", "f8"),
    ("force_world_n", "f8", 3), ("couple_world_nm", "f8", 3),
    ("relative_world_m_s", "f8", 3),
])


class PlateContact:
    """Use actual collision boxes, including when a configured TCP has an offset."""

    def __init__(self, sim):
        model = sim.model
        if (sim.tool.profile.gripper or
                any(model.geom_type[g] != mujoco.mjtGeom.mjGEOM_BOX for g in (sim.tool_geom, sim.object_geom))):
            raise ValueError("Plate diagnostics require a box plate and a box object")
        if model.opt.integrator != mujoco.mjtIntegrator.mjINT_EULER:
            raise ValueError("Plate measurements require the validated Euler solver clock")
        self.sim = sim
        self.floor = model.geom("floor").id
        self.jac_cube = np.empty((3, model.nv))
        self.jac_plate = np.empty_like(self.jac_cube)
        self.wrench = np.empty(6)
        self.points = []

    def sample(self, step, solve_qvel):
        """Call just after one step with its zero-based index and pre-step velocity."""
        sim = self.sim
        m, d = sim.model, sim.data
        cube, plate = sim.object_geom, sim.tool_geom
        # Horizontal tangent of the designated rear material face, not the plate's Y.
        n = d.geom_xmat[cube].reshape(3, 3)[:, 0]
        tangent = np.array([-n[1], n[0], 0.])
        norm = np.linalg.norm(tangent)
        tangent = tangent / norm if norm > 1e-10 else np.full(3, np.nan)
        rear = d.geom_xpos[cube] - m.geom_size[cube, 0] * n
        front = d.geom_xpos[plate] + m.geom_size[plate, 0] * d.geom_xmat[plate].reshape(3, 3)[:, 0]
        offset = (front - rear) @ tangent
        load = weighted_y = weighted_slip = 0.
        force, moment = np.zeros(3), np.zeros(3)
        plate_mu = floor_mu = np.nan
        for i, c in enumerate(d.contact):
            if cube not in (c.geom1, c.geom2):
                continue
            other = c.geom1 if c.geom2 == cube else c.geom2
            if other == self.floor:
                floor_mu = c.friction[0]
            if other != plate:
                continue
            plate_mu = c.friction[0]
            if c.efc_address < 0:
                continue
            mujoco.mj_contactForce(m, d, i, self.wrench)
            # MuJoCo reports the wrench on geom2, with contact axes stored as rows.
            axes = c.frame.reshape(3, 3)
            to_cube = axes.T if c.geom2 == cube else -axes.T
            f = to_cube @ self.wrench[:3]
            force += f
            lever = c.pos - d.xipos[sim.object]
            couple = to_cube @ self.wrench[3:]
            moment += np.cross(lever, f) + couple
            weight = max(0., self.wrench[0])
            load += weight
            rear_y = (c.pos - rear) @ tangent
            weighted_y += weight * rear_y
            mujoco.mj_jac(m, d, self.jac_cube, None, c.pos, sim.object)
            mujoco.mj_jac(m, d, self.jac_plate, None, c.pos, m.geom_bodyid[plate])
            relative = (self.jac_cube - self.jac_plate) @ solve_qvel
            weighted_slip += weight * np.linalg.norm(axes[1:] @ relative)
            self.points.append((step, c.pos.copy(), lever, to_cube[:, 0].copy(),
                                weight, rear_y, f, couple, relative))
        center = weighted_y / load if load > 1e-5 else np.nan
        slip = weighted_slip / load if load > 1e-5 else np.nan
        return step * m.opt.timestep, offset, load, center, slip, force, moment, plate_mu, floor_mu
