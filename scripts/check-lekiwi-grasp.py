"""Check that the live 30 mm cube can be grasped and lifted by the actuators."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.live_session import GRASP_START_ARM_DEGREES
from srtp_lekiwi.pushing import object_contacts, prepare_push_scene
from srtp_lekiwi.simulation import GRASP_CUBE_SIDE_M, Simulation


def check_grasp(output):
    sim = Simulation(output, cube_side_m=GRASP_CUBE_SIDE_M)
    model, data = sim.model, sim.data
    fixed = model.geom('fixed_jaw_pad_1').id
    moving = model.geom('moving_jaw_pad_1').id
    open_angle = np.degrees(model.jnt_range[sim.arm_joint_ids[-1], 1])
    pose = np.array([*GRASP_START_ARM_DEGREES, open_angle])
    prepare_push_scene(sim, pose=pose)
    assert np.allclose(model.geom_size[sim.object_geom] * 2, GRASP_CUBE_SIDE_M)

    # Put the cube on the floor between open jaws once. After setup, only
    # actuator commands and MuJoCo contacts can move it.
    normal = data.geom_xmat[fixed].reshape(3, 3)[:, 0]
    moving_projection = np.abs(data.geom_xmat[moving].reshape(3, 3).T @ normal)
    clearance = ((data.geom_xpos[fixed] - data.geom_xpos[moving]) @ normal
                 - model.geom_size[fixed, 0] - moving_projection @ model.geom_size[moving])
    assert clearance > GRASP_CUBE_SIDE_M
    cube = data.geom_xpos[fixed] - .019 * normal
    cube[2] = sim.object_start_z
    address = model.jnt_qposadr[model.body_jntadr[sim.object]]
    data.qpos[address:address + 7] = [*cube, 1., 0., 0., 0.]
    mujoco.mj_forward(model, data)
    assert all(name == 'world' for _, name in object_contacts(sim))
    sim.step(.12)
    initial_z = float(data.xpos[sim.object, 2])
    jaws = {'Fixed_Jaw', 'Moving_Jaw'}
    command = pose.copy()
    closed_samples = 0
    for frame in range(120):
        command[-1] = open_angle * (1 - min(1, frame / 65))
        sim.send_action(np.r_[command, 0., 0., 0.])
        sim.step(.003)
        closed_samples += jaws <= {name for _, name in object_contacts(sim)}

    held_samples = 0
    for frame in range(200):
        lift = command.copy()
        delta = 14 * min(1, frame / 95)
        lift[1] -= delta
        lift[3] += delta
        sim.send_action(np.r_[lift, 0., 0., 0.])
        sim.step(.004)
        elevated = data.xpos[sim.object, 2] - initial_z > .01
        held_samples += int(elevated and jaws <= {name for _, name in object_contacts(sim)})
    final_lift = float(data.xpos[sim.object, 2]) - initial_z
    assert closed_samples >= 5 and held_samples >= 30 and final_lift > .012
    assert jaws <= {name for _, name in object_contacts(sim)}
    return dict(cube_side_m=GRASP_CUBE_SIDE_M, measured_open_clearance_m=float(clearance),
                two_jaw_contact_samples=closed_samples, raised_two_jaw_samples=held_samples,
                lift_sample_period_s=.004, final_lift_m=final_lift,
                initial_alignment='cube placed on floor between open jaws during setup')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='srtp-grasp-check-') as directory:
        print(json.dumps(check_grasp(Path(directory)), indent=2))
