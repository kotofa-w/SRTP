"""Tool configuration and installation on the SO-ARM100 wrist roll flange."""
from dataclasses import dataclass, asdict
from math import isfinite
from xml.etree import ElementTree as ET

import numpy as np


# Columns: push normal, lateral, up in the wrist-roll frame at the nominal pose.
_NORMAL = np.array([-.96241764, -.27157373, 0.])
_NORMAL /= np.linalg.norm(_NORMAL)
_LATERAL = np.array([0., 0., 1.])
TCP_AXES = np.column_stack((_NORMAL, _LATERAL, np.cross(_NORMAL, _LATERAL)))


@dataclass(frozen=True)
class PushCalibration:
    """Nominal controller geometry, not a property of the simulated mesh."""
    reach_m: float
    unload_supported: bool = False
    pose: tuple = (0., 29.46182339, 10.32118446, 34.45842732, 0., 0.)


PUSH_CALIBRATIONS = {
    'claw': PushCalibration(.320, unload_supported=True),
    'plate': PushCalibration(.340),
}


@dataclass(frozen=True)
class ToolSpec:
    name: str = 'claw'
    width_m: float = .090
    height_m: float = .050
    thickness_m: float = .008
    mass_kg: float = .080
    friction: float = .8

    def __post_init__(self):
        if not isinstance(self.name, str) or self.name not in PUSH_CALIBRATIONS:
            raise ValueError('Expected claw or plate')
        for value in (self.width_m, self.height_m, self.thickness_m, self.mass_kg, self.friction):
            if type(value) not in (float, int) or not isfinite(value) or value <= 0:
                raise ValueError('Tool parameters must be finite positive numbers')

    def to_dict(self):
        return asdict(self) if self.name == 'plate' else {'name': 'claw'}

    @property
    def control(self):
        return PUSH_CALIBRATIONS[self.name]

    @property
    def pose(self):
        return self.control.pose

    @property
    def contact_bodies(self):
        if self.name == 'plate':
            return frozenset({'PushPlate'})
        return frozenset({'Fixed_Jaw', 'Moving_Jaw', 'Wrist_Pitch_Roll'})

    @property
    def reach_m(self):
        return self.control.reach_m

    @property
    def body(self):
        return 'Fixed_Jaw' if self.name == 'claw' else 'PushPlate'

    @property
    def tcp_geom(self):
        return 'fixed_jaw_pad_1' if self.name == 'claw' else 'push_face'


def resolve_tool(value=None):
    if isinstance(value, ToolSpec):
        return value
    if isinstance(value, dict):
        if 'name' not in value or (value['name'] == 'claw' and len(value) != 1):
            raise ValueError('Invalid tool metadata')
        try:
            return ToolSpec(**value)
        except TypeError as exc:
            raise ValueError('Invalid tool parameters') from exc
    return ToolSpec('claw' if value is None else value)


def _vec(values):
    return ' '.join(str(float(x)) for x in values)


def install_plate(robot_path, run_dir, tool):
    """Generate private MJCF includes. Never edit the installed robot assets."""
    robot = ET.parse(robot_path)
    for mesh in robot.findall('asset/mesh'):
        mesh.set('file', str(robot_path.parent / mesh.get('file')))
    ref = robot.find("asset/model[@name='so_arm100']")
    arm_path = (robot_path.parent / ref.get('file')).resolve()
    arm = ET.parse(arm_path)
    compiler = arm.find('compiler')
    compiler.set('meshdir', str(arm_path.parent / compiler.get('meshdir')) + '/')
    mount = arm.find(".//body[@name='Fixed_Jaw']")
    for child in list(mount):
        if child.get('name') != 'Wrist_Roll':
            mount.remove(child)
    mount.set('name', tool.body)
    arm.find('actuator').remove(arm.find("actuator/position[@joint='Jaw']"))
    arm.getroot().remove(arm.find('keyframe'))
    # Nominal face centre relative to the wrist: 39 mm forward, 107 mm down.
    centre = TCP_AXES @ [.039 - tool.thickness_m / 2, 0., -.107]
    ET.SubElement(mount, 'geom', name=tool.tcp_geom, type='box', pos=_vec(centre),
                  xyaxes=_vec([*_NORMAL, *_LATERAL]),
                  size=_vec([tool.thickness_m / 2, tool.width_m / 2, tool.height_m / 2]),
                  mass=str(tool.mass_kg), friction=f'{tool.friction} .005 .0001',
                  rgba='.08 .58 .78 1', contype='1', conaffinity='1')
    # The adapter is visual only. Its mass is included in the plate approximation.
    ET.SubElement(mount, 'geom', type='capsule', fromto=_vec([0, 0, 0, *centre]),
                  size='.008', mass='0', contype='0', conaffinity='0', rgba='.25 .3 .35 1')
    arm_file = run_dir / 'plate-arm.xml'
    robot_file = run_dir / 'plate-robot.xml'
    arm.write(arm_file)
    ref.set('file', str(arm_file.resolve()))
    robot.write(robot_file)
    return robot_file.resolve()
