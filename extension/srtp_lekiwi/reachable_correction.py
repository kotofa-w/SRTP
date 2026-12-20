"""R9 reachable-state demonstration and matched-budget BC study; independent research only."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch

from . import bc_coverage as r8
from . import contact_mirror_study as mirror
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import gap_offset_factorial as r6
from . import push_tasks as tasks
from . import reapproach_assay as r4
from . import slow_push_chain as r7
from .push_metrics import wrap_angle, yaw_of

PROTOCOL="srtp-reachable-correction-bc-v1"
PREREG="7a6cb545d849a7729f389dfbbb3fce9238feae65a8a5dd3b56a4b46fda357bcc"
EARLIER_R7={"r7-pilot.json":"f8c9a14d461f3b0d53e3bf4e2c73d39ff9874a115f7049463f6497ce95b3f44c",
            "r7-heldout.json":"1cbba8d77b0333eab0d08a99a2d4dd7d54f2ca4f4ee07763c6b90da0c1fc1e4f"}
SEEDS={"pilot":((315,1,.0011,.45),(316,-1,.0011,.45)),
       "train":((320,-1,.0017,.90),(321,1,.0017,.90)),
       "heldout":((330,-1,.0022,-.95),(331,1,.0022,-.95),(332,-1,.0026,1.55),(333,1,.0026,1.55))}
CELLS=(("near","slow"),("near","normal"),("offset","slow"),("offset","normal"))
REF_SPEED={"slow":.012,"normal":.028}
SIDE={"near":3.,"offset":14.}
NUISANCE=(-.75,-.25,.25,.75)
MODES=("frozen","ordinary","correction")
WINDOWS=np.arange(0,32,4)
STEPS=160
RNG_SEED=int(PREREG[:8],16)


def prep_request(k, bias_m, state, history):
    dy=float(state[10]-state[7]-bias_m)
    return np.array([.095 if k<66 else REF_SPEED[history],float(np.clip(2*dy,-.03,.03)),0.])


class Reachable:
    def __init__(self, ref,arm,side,bias_mm,history,mode,models,seed):
        self.ref,self.arm,self.bias_m,self.history=ref,np.asarray(arm),side*bias_mm/1000.,history
        self.k=0
        self.handoff=None
        self.previous=np.zeros(3)
        self.geometry=None
        self.learner=tasks.ScriptedPush(ref,arm) if mode=="teacher" else closed.LearnedPush(
            ref,arm,"bc",models,closed.case_rng("T2",seed))

    def ready(self,state):
        return float(state[9]-self.ref.xy[0,0]) >= .035

    @property
    def stop_requested(self):
        return self.handoff is not None and getattr(self.learner,"stop_requested",False)

    def __call__(self, obs):
        if self.handoff is None and self.ready(obs.state):
            self.handoff=self.k
            self.learner.previous=self.previous.copy()
        if self.handoff is None:
            request=closed.bounded_command(prep_request(self.k,self.bias_m,obs.state,self.history),self.previous)
            cmd=np.r_[self.arm,request]
        else:
            if isinstance(self.learner,tasks.ScriptedPush):
                cmd=self.learner(obs)
            else:
                # LearnedPush reads current state/quaternion and its own last truly applied input.
                cmd=self.learner(obs)
        self.previous=np.r_[cmd[6:8],np.degrees(np.radians(cmd[8]))]
        self.k+=1
        return cmd


def admission(raw,study,report):
    r=study["handoff"]
    if r is None:
        return {"qualified":False,"criteria":{"reached":False}}
    t=raw["timestamps"];state=raw["states"];a=raw["actions"]
    x=state[:,9]-raw["reference_xy"][0,0]
    at=np.flatnonzero(x>=.035)
    if len(at)==0 or int(at[0])!=r:
        raise ValueError("Handoff not the first reachable phase tick")
    elapsed=float(t[r])
    i=int(np.searchsorted(t,elapsed-.300+1e-9,side="right")-1)
    if i<0:
        i=0
    start,end=np.round(np.array([t[i],t[r]])*1000).astype(int)
    hit=raw["tool_contact"][start:end]
    bw=(state[r,6]-state[i,6])/(t[r]-t[i])*1000.
    ow=(state[r,9]-state[i,9])/(t[r]-t[i])*1000.
    cmd=float(np.mean(a[i:r,6])*1000.)
    relative=float((state[r,10]-state[r,7])*1000.*study["side"])
    g=study["geometry"]
    offset_mode=study["cell"][0]
    hist=study["cell"][1]
    band_side=(.5,7.) if offset_mode=="near" else (8.,23.)
    band_base,band_cube,band_cmd=((1.,7.),(0.,8.),(10.,14.)) if hist=="slow" else (
        (9.,20.),(8.,18.),(26.,30.))
    observed=(float(hit.mean()) if len(hit) else 0.)
    largest=max((int(b-a) for a,b in r6.runs(~hit)),default=0)
    n_active=int(np.count_nonzero(t<report["active_steps"]*.001-1e-8))
    fit_window = (r+int(WINDOWS[-1])+offline.HORIZON <= n_active)
    checks={"reached":.035<=x[r]<=.038,"history_stage":elapsed-t[66]>=.300-1e-8,
            "contact":observed>=.8 and largest<150,"foreign":not raw["non_tool_contact"].any(),
            "side":band_side[0]<=relative<=band_side[1],"geometry":g is not None and
            g["frame"]==r and g["lateral_overlap_mm"]>=40. and abs(g["object_yaw_minus_plate_deg"])<=12.,
            "base_history":band_base[0]<=bw<=band_base[1],"cube_history":band_cube[0]<=ow<=band_cube[1],
            "applied_history":band_cmd[0]<=cmd<=band_cmd[1],"teacher_active_headroom":fit_window}
    checks={k:bool(v) for k,v in checks.items()}
    return {"qualified":all(checks.values()),"criteria":checks,
            "touch_fraction":observed,"longest_loss_ms":largest,"elapsed_s":elapsed,"progress_mm":float(x[r]*1000),
            "side_mm":relative,"base_front_mm_s":float(bw),"cube_front_mm_s":float(ow),
            "sent_mm_s":cmd,"geometry":g}


def case_design(phase):
    cases=[]
    match_role=("correction","ordinary") if phase=="train" else ("teacher",)
    for i,(seed,sign,offset,yaw) in enumerate(SEEDS[phase]):
        for role in match_role:
            for slot,cell in enumerate(CELLS):
                nuisance=NUISANCE[slot if i==0 else len(CELLS)-slot-1] if phase=="train" else 0.
                actual=("near","normal") if role=="ordinary" else cell
                cases.append({"seed":seed,"side":sign,"initial_y":sign*offset,"yaw":yaw,
                              "role":role,"slot":slot,"cell":list(actual),
                              "bias_mm":SIDE[actual[0]]+nuisance})
    return cases


def key(d,mode):
    return f"b{d['seed']}-{d['role']}-{d['slot']}-{mode}"


def observe_first_handoff(controllers,sim,frame,sample):
    if not controllers:
        return
    p=controllers[0]
    if p.geometry is not None or not p.ready(sample["state"]):
        return
    data=sim.data; model=sim.model; t=sim.tool_geom; o=sim.object_geom
    plate=sim.tcp_pose(data=data)
    blade=r6.vertices(data.geom_xpos[t],data.geom_xmat[t].reshape(3,3),model.geom_size[t])
    cube=r6.vertices(data.geom_xpos[o],data.geom_xmat[o].reshape(3,3),model.geom_size[o])
    g=r6.projected_metrics(plate,blade,data.geom_xpos[o],cube)
    py=np.arctan2(plate[1,0],plate[0,0])
    oy=yaw_of(np.asarray(sample["object_quat"])[None,:])[0]
    p.geometry={**g,"frame":frame,"object_yaw_minus_plate_deg":float(np.degrees(wrap_angle(oy-py)))}


def run_case(root,d,mode,models=None):
    path=root/key(d,mode)
    holders=[]
    def factory(ref,arm):
        c=Reachable(ref,arm,d["side"],d["bias_mm"],d["cell"][1],mode,models,d["seed"])
        holders.append(c)
        return c
    def observer(sim,frame,sample):
        observe_first_handoff(holders,sim,frame,sample)
    tasks.run_case("T2",path,tool="plate",seed=d["seed"],controller_factory=factory,
                   initial_lateral_and_yaw=(d["initial_y"],d["yaw"]),observer=observer,
                   controller_provenance={"controller":PROTOCOL,"source_scope":"Scheduled preparation then isolated teacher or pure BC",
                                          "trajectory_source":"r9-"+mode,"controller_parameters":{"design":d,"mode":mode}})
    c=holders[0]
    offline.write_json(path/"r9.json",{**d,"mode":mode,"handoff":c.handoff,"geometry":c.geometry})
    return read_case(path)


def read_case(path):
    s=r7.read_json(path/"r9.json")
    p=r7.read_json(path/"report.json")
    source=p["controller_parameters"]
    for k,v in source["design"].items():
        if s.get(k)!=v:
            raise ValueError("Case receipt differs from registered trajectory")
    if (p["controller"]!=PROTOCOL or p["tool"]["name"]!="plate" or source["mode"]!=s["mode"]
        or p["criteria"]!=tasks.CRITERIA or p["settle_frames"]!=27 or p["control_target_hz"]!=30):
        raise ValueError("Original evaluation criteria/source changed")
    measured=tasks.recheck_case(path)
    with np.load(path/"telemetry.npz",allow_pickle=False) as q:
        score=admission(q,s,p)
        initial=closed.initial_identity(q["qpos"][0],q["qvel"][0])
    return {"id":path.name,"spec":s,"qualification":score,"task_metrics":measured,"initial":initial,
            "telemetry_sha256":p["assets_sha256"]["telemetry.npz"],"receipt_sha256":offline.digest(path/"r9.json")}


def older(frozen,episodes,checkpoint):
    if offline.digest(frozen/"SRTP_R9_PREREG.md")!=PREREG:
        raise ValueError("R9 pre-registration mismatch")
    _,demo=closed.input_check(episodes,checkpoint)
    old=set(demo)|mirror.verified_prior(frozen)
    for n,h in {**r4.R3,**r6.R5,**r7.EARLIER_R6,"r4-pilot.json":r6.R4_SHA,**EARLIER_R7}.items():
        p=frozen/n
        if offline.digest(p)!=h:
            raise ValueError("Earlier physical initial identities changed")
        j=r7.read_json(p)
        if n in r7.EARLIER_R6:
            old.update(v["initial"] for v in j["rows"])
        elif n in EARLIER_R7:
            old.update(j["physical_initials"])
        else:
            x=j["initial_states"]
            old.update(x.values() if isinstance(x,dict) else x)
    if len(old)!=72:
        raise ValueError("Incomplete older physical-state lineage")
    return old


def bundle(rows,phase,blocked):
    exp={key(d,"teacher"):d for d in case_design(phase)}
    if len(rows)!=len(exp) or {r["id"] for r in rows}!=set(exp):
        raise ValueError("Incomplete frozen case matrix")
    ids={}
    for r in rows:
        s=r["spec"]; d=exp[r["id"]]
        if any(s.get(k)!=v for k,v in d.items()) or ids.setdefault(s["seed"],r["initial"])!=r["initial"]:
            raise ValueError("Frozen factor or shared physical initial state differs")
    if len(set(ids.values()))!=len(ids) or set(ids.values())&blocked:
        raise ValueError("New physical initial-state split overlap")
    return {"protocol":PROTOCOL,"phase":phase,"source_sha256":offline.digest(Path(__file__)),
            "prereg_sha256":PREREG,"blocked_initials":len(blocked),
            "all_qualified":all(r["qualification"]["qualified"] for r in rows),
            "initial_states":{str(k):v for k,v in ids.items()},
            "failure_counts":dict(Counter(k for r in rows for k,v in r["qualification"]["criteria"].items() if not v)),
            "rows":rows}


def verify_stage(path,phase,blocked):
    prior=r7.read_json(path/"summary.json")
    sane=bundle([read_case(path/r["id"]) for r in prior["rows"]],phase,blocked)
    if prior!=sane:
        raise ValueError("Archived stage failed exact recomputation")
    return prior


def collect_phase(out,phase,blocked):
    out.mkdir(exist_ok=False)
    rows=[]
    for d in case_design(phase):
        a=run_case(out,d,"teacher")
        rows.append(a)
        print(a["id"],a["qualification"],flush=True)
    result=bundle(rows,phase,blocked)
    offline.write_json(out/"summary.json",result)
    return result


def teacher_windows(path,row):
    with np.load(path/"telemetry.npz",allow_pickle=False) as q:
        x,y=offline.windows(q["states"],q["actions"],q["object_quat"],q["reference_xy"][-1])
    k=row["spec"]["handoff"]+WINDOWS
    return x[k],y[k]


def same_seeded_train(bc,norm,rehearsal,new):
    m=deepcopy(bc).train()
    optimizer=torch.optim.AdamW(m.parameters(),lr=.0001,weight_decay=.001)
    rng=np.random.default_rng(RNG_SEED)
    x0,y0=rehearsal; x1,y1=new
    for _ in range(STEPS):
        old=rng.integers(len(x0),size=96)
        add=rng.integers(len(x1),size=32)
        x=np.r_[x0[old],x1[add]]
        y=np.r_[y0[old],y1[add]]
        inp=torch.from_numpy((x-norm[0])/norm[1])
        wanted=torch.from_numpy(((y-norm[2])/norm[3]).reshape(len(x),-1))
        error=(m(inp)-wanted).square().mean()
        optimizer.zero_grad(set_to_none=True)
        error.backward()
        optimizer.step()
    return m.eval()


def train_offline(train_root,held_root,output,train,held,episodes,checkpoint):
    full,bc,norm=offline.load_models(checkpoint)
    rehearsal=offline.concat(offline.dataset(episodes)["train"])
    new={}
    models={}
    for mode in MODES[1:]:
        data=[teacher_windows(train_root/r["id"],r) for r in train["rows"] if r["spec"]["role"]==mode]
        new[mode]=tuple(np.concatenate(x,axis=0) for x in zip(*data,strict=True))
        if len(data)!=8 or len(new[mode][0])!=64:
            raise ValueError("Incorrect corrective/ordinary matched sample budget")
        models[mode]=same_seeded_train(bc,norm,rehearsal,new[mode])
    out=[]
    for r in held["rows"]:
        x,y=teacher_windows(held_root/r["id"],r)
        rec={"id":r["id"],"spec":r["spec"],"metrics":{}}
        for name in MODES:
            learner=bc if name=="frozen" else models[name]
            proposed=r8.infer(learner,norm,x)
            bounded=np.array([closed.bounded_command(raw,previous[-3:])
                              for raw,previous in zip(proposed,x,strict=True)])
            err=proposed-y[:,0]
            rec["metrics"][name]={"raw_normalized_rmse":float(np.sqrt(np.mean((err/norm[3])**2))),
                                  "raw_axis_rmse":np.sqrt(np.mean(err**2,axis=0)).tolist(),
                                  "bounded_axis_rmse":np.sqrt(np.mean((bounded-y[:,0])**2,axis=0)).tolist()}
        out.append(rec)
    cells={}
    for s,h in CELLS:
        selected=[r for r in out if r["spec"]["cell"]==[s,h]]
        cells[s+"_"+h]={m:float(np.sqrt(np.mean([r["metrics"][m]["raw_normalized_rmse"]**2
                                                for r in selected]))) for m in MODES}
    hard,clean=cells["offset_slow"],cells["near_normal"]
    gate=(hard["correction"]<=.90*hard["ordinary"] and hard["correction"]<=.90*hard["frozen"] and
          clean["correction"]<=1.10*clean["frozen"])
    output.mkdir(exist_ok=False)
    w=output/"matched_weights.npz"
    state={(mode+"_"+k):v.detach().numpy() for mode,m in models.items() for k,v in m.state_dict().items()}
    np.savez_compressed(w,**state)
    report={"protocol":PROTOCOL,"prereg_sha256":PREREG,"updates":STEPS,"derived_shared_rng_seed":RNG_SEED,
            "fingerprint":offline.digest(Path(__file__)),
            "train_sha256":offline.digest(train_root/"summary.json"),"heldout_sha256":offline.digest(held_root/"summary.json"),
            "new_windows_per_arm":64,"counts_by_cell":dict(Counter("_".join(x["spec"]["cell"]) for x in out)),
            "weights_sha256":offline.digest(w),"offline_gate":gate,"normalized_rmse":cells,"rows":out}
    offline.write_json(output/"summary.json",report)
    return report


def load_incremental(reference,checkpoint,mode,fit):
    flow,base,norm=offline.load_models(checkpoint)
    trained=base
    if mode!="frozen":
        from torch import from_numpy
        with np.load(fit/"matched_weights.npz",allow_pickle=False) as w:
            trained.load_state_dict({k:from_numpy(w[mode+"_"+k]) for k in trained.state_dict()})
    return flow,trained.eval(),norm


def verify_control_prefix(held,root,r):
    handoff=r["spec"]["handoff"]
    expected=r["id"].rsplit("-",1)[0]+"-teacher"
    s=r7.read_json(held/expected/"r9.json")
    if handoff is None or handoff!=s["handoff"]:
        raise ValueError("Live BC path changed prepared prefix timing")
    with np.load(held/expected/"telemetry.npz",allow_pickle=False) as a,np.load(
            root/r["id"]/"telemetry.npz",allow_pickle=False) as b:
        cut=round(a["timestamps"][handoff]*1000)
        if (any(not np.array_equal(a[k][:handoff+1],b[k][:handoff+1]) for k in
                ("qpos","qvel","states","tcp_world","timestamps","object_quat"))
            or not np.array_equal(a["actions"][:handoff],b["actions"][:handoff])
            or not np.array_equal(a["tool_contact"][:cut],b["tool_contact"][:cut])):
            raise ValueError("Comparison did not share the physical preparation")


def closed_evaluate(teachers,out,fit,checkpoint):
    receipt=r7.read_json(fit/"summary.json")
    if (not receipt["offline_gate"] or receipt["fingerprint"]!=offline.digest(Path(__file__))
        or receipt["heldout_sha256"]!=offline.digest(teachers/"summary.json")
        or receipt["weights_sha256"]!=offline.digest(fit/"matched_weights.npz")):
        raise ValueError("Frozen offline gate does not authorize independent closed-loop test")
    models={k:load_incremental(receipt,checkpoint,k,fit) for k in MODES}
    out.mkdir(exist_ok=False)
    rows=[]
    for d in case_design("heldout"):
        for mode in MODES:
            r=run_case(out,d,mode,models[mode])
            verify_control_prefix(teachers,out,r)
            rows.append(r)
            print(r["id"],r["task_metrics"]["passed"],r["task_metrics"]["failure_reasons"],flush=True)
    metrics={k:sum(r["task_metrics"]["passed"] for r in rows if r["spec"]["mode"]==k) for k in MODES}
    index={(r["spec"]["seed"],r["spec"]["slot"],r["spec"]["mode"]):r for r in rows}
    regressions=[]
    improvements=[]
    new_contact=[]
    for r in rows:
        if r["spec"]["mode"]!="correction":
            continue
        z=index[r["spec"]["seed"],r["spec"]["slot"],"frozen"]
        if z["task_metrics"]["passed"] and not r["task_metrics"]["passed"]:
            regressions.append(r["id"])
        if not z["task_metrics"]["passed"] and r["task_metrics"]["passed"]:
            improvements.append(r["id"])
        if (not z["task_metrics"]["contact"]["non_tool_robot_steps"] and
            r["task_metrics"]["contact"]["non_tool_robot_steps"]):
            new_contact.append(r["id"])
    offline.write_json(out/"summary.json",{"protocol":PROTOCOL,"counts":metrics,"paired_gains":improvements,
                "paired_losses":regressions,"new_non_tool_contacts":new_contact,
                "closed_next_test_signal":bool(improvements) and not any(r["id"] in regressions and r["spec"]["cell"]==["near","normal"] for r in rows)
                                          and not new_contact,"rows":rows})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=("pilot","train","heldout","offline","closed"))
    for k in ("frozen","episodes","checkpoint","output"):
        p.add_argument(k,type=Path)
    p.add_argument("--pilot",type=Path)
    p.add_argument("--train",type=Path)
    p.add_argument("--heldout",type=Path)
    p.add_argument("--fit",type=Path)
    a=p.parse_args()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    old=older(a.frozen,a.episodes,a.checkpoint)
    if a.phase=="pilot":
        collect_phase(a.output,"pilot",old)
        return
    if a.pilot is None:
        p.error("All later stages require a recovered immutable pilot")
    pilot=verify_stage(a.pilot,"pilot",old)
    if not pilot["all_qualified"]:
        raise ValueError("Frozen physical feasibility pilot did not qualify; no training or independent evaluation authorized")
    old.update(pilot["initial_states"].values())
    if a.phase=="train":
        collect_phase(a.output,"train",old)
        return
    if a.train is None:
        p.error("Lock group requires exact verified training set split")
    train=verify_stage(a.train,"train",old)
    if not train["all_qualified"]:
        raise ValueError("Training data did not meet frozen demonstration coverage")
    old.update(train["initial_states"].values())
    if a.phase=="heldout":
        collect_phase(a.output,"heldout",old)
        return
    if a.heldout is None:
        p.error("Offline and closed tests need complete qualified teacher lock group")
    held=verify_stage(a.heldout,"heldout",old)
    if not held["all_qualified"]:
        raise ValueError("Independent evaluation did not meet frozen demonstration coverage")
    if a.phase=="offline":
        train_offline(a.train,a.heldout,a.output,train,held,a.episodes,a.checkpoint)
    elif a.fit is not None:
        closed_evaluate(a.heldout,a.output,a.fit,a.checkpoint)
    else:
        p.error("Closed test requires archived, admitted offline fit")


if __name__=="__main__":
    main()
