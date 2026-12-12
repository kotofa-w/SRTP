"""Local Rerun geometry stream for the existing MuJoCo simulation.

The SDK's serve_grpc() has no bind-address option in 0.26.2, so its bundled
CLI owns an explicitly loopback-only server. No native or web viewer starts.
"""
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import mujoco
import numpy as np
import rerun as rr
import rerun.blueprint as rrb
import rerun_cli


DEFAULT_EYE_RIGHT = np.array([3.0, -1.0, 0.0]) / math.sqrt(10)
WORLD_UP = np.array([0.0, 0.0, 1.0])
SNAPSHOT_INTERVAL = 2.0
PREVIEW_MESH_COLORS = {
    'Base': (112, 146, 169),
    'Rotation_Pitch': (198, 216, 227),
    'Upper_Arm': (37, 157, 177),
    'Lower_Arm': (180, 214, 228),
    'Wrist_Pitch_Roll': (57, 166, 181),
    'base_plate': (90, 123, 151),
    'sbc_case_bottom': (68, 93, 119),
    'sbc_case_top': (143, 168, 188),
    'wheel_hub': (51, 76, 98),
    'wheel': (164, 188, 205),
}


def axis_rotation(axis, angle_degrees):
    quaternion = np.empty(4)
    matrix = np.empty(9)
    mujoco.mju_axisAngle2Quat(quaternion, axis, math.radians(angle_degrees))
    mujoco.mju_quat2Mat(matrix, quaternion)
    return matrix.reshape(3, 3)


def mesh_outline(vertices, faces, *, boundaries=True):
    triangles = vertices[faces]
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 0
    faces = faces[valid]
    normals = normals[valid] / lengths[valid, None]
    edges = np.sort(faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1)
    order = np.lexsort((edges[:, 1], edges[:, 0]))
    edges, counts = np.unique(edges[order], axis=0, return_counts=True)
    starts = np.cumsum(counts) - counts
    shared = starts[counts == 2]
    first, second = normals[order[shared] // 3], normals[order[shared + 1] // 3]
    # Keep boundaries and sharp creases, omitting flat STL triangulation edges.
    visible = (counts == 1) & boundaries
    visible[counts == 2] = np.einsum('ij,ij->i', first, second) < math.cos(math.radians(45))
    return vertices[edges[visible]]


def hull_outline(model, mesh, vertices):
    address = model.mesh_graphadr[mesh]
    if address < 0:
        return []
    graph = model.mesh_graph
    vertex_count, face_count = map(int, graph[address:address + 2])
    # MuJoCo 3.3 stores the convex hull triangles after its adjacency lists.
    first_face = address + 2 + 3 * vertex_count + 3 * face_count
    faces = graph[first_face:first_face + 3 * face_count].reshape(-1, 3)
    return mesh_outline(vertices, faces, boundaries=False)


def surface_profile(vertices, faces, *, axis=0, sections):
    """Select the outer segments from actual cross-sections of a visible mesh."""
    axes = [axis, *(other for other in range(3) if other != axis)]
    points = vertices[:, axes]
    triangles = points[faces]
    next_vertex = triangles[:, [1, 2, 0]]
    low, high = points.min(0), points.max(0)
    center = (low + high) / 2
    angle = np.linspace(0, 2 * np.pi, 1440, endpoint=False)
    ray = np.stack((np.cos(angle), np.sin(angle)), axis=1)
    result = []
    for fraction in sections:
        section = low[0] + fraction * (high[0] - low[0])
        crosses = (triangles[..., 0] < section) != (next_vertex[..., 0] < section)
        if not crosses.any():
            continue
        first, second = triangles[crosses], next_vertex[crosses]
        weights = (section - first[:, 0]) / (second[:, 0] - first[:, 0])
        segments = (first + weights[:, None] * (second - first)).reshape(-1, 2, 3)
        # Select the largest radius from the actual surface intersections.
        # Keeping only these surface segments avoids bridging recesses.
        start, finish = (segments[..., 1:] - center[1:]).transpose(1, 0, 2)
        delta = finish - start
        with np.errstate(divide='ignore', invalid='ignore'):
            cross = delta[:, 0, None] * ray[:, 1] - delta[:, 1, None] * ray[:, 0]
            along = (start[:, 1, None] * ray[:, 0] - start[:, 0, None] * ray[:, 1]) / cross
            radius = (start[:, 1] * delta[:, 0] - start[:, 0] * delta[:, 1])[:, None] / cross
        radius = np.where((along >= 0) & (along <= 1) & (radius > 0), radius, -np.inf)
        winner = radius.argmax(axis=0)
        visible = np.isfinite(radius[winner, np.arange(len(angle))])
        result.append(segments[np.unique(winner[visible])])
    return np.concatenate(result)[..., np.argsort(axes)] if result else np.empty((0, 2, 3))


class LiveView:
    def __init__(self, sim, grpc_port):
        if isinstance(grpc_port, bool) or not isinstance(grpc_port, int) or not 1 <= grpc_port <= 65535:
            raise ValueError('Expected a TCP port between 1 and 65535')
        self.uri = f'rerun+http://127.0.0.1:{grpc_port}/proxy'
        self._process = None
        self._recording = None
        self._config = tempfile.TemporaryDirectory(prefix='srtp-rerun-')
        self._last_body_poses = None
        self._next_snapshot = -math.inf
        self._model = sim.model
        base = sim.data.xpos[sim.base]
        cube = sim.data.xpos[sim.object]
        self._pivot = (base + cube) / 2
        self._pivot[2] = max(base[2], cube[2]) + .08
        self._plate = sim.model.body('base_plate_layer_2_link').id
        self.reset_camera()
        try:
            # Refuse an occupied port rather than attaching to another experiment.
            with socket.socket() as check:
                check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                check.bind(('127.0.0.1', grpc_port))
            root = Path(self._config.name)
            config = root / 'config' / 'rerun' / 'analytics.json'
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({
                'analytics_enabled': False, 'analytics_id': 'srtp-local',
                'metadata': {}, 'config_file_path': str(config),
                'data_dir_path': str(root / 'data' / 'rerun' / 'analytics'),
            }))
            env = dict(os.environ, XDG_CONFIG_HOME=str(root / 'config'), XDG_DATA_HOME=str(root / 'data'))
            # Keep recent preview history short; full poses are republished every two seconds.
            self._process = subprocess.Popen([
                str(Path(rerun_cli.__file__).parent / 'rerun'), '--bind', '127.0.0.1',
                '--port', str(grpc_port), '--serve-grpc', '--server-memory-limit', '16MB',
            ], stdout=sys.stderr, stderr=sys.stderr, env=env)
            deadline = time.monotonic() + 10
            while True:
                if self._process.poll() is not None:
                    raise RuntimeError('Rerun loopback server exited during startup')
                try:
                    with socket.create_connection(('127.0.0.1', grpc_port), timeout=.1):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Rerun loopback server did not become ready')
                    time.sleep(.05)
            self._recording = rr.RecordingStream('srtp-lekiwi-live')
            self._recording.connect_grpc(self.uri)
            self._recording.send_blueprint(rrb.Spatial3DView(
                origin='world', name='LeKiwi', background=rrb.Background(color=[14, 21, 32]),
                line_grid=False,
            ))
            self._recording.log('world', rr.ViewCoordinates.RIGHT_HAND_Z_UP, static=True)
            # Rerun 0.26 fits its untouched view to the visible bounds. Keep the
            # fit centered at the workspace pivot as the preview geometry turns.
            corners = [
                self._pivot + (x, y, z)
                for x in (-.29, .29) for y in (-.25, .25) for z in (-.18, .18)
            ]
            # Rerun 0.39 fits robust bounds at mean ± 2σ. Center samples
            # preserve the fit without changing the corners' exact bounds.
            corners.extend([self._pivot] * 23)
            self._recording.log('world/view_bounds', rr.Points3D(
                corners, colors=[0, 0, 0, 0], radii=0,
            ), static=True)
            self._body_ids = self._log_geometry(sim)
            self._body_paths = [f'world/geoms/body_{body}' for body in self._body_ids]
            self.publish(sim, 0)
            self._recording.flush(timeout_sec=3)
        except BaseException:
            self.close()
            raise

    def _log_geometry(self, sim):
        model, data = sim.model, sim.data
        welded_to = model.body_weldid.copy()
        if model.nmocap:
            # MuJoCo welds jointless mocap bodies to the world for dynamics,
            # but their poses and those of their rigid children can move.
            for body in range(1, model.nbody):
                if model.body_mocapid[body] >= 0:
                    welded_to[body] = body
                elif model.body_jntnum[body] == 0:
                    welded_to[body] = welded_to[model.body_parentid[body]]
        bodies = set()
        option = mujoco.MjvOption()
        arm_root = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, 'so_arm100_link')
        arm_bodies = {arm_root} if arm_root >= 0 else set()
        for body in range(arm_root + 1, model.nbody):
            if model.body_parentid[body] in arm_bodies:
                arm_bodies.add(body)
        wheel_edges = {}
        for geom in range(model.ngeom):
            if not option.geomgroup[model.geom_group[geom]]:
                continue
            rgba = model.geom_rgba[geom].copy()
            material = model.geom_matid[geom]
            if material >= 0:
                rgba = model.mat_rgba[material].copy()
            if rgba[3] <= 0:
                continue
            color = np.rint(np.clip(rgba, 0, 1) * 255).astype(np.uint8)
            size = model.geom_size[geom]
            kind = model.geom_type[geom]
            jaw = model.body(model.geom_bodyid[geom]).name in ('Fixed_Jaw', 'Moving_Jaw')
            solid = {'colors': color, 'fill_mode': rr.components.FillMode.Solid}
            outline, details, boss_rim, grid = [], [], [], []
            outline_radius = .68
            if kind == mujoco.mjtGeom.mjGEOM_MESH:
                mesh = model.geom_dataid[geom]
                mesh_name = model.mesh(mesh).name
                # Leave headroom for Rerun's lighting on near-white robot parts.
                if jaw:
                    color[:3] = [226, 238, 244]
                elif mesh_name in PREVIEW_MESH_COLORS:
                    color[:3] = PREVIEW_MESH_COLORS[mesh_name]
                elif color[:3].min() >= 200:
                    color[:3] = np.rint(color[:3] * [.76, .79, .82])
                elif color[:3].max() < 85:
                    # Keep dark brackets readable against the navy background.
                    color[:3] = np.maximum(color[:3], [72, 83, 96])
                vertex = model.mesh_vertadr[mesh]
                face = model.mesh_faceadr[mesh]
                # MuJoCo has already applied mesh scale/centering. The compiled
                # geom pose below places these vertices.
                vertices = model.mesh_vert[vertex:vertex + model.mesh_vertnum[mesh]]
                faces = model.mesh_face[face:face + model.mesh_facenum[mesh]]
                # Keep flat panels and sharp recesses distinct without smoothing across seams.
                triangles = vertices[faces]
                normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
                normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
                shape = rr.Mesh3D(vertex_positions=triangles.reshape(-1, 3),
                                  vertex_normals=np.repeat(normals, 3, axis=0),
                                  albedo_factor=color)
                if model.geom_bodyid[geom] in arm_bodies:
                    # Let the material and geometry show small holes and seams.
                    details = mesh_outline(vertices, faces, boundaries=False)
                    details = details[np.linalg.norm(details[:, 1] - details[:, 0], axis=1) >= .0035]
                    if mesh_name in ('Upper_Arm', 'Lower_Arm'):
                        thin_axis = int(np.argmin(np.ptp(vertices, axis=0)))
                        outline = surface_profile(vertices, faces, axis=thin_axis, sections=(.16, .84))
                    elif mesh_name in ('Base', 'Rotation_Pitch', 'Wrist_Pitch_Roll'):
                        outline = hull_outline(model, mesh, vertices)
                elif mesh_name == 'wheel':
                    if mesh not in wheel_edges:
                        # X is the axle in the compiled wheel and hub meshes.
                        wheel_edges[mesh] = surface_profile(vertices, faces, sections=(.13, .87))
                    outline = wheel_edges[mesh]
                elif mesh_name == 'wheel_hub':
                    boss_rim = surface_profile(vertices, faces, sections=(.99,))
                    creases = mesh_outline(vertices, faces, boundaries=False)
                    # The outboard cap has a 7 mm center bore and separate fastener holes.
                    on_cap = creases[..., 0].min(axis=1) >= vertices[:, 0].max() - .0003
                    bore = np.linalg.norm(creases[..., 1:], axis=2).max(axis=1) < .0045
                    outline = creases[on_cap & bore]
                    outline_radius = .46
                elif mesh_name in ('base_plate', 'sbc_case_bottom', 'sbc_case_top'):
                    outline = hull_outline(model, mesh, vertices)
            elif kind == mujoco.mjtGeom.mjGEOM_BOX:
                if model.geom_bodyid[geom] == sim.object:
                    color[:3] = [255, 119, 41]
                elif jaw:
                    color[:3] = [88, 198, 216]
                shape = rr.Boxes3D(half_sizes=size, **solid)
            elif kind == mujoco.mjtGeom.mjGEOM_PLANE:
                # A preview patch keeps the default camera near the robot and
                # object while preserving the actual plane height.
                x = min(float(size[0]), .49) if size[0] > 0 else .49
                y = min(float(size[1]), .34) if size[1] > 0 else .34
                color[:3] = [42, 57, 74]
                center = self._pivot[0] - data.geom_xpos[geom, 0]
                patch = np.array([[-x, -y, 0], [x, -y, 0], [x, y, 0], [-x, y, 0]])
                patch[:, 0] += center
                # Static 50 mm references on the preview only, in plane coordinates.
                grid = [[(a, -y, .0003), (a, y, .0003)]
                        for a in np.arange(math.ceil((center-x)*20), (center+x)*20) / 20]
                grid.extend([[(center-x, b, .0003), (center+x, b, .0003)]
                             for b in np.arange(math.ceil(-y*20), y*20) / 20])
                shape = rr.Mesh3D(vertex_positions=patch,
                                  triangle_indices=[[0, 1, 2], [0, 2, 3]], albedo_factor=color)
            elif kind == mujoco.mjtGeom.mjGEOM_SPHERE:
                shape = rr.Ellipsoids3D(radii=float(size[0]), **solid)
            elif kind == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
                shape = rr.Ellipsoids3D(half_sizes=size, **solid)
            elif kind == mujoco.mjtGeom.mjGEOM_CAPSULE:
                shape = rr.Capsules3D(lengths=float(2 * size[1]), radii=float(size[0]),
                                     translations=[0, 0, -float(size[1])], **solid)
            elif kind == mujoco.mjtGeom.mjGEOM_CYLINDER:
                shape = rr.Cylinders3D(lengths=float(2 * size[1]), radii=float(size[0]), **solid)
            else:
                raise ValueError(f'Unsupported visible MuJoCo geom type: {kind}')
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, geom) or 'geom'
            body = welded_to[model.geom_bodyid[geom]]
            path = f'world/geoms/body_{body}/{geom}_{name}'
            self._recording.log(path, shape, static=True)
            if grid:
                self._recording.log(f'{path}/grid', rr.LineStrips3D(
                    grid, colors=[65, 85, 104], radii=rr.Radius.ui_points(.4),
                ), static=True)
            if len(outline):
                outline_color = np.rint(.16 * color[:3] + [8, 17, 26]).astype(np.uint8)
                self._recording.log(f'{path}/outline', rr.LineStrips3D(
                    outline, colors=outline_color, radii=rr.Radius.ui_points(outline_radius),
                ), static=True)
            if len(boss_rim):
                self._recording.log(f'{path}/boss_rim', rr.LineStrips3D(
                    boss_rim, colors=[165, 198, 215], radii=rr.Radius.ui_points(.88),
                ), static=True)
            if len(details):
                self._recording.log(f'{path}/details', rr.LineStrips3D(
                    details, colors=[56, 78, 94] if jaw else [112, 124, 135],
                    radii=rr.Radius.ui_points(.68 if jaw else .26),
                ), static=True)
            # All geoms welded to a body share one dynamic transform.
            inverse_rotation = data.xmat[body].reshape(3, 3).T
            self._recording.log(path, rr.Transform3D(
                translation=inverse_rotation @ (data.geom_xpos[geom] - data.xpos[body]),
                mat3x3=inverse_rotation @ data.geom_xmat[geom].reshape(3, 3),
                clear=False,
            ), static=True)
            bodies.add(body)
        return np.array(sorted(bodies - {0}), dtype=int)

    def reset_camera(self):
        self._yaw = self._pitch = 0.0
        self._rotation = np.eye(3)
        self._translation = np.zeros(3)
        self._orbit_center = self._pivot.copy()
        self._camera_changed = True

    def camera_state(self):
        return {'pivot': self._orbit_center.tolist(), 'yaw_deg': self._yaw, 'pitch_deg': self._pitch}

    def orbit(self, right, up, seconds):
        self._rotate(right * 75 * seconds, up * 45 * seconds, self._pivot)

    def drag(self, sim, dx, dy):
        # The upper circular plate moves with the chassis. Read its world center at each drag step.
        self._rotate(dx * 180, -dy * 180, sim.data.xpos[self._plate])

    def _rotate(self, delta_yaw, delta_pitch, center):
        yaw = (self._yaw + delta_yaw + 180) % 360 - 180
        pitch = max(-35.0, min(16.0, self._pitch + delta_pitch))
        if (yaw, pitch) != (self._yaw, self._pitch):
            rotation = (axis_rotation(WORLD_UP, -yaw)
                        @ axis_rotation(DEFAULT_EYE_RIGHT, pitch)).T
            # Preserve the center's displayed position even when switching pivots.
            self._translation += (self._rotation - rotation) @ center
            self._rotation = rotation
            self._orbit_center = center.copy()
            self._yaw, self._pitch = yaw, pitch
            self._camera_changed = True

    def publish(self, sim, frame):
        if self._recording is None or sim.model is not self._model:
            raise RuntimeError('LiveView requires its original active simulation')
        if self._process.poll() is not None:
            raise RuntimeError('Rerun loopback server has stopped')
        now = time.monotonic()
        # Refresh all temporal poses so a reconnect can recover after server eviction.
        snapshot = now >= self._next_snapshot
        self._recording.set_time('frame', sequence=int(frame))
        if snapshot or self._camera_changed:
            # The pinned viewer has no camera pose setter. The inverse orbit
            # rotates just its geometry, so MuJoCo and recorded poses stay real.
            self._recording.log('world/geoms', rr.Transform3D(
                translation=self._translation, mat3x3=self._rotation,
                clear=False,
            ))
            self._camera_changed = False
        # Rerun stores both transform fields as float32.
        poses = np.concatenate((sim.data.xpos[self._body_ids],
                                sim.data.xmat[self._body_ids]), axis=1, dtype=np.float32)
        changed = range(len(poses)) if snapshot else np.flatnonzero(
            np.any(poses != self._last_body_poses, axis=1),
        )
        for index in changed:
            pose = poses[index]
            self._recording.log(self._body_paths[index], rr.Transform3D(
                translation=pose[:3], mat3x3=pose[3:].reshape(3, 3),
                clear=False,
            ))
        self._last_body_poses = poses
        if snapshot:
            self._next_snapshot = now + SNAPSHOT_INTERVAL
        # The browser uses this timeline to detect a frozen preview, even at rest.
        self._recording.log('preview/frame', rr.Scalars(frame))

    def close(self):
        try:
            if self._recording is not None:
                self._recording.disconnect()
                self._recording = None
        finally:
            try:
                if self._process is not None:
                    if self._process.poll() is None:
                        self._process.terminate()
                        try:
                            self._process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            self._process.kill()
                            self._process.wait(timeout=3)
                    self._process = None
            finally:
                self._config.cleanup()
