"""Metrics for continuous object motion; physical contact comes from solver samples."""
import numpy as np


def wrap_angle(angle):
    return np.arctan2(np.sin(angle), np.cos(angle))


def yaw_of(quaternion):
    """World yaw from a MuJoCo w,x,y,z body quaternion."""
    w, x, y, z = np.moveaxis(np.asarray(quaternion), -1, 0)
    return np.arctan2(2 * (w*z + x*y), 1 - 2 * (y*y + z*z))


def _summary(values):
    a = np.asarray(values, dtype=float)
    if not a.size:
        return {"median": None, "p95": None, "max": None}
    return {"median": float(np.median(a)), "p95": float(np.quantile(a, .95)), "max": float(np.max(a))}


def _longest_false(values):
    longest = run = 0
    for sample in values:
        run = 0 if sample else run + 1
        longest = max(longest, run)
    return longest


def evaluate_push(reference, times, object_xy, object_quat, actions, *,
                  contact, non_tool_contact, offset_m, step_s, active_steps, latency_ms,
                  stop_frame, criteria):
    """Start-to-stop contact includes terminal loss; approach/settle are reported separately."""
    t, points, quaternion = map(np.asarray, (times, object_xy, object_quat))
    commands = np.asarray(actions, dtype=float)
    contact = np.asarray(contact, dtype=bool)
    non_tool_contact = np.asarray(non_tool_contact, dtype=bool)
    offset_m = np.asarray(offset_m, dtype=float)
    latency_ms = np.asarray(latency_ms, dtype=float)
    n = len(t)
    if (t.shape != (n,) or n < 5 or points.shape != (n, 2) or quaternion.shape != (n, 4)
            or commands.shape != (n, 9) or latency_ms.shape != (n - 1,)
            or contact.ndim != 1 or contact.shape != non_tool_contact.shape or contact.shape != offset_m.shape
            or not 0 <= active_steps <= len(contact) or not 0 < step_s <= .01
            or not np.all(np.diff(t) > 0) or not np.all(np.isfinite(np.r_[t, points.ravel(),
                quaternion.ravel(), commands.ravel(), latency_ms]))):
        raise ValueError("Incompatible measured control / physics arrays")
    if not np.array_equal(np.isfinite(offset_m), contact):
        raise ValueError("Contact centroid offset must exist exactly on tool-contact steps")
    stations, deviation = reference.project(points)
    angles = yaw_of(quaternion)
    endpoint = float(np.linalg.norm(points[-1] - reference.xy[-1]))
    angle_error = float(np.degrees(abs(wrap_angle(angles[-1] - reference.yaw[-1]))))
    coverage = float(np.max(stations) / reference.length)
    velocity = np.diff(points, axis=0) / np.diff(t)[:, None]
    n_rest = max(1, int(np.searchsorted(t, t[-1] - .25, side="right") - 1))
    terminal_speed = float(np.linalg.norm(velocity[min(n_rest, n - 2):], axis=1).mean())
    # Jerk is the second time derivative of planar velocity.
    command_accel = np.gradient(commands[:, 6:8], t, axis=0)
    jerk = np.gradient(command_accel, t, axis=0)
    jerk_norm = np.linalg.norm(jerk, axis=1)
    object_velocity = np.gradient(points, t, axis=0)
    object_acceleration = np.gradient(object_velocity, t, axis=0)
    object_jerk = np.linalg.norm(np.gradient(object_acceleration, t, axis=0), axis=1)
    heading_delta = np.degrees(np.unwrap(angles) - angles[0])

    active_contact = contact[:active_steps]
    idx = np.flatnonzero(active_contact)
    start = int(idx[0]) if idx.size else None
    useful = active_contact[start:] if start is not None else active_contact[:0]
    disconnected = np.count_nonzero(~useful)
    # A contact manifold may have several points. Record the centroid relative to TCP lateral axis.
    observed = offset_m[:active_steps][active_contact]
    drop_count = int(np.count_nonzero(np.diff(useful.astype(np.int8)) == -1)) if useful.size else None
    path_rms = float(np.sqrt(np.mean(deviation * deviation)))
    contact_fraction = float(useful.mean()) if useful.size else None
    failures = []
    for good, reason in (
        (endpoint <= criteria["endpoint_m"], "endpoint"),
        (angle_error <= criteria["orientation_deg"], "orientation"),
        (path_rms <= criteria["path_rms_m"], "path"),
        (coverage >= criteria["minimum_coverage"], "coverage"),
        (terminal_speed <= criteria["terminal_speed_m_s"], "not_settled"),
        (contact_fraction is not None and contact_fraction >= criteria["minimum_contact_fraction"], "contact"),
        (not non_tool_contact.any(), "non_tool_contact"),
    ):
        if not good:
            failures.append(reason)

    return {
        "passed": not failures, "failure_reasons": failures,
        "endpoint_position_error_m": endpoint, "endpoint_orientation_error_deg": angle_error,
        "measured_object_yaw_deg": float(np.degrees(angles[-1])),
        "measured_yaw_excursion_deg": float(np.max(np.abs(heading_delta))),
        "final_xy_m": points[-1].tolist(), "target_xy_m": reference.xy[-1].tolist(),
        "target_yaw_deg": float(np.degrees(reference.yaw[-1])),
        "sampled_path_length_m": float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum()),
        "path_rms_error_m": path_rms, "path_max_error_m": float(np.max(deviation)),
        "path_progress_fraction": coverage, "terminal_speed_m_s": terminal_speed,
        "requested_stop_frame": stop_frame,
        "contact": {
            "eligible_tool_steps": int(active_contact.sum()), "all_tool_steps": int(contact.sum()),
            "non_tool_robot_steps": int(non_tool_contact.sum()),
            "first_tool_contact_s": None if start is None else (start + 1) * step_s,
            "active_steps": int(active_steps), "active_duration_s": active_steps * step_s,
            "fraction_since_first_until_stop": contact_fraction,
            "dropout_duration_s": None if start is None else int(disconnected) * step_s,
            "longest_dropout_s": None if start is None else _longest_false(useful) * step_s,
            "dropout_count": drop_count,
            "centroid_lateral_abs_m": _summary(np.abs(observed)),
            "offset_definition": "mean per-step tool-cube manifold position relative to TCP, along TCP lateral axis",
            "window_definition": "first tool contact through last active physics tick; approach and explicit settle excluded",
        },
        "smoothness": {"command_body_xy_jerk_rms_m_s3": float(np.sqrt(np.mean(jerk_norm**2))),
                       "command_body_xy_jerk_p95_m_s3": float(np.quantile(jerk_norm, .95)),
                       "object_world_xy_jerk_rms_m_s3": float(np.sqrt(np.mean(object_jerk**2))),
                       "object_world_xy_jerk_p95_m_s3": float(np.quantile(object_jerk, .95))},
        "timing": {
            "controller_wall_compute_ms": _summary(latency_ms[t[:-1] + 1e-9 < active_steps * step_s]),
            "sample_interval_ms": _summary(np.diff(t) * 1000),
            "actual_simulated_frequency_hz": float((n - 1) / (t[-1] - t[0])),
            "sim_duration_s": float(t[-1] - t[0]), "physics_timestep_s": float(step_s),
            "scope": "synchronous simulator only; excludes rendering, networking, actuator and camera latency",
        },
    }
