"""Parameterized continuous pushing benchmark with an explicitly scripted state-feedback policy."""
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
import hashlib
import json
import time

import mujoco
import numpy as np

from .data import save_trajectory
from .plate_contact import PlateContact, POINT, SAMPLE
from .push_metrics import evaluate_push, wrap_angle, yaw_of
from .pushing import object_contacts, prepare_push_scene
from .simulation import PUSH_CUBE_SIDE_M, Simulation


PROTOCOL = "continuous-push-t1-t6-v1"
POLICY = "scripted-simulation-truth-planar-feedback-v2"
FPS = 30
CRITERIA = {
    "endpoint_m": .020, "orientation_deg": 10., "path_rms_m": .020,
    "minimum_coverage": .90, "minimum_contact_fraction": .45, "terminal_speed_m_s": .015,
}


@dataclass(frozen=True)
class PushTask:
    key: str
    label: str
    kind: str
    length_m: float = .050
    turn_deg: float = 0.
    radius_m: float = .160
    entry_m: float = .035
    exit_m: float = .025
    target_xy_m: tuple = (.160, .080)
    target_yaw_deg: float = 60.
    exit_tangent_deg: float = 35.

    def __post_init__(self):
        if self.kind not in ("line", "arc", "pose"):
            raise ValueError("Expected line, arc or pose task")
        if not isinstance(self.key, str) or not self.key.isalnum() or not self.key:
            raise ValueError("Task key must be alphanumeric")
        scalars = (self.length_m, self.turn_deg, self.radius_m, self.entry_m, self.exit_m,
                   *self.target_xy_m, self.target_yaw_deg, self.exit_tangent_deg)
        if not np.all(np.isfinite(scalars)) or len(self.target_xy_m) != 2:
            raise ValueError("Task dimensions and orientation must be finite")
        if self.kind == "line" and not self.length_m > 0:
            raise ValueError("Straight distance must be positive")
        if self.kind == "arc" and not (0 < abs(self.turn_deg) <= 180 and self.radius_m > 0
                                      and self.entry_m >= 0 and self.exit_m >= 0):
            raise ValueError("Invalid arc length, radius or turn")
        if self.kind == "pose" and (self.target_xy_m[0] <= 0 or abs(self.target_yaw_deg) > 180):
            raise ValueError("Pose goal must be in front and yaw within ±180°")


TASKS = {t.key: t for t in (
    PushTask("T1", "短直线", "line", length_m=.050),
    PushTask("T2", "长直线", "line", length_m=.150),
    PushTask("T3", "转弯 30°", "arc", turn_deg=30.),
    PushTask("T4", "转弯 60°", "arc", turn_deg=60.),
    PushTask("T5", "转弯 90°", "arc", turn_deg=90.),
    PushTask("T6", "目标位置与朝向", "pose"),
)}


class Reference:
    """Sampled, arc-length-ordered XY reference and independent object yaw profile."""
    def __init__(self, xy, yaw):
        self.xy = np.asarray(xy, dtype=np.float64)
        self.yaw = np.asarray(yaw, dtype=np.float64)
        self.vectors = np.diff(self.xy, axis=0)
        self.segment_lengths = np.linalg.norm(self.vectors, axis=1)
        if (self.xy.ndim != 2 or self.xy.shape[1] != 2 or self.yaw.shape != (len(self.xy),)
                or len(self.xy) < 2 or np.any(self.segment_lengths <= 0)):
            raise ValueError("Expected a non-degenerate sampled reference")
        self.stations = np.r_[0., np.cumsum(self.segment_lengths)]
        self.length = float(self.stations[-1])

    def at(self, station):
        i = min(max(np.searchsorted(self.stations, station) - 1, 0), len(self.vectors) - 1)
        f = np.clip((station - self.stations[i]) / self.segment_lengths[i], 0., 1.)
        xy = self.xy[i] + f * self.vectors[i]
        yaw = self.yaw[i] + f * (self.yaw[i+1] - self.yaw[i])
        return xy, yaw, self.vectors[i] / self.segment_lengths[i]

    def project(self, xy):
        points = np.asarray(xy, dtype=float)
        flat = np.atleast_2d(points)
        rel = flat[:, None, :] - self.xy[None, :-1, :]
        fractions = np.clip((rel * self.vectors).sum(-1) / self.segment_lengths**2, 0, 1)
        delta = rel - fractions[:, :, None] * self.vectors
        dist = np.sum(delta * delta, axis=2)
        i = np.argmin(dist, axis=1)
        row = np.arange(len(flat))
        s = self.stations[i] + fractions[row, i] * self.segment_lengths[i]
        d = np.sqrt(dist[row, i])
        return (float(s[0]), float(d[0])) if points.ndim == 1 else (s, d)


def _unit(angle):
    return np.array((np.cos(angle), np.sin(angle)))


def make_reference(task, nominal_xy=(0., 0.)):
    n = 241
    if task.kind == "line":
        xy = np.c_[np.linspace(0, task.length_m, n), np.zeros(n)]
        yaw = np.zeros(n)
    elif task.kind == "arc":
        angle = np.radians(abs(task.turn_deg))
        sign = np.sign(task.turn_deg)
        arc = task.radius_m * angle
        s = np.linspace(0, task.entry_m + arc + task.exit_m, n)
        a = np.clip((s - task.entry_m) / task.radius_m, 0, angle)
        tail = np.maximum(s - task.entry_m - arc, 0)
        xy = np.c_[np.minimum(s, task.entry_m) + task.radius_m * np.sin(a) + tail * np.cos(a),
                   sign * (task.radius_m * (1 - np.cos(a)) + tail * np.sin(a))]
        yaw = sign * a
    else:
        u = np.linspace(0, 1, n)
        end = np.asarray(task.target_xy_m)
        length = np.linalg.norm(end)
        from_tangent = np.array([length, 0])
        to_tangent = length * _unit(np.radians(task.exit_tangent_deg))
        xy = ((3*u*u - 2*u**3)[:, None] * end + (u**3 - 2*u*u + u)[:, None] * from_tangent
              + (u**3 - u*u)[:, None] * to_tangent)
        yaw = (3*u*u - 2*u**3) * np.radians(task.target_yaw_deg)
    return Reference(xy + np.asarray(nominal_xy), yaw)


@dataclass(frozen=True)
class PushObservation:
    timestamp: float
    state: np.ndarray
    object_quat: np.ndarray
    tcp_pose: np.ndarray
    tool_contact: bool
    plate_force_xy_n: tuple | None = None


class ScriptedPush:
    """A bounded velocity controller using true object and TCP pose, not a learned policy."""
    def __init__(self, reference, arm_pose, half_cube=PUSH_CUBE_SIDE_M / 2):
        self.ref = reference
        self.arm = np.asarray(arm_pose)
        self.half_cube = half_cube
        self.previous = np.zeros(3)
        self.stop_requested = False

    def feed_correction(self, observation, station):
        return 0.0

    def __call__(self, observation):
        xy = observation.state[9:11]
        yaw = yaw_of(observation.object_quat)
        theta = observation.state[8]
        tcp = observation.tcp_pose[:2, 3]
        station, _ = self.ref.project(xy)
        goal_error = np.linalg.norm(self.ref.xy[-1] - xy)
        final_angle_error = float(abs(wrap_angle(self.ref.yaw[-1] - yaw)))
        remaining = self.ref.length - station
        if (goal_error < .009 and final_angle_error < np.radians(8)
                and remaining < min(.012, .055 * self.ref.length)):
            self.stop_requested = True
            return np.r_[self.arm, 0., 0., 0.]

        ahead, desired_yaw, tangent = self.ref.at(station + .027)
        aim = ahead - xy
        if np.linalg.norm(aim) < .004:
            aim = tangent
        guide_heading = np.arctan2(aim[1], aim[0])
        error = float(wrap_angle(desired_yaw - yaw))
        route_error = float(wrap_angle(guide_heading - yaw))
        forward = _unit(yaw)
        side = _unit(yaw + np.pi/2)
        # A slight skew selects the proper corner instead of pretending a centered normal force turns the block.
        target_heading = yaw + float(np.clip(.68 * error + .25 * route_error, -.32, .32))
        offset = float(np.clip(-.065 * error - .008 * route_error, -.030, .030))
        # Position servo maintains touch; this target is never assigned to object state.
        target_tcp = xy - (self.half_cube - .006) * forward + offset * side
        approach = float(np.linalg.norm(target_tcp - tcp))
        speed = (.012 + min(.024, remaining * .32)) if observation.tool_contact or approach < .024 else .042
        feed = speed * _unit(yaw + float(np.clip(.55 * route_error + self.feed_correction(observation, station),
                                          -.55, .55)))
        tip_velocity = 2.6 * (target_tcp - tcp) + feed
        tcp_heading = np.arctan2(observation.tcp_pose[1, 0], observation.tcp_pose[0, 0])
        omega = float(np.clip(2.6 * wrap_angle(target_heading - tcp_heading), -.48, .48))
        lever = tcp - observation.state[6:8]
        center_velocity = tip_velocity - omega * np.array([-lever[1], lever[0]])
        norm = max(np.linalg.norm(center_velocity), .095)
        center_velocity *= .095 / norm
        body = np.array([center_velocity @ _unit(theta), center_velocity @ _unit(theta + np.pi/2)])
        demand = np.r_[body, np.degrees(omega)]
        # Apply a fixed, documented actuator-command slew limit across all six tasks.
        demand = self.previous + np.clip(demand - self.previous, [-.006, -.006, -2.5], [.006, .006, 2.5])
        self.previous = demand
        return np.r_[self.arm, demand]


def _init_scene(sim, seed, lateral_and_yaw=None):
    prepare_push_scene(sim)
    nominal = sim.data.xpos[sim.object, :2].copy()
    # Deterministic nominal plus paired small disturbances, with the same world goal for each seed.
    rng = np.random.default_rng(seed)
    if lateral_and_yaw is None:
        offset, yaw = (0., 0.) if seed == 0 else (float(rng.uniform(-.005, .005)), float(rng.uniform(-3., 3.)))
    else:
        offset, yaw = lateral_and_yaw
    adr = int(sim.model.jnt_qposadr[sim.model.body_jntadr[sim.object]])
    sim.data.qpos[adr+1] += offset
    sim.data.qpos[adr+3:adr+7] = [np.cos(np.radians(yaw)/2), 0., 0., np.sin(np.radians(yaw)/2)]
    mujoco.mj_forward(sim.model, sim.data)
    overlaps = [name for _, name in object_contacts(sim) if name != "world"]
    if overlaps:
        raise ValueError(f"Initial scene overlaps robot: {overlaps}")
    return nominal, {"object_xy_offset_m": [0., offset], "object_yaw_offset_deg": yaw,
                     "initial_robot_contacts": overlaps}


def _contact_sample(sim, end_body_ids):
    tool_points, other = [], set()
    model, data, target = sim.model, sim.data, sim.object_geom
    for entry in data.contact:
        a, b = entry.geom
        if a != target and b != target:
            continue
        body = int(model.geom_bodyid[b if a == target else a])
        if body in end_body_ids:
            tool_points.append(entry.pos.copy())
        elif body:
            other.add(body)
    if not tool_points:
        return False, other, np.nan
    pose = sim.tcp_pose(data=data)
    centroid = np.asarray(tool_points).mean(0)
    return True, other, float((centroid - pose[:3, 3]) @ pose[:3, 1])


def _snapshot(sim, origin_time):
    # v1 input and scoring retain the previous solve's geometry for exact replay.
    observation = sim.get_observation(pose_data=sim.data)
    observation["timestamp"] -= origin_time
    return observation


def _observe_without_side_effects(observer, sim, frame, sample, action):
    if observer is None:
        return
    arrays = tuple(getattr(sim.data, name) for name in ("qpos", "qvel", "ctrl", "qfrc_applied", "xfrc_applied"))
    before = tuple(array.copy() for array in arrays)
    original_time = sim.data.time
    observer(sim, frame, {key: value.copy() if isinstance(value, np.ndarray) else value
                          for key, value in {**sample, "action": action}.items()})
    if original_time != sim.data.time or any(not np.array_equal(a, b) for a, b in zip(arrays, before)):
        raise ValueError("Passive observer must not alter state, control, forces or simulation time")


def _write_json(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def _hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run_case(task, output, *, tool="compliant", seed=0, observer=None, controller_factory=None,
             controller_provenance=None, initial_lateral_and_yaw=None, plate_diagnostics=False,
             expose_plate_force=False):
    """Run a physical episode; use a fresh directory and preserve actual failure evidence."""
    task = TASKS[task] if isinstance(task, str) else task
    if not isinstance(task, PushTask) or type(seed) is not int or seed < 0:
        raise ValueError("Expected a PushTask and non-negative integer seed")
    if initial_lateral_and_yaw is not None:
        geometry = np.asarray(initial_lateral_and_yaw, dtype=float)
        if (geometry.shape != (2,) or not np.isfinite(geometry).all()
                or np.any(np.abs(geometry) > [.005, 3.])):
            raise ValueError("Study mirror pose must be [world-Y metres, yaw degrees] within original bounds")
        initial_lateral_and_yaw = tuple(map(float, geometry))
    if controller_provenance is not None:
        if (controller_factory is None or set(controller_provenance) != {
                "controller", "source_scope", "trajectory_source", "controller_parameters"}
                or any(not isinstance(controller_provenance[key], str) or not controller_provenance[key]
                       for key in ("controller", "source_scope", "trajectory_source"))):
            raise ValueError("Explicit provenance requires a controller factory and named descriptors")
        json.dumps(controller_provenance, allow_nan=False)
    output = Path(output)
    if expose_plate_force and not (plate_diagnostics and controller_provenance):
        raise ValueError("Force input requires plate diagnostics and explicit research provenance")
    output.mkdir(parents=True, exist_ok=False)
    sim = Simulation(output / "model", tool=tool)
    probe = PlateContact(sim) if plate_diagnostics else None
    nominal, perturbation = _init_scene(sim, seed, initial_lateral_and_yaw)
    ref = make_reference(task, nominal)
    policy = (controller_factory or ScriptedPush)(ref, sim.tool.pose)
    step_s = float(sim.model.opt.timestep)
    origin = float(sim.data.time)
    max_frames = int(np.ceil((ref.length / .026 + 6.0) * FPS))
    settle_frames = round(.9 * FPS)
    # Frame endpoints use the nearest physics step, yielding a real long-term 30 Hz.
    boundaries = np.rint(np.arange(max_frames + settle_frames + 1) / FPS / step_s).astype(int)
    if probe is not None:
        measurements = np.empty(boundaries[-1], dtype=SAMPLE)
    aligned_states, aligned_quat, aligned_tcp = [], [], []

    def record_current_pose():
        current = sim.current_poses()
        observation = sim.get_observation(pose_data=current)
        aligned_states.append(observation["state"])
        aligned_quat.append(observation["object_quat"])
        aligned_tcp.append(sim.tcp_pose(data=current))

    end_bodies = {sim.model.body(name).id for name in sim.tool.contact_bodies}
    rows, qpos, qvel, tcp, contact, non_tool, centroid, latency = [], [], [], [], [], [], [], []
    non_tool_names = Counter()
    step_count = 0
    active_steps = None
    stop_frame = None
    on = False
    settle_action = np.r_[sim.tool.pose, 0., 0., 0.]
    sample = _snapshot(sim, origin)
    _observe_without_side_effects(observer, sim, 0, sample, settle_action)
    for frame, n_steps in enumerate(np.diff(boundaries)):
        if active_steps is None and (frame == max_frames or getattr(policy, "stop_requested", False)):
            active_steps = step_count
            stop_frame = frame if frame < max_frames else None
        if active_steps is not None and step_count >= active_steps and (
                frame >= (stop_frame if stop_frame is not None else max_frames) + settle_frames):
            break
        pose = sim.tcp_pose(data=sim.data)
        started_ns = time.perf_counter_ns()
        if active_steps is None:
            force_xy = None
            if expose_plate_force and frame and on:
                # Only the preceding completed control interval, including unloaded ticks.
                window = measurements[boundaries[frame-1]:step_count]
                if window[-1]["normal_load_n"] > 1e-5:
                    force_xy = tuple(window["force_world_n"][:, :2].mean(axis=0))
            command = policy(PushObservation(sample["timestamp"], sample["state"].copy(),
                                             sample["object_quat"].copy(), pose.copy(), on, force_xy))
        else:
            command = settle_action
        latency.append((time.perf_counter_ns() - started_ns) * 1e-6)
        used = sim.send_action(command)
        rows.append((sample, used.copy()))
        qpos.append(sim.data.qpos.copy())
        qvel.append(sim.data.qvel.copy())
        tcp.append(pose)
        record_current_pose()
        for _ in range(int(n_steps)):
            if probe is not None:
                solve_qvel = sim.data.qvel.copy()
            sim.step(step_s)
            if probe is not None:
                measurements[step_count] = probe.sample(step_count, solve_qvel)
            on, foreign, shift = _contact_sample(sim, end_bodies)
            contact.append(on)
            non_tool.append(bool(foreign))
            non_tool_names.update(sim.model.body(i).name for i in foreign)
            centroid.append(shift)
            step_count += 1
        sample = _snapshot(sim, origin)
        _observe_without_side_effects(observer, sim, frame + 1, sample, used)
    rows.append((sample, sim.action.copy()))
    qpos.append(sim.data.qpos.copy())
    qvel.append(sim.data.qvel.copy())
    tcp.append(sim.tcp_pose(data=sim.data))
    record_current_pose()
    if active_steps is None:
        active_steps = step_count
    times = np.array([sample["timestamp"] for sample, _ in rows])
    states = np.array([sample["state"] for sample, _ in rows])
    quaternion = np.array([sample["object_quat"] for sample, _ in rows])
    actions = np.array([command for _, command in rows])
    metrics = evaluate_push(ref, times, states[:, 9:11], quaternion, actions, contact=contact,
                            non_tool_contact=non_tool, offset_m=centroid, step_s=step_s,
                            active_steps=active_steps, latency_ms=latency, stop_frame=stop_frame,
                            criteria=CRITERIA)
    meta = {
        "protocol": PROTOCOL, "task": asdict(task), "scene": "push", "tool": sim.tool.to_dict(),
        "source_scope": "simulation truth feedback; not trained, human, camera, or hardware performance",
        "controller": POLICY if controller_factory is None else "externally supplied controller",
        "controller_parameters": ({"lookahead_m": .027, "yaw_lookahead_m": .027, "virtual_overlap_m": .006,
                                   "tip_position_gain_s_inv": 2.6, "tool_yaw_gain_s_inv": 2.6,
                                   "planar_speed_limit_m_s": .095, "yaw_speed_limit_rad_s": .48,
                                   "per_frame_slew_limits": [.006, .006, 2.5],
                                   "stop_position_m": .009, "stop_yaw_deg": 8.,
                                   "minimum_station_before_stop_fraction": .945}
                                  if controller_factory is None else None),
        "seed": seed, "perturbation": perturbation, "nominal_world_xy_m": nominal.tolist(),
        "criteria": dict(CRITERIA), "reference_length_m": ref.length, "control_target_hz": FPS,
        "max_active_frames": max_frames, "settle_frames": settle_frames,
        "cube_side_m": PUSH_CUBE_SIDE_M, "mujoco": mujoco.__version__, "numpy": np.__version__,
        "object_qpos_changes_after_initialization": 0, "external_forces_applied": False,
        "telemetry_timing": {
            "timestamps": "qpos, qvel, post_states, post_object_quat, post_tcp_world",
            "solver_pose_times": "v1 states[6:12], object_quat, tcp_world (policy and original score)",
            "contact": "solver step start i * physics_timestep_s",
            "state_velocity": "wheel odometry, not measured chassis velocity",
        },
        "plate_diagnostics": bool(plate_diagnostics),
    }
    if initial_lateral_and_yaw is not None:
        meta["perturbation_source"] = "explicit mirror setup applied once before the first control frame"
    trajectory_source = "scripted-continuous-push"
    if controller_provenance is not None:
        trajectory_source = controller_provenance["trajectory_source"]
        meta.update({key: value for key, value in controller_provenance.items()
                     if key != "trajectory_source"})
    extra = {}
    if probe is not None:
        extra["plate_contact"] = measurements[:step_count]
        extra["plate_points"] = np.asarray(probe.points, dtype=POINT)
    np.savez_compressed(output / "telemetry.npz", timestamps=times, states=states, actions=actions,
                        solver_pose_times=np.maximum(0., times - step_s),
                        post_states=aligned_states, post_object_quat=aligned_quat, post_tcp_world=aligned_tcp,
                        object_quat=quaternion, qpos=qpos, qvel=qvel, tcp_world=tcp,
                        tool_contact=np.asarray(contact, dtype=np.bool_),
                        non_tool_contact=np.asarray(non_tool, dtype=np.bool_),
                        contact_offset_m=centroid, control_compute_ms=latency,
                        reference_xy=ref.xy, reference_yaw=ref.yaw, **extra)
    save_trajectory(output / "trajectory.npz", rows, source=trajectory_source, metadata=meta)
    report = {
        **meta, "frames": len(rows), "physics_steps": step_count, "active_steps": active_steps,
        "release_control_frame": stop_frame, "foreign_steps_by_body": dict(sorted(non_tool_names.items())),
        "metrics": metrics,
        "assets_sha256": {name: _hash(output / name) for name in
                          ("trajectory.npz", "trajectory.json", "telemetry.npz")},
    }
    _write_json(output / "report.json", report)
    return report


def recheck_case(output):
    """Verify stored bytes and recompute the report from lossless observations, no rerun."""
    root = Path(output)
    expected = ("trajectory.npz", "trajectory.json", "telemetry.npz")
    report = json.loads((root / "report.json").read_text(encoding="utf-8"))
    if report.get("protocol") != PROTOCOL or set(report.get("assets_sha256", ())) != set(expected):
        raise ValueError("Not a supported continuous-push episode")
    if any(_hash(root / name) != report["assets_sha256"][name] for name in expected):
        raise ValueError("Stored episode bytes do not match the report")
    with np.load(root / "telemetry.npz", allow_pickle=False) as raw:
        ref = Reference(raw["reference_xy"], raw["reference_yaw"])
        measured = evaluate_push(
            ref, raw["timestamps"], raw["states"][:, 9:11], raw["object_quat"], raw["actions"],
            contact=raw["tool_contact"], non_tool_contact=raw["non_tool_contact"],
            offset_m=raw["contact_offset_m"], step_s=report["metrics"]["timing"]["physics_timestep_s"],
            active_steps=report["active_steps"], latency_ms=raw["control_compute_ms"],
            stop_frame=report["release_control_frame"], criteria=report["criteria"])
    if measured != report["metrics"]:
        raise ValueError("Stored episode metrics do not reproduce")
    return measured


def run_suite(output, *, tasks=None, seeds=(0, 1, 2), tool="compliant", plate_diagnostics=False):
    cases = list(TASKS if tasks is None else tasks)
    seeds = list(seeds)
    if not cases or len(cases) != len(set(cases)) or not set(cases) <= TASKS.keys():
        raise ValueError("Choose distinct known task keys")
    if not seeds or len(seeds) != len(set(seeds)) or any(type(seed) is not int or seed < 0 for seed in seeds):
        raise ValueError("Choose distinct non-negative integer seeds")
    root = Path(output)
    root.mkdir(parents=True, exist_ok=False)
    results = []
    for key in cases:
        for seed in seeds:
            dirname = f"{key.lower()}-seed-{seed}"
            try:
                report = run_case(key, root / dirname, seed=seed, tool=tool,
                                  plate_diagnostics=plate_diagnostics)
            except (OSError, RuntimeError, ValueError) as exc:
                failure = {"task": key, "seed": seed, "status": "execution_error", "detail": str(exc)}
                _write_json(root / (dirname + "-error.json"), failure)
                results.append(failure)
                continue
            results.append({"task": key, "seed": seed, "status": "completed", "directory": dirname,
                            "metrics": report["metrics"]})
    def tally(subset):
        return {"attempts": len(subset), "passes": sum(item.get("metrics", {}).get("passed", False)
                                                       for item in subset),
                "execution_errors": sum(item["status"] == "execution_error" for item in subset)}
    counts = tally(results)
    summary = {"protocol": PROTOCOL, **counts, "pass_rate": counts["passes"] / counts["attempts"],
               "by_task": {key: tally([r for r in results if r["task"] == key]) for key in cases},
               "cases": results}
    _write_json(root / "benchmark.json", summary)
    return summary
