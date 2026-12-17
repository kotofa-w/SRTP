"""Tabletop ArUco measurement from RGB and an independent MuJoCo render rig.

The estimator uses a fixed, calibrated camera and a known 80 mm cube resting on a plane.
It never sees simulator state. Scene replication below is for image formation only.
"""
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import mujoco
import numpy as np


MARKER_ID = 23
MARKER_M = .056
CUBE_M = .080
FLOOR_Z = -.100
INK_Z = .0002
# Surveyed floor tag centres (m); each tag's printed +X points along world +X.
REFERENCES = {1: (.27, -.21), 2: (.81, -.21), 3: (.81, .21), 4: (.27, .21)}
REFERENCE_M = .072
CAMERA = 'srtp_vision_camera'
DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
CORNERS = np.array([[-1., 1.], [1., 1.], [1., -1.], [-1., -1.]]) / 2


@dataclass(frozen=True)
class Pinhole:
    width: int = 640
    height: int = 480
    fovy_deg: float = 44.

    def __post_init__(self):
        if (type(self.width) is not int or type(self.height) is not int
                or min(self.width, self.height) < 1 or not 0 < self.fovy_deg < 180):
            raise ValueError('Expected positive pixel dimensions and 0 < vertical FOV < 180°')

    @property
    def K(self):
        f = self.height / (2 * np.tan(np.deg2rad(self.fovy_deg) / 2))
        return np.array([[f, 0., (self.width - 1) / 2],
                         [0., f, (self.height - 1) / 2], [0., 0., 1.]])


@dataclass(frozen=True)
class Calibration:
    pinhole: Pinhole
    T_world_camera: np.ndarray  # T_A_B maps column vectors B -> A; OpenCV axes.
    rms_px: float


@dataclass(frozen=True)
class Pose:
    x_m: float
    y_m: float
    yaw_rad: float  # +X to +Y is positive in the world frame.


class Tracker:
    """One fixed, undistorted camera; missing/ambiguous targets return None."""

    def __init__(self):
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        params.cornerRefinementWinSize = 3
        self.detector = cv2.aruco.ArucoDetector(DICTIONARY, params)

    def _detect(self, rgb, pinhole):
        if rgb.shape != (pinhole.height, pinhole.width, 3) or rgb.dtype != np.uint8:
            raise ValueError('Expected uint8 RGB at the calibrated resolution')
        corners, ids, _ = self.detector.detectMarkers(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
        tags = {}
        if ids is not None:
            for marker, points in zip(ids.ravel(), corners):
                # Never silently choose one of several identical IDs.
                tags[marker] = None if marker in tags else points.reshape(4, 2).astype(float)
        return tags

    def calibrate(self, rgb, pinhole=Pinhole()):
        """Use sixteen floor corners only, never the moving tag or the camera pose."""
        tags = self._detect(rgb, pinhole)
        if any(tags.get(i) is None for i in REFERENCES):
            raise ValueError('Calibration requires each reference ID 1..4 exactly once')
        uv = np.vstack([tags[i] for i in REFERENCES])
        xy = np.vstack([np.asarray(centre) + CORNERS * REFERENCE_M
                        for centre in REFERENCES.values()])
        xyz = np.column_stack((xy, np.full(len(xy), FLOOR_Z + INK_Z)))
        ok, rvec, tvec = cv2.solvePnP(xyz, uv, pinhole.K, None, flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:
            raise ValueError('Camera calibration failed')
        projected, _ = cv2.projectPoints(xyz, rvec, tvec, pinhole.K, None)
        rms = float(np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - uv) ** 2, axis=1))))
        rotation = cv2.Rodrigues(rvec)[0]
        T = np.eye(4)
        T[:3, :3] = rotation.T
        T[:3, 3] = -rotation.T @ tvec.ravel()
        if (not np.isfinite(T).all() or not np.isfinite(rms) or rms > 1.5
                or T[2, 3] <= FLOOR_Z + CUBE_M
                or np.any((xyz @ rotation.T + tvec.ravel())[:, 2] <= 0)):
            raise ValueError('Invalid reference layout, depth or reprojection residual')
        return Calibration(pinhole, T, rms)

    def estimate(self, rgb, calibration):
        """Return planar pose or None; never carry observations across frames."""
        return self.measure(rgb, calibration)[0]

    def measure(self, rgb, calibration):
        """Return (estimate, upright baseline) from a single set of decoded corners."""
        uv = self._detect(rgb, calibration.pinhole).get(MARKER_ID)
        if uv is None:
            return None, None
        T = calibration.T_world_camera
        centre = T[:3, 3]
        rays = np.linalg.solve(calibration.pinhole.K, np.c_[uv, np.ones(4)].T).T @ T[:3, :3].T
        if np.any(rays[:, 2] >= -1e-9):
            return None, None
        scale = (FLOOR_Z + CUBE_M + INK_Z - centre[2]) / rays[:, 2]
        xy = centre[:2] + rays[:, :2] * scale[:, None]
        sides = np.linalg.norm(np.roll(xy, -1, axis=0) - xy, axis=1)
        if not np.isfinite(xy).all() or np.max(abs(sides / MARKER_M - 1)) > .15:
            return None, None
        # Rigid 2-D least-squares fit using *both* decoded marker axes.
        a = np.sum(CORNERS * xy)
        b = np.sum(CORNERS[:, 0] * xy[:, 1] - CORNERS[:, 1] * xy[:, 0])
        flat = Pose(*map(float, xy.mean(axis=0)), float(np.arctan2(b, a)))
        return _ground_tilt(uv, calibration, flat), flat


def _ground_tilt(uv, calibration, flat):
    """Use an observed, unambiguous top tilt only if it improves the pixel fit."""
    K = calibration.pinhole.K
    T = calibration.T_world_camera
    local = np.c_[CORNERS * MARKER_M, np.zeros(4)]
    ok, rotations, translations, _ = cv2.solvePnPGeneric(
        local, uv, K, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    if not ok:
        return flat
    camera = T[:3, 3]
    half = CUBE_M / 2

    def rms(orientation, marker):
        xyz = (local @ orientation.T + marker - camera) @ T[:3, :3]
        pixels = xyz @ K.T
        return float(np.sqrt(np.mean(np.sum((pixels[:, :2] / pixels[:, 2:] - uv)**2, axis=1))))

    c, s = np.cos(flat.yaw_rad), np.sin(flat.yaw_rad)
    err = rms(np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]),
              np.array([flat.x_m, flat.y_m, FLOOR_Z + CUBE_M + INK_Z]))
    supported = []
    for rotation, translation in zip(rotations, translations):
        R = T[:3, :3] @ cv2.Rodrigues(rotation)[0]
        if not (R[2, 2] > np.cos(np.deg2rad(30.)) and translation[2, 0] > 0):
            continue
        direction = T[:3, :3] @ translation.ravel()
        if direction[2] >= -1e-9:
            continue
        offset = R[:, 2] * (half + INK_Z)
        # Lowest cube corner touches the support plane. The observed marker
        # centre ray fixes X/Y once this height and the top offset are known.
        centre_z = FLOOR_Z + half * np.sum(np.abs(R[2]))
        marker = camera + direction * ((centre_z + offset[2] - camera[2]) / direction[2])
        pos = marker - offset
        candidate = Pose(float(pos[0]), float(pos[1]), float(np.arctan2(R[1, 0], R[0, 0])))
        supported.append((rms(R, marker), np.rad2deg(np.arccos(np.clip(R[2, 2], -1., 1.))), candidate))
    supported.sort(key=lambda p: p[0])
    if not supported:
        return flat
    first, angle, proposal = supported[0]
    if len(supported) > 1 and supported[1][0] - first < .25:
        return flat
    if not np.isfinite(first) or first > 1.5 or angle < 5. or err - first < .25:
        return flat
    return proposal


def pose_error(estimate, truth):
    """Planar centre error (mm) and unsigned wrapped heading error (degrees)."""
    yaw = estimate.yaw_rad - truth.yaw_rad
    return (float(1000 * np.hypot(estimate.x_m - truth.x_m, estimate.y_m - truth.y_m)),
            float(abs(np.rad2deg(np.arctan2(np.sin(yaw), np.cos(yaw))))))


def _vec(values):
    return ' '.join(map(str, values))


def _box(parent, centre, size, colour, **attributes):
    ET.SubElement(parent, 'geom', type='box', pos=_vec(centre), size=_vec(size),
                  rgba=_vec((*colour, 1)), mass='0', contype='0', conaffinity='0',
                  **attributes)


def _tag(parent, marker, pos, side):
    """Physical tile geometry avoids injecting projected points into the image."""
    x, y, z = pos
    cell = side / 6
    margin = side / 2 + cell
    _box(parent, (x, y, z + INK_Z / 4), (margin, margin, INK_Z / 4), (1, 1, 1))
    bits = cv2.aruco.generateImageMarker(DICTIONARY, marker, 6)
    for row, col in np.argwhere(bits == 0):
        _box(parent, (x + (col - 2.5) * cell, y + (2.5 - row) * cell, z + 3 * INK_Z / 4),
             (cell / 2, cell / 2, INK_Z / 4), (0, 0, 0))


class RenderRig:
    """Clone the run's generated MJCF. No extra geoms or steps in the source sim."""

    def __init__(self, scene, pinhole=Pinhole(), *, camera_xyz=(.54, -.30, .78)):
        self.pinhole = pinhole
        scene = Path(scene)
        tree = ET.parse(scene)
        world = tree.find('worldbody')
        cube = world.find("body[@name='object']")
        box = world.find("body[@name='object']/geom[@name='object']")
        floor = world.find("geom[@name='floor']")
        if (box is None or box.get('type') != 'box' or floor is None
                or not np.allclose(np.fromstring(box.get('size', ''), sep=' '), CUBE_M / 2)
                or not np.isclose(float(floor.get('pos', '0 0 0').split()[2]), FLOOR_Z)):
            raise ValueError('Requires the standard 80 mm push scene and floor')
        # Render rig's true extrinsics stay on the simulator side of the benchmark.
        back = np.asarray(camera_xyz) - [.54, 0., -.06]
        right = np.cross([0., 0., 1.], back)
        if np.linalg.norm(right) < 1e-9:
            right = np.array([1., 0., 0.])
        up = np.cross(back, right)
        ET.SubElement(world, 'camera', name=CAMERA, pos=_vec(camera_xyz),
                      xyaxes=_vec(np.r_[right, up]), fovy=str(pinhole.fovy_deg))
        for marker, (x, y) in REFERENCES.items():
            _tag(world, marker, (x, y, FLOOR_Z), REFERENCE_M)
        _tag(cube, MARKER_ID, (0., 0., CUBE_M / 2), MARKER_M)
        # A thin, opaque patch covers a corner and part of the code on demand.
        _box(cube, (.020, 0., CUBE_M / 2 + .001), (.018, .037, .0004),
             (.3, .35, .4), name='srtp_vision_patch')
        # Simulation writes an absolute include. Never overwrite the original XML.
        self.model = mujoco.MjModel.from_xml_string(ET.tostring(tree.getroot(), encoding='unicode'))
        self.model.vis.global_.offwidth = pinhole.width
        self.model.vis.global_.offheight = pinhole.height
        self.data = mujoco.MjData(self.model)
        self.renderer = mujoco.Renderer(self.model, width=pinhole.width, height=pinhole.height)

    def prepare(self, qpos, *, occluded=False):
        self.data.qpos[:] = qpos
        self.model.geom('srtp_vision_patch').rgba[3] = float(occluded)
        mujoco.mj_forward(self.model, self.data)
        self.renderer.update_scene(self.data, camera=CAMERA)
        # Isolate basic calibration and tracking from synthetic shadow/reflection effects.
        self.renderer.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = 0
        self.renderer.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = 0

    def capture(self):
        return self.renderer.render()

    def render(self, qpos, *, occluded=False):
        self.prepare(qpos, occluded=occluded)
        return self.capture()

    def close(self):
        self.renderer.close()
