"""Replicate the post-hoc fixed-radius 90 degree terminal-control comparison.

This is an explicit simulation-truth research variant, not a new default
policy. Paths, scoring and initial perturbations come from the original
T1-T6 protocol unchanged. Saved before independent reproduction.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.push_metrics import wrap_angle, yaw_of
from srtp_lekiwi.push_tasks import ScriptedPush, TASKS, run_case

# Chosen once on seed 0, then frozen for these disjoint seeds.
FROZEN_PROFILE = (.024, .04, .05, .006, .4)
EVALUATION_SEEDS = (1010, 1011, 1012, 1013, 1014)


def u(theta):
    return np.array([np.cos(theta),np.sin(theta)])

class TerminalTrim(ScriptedPush):
    def __init__(self,*args,settings=FROZEN_PROFILE,**kwargs):
        super().__init__(*args,**kwargs)
        self.settings=settings
        self.waypoint = None
        self.last = None

    def __call__(self, o):
        braking, steering, yaw_gain, overlap, lateral_trim = self.settings
        xy=o.state[9:11]
        station,_=self.ref.project(xy)
        left=self.ref.length-station
        if self.waypoint is None and left > braking:
            self.last = xy.copy()
            return super().__call__(o)
        if self.waypoint is None: self.waypoint=xy.copy()
        yaw=yaw_of(o.object_quat)
        theta=o.state[8]
        tcp=o.tcp_pose[:2,3]
        goal=self.ref.xy[-1]
        u_exit=self.ref.at(self.ref.length)[2]
        miss=goal-xy
        eta=float(miss@u_exit)
        xy_error=np.linalg.norm(miss)
        e_yaw=float(wrap_angle(self.ref.yaw[-1]-yaw))
        # Handoff only inside a tighter band than the frozen evaluator.
        if xy_error<.012 and abs(e_yaw)<np.radians(8.8) and left<.014:
            self.stop_requested=True
            return np.r_[self.arm,0.,0.,0.]
        if eta < -.013:
            self.stop_requested=True
            return np.r_[self.arm,0.,0.,0.]
        path_angle=np.arctan2(miss[1],miss[0])
        if xy_error < .008:
            path_angle=np.arctan2(u_exit[1],u_exit[0])
        course=float(wrap_angle(path_angle-yaw))
        torque=float(np.clip(-yaw_gain*e_yaw,-.033,.033))
        pressure=overlap * np.clip(eta / .040,.45,1.)
        # Small sustained shift of contact point along the actual cube face,
        # in addition to feedforward chassis translation. No direct cube control.
        side=u(yaw+np.pi/2)
        lateral_offset=float(np.clip(lateral_trim*(miss @ side),-.010,.010))
        target_tcp=xy-(self.half_cube-pressure)*u(yaw)+(torque+lateral_offset)*side
        # Decouple signed along-track braking from persistent lateral deviation.
        lateral = np.array([-u_exit[1], u_exit[0]])
        side_error = float(miss @ lateral)
        along_feed = min(.026, max(.0022, eta * .62))
        cross_feed = float(np.clip(.52 * side_error, -.024, .024))
        requested = along_feed * u_exit + cross_feed * lateral
        feed_yaw = np.arctan2(requested[1], requested[0])
        feed=np.linalg.norm(requested) * u(yaw + np.clip(wrap_angle(feed_yaw-yaw), -1.08, 1.08))
        vel_tip=2.6*(target_tcp-tcp)+feed
        # Finish correcting object yaw without allowing point-to-goal bearing to command a large edge torque.
        tip_angle=yaw+float(np.clip(.85*e_yaw+steering*course,-.34,.34))
        heading = np.arctan2(o.tcp_pose[1,0],o.tcp_pose[0,0])
        omega=float(np.clip(2.6*wrap_angle(tip_angle-heading),-.42,.42))
        arm=tcp-o.state[6:8]
        v=vel_tip-omega*np.array([-arm[1],arm[0]])
        v*=.087/max(.087,np.linalg.norm(v))
        desired=np.r_[v@u(theta),v@u(theta+np.pi/2),np.degrees(omega)]
        self.previous+=np.clip(desired-self.previous,[-.006,-.006,-2.5],[.006,.006,2.5])
        return np.r_[self.arm,self.previous]



def execute(root, seed, mode):
    path = root / mode / f"t5-seed-{seed}"
    path.parent.mkdir(exist_ok=True)
    run_case("T5", path, tool="compliant", seed=seed,
             controller_factory=TerminalTrim if mode == "terminal" else None)
    report = json.loads((path / "report.json").read_text(encoding="utf-8"))
    return {"mode": mode, "seed": seed, "metrics": report["metrics"],
            "perturbation": report["perturbation"], "criteria": report["criteria"],
            "initial_world_xy_m": report["nominal_world_xy_m"],
            "actual_controller_stop": report["release_control_frame"] is not None,
            "report": (path / "report.json").relative_to(root).as_posix()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--seeds", type=int, nargs="+", default=EVALUATION_SEEDS)
    p.add_argument("--jobs", type=int, default=1, choices=(1, 2, 3))
    p.add_argument("--mode", choices=("paired", "baseline", "terminal"), default="paired")
    a = p.parse_args()
    if len(set(a.seeds)) != len(a.seeds) or any(seed < 0 for seed in a.seeds):
        p.error("Use unique nonnegative evaluation seeds")
    assert TASKS["T5"].turn_deg == 90. and TASKS["T5"].radius_m == .160
    a.output.mkdir(parents=True, exist_ok=False)
    modes = ("baseline", "terminal") if a.mode == "paired" else (a.mode,)
    jobs = [(seed, mode) for seed in a.seeds for mode in modes]
    with ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(lambda job: execute(a.output, *job), jobs))
    for seed in a.seeds:
        runs = [x for x in results if x["seed"] == seed]
        if len(runs) == 2:
            for key in ("perturbation", "criteria", "initial_world_xy_m"):
                assert runs[0][key] == runs[1][key], key
    summary = {
        "scope": "Post-hoc terminal-controller comparison; not the registered six-task score.",
        "task": "T5 90 degrees, unchanged 160 mm radius and evaluator",
        "frozen_profile": dict(zip(("braking_start_m", "course_gain", "yaw_offset_gain", "nominal_overlap_m",
                                   "lateral_contact_trim_gain"), FROZEN_PROFILE)),
        "tuning_seed": 0, "seeds": a.seeds,
        "passed": {mode: sum(x["metrics"]["passed"] for x in results if x["mode"] == mode) for mode in modes},
        "cases": results,
    }
    (a.output / "terminal-trim.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": summary["passed"], "seeds": a.seeds}, ensure_ascii=False))


if __name__ == "__main__":
    main()
