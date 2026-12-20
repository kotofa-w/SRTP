"""R11B T2 lateral feedback and active stopping assay; no production hook and no training."""
from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np

from . import active_teacher_stop as r11
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import full_corrective_teacher as r10
from . import push_tasks as tasks
from . import reachable_correction as r9
from . import slow_push_chain as io
from .push_metrics import yaw_of, wrap_angle

BASE = "64da33a65c9fd75592fafc9277ee088190ce66a7"
PROTOCOL = "srtp-t2-lane-active-r11b-v1"
FREEZE = "2047808a3f2c879632aefd16aab8d7dee504f9169a92098f666b0025942bbd41"
R11_DEVELOPMENT = "35168b2518be8a81945576ca7ac01c021852ae5caae2c3fb63cf57faf5bb1131"
R11_SOURCE = "38fd5dd3a8824a7181c9701b0d17a37a7c79b8605e09bf5c97255c2c9b2ac559"
SEEDS = {"development": ((410, -.0035, 1.35), (411, .0035, 1.35)),
         "heldout": ((420, -.0044, .35), (421, .0044, .35), (422, -.0039, -2.20), (423, .0039, -2.20))}
MODES = ("aligned", "lane", "lane-and-yaw")


def lateral_cue(cross_route_m):
    return float(np.clip(-1.6*cross_route_m,-.024,.024))


class LaneTeacher(r10.FullTeacher):
    """Reuses the R10/R11 T2 convention with separate bounded cross-axis control."""
    def __init__(self, ref, arm, mode):
        super().__init__(ref,arm,"aligned")
        if mode not in MODES[1:]:
            raise ValueError("Unregistered lane teacher")
        self.variant=mode

    def __call__(self, obs):
        xy=obs.state[9:11]
        yaw=float(yaw_of(obs.object_quat))
        theta=obs.state[8]
        tcp=obs.tcp_pose[:2,3]
        station,_=self.ref.project(xy)
        left_clipped=float(self.ref.length-station)
        goal_error=float(np.linalg.norm(self.ref.xy[-1]-xy))
        error=float(wrap_angle(self.ref.yaw[-1]-yaw))
        if goal_error<.009 and abs(error)<np.radians(8) and left_clipped<min(.012,.055*self.ref.length):
            self.stop_requested=True
            return np.r_[self.arm,0.,0.,0.]
        remaining,guide=r10.world_guide(xy,self.ref.xy[0],self.u,self.ref.xy[-1])
        guide_error=float(wrap_angle(guide-self.yaw))
        support=.040*(abs(np.cos(error))+abs(np.sin(error)))
        if self.variant=="lane":
            dir_delta=float(np.clip(guide_error,-.12,.12))
            yaw_error=error
        else:
            dir_delta=float(np.clip(guide_error,-.21,.21))*float(np.clip(remaining/.045,0.,1.))
            yaw_error=float(wrap_angle(self.ref.yaw[-1]+dir_delta-yaw))
        offset=float(np.clip(-.045*yaw_error,-.015,.015))
        target=xy-(support-.006)*self.u+offset*self.v
        heading=self.yaw+dir_delta
        approach=float(np.linalg.norm(target-tcp))
        speed=(.012+min(.024,left_clipped*.32)) if obs.tool_contact or approach<.024 else .042
        cross=float((xy-self.ref.xy[0])@self.v)
        tip=(2.6*(target-tcp)+speed*r10.planar_basis(heading)+lateral_cue(cross)*self.v)
        tip=r10.cap_tip_forward(tip,self.u,remaining)
        tcp_yaw=float(np.arctan2(obs.tcp_pose[1,0],obs.tcp_pose[0,0]))
        omega=float(np.clip(2.6*wrap_angle(heading-tcp_yaw),-.48,.48))
        lever=tcp-obs.state[6:8]
        cmd=tip-omega*np.array([-lever[1],lever[0]])
        cmd*=.095/max(.095,float(np.linalg.norm(cmd)))
        msg=np.r_[cmd@r10.planar_basis(theta),cmd@r10.planar_basis(theta+np.pi/2),np.degrees(omega)]
        limit=np.array([.006,.006,2.5])
        self.previous+=np.clip(msg-self.previous,-limit,limit)
        return np.r_[self.arm,self.previous]


def initial_lineage(freeze,episodes,checkpoint):
    if offline.digest(freeze/"SRTP_R11B_PREREG.md")!=FREEZE or offline.digest(Path(r11.__file__))!=R11_SOURCE:
        raise ValueError("Frozen registration and exact R11 dependency required")
    old=r11.initial_lineage(freeze,episodes,checkpoint)
    p=freeze/"r11-development.json"
    if offline.digest(p)!=R11_DEVELOPMENT:
        raise ValueError("Prior R11 data identification changed")
    q=io.read_json(p)
    if q["selected"] is not None or q["stage"]!="development":
        raise ValueError("R11 negative diagnostic cannot be rewritten")
    old.update(q["initial_groups"].values())
    if len(old)!=88:
        raise ValueError("Historical physical exclusion lineage incomplete")
    return old


def design(stage):
    for seed,y,yaw in SEEDS[stage]:
        for slot,(lateral,hist) in enumerate(r9.CELLS):
            yield {"seed":seed,"side":1 if y>0 else -1,"initial_y":y,"yaw":yaw,
                   "cell":[lateral,hist],"slot":slot,"bias_mm":r9.SIDE[lateral]}


def read_case(path):
    s=io.read_json(path/"r11b.json")
    desc={k:v for k,v in s.items() if k not in ("handoff","geometry","first_align_frame")}
    p=io.read_json(path/"report.json")
    if not (p["controller"]==PROTOCOL and p["controller_parameters"]==desc and s["mode"] in MODES
            and p["criteria"]==tasks.CRITERIA and p["control_target_hz"]==30 and p["settle_frames"]==27
            and p["tool"]["name"]=="plate"):
        raise ValueError("Source or original score drift")
    m=tasks.recheck_case(path)
    with np.load(path/"telemetry.npz",allow_pickle=False) as q:
        quality=r9.admission(q,s,p)
        initial=closed.initial_identity(q["qpos"][0],q["qvel"][0])
        dx=q["reference_xy"][-1]-q["reference_xy"][0]
        x=(q["states"][:,9:11]-q["reference_xy"][0])@(dx/.15)
        if s["first_align_frame"]!=s["handoff"]:
            raise ValueError("Lateral trial control must start at the common 35mm handoff")
        end=r11.stop_receipt(q,p,s)
        final=float((x[-1]-.150)*1000.)
        peak=float((x.max()-.150)*1000.)
    return {"id":path.name,"spec":s,"qualification":quality,"metrics":m,"initial":initial,"stop":end,
            "signed_final_mm":final,"signed_peak_mm":peak,"raw_sha256":p["assets_sha256"]["telemetry.npz"],
            "receipt_sha256":offline.digest(path/"r11b.json")}


def run_case(out,d,mode):
    holders=[]
    spec={**d,"mode":mode}
    def factory(ref,arm):
        c=r9.Reachable(ref,arm,d["side"],d["bias_mm"],d["cell"][1],"teacher",None,d["seed"])
        c.learner=r10.FullTeacher(ref,arm,"aligned") if mode=="aligned" else LaneTeacher(ref,arm,mode)
        holders.append(c)
        return c
    def observe(sim,frame,sample):
        r9.observe_first_handoff(holders,sim,frame,sample)
    path=out/r10.key(d,mode)
    tasks.run_case("T2",path,tool="plate",seed=d["seed"],controller_factory=factory,observer=observe,
                   initial_lateral_and_yaw=(d["initial_y"],d["yaw"]),
                   controller_provenance={"controller":PROTOCOL,"trajectory_source":"r11b-"+mode,
                     "source_scope":"Geometry teacher on live simulator state; active halt only, not physical disengagement",
                     "controller_parameters":spec})
    c=holders[0]
    first=c.handoff
    offline.write_json(path/"r11b.json",{**spec,"handoff":c.handoff,"geometry":c.geometry,"first_align_frame":first})
    return read_case(path)


def gate(rows,mode,stage):
    cells={(r["spec"]["seed"],r["spec"]["slot"],r["spec"]["mode"]):r for r in rows}
    compare=[(r,cells[r["spec"]["seed"],r["spec"]["slot"],"aligned"]) for r in rows if r["spec"]["mode"]==mode]
    qualified=all(r["qualification"]["qualified"] and b["qualification"]["qualified"] for r,b in compare)
    active=lambda r:r["metrics"]["passed"] and r["stop"]["active"]
    near_loss=[r["id"] for r,b in compare if r["spec"]["cell"][0]=="near" and (
                 (b["metrics"]["passed"] and not r["metrics"]["passed"]) or (active(b) and not active(r)))]
    offsets=[(r,b) for r,b in compare if r["spec"]["cell"][0]=="offset"]
    gains=[r["id"] for r,b in offsets if active(r) and not active(b)]
    non_tool=[r["id"] for r,_ in compare if r["metrics"]["contact"]["non_tool_robot_steps"]]
    n=sum(active(r) for r,_ in offsets)
    return {"qualified":qualified,"near_regressions":near_loss,"offset_gains":gains,"offset_active_pass":n,
            "offset_total":len(offsets),"new_trials_non_tool_contact":non_tool,
            "passed":bool(qualified and n==len(offsets)==(4 if stage=="development" else 8) and
                   not near_loss and not non_tool and (stage=="development" or gains))}


def evaluate(root,rows,stage,blocked,modes):
    expected={r10.key(d,m):{**d,"mode":m} for d in design(stage) for m in modes}
    if len(rows)!=len(expected) or {r["id"] for r in rows}!=set(expected):
        raise ValueError("Changed registered case matrix")
    groups={}
    for r in rows:
        s=r["spec"]
        if any(s[k]!=v for k,v in expected[r["id"]].items()):
            raise ValueError("Changed case setup")
        if groups.setdefault(str(s["seed"]),r["initial"])!=r["initial"]:
            raise ValueError("Comparators do not share the physical initial state")
    if len(set(groups.values()))!=len(groups) or set(groups.values()) & blocked:
        raise ValueError("Old/duplicate qpos/qvel states in new evaluation")
    index={r["id"]:r for r in rows}
    for d in design(stage):
        baseline=index[r10.key(d,"aligned")]
        for m in modes[1:]:
            r=index[r10.key(d,m)]
            r10.verify_prefix(root,r,baseline)
    gates={m:gate(rows,m,stage) for m in modes[1:]}
    selection=next((m for m in modes[1:] if gates[m]["passed"]),None)
    return {"protocol":PROTOCOL,"private_base":BASE,"prereg_sha256":FREEZE,"source_sha256":offline.digest(Path(__file__)),
            "stage":stage,"initial_groups":groups,"selected":selection,"gates":gates,"rows":rows,
            "all_preparations_qualified":all(r["qualification"]["qualified"] for r in rows)}


def verify_stage(path,stage,blocked,modes):
    prev=io.read_json(path/"summary.json")
    actual=evaluate(path,[read_case(path/r10.key(d,m)) for d in design(stage) for m in modes],stage,blocked,modes)
    if actual!=prev:
        raise ValueError("Immutable per-case score/instrumentation receipts differ on recomputation")
    return actual


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=SEEDS)
    for k in ("freeze","episodes","checkpoint","output"):
        p.add_argument(k,type=Path)
    p.add_argument("--development",type=Path)
    a=p.parse_args()
    blocked=initial_lineage(a.freeze,a.episodes,a.checkpoint)
    modes=MODES
    if a.stage=="heldout":
        if a.development is None:
            p.error("Exact development readback required before locked holdout")
        dev=verify_stage(a.development,"development",blocked,MODES)
        if not dev["all_preparations_qualified"] or not dev["selected"]:
            raise ValueError("Frozen gate failed. Do not start heldout.")
        blocked.update(dev["initial_groups"].values())
        modes=("aligned",dev["selected"])
    a.output.mkdir(exist_ok=False)
    rows=[]
    for d in design(a.stage):
        for mode in modes:
            r=run_case(a.output,d,mode)
            rows.append(r)
            print(r["id"],r["qualification"]["qualified"],r["metrics"]["passed"],r["stop"]["active"],
                  r["stop"]["release_control_frame"],r["stop"]["tail_all_touch"],flush=True)
    result=evaluate(a.output,rows,a.stage,blocked,modes)
    offline.write_json(a.output/"summary.json",result)
    print(result["gates"],flush=True)


if __name__=="__main__":
    main()
