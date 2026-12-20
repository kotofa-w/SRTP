"""R7 command-to-object chain: passive legacy triage and fixed-clock fresh pulse study."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np

from . import contact_mirror_study as mirror
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import gap_offset_factorial as r6
from . import push_tasks as tasks
from . import reapproach_assay as r4
from .data import save_trajectory
from .push_metrics import wrap_angle, yaw_of
from .simulation import Simulation

PROTOCOL="srtp-slow-push-command-chain-v1"
PREREG="1aab1e28a7c6ccbbdb3fe92ef505bc6dd3bf94e7e8a256e8d000d9154361a587"
LEGACY="ce74d08ddacc1ce156d4b4862b1a160fbc2dede064fe458ca05f9186a8de76cd"
EARLIER_R6={"r6-pilot.json":"4b93f8cd7cd370f823722b4c1c1de412fb9b644e6fcf7fd6acee163bb4b18e72",
            "r6-heldout.json":"470bf39212312c84912659f57bac43d0706e7fe62f41839824f23d50ab43e903"}
SEEDS={"pilot":((300,-1,.65),(301,1,.65)),
       "heldout":((310,-1,-.70),(311,1,-.70),(312,-1,1.05),(313,1,1.05))}
SPEEDS=(12,28,44)
ARMS=("bc","flow","scripted")
PULSE_START,PULSE_END,END=1500,2500,3400
DT=.001
TICKS=np.rint(np.arange(103)/30./DT).astype(int)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def angle_delta(y,t,start,end):
    v=np.interp((start,end),t,np.unwrap(y))
    return float(np.degrees(v[1]-v[0]))


def interpolation(t, value, bounds):
    a=np.asarray(value)
    if a.ndim==1:
        return np.interp(bounds,t,a)
    return np.stack([np.interp(bounds,t,a[:,j]) for j in range(a.shape[1])],axis=-1)


def integrate(t, cmd, yaw, axes, start, end):
    """Clip left-held actions exactly; use only recorded left endpoint yaw for primary estimate."""
    # Old network values terminate at active release; never hold the terminal sample.
    cmd=np.asarray(cmd)[:len(t)-1]
    n=len(cmd)
    if not n or end > t[n]+1e-8 or end <= start:
        raise ValueError("Window extends beyond known action intervals")
    left,right=np.maximum(t[:n],start),np.minimum(t[1:n+1],end)
    duration=np.maximum(right-left,0.)
    if not np.isclose(duration.sum(),end-start,atol=1e-9,rtol=0):
        raise ValueError("No exact duration coverage")
    def rotate(h):
        c,s=np.cos(h),np.sin(h)
        xy=np.column_stack([c*cmd[:,0]-s*cmd[:,1],s*cmd[:,0]+c*cmd[:,1]])
        return (duration @ xy) @ axes.T * 1000.
    midpoint=np.clip((left+right)*.5,t[:n],t[1:n+1])
    h=np.interp(midpoint,t,np.unwrap(yaw))
    fixed=rotate(yaw[:n])
    return {
        "world_axis_distance_mm":fixed.tolist(),
        "yaw_interpolation_difference_mm":(rotate(h)-fixed).tolist(),
        "mean_body_vx_vy_mm_s_yaw_deg_s":((duration @ cmd)/(end-start)*[1000.,1000.,1.]).tolist(),
        "integrated_body_yaw_deg":float(duration @ cmd[:,2]),
    }


def first_stable(contact,end_ms):
    runs=r6.runs(contact[:end_ms])
    onset=None if not len(runs) else int(runs[0,0]+1)
    confirm=next((int(a+50) for a,b in runs if b-a>=50),None)
    return onset,confirm


def advanced_time(t, projected, sent_projected):
    """First 100 ms confirmed at ≥5mm/s; measured speed is previous 200ms."""
    i=np.searchsorted(t,t-.200+1e-9,side="right")-1
    good=i>=0
    def verify(mask):
        for a,b in r6.runs(mask):
            k=int(np.searchsorted(t,t[a]+.100-1e-9))
            if k<b:
                return float(t[k])
        return None
    rates={}
    for name,v in projected.items():
        derivative=np.zeros(len(t))
        k=np.flatnonzero(good)
        derivative[k]=(v[k]-v[i[k]])/(t[k]-t[i[k]])*1000
        rates[name]=verify(good & (derivative>=5.))
    rates["command"]=verify(sent_projected>=5.)
    return rates


def chain_inputs(q, contact, reference, tcp=None):
    t=q["timestamps"].astype(float)
    s=q["states"]
    axes0=reference[-1]-reference[0]
    axes0/=np.linalg.norm(axes0)
    axes=np.stack([axes0,[-axes0[1],axes0[0]]])
    return {"t":t,"s":s,"positions":{
                "base":s[:,6:8],"plate":(tcp if tcp is not None else q["tcp_world"])[:,:2,3],
                "cube":s[:,9:11]},
            "tcp_yaw":np.arctan2((tcp if tcp is not None else q["tcp_world"])[:,1,0],
                                 (tcp if tcp is not None else q["tcp_world"])[:,0,0]),
            "cube_yaw":yaw_of(q["object_quat"]),"applied":q["actions"],
            "contact":contact,"axes":axes}


def window(inputs,start,end,raw=None,proposal=None):
    t,s,axes=(inputs[k] for k in ("t","s","axes"))
    if not (t[0]-1e-7<=start<end<=t[-1]+1e-7):
        raise ValueError("Window outside recorded episode")
    t0,t1=np.rint([start*1000,end*1000]).astype(int)
    touch=inputs["contact"]
    if t1>len(touch) or t0==t1:
        raise ValueError("Contact timestamps out of bounds")
    cmd=integrate(t,inputs["applied"][:,6:],s[:,8],axes,start,end)
    distances={k:(np.diff(interpolation(t,v,(start,end)),axis=0)[0] @ axes.T * 1000.).tolist()
               for k,v in inputs["positions"].items()}
    distances["command"]=cmd["world_axis_distance_mm"]
    differences={name:(np.asarray(distances[a])-distances[b]).tolist()
                 for name,a,b in (("cmd_minus_base","command","base"),("base_minus_plate","base","plate"),
                                  ("plate_minus_cube","plate","cube"))}
    d=np.array(list(differences.values()))
    if not np.allclose(d.sum(axis=0),np.asarray(distances["command"])-distances["cube"],atol=1e-9,rtol=0):
        raise ValueError("Motion-budget chain failed")
    arm_ix=(t>=start-1e-9)&(t<=end+1e-9)
    arm=np.r_[interpolation(t,s[:,:6],(start,end)),s[arm_ix,:6]]
    arm_sent=np.ptp(inputs["applied"][:-1,:6][(t[:-1]<end)&(t[1:]>start)],axis=0)
    board,cube=distances["plate"][0]/(end-start),distances["cube"][0]/(end-start)
    fraction=float(touch[t0:t1].mean())
    changed_by_limiter, changed_by_apply = None, None
    if raw is not None and proposal is not None:
        n=len(raw)
        if proposal.shape!=raw.shape or n>=len(t):
            raise ValueError("Policy trace does not align to active intervals")
        dwell=np.maximum(0.,np.minimum(t[1:n+1],end)-np.maximum(t[:n],start))
        changed_by_limiter=float(dwell @ (np.abs(raw-proposal)>1e-8).any(axis=1)/(end-start))
        changed_by_apply=float(dwell @ (np.abs(proposal-inputs["applied"][:n,6:])>1e-8).any(axis=1)/(end-start))
    return {"start_s":start,"end_s":end,"contact_sample_bounds_ms":[int(t0),int(t1)],
            "contact_fraction":fraction,"applied":cmd,
            "fraction_time_limiter_changes_proposal":changed_by_limiter,
            "fraction_time_sim_changes_proposal":changed_by_apply,
            "policy_raw":None if raw is None else integrate(t,raw,s[:,8],axes,start,end),
            "policy_proposal":None if proposal is None else integrate(t,proposal,s[:,8],axes,start,end),
            "distances_front_side_mm":distances,"difference_front_side_mm":differences,
            "effective_front_mm_s":{k:d[0]/(end-start) for k,d in distances.items()},
            "cmd_to_base":r6.ratio(distances["base"][0],distances["command"][0]),
            "base_to_plate":r6.ratio(distances["plate"][0],distances["base"][0]),
            "plate_to_cube":r6.ratio(distances["cube"][0],distances["plate"][0]),
            "base_yaw_deg":angle_delta(s[:,8],t,start,end),"plate_yaw_deg":angle_delta(inputs["tcp_yaw"],t,start,end),
            "cube_yaw_deg":angle_delta(inputs["cube_yaw"],t,start,end),
            "measured_arm_range_deg":np.ptp(arm,axis=0).tolist(),"sent_arm_range_deg":arm_sent.tolist(),
            "slow_with_contact":bool(fraction>=.80 and 0<=cube<15.),
            "low_plate_transfer":bool(fraction>=.80 and board>=5. and cube<5. and cube/board < .40)}


def check_old(frozen):
    p=frozen/"legacy/SOURCE.json"
    if offline.digest(p)!=LEGACY:
        raise ValueError("Old scope manifest changed")
    source=read_json(p)
    for name,digest in source["members_sha256"].items():
        if offline.digest(p.parent/name)!=digest:
            raise ValueError("Old case member differs")
    return p.parent


def legacy_report(frozen):
    root=check_old(frozen)
    data,policy,stop,stable,reports={}, {},{}, {},{}
    init=set()
    refs=[]
    for arm in ARMS:
        case=root/f"t2-seed-170-{arm}"
        r=read_json(case/"report.json")
        tasks.recheck_case(case)
        with np.load(case/"telemetry.npz",allow_pickle=False) as q:
            reference=q["reference_xy"]
            refs.append(np.c_[reference,q["reference_yaw"]])
            hold=q["tool_contact"]
            data[arm]=chain_inputs(q,hold,reference)
            init.add(closed.initial_identity(q["qpos"][0],q["qvel"][0]))
        stop[arm]=r["active_steps"]*.001
        stable[arm]=first_stable(hold,r["active_steps"])
        reports[arm]=r
        if arm!="scripted":
            with np.load(case/"policy-trace.npz",allow_pickle=False) as tr:
                policy[arm]=(tr["raw_actions"],tr["sent_actions"])
                n=len(tr["timestamps"])
                if not np.array_equal(data[arm]["applied"][:n,6:],tr["sent_actions"]):
                    if not np.allclose(data[arm]["applied"][:n,6:],tr["sent_actions"],atol=1e-12,rtol=0):
                        raise ValueError("Proposal no longer matches unassisted applied command")
        else:
            policy[arm]=(None,None)
    if len(init)!=1 or any(not np.array_equal(refs[0],a) for a in refs[1:]):
        raise ValueError("Historical comparison does not share the full initial state and route")
    shared_end=min(stop.values())
    s=[k[1] for k in stable.values()]
    shared_start=max(s)/1000. if all(v is not None for v in s) else None
    out={}
    for arm,i in data.items():
        t=i["t"]
        axis=i["axes"][0]
        ref=refs[0][:,:2]
        progress=(i["positions"]["cube"]-ref[0]) @ axis
        threshold=.25*np.linalg.norm(ref[-1]-ref[0])
        hit=np.flatnonzero((progress>=threshold)&(t+1e-9<stop[arm]))
        event=float(t[hit[0]]) if len(hit) else None
        range_map={"own_active_final_1s":(stop[arm]-1.,stop[arm]),
                   "common_absolute_final_1s":(shared_end-1.,shared_end),
                   "after_all_first_sustained_contact_1s":None if shared_start is None else (shared_start,shared_start+1.),
                   "after_25pct_progress_1s":None if event is None else (event,event+1.),
                   "full_active":(0.,stop[arm])}
        if stable[arm][1] is not None:
            r=stable[arm][1]/1000.
            range_map["own_after_first_sustained_1s"]=(r,r+1.)
        windows={}
        for name,w in range_map.items():
            if w is None or w[1] > stop[arm]+1e-8:
                windows[name]={"status":"right_censored"}
            else:
                windows[name]={"status":"measured",**window(i,*w,*policy[arm])}
        n=int(np.searchsorted(t,stop[arm]-1e-8,side="left"))
        yaw=i["s"][:n,8]
        a=i["applied"][:n,6:]
        c,b=np.cos(yaw),np.sin(yaw)
        projection=np.column_stack([c*a[:,0]-b*a[:,1],b*a[:,0]+c*a[:,1]]) @ axis *1000
        times=advanced_time(t[:n],{name:v[:n] @ axis for name,v in i["positions"].items()},projection)
        out[arm]={"active_end_s":stop[arm],"first_tool_touch_ms":stable[arm][0],
                  "first_sustained_tool_contact_ms":stable[arm][1],
                  "first_25pct_progress_control_s":event,"first_forward_motion_confirmed_s":times,
                  "task_metrics_reference":reports[arm]["metrics"],"windows":windows}
    return {"protocol":PROTOCOL,"prereg_sha256":PREREG,"scope":"previously existing pure trajectories, no intervention",
            "same_initial_sha256":next(iter(init)),"cases":out}


def desired(step,speed):
    return .028 if step<PULSE_START else speed/1000 if step<PULSE_END else 0.


def shot_schedule(speed):
    prev=np.zeros(3)
    out=[]
    for tick in TICKS[:-1]:
        prev=closed.bounded_command([desired(tick,speed),0.,0.],prev)
        out.append(prev)
    return np.asarray(out)


def full_physics(sim):
    spec=mujoco.mjtState.mjSTATE_INTEGRATION
    x=np.empty(mujoco.mj_stateSize(sim.model,spec))
    mujoco.mj_getState(sim.model,sim.data,x,spec)
    return x


def execute(path,seed,side,yaw,speed):
    path.mkdir(exist_ok=False)
    sim=Simulation(path/"model",tool="plate")
    pose_validation=r6.prepared(sim,.0035,.004*side,yaw)
    state=sim.data
    rows,qpos,qvel,tcp,contacts,offsite=[],[],[],[],[],[]
    active=np.r_[sim.tool.pose,0.,0.,0.]
    seen=set()
    origin=float(state.time)
    end_ids={sim.model.body(name).id for name in sim.tool.contact_bodies}
    branch=None
    for (step,end),speed_cmd in zip(zip(TICKS[:-1],TICKS[1:],strict=True),shot_schedule(speed),strict=True):
        if step==PULSE_START:
            branch=full_physics(sim)
        active=sim.send_action(np.r_[sim.tool.pose,speed_cmd])
        rows.append((tasks._snapshot(sim,origin),active.copy()))
        qpos.append(state.qpos.copy()); qvel.append(state.qvel.copy()); tcp.append(sim.tcp_pose(data=state))
        for _ in range(int(end-step)):
            sim.step(DT)
            contact, foreign, _=tasks._contact_sample(sim,end_ids)
            contacts.append(contact); offsite.append(bool(foreign)); seen.update(foreign)
    rows.append((tasks._snapshot(sim,origin),active.copy()))
    qpos.append(state.qpos.copy()); qvel.append(state.qvel.copy()); tcp.append(sim.tcp_pose(data=state))
    if branch is None or np.any(state.xfrc_applied) or np.any(state.qfrc_applied):
        raise ValueError("Prepared-state or force condition failed")
    reference=np.r_[np.zeros((1,2)),pose_validation["pulse_axes"][:1]]
    np.savez_compressed(path/"telemetry.npz",timestamps=[s["timestamp"] for s,_ in rows],
                        qpos=qpos,qvel=qvel,tcp_world=tcp,actions=[a for _,a in rows],
                        states=[s["state"] for s,_ in rows],object_quat=[s["object_quat"] for s,_ in rows],
                        tool_contact=np.array(contacts,dtype=bool),foreign_contact=np.array(offsite,dtype=bool),
                        branch_state=branch,reference_xy=reference,**pose_validation)
    meta={"scene":"push","tool":sim.tool.to_dict(),"protocol":PROTOCOL,"seed":seed,"side":side,
          "yaw_offset_deg":yaw,"demand_mm_s":speed,"dt_s":DT,"physics_model_sha256":r6.model_identity(sim.model),
          "foreign_robot_bodies":sorted(sim.model.body(i).name for i in seen)}
    save_trajectory(path/"trajectory.npz",rows,source=PROTOCOL,metadata=meta)
    meta["assets_sha256"]={f:offline.digest(path/f) for f in ("telemetry.npz","trajectory.npz","trajectory.json")}
    offline.write_json(path/"report.json",meta)
    return read_new(path)


def read_new(path):
    report=read_json(path/"report.json")
    expected=("telemetry.npz","trajectory.npz","trajectory.json")
    if set(report["assets_sha256"]) != set(expected) or any(
            offline.digest(path/k)!=report["assets_sha256"][k] for k in expected):
        raise ValueError("Persistent evidence bytes differ")
    speed=report["demand_mm_s"]
    with np.load(path/"telemetry.npz",allow_pickle=False) as q:
        geom=r6.projected_metrics(q["tcp_initial"],q["plate_vertices0"],q["cube_center0"],q["cube_vertices0"])
        if (report["protocol"]!=PROTOCOL or report["dt_s"]!=DT or report["tool"]["name"]!="plate"
            or not np.array_equal(np.rint(q["timestamps"]*1000).astype(int),TICKS)
            or not np.array_equal(q["actions"][:-1,6:],shot_schedule(speed))
            or abs(geom["actual_gap_mm"]-3.5)>.05
            or abs(geom["actual_y_mm"]-4.*report["side"])>.05 or len(q["tool_contact"])!=END):
            raise ValueError("Fresh experiment is not the frozen dose or geometry")
        i=chain_inputs(q,q["tool_contact"],q["reference_xy"])
        initial=closed.initial_identity(q["qpos"][0],q["qvel"][0])
        touch,confirm=first_stable(q["tool_contact"],PULSE_START)
        return {"id":path.name,"seed":report["seed"],"speed_mm_s":speed,"model_sha256":report["physics_model_sha256"],
                "yaw_offset_deg":report["yaw_offset_deg"],"side":report["side"],"initial_sha256":initial,
                "branch_integration_sha256":hashlib.sha256(q["branch_state"].astype("<f8").tobytes()).hexdigest(),
                "geometry":geom,"confirm_pre_ms":confirm,"first_touch_pre_ms":touch,
                "last_pre_300ms_touch_fraction":float(q["tool_contact"][1200:1500].mean()),
                "foreign_contact_steps":int(q["foreign_contact"].sum()),
                "pulse":window(i,1.5,2.5)}


def verify_matched(root,rows,phase,blocked):
    index={(r["seed"],r["speed_mm_s"]):r for r in rows}
    expected={(seed,x) for seed,_,_ in SEEDS[phase] for x in SPEEDS}
    if len(rows)!=len(expected) or set(index)!=expected or len({r["model_sha256"] for r in rows})!=1:
        raise ValueError("Incomplete same-model paired dose matrix")
    initial=set()
    began=int(np.searchsorted(TICKS,PULSE_START))
    for seed,side,yaw in SEEDS[phase]:
        group=[index[seed,x] for x in SPEEDS]
        init=group[0]["initial_sha256"]
        if (any(r["initial_sha256"]!=init or r["side"]!=side or r["yaw_offset_deg"]!=yaw or
                r["branch_integration_sha256"]!=group[0]["branch_integration_sha256"] for r in group)
            or init in initial or init in blocked):
            raise ValueError("Block identity, physical prefix or seed separation broken")
        initial.add(init)
        for other in group[1:]:
            with np.load(root/group[0]["id"]/"telemetry.npz",allow_pickle=False) as a,np.load(
                    root/other["id"]/"telemetry.npz",allow_pickle=False) as b:
                if (any(not np.array_equal(a[k][:began+1],b[k][:began+1])
                        for k in ("qpos","qvel","tcp_world","timestamps","object_quat","states"))
                    or not np.array_equal(a["actions"][:began],b["actions"][:began])
                    or not np.array_equal(a["tool_contact"][:PULSE_START],b["tool_contact"][:PULSE_START])
                    or not np.array_equal(a["branch_state"],b["branch_state"])):
                    raise ValueError("Common integration prefix is not bytewise matched")
    return sorted(initial)


def dose_summary(rows):
    g={(r["seed"],r["speed_mm_s"]):r for r in rows}
    seeds=sorted({r["seed"] for r in rows})
    pairs={}
    for lo,hi in zip(SPEEDS[:-1],SPEEDS[1:],strict=True):
        out={}
        for seed in seeds:
            a,b=(g[(seed,j)]["pulse"]["distances_front_side_mm"] for j in (lo,hi))
            out[str(seed)]={k:(np.array(b[k])-a[k]).tolist() for k in a}
        pairs[f"{lo}_to_{hi}"]={"per_block":out,"medians":{k:np.median([r[k] for r in out.values()],axis=0).tolist()
            for k in ("command","base","plate","cube")},
            "increased_cube":sum(r["cube"][0]>0 for r in out.values()),
            "increased_actual_dose":sum(r["command"][0]>0 for r in out.values())}
    healthy=all(r["pulse"]["contact_fraction"]>=.80 and r["foreign_contact_steps"]==0 for r in rows)
    return {"pairs":pairs,"all_contacts_retained_without_non_tool_collision":healthy,
            "engineering_dose_signal_in_locked":len(seeds)==4 and healthy and all(
                x["increased_cube"]>=3 and x["increased_actual_dose"]==4 for x in pairs.values())}


def identities(frozen,episodes,checkpoint):
    if offline.digest(frozen/"SRTP_R7_PREREG.md")!=PREREG:
        raise ValueError("R7 preregistration differs")
    _,demo=closed.input_check(episodes,checkpoint)
    blocked=set(demo) | mirror.verified_prior(frozen)
    for name,sha in {**r4.R3,**r6.R5,"r4-pilot.json":r6.R4_SHA,**EARLIER_R6}.items():
        p=frozen/name
        if offline.digest(p)!=sha:
            raise ValueError("Earlier identity manifest differs")
        idx=read_json(p)
        if name in EARLIER_R6:
            blocked.update(r["initial"] for r in idx["rows"])
        else:
            h=idx["initial_states"]
            blocked.update(h.values() if isinstance(h,dict) else h)
    if len(blocked)!=66:
        raise ValueError("Historical physical starts incomplete")
    return blocked


def source():
    return offline.digest(Path(__file__))


def summary(root,rows,phase,blocked,pilot_sha):
    return {"protocol":PROTOCOL,"phase":phase,"prereg_sha256":PREREG,"source_sha256":source(),
            "pilot_summary_sha256":pilot_sha,"physical_initials":verify_matched(root,rows,phase,blocked),
            "accepted_preparations":all(r["confirm_pre_ms"] is not None and r["last_pre_300ms_touch_fraction"]>=.80
                                        and r["foreign_contact_steps"]==0 for r in rows),
            "rows":rows,"effects":dose_summary(rows)}


def restore(root,phase,blocked,pilot_sha=None):
    old=read_json(root/"summary.json")
    rows=[read_new(root/r["id"]) for r in old["rows"]]
    if summary(root,rows,phase,blocked,pilot_sha)!=old:
        raise ValueError("Fresh evidence recomputation mismatch")
    return old


def run(phase,frozen,episodes,checkpoint,out,pilot=None):
    if (phase=="heldout") != (pilot is not None):
        raise ValueError("Fresh locked study requires frozen pilot")
    blocked=identities(frozen,episodes,checkpoint)
    pilot_sha=None
    if pilot is not None:
        p=restore(pilot,"pilot",blocked)
        if not p["accepted_preparations"]:
            raise ValueError("Pilot did not sustain preparation for both sides; do not open lock")
        blocked.update(p["physical_initials"])
        pilot_sha=offline.digest(pilot/"summary.json")
    out.mkdir(exist_ok=False)
    rows=[]
    for seed,side,yaw in SEEDS[phase]:
        for speed in SPEEDS:
            r=execute(out/f"b{seed}-v{speed}",seed,side,yaw,speed)
            rows.append(r)
            print(r["id"],r["last_pre_300ms_touch_fraction"],r["pulse"]["contact_fraction"],
                  r["pulse"]["effective_front_mm_s"],flush=True)
    offline.write_json(out/"summary.json",summary(out,rows,phase,blocked,pilot_sha))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=("legacy",*SEEDS))
    p.add_argument("frozen",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--episodes",type=Path)
    p.add_argument("--checkpoint",type=Path)
    p.add_argument("--pilot",type=Path)
    a=p.parse_args()
    if offline.digest(a.frozen/"SRTP_R7_PREREG.md")!=PREREG:
        raise ValueError("Mismatched preregistered experiment")
    if a.phase=="legacy":
        offline.write_json(a.output,legacy_report(a.frozen))
    elif a.episodes is not None and a.checkpoint is not None:
        run(a.phase,a.frozen,a.episodes,a.checkpoint,a.output,a.pilot)
    else:
        p.error("Physical re-runs require pinned episodes and checkpoint (historic identity filter)")


if __name__=="__main__":
    main()
