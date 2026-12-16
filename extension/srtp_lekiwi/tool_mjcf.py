"""Project-local MJCF installation; the original upstream assets remain read-only.

Replacement geometries use face axes (normal, lateral, up). The compliant
pusher has one passive compression direction; its new DOF is not an actuator.
"""
from xml.etree import ElementTree as ET

import numpy as np

from .tools import TCP_AXES


TCP_SITE = 'srtp_tool_tcp'
COMPRESSION_JOINT = 'Tool_Compression'
COMPLIANT_MOUNT = 'CompliantMount'
# Nominal lumped split, not a measured inertial identification. At zero travel
# both sub-bodies share the rigid version's estimated mass centre and axes.
MOVING_MASS_FRACTION = .75


def _vec(values):
    return ' '.join(str(float(x)) for x in values)


def _wrist_parts(robot_path):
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
    arm.find('actuator').remove(arm.find("actuator/position[@joint='Jaw']"))
    arm.getroot().remove(arm.find('keyframe'))
    return robot, ref, arm, mount


def _write(robot, ref, arm, run_dir, name):
    arm_file = run_dir / (name + '-arm.xml')
    robot_file = run_dir / (name + '-robot.xml')
    arm.write(arm_file)
    ref.set('file', str(arm_file.resolve()))
    robot.write(robot_file)
    return robot_file.resolve()


def install_plate(robot_path, run_dir, tool):
    """The old plate layout and compiler output, kept for established scenes."""
    robot, ref, arm, mount = _wrist_parts(robot_path)
    mount.set('name', tool.body)
    centre = TCP_AXES @ [.039 - tool.thickness_m / 2, 0., -.107]
    ET.SubElement(mount, 'geom', name=tool.tcp_geom, type='box', pos=_vec(centre),
                  xyaxes=_vec([*TCP_AXES[:, 0], *TCP_AXES[:, 1]]),
                  size=_vec([tool.thickness_m / 2, tool.width_m / 2, tool.height_m / 2]),
                  mass=str(tool.mass_kg), friction=f'{tool.friction} .005 .0001',
                  rgba='.08 .58 .78 1', contype='1', conaffinity='1')
    ET.SubElement(mount, 'geom', type='capsule', fromto=_vec([0, 0, 0, *centre]),
                  size='.008', mass='0', contype='0', conaffinity='0', rgba='.25 .3 .35 1')
    return _write(robot, ref, arm, run_dir, 'plate')


def _mount_rotation(rpy_degrees):
    """Active right-hand Rz(yaw) Ry(pitch) Rx(roll), relative to stock wrist."""
    roll, pitch, yaw = np.radians(rpy_degrees)
    cr, cp, cy = np.cos((roll, pitch, yaw))
    sr, sp, sy = np.sin((roll, pitch, yaw))
    return np.array([[cy*cp, cy*sp*sr - sy*cr, cy*sp*cr + sy*sr],
                     [sy*cp, sy*sp*sr + cy*cr, sy*sp*cr - cy*sr],
                     [-sp, cp*sr, cp*cr]])


def _axes_text(axes):
    return _vec(np.r_[axes[:, 0], axes[:, 1]])


def _diag_box_inertia(total_mass, full_size):
    x, y, z = np.asarray(full_size) ** 2
    return (total_mass / 12.) * np.array([y + z, x + z, x + y])


def _mass(body, *, mass, centre, axes, inertia):
    ET.SubElement(body, 'inertial', mass=str(mass), pos=_vec(centre), xyaxes=_axes_text(axes),
                  diaginertia=_vec(inertia))


def _box(body, *, tool, centre, axes, size, mass):
    profile = tool.profile
    ET.SubElement(body, 'geom', name=tool.tcp_geom, type='box', pos=_vec(centre),
                  xyaxes=_axes_text(axes), size=_vec(size / 2), mass=str(mass),
                  friction=_vec([tool.friction, profile.friction_spin, profile.friction_roll]),
                  rgba=('.12 .61 .47 1' if profile.family == 'compliant' else '.08 .58 .78 1'),
                  contype='1', conaffinity='1')


def _adapter(mount, centre):
    if np.linalg.norm(centre) > 1e-8:
        ET.SubElement(mount, 'geom', type='capsule', fromto=_vec([0, 0, 0, *centre]),
                      size='.008', mass='0', contype='0', conaffinity='0',
                      rgba='.25 .3 .35 1')


def _site(body, position, axes):
    ET.SubElement(body, 'site', name=TCP_SITE, pos=_vec(position), xyaxes=_axes_text(axes),
                  size='.001', rgba='0 0 0 0')


def install_tool(robot_path, run_dir, tool):
    """Install a validated ToolSpec while preserving the exact OEM/plate baseline."""
    profile = tool.profile
    if profile.family == 'oem':
        return robot_path
    if tool.legacy_plate_geometry:
        return install_plate(robot_path, run_dir, tool)
    robot, ref, arm, mount = _wrist_parts(robot_path)
    axes = _mount_rotation(profile.mount_rpy_deg) @ tool.tcp_axes
    front = np.asarray(profile.contact_center_m, dtype=float)
    size = np.array([tool.thickness_m, tool.width_m, tool.height_m])
    centre = np.asarray(profile.mount_xyz_m, dtype=float) + axes @ (front - (size[0] / 2, 0., 0.))
    tcp_relative = np.asarray(getattr(profile, 'tcp_offset_m', (0., 0., 0.)), dtype=float)
    if profile.surface_tcp:
        tcp_relative = tcp_relative + (size[0] / 2, 0., 0.)
    inertia = (_diag_box_inertia(tool.mass_kg, size) if profile.inertia_kg_m2 is None
               else np.asarray(profile.inertia_kg_m2))
    identity = np.eye(3)
    if profile.family == 'rigid':
        mount.set('name', tool.body)
        _mass(mount, mass=tool.mass_kg, centre=centre, axes=axes, inertia=inertia)
        _box(mount, tool=tool, centre=centre, axes=axes, size=size, mass=0.)
        _adapter(mount, centre)
        _site(mount, centre + axes @ tcp_relative, axes)
    elif profile.family == 'compliant':
        spring = profile.compliance
        mount.set('name', COMPLIANT_MOUNT)
        moving = MOVING_MASS_FRACTION
        _mass(mount, mass=(1 - moving) * tool.mass_kg, centre=centre, axes=axes,
              inertia=(1 - moving) * inertia)
        _adapter(mount, centre)
        face = ET.SubElement(mount, 'body', name=tool.body, pos=_vec(centre), xyaxes=_axes_text(axes))
        # The numerical limit remains soft. At the stock 1 ms timestep,
        # the tight stop is two steps; no stop preload is applied at rest.
        ET.SubElement(face, 'joint', name=COMPRESSION_JOINT, type='slide', axis='-1 0 0',
                      limited='true', range=_vec([0., spring.travel_m]), ref='0', springref='0',
                      armature='0', frictionloss='0', stiffness=str(spring.stiffness_n_m),
                      damping=str(spring.damping_n_s_m), solreflimit='.002 1',
                      solimplimit='.995 .999 .0002')
        _mass(face, mass=moving * tool.mass_kg, centre=(0., 0., 0.), axes=identity,
              inertia=moving * inertia)
        _box(face, tool=tool, centre=(0., 0., 0.), axes=identity, size=size, mass=0.)
        _site(face, tcp_relative, identity)
    else:
        raise ValueError('Unsupported physical SRTP tool family')
    return _write(robot, ref, arm, run_dir, tool.name)
