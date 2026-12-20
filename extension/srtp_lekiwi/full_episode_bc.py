"""R12 complete-teacher dataset and equal-budget pure BC side study; no product wiring."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

import numpy as np
import torch

from . import active_teacher_stop as r11
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import full_corrective_teacher as r10
from . import lane_active_teacher as r11b
from . import push_tasks as tasks
from . import reachable_correction as r9
from . import slow_push_chain as io
from .full_bc_station_selection import select_station_windows
from .full_bc_windows_prep import build_teacher_windows
from .push_metrics import wrap_angle,yaw_of

BASE = "7914fcc1903479d2cafa14d53a94afbfad458263"
PROTOCOL = "srtp-full-teacher-bc-r12-v1"
PREREG = "2fd96f9473ce80707ba9fe64f9b950c34b8a66a8202168d643acad9b5c199472"
R11B_SOURCE = "880160ed53be1df175784e8e8a74e9e9146ee77024cc02e47a30bb0f0a9f9b74"
R11B = {"development":"334349c550f4624e016f1804f53de7824053ac0b355edbfb44fed1cb4516b8b9",
        "heldout":"fcbdc2d96514c8e98d5ac7ac9ad8f92361fc8f91121a50132b805f64013ef4c1"}
SEEDS = {"development": ((450,-.00320,.75),(451,.00320,.75)),
         "training": ((460,-.00365,1.65),(461,.00365,1.65),(462,-.00415,-.85),(463,.00415,-.85)),
         "heldout": ((470,-.00405,2.10),(471,.00405,2.10),(472,-.00455,-1.70),(473,.00455,-1.70))}
MODES = ("frozen","ordinary","correction")
TEACHER_BIASES = (("common",3.),("ordinary",4.5),("correction",14.))
BC_BIASES = (("common",3.),("correction",14.))
STEPS=160
RNG=64192012


def sha(*arrays):
    h=hashlib.sha256()
    for a in arrays:
        a=np.ascontiguousarray(a)
        h.update(f"{a.dtype}:{a.shape}:".encode())
        h.update(a.tobytes())
    return h.hexdigest()


class WitnessLane(r11b.LaneTeacher):
    """A read-only policy call counter that witnesses the real teacher request, not a report inference."""
    def __init__(self,ref,arm):
        super().__init__(ref,arm,"lane")
        self.call=0
        self.witness=None

    def __call__(self,obs):
        action=super().__call__(obs)
        if self.stop_requested and self.witness is None:
            self.witness=self.call
        self.call+=1
        return action


def baseline_identities(freeze,episodes,checkpoint):
    if offline.digest(freeze/"SRTP_R12_PREREG.md")!=PREREG or offline.digest(Path(r11b.__file__))!=R11B_SOURCE:
        raise ValueError("Exact R12 protocol and signed lane teacher required")
    base=r11b.initial_lineage(freeze,episodes,checkpoint)
    for k,h in R11B.items():
        p=freeze/f"r11b-{k}.json"
        if offline.digest(p)!=h:
            raise ValueError("Prior physical identity lineage absent")
        report=io.read_json(p)
        if report["selected"]!="lane":
            raise ValueError("Lane teacher was not independently qualified")
        base.update(report["initial_groups"].values())
    if len(base)!=94:
        raise ValueError("Physical-state lineage denominator is incomplete")
    return base


def design(stage):
    biases=BC_BIASES if stage=="heldout" else TEACHER_BIASES
    for seed,y,yaw in SEEDS[stage]:
        for j,(role,bias) in enumerate(biases):
            lateral="offset" if bias==14. else "near"
            for i,hist in enumerate(("slow","normal")):
                yield {"seed":seed,"side":1 if y>0 else -1,"initial_y":y,"yaw":yaw,
                       "slot":2*j+i,"cell":[lateral,hist],"role":role,"bias_mm":bias}


def key(d,mode):
    return f"b{d['seed']}-{d['role']}-{d['cell'][1]}-{mode}"


def near_zero(q,p,handoff):
    """Read-only original active pure-BC signals, never controller/runtime output."""
    stop=p["max_active_frames"]
    if p["release_control_frame"] is not None or len(q["timestamps"])!=stop+28:
        raise ValueError("Pure BC runner stopped/length changed")
    if handoff is None:
        return {"observed":False,"frame":None,"lead_frames":0,"lead_s":0.,"note":"no handoff"}
    states=q["states"][handoff:stop]; a=q["actions"][handoff:stop,6:9]
    end=q["reference_xy"][-1]; axis=(end-q["reference_xy"][0])/.15
    d=end-states[:,9:11]
    yaw=abs(wrap_angle(q["reference_yaw"][-1]-yaw_of(q["object_quat"][handoff:stop])))
    goal=(np.linalg.norm(d,axis=1)<.009)&(yaw<np.radians(8.))&(np.maximum(d@axis,0.)<.00825)
    cmd=(np.linalg.norm(a[:,:2],axis=1)<=.005)&(abs(a[:,2])<=1.5)
    def trailing(mask):
        misses=np.flatnonzero(~mask)
        end_run=(len(mask)-int(misses[-1])-1) if misses.size else len(mask)
        return int(end_run)
    n=trailing(goal&cmd); command_only=trailing(cmd)
    return {"observed":n>=9,"frame":stop-n if n else None,"lead_frames":n,"lead_s":n/30.,
            "command_near_zero_lead_frames":command_only,"command_near_zero_without_target_gate":command_only>=9 and n<9,
            "last_active_command":a[-1].tolist(),"true_final_position_error_mm":float(np.linalg.norm(d[-1])*1000.),
            "last_active_measured_planar_base_velocity_mm_s":float(np.linalg.norm(states[-1,12:14])*1000.),
            "tail_contact_ticks":int(q["tool_contact"][p["active_steps"]:].sum())}


def exact_windows(q,raw,s,score,witness):
    if not witness["active"] or witness["predicate_frame"]!=s["teacher_zero_request_frame"]:
        raise ValueError("Missing independent witness for genuine active terminal command")
    batch=build_teacher_windows(q["states"],q["actions"],q["object_quat"],q["timestamps"],q["reference_xy"][-1],
        handoff_frame=s["handoff"],released_frame=raw["release_control_frame"],max_active_frames=raw["max_active_frames"],
        active_request_frame=s["teacher_zero_request_frame"],episode_passed=score["passed"],
        foreign_contact_steps=score["contact"]["non_tool_robot_steps"],physics_timestep_s=.001,
        settled_frames=raw["settle_frames"])
    batch=select_station_windows(batch,q["states"],q["reference_xy"])
    if batch.observations.shape!=(15,16) or batch.applied_target_chunks.shape!=(15,4,3) or int(batch.valid_horizon_mask.sum())!=54:
        raise ValueError("Full-teacher window budget changed")
    return batch


def read_case(path,need_windows=False):
    s=io.read_json(path/"r12.json")
    raw=io.read_json(path/"report.json")
    tags={k:v for k,v in s.items() if k not in ("handoff","geometry","teacher_zero_request_frame")}
    if (raw["controller_parameters"]!=tags or raw["controller"]!=PROTOCOL or raw["criteria"]!=tasks.CRITERIA
            or raw["tool"]["name"]!="plate" or raw["control_target_hz"]!=30 or raw["settle_frames"]!=27):
        raise ValueError("Registered case or original scorer differs")
    score=tasks.recheck_case(path)
    with np.load(path/"telemetry.npz",allow_pickle=False) as q:
        qx=r9.admission(q,s,raw)
        ident=closed.initial_identity(q["qpos"][0],q["qvel"][0])
        v={"id":path.name,"spec":s,"initial":ident,"admission":qx,"metrics":score,"terminal":None,
           "sha_telemetry":raw["assets_sha256"]["telemetry.npz"],"sha_receipt":offline.digest(path/"r12.json"),
           "window_hash":None,"window_frames":None,"valid_window_targets":None,"window_failure":None}
        batch=None
        if s["mode"]=="teacher":
            v["terminal"]=r11.stop_receipt(q,raw,s)
            try:
                if not qx["qualified"]:
                    raise ValueError("Prepared physical history failed prior shared qualification")
                batch=exact_windows(q,raw,s,score,v["terminal"])
            except ValueError as exc:
                v["window_failure"]=str(exc)
            else:
                v["window_hash"]=sha(batch.frames,batch.observations,batch.applied_target_chunks,batch.valid_horizon_mask)
                v["window_frames"]=batch.frames.tolist()
                v["valid_window_targets"]=batch.valid_horizon_mask.sum(axis=1).tolist()
        elif s["mode"] in MODES and s["teacher_zero_request_frame"] is None:
            v["terminal"]=near_zero(q,raw,s["handoff"])
        else:
            raise ValueError("BC received teacher event metadata")
    return (v,batch) if need_windows else v


def run_case(out,d,mode,model=None):
    holders=[]
    metadata={**d,"mode":mode}
    def factory(ref,arm):
        c=r9.Reachable(ref,arm,d["side"],d["bias_mm"],d["cell"][1],"teacher" if mode=="teacher" else "frozen",model,d["seed"])
        if mode=="teacher":
            c.learner=WitnessLane(ref,arm)
        holders.append(c)
        return c
    def observe(sim,frame,sample):
        r9.observe_first_handoff(holders,sim,frame,sample)
    path=out/key(d,mode)
    tasks.run_case("T2",path,tool="plate",seed=d["seed"],controller_factory=factory,observer=observe,
                   initial_lateral_and_yaw=(d["initial_y"],d["yaw"]),
                   controller_provenance={"controller":PROTOCOL,"trajectory_source":"r12-"+mode,
                     "source_scope":"Shared T2 preparation followed by simulator teacher or pure BC; no stopping intervention",
                     "controller_parameters":metadata})
    c=holders[0]
    witness=getattr(c.learner,"witness",None) if mode=="teacher" else None
    offline.write_json(path/"r12.json",{**metadata,"handoff":c.handoff,"geometry":c.geometry,
                                        "teacher_zero_request_frame":None if witness is None else c.handoff+witness})
    return read_case(path)


def evaluate(path,rows,stage,blocked,modes):
    matrix={key(d,m):{**d,"mode":m} for d in design(stage) for m in modes}
    if len(matrix)!=len(rows) or set(matrix)!={r["id"] for r in rows}:
        raise ValueError("Whole registered physical design missing")
    groups={}
    for r in rows:
        s=r["spec"]
        if any(s[k]!=v for k,v in matrix[r["id"]].items()) or groups.setdefault(str(s["seed"]),r["initial"])!=r["initial"]:
            raise ValueError("Changed factor or unmatched physical initial state")
    if len(set(groups.values()))!=len(groups) or set(groups.values())&blocked:
        raise ValueError("Reused physical identity")
    gates={}
    if stage=="heldout":
        index={r["id"]:r for r in rows}
        for d in design(stage):
            for m in MODES[1:]:
                r10.verify_prefix(path,index[key(d,m)],index[key(d,"frozen")])
        def pairs(mode,comparison,kind):
            out={"gain":[],"loss":[],"new_non_tool_contact":[]}
            for d in design(stage):
                if d["cell"][0]!=kind: continue
                a=index[key(d,comparison)]; b=index[key(d,mode)]
                p=a["metrics"]; q=b["metrics"]
                if p["passed"]!=q["passed"]:
                    out["gain" if q["passed"] else "loss"].append(b["id"])
                if q["contact"]["non_tool_robot_steps"] and not p["contact"]["non_tool_robot_steps"]:
                    out["new_non_tool_contact"].append(b["id"])
            return out
        for comparison in ("frozen","ordinary"):
            gates[comparison]={k:pairs("correction",comparison,k) for k in ("near","offset")}
        gates["next_test_signal"]=all(len(gates[m]["offset"]["gain"])>len(gates[m]["offset"]["loss"]) for m in ("frozen","ordinary"))             and not gates["frozen"]["near"]["loss"] and not any(
                gates[m][k]["new_non_tool_contact"] for m in ("frozen","ordinary") for k in ("near","offset"))
    return {"protocol":PROTOCOL,"private_base":BASE,"prereg_sha256":PREREG,"source_sha256":offline.digest(Path(__file__)),
            "stage":stage,"initial_groups":groups,"gates":gates,
            "teacher_data_gate":all(r["window_failure"] is None and r["window_frames"] for r in rows) if stage!="heldout" else None,
            "rows":rows}


def verify_stage(path,stage,blocked,modes):
    sheet=io.read_json(path/"summary.json")
    actual=evaluate(path,[read_case(path/key(d,m)) for d in design(stage) for m in modes],stage,blocked,modes)
    if actual!=sheet:
        raise ValueError("Cold stage results/factors did not match saved raw files")
    return actual


def train_candidates(root,output,data,episodes,checkpoint):
    _,bc,norm=offline.load_models(checkpoint)
    old_x,old_y=offline.concat(offline.dataset(episodes)["train"])
    # Re-read every distinct teacher archive once before the two arms; common contains identical shared trajectories.
    batch={}
    for row in data["rows"]:
        r,b=read_case(root/row["id"],need_windows=True)
        if r!=row or b is None:
            raise ValueError("Training uses only fully qualified archived teacher tracks")
        batch[r["id"]]=b
    fitted={}
    model_tensors={}
    for mode in MODES[1:]:
        parts=[batch[r["id"]] for r in data["rows"] if r["spec"]["role"] in ("common",mode)]
        xs=np.concatenate([x.observations for x in parts])
        ys=np.concatenate([x.applied_target_chunks for x in parts])
        valid=np.concatenate([x.valid_horizon_mask for x in parts])
        if len(parts)!=16 or len(xs)!=240 or int(valid.sum())!=864:
            raise ValueError("New matched true trajectory and supervised horizon budgets differ")
        model=deepcopy(bc).train()
        trainer=torch.optim.AdamW(model.parameters(),lr=1.e-4,weight_decay=.001)
        rng=np.random.default_rng(RNG)
        coverage=hashlib.sha256()
        losses=[]
        for step in range(STEPS):
            oi=rng.integers(len(old_x),size=96); ni=rng.integers(len(xs),size=32)
            coverage.update(np.r_[oi,ni].tobytes())
            x=np.r_[old_x[oi],xs[ni]]
            y=np.r_[old_y[oi],ys[ni]]
            z=np.r_[np.ones((96,4),dtype=bool),valid[ni]]
            want=torch.from_numpy((y-norm[2])/norm[3])
            inputs=torch.from_numpy((x-norm[0])/norm[1])
            mask=torch.from_numpy(z[:,:,None])
            err=(model(inputs).reshape(-1,4,3)-want).square()
            loss=(err*mask).sum()/(mask.sum()*3)
            trainer.zero_grad(set_to_none=True)
            loss.backward(); trainer.step()
            losses.append(float(loss.detach()))
        if not np.isfinite(losses).all():
            raise ValueError("Invalid optimizer trace")
        fitted[mode]={"new_rows":len(xs),"valid_target_steps":int(valid.sum()),"new_case_count":len(parts),
                      "training_xy_mask_sha256":sha(xs,ys,valid),"loss":losses,"draw_sha256":coverage.hexdigest()}
        for k,v in model.state_dict().items():
            model_tensors[mode+"_"+k]=v.detach().numpy()
    assert fitted["ordinary"]["draw_sha256"]==fitted["correction"]["draw_sha256"]
    output.mkdir(exist_ok=False)
    weights=output/"matched_weights.npz"
    np.savez_compressed(weights,**model_tensors)
    sheet={"protocol":PROTOCOL,"prereg_sha256":PREREG,"source_sha256":offline.digest(Path(__file__)),
           "train_summary_sha256":offline.digest(root/"summary.json"),"old_train_weights_sha256":offline.digest(checkpoint),
           "new_models":fitted,"match_seed":RNG,"updates":STEPS,"weights_sha256":offline.digest(weights)}
    offline.write_json(output/"summary.json",sheet)
    return sheet


def study(args):
    blocked=baseline_identities(args.freeze,args.episodes,args.checkpoint)
    mode=("teacher",)
    model={}
    if args.stage!="development":
        if args.development is None:
            raise SystemExit("Read back the development checkpoint first")
        dev=verify_stage(args.development,"development",blocked,mode)
        if not dev["teacher_data_gate"]:
            raise ValueError("Frozen feasibility did not qualify; do not collect the training set")
        blocked.update(dev["initial_groups"].values())
    if args.stage in ("fit","heldout"):
        if args.train is None:
            raise SystemExit("Exact matched full-teacher training archive required")
        train=verify_stage(args.train,"training",blocked,mode)
        if not train["teacher_data_gate"]:
            raise ValueError("Full demonstration dataset failed initial admission; do not fit")
        blocked.update(train["initial_groups"].values())
        if args.stage=="fit":
            k=train_candidates(args.train,args.output,train,args.episodes,args.checkpoint)
            print("fitting complete",k["weights_sha256"],flush=True)
            return
        if args.fit is None:
            raise SystemExit("Read back archived dual trained models first")
        f=io.read_json(args.fit/"summary.json")
        if (f["source_sha256"]!=offline.digest(Path(__file__)) or f["train_summary_sha256"]!=offline.digest(args.train/"summary.json")
            or f["weights_sha256"]!=offline.digest(args.fit/"matched_weights.npz") or
            f["old_train_weights_sha256"]!=offline.digest(args.checkpoint)):
            raise ValueError("Fit provenance differs or file not immutable")
        mode=MODES
        model={m:r9.load_incremental(f,args.checkpoint,m,args.fit) for m in mode}
    args.output.mkdir(exist_ok=False)
    rows=[]
    for d in design(args.stage):
        for m in mode:
            r=run_case(args.output,d,m,model.get(m))
            rows.append(r)
            print(r["id"],r["admission"]["qualified"],r["metrics"]["passed"],
                  r["window_failure"] if m=="teacher" else r["terminal"]["observed"],flush=True)
    done=evaluate(args.output,rows,args.stage,blocked,mode)
    offline.write_json(args.output/"summary.json",done)
    print("gate",done["teacher_data_gate"] if args.stage!="heldout" else done["gates"],flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=("development","training","fit","heldout"))
    for k in ("freeze","episodes","checkpoint","output"):
        p.add_argument(k,type=Path)
    for k in ("development","train","fit"):
        p.add_argument("--"+k,type=Path)
    args=p.parse_args()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    study(args)


if __name__=="__main__":
    main()
