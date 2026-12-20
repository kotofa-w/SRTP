"""R12 preregistered station selection on observed, qualified full teacher windows."""
from dataclasses import replace
import numpy as np

STATIONS_MM = (35,43,51,59, 68,76,84,92, 105,115,125,135)


def select_station_windows(batch, states, reference_xy):
    """First crossings on the true 150 mm reference axis; fail without replacement."""
    s, ref = (np.asarray(value, dtype=float) for value in (states, reference_xy))
    if s.ndim != 2 or s.shape[1] != 15 or ref.ndim != 2 or ref.shape[1] != 2 or len(ref) < 2:
        raise ValueError("Expected T2 states and planar reference")
    if not np.isfinite(s).all() or not np.isfinite(ref).all():
        raise ValueError("Station axis must be finite")
    if not np.isclose(np.linalg.norm(ref[-1]-ref[0]), .15, rtol=0., atol=1e-10):
        raise ValueError("Original straight 150 mm T2 reference required")
    if not np.allclose(ref[:, 1], ref[0, 1], rtol=0., atol=1e-10) or ref[-1,0] <= ref[0,0]:
        raise ValueError("Expected original positive longitudinal axis")
    frames = np.asarray(batch.frames)
    z = batch.teacher_zero_frame
    if len(frames) < 15 or frames[0] < 0 or frames[-1] >= len(s) or not np.array_equal(frames, np.arange(frames[0],z+1)):
        raise ValueError("Need contiguous genuine teacher frames through teacher-initiated zero")
    x_m = s[frames,9] - ref[0,0]
    core = []
    for station in STATIONS_MM:
        hits = np.flatnonzero(x_m >= station/1000.)
        if len(hits) == 0:
            raise ValueError(f"Missing first observed station {station} mm")
        core.append(int(hits[0]))
    tail = list(range(len(frames)-3,len(frames)))
    if core[0] != 0 or np.any(np.diff(core) < 4) or core[-1]+3 >= tail[0]:
        raise ValueError("Overlapping or displaced fixed station windows")
    picked = np.array(core + tail)
    expected = np.array([4]*12+[3,2,1])
    if not np.array_equal(batch.valid_horizon_mask[picked].sum(axis=1), expected):
        raise ValueError("Terminal masks or valid target budget disagree")
    return replace(batch, observations=batch.observations[picked],
                   applied_target_chunks=batch.applied_target_chunks[picked],
                   valid_horizon_mask=batch.valid_horizon_mask[picked], frames=frames[picked])
