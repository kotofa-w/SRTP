"""Opt-in, frozen T1/T2 MuJoCo policy feasibility; not the formal four-arm study."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import torch

from . import flow_offline as offline
from . import push_tasks as tasks

PROTOCOL = "srtp-rigid-flow-closed-loop-feasibility-v1"
SEEDS = {"pilot": (140,), "holdout": (150, 151, 152, 153)}
ARMS = ("scripted", "bc", "flow")
CHECKPOINT_SHA256 = "72d2db5ea90f07c7511913daa0e76cba51d5dc199e8350ffaa582266bc6669b4"
DEMO_MANIFEST_SHA256 = "9cc4657b189fc48392e61d386d55f49efc1cf0efe525a4ba747450caca30a61f"
SLEW = np.array([.006, .006, 2.5])
PLANAR_LIMIT = .095
YAW_LIMIT = np.degrees(.48)
BASE_RNG_SEED = 751420


def observation_features(state, quat, goal, previous):
    """Same current-frame feature order and float32 units as the offline windows."""
    s, q, goal, previous = map(lambda v: np.asarray(v, dtype=np.float32),
                               (state, quat, goal, previous))
    w, x, y, z = q
    yaw = np.arctan2(2 * (w*z + x*y), 1 - 2 * (y*y + z*z))
    return np.r_[s[6:8], np.sin(s[8]), np.cos(s[8]), s[9:11], np.sin(yaw), np.cos(yaw),
                 s[12:15], goal - s[9:11], previous].astype(np.float32, copy=False)


def bounded_command(raw, previous):
    result = np.array(raw, dtype=float, copy=True)
    if result.shape != (3,) or not np.isfinite(result).all():
        raise ValueError("Expected three finite body-velocity predictions")
    speed = np.linalg.norm(result[:2])
    if speed > PLANAR_LIMIT:
        result[:2] *= PLANAR_LIMIT / speed
    result[2] = np.clip(result[2], -YAW_LIMIT, YAW_LIMIT)
    # Move along the bounded line segment; both the velocity and axis slew caps hold.
    delta = result - previous
    scale = 1. / np.max(np.r_[1., np.abs(delta) / SLEW])
    return previous + scale * delta


def case_rng(task, seed):
    # Separate each case's sampling from run order and from model training RNG.
    return int(np.random.SeedSequence([BASE_RNG_SEED, int(task[1:]), seed]).generate_state(1)[0])


class LearnedPush:
    def __init__(self, ref, arm, mode, models, rng_seed):
        self.arm = np.asarray(arm, dtype=float)
        self.goal = ref.xy[-1].astype(np.float32)
        self.mode = mode
        self.flow, self.bc, self.norm = models
        self.previous = np.zeros(3)
        self.rng = torch.Generator().manual_seed(rng_seed)
        self.timestamps, self.features, self.raw, self.sent = [], [], [], []

    @torch.inference_mode()
    def __call__(self, obs):
        x = observation_features(obs.state, obs.object_quat, self.goal, self.previous)
        mean, scale, action_mean, action_scale = self.norm
        cond = torch.from_numpy(((x - mean) / scale)[None, :])
        if self.mode == "flow":
            noise = torch.randn((1, offline.HORIZON * len(offline.CHANNELS)), generator=self.rng)
            predicted = offline.heun(self.flow.field, noise, cond, offline.FLOW_STEPS)
        else:
            predicted = self.bc(cond)
        raw = predicted.numpy().reshape(offline.HORIZON, len(offline.CHANNELS))[0] * action_scale + action_mean
        command = bounded_command(raw, self.previous)
        # Simulation applies additional component bounds (.1 m/s, 30 deg/s) looser than ours.
        # The saved round trip is independently checked against Simulation.send_action.
        self.timestamps.append(obs.timestamp)
        self.features.append(x)
        self.raw.append(raw)
        self.sent.append(command)
        self.previous = command
        return np.r_[self.arm, command]

    def save_trace(self, path):
        with path.open("xb") as stream:
            np.savez_compressed(stream, timestamps=self.timestamps, features=self.features,
                                raw_actions=self.raw, sent_actions=self.sent)


def make_provenance(phase, arm, rng_seed):
    return {
        "controller": f"{PROTOCOL}:{arm}",
        "source_scope": "trained policy with simulator-state feedback, simulated rigid plate only; "
                        "not camera, human demonstrations, physical hardware, or formal study",
        "trajectory_source": f"learned-rigid-push-{arm}",
        "controller_parameters": {
            "phase": phase, "checkpoint_sha256": CHECKPOINT_SHA256, "arm_pose_frozen": True,
            "rolling_horizon": offline.HORIZON, "execute_actions_per_plan": 1,
            "flow_draws": int(arm == "flow"),
            "flow_heun_steps": offline.FLOW_STEPS if arm == "flow" else 0,
            "rng_seed": rng_seed if arm == "flow" else None,
            "planar_speed_limit_m_s": PLANAR_LIMIT, "yaw_speed_limit_deg_s": YAW_LIMIT,
            "per_frame_slew_caps": SLEW.tolist(), "learned_stop": False,
            "fallback_to_script": False, "features": list(offline.FEATURES),
        },
    }


def initial_identity(qpos, qvel):
    return hashlib.sha256(np.r_[qpos, qvel].astype("<f8").tobytes()).hexdigest()


def source_fingerprint():
    folder = Path(__file__).resolve().parent
    return {name: offline.digest(folder / name) for name in
            ("flow_closed_loop.py", "flow_offline.py", "push_tasks.py", "push_metrics.py",
             "simulation.py", "pushing.py", "tools.py", "tool_mjcf.py")}


def input_check(episodes, checkpoint):
    # Freeze identity and verify source episodes before creating any study output.
    manifest_path = episodes / "manifest.json"
    if offline.digest(manifest_path) != DEMO_MANIFEST_SHA256 or offline.digest(checkpoint) != CHECKPOINT_SHA256:
        raise ValueError("Study requires the frozen demonstration manifest and checkpoint bytes")
    offline.dataset(episodes)
    models = offline.load_models(checkpoint)
    if any(not torch.isfinite(param).all() for model in models[:2] for param in model.parameters()):
        raise ValueError("Non-finite model weights")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    duplicate_sets = {}
    for row in manifest["episodes"]:
        with np.load(episodes / row["id"] / "telemetry.npz", allow_pickle=False) as d:
            identity = initial_identity(d["qpos"][0], d["qvel"][0])
        duplicate_sets.setdefault(identity, []).append({"seed": row["seed"], "task": row["task"],
                                                       "split": row["split"]})
    if (len(duplicate_sets) != 10
            or any(len(rows) != 2 or len({r["seed"] for r in rows}) != 1
                   or {r["task"] for r in rows} != set(offline.TASKS) for rows in duplicate_sets.values())):
        raise ValueError("Duplicate or inconsistent initial conditions in the offline episodes")
    return models, duplicate_sets


def inspect_case(path, report, arm):
    rechecked = tasks.recheck_case(path)
    with np.load(path / "telemetry.npz", allow_pickle=False) as d:
        qpos0, qvel0 = d["qpos"][0], d["qvel"][0]
        ref_hash = hashlib.sha256(np.c_[d["reference_xy"], d["reference_yaw"]].astype("<f8").tobytes()).hexdigest()
        trace_hash = None
        if arm != "scripted":
            state, quat, actions, stamps = (d[k] for k in ("states", "object_quat", "actions", "timestamps"))
            is_active = stamps[:-1] + 1e-9 < report["active_steps"] * rechecked["timing"]["physics_timestep_s"]
            n = int(is_active.sum())
            sidecar = json.loads((path / "trajectory.json").read_text(encoding="utf-8"))
            if (n != report["max_active_frames"] or report["release_control_frame"] is not None
                    or sidecar["source"] != f"learned-rigid-push-{arm}"
                    or report["controller"] != f"{PROTOCOL}:{arm}"
                    or np.any(actions[n:, 6:] != 0)):
                raise ValueError("Learned trajectory provenance, stop or tick contract is invalid")
            with np.load(path / "policy-trace.npz", allow_pickle=False) as tr:
                expected = np.array([
                    observation_features(state[i], quat[i], d["reference_xy"][-1],
                                         np.zeros(3) if not i else actions[i-1, 6:]) for i in range(n)
                ])
                sent = tr["sent_actions"]
                if (not np.array_equal(tr["timestamps"], stamps[:n])
                        or not np.array_equal(tr["features"], expected)
                        or not np.allclose(sent, actions[:n, 6:], rtol=0, atol=1e-12)
                        or not np.isfinite(tr["raw_actions"]).all()
                        or not np.any(sent != 0)
                        or not np.allclose(np.array([bounded_command(raw, np.zeros(3) if not i else sent[i-1])
                                                     for i, raw in enumerate(tr["raw_actions"])]), sent,
                                           rtol=0, atol=1e-12)):
                    raise ValueError("Learned evidence disagrees with live states or bounded applied actions")
            trace_hash = offline.digest(path / "policy-trace.npz")
    if report["tool"]["name"] != "plate" or report["criteria"] != tasks.CRITERIA:
        raise ValueError("Unexpected tool or policy scoring criteria")
    return initial_identity(qpos0, qvel0), ref_hash, trace_hash


def report_part(path, report, arm, wall_s):
    init_id, ref_hash, trace_hash = inspect_case(path, report, arm)
    return {
        "id": path.name, "task": report["task"]["key"], "seed": report["seed"], "arm": arm,
        "initial_state_sha256": init_id, "reference_sha256": ref_hash, "criteria": report["criteria"],
        "tool": report["tool"], "max_active_frames": report["max_active_frames"],
        "settle_frames": report["settle_frames"], "control_target_hz": report["control_target_hz"],
        "physics_timestep_s": report["metrics"]["timing"]["physics_timestep_s"],
        "perturbation": report["perturbation"], "ended_by": "controller_stop" if
        report["release_control_frame"] is not None else "time_limit",
        "wall_s": wall_s, "report_sha256": offline.digest(path / "report.json"),
        "policy_trace_sha256": trace_hash, "metrics": report["metrics"],
    }


def audit_pairs(rows, seeds, offline_initial_ids):
    if len(rows) != len(seeds) * len(offline.TASKS) * len(ARMS):
        raise ValueError("Unexpected study denominator")
    unique_by_seed = {}
    for seed in seeds:
        for task in offline.TASKS:
            group = [r for r in rows if r["task"] == task and r["seed"] == seed]
            if set(r["arm"] for r in group) != set(ARMS) or len(group) != len(ARMS):
                raise ValueError("Missing or duplicate paired policy cases")
            for key in ("initial_state_sha256", "reference_sha256", "criteria", "tool", "max_active_frames",
                        "settle_frames", "control_target_hz", "physics_timestep_s", "perturbation"):
                if not all(r[key] == group[0][key] for r in group):
                    raise ValueError(f"Unpaired case {task}/{seed}: {key}")
            init = group[0]["initial_state_sha256"]
            if init in offline_initial_ids or (seed in unique_by_seed and unique_by_seed[seed] != init):
                raise ValueError("Leaked or unpaired initial state")
            unique_by_seed[seed] = init
    if len(set(unique_by_seed.values())) != len(seeds):
        raise ValueError("Duplicate evaluation initial state")


def read_verified_pilot(pilot, fingerprint, offline_initial_ids):
    previous = json.loads((pilot / "summary.json").read_text(encoding="utf-8"))
    if (previous.get("protocol") != PROTOCOL or previous["phase"] != "pilot"
            or previous["source_sha256"] != fingerprint or not previous["pilot_opened_holdout"]
            or previous.get("checkpoint_sha256") != CHECKPOINT_SHA256
            or previous.get("demo_manifest_sha256") != DEMO_MANIFEST_SHA256):
        raise ValueError("Held-out execution requires a qualifying pilot with identical source and inputs")
    rows = []
    for seed in SEEDS["pilot"]:
        for task in offline.TASKS:
            for arm in ARMS:
                path = pilot / f"{task.lower()}-seed-{seed}-{arm}"
                metadata = json.loads((path / "report.json").read_text(encoding="utf-8"))
                saved = next(r for r in previous["runs"] if r["id"] == path.name)
                row = report_part(path, metadata, arm, saved["wall_s"])
                if row != saved or (arm == "scripted" and not row["metrics"]["passed"]):
                    raise ValueError("Pilot case provenance or scripted sanity check failed")
                rows.append(row)
    audit_pairs(rows, SEEDS["pilot"], offline_initial_ids)
    return offline.digest(pilot / "summary.json"), {r["initial_state_sha256"] for r in rows}


def evaluate(episodes, checkpoint, phase, output, pilot=None):
    if phase not in SEEDS or (phase == "holdout") != (pilot is not None):
        raise ValueError("Use --pilot pointing to the archived/verified pilot for held-out execution only")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    models, initial_ids = input_check(episodes, checkpoint)
    source = source_fingerprint()
    pilot_digest = None
    excluded = set(initial_ids)
    if pilot is not None:
        pilot_digest, pilot_ids = read_verified_pilot(pilot, source, initial_ids)
        excluded |= pilot_ids
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for seed in SEEDS[phase]:
        for task in offline.TASKS:
            for arm in ARMS:
                path = output / f"{task.lower()}-seed-{seed}-{arm}"
                t0 = time.perf_counter()
                if arm == "scripted":
                    report = tasks.run_case(task, path, tool="plate", seed=seed)
                else:
                    instances = []
                    rng_seed = case_rng(task, seed)

                    def factory(ref, arm_pose):
                        policy = LearnedPush(ref, arm_pose, arm, models, rng_seed)
                        instances.append(policy)
                        return policy

                    report = tasks.run_case(task, path, tool="plate", seed=seed, controller_factory=factory,
                                            controller_provenance=make_provenance(phase, arm, rng_seed))
                    instances[0].save_trace(path / "policy-trace.npz")
                rows.append(report_part(path, report, arm, time.perf_counter() - t0))
                print(f"{path.name}: pass={report['metrics']['passed']} "
                      f"failures={','.join(report['metrics']['failure_reasons']) or 'none'}", flush=True)
    audit_pairs(rows, SEEDS[phase], excluded)
    summary = {
        "protocol": PROTOCOL, "phase": phase, "seed_order": list(SEEDS[phase]),
        "arms": list(ARMS), "tasks": list(offline.TASKS), "checkpoint_sha256": CHECKPOINT_SHA256,
        "demo_manifest_sha256": DEMO_MANIFEST_SHA256, "source_sha256": source,
        "pilot_summary_sha256": pilot_digest, "offline_unique_initial_states": len(initial_ids),
        "pilot_opened_holdout": phase == "pilot" and
        all(r["metrics"]["passed"] for r in rows if r["arm"] == "scripted"),
        "counts": {task: {arm: {"passed": sum(r["metrics"]["passed"] for r in rows
                                             if r["task"] == task and r["arm"] == arm),
                               "total": len(SEEDS[phase])} for arm in ARMS} for task in offline.TASKS},
        "runs": rows,
    }
    offline.write_json(output / "summary.json", summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=SEEDS)
    p.add_argument("episodes", type=Path)
    p.add_argument("checkpoint", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pilot", type=Path)
    a = p.parse_args()
    evaluate(a.episodes, a.checkpoint, a.phase, a.output, a.pilot)


if __name__ == "__main__":
    main()
