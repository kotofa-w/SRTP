"""Paired formal-settings validation of the already frozen, optional T5 TerminalTrim."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "extension"))
from srtp_lekiwi.push_metrics import wrap_angle, yaw_of
from srtp_lekiwi.push_tasks import CRITERIA, FPS, TASKS, recheck_case, run_case

BASE = "7e197751e0e00ee3fd765d7ced6fa91f482c82da"
FORMAL = (0, 1, 2)
HELDOUT = (27011, 27037, 27059, 27077, 27091, 27109, 27127, 27147)
SOURCE = ("scripts/check-lekiwi-tight-turn.py",
          "extension/srtp_lekiwi/push_tasks.py", "extension/srtp_lekiwi/push_metrics.py",
          "extension/srtp_lekiwi/pushing.py", "extension/srtp_lekiwi/simulation.py",
          "extension/srtp_lekiwi/tool_mjcf.py", "extension/srtp_lekiwi/tools.py",
          "extension/srtp_lekiwi/tool_profiles.json", "scripts/check-lekiwi-t5-formal.py")
PHYSICAL = ("timestamps", "qpos", "qvel", "actions", "tool_contact", "non_tool_contact")
TRIM = runpy.run_path(str(HERE / "check-lekiwi-tight-turn.py"))
PROFILE = (.024, .04, .05, .006, .4)
assert tuple(TRIM["FROZEN_PROFILE"]) == PROFILE
assert (TASKS["T5"].radius_m, TASKS["T5"].turn_deg) == (.160, 90.0)


def hashes():
    return {n: sha256((ROOT / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for n in SOURCE}


def family(mode):
    if mode == "heldout":
        return [("T5", seed) for seed in HELDOUT]
    if mode == "suite":
        return [(task, seed) for task in TASKS for seed in FORMAL]
    raise ValueError(mode)


def execute(args):
    root, task, seed, arm = args
    name = f"{task.lower()}-seed-{seed}"
    dest = root / arm / name
    fn = TRIM["TerminalTrim"] if arm == "candidate" and task == "T5" else None
    info = run_case(task, dest, seed=seed, tool="compliant", controller_factory=fn)
    if info["criteria"] != CRITERIA or recheck_case(dest) != info["metrics"]:
        raise ValueError("Evidence does not reproduce the frozen evaluator")
    if info["control_target_hz"] != FPS or info["settle_frames"] != 27:
        raise ValueError("Control cadence or settle policy changed")
    metrics = info["metrics"]
    with np.load(dest / "telemetry.npz", allow_pickle=False) as x:
        index = info["release_control_frame"]
        explicit = index is not None
        if not explicit:
            index = info["max_active_frames"]
        step = metrics["timing"]["physics_timestep_s"]
        if step != .001 or info["active_steps"] != round(index / FPS / step):
            raise ValueError("Active deadline and archived physics step mismatch")
        if task == "T5" and info["max_active_frames"] != 540:
            raise ValueError("T5 active deadline must remain 18.000 s")
        if info["frames"] - index != info["settle_frames"] + 1 or np.any(x["actions"][index:, 6:] != 0):
            raise ValueError("Expected 27 settle intervals with exactly zero planar command")
        at_cutoff = {"time_s": float(x["timestamps"][index]),
                     "position_error_m": float(np.linalg.norm(x["states"][index, 9:11] - x["reference_xy"][-1])),
                     "abs_yaw_error_deg": float(np.degrees(abs(wrap_angle(yaw_of(x["object_quat"][index]) - x["reference_yaw"][-1]))))}
    return dict(task=task, seed=seed, arm=arm, controller=fn.__name__ if fn else "ScriptedPush",
                path=(dest.relative_to(root)).as_posix(), initial_perturbation=info["perturbation"],
                nominal_world_xy_m=info["nominal_world_xy_m"], cutoff_kind="controller_stop" if explicit else "time_limit",
                cutoff=at_cutoff, last_time_s=metrics["timing"]["sim_duration_s"],
                metrics=metrics, trace_sha256=info["assets_sha256"]["telemetry.npz"])


def pairs(cases, root):
    assert len(cases) % 2 == 0
    out = []
    for a, b in zip(cases[::2], cases[1::2]):
        key = (a["task"], a["seed"])
        if key != (b["task"], b["seed"]) or [a["arm"], b["arm"]] != ["baseline", "candidate"]:
            raise ValueError("Invalid paired case ordering")
        with np.load(root / a["path"] / "telemetry.npz", allow_pickle=False) as x, \
                np.load(root / b["path"] / "telemetry.npz", allow_pickle=False) as y:
            same = {k: x[k].shape == y[k].shape and x[k].tobytes() == y[k].tobytes() for k in PHYSICAL}
            for k in ("qpos", "qvel", "object_quat"):
                if x[k][0].tobytes() != y[k][0].tobytes():
                    raise ValueError(f"Paired initial physical state differs: {key} {k}")
            for k in ("reference_xy", "reference_yaw"):
                if x[k].tobytes() != y[k].tobytes():
                    raise ValueError(f"Reference pathway or target differs: {key} {k}")
        for k in ("initial_perturbation", "nominal_world_xy_m"):
            if a[k] != b[k]:
                raise ValueError(f"Paired initial metadata differs: {key} {k}")
        if key[0] != "T5" and not all(same.values()):
            raise ValueError(f"Other route has changed: {key}")
        out.append({"task": key[0], "seed": key[1], "paired_initial_state_and_reference_exact": True,
                    "paired_physical_arrays_exact": same,
                    "passed": [a["metrics"]["passed"], b["metrics"]["passed"]]})
    return out


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("heldout", "suite"))
    p.add_argument("output", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=3)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    for arm in ("baseline", "candidate"):
        (a.output / arm).mkdir()
    roster = [(a.output, task, seed, arm) for task, seed in family(a.mode) for arm in ("baseline", "candidate")]
    with ProcessPoolExecutor(max_workers=a.jobs) as pool:
        results = list(pool.map(execute, roster))
    linked = pairs(results, a.output)
    checks = {arm: sum(r["metrics"]["passed"] for r in results if r["arm"] == arm) for arm in ("baseline", "candidate")}
    summary = {"protocol": "srtp-t5-formal-assessment-v1", "base": BASE, "mode": a.mode,
               "scope": "Simulation truth feedback only, no camera, device, or default-policy changes.",
               "candidate_profile": PROFILE, "source_sha256": hashes(), "criteria": CRITERIA,
               "attempts_per_arm": len(linked), "pass_per_arm": checks, "pairs": linked,
               "cases": results}
    with (a.output / "assessment.json").open("x", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False, allow_nan=False)
    print(json.dumps({"mode": a.mode, "attempts_per_arm": len(linked), "pass_per_arm": checks}))


if __name__ == "__main__":
    main()
