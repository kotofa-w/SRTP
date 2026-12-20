"""Isolated rigid T3 force-angle ablation, inspired by Heins & Schoellig (2024)."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

import mujoco
import numpy as np

from .push_tasks import ScriptedPush, recheck_case, run_case


POSES = {"center": (0., 0.), "left": (.004, 0.), "right": (-.004, 0.),
         "ccw": (0., 2.), "cw": (0., -2.)}
PARAMS = {"gain": .30, "max_rad": .12, "min_force_n": .05}


class ForcePush(ScriptedPush):
    """Add only the bounded force-angle term to the existing box-path feed."""
    def __init__(self, reference, arm_pose):
        super().__init__(reference, arm_pose)
        self.trace = []

    def feed_correction(self, observation, station):
        force = observation.plate_force_xy_n
        angle = None
        correction = 0.
        if (observation.tool_contact and force is not None and np.isfinite(force).all()
                and np.linalg.norm(force) >= PARAMS["min_force_n"]):
            tangent = self.ref.at(station)[2]
            dot = float(tangent @ force)
            if dot > 0:
                angle = float(np.arctan2(tangent[0]*force[1] - tangent[1]*force[0], dot))
                correction = float(np.clip(PARAMS["gain"]*angle, -PARAMS["max_rad"], PARAMS["max_rad"]))
        self.trace.append([float(observation.timestamp), station, angle, correction])
        return correction


def run_pair(item):
    root, name = item
    for mode in ("off", "on"):
        out = root / name / mode
        enabled = mode == "on"
        controllers = []

        def factory(ref, arm):
            controller = (ForcePush if enabled else ScriptedPush)(ref, arm)
            controllers.append(controller)
            return controller

        report = run_case("T3", out, tool="plate", plate_diagnostics=True,
                          initial_lateral_and_yaw=POSES[name], controller_factory=factory,
                          expose_plate_force=enabled, controller_provenance={
                              "controller": "T3-force-angle-" + mode,
                              "source_scope": "isolated simulation with solver truth",
                              "trajectory_source": "force-angle-study-" + mode,
                              "controller_parameters": {**PARAMS, "enabled": enabled}})
        if enabled:
            (out / "feedback.json").write_text(json.dumps({
                "columns": ["time_s", "station_m", "force_angle_rad", "requested_delta_rad"],
                "rows": controllers[0].trace}, allow_nan=False), encoding="utf-8")
        recheck_case(out)
        print(name, mode, report["metrics"]["path_rms_error_m"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    root = parser.parse_args().output
    root.mkdir(parents=True, exist_ok=False)
    (root / "design.json").write_text(json.dumps({
        "mujoco": mujoco.__version__, "task": "T3", "tool": "plate", "poses_m_deg": POSES,
        "feedback": PARAMS, "primary": "paired path RMS, lower is better",
        "guard": "retain active stops and original passes; report all regressions",
        "scope": "exploratory, not formal G0/G1/G2"}, indent=2), encoding="utf-8")
    with ProcessPoolExecutor(max_workers=5) as pool:
        list(pool.map(run_pair, [(root, name) for name in POSES]))
