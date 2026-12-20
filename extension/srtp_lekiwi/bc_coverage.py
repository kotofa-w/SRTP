"""Frozen diagnostic of BC170 supervision coverage; read-only model inference, never a controller."""
from __future__ import annotations

import argparse
from collections import Counter
from functools import partial
from pathlib import Path

import numpy as np
import torch

from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import slow_push_chain as r7

PREREG="4fc9de1e3b5698b1e6a4cf64b25c01a760ccd6f12884b625be3cb361209e49fe"
R7_WINDOWS="98dbed6636b2956416b566013f2467bd26de2b3196958aeb8008e5e931450481"
PROTOCOL="srtp-bc170-supervision-coverage-v1"
GROUPS={"pose":np.arange(8),"velocity":np.arange(8,11),
        "goal":np.arange(11,13),"previous":np.arange(13,16)}
ALL=np.arange(16)
MODES={"full_phase":(ALL,True,False),
       "no_history_phase":(np.arange(13),True,False),
       "geometry_phase":(np.r_[np.arange(8),11,12],True,False),
       "robust_phase":(ALL,True,True),
       "full_library":(ALL,False,False)}
WINDOWS=("own_after_first_sustained_1s","after_25pct_progress_1s",
         "common_absolute_final_1s","own_active_final_1s")
UNITS=np.array([1000.,1000.,1.])


def past_touch(t,contact):
    ends=np.rint(t*1000.).astype(int)
    has=ends>=200
    cumulative=np.r_[0,np.cumsum(contact)]
    coverage=np.full(len(t),-1.)
    coverage[has]=(cumulative[ends[has]]-cumulative[ends[has]-200])/200
    return coverage


@torch.inference_mode()
def infer(bc,norm,x):
    mu,sigma,am,asd=norm
    return np.array([bc(torch.from_numpy(((v-mu)/sigma)[None,:])).numpy().reshape(
        offline.HORIZON,len(offline.CHANNELS))[0]*asd+am for v in np.asarray(x,dtype=np.float32)])


def compact_rows(x,y,groups):
    """Stable within-physical-group collapse; keep contradictory first-action labels."""
    keep,seen=[],set()
    duplicate=Counter()
    variants={}
    for i,(v,a,group) in enumerate(zip(x,y,groups,strict=True)):
        state=v.tobytes()
        action=a.tobytes()
        variants.setdefault(state,set()).add(action)
        key=(int(group),state,action)
        if key in seen:
            duplicate[int(group)]+=1
        else:
            view=key
            seen.add(view)
            keep.append(i)
    return np.asarray(keep,dtype=int),dict(duplicate),sum(len(s)>1 for s in variants.values())


def prepare_training(episodes,checkpoint):
    _,bc,norm=closed.input_check(episodes,checkpoint)[0]
    raw=offline.dataset(episodes)
    original_x,original_y=offline.concat(raw["train"])
    if not all(np.array_equal(a,b) for a,b in zip(offline.normalizers(original_x,original_y),norm,strict=True)):
        raise ValueError("Checkpoint scales are not reproduced by original unmodified split")
    arrays={key:[] for key in ("x","y","seed","task","frame","t","phase","active","id")}
    ids=set()
    groups_by_seed={}
    for split,rs in raw.items():
        for key,x,y in rs:
            name,seed=key.split("-seed-")
            seed=int(seed)
            path=episodes/key
            report=r7.read_json(path/"report.json")
            with np.load(path/"telemetry.npz",allow_pickle=False) as t:
                ident=closed.initial_identity(t["qpos"][0],t["qvel"][0])
                if groups_by_seed.setdefault(seed,ident)!=ident:
                    raise ValueError("Shared T1/T2 seed changed actual initial state")
                ts=t["timestamps"][:len(x)]
                contact=past_touch(ts,t["tool_contact"])
                active=ts<report["active_steps"]*.001-1e-8
                rr=t["reference_xy"][-1]-t["reference_xy"][0]
                if not np.allclose(rr,[.05 if name=="t1" else .15,0.],rtol=0,atol=1e-12):
                    raise ValueError("Study assumes fixed positive world X T1/T2")
                if split=="train":
                    arrays["x"].append(x)
                    arrays["y"].append(y[:,0])
                    arrays["phase"].append(active & (contact>=.80))
                    arrays["active"].append(active)
                    arrays["seed"].append(np.full(len(x),seed))
                    arrays["task"].append(np.full(len(x),name))
                    arrays["frame"].append(np.arange(len(x)))
                    arrays["t"].append(ts)
                    arrays["id"].append(np.full(len(x),key))
            ids.add(ident)
    if len(ids)!=10:
        raise ValueError("Train, validation and test overlap in actual complete initial states")
    a={k:np.concatenate(v) for k,v in arrays.items()}
    keep, dup, conflict=compact_rows(a["x"],a["y"],a["seed"])
    a["pred"]=infer(bc,norm,a["x"])
    info={
        "checkpoint_sha256":offline.digest(checkpoint),
        "manifest_sha256":offline.digest(episodes/"manifest.json"),
        "episodes_by_split":{k:len(v) for k,v in raw.items()},
        "training_windows_by_split":{k:sum(len(z[1]) for z in v) for k,v in raw.items()},
        "physical_initial_groups":groups_by_seed,
        "train_original_windows":len(a["x"]),
        "train_indexed_windows":len(keep),"exact_duplicate_pairs_removed_by_seed":dup,
        "distinct_inputs_with_conflicting_first_labels":conflict,
        "training_T2_positive_contact_rows":int(np.count_nonzero((a["task"]=="t2")&a["phase"])),
        "training_T2_contact_first_vx_le_20mm_s":int(np.count_nonzero((a["task"]=="t2")&a["phase"]&
                                                                     (a["y"][:,0]<=.020))),
        "feature_names":list(offline.FEATURES),"normalizers":[z.tolist() for z in norm],
        "weights_unchanged":True,
    }
    return bc,norm,a,keep,info


def stds(a):
    native=np.maximum(a.std(axis=0),1e-4)
    mad=np.median(np.abs(a-np.median(a,axis=0)),axis=0)*1.4826
    return native,np.maximum.reduce([mad,native*.25,np.full(len(native),1e-4)])


def index_by_seed(group,keep):
    return {int(k):keep[group[keep]==k] for k in np.unique(group[keep])}


def nearest(sample,train,pool,mode,scales):
    d,phase,robust=MODES[mode]
    scale=scales[int(robust)]
    results=[]
    for seed,rows in pool.items():
        if phase:
            rows=rows[(train["task"][rows]=="t2") & train["phase"][rows]
                     & (np.abs(train["x"][rows,11]-sample[11])<=.015)]
        if not len(rows):
            continue
        z=(train["x"][rows][:,d]-sample[d])/scale[d]
        rms=np.sqrt(np.mean(z*z,axis=1))
        best=int(np.argmin(rms))
        results.append((float(rms[best]),int(rows[best]),seed))
    return sorted(results)


def quantile(v,q):
    return float(np.quantile(v,q)) if len(v) else None


def calibration(a,keep):
    pool=index_by_seed(a["seed"],keep)
    phase=(a["task"]=="t2") & a["phase"] & (a["frame"]%4==0)
    by={m:{} for m in MODES}
    residual={}
    rows_all=[]
    for seed in pool:
        fold=index_by_seed(a["seed"],keep[a["seed"][keep]!=seed])
        train=a["x"][a["seed"]!=seed]
        scl=stds(train)
        queries=np.flatnonzero(phase & (a["seed"]==seed))
        residual[seed]=quantile(np.abs(a["pred"][queries,0]-a["y"][queries,0])*1000.,.9)
        for mode in MODES:
            radii,iqr=[],[]
            for q in queries:
                near=nearest(a["x"][q],a,fold,mode,scl)
                if len(near)>=3:
                    labels=a["y"][[j for _,j,_ in near[:3]],0]*1000.
                    spread=quantile(labels,.75)-quantile(labels,.25)
                    radii.append(near[2][0]); iqr.append(spread)
                    rows_all.append({"mode":mode,"query_seed":seed,"query_id":str(a["id"][q]),
                                     "query_frame":int(a["frame"][q]),"nearest_seed_ids":[k for _,_,k in near[:3]],
                                     "d3":near[2][0],"label_iqr_mm_s":spread})
            by[mode][seed]={"anchors":len(queries),"valid_3_group_anchors":len(radii),
                            "radius_q90":quantile(radii,.9),"label_iqr_q90_mm_s":quantile(iqr,.9),
                            "scale":scl[int(MODES[mode][2])].tolist()}
    out={}
    for mode,folds in by.items():
        valid=[f for f in folds.values() if f["radius_q90"] is not None]
        out[mode]={"folds":folds,"valid_physical_folds":len(valid),
                   "radius_limit":float(np.median([f["radius_q90"] for f in valid])) if len(valid)>=3 else None,
                   "label_iqr_limit_mm_s":float(np.median(
                       [f["label_iqr_q90_mm_s"] for f in valid])) if len(valid)>=3 else None}
    good=[x for x in residual.values() if x is not None]
    return {"modes":out,"vx_error_limit_mm_s":max(5.,float(np.median(good))) if len(good)>=3 else None,
            "per_seed_native_checkpoint_vx_abs_error_q90_mm_s":residual,
            "fold_weights":"median of physical-seed Q90s, each physical seed equally weighted"},rows_all


def get_query(frozen,bc,norm):
    p=r7.check_old(frozen)/"t2-seed-170-bc"
    r=r7.read_json(p/"report.json")
    with np.load(p/"telemetry.npz",allow_pickle=False) as q, np.load(
        p/"policy-trace.npz",allow_pickle=False) as tr:
        t=tr["timestamps"]
        n=len(t)
        previous=np.r_[np.zeros((1,3)),q["actions"][:n-1,6:]]
        x=np.array([closed.observation_features(s,b,q["reference_xy"][-1],v)
                    for s,b,v in zip(q["states"][:n],q["object_quat"][:n],previous,strict=True)])
        pred=infer(bc,norm,x)
        bounded=np.array([closed.bounded_command(z,prev) for z,prev in zip(pred,previous,strict=True)])
        if (not np.array_equal(x,tr["features"]) or not np.array_equal(pred,tr["raw_actions"])
            or not np.allclose(bounded,tr["sent_actions"],atol=1e-12,rtol=0)
            or not np.allclose(tr["sent_actions"],q["actions"][:n,6:],atol=1e-12,rtol=0)
            or not np.array_equal(t,q["timestamps"][:n]) or n!=np.sum(q["timestamps"]<r["active_steps"]*.001-1e-8)):
            raise ValueError("BC170 input, exact checkpoint or raw/bounded/applied recordings failed reproduction")
        return {"x":x,"t":t,"raw_exact":pred,"bounded":bounded,"applied":q["actions"][:n,6:],
                "contact":past_touch(t,q["tool_contact"]),
                "initial_sha256":closed.initial_identity(q["qpos"][0],q["qvel"][0]),
                "active_end_s":r["active_steps"]*.001}


def neighbor_detail(x,a,pool,mode,scales,cal):
    near=nearest(x,a,pool,mode,scales)
    d,_,robust=MODES[mode]
    rows=[]
    for dist,j,seed in near[:3]:
        z=(a["x"][j]-x)/scales[int(robust)]
        influence={key:float(np.sum(z[np.intersect1d(v,d)]**2)/len(d)) for key,v in GROUPS.items()}
        rows.append({"seed":seed,"case":str(a["id"][j]),"row":j,"frame":int(a["frame"][j]),
                     "time_s":float(a["t"][j]),"subsets":influence, "distance":dist,
                     "observed_contact_phase":bool(a["phase"][j]),"active":bool(a["active"][j]),
                     "remaining_x_mm":float(a["x"][j,11]*1000.),"label":(a["y"][j]*UNITS).tolist(),
                     "bc_on_neighbor":(a["pred"][j]*UNITS).tolist()})
    labels=[n["label"][0] for n in rows]
    have=len(near)>=3 and cal["radius_limit"] is not None
    return {"available_physical_groups":len(near),"neighbors":rows,
            "d3":near[2][0] if len(near)>=3 else None,
            "rated_supported":near[2][0]<=cal["radius_limit"] if have else None,
            "label_median_mm_s":float(np.median(labels)) if labels else None,
            "label_span_mm_s":[min(labels),max(labels)] if labels else None,
            "label_iqr_mm_s":quantile(labels,.75)-quantile(labels,.25) if len(labels)>=3 else None}


def classify(full,robust,cal,raw):
    s,t=full["rated_supported"],robust["rated_supported"]
    if s is None or t is None:
        return "insufficient_phase_neighbors"
    if s!=t:
        return "scale_sensitive"
    if not s:
        return "thin_full_state_support"
    iqr=full["label_iqr_mm_s"]
    cap=cal["modes"]["full_phase"]["label_iqr_limit_mm_s"]
    if iqr is None or cap is None or cal["vx_error_limit_mm_s"] is None:
        return "insufficient_label_support"
    if iqr>cap:
        return "local_labels_disagree"
    if full["label_median_mm_s"]-raw>cal["vx_error_limit_mm_s"]:
        return "local_low_regression_discrepancy"
    return "no_substantial_local_low_bias"


def inspect_query(q,bc,norm,a,keep,params,cal):
    scales=(norm[1],stds(a["x"])[1])
    pool=index_by_seed(a["seed"],keep)
    make=partial(neighbor_detail,a=a,pool=pool,scales=scales)
    results={}
    for w,span in params.items():
        # Int-aligned inclusive start, exclusive end. Logged clocks have sub-picosecond error.
        k=np.flatnonzero((np.arange(len(q["t"]))%4==0)&(q["t"]>=span["start_s"]-1e-8)
                         &(q["t"]<span["end_s"]-1e-8))
        out=[]
        for j in k:
            x=q["x"][j]
            n={"full_library":make(x=x,mode="full_library",cal=cal["modes"]["full_library"])}
            raw=float(q["raw_exact"][j,0]*1000.)
            rec={"frame":int(j),"time_s":float(q["t"][j]),"touch_prev_200ms":float(q["contact"][j]),
                 "features":x.tolist(),"raw":(q["raw_exact"][j]*UNITS).tolist(),
                 "bounded":(q["bounded"][j]*UNITS).tolist(),"applied":(q["applied"][j]*UNITS).tolist(),
                 "neighborhood":n,"hybrid":{}}
            if q["contact"][j]>=.80:
                for mode in MODES:
                    if mode!="full_library":
                        n[mode]=make(x=x,mode=mode,cal=cal["modes"][mode])
                rec["classification"]=classify(n["full_phase"],n["robust_phase"],cal,raw)
                if n["geometry_phase"]["neighbors"]:
                    b=n["geometry_phase"]["neighbors"][0]["row"]
                    variants=[]
                    view={"replace_previous":np.arange(13,16),"replace_velocity":np.arange(8,11),
                          "replace_both":np.r_[np.arange(8,11),np.arange(13,16)]}
                    for dims in view.values():
                        y=x.copy()
                        y[dims]=a["x"][b,dims]
                        variants.append(y)
                    preds=infer(bc,norm,variants)
                    for (name,y),p in zip(zip(view,variants,strict=True),preds,strict=True):
                        z=make(x=y,mode="full_phase",cal=cal["modes"]["full_phase"])
                        rec["hybrid"][name]={"hypothetical_teacher_state":str(a["id"][b]),
                                             "raw_vx_mm_s":float(p[0]*1000.),
                                             "change_vx_mm_s":float(p[0]*1000.-raw),
                                             "hybrid_d3":z["d3"],"hybrid_supported":z["rated_supported"]}
            else:
                rec["classification"]="not_comparable_contact_phase"
            out.append(rec)
        results[w]={"query_rows":out,"anchors":len(out),
                    "classification_counts":dict(Counter(x["classification"] for x in out))}
    return results


def run(frozen,episodes,checkpoint,out):
    if (offline.digest(frozen/"SRTP_R8_PREREG.md")!=PREREG
        or offline.digest(frozen/"r7-legacy-windows.json")!=R7_WINDOWS):
        raise ValueError("Wrong fixed prior windows or preregistration")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    bc,norm,a,keep,info=prepare_training(episodes,checkpoint)
    cal,fold_rows=calibration(a,keep)
    if any(m["valid_physical_folds"]<3 for m in cal["modes"].values()):
        raise ValueError("Frozen training calibration failed minimum physical-fold count")
    # No calibration routine reads the old query prior to this point.
    q=get_query(frozen,bc,norm)
    if q["initial_sha256"] in info["physical_initial_groups"].values():
        raise ValueError("History overlaps a training/validation/test initial state")
    span=r7.read_json(frozen/"r7-legacy-windows.json")["cases"]["bc"]["windows"]
    windows=inspect_query(q,bc,norm,a,keep,{k:span[k] for k in WINDOWS},cal)
    out.mkdir(exist_ok=False)
    offline.write_json(out/"summary.json",{"protocol":PROTOCOL,"prereg_sha256":PREREG,
                       "source_sha256":offline.digest(Path(__file__)),"training":info,"calibration":cal,
                       "query_exact_active_rows":len(q["x"]),"query_initial_sha256":q["initial_sha256"],
                       "query_window_analysis":windows})
    offline.write_json(out/"loto-individual-anchors.json",fold_rows)
    np.savez_compressed(out/"bc170-exact-active-recompute.npz",
                        **{k:v for k,v in q.items() if isinstance(v,np.ndarray)})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("frozen","episodes","checkpoint","out"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    run(a.frozen,a.episodes,a.checkpoint,a.out)


if __name__=="__main__":
    main()
