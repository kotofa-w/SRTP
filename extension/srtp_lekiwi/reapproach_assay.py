"""Fixed-clock, opt-in rigid-pusher assay. No online contact detection or recovery."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from . import contact_mirror_study as mirrors
from . import flow_closed_loop as loop
from . import flow_offline as offline
from . import push_tasks as tasks

PROTOCOL = "srtp-rigid-reapproach-scheduled-assay-v1"
PREREG_SHA = "ab7d42edcfd1a4cd6a2586917959c11fc12b5ce47a6905ef9aae451c93c5d699"
R3 = {
    "r3-pilot.json": "ebb3ae670bd8bcc9bca6cc29864bcaeddea478116b902af384a86ad5f008a0d6",
    "r3-holdout.json": "29124e10199d00731cdf738a4d7e3b3a4d56bb67577e93d1dfffc2ab8005998f",
}
SEEDS = {"pilot": ((240, .00325, .75),),
         "holdout": ((250, .00300, -.75), (252, .00425, -1.50))}
SETUPS = ("separated", "slow")
ARMS = ("continue", "sham", "probe")
MODES = ("bc", "flow")
START, END = 114, 150


def request(tick, setup, arm):
    """Body-x target or None (same learner); whole schedule set before seeing data."""
    if tick < 66:
        return .095
    if tick < 81:
        return .008
    if tick < 105:
        return -.035 if setup == "separated" else .008
    if tick < START:
        return 0. if setup == "separated" else .008
    if tick < END and arm != "continue":
        return .055 if arm == "probe" else 0.
    return None


class ScheduledAssay:
    def __init__(self, learner, setup, arm):
        if setup not in SETUPS or arm not in ARMS:
            raise ValueError("Unknown scheduled assay setup or arm")
        self.learner, self.setup, self.arm = learner, setup, arm
        self.applied, self.clock_rng = [], []

    def __call__(self, observation):
        # Explicit sanitization. Never give the wrapped learner actual TCP/contact/force.
        obs = SimpleNamespace(timestamp=observation.timestamp, state=observation.state,
                              object_quat=observation.object_quat)
        self.clock_rng.append(hashlib.sha256(self.learner.rng.get_state().numpy().tobytes()).hexdigest())
        previous = self.learner.previous.copy()
        proposed = self.learner(obs)
        scheduled = request(len(self.applied), self.setup, self.arm)
        if scheduled is not None:
            proposed[6:] = loop.bounded_command([scheduled, 0., 0.], previous)
        # Match the actual command round-trip of Simulation.send_action (not wheel or pose truth).
        applied = np.r_[proposed[6:8], np.degrees(np.radians(proposed[8]))]
        self.learner.previous = applied
        self.applied.append(applied)
        return proposed

    def save(self, path):
        with path.open("xb") as stream:
            np.savez_compressed(stream, timestamps=self.learner.timestamps,
                                features=self.learner.features, raw_actions=self.learner.raw,
                                proposals=self.learner.sent, sent=self.applied, rng_sha256=self.clock_rng)


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return edges.reshape(-1, 2)


def _first_confirmed(mask, width):
    return next((int(a + width) for a, b in _runs(mask) if b - a >= width), None)


def _longest(mask):
    return max((int(b-a) for a, b in _runs(mask)), default=0)


def window_metrics(tele):
    """Read only stored observations and 1 ms contact samples, never supplies control."""
    t, states, contacts = (tele[k] for k in ("timestamps", "states", "tool_contact"))
    ref = tele["reference_xy"]
    unit = ref[-1] - ref[0]
    length = float(np.linalg.norm(unit))
    unit /= length
    progress = (states[:, 9:11] - ref[0]) @ unit
    start, end, later = np.rint(t[[START, END, END+30]] * 1000.).astype(int)
    if (start, end, later) != (3800, 5000, 6000):
        raise ValueError("Archived timestamps do not match fixed 1 ms window boundaries")
    pre_contact = contacts[start-200:start]
    pre_speed = float((progress[START]-np.interp(t[START]-.2, t, progress))*5000)
    had_sustained = _first_confirmed(contacts[:start], 50) is not None
    if had_sustained and not pre_contact.any():
        category = "separated"
    elif pre_contact.mean() >= .80 and np.all(pre_contact[-50:]) and 0. <= pre_speed <= 15.:
        category = "slow"
    else:
        category = "uncertain"
    confirmed = _first_confirmed(contacts[start:end], 50)
    return {
        "offline_setup": category, "prior_sustained_touch": had_sustained,
        "prefix_last_200ms_contact_fraction": float(pre_contact.mean()),
        "prefix_last_200ms_progress_mm_s": pre_speed, "prefix_end_progress_mm": float(progress[START]*1000),
        "window_first_50ms_touch_confirmation_ms": confirmed,
        "window_confirmed_touch": confirmed is not None,
        "window_longest_no_touch_ms": _longest(~contacts[start:end]),
        "window_progress_mm": float((progress[END]-progress[START])*1000.),
        "post_1s_contact_fraction": float(contacts[end:later].mean()),
        "post_1s_progress_mm": float((progress[END+30]-progress[END])*1000.),
        "post_end_overshoot_mm": float((max(progress[START:])-length)*1000.),
        "window_longest_foreign_contact_ms": _longest(tele["non_tool_contact"][start:end]),
    }


def prior_ids(frozen):
    if offline.digest(frozen / "SRTP_R4_PREREG.md") != PREREG_SHA:
        raise ValueError("Missing exact preregistration")
    prior = mirrors.verified_prior(frozen)
    r3 = set()
    for name, expected in R3.items():
        path = frozen / name
        if offline.digest(path) != expected:
            raise ValueError("R3 identity index does not match freeze")
        r3.update(row["initial_state_sha256"] for row in read_json(path)["runs"])
    if len(r3) != 12 or r3 & prior:
        raise ValueError("Wrong R3 initial-state sets")
    return prior | r3


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def source_fingerprint():
    root = Path(__file__).resolve().parent
    return {**loop.source_fingerprint(), **{
        name: offline.digest(root / name) for name in ("contact_mirror_study.py", "reapproach_assay.py")
    }}


def describe(path, report):
    metrics = tasks.recheck_case(path)
    params = report["controller_parameters"]
    mode, setup, arm, seed = (params["learner"], params["setup"], params["arm"], report["seed"])
    task = report["task"]["key"]
    with np.load(path / "telemetry.npz", allow_pickle=False) as d, np.load(
            path / "assay-trace.npz", allow_pickle=False) as p:
        n = len(p["timestamps"])
        dt = metrics["timing"]["physics_timestep_s"]
        expected = np.array([
            loop.observation_features(d["states"][i], d["object_quat"][i], d["reference_xy"][-1],
                                      d["actions"][i-1, 6:] if i else np.zeros(3))
            for i in range(n)
        ])
        # Check commanded slew independently; trailing rows are the original fixed settle.
        actual = d["actions"][:n, 6:]
        previous = np.r_[np.zeros((1,3)), actual[:-1]]
        scheduled = [request(i, setup, arm) for i in range(n)]
        actions = np.array([loop.bounded_command(raw if value is None else [value, 0., 0.], prev)
                            for raw, value, prev in zip(p["raw_actions"], scheduled, previous, strict=True)])
        proposals = np.array([loop.bounded_command(raw, prev)
                              for raw, prev in zip(p["raw_actions"], previous, strict=True)])
        if (dt != .001 or report["control_target_hz"] != 30 or report["settle_frames"] != 27
                or set(np.diff(np.rint(d["timestamps"]*1000)).astype(int)) != {33, 34}
                or report["criteria"] != tasks.CRITERIA or report["tool"]["name"] != "plate"
                or report["object_qpos_changes_after_initialization"] != 0 or report["external_forces_applied"]
                or report["release_control_frame"] is not None or report["max_active_frames"] != n
                or report["controller"] != PROTOCOL or params["terminal_guard"]
                or not np.array_equal(p["timestamps"], d["timestamps"][:n])
                or not np.array_equal(p["features"], expected)
                or not np.array_equal(p["sent"], actual)
                or not np.allclose(actions, actual, rtol=0, atol=1e-12)
                or not np.allclose(p["proposals"], proposals, rtol=0, atol=1e-12)
                or np.any(d["actions"][n:, 6:] != 0)):
            raise ValueError(f"Schedule, feature, scoring or original runner invariant failed: {path.name}")
        init = loop.initial_identity(d["qpos"][0], d["qvel"][0])
        reference = hashlib.sha256(np.c_[d["reference_xy"], d["reference_yaw"]].astype("<f8").tobytes()).hexdigest()
        return {"case": path.name, "seed": seed, "task": task, "mode": mode, "setup": setup, "arm": arm,
                "initial_sha256": init, "reference_sha256": reference, "arm_trace_sha256": offline.digest(path/"assay-trace.npz"),
                "window": window_metrics(d), "metrics": metrics}


def verify_pairs(root, rows, phase, blocked):
    expected = {(task, seed, mode, setup, arm) for even, _, _ in SEEDS[phase] for seed in (even, even+1)
                for task in offline.TASKS for mode in MODES for setup in SETUPS for arm in ARMS}
    by_case = {(r["task"], r["seed"], r["mode"], r["setup"], r["arm"]): r for r in rows}
    if len(rows) != len(expected) or set(by_case) != expected:
        raise ValueError("Missing, unexpected or duplicate episodes")
    ids, refs = {}, {}
    for row in rows:
        task, seed = row["task"], row["seed"]
        init, ref = row["initial_sha256"], row["reference_sha256"]
        if ids.setdefault(seed, init) != init or refs.setdefault(task, ref) != ref:
            raise ValueError("Different initial state or world reference in a matched block")
    if len(set(ids.values())) != len(ids) or set(ids.values()) & blocked:
        raise ValueError("Physical initial-state leakage or duplicate")
    keys = sorted({x[:-1] for x in expected})
    for key in keys:
        control = root / by_case[(*key, "continue")]["case"]
        for arm in ("sham", "probe"):
            other = root / by_case[(*key, arm)]["case"]
            with np.load(control/"telemetry.npz", allow_pickle=False) as a, np.load(
                    other/"telemetry.npz", allow_pickle=False) as b:
                cut = round(a["timestamps"][START]*1000)
                for field in ("timestamps", "qpos", "qvel", "object_quat", "states", "tcp_world"):
                    if not np.array_equal(a[field][:START+1], b[field][:START+1]):
                        raise ValueError("Matched pre-action states differ")
                if (not np.array_equal(a["actions"][:START], b["actions"][:START])
                    or any(not np.array_equal(a[k][:cut], b[k][:cut], equal_nan=True)
                           for k in ("tool_contact", "contact_offset_m", "non_tool_contact"))):
                    raise ValueError("Matched pre-window commands or contacts differ")
            with np.load(control/"assay-trace.npz", allow_pickle=False) as a, np.load(
                    other/"assay-trace.npz", allow_pickle=False) as b:
                if (not np.array_equal(a["rng_sha256"], b["rng_sha256"])
                    or any(not np.array_equal(a[k][:START+1], b[k][:START+1])
                           for k in ("timestamps", "features", "raw_actions", "proposals"))):
                    raise ValueError("Matched policy observation or random clock differs")
    return ids


def summarize(rows):
    index = {(r["task"], r["mode"], r["seed"], r["setup"], r["arm"]): r for r in rows}
    result = []
    for task in offline.TASKS:
        for mode in MODES:
            for setup in SETUPS:
                blocks = [r for r in rows if (r["task"], r["mode"], r["setup"], r["arm"]) ==
                          (task, mode, setup, "probe")]
                qualified = [p for p in blocks if p["window"]["offline_setup"] == setup]
                comparisons = {}
                for comparator in ("continue", "sham"):
                    pairs = [(p, index[task, mode, p["seed"], setup, comparator]) for p in blocks]
                    comparisons[comparator] = {
                        "passed_probe": sum(p["metrics"]["passed"] for p, c in pairs),
                        "passed_comparator": sum(c["metrics"]["passed"] for p, c in pairs),
                        "gains": sum(p["metrics"]["passed"] and not c["metrics"]["passed"] for p, c in pairs),
                        "losses": sum(c["metrics"]["passed"] and not p["metrics"]["passed"] for p, c in pairs),
                        "new_foreign_contact": sum(p["metrics"]["contact"]["non_tool_robot_steps"] > 0 and
                                                   c["metrics"]["contact"]["non_tool_robot_steps"] == 0 for p, c in pairs),
                        "new_slow_persistent_gap": sum(p["window"]["offline_setup"] == "slow" and
                                                       p["window"]["window_longest_no_touch_ms"] >= 200 >
                                                       c["window"]["window_longest_no_touch_ms"] for p, c in pairs),
                    }
                exclusive = sum(p["window"]["window_confirmed_touch"] and
                                not any(index[task,mode,p["seed"],setup,a]["window"]["window_confirmed_touch"]
                                        for a in ("continue", "sham")) for p in qualified)
                result.append({"task": task, "mode": mode, "setup": setup, "attempts": len(blocks),
                               "qualified": len(qualified), "exclusive_window_touch": exclusive,
                               "comparisons": comparisons})
    return result


def aggregate_gate(groups):
    separated = [g for g in groups if g["setup"] == "separated"]
    qualified = sum(g["qualified"] for g in separated)
    exclusive = sum(g["exclusive_window_touch"] for g in separated)
    no_regression = all(
        not any(r[k] for k in ("losses", "new_foreign_contact", "new_slow_persistent_gap"))
        for g in groups for r in g["comparisons"].values()
    )
    return {"qualified_separated": qualified, "probe_only_recontacts": exclusive,
            "no_prespecified_regression": no_regression,
            "supports_further_fixed_window_study": exclusive * 2 > qualified and no_regression}


def load_existing(root, phase, blocked):
    receipt = read_json(root/"summary.json")
    if (receipt["protocol"], receipt["phase"], receipt["prereg_sha256"], receipt["source_sha256"]) != (
            PROTOCOL, phase, PREREG_SHA, source_fingerprint()):
        raise ValueError("Archived source or phase identity differs")
    rows = [describe(root/r["case"], read_json(root/r["case"]/"report.json")) for r in receipt["runs"]]
    ids = verify_pairs(root, rows, phase, blocked)
    groups = summarize(rows)
    if rows != receipt["runs"] or {str(k): v for k,v in ids.items()} != receipt["initial_states"] or groups != receipt["groups"] or aggregate_gate(groups) != receipt["aggregate_gate"]:
        raise ValueError("Archived evidence does not reproduce")
    return ids, groups


def collect(phase, frozen, episodes, checkpoint, output, pilot=None):
    if (phase == "holdout") != (pilot is not None):
        raise ValueError("Holdout requires existing preregistered pilot evidence")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    models, old = loop.input_check(episodes, checkpoint)
    blocked = set(old) | prior_ids(frozen)
    if len(blocked) != 34:
        raise ValueError("Incomplete historical physical identity set")
    if pilot is not None:
        ids, groups = load_existing(pilot, "pilot", blocked)
        if not all(any(g["setup"] == setup and g["qualified"] for g in groups) for setup in SETUPS):
            raise ValueError("Prepared-state pilot unavailable; keep pilot negative and do not open holdout")
        blocked |= set(ids.values())
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for even, lateral, yaw in SEEDS[phase]:
        for seed, y in ((even, -lateral), (even+1, lateral)):
            for task in offline.TASKS:
                rng = loop.case_rng(task, even)
                for mode in MODES:
                    for setup in SETUPS:
                        for arm in ARMS:
                            case = f"{task.lower()}-{seed}-{mode}-{setup}-{arm}"
                            path = output/case
                            policy = []
                            def factory(ref, arm_pose):
                                learner = loop.LearnedPush(ref, arm_pose, mode, models, rng)
                                controller = ScheduledAssay(learner, setup, arm)
                                policy.append(controller)
                                return controller
                            provenance = {
                                "controller": PROTOCOL,
                                "trajectory_source": "scheduled-assay-" + arm,
                                "source_scope": "fixed-window research assay with simulated current-state model feedback;"
                                                " no contact-triggered recovery, camera, force sensing or physical validation",
                                "controller_parameters": {"prereg": PREREG_SHA, "learner": mode, "setup": setup,
                                                          "arm": arm, "rng_seed": rng, "window": [START, END],
                                                          "terminal_guard": False, "phase": phase}
                            }
                            report = tasks.run_case(task, path, tool="plate", seed=seed, controller_factory=factory,
                                                    initial_lateral_and_yaw=(y, yaw), controller_provenance=provenance)
                            policy[0].save(path/"assay-trace.npz")
                            row = describe(path, report)
                            rows.append(row)
                            print(case, row["window"]["offline_setup"], row["window"]["window_first_50ms_touch_confirmation_ms"],
                                  round(row["window"]["prefix_last_200ms_progress_mm_s"], 2),
                                  row["metrics"]["passed"], flush=True)
    ids = verify_pairs(output, rows, phase, blocked)
    groups = summarize(rows)
    summary = {"protocol": PROTOCOL, "phase": phase, "source_sha256": source_fingerprint(),
               "prereg_sha256": PREREG_SHA, "checkpoint_sha256": loop.CHECKPOINT_SHA256,
               "blocked_physical_initial_count": len(blocked), "initial_states": ids,
               "pilot_summary_sha256": offline.digest(pilot/"summary.json") if pilot is not None else None,
               "runs": rows, "groups": groups, "aggregate_gate": aggregate_gate(groups)}
    offline.write_json(output/"summary.json", summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=SEEDS)
    for key in ("frozen", "episodes", "checkpoint", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--pilot", type=Path)
    a = p.parse_args()
    collect(a.phase, a.frozen, a.episodes, a.checkpoint, a.output, a.pilot)


if __name__ == "__main__":
    main()
