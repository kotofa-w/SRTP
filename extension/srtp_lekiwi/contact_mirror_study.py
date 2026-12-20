"""Opt-in rigid T1/T2 mirrored MuJoCo experiment and passive contact-proxy recheck."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from . import flow_closed_loop as loop
from . import flow_offline as offline
from . import push_tasks as tasks
from .push_metrics import yaw_of
from .vision_contact import planar_gap_mm

PROTOCOL = "srtp-rigid-contact-mirror-observation-v1"
MIRRORS = {
    "pilot": ((210, .00425, .5), (212, .00475, -.5)),
    "holdout": ((220, .0035, 1.), (222, .0045, -1.), (224, .004, 2.), (226, .00475, -2.)),
}
ARMS = ("scripted", "bc", "flow")
GAP_GRID = (.5, 1., 1.5, 2., 3., 4.)
CAL_SHA = "28dca1ac843f3a3d5d64d22965e0d2600ebf075881ee35d9a01d3257cc351838"
PRIOR = {
    "r1-pilot.json": "29ebbac2615899025e19ef23bbb17ea99c0fecb1aaeecc2e715502cc75adc887",
    "r1-holdout.json": "35e57ae727c462b81167bd047992f772d693532859839d2a92614d1bc76a85e3",
    "r2-pilot.json": "256b18d735665c3839f261998d3c1d1315a50ec02b0d16bba1b074ad2283db48",
    "r2-holdout.json": "759265be8b0c602f5437ab982f3918226c635a177e294733637fbbc500be42bb",
}


def verified_prior(input_root):
    old = set()
    for name, sha in PRIOR.items():
        path = input_root / name
        if offline.digest(path) != sha:
            raise ValueError("Previous episode identity manifests do not match frozen inputs")
        prior = json.loads(path.read_text(encoding="utf-8"))
        old.update(row["initial_state_sha256"] for row in prior["runs"])
    if len(old) != 12:
        raise ValueError("Expected 12 unchanged previous groups (R1 five + R2 seven)")
    return old


def calibration(input_root):
    path = input_root / "nominal-calibration.json"
    if offline.digest(path) != CAL_SHA:
        raise ValueError("Nominal rigid-tool calibration changed")
    c = json.loads(path.read_text(encoding="utf-8"))
    if c["tool_name"] != "plate" or c["cube_side_m"] != .08 or c["plate_width_m"] != .09:
        raise ValueError("Unexpected static tool calibration")
    return c


def position_proxies(t, states, quaternion, target_xy, calibration):
    """Only current/past base and object pose, known rigid calibration and given reference."""
    xy = states[:, 9:11]
    target_xy = np.asarray(target_xy, float)
    unit = target_xy[-1] - target_xy[0]
    unit /= np.linalg.norm(unit)
    projected = (xy - target_xy[0]) @ unit
    past_index = np.searchsorted(t, t - .20 + 1.e-9, side="right") - 1
    speed = np.zeros(len(t))
    valid = past_index >= 0
    past = past_index[valid]
    speed[valid] = (projected[valid] - projected[past]) / (t[valid] - t[past])
    progress_contact = valid & (speed >= .005)
    c, s = np.cos(states[:, 8]), np.sin(states[:, 8])
    rotations = np.array([[c, -s], [s, c]]).transpose(2, 0, 1)
    tips = states[:, 6:8] + rotations @ np.asarray(calibration["base_to_tcp_center_xy_m"])
    lateral = rotations @ np.asarray(calibration["base_to_tcp_lateral_xy"])
    yaw = yaw_of(quaternion)
    gaps = []
    for obj, orientation, center, plane_axis in zip(xy, yaw, tips, lateral, strict=True):
        # Use the existing exact planar segment-to-oriented-square geometry.
        pose = SimpleNamespace(x_m=obj[0], y_m=obj[1], yaw_rad=orientation)
        tcp = np.eye(4)
        tcp[:2, 1], tcp[:2, 3] = plane_axis, center
        gaps.append(planar_gap_mm(pose, tcp, calibration["plate_width_m"], calibration["cube_side_m"]))
    return np.asarray(gaps), speed, progress_contact


def reference_labels(control_t, active_contact, step_s):
    end = np.rint(control_t / step_s).astype(int)
    if np.any(end > len(active_contact)):
        raise ValueError("Contact array must cover all requested scoring intervals")
    fraction = np.zeros(len(end), dtype=float)
    labels = np.full(len(end), -1, dtype=np.int8)
    prefix = np.r_[0, np.cumsum(active_contact, dtype=int)]
    fraction[1:] = np.diff(prefix[end]) / np.diff(end)
    labels[1:][fraction[1:] >= 2 / 3] = 1
    labels[1:][fraction[1:] <= 1 / 3] = 0
    return labels, fraction


def first_sustained_true(samples, consecutive):
    if len(samples) < consecutive:
        return None
    counts = np.convolve(samples.astype(int), np.ones(consecutive, dtype=int), "valid")
    found = np.flatnonzero(counts == consecutive)
    return None if not found.size else int(found[0] + consecutive - 1)


def end_separation(samples, active_s, step_s=None, t=None):
    indices = np.flatnonzero(samples)
    if not indices.size:
        return None
    last = int(indices[-1])
    stamp = ((last + 1) * step_s) if t is None else float(t[last])
    return max(0., active_s - stamp)


def trace_data(path, report, cal):
    # score-only truth and feature-only projections are intentionally kept separate.
    with np.load(path / "telemetry.npz", allow_pickle=False) as d:
        step_s = report["metrics"]["timing"]["physics_timestep_s"]
        active_steps = report["active_steps"]
        active_s = active_steps * step_s
        stop = int(np.searchsorted(d["timestamps"], active_s + 1e-9, side="right"))
        t = d["timestamps"][:stop]
        gap, speed, progression = position_proxies(t, d["states"][:stop], d["object_quat"][:stop],
                                                  d["reference_xy"], cal)
        true = d["tool_contact"][:active_steps]
        labels, ratio = reference_labels(t, true, step_s)
        confirmed = first_sustained_true(true, round(.050 / step_s))
        return {
            "timestamps": t, "nominal_face_gap_mm": gap, "causal_progress_speed_m_s": speed,
            "progress_contact": progression, "label": labels, "contact_fraction_last_tick": ratio,
            "true_first_confirm_s": np.array(np.nan if confirmed is None else (confirmed + 1) * step_s),
            "true_final_separation_s": np.array(np.nan if (x := end_separation(true, active_s, step_s)) is None else x),
            "physics_dt": np.array(step_s), "active_s": np.array(active_s),
        }


def score_trace(trace, guess):
    labels = trace["label"]
    truth, separated = labels == 1, labels == 0
    timing = trace["timestamps"]
    observed = first_sustained_true(guess, 2)
    detect_s = None if observed is None else float(timing[observed])
    true_s = trace["true_first_confirm_s"].item()
    true_s = None if not np.isfinite(true_s) else true_s
    delta = None if true_s is None or detect_s is None else detect_s - true_s
    true_final = trace["true_final_separation_s"].item()
    return {
        "tp": int(np.count_nonzero(truth & guess)), "tn": int(np.count_nonzero(separated & ~guess)),
        "fp": int(np.count_nonzero(separated & guess)), "fn": int(np.count_nonzero(truth & ~guess)),
        "ambiguous_or_origin": int(np.count_nonzero(labels < 0)),
        "true_first_confirm_s": true_s, "estimated_first_confirm_s": detect_s,
        "acquisition_time_error_s": delta, "acquisition_event_in_either": true_s is not None or detect_s is not None,
        "acquisition_within_100ms": delta is not None and abs(delta) <= .10,
        "true_final_separation_s": None if not np.isfinite(true_final) else true_final,
        "estimated_final_separation_s": end_separation(guess, trace["active_s"].item(), t=timing),
    }


def aggregate(scores):
    totals = {k: sum(v[k] for v in scores) for k in ("tp", "tn", "fp", "fn", "ambiguous_or_origin")}
    tp, tn, fp, fn = (totals[k] for k in ("tp", "tn", "fp", "fn"))
    sensitivity = tp / (tp + fn) if tp + fn else None
    specificity = tn / (tn + fp) if tn + fp else None
    bal = (sensitivity + specificity) / 2 if sensitivity is not None and specificity is not None else None
    events = sum(v["acquisition_event_in_either"] for v in scores)
    timed = sum(v["acquisition_within_100ms"] for v in scores)
    return {**totals, "case_count": len(scores), "touch_recall": sensitivity, "separation_recall": specificity,
            "balanced_accuracy": bal,
            "acquisition_event_cases": events, "good_acquisition_event_cases": timed,
            "no_acquisition_in_either_cases": len(scores)-events,
            "missed_acquisition_case_count": sum(v["true_first_confirm_s"] is not None and
                                               v["estimated_first_confirm_s"] is None for v in scores),
            "false_acquisition_case_count": sum(v["true_first_confirm_s"] is None and
                                              v["estimated_first_confirm_s"] is not None for v in scores)}


def threshold_from_pilot(traces, runs):
    by_gap = {}
    for candidate in GAP_GRID:
        scores = [score_trace(traces[row["id"]], traces[row["id"]]["nominal_face_gap_mm"] <= candidate)
                  for row in runs if row["arm"] in ("bc", "flow")]
        by_gap[str(candidate)] = aggregate(scores)
    best = max(GAP_GRID, key=lambda x: (by_gap[str(x)]["balanced_accuracy"], -x))
    return best, by_gap


def build_study_summary(runs, traces, threshold):
    data = []
    for r in runs:
        d = traces[r["id"]]
        data.append({**r, "geometry": score_trace(d, d["nominal_face_gap_mm"] <= threshold),
                     "progress": score_trace(d, d["progress_contact"])})
    groups = []
    for task in offline.TASKS:
        for arm in ARMS:
            for sign in ("negative", "positive", "both"):
                subset = [r for r in data if r["task"] == task and r["arm"] == arm
                          and sign in ("both", r["lateral_sign"])]
                groups.append({"task": task, "arm": arm, "side": sign,
                               "task_passed": sum(r["metrics"]["passed"] for r in subset),
                               "task_total": len(subset),
                               "geometry": aggregate([r["geometry"] for r in subset]),
                               "progress": aggregate([r["progress"] for r in subset])})
    tests = []
    for group in groups:
        if group["side"] != "both" or group["arm"] == "scripted":
            continue
        g = group["geometry"]
        metrics_ok = (g["touch_recall"] is not None and g["touch_recall"] >= .85
                      and g["separation_recall"] is not None and g["separation_recall"] >= .85
                      and g["balanced_accuracy"] >= .90)
        events_ok = (g["acquisition_event_cases"] > 0 and
                     g["good_acquisition_event_cases"]/g["acquisition_event_cases"] >= .80)
        tests.append({"task": group["task"], "arm": group["arm"],
                      "classification_gate": metrics_ok, "timed_acquisition_gate": events_ok})
    return data, groups, tests


def audit_mirrors(root, rows, phase, blocked):
    schedule = MIRRORS[phase]
    seeds = tuple(seed for even, *_ in schedule for seed in (even, even+1))
    loop.audit_pairs(rows, seeds, blocked)
    originals = {(r["task"], r["seed"], r["arm"]):r for r in rows}
    for even, magnitude, yaw in schedule:
        for task in offline.TASKS:
            for arm in ARMS:
                a, b = originals[task, even, arm], originals[task, even+1, arm]
                if a["reference_sha256"] != b["reference_sha256"] or a["tool"] != b["tool"]:
                    raise ValueError("Mirror sides differ in reference or tool")
                with np.load(root / a["id"] / "telemetry.npz", allow_pickle=False) as n, \
                        np.load(root / b["id"] / "telemetry.npz", allow_pickle=False) as p:
                    diff = p["qpos"][0] - n["qpos"][0]
                    if (np.count_nonzero(diff) != 1 or abs(diff.max() - 2*magnitude) > 1e-12
                            or not np.array_equal(n["qvel"][0], p["qvel"][0])
                            or abs(p["states"][0, 10] - n["states"][0, 10] - 2*magnitude) > 1e-12
                            or abs(yaw_of(p["object_quat"][0]) - np.radians(yaw)) > 1e-12
                            or not np.array_equal(n["object_quat"][0], p["object_quat"][0])):
                        raise ValueError("Mirroring changed more than the intended one object coordinate")
    return sorted({r["initial_state_sha256"] for r in rows})


def source_fingerprint():
    directory = Path(__file__).parent
    return {**loop.source_fingerprint(), "contact_mirror_study.py": offline.digest(Path(__file__)),
            "vision_contact.py": offline.digest(directory / "vision_contact.py")}


def read_pilot(root, source, blocked, cal):
    r = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    if (r["protocol"] != PROTOCOL or r["phase"] != "pilot" or r["source_sha256"] != source
            or r["calibration_sha256"] != CAL_SHA or not r["pilot_ready"]):
        raise ValueError("A paired and frozen pilot is required")
    actual, traces = restore_phase(root, r, cal)
    by_gap, grid = threshold_from_pilot(traces, actual)
    if by_gap != r["threshold_mm"] or grid != r["pilot_threshold_scores"]:
        raise ValueError("The pilot's frozen threshold does not reproduce")
    previous_ids = audit_mirrors(root, actual, "pilot", blocked)
    return by_gap, offline.digest(root / "summary.json"), previous_ids


def restore_phase(root, saved, cal):
    runs, traces = [], {}
    for row in saved["runs"]:
        path = root / row["id"]
        report = json.loads((path / "report.json").read_text(encoding="utf-8"))
        pure = loop.report_part(path, report, row["arm"], row["wall_s"])
        for k, value in pure.items():
            if row[k] != value:
                raise ValueError(f"Stored trial provenance mismatch: {row['id']}:{k}")
        replay = trace_data(path, report, cal)
        with np.load(path / "probe.npz", allow_pickle=False) as d:
            if any(not np.array_equal(v, d[k], equal_nan=True) for k, v in replay.items()):
                raise ValueError("Observed-state proxy or scoring labels do not reproduce")
        if row["probe_sha256"] != offline.digest(path / "probe.npz"):
            raise ValueError("Probe archive hash mismatch")
        traces[row["id"]] = replay
        runs.append({**pure, **{k: row[k] for k in ("pair_even_seed", "lateral_sign", "probe_sha256")}})
    data, groups, tests = build_study_summary(runs, traces, saved["threshold_mm"])
    if (data, groups, tests) != (saved["runs"], saved["groups"], saved["gates"]):
        raise ValueError("Archived comparison did not reproduce")
    return runs, traces


def collect(phase, frozen_root, episodes, checkpoint, output, verified_pilot=None):
    if (phase == "holdout") != (verified_pilot is not None):
        raise ValueError("Held-out execution requires the verified archived pilot")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    models, previous_offline = loop.input_check(episodes, checkpoint)
    blocked = set(previous_offline) | verified_prior(frozen_root)
    cal = calibration(frozen_root)
    source = source_fingerprint()
    pilot_hash, threshold, pilot_scores = None, None, None
    if verified_pilot is not None:
        threshold, pilot_hash, pilot_init = read_pilot(verified_pilot, source, blocked, cal)
        blocked.update(pilot_init)
    output.mkdir(parents=True, exist_ok=False)
    rows, traces = [], {}
    for even, magnitude, yaw in MIRRORS[phase]:
        for task in offline.TASKS:
            rng = loop.case_rng(task, even)
            for seed, lateral in ((even, -magnitude), (even+1, magnitude)):
                sign = "negative" if lateral < 0 else "positive"
                for arm in ARMS:
                    path = output / f"{task.lower()}-seed-{seed}-{arm}"
                    t0 = time.perf_counter()
                    if arm == "scripted":
                        report = tasks.run_case(task, path, tool="plate", seed=seed,
                                                initial_lateral_and_yaw=(lateral, yaw))
                    else:
                        policy = []

                        def factory(ref, arm_pose):
                            obj = loop.LearnedPush(ref, arm_pose, arm, models, rng)
                            policy.append(obj)
                            return obj

                        meta = loop.make_provenance(phase, arm, rng)
                        meta["controller_parameters"].update({"mirror_study": PROTOCOL, "mirrored_rng_parent": even})
                        report = tasks.run_case(task, path, tool="plate", seed=seed,
                                                initial_lateral_and_yaw=(lateral, yaw),
                                                controller_factory=factory, controller_provenance=meta)
                        policy[0].save_trace(path / "policy-trace.npz")
                    row = loop.report_part(path, report, arm, time.perf_counter()-t0)
                    if (r := report.get("perturbation"))["object_xy_offset_m"] != [0., lateral] or r[
                            "object_yaw_offset_deg"] != yaw:
                        raise ValueError("Requested mirror setup was not executed")
                    replay = trace_data(path, report, cal)
                    with (path / "probe.npz").open("xb") as f:
                        np.savez_compressed(f, **replay)
                    traces[path.name] = replay
                    rows.append({**row, "lateral_sign": sign, "pair_even_seed": even,
                                 "probe_sha256": offline.digest(path / "probe.npz")})
                    print(f"{path.name}: pass={row['metrics']['passed']} "
                          f"fails={','.join(row['metrics']['failure_reasons']) or 'none'}", flush=True)
    initial_ids = audit_mirrors(output, rows, phase, blocked)
    if threshold is None:
        threshold, pilot_scores = threshold_from_pilot(traces, rows)
    data, groups, gates = build_study_summary(rows, traces, threshold)
    offline.write_json(output / "summary.json", {
        "protocol": PROTOCOL, "phase": phase, "pilot_ready": phase == "pilot",
        "mirror_pairs": [list(pair) for pair in MIRRORS[phase]], "threshold_mm": threshold,
        "pilot_threshold_scores": pilot_scores, "pilot_summary_sha256": pilot_hash,
        "source_sha256": source, "calibration_sha256": CAL_SHA,
        "frozen_checkpoint_sha256": loop.CHECKPOINT_SHA256, "initial_states": initial_ids,
        "blocked_prior_states": len(blocked), "gates": gates, "groups": groups, "runs": data,
    })


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=MIRRORS)
    p.add_argument("frozen_root", type=Path)
    p.add_argument("episodes", type=Path)
    p.add_argument("checkpoint", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pilot", type=Path)
    a = p.parse_args()
    collect(a.phase, a.frozen_root, a.episodes, a.checkpoint, a.output, a.pilot)


if __name__ == "__main__":
    main()
