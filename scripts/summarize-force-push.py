"""Summarize paired off/on run_case results without starting MuJoCo."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def summarize(path):
    r = json.loads((path / "report.json").read_text(encoding="utf-8"))
    trace = path / "telemetry.npz"
    if hashlib.sha256(trace.read_bytes()).hexdigest() != r["assets_sha256"][trace.name]:
        raise ValueError(f"{trace}: checksum mismatch")
    m = r["metrics"]
    c = m["contact"]
    with np.load(trace, allow_pickle=False) as raw:
        initial = np.r_[raw["qpos"][0], raw["qvel"][0]]
        plate = raw["plate_contact"]
    if len(plate) != r["physics_steps"] or c["active_steps"] != r["active_steps"]:
        raise ValueError(f"{trace}: inconsistent physics window")
    # PlateContact's validity convention excludes unloaded and settling steps.
    active = plate[:r["active_steps"]]
    loaded = active[active["normal_load_n"] > 1e-5]

    def abs95(values):
        return float(np.quantile(np.abs(values), .95) * 1000) if len(values) else None

    result = {
        "passed": m["passed"], "failures": m["failure_reasons"],
        "stop": "controller_request" if r["release_control_frame"] is not None else "time_limit",
        "active_s": c["active_duration_s"],
        "path_rms_mm": 1000 * m["path_rms_error_m"],
        "path_max_mm": 1000 * m["path_max_error_m"],
        "progress": m["path_progress_fraction"],
        "endpoint_mm": 1000 * m["endpoint_position_error_m"],
        "yaw_error_deg": m["endpoint_orientation_error_deg"],
        "terminal_mm_s": 1000 * m["terminal_speed_m_s"],
        "contact_fraction": c["fraction_since_first_until_stop"],
        "longest_loss_ms": None if c["longest_dropout_s"] is None else 1000 * c["longest_dropout_s"],
        "foreign_steps": c["non_tool_robot_steps"],
        "loaded_steps": len(loaded),
        "load_center_abs_p95_mm": abs95(loaded["load_center_y_m"]),
        "moment_z_abs_p95_Nmm": abs95(loaded["moment_world_nm"][:, 2]),
        "slip_p95_mm_s": abs95(loaded["slip_m_s"]),
        "object_jerk_rms_m_s3": m["smoothness"]["object_world_xy_jerk_rms_m_s3"],
    }
    controls = {key: r[key] for key in ("protocol", "task", "tool", "criteria", "perturbation",
                                        "nominal_world_xy_m", "max_active_frames", "settle_frames")}
    return controls, initial, result


def lateral_profile(raw):
    # Interpolate first arrivals only. Exit at 135 mm is inside the common range.
    ref = raw["reference_xy"]
    v = np.diff(ref, axis=0)
    length = np.linalg.norm(v, axis=1)
    tangent = v / length[:, None]
    d = raw["states"][:, None, 9:11] - ref[None, :-1]
    along = np.clip((d * tangent).sum(-1), 0, length)
    residual = d - along[..., None] * tangent
    i = np.argmin((residual**2).sum(-1), axis=1)
    k = np.arange(len(i))
    station = (np.r_[0., length.cumsum()][i] + along[k, i]) * 1000
    y = (tangent[i, 0]*residual[k, i, 1] - tangent[i, 1]*residual[k, i, 0])*1000
    first = station > np.r_[-np.inf, np.maximum.accumulate(station[:-1])]
    return {str(x): float(np.interp(x, station[first], y[first])) if station.min() <= x <= station.max()
            else None for x in (35, 77, 119, 135)}


def compare(path):
    controls, initial, off = summarize(path / "off")
    other, state, on = summarize(path / "on")
    if controls != other or not np.array_equal(initial, state):
        raise ValueError(f"{path}: mismatched conditions or initial state")
    with np.load(path / "off/telemetry.npz") as a, np.load(path / "on/telemetry.npz") as b:
        for result, raw in ((off, a), (on, b)):
            result["signed_lateral_mm_at_station_mm"] = lateral_profile(raw)
        trace = json.loads((path / "on/feedback.json").read_text())["rows"]
        times, actions = b["timestamps"], b["actions"]
        n = min(len(a["actions"]), len(actions))
        diff = np.flatnonzero(np.any(actions[:n] != a["actions"][:n], axis=1))
        if not np.allclose(times[:len(trace)], [row[0] for row in trace], rtol=0, atol=1e-8):
            raise ValueError("Feedback trace out of sync")
        idx = [i for i, row in enumerate(trace) if row[3] != 0]
        if len(diff) and (not idx or diff[0] < idx[0]):
            raise ValueError("Actions diverged before first force correction")
        on["corrected_frames"] = len(idx)
        on["first_changed_action_s"] = float(times[diff[0]]) if len(diff) else None
        on["peak_requested_deg"] = float(np.degrees(max(abs(row[3]) for row in trace)))
    delta = {k: on[k] - off[k] for k in ("path_rms_mm", "endpoint_mm", "yaw_error_deg",
                                         "longest_loss_ms", "load_center_abs_p95_mm", "slip_p95_mm_s")
             if off[k] is not None and on[k] is not None}
    return {"case": path.name, "perturbation": controls["perturbation"], "off": off, "on": on,
            "delta_on_minus_off": delta}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    pairs = [compare(p) for p in sorted(root.iterdir())
             if (p / "off").is_dir() or (p / "on").is_dir()]
    if not pairs:
        parser.error("No off/on directories found")
    print(json.dumps({"design": json.loads((root / "design.json").read_text()), "pairs": pairs}, indent=2, allow_nan=False))
