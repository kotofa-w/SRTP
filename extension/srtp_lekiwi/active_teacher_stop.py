"""R11 opt-in T2 geometric teacher stopping study; no production hook and no training."""
from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np

from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import full_corrective_teacher as r10
from . import push_tasks as tasks
from . import reachable_correction as r9
from . import slow_push_chain as io
from .push_metrics import yaw_of, wrap_angle

BASE = "64da33a65c9fd75592fafc9277ee088190ce66a7"
PROTOCOL = "srtp-t2-active-teacher-stop-r11-v1"
FREEZE = "bee01e01d6048d30ce786cb29a9423b8ff2e15a05076044dd5e47268eee86800"
R10 = {"development": "5f06ddad7449367c1555f66770d31e4647813a1a5f3eb1c3429bc38bcb6d0b7c",
       "heldout": "3b572e74c4a89e157c6e17dc4bb58b9b8823ce468fe7e7b24d2eb40cf5749e4e"}
SEEDS = {"development": ((380, -.0033, -.55), (381, .0033, -.55)),
         "heldout": ((390, -.0038, 1.10), (391, .0038, 1.10),
                     (392, -.0041, -1.70), (393, .0041, -1.70))}
MODES = ("forward", "late-aligned", "aligned")


class LateFullTeacher(r10.FullTeacher):
    """Late option uses the exact R10 functions and retains command memory when geometry switches."""
    def __init__(self, ref, arm):
        super().__init__(ref,arm,"forward")
        self.first_align_phase = None
        self.k = 0

    def __call__(self, obs):
        if self.mode=="forward" and float((obs.state[9:11]-self.ref.xy[0])@self.u)>=.090:
            self.mode = "aligned"
            self.first_align_phase = self.k
        out=super().__call__(obs)
        self.k+=1
        return out


def stop_receipt(q, report, spec):
    """Independent reading of clock, preact stride, predicate, command zero, original settle, and physical contact."""
    k=report["release_control_frame"]
    if report["metrics"]["requested_stop_frame"]!=k:
        raise ValueError("Original report stop indexes disagree")
    t=q["timestamps"]; act=q["actions"][:,6:9]; x=q["states"][:,9:11]
    hit=q["tool_contact"]; route=q["reference_xy"]; ref_yaw=q["reference_yaw"][-1]
    dx=route[-1]-route[0]; length=float(np.linalg.norm(dx)); u=dx/length
    active=report["active_steps"]; max_frames=report["max_active_frames"]
    if len(t)!=len(act) or not np.isclose(t[-1]*1000,len(hit),atol=.001,rtol=0) or len(hit)-active!=900:
        raise ValueError("Original 900ms settle samples missing")
    f=max_frames if k is None else k
    if len(t)-1-f!=27 or not np.isclose(t[f]*1000,active,atol=.001,rtol=0) or not (0<f<=max_frames):
        raise ValueError("Original 27-frame boundary changed")
    start_contact=hit[active:]
    result={"active":False,"release_control_frame":k,"predicate_frame":None,"zero_issued_frame":None,
            "max_active_frames":max_frames,"first_executor_frame":f,"used_full_active_budget":k is None,
            "tail_physics_steps":len(start_contact),"tail_touch_ticks":int(start_contact.sum()),
            "tail_all_touch":bool(start_contact.all()),"tail_end_touch":bool(start_contact[-1]),
            "tail_net_object_xy_mm":float(np.linalg.norm(x[-1]-x[f])*1000),
            "tail_object_yaw_change_deg":float(np.degrees(abs(wrap_angle(yaw_of(q["object_quat"][-1])-
                            yaw_of(q["object_quat"][f]))))),
            "lead_s":0.0,"lead_frames":0,"world_end_cross_track_mm":float((x[-1]-route[-1])@np.array([-u[1],u[0]])*1000),
            "zero_from_executor_boundary":bool(np.all(act[f:]==0))}
    if k is None:
        return {**result,"last_controller_actual":act[f-1].tolist()}
    j=k-1
    if not (1<=j and spec["handoff"] is not None and spec["handoff"]<=j):
        raise ValueError("Malformed causal command receipt")
    g=float(np.linalg.norm(route[-1]-x[j]))
    yaw=float(abs(wrap_angle(ref_yaw-yaw_of(q["object_quat"][j]))))
    remaining=length-float(np.clip((x[j]-route[0])@u,0.,length))
    original_predicate=g<.009 and yaw<np.radians(8.) and remaining<min(.012,.055*length)
    last_nonzero=bool(np.any(act[j-1]!=0))
    effective_zero=bool(np.all(act[j:]==0))
    lead=max_frames-k
    return {**result,"active":bool(lead>=9 and original_predicate and last_nonzero and effective_zero),
            "predicate_frame":j,"zero_issued_frame":j,"lead_frames":lead,"lead_s":lead/30.,
            "original_predicate_valid":bool(original_predicate),"pose_error_mm_on_zero":g*1000,
            "yaw_error_deg_on_zero":float(np.degrees(yaw)),"remaining_mm_on_zero":remaining*1000,
            "advance_distance_active_settle_mm":float(np.linalg.norm(x[-1]-x[j])*1000),
            "last_controller_actual":act[j].tolist(),"before_zero_actual":act[j-1].tolist(),
            "zero_through_end":effective_zero,"prezero_was_nonzero":last_nonzero}


def initial_lineage(freeze, episodes, checkpoint):
    if offline.digest(freeze/"SRTP_R11_PREREG.md")!=FREEZE:
        raise ValueError("R11 schedule does not match the immutable pre-registration")
    old=r10.initial_lineage(freeze,episodes,checkpoint)
    for stage,sha in R10.items():
        z=freeze/f"r10-{stage}.json"
        if offline.digest(z)!=sha:
            raise ValueError("Prior physical identity receipt missing or changed")
        old.update(io.read_json(z)["initial_groups"].values())
    if len(old)!=86:
        raise ValueError("Prior physical initial coverage incomplete")
    return old


def design(stage):
    for seed,y,yaw in SEEDS[stage]:
        for slot,(lateral,hist) in enumerate(r9.CELLS):
            yield {"seed":seed,"side":1 if y>0 else -1,"initial_y":y,"yaw":yaw,
                   "cell":[lateral,hist],"slot":slot,"bias_mm":r9.SIDE[lateral]}


def read_case(path):
    s=io.read_json(path/"r11.json")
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
        if s["mode"]=="late-aligned":
            events=np.flatnonzero(x[:q["states"].shape[0]-p["settle_frames"]-1]>=.090)
            expected=int(events[0]) if events.size else None
        else:
            expected=None if s["mode"]=="forward" else s["handoff"]
        if s["first_align_frame"]!=expected:
            raise ValueError("Geometry mode did not switch at first registered active frame")
        end=stop_receipt(q,p,s)
        final=float((x[-1]-.150)*1000.)
        peak=float((x.max()-.150)*1000.)
    return {"id":path.name,"spec":s,"qualification":quality,"metrics":m,"initial":initial,"stop":end,
            "signed_final_mm":final,"signed_peak_mm":peak,"raw_sha256":p["assets_sha256"]["telemetry.npz"],
            "receipt_sha256":offline.digest(path/"r11.json")}


def run_case(out,d,mode):
    holders=[]
    spec={**d,"mode":mode}
    def factory(ref,arm):
        c=r9.Reachable(ref,arm,d["side"],d["bias_mm"],d["cell"][1],"teacher",None,d["seed"])
        c.learner=LateFullTeacher(ref,arm) if mode=="late-aligned" else r10.FullTeacher(ref,arm,mode)
        holders.append(c)
        return c
    def observe(sim,frame,sample):
        r9.observe_first_handoff(holders,sim,frame,sample)
    path=out/r10.key(d,mode)
    tasks.run_case("T2",path,tool="plate",seed=d["seed"],controller_factory=factory,observer=observe,
                   initial_lateral_and_yaw=(d["initial_y"],d["yaw"]),
                   controller_provenance={"controller":PROTOCOL,"trajectory_source":"r11-"+mode,
                     "source_scope":"Geometry teacher on live simulator state; active halt only, not physical disengagement",
                     "controller_parameters":spec})
    c=holders[0]
    first=None if mode=="forward" else c.handoff
    if mode=="late-aligned":
        k=c.learner.first_align_phase
        first=None if k is None else first+k
    offline.write_json(path/"r11.json",{**spec,"handoff":c.handoff,"geometry":c.geometry,"first_align_frame":first})
    return read_case(path)


def gate(rows,mode,stage):
    cells={(r["spec"]["seed"],r["spec"]["slot"],r["spec"]["mode"]):r for r in rows}
    compare=[(r,cells[r["spec"]["seed"],r["spec"]["slot"],"forward"]) for r in rows if r["spec"]["mode"]==mode]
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
        baseline=index[r10.key(d,"forward")]
        for m in modes[1:]:
            r=index[r10.key(d,m)]
            r10.verify_prefix(root,r,baseline)
            if m=="late-aligned":
                # Prove first 90mm of generated directions is unchanged (including float state at switch).
                with np.load(root/baseline["id"]/"telemetry.npz",allow_pickle=False) as a,np.load(
                    root/r["id"]/"telemetry.npz",allow_pickle=False) as b:
                    k=r["spec"]["first_align_frame"]
                    k=len(b["timestamps"])-1 if k is None else k
                    if not all(np.array_equal(a[x][:k+1],b[x][:k+1]) for x in ("qpos","qvel","states")) or not np.array_equal(
                            a["actions"][:k],b["actions"][:k]):
                        raise ValueError("Late controller changed a supposedly common pre-alignment prefix")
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
        modes=("forward",dev["selected"])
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
