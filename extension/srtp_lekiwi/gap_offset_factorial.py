"""Opt-in R6 rigid-plate geometry factorial; never changes the default controller."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path

import mujoco
import numpy as np

from . import contact_mirror_study as mirror
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import push_tasks as tasks
from . import reapproach_assay as r4
from .data import save_trajectory
from .pushing import object_contacts, prepare_push_scene
from .push_metrics import wrap_angle, yaw_of
from .simulation import Simulation

PROTOCOL = "srtp-gap-offset-rigid-pulse-factorial-v1"
PREREG = "4a8e42dbc13eca29cb74909fc5c2b2a12a8e37dddcde38aedba15e0f33e553e9"
SEEDS = {"pilot": ((280,-1,.55),(281,1,.55)),
         "heldout": ((290,-1,-.85),(291,1,-.85),(292,-1,1.35),(293,1,1.35))}
LEVELS_GAP = {"near": .003, "far": .012}
LEVELS_Y = {"center": .003, "offset": .030}
R4_SHA = "3876970caf0a31a268d194a83a62f2cada663d89389c87a5bc1d5c7790d0d945"
R5 = {"r5-development.json":"8696cabe52147f2203ffad16ad8a55b35e99d4d71d7b261c7db892cf6f95853e",
      "r5-heldout.json":"e750a4adbd6a788800d959b3bfa104c63028f4ca29e1155761e697af9384e61b"}
ACTIVE, END, POST = 3600, 4500, 500
DT = .001
TICKS = np.rint(np.arange(136)/30./DT).astype(int)
CORNERS = np.asarray(list(itertools.product((-1.,1.),repeat=3)))


def vertices(center,rotation,half):
    return np.asarray(center) + (CORNERS*np.asarray(half)) @ np.asarray(rotation).T


def projected_metrics(plane, plate_corners, object_center, cube_corners):
    origin = plane[:3,3]
    basis = plane[:3,:3]
    a = (plate_corners-origin) @ basis
    b = (cube_corners-origin) @ basis
    overlap = np.maximum(0.,np.minimum(a.max(axis=0), b.max(axis=0))-np.maximum(a.min(axis=0),b.min(axis=0)))
    return {"actual_gap_mm":float((b[:,0].min()-a[:,0].max())*1000),
            "actual_y_mm":float((object_center-origin) @ basis[:,1]*1000),
            "lateral_overlap_mm":float(overlap[1]*1000), "vertical_overlap_mm":float(overlap[2]*1000),
            "actual_plate_lateral_width_mm":float(np.ptp(a[:,1])*1000)}


def center_for(plane, plate_corners, cube_rot, cube_half, z, gap, side):
    origin = plane[:3,3]
    normal, lateral = plane[:3,0],plane[:3,1]
    support = np.max(vertices(np.zeros(3),cube_rot,cube_half) @ normal)
    return np.r_[np.linalg.solve(
        np.stack([normal[:2],lateral[:2]]),
        [np.max(plate_corners @ normal)+support+gap-z*normal[2], origin @ lateral+side-z*lateral[2]]), z]


def prepared(sim, gap, side, yaw_offset):
    prepare_push_scene(sim)
    model,data=sim.model,sim.data
    tool, obj = sim.tool_geom, sim.object_geom
    if (model.geom_type[[tool,obj]] != int(mujoco.mjtGeom.mjGEOM_BOX)).any():
        raise ValueError("Expected box plate and box cube")
    plate = sim.tcp_pose()
    plate_v = vertices(data.geom_xpos[tool],data.geom_xmat[tool].reshape(3,3),model.geom_size[tool])
    yaw = float(np.arctan2(plate[1,0],plate[0,0])+np.radians(yaw_offset))
    c,s=np.cos(yaw),np.sin(yaw)
    cube_r=np.array([[c,-s,0.],[s,c,0.],[0.,0.,1.]])
    z=sim.object_start_z
    qpos_idx=int(model.jnt_qposadr[model.body_jntadr[sim.object]])
    data.qpos[qpos_idx:qpos_idx+3] = center_for(plate,plate_v,cube_r,model.geom_size[obj],z,gap,side)
    data.qpos[qpos_idx+3:qpos_idx+7] = [np.cos(yaw/2),0.,0.,np.sin(yaw/2)]
    mujoco.mj_forward(model,data)
    cube_v = vertices(data.geom_xpos[obj],data.geom_xmat[obj].reshape(3,3),model.geom_size[obj])
    actual = projected_metrics(plate,plate_v,data.geom_xpos[obj],cube_v)
    unexpected = sorted({name for idx,name in object_contacts(sim) if model.geom_bodyid[idx] != 0})
    if (abs(actual["actual_gap_mm"]-gap*1000)>.05 or abs(actual["actual_y_mm"]-side*1000)>.05
         or abs(actual["actual_plate_lateral_width_mm"]-90.)>.05 or min(actual["lateral_overlap_mm"],
            actual["vertical_overlap_mm"]) <= 0 or unexpected):
        raise ValueError(f"Misplaced geometry: {actual}, initial robot contacts={unexpected}")
    forward=plate[:2,0]/np.linalg.norm(plate[:2,0])
    lateral=np.r_[-forward[1],forward[0]]
    return {"tcp_initial":plate,"plate_vertices0":plate_v,"cube_vertices0":cube_v,
            "cube_center0":data.geom_xpos[obj].copy(),"pulse_axes":np.stack([forward,lateral]),
            "object_qpos_index":np.array(qpos_idx)}


def commands(ticks=TICKS):
    previous=np.zeros(3)
    for step in ticks[:-1]:
        previous=closed.bounded_command([.028 if step<ACTIVE else 0.,0.,0.],previous)
        yield previous


def ratio(numerator,denominator):
    return float(numerator/denominator) if denominator>=1. else None


def runs(mask):
    return np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape(-1,2)


def outcome(z, side_sign):
    pose,axes = z["pose_mm"],z["pulse_axes"]
    base,plate,cube = [pose[:,i:i+2] @ axes.T for i in (0,3,6)]
    yaw=yaw_of(pose[:,9:13])
    tool,foreign,ground = (z[k] for k in ("tool_contact","foreign_contact","ground_contact"))
    a=tool[:ACTIVE]
    touch=runs(a)
    stable=[(int(i),int(j)) for i,j in touch if j-i>=50]
    confirmed=stable[0][0]+50 if stable else None
    dbase,dplate,dcube=(v[ACTIVE]-v[0] for v in (base,plate,cube))
    dose=float(np.dot(z["sent_commands"][:,6], np.minimum(TICKS[1:], ACTIVE)-np.minimum(TICKS[:-1], ACTIVE)))
    # m/s multiplied by ms gives mm.
    full={
        "sent_impulse_distance_mm":dose,
        "base_dx_mm":float(dbase[0]), "base_dy_mm":float(dbase[1]),
        "tcp_dx_mm":float(dplate[0]), "tcp_dy_mm":float(dplate[1]),
        "cube_dx_mm":float(dcube[0]), "cube_dy_mm":float(dcube[1]),
        "cube_dy_signed_to_offset_mm":float(dcube[1]*side_sign),
        "cube_yaw_deg":float(np.degrees(wrap_angle(yaw[ACTIVE]-yaw[0]))),
        "cube_yaw_signed_to_offset_deg":float(np.degrees(wrap_angle(yaw[ACTIVE]-yaw[0]))*side_sign),
        "cmd_to_base":ratio(dbase[0],dose),"base_to_tcp":ratio(dplate[0],dbase[0]),
        "base_to_cube":ratio(dcube[0],dbase[0]),"tcp_to_cube":ratio(dcube[0],dplate[0]),
        "first_tool_touch_ms":int(touch[0,0]+1) if len(touch) else None,
        "first_sustained_contact_confirmed_ms":confirmed,
        "first_sustained_contact_censored":confirmed is None,
        "n_subsequent_sustained_contacts":max(len(stable)-1,0),
        "contact_fraction":float(a.mean()),
        "longest_loss_after_confirmation_ms":None if confirmed is None else max(
            (int(j-i) for i,j in runs(~a[confirmed:])),default=0),
        "foreign_steps_full":int(foreign.sum()), "ground_steps_full":int(ground.sum()),
        "tail_cube_speed_mm_s":float(np.linalg.norm(cube[END]-cube[END-200])/.2),
        "centroid_lateral_abs_p95_mm":float(np.quantile(
            np.abs(z["contact_centroid_m"][:ACTIVE][a])*1000,.95)) if a.any() else None,
    }
    post=None
    if confirmed is None:
        category="no_sustained_touch"
    elif confirmed+POST > ACTIVE:
        category="late_contact_right_censored"
    else:
        p,e=confirmed,confirmed+POST
        bd,td,fd=(v[e]-v[p] for v in (base,plate,cube))
        coverage=float(a[p:e].mean())
        transfer=ratio(fd[0],td[0])
        category=("premise_not_met" if coverage<.8 or td[0]<2.5 else
                  "low_advance_with_contact" if fd[0]<2.5 and transfer<.40 else "not_low_advance")
        post={"from_ms":p,"to_ms":e,"base_dx_mm":float(bd[0]),"tcp_dx_mm":float(td[0]),
              "cube_dx_mm":float(fd[0]),"cube_dy_mm":float(fd[1]),
              "cube_dy_signed_to_offset_mm":float(fd[1]*side_sign),
              "cube_yaw_deg":float(np.degrees(wrap_angle(yaw[e]-yaw[p]))),
              "cube_yaw_signed_to_offset_deg":float(np.degrees(wrap_angle(yaw[e]-yaw[p]))*side_sign),
              "base_to_cube":ratio(fd[0],bd[0]),"tcp_to_cube":transfer,
              "contact_fraction":coverage}
    return {"fixed_pulse":full,"post_0p5s":post,"advance_class":category}


def model_identity(model):
    fields=("geom_type","geom_pos","geom_quat","geom_size","geom_friction","body_mass","body_inertia",
            "jnt_range","actuator_ctrlrange","qpos0")
    h=hashlib.sha256()
    for field in fields:
        h.update(np.asarray(getattr(model,field),dtype="<f8").tobytes())
    return h.hexdigest()


def capture(sim):
    q = sim.data
    return np.r_[q.xpos[sim.base]*1000,sim.tcp_pose(data=q)[:3,3]*1000,q.xpos[sim.object]*1000,q.xquat[sim.object]]


def execute(path, block, sign, yaw, gap_level, offset_level):
    path.mkdir(exist_ok=False)
    sim=Simulation(path/"model",tool="plate")
    if sim.model.opt.timestep != DT:
        raise ValueError("Unexpected underlying simulation timestep")
    params=prepared(sim,LEVELS_GAP[gap_level],sign*LEVELS_Y[offset_level],yaw)
    model_hash=model_identity(sim.model)
    d=sim.data
    end_ids={sim.model.body(name).id for name in sim.tool.contact_bodies}
    origin=float(d.time)
    rows,qpos,qvel=[],[],[]
    step_pose=[capture(sim)]
    contacts,foreign,ground,centroid=[],[],[],[]
    applied=[]
    actual=np.r_[sim.tool.pose,0.,0.,0.]
    for (start,stop),demand in zip(zip(TICKS[:-1],TICKS[1:],strict=True),commands(),strict=True):
        actual=sim.send_action(np.r_[sim.tool.pose,demand])
        rows.append((tasks._snapshot(sim,origin),actual.copy()))
        qpos.append(d.qpos.copy())
        qvel.append(d.qvel.copy())
        applied.append(actual.copy())
        for _ in range(int(stop-start)):
            sim.step(DT)
            hit,off,shift=tasks._contact_sample(sim,end_ids)
            grounded=any(sim.model.geom_bodyid[g] == 0 for g,_ in object_contacts(sim))
            contacts.append(hit)
            foreign.append(bool(off))
            ground.append(grounded)
            centroid.append(shift)
            step_pose.append(capture(sim))
    rows.append((tasks._snapshot(sim,origin),actual.copy()))
    qpos.append(d.qpos.copy())
    qvel.append(d.qvel.copy())
    if np.any(d.qfrc_applied) or np.any(d.xfrc_applied):
        raise ValueError("External force unexpectedly present")
    np.savez_compressed(path/"telemetry.npz", timestamps=[s["timestamp"] for s,_ in rows],
                        qpos=qpos,qvel=qvel,actions=np.array([a for _,a in rows]),
                        states=np.array([s["state"] for s,_ in rows]),
                        object_quat=np.array([s["object_quat"] for s,_ in rows]))
    np.savez_compressed(path/"pulse.npz",**params,pose_mm=np.asarray(step_pose),
                        tool_contact=np.asarray(contacts,dtype=bool),foreign_contact=np.asarray(foreign,dtype=bool),
                        ground_contact=np.asarray(ground,dtype=bool),contact_centroid_m=np.asarray(centroid),
                        sent_commands=np.asarray(applied))
    meta={"protocol":PROTOCOL,"scene":"push","tool":sim.tool.to_dict(),"block":block,
          "side_sign":sign,"yaw_offset_deg":yaw,"gap_level":gap_level,"offset_level":offset_level,
          "physics_dt_s":DT,"model_sha256":model_hash,"initial_value_changes_after_t0":0,
          "external_forces_applied":False}
    save_trajectory(path/"trajectory.npz",rows,source="fixed-clock-factorial-physical-assay",metadata=meta)
    hashes={k:offline.digest(path/k) for k in ("telemetry.npz","pulse.npz","trajectory.npz","trajectory.json")}
    meta.update({"assets_sha256":hashes})
    offline.write_json(path/"report.json",meta)
    return read_case(path)


def read_json(p):
    return json.loads(p.read_text(encoding="utf-8"))


def read_case(path):
    r=read_json(path/"report.json")
    block,sign,gap,side=(r[k] for k in ("block","side_sign","gap_level","offset_level"))
    required={"pulse.npz","telemetry.npz","trajectory.npz","trajectory.json"}
    if set(r["assets_sha256"]) != required or any(offline.digest(path/f)!=h for f,h in r["assets_sha256"].items()):
        raise ValueError("Episode bytes differ from registered artifacts")
    with np.load(path/"pulse.npz",allow_pickle=False) as z, np.load(path/"telemetry.npz",allow_pickle=False) as q:
        geometry=projected_metrics(z["tcp_initial"],z["plate_vertices0"],z["cube_center0"],z["cube_vertices0"])
        used=q["actions"]
        idx=int(z["object_qpos_index"])
        if (r["protocol"]!= PROTOCOL or r["tool"]["name"]!="plate" or r["physics_dt_s"]!=.001
            or r["initial_value_changes_after_t0"]!=0 or r["external_forces_applied"]
            or not np.array_equal(np.rint(q["timestamps"]*1000).astype(int),TICKS)
            or not np.array_equal(used[:-1],z["sent_commands"])
            or not np.array_equal(used[:-1,6:],np.asarray(list(commands())))
            or not np.array_equal(z["pose_mm"][TICKS,9:13],q["object_quat"])
            or z["pose_mm"].shape != (END+1,13) or len(z["tool_contact"]) != END
            or abs(geometry["actual_gap_mm"] - LEVELS_GAP[gap]*1000)>.05
            or abs(geometry["actual_y_mm"] - LEVELS_Y[side]*1000*sign)>.05):
            raise ValueError("Raw pulse/physics/geometry invariants did not restore")
        initial=closed.initial_identity(q["qpos"][0],q["qvel"][0])
        frozen_rest=closed.initial_identity(np.delete(q["qpos"][0],[idx,idx+1]),q["qvel"][0])
        metrics=outcome(z,sign)
        return {"id":path.name,"block":block,"side_sign":sign,"yaw_offset_deg":r["yaw_offset_deg"],
                "gap_level":gap,"offset_level":side,"initial":initial,"unchanged_except_xy_sha256":frozen_rest,
                "model_sha256":r["model_sha256"],"geometry":geometry,**metrics}


def verify_phase(rows,phase,blocked):
    m={(r["block"],r["gap_level"],r["offset_level"]):r for r in rows}
    expected={(bid,g,o) for bid,_,_ in SEEDS[phase] for g in LEVELS_GAP for o in LEVELS_Y}
    if len(rows)!=len(expected) or set(m)!=expected:
        raise ValueError("Incomplete factorial matrix")
    physical={r["initial"] for r in rows}
    if len(physical)!=len(rows) or physical & blocked:
        raise ValueError("Duplicate or previously used physical initial state")
    if len({r["model_sha256"] for r in rows}) != 1:
        raise ValueError("Model parameters vary by cell")
    for bid,sign,yaw in SEEDS[phase]:
        block=[r for r in rows if r["block"]==bid]
        if (len({r["unchanged_except_xy_sha256"] for r in block})!=1
            or any(r["side_sign"]!=sign or r["yaw_offset_deg"]!=yaw for r in block)):
            raise ValueError("More than the two initial geometry coordinates changed")
    return physical


def contrasts(v):
    nc,no,fc,fo = [v[k] for k in ("near-center","near-offset","far-center","far-offset")]
    sub=lambda a,b: None if a is None or b is None else float(a-b)
    out={"gap_at_center":sub(fc,nc),"gap_at_offset":sub(fo,no),
         "offset_at_near":sub(no,nc),"offset_at_far":sub(fo,fc)}
    out["interaction"]=sub(out["gap_at_offset"],out["gap_at_center"])
    return out


def summarize(rows):
    keys={"fixed_pulse":("base_dx_mm","tcp_dx_mm","cube_dx_mm","cube_dy_signed_to_offset_mm",
                         "cube_yaw_signed_to_offset_deg","first_sustained_contact_confirmed_ms"),
          "post_0p5s":("base_dx_mm","tcp_dx_mm","cube_dx_mm","cube_dy_signed_to_offset_mm",
                       "cube_yaw_signed_to_offset_deg","tcp_to_cube")}
    blocks=sorted({r["block"] for r in rows})
    effects={}
    for window,fields in keys.items():
        for f in fields:
            per={}
            for bid in blocks:
                vals={r["gap_level"]+"-"+r["offset_level"]:(r[window] or {}).get(f)
                      for r in rows if r["block"]==bid}
                per[str(bid)]=contrasts(vals)
            pool={}
            for k in next(iter(per.values())):
                hits=[q[k] for q in per.values() if q[k] is not None]
                pool[k]={"paired_blocks":len(hits),"median":float(np.median(hits)) if hits else None,
                         "min":min(hits,default=None),"max":max(hits,default=None)}
            effects[f"{window}:{f}"]={"blocks":per,"paired_summary":pool}
    return effects


def blocked_states(frozen,episodes,checkpoint):
    if offline.digest(frozen/"SRTP_R6_PREREG.md")!=PREREG:
        raise ValueError("R6 preregistration changed")
    _,old=closed.input_check(episodes,checkpoint)
    prior=set(old) | mirror.verified_prior(frozen)
    for name,h in {**r4.R3,**R5,"r4-pilot.json":R4_SHA}.items():
        p=frozen/name
        if offline.digest(p)!=h:
            raise ValueError("Earlier initial-state manifest differs")
        idx=read_json(p)["initial_states"]
        prior.update(idx.values() if isinstance(idx,dict) else idx)
    if len(prior)!=42:
        raise ValueError("Historical physical identity set incomplete")
    return prior


def sources():
    d=Path(__file__).resolve().parent
    return {**closed.source_fingerprint(),
            "gap_offset_factorial.py":offline.digest(d/"gap_offset_factorial.py"),
            "contact_observation.py":offline.digest(d/"contact_observation.py")}


def bundle(rows,phase,blocked,pilot_hash=None):
    verify_phase(rows,phase,blocked)
    return {"protocol":PROTOCOL,"phase":phase,"source_sha256":sources(),"prereg_sha256":PREREG,
            "blocked_physical_initial_count":len(blocked),"pilot_summary_sha256":pilot_hash,
            "all_cases_no_foreign_contact":all(not r["fixed_pulse"]["foreign_steps_full"] for r in rows),
            "rows":rows,"effects":summarize(rows)}


def restore(root,phase,blocked,pilot_hash=None):
    saved=read_json(root/"summary.json")
    actual=[read_case(root/r["id"]) for r in saved["rows"]]
    if bundle(actual,phase,blocked,pilot_hash)!=saved:
        raise ValueError("Restored factorial raw episode outcome does not match")
    return saved


def run(phase,frozen,episodes,checkpoint,output,pilot=None):
    if (phase=="heldout")!=(pilot is not None):
        raise ValueError("Locked heldout requires the archived pilot")
    blocked=blocked_states(frozen,episodes,checkpoint)
    pilot_hash=None
    if pilot is not None:
        stable=restore(pilot,"pilot",blocked)
        if not stable["all_cases_no_foreign_contact"]:
            raise ValueError("Unexpected foreign collision in pilot; keep evidence but do not open holdout")
        blocked.update(r["initial"] for r in stable["rows"])
        pilot_hash=offline.digest(pilot/"summary.json")
    output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for block,sign,yaw in SEEDS[phase]:
        for g in LEVELS_GAP:
            for y in LEVELS_Y:
                r=execute(output/f"b{block}-{g}-{y}",block,sign,yaw,g,y)
                rows.append(r)
                print(r["id"],r["geometry"],r["fixed_pulse"]["first_sustained_contact_confirmed_ms"],
                      r["fixed_pulse"]["cube_dx_mm"],r["advance_class"],flush=True)
    offline.write_json(output/"summary.json",bundle(rows,phase,blocked,pilot_hash))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=SEEDS)
    for k in ("frozen","episodes","checkpoint","output"):
        p.add_argument(k,type=Path)
    p.add_argument("--pilot",type=Path)
    a=p.parse_args()
    run(a.phase,a.frozen,a.episodes,a.checkpoint,a.output,a.pilot)


if __name__=="__main__":
    main()
