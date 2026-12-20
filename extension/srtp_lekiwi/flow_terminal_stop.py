"""Matched rigid T1/T2 trial of a terminal-only assist; opt-in MuJoCo research."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import torch

from . import flow_closed_loop as base
from . import flow_offline as offline
from . import push_tasks as tasks

PROTOCOL = "srtp-rigid-bc-cfm-terminal-stop-ablation-v1"
SEEDS = {"pilot": (160,), "holdout": (170, 171, 172, 173, 174, 175)}
ARMS = ("scripted", "bc", "flow", "bc_stop", "flow_stop")
REMAINING_M, LATERAL_M, CONFIRM_TICKS = .004, .012, 2
PRIOR_SHA = (
    "29ebbac2615899025e19ef23bbb17ea99c0fecb1aaeecc2e715502cc75adc887",
    "35e57ae727c462b81167bd047992f772d693532859839d2a92614d1bc76a85e3"
)
PHYSICAL_KEYS = ("timestamps", "states", "actions", "object_quat", "qpos", "qvel", "tcp_world")
CONTACT_KEYS = ("tool_contact", "non_tool_contact", "contact_offset_m")


class StopGate:
    """Confirm proximity to a known goal from current planar object observations."""

    def __init__(self, start, goal):
        self.goal = np.asarray(goal, dtype=float)
        delta = self.goal - np.asarray(start, dtype=float)
        length = float(np.linalg.norm(delta))
        if not np.isfinite(length) or not length > 0:
            raise ValueError("Stop assistance requires a nondegenerate reference line")
        self.forward = delta / length
        self.side = np.array([-self.forward[1], self.forward[0]])
        self.consecutive = 0
        self.latched = False

    def update(self, observed_xy):
        error = self.goal - np.asarray(observed_xy, dtype=float)
        remaining = float(error @ self.forward)
        lateral = float(error @ self.side)
        if not np.isfinite((remaining, lateral)).all():
            raise ValueError("Stop gate observations must be finite")
        qualifies = remaining <= REMAINING_M and abs(lateral) <= LATERAL_M
        self.consecutive = self.consecutive + 1 if qualifies else 0
        self.latched |= self.consecutive >= CONFIRM_TICKS
        return self.latched, remaining, lateral, self.consecutive


class StopAssistedPush:
    """Delegate unchanged until latch, then only decelerate the existing base command."""

    def __init__(self, ref, arm, learner):
        self.gate = StopGate(ref.xy[0], ref.xy[-1])
        self.learner = learner
        self.arm = np.asarray(arm, dtype=float)
        self.previous = np.zeros(3)
        self.stop_requested = False
        self.trace = []

    def __call__(self, observation):
        brake, remaining, lateral, consecutive = self.gate.update(observation.state[9:11])
        if brake:
            applied = base.bounded_command(np.zeros(3), self.previous)
            self.stop_requested = not np.any(applied)
            command = np.r_[self.arm, applied]
        else:
            command = self.learner(observation)
        self.previous = command[6:].copy()
        self.trace.append((observation.timestamp, int(brake), remaining, lateral, consecutive, *self.previous))
        return command

    def save(self, path):
        self.learner.save_trace(path / "policy-trace.npz")
        with (path / "stop-trace.npz").open("xb") as stream:
            entries = np.asarray(self.trace, dtype=float)
            np.savez_compressed(stream, timestamps=entries[:, 0], braking=entries[:, 1].astype(bool),
                                remaining_m=entries[:, 2], lateral_m=entries[:, 3],
                                consecutive=entries[:, 4].astype(int), sent_actions=entries[:, 5:])


def sha_config():
    return {**base.source_fingerprint(),
            "flow_terminal_stop.py": offline.digest(Path(__file__)),
            "data.py": offline.digest(Path(__file__).with_name("data.py"))}


def prior_state_ids(prior_pilot, prior_holdout):
    paths = (prior_pilot, prior_holdout)
    if tuple(offline.digest(p) for p in paths) != PRIOR_SHA:
        raise ValueError("Prior independent summaries must match the frozen original archives")
    result = set()
    for path in paths:
        summary = json.loads(path.read_text(encoding="utf-8"))
        result.update(r["initial_state_sha256"] for r in summary["runs"])
    if len(result) != 5:
        raise ValueError("Invalid prior initial-condition groups")
    return result


def stop_provenance(phase, arm, rng_seed):
    source = base.make_provenance(phase, arm, rng_seed)
    return {
        **source,
        "controller": f"{PROTOCOL}:{arm}_stop",
        "trajectory_source": f"learned-rigid-push-{arm}-terminal-assisted",
        "source_scope": "learned simulated-state mover plus optional terminal-only assist; "
                        "no contact recovery, visual control, hardware, or default change",
        "controller_parameters": {
            **source["controller_parameters"],
            "terminal_assist": {"remaining_m_ceiling": REMAINING_M, "lateral_abs_m_max": LATERAL_M,
                                "confirmation_ticks": CONFIRM_TICKS, "latches": True},
        },
    }


def guard_recheck(path, report):
    with np.load(path / "telemetry.npz", allow_pickle=False) as d, \
            np.load(path / "stop-trace.npz", allow_pickle=False) as trace, \
            np.load(path / "policy-trace.npz", allow_pickle=False) as learner:
        state, quat, commands, stamps = (d[k] for k in ("states", "object_quat", "actions", "timestamps"))
        ref = d["reference_xy"]
        spin = StopGate(ref[0], ref[-1])
        dt = report["metrics"]["timing"]["physics_timestep_s"]
        active_n = int(np.count_nonzero(stamps[:-1] + 1e-9 < report["active_steps"] * dt))
        modes = [spin.update(s[9:11]) for s in state[:active_n]]
        mode = np.asarray(modes)
        braking_frames = np.flatnonzero(mode[:, 0])
        trigger = int(braking_frames[0]) if braking_frames.size else None
        before = active_n if trigger is None else trigger
        saved = np.column_stack(tuple(trace[name] for name in
                                     ("braking", "remaining_m", "lateral_m", "consecutive")))
        if (not np.array_equal(mode, saved)
                or not np.array_equal(trace["timestamps"], stamps[:active_n])
                or not np.allclose(trace["sent_actions"], commands[:active_n, 6:], rtol=0, atol=1e-12)
                or np.any(commands[active_n:, 6:] != 0)
                or not np.array_equal(learner["timestamps"], stamps[:before])):
            raise ValueError("Guard timing or active command trace disagrees with simulation evidence")
        expected_features = np.array([
            base.observation_features(state[i], quat[i], ref[-1], np.zeros(3) if not i else commands[i-1, 6:])
            for i in range(before)
        ]).reshape(before, len(offline.FEATURES))
        if (not np.array_equal(learner["features"].reshape(expected_features.shape), expected_features)
                or not np.allclose(learner["sent_actions"], commands[:before, 6:], rtol=0, atol=1e-12)
                or not np.isfinite(learner["raw_actions"]).all()):
            raise ValueError("Unshielded learner's trace is not causal or does not match the commands")
        previous = np.zeros(3)
        first_zero = None
        for i in range(active_n):
            raw = learner["raw_actions"][i] if i < before else np.zeros(3)
            applied = base.bounded_command(raw, previous)
            if not np.allclose(applied, commands[i, 6:], rtol=0, atol=1e-12):
                raise ValueError("Guard or learner violates the frozen action limiter")
            previous = applied
            if i >= before and not np.any(applied) and first_zero is None:
                first_zero = i
        release = report["release_control_frame"]
        if release is not None and (first_zero is None or first_zero + 1 != release or release != active_n):
            raise ValueError("Zero command and release indices disagree")
        if (release is None) != (active_n == report["max_active_frames"]):
            raise ValueError("No controller release must reach the frozen time limit")
        rotate = spin.forward
        stats = {
            "trigger_frame": trigger, "trigger_s": None if trigger is None else float(stamps[trigger]),
            "trigger_longitudinal_remaining_mm": None if trigger is None else float(mode[trigger, 1] * 1000),
            "trigger_lateral_mm": None if trigger is None else float(mode[trigger, 2] * 1000),
            "first_zero_frame": first_zero, "release_frame": release,
            "trigger_to_final_longitudinal_mm": None if trigger is None else
            float((state[-1, 9:11] - state[trigger, 9:11]) @ rotate * 1000),
        }
    return stats


def inspect_case(path, arm, elapsed):
    report = json.loads((path / "report.json").read_text(encoding="utf-8"))
    if not arm.endswith("_stop"):
        r = base.report_part(path, report, arm, elapsed)
    else:
        metrics = tasks.recheck_case(path)
        learner_arm = arm.removesuffix("_stop")
        side = json.loads((path / "trajectory.json").read_text(encoding="utf-8"))
        if (report["controller"] != f"{PROTOCOL}:{arm}" or side["source"] !=
                f"learned-rigid-push-{learner_arm}-terminal-assisted"
                or report["tool"]["name"] != "plate" or report["criteria"] != tasks.CRITERIA):
            raise ValueError("Assisted controller, tool or score provenance is invalid")
        with np.load(path / "telemetry.npz", allow_pickle=False) as d:
            init_id = base.initial_identity(d["qpos"][0], d["qvel"][0])
            ref_sha = hashlib.sha256(np.c_[d["reference_xy"], d["reference_yaw"]].astype("<f8").tobytes()).hexdigest()
        r = {
            "id": path.name, "task": report["task"]["key"], "seed": report["seed"], "arm": arm,
            "initial_state_sha256": init_id, "reference_sha256": ref_sha,
            "criteria": report["criteria"], "tool": report["tool"], "max_active_frames": report["max_active_frames"],
            "settle_frames": report["settle_frames"], "control_target_hz": report["control_target_hz"],
            "physics_timestep_s": metrics["timing"]["physics_timestep_s"], "perturbation": report["perturbation"],
            "ended_by": "terminal_assist" if report["release_control_frame"] is not None else "time_limit",
            "wall_s": elapsed, "report_sha256": offline.digest(path / "report.json"),
            "policy_trace_sha256": offline.digest(path / "policy-trace.npz"), "metrics": metrics,
            "stop_trace_sha256": offline.digest(path / "stop-trace.npz"), "guard": guard_recheck(path, report),
        }
    with np.load(path / "telemetry.npz", allow_pickle=False) as d:
        direction = d["reference_xy"][-1] - d["reference_xy"][0]
        direction /= np.linalg.norm(direction)
        r["signed_goal_longitudinal_mm"] = float((d["states"][-1, 9:11] - d["reference_xy"][-1]) @ direction * 1000)
    return r


def audit_prefix(root, plain, assisted):
    trig = assisted["guard"]["trigger_frame"]
    common = root / plain["id"]
    guarded = root / assisted["id"]
    with np.load(common / "telemetry.npz", allow_pickle=False) as before, \
            np.load(guarded / "telemetry.npz", allow_pickle=False) as after:
        if trig is None:
            for key in (*PHYSICAL_KEYS, *CONTACT_KEYS):
                if not np.array_equal(before[key], after[key], equal_nan=True):
                    raise ValueError(f"No-trigger assisted arm changed {key}")
            if plain["metrics"]["requested_stop_frame"] != assisted["metrics"]["requested_stop_frame"]:
                raise ValueError("No-trigger arm changed stopping")
            pre = len(after["timestamps"]) - 1 - assisted["settle_frames"]
        else:
            for key in PHYSICAL_KEYS:
                n = trig if key == "actions" else trig + 1
                if not np.array_equal(before[key][:n], after[key][:n], equal_nan=True):
                    raise ValueError(f"Assistance changed pretrigger {key}")
            pre = trig
            steps = round(float(after["timestamps"][trig]) / assisted["physics_timestep_s"])
            for key in CONTACT_KEYS:
                if not np.array_equal(before[key][:steps], after[key][:steps], equal_nan=True):
                    raise ValueError(f"Assistance changed pretrigger {key}")
    with np.load(common / "policy-trace.npz", allow_pickle=False) as plain_trace, \
            np.load(guarded / "policy-trace.npz", allow_pickle=False) as guarded_trace:
        for key in plain_trace.files:
            if not np.array_equal(plain_trace[key][:pre], guarded_trace[key], equal_nan=True):
                raise ValueError(f"Shared learner used different {key} before terminal intervention")
    return pre


def audit_pairs(root, rows, seeds, blocked):
    unchecked = [r for r in rows if not r["arm"].endswith("_stop")]
    base.audit_pairs(unchecked, seeds, blocked)
    mapping = {(r["task"], r["seed"], r["arm"]): r for r in rows}
    if len(rows) != len(mapping) or len(mapping) != len(seeds) * len(offline.TASKS) * len(ARMS):
        raise ValueError("Missing or duplicate new matched trial cases")
    pairs = []
    for seed in seeds:
        for task in offline.TASKS:
            for arm in ("bc", "flow"):
                p = mapping[task, seed, arm]
                g = mapping[task, seed, arm + "_stop"]
                for key in ("initial_state_sha256", "reference_sha256", "criteria", "tool", "max_active_frames",
                            "settle_frames", "control_target_hz", "physics_timestep_s", "perturbation"):
                    if g[key] != p[key]:
                        raise ValueError(f"Unsafe or unmatched pair: {key}")
                observed = audit_prefix(root, p, g)
                passes = p["metrics"]["passed"], g["metrics"]["passed"]
                pairs.append({"task": task, "seed": seed, "policy": arm, "plain_passed": passes[0],
                              "assisted_passed": passes[1], "pretrigger_verified_control_ticks": observed,
                              "plain_failure": p["metrics"]["failure_reasons"],
                              "assisted_failure": g["metrics"]["failure_reasons"],
                              "change": {(False, True): "gain", (True, False): "loss"}.get(passes, "same"),
                              "guard": g["guard"]})
    return pairs


def read_pilot(path, sources, blocked):
    previous = json.loads((path / "summary.json").read_text(encoding="utf-8"))
    if (previous["protocol"] != PROTOCOL or previous["phase"] != "pilot"
            or previous["source_sha256"] != sources or not previous["pilot_qualified"]
            or previous["checkpoint_sha256"] != base.CHECKPOINT_SHA256):
        raise ValueError("Frozen heldout requires verified qualifying terminal-assist pilot")
    for row in previous["runs"]:
        result = inspect_case(path / row["id"], row["arm"], row["wall_s"])
        if result != row or (row["arm"] == "scripted" and not result["metrics"]["passed"]):
            raise ValueError("Pilot evidence is not reproducible")
    if audit_pairs(path, previous["runs"], SEEDS["pilot"], blocked) != previous["pairs"]:
        raise ValueError("Pilot comparison is not reproducible")
    return offline.digest(path / "summary.json"), {r["initial_state_sha256"] for r in previous["runs"]}


def run_trial(phase, episodes, checkpoint, prior_pilot, prior_holdout, output, verified_pilot=None):
    if phase not in SEEDS or (phase == "holdout") != (verified_pilot is not None):
        raise ValueError("The qualifying pilot is required only for heldout")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    models, ids = base.input_check(episodes, checkpoint)
    sources = sha_config()
    blocked = set(ids) | prior_state_ids(prior_pilot, prior_holdout)
    pilot_hash = None
    if verified_pilot is not None:
        pilot_hash, pilot_ids = read_pilot(verified_pilot, sources, blocked)
        blocked |= pilot_ids
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for seed in SEEDS[phase]:
        for task in offline.TASKS:
            for arm in ARMS:
                started = time.perf_counter()
                path = output / f"{task.lower()}-seed-{seed}-{arm}"
                if arm == "scripted":
                    tasks.run_case(task, path, tool="plate", seed=seed)
                else:
                    agent_arm = arm.removesuffix("_stop")
                    assist = agent_arm != arm
                    rng = base.case_rng(task, seed)
                    policies = []

                    def factory(ref, arm_pose):
                        learned = base.LearnedPush(ref, arm_pose, agent_arm, models, rng)
                        policy = StopAssistedPush(ref, arm_pose, learned) if assist else learned
                        policies.append(policy)
                        return policy

                    source = stop_provenance(phase, agent_arm, rng) if assist else base.make_provenance(phase, arm, rng)
                    tasks.run_case(task, path, tool="plate", seed=seed, controller_factory=factory,
                                   controller_provenance=source)
                    if assist:
                        policies[0].save(path)
                    else:
                        policies[0].save_trace(path / "policy-trace.npz")
                row = inspect_case(path, arm, time.perf_counter() - started)
                rows.append(row)
                print(f"{path.name}: pass={row['metrics']['passed']} "
                      f"fails={','.join(row['metrics']['failure_reasons']) or 'none'} "
                      f"trigger={row.get('guard', {}).get('trigger_frame')}", flush=True)
    pairs = audit_pairs(output, rows, SEEDS[phase], blocked)
    summary = {
        "protocol": PROTOCOL, "phase": phase, "seed_order": list(SEEDS[phase]),
        "source_sha256": sources, "checkpoint_sha256": base.CHECKPOINT_SHA256,
        "demo_manifest_sha256": base.DEMO_MANIFEST_SHA256, "prior_summary_sha256": list(PRIOR_SHA),
        "pilot_qualified": phase == "pilot" and all(r["metrics"]["passed"] for r in rows if r["arm"] == "scripted"),
        "pilot_summary_sha256": pilot_hash, "guard": {"remaining_m": REMAINING_M, "abs_lateral_m": LATERAL_M,
                                                     "confirmation_ticks": CONFIRM_TICKS},
        "arms": list(ARMS), "tasks": list(offline.TASKS), "excluded_initial_states": len(blocked),
        "runs": rows, "pairs": pairs,
    }
    offline.write_json(output / "summary.json", summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=SEEDS)
    p.add_argument("episodes", type=Path)
    p.add_argument("checkpoint", type=Path)
    p.add_argument("prior_pilot", type=Path)
    p.add_argument("prior_holdout", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pilot", type=Path)
    a = p.parse_args()
    run_trial(a.phase, a.episodes, a.checkpoint, a.prior_pilot, a.prior_holdout, a.output, a.pilot)


if __name__ == "__main__":
    main()
