"""R12 research preparation only; no dependency on a new controller or simulator."""
from dataclasses import dataclass
import operator

import numpy as np


ACTION_START = 6
HORIZON = 4
SETTLE_FRAMES = 27


def _index(value, label):
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{label}: integer frame ID required")
    try:
        return operator.index(value)
    except TypeError as e:
        raise ValueError(f"{label}: integer frame ID required") from e


@dataclass(frozen=True)
class WindowBatch:
    observations: np.ndarray
    applied_target_chunks: np.ndarray
    valid_horizon_mask: np.ndarray
    frames: np.ndarray
    teacher_zero_frame: int
    runner_settle_start: int


def build_teacher_windows(states, actions, object_quat, times, goal, *,
                          handoff_frame, released_frame, max_active_frames,
                          active_request_frame, episode_passed, foreign_contact_steps,
                          physics_timestep_s, settled_frames=SETTLE_FRAMES,
                          min_early_frames=9):
    """Keep teacher-supervised states through the actual explicit terminal-zero command.

    released_frame is the runner's legacy release_control_frame; it names the
    *start of runner settling*, not a physical release. active_request_frame
    must come from independent teacher-policy event instrumentation. Never
    infer it from a late zero streak or from a report alone. Each returned row
    uses the preceding *actually applied* three-axis command. Padded labels are
    masked, including a fake zero beyond the teacher's observed terminal frame.
    """
    if not isinstance(episode_passed, (bool, np.bool_)) or not episode_passed:
        raise ValueError("Requires original complete task pass; retain rejected attempts separately")
    if _index(foreign_contact_steps, "foreign_contact_steps") != 0:
        raise ValueError("Non-board robot contact prevents demonstration qualification")
    s, a, q, t, g = (np.asarray(z) for z in (states, actions, object_quat, times, goal))
    n = len(t)
    for arr, shape in ((s, (n, 15)), (a, (n, 9)), (q, (n, 4)), (t, (n,)), (g, (2,))):
        if arr.shape != shape or not np.isfinite(arr).all():
            raise ValueError(f"Unexpected shape or non-finite telemetry: expected {shape}")
    if n < 3 or not np.all(np.diff(t) > 0) or abs(float(t[0])) > 1.e-10:
        raise ValueError("Need original strictly increasing times starting at zero")
    if settled_frames != SETTLE_FRAMES:
        raise ValueError("Original stop requires exactly 27 settling intervals")
    h = _index(handoff_frame, "handoff_frame")
    r = _index(released_frame, "released_frame")
    z = _index(active_request_frame, "active_request_frame")
    limit = _index(max_active_frames, "max_active_frames")
    margin = _index(min_early_frames, "min_early_frames")
    step = float(physics_timestep_s)
    if not np.isfinite(step) or not 0. < step < 1. / 30.:
        raise ValueError("Invalid recorded physics step")
    if margin < 1 or not 0 <= h < z == r-1 < r <= limit-margin or n != r + settled_frames + 1:
        raise ValueError("No qualifying timely active stop or unexpected final observation length")
    if abs(float(t[r + settled_frames] - t[r]) - .9) > 1.001*step:
        raise ValueError("Active zero and runner settle are not aligned to original 0.9 s")
    a_phys = a[:, ACTION_START:]
    if np.any(a_phys[z:] != 0) or not np.any(a_phys[z-1] != 0):
        raise ValueError("Need a separately recorded teacher request with an actually applied exact zero")
    # Same float32 operation order as flow_offline.windows; no teacher extra truth.
    s, a, q, g = (z0.astype(np.float32, copy=False) for z0 in (s, a, q, g))
    body_yaw = s[:, 8]
    qw, qx, qy, qz = q.T
    object_yaw = np.arctan2(2*(qw*qz+qx*qy), 1-2*(qy*qy+qz*qz))
    base = a[:, ACTION_START:]
    prev = np.concatenate((np.zeros((1, 3), dtype=np.float32), base[:-1]))
    obs = np.column_stack((s[:, 6:8], np.sin(body_yaw), np.cos(body_yaw), s[:, 9:11],
                           np.sin(object_yaw), np.cos(object_yaw), s[:, 12:15],
                           g-s[:, 9:11], prev)).astype(np.float32, copy=False)
    frames = np.arange(h, z+1)
    indices = frames[:, None] + np.arange(HORIZON)
    valid = indices <= z
    targets = np.zeros((len(frames), HORIZON, 3), dtype=np.float32)
    targets[valid] = base[indices[valid]]
    return WindowBatch(obs[frames], targets, valid, frames, z, r)


def check_split_groups(rows, blocked_group_ids=(), blocked_initial_digests=()):
    """Report no cross-split identity/group leakage from a preregistered manifest.

    Declared groups must have been assigned from physical seed families / mirror
    partners *before* outcomes; this check does not discover reflected geometry.
    Recompute the hashes from physical qpos/qvel independently before use.
    """
    seen_groups, seen_states = {}, {}
    banned_groups, banned_states = set(blocked_group_ids), set(blocked_initial_digests)
    for row in rows:
        split = row["split"]
        gid, initial = row["physical_group_id"], row["initial_qpos_qvel_sha256"]
        if split not in ("training", "development", "evaluation"):
            raise ValueError("Unknown split")
        if not gid or not initial or gid in banned_groups or initial in banned_states:
            raise ValueError("Reused historical or preserved identity")
        for seen, key in ((seen_groups, gid), (seen_states, initial)):
            if key in seen and seen[key] != split:
                raise ValueError("Split leaked a physical group or exact initial identity")
            seen[key] = split
    if set(seen_groups.values()) != {"training", "development", "evaluation"}:
        raise ValueError("Manifest must explicitly list all three nonempty splits")
    return seen_groups
