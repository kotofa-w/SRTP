"""Recorded advisory routes and an observed tool contact signal (no controller hooks)."""
from math import cos, isfinite, radians

ROUTE_LABELS = {
    None: '不显示路线',
    'T1': 'T1 · 短直线 50 mm',
    'T2': 'T2 · 长直线 150 mm',
    'T3': 'T3 · 左转 30°',
    'T4': 'T4 · 左转 60°',
    'T5': 'T5 · 左转 90°',
}
MIN_NORMAL_LOAD_N = 1e-5
_PLATE_FACE_MARGIN_M = .0015
_PLATE_NORMAL_LIMIT = cos(radians(20))


def route_key(value):
    if value is not None and (not isinstance(value, str) or value not in ROUTE_LABELS):
        raise ValueError('请选择有效的手工录制参考路线。')
    return value


def build_route(key, sim, *, object_xy=None):
    """Freeze exact protocol samples, translated to the current cube's world XY."""
    if route_key(key) is None:
        return None
    # Delay importing research/controller code until a non-default route is used.
    from .push_tasks import CRITERIA, PROTOCOL, TASKS, make_reference
    import numpy as np
    p = (sim.get_observation()['state'][9:11].copy() if object_xy is None
         else np.asarray(object_xy, dtype=float))
    model = sim.model
    floor = model.geom('floor').id
    floor_z = float(sim.data.geom_xpos[floor, 2])
    ref = make_reference(TASKS[key], p)
    return {'id': key, 'protocol': PROTOCOL, 'schema': 1,
            'frame': 'mujoco_world_xy_m', 'anchor': 'cube_center_at_recording_start',
            'initial_direction': '+world_x', 'origin_xy_m': p.tolist(),
            'floor_z_m': floor_z, 'reference_xy_m': ref.xy.tolist(),
            'reference_yaw_rad': ref.yaw.tolist(), 'goal_radius_m': CRITERIA['endpoint_m']}


def tool_contact_geoms(sim):
    if not sim.tool.profile.gripper:
        # A rigid plate may share a body with its connector. Only the working plate
        # collision geom counts, not the connector or the rest of the robot.
        return frozenset((sim.tool_geom,))
    m = sim.model
    names = sim.tool.contact_bodies
    return frozenset(g for g in range(m.ngeom) if m.body(m.geom_bodyid[g]).name in names)


def solved_tool_contact(sim, tool_geoms):
    """Read the latest completed solver step, never rendered/reconstructed collision."""
    import mujoco
    import numpy as np
    if not tool_geoms:
        return 'unknown'
    load_unknown = False
    force = np.empty(6)
    plate = None
    if not sim.tool.profile.gripper:
        # The tool MJCF defines +local X as the working-face normal. Evaluate
        # solver poses and contact frames from the same step as the wrench.
        g = sim.tool_geom
        axes = sim.data.geom_xmat[g].reshape(3, 3)
        plate = (axes, sim.data.geom_xpos[g], sim.model.geom_size[g])
    for i, contact in enumerate(sim.data.contact):
        a, b = contact.geom1, contact.geom2
        if a == sim.object_geom and b in tool_geoms or b == sim.object_geom and a in tool_geoms:
            if contact.efc_address < 0:
                continue
            if plate is not None:
                axes, center, half_size = plate
                pt = axes.T @ (contact.pos - center)
                normal = contact.frame[:3] if b == sim.object_geom else -contact.frame[:3]
                if (abs(pt[0] - half_size[0]) > _PLATE_FACE_MARGIN_M
                        or np.any(abs(pt[1:]) > half_size[1:] + _PLATE_FACE_MARGIN_M)
                        or normal @ axes[:, 0] < _PLATE_NORMAL_LIMIT):
                    continue
            mujoco.mj_contactForce(sim.model, sim.data, i, force)
            if not isfinite(force[0]):
                load_unknown = True
            elif force[0] > MIN_NORMAL_LOAD_N:
                return 'loaded'
    return 'unknown' if load_unknown else 'unloaded'
