"""Frozen R5 causal-history diagnostic: offline scoring only; never a feedback controller."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from . import contact_mirror_study as mirror
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import push_tasks as tasks
from . import reapproach_assay as r4
from .push_metrics import wrap_angle, yaw_of

PROTOCOL = "srtp-contact-observation-diagnostic-v1"
PREREG = "5bc943584ee204656bae1272ac67a6752aeaa52867706a577aaee136735b5045"
R4_SHA = "3876970caf0a31a268d194a83a62f2cada663d89389c87a5bc1d5c7790d0d945"
SEEDS = {"development": ((260, .00310, .65),),
         "heldout": ((270, .00375, -.85), (272, .00465, 1.40))}
SETUPS = ("separated", "slow")
SPEEDS_MM_S = (20, 28)
START, END = 114, 192
LABELS = {"loss": 1, "slow": 2}
METHODS = ("progress", "geometry_r3", "action_response")
FEATURES = ("base_forward_mm_s", "base_side_mm_s", "object_forward_mm_s", "object_side_mm_s",
            "forward_response_gap_mm_s", "base_yaw_deg_s", "object_yaw_deg_s", "sent_forward_mm_s",
            "sent_side_mm_s", "sent_yaw_deg_s", "sent_forward_std_mm_s")


def clock_target(k, setup, speed):
    if k < 66:
        return .095
    if k < 81:
        return .022
    if k < 105:
        return -.035 if setup == "separated" else .022
    if k < START:
        return 0. if setup == "separated" else .022
    return speed / 1000 if k < END else 0.


class ClockOnlyPreparation:
    def __init__(self, arm, setup, speed):
        self.arm, self.setup, self.speed = np.asarray(arm), setup, speed
        self.k, self.previous = 0, np.zeros(3)

    def __call__(self, observation):
        target = clock_target(self.k, self.setup, self.speed)
        self.previous = closed.bounded_command([target, 0., 0.], self.previous)
        self.k += 1
        return np.r_[self.arm, self.previous]


def features(t, state, quat, applied, reference):
    """At frame k, turns only pose samples <=k and command samples <k into features."""
    reference = np.asarray(reference)
    axis = reference[-1] - reference[0]
    axis /= np.linalg.norm(axis)
    old = np.searchsorted(t, t-.300+1e-9, side="right")-1
    y_obj = yaw_of(quat)
    n = len(t)
    ready, eligible = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    cube_progress = np.zeros(n)
    x = np.zeros((n, len(FEATURES)))
    for k in np.flatnonzero(old >= 0):
        i = old[k]
        age = t[k]-t[i]
        yaw = state[k, 8]
        rotation = np.array([[np.cos(yaw), np.sin(yaw)], [-np.sin(yaw), np.cos(yaw)]])
        dbase = (state[k, 6:8]-state[i, 6:8]) * (1000/age)
        dcube = (state[k, 9:11]-state[i, 9:11]) * (1000/age)
        ba, ca = rotation @ dbase, rotation @ dcube
        sent = applied[i:k, 6:9] * [1000., 1000., 1.]
        mean = sent.mean(axis=0)
        x[k] = np.r_[ba, ca, ba[0]-ca[0], np.degrees(wrap_angle(state[k,8]-state[i,8]))/age,
                     np.degrees(wrap_angle(y_obj[k]-y_obj[i]))/age, mean, sent[:,0].std()]
        cube_progress[k] = dcube @ axis
        ready[k] = mean[0] >= 8. and dbase @ axis >= 4.
        eligible[k] = ready[k] and abs(cube_progress[k]) <= 15.
    return {"features": x, "history_start": old, "eligible": eligible,
            "active_motion": ready, "cube_progress_mm_s": cube_progress}


def contiguous(mask):
    return np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)


def labels(t, contact, observed):
    """Offline 1 ms labeling, intentionally not called by feature evaluators."""
    step = np.rint(t*1000).astype(int)
    prior_touch = any(b-a >= 50 for a,b in contiguous(contact[:step[81]]))
    out = np.zeros(len(t), dtype=np.int8)
    for k in range(START, END):
        if not observed["active_motion"][k]:
            continue
        past = observed["history_start"][k]
        hit = contact[step[past]:step[k]]
        v = observed["cube_progress_mm_s"][k]
        if prior_touch and not hit.any() and abs(v) <= 3.:
            out[k] = LABELS["loss"]
        elif hit.mean() >= .8 and 0 <= v <= 15. and max(
                (b-a for a,b in contiguous(~hit)), default=0) < 150:
            out[k] = LABELS["slow"]
    return out


def predictions(trace, model):
    e = trace["eligible"].copy()
    e[:START], e[END:] = False, False
    out = {m: np.zeros(len(e), dtype=np.int8) for m in METHODS}
    speed = trace["cube_progress_mm_s"]
    out["progress"][e] = np.where(speed[e] <= 3., LABELS["loss"], LABELS["slow"])
    out["geometry_r3"][e] = np.where(trace["geometry_gap_mm"][e] > .5, LABELS["loss"], LABELS["slow"])
    if model is not None:
        z = (trace["features"][e]-model["mean"]) / model["scale"]
        logit = np.clip(z @ model["weights"] + model["intercept"], -50., 50.)
        p = 1. / (1. + np.exp(-logit))
        out["action_response"][e] = np.where(p >= .75, LABELS["loss"],
                                             np.where(p <= .25, LABELS["slow"], 0))
    return out


def train(traces):
    x = np.concatenate([d["features"][d["truth"] > 0] for d in traces])
    y = np.concatenate([d["truth"][d["truth"] > 0] == LABELS["loss"] for d in traces]).astype(float)
    count = np.bincount(y.astype(int), minlength=2)
    if not np.all(count):
        return None
    mean, scale = x.mean(axis=0), np.maximum(x.std(axis=0), 1e-9)
    z = (x-mean)/scale
    w, b = np.zeros(z.shape[1]), 0.
    weight = .5/count[y.astype(int)]
    for _ in range(400):
        p = 1. / (1. + np.exp(-np.clip(z @ w+b, -50., 50.)))
        residual = (p-y)*weight
        w -= .05*(z.T @ residual + .02*w)
        b -= .05*residual.sum()
    return {"feature_names": list(FEATURES), "mean": mean.tolist(), "scale": scale.tolist(),
            "weights": w.tolist(), "intercept": float(b),
            "eligible_training_frames_slow_loss": count.tolist()}


def events(states, t, state):
    return [round(float(t[a+2])*1000) for a,b in contiguous(states == state) if b-a >= 3]


def match(actual, predicted):
    choices = sorted((abs(b-a), i, j) for i,a in enumerate(actual)
                     for j,b in enumerate(predicted) if abs(b-a) <= 167)
    used_true, used_pred, deltas = set(), set(), []
    for _, i, j in choices:
        if i not in used_true and j not in used_pred:
            used_true.add(i)
            used_pred.add(j)
            deltas.append(predicted[j]-actual[i])
    return deltas, [i for i in range(len(predicted)) if i not in used_pred]


def summarize(rows, traces, model):
    totals = {name: {"truth": 0, "seeds": set(), "speeds": set()} for name in LABELS}
    results = {m: {name: {"events_predicted": 0, "event_matches": 0, "unknown_alerts": 0,
                          "unmatched_unknown_alerts": 0, "delays_ms": [], "frame_confusion": [0,0,0],
                          "unknown_frames": 0, "unknown_frames_decided": 0}
                   for name in LABELS} for m in METHODS}
    for row,d in zip(rows, traces, strict=True):
        t, truth = d["timestamp"], d["truth"]
        forecast = predictions(d, model)
        for name,state in LABELS.items():
            actual = events(truth, t, state)
            totals[name]["truth"] += len(actual)
            if actual:
                totals[name]["seeds"].add(row["seed"])
                totals[name]["speeds"].add(row["speed_mm_s"])
            for m,p in forecast.items():
                r = results[m][name]
                found = events(p, t, state)
                deltas, unmatched = match(actual, found)
                unknown = set(np.rint(t[truth == 0]*1000).astype(int).tolist())
                r["events_predicted"] += len(found)
                r["event_matches"] += len(deltas)
                r["unknown_alerts"] += sum(f in unknown for f in found)
                r["unmatched_unknown_alerts"] += sum(found[j] in unknown for j in unmatched)
                r["delays_ms"] += deltas
                selected = p[truth == state]
                for j in range(3):
                    r["frame_confusion"][j] += int((selected == j).sum())
                u = truth[START:END] == 0
                r["unknown_frames"] += int(u.sum())
                r["unknown_frames_decided"] += int(np.count_nonzero(p[START:END][u]))
    for name,total in totals.items():
        for k in ("seeds", "speeds"):
            total[k] = sorted(total[k])
        for m in METHODS:
            r = results[m][name]
            true, hit, predicted = total["truth"], r["event_matches"], r["events_predicted"]
            known = sum(r["frame_confusion"])
            recorded = r["delays_ms"]
            r.update({
                "events_true": true, "misses": true-hit, "misfires": predicted-hit,
                "precision": hit/predicted if predicted else 0.,
                "recall": hit/true if true else 0.,
                "f1": 2*hit/(true+predicted) if true+predicted else 0.,
                "coverage": 1-r["frame_confusion"][0]/known if known else 0.,
                "unknown_alert_fraction": r["unknown_alerts"]/predicted if predicted else 0.,
                "median_signed_ms": float(np.median(recorded)) if recorded else None,
                "median_absolute_ms": float(np.median(np.abs(recorded))) if recorded else None,
                "worst_absolute_ms": max(map(abs,recorded), default=None),
            })
    return totals, results


def evaluate_gate(totals, results):
    support = all(v["truth"] >= 8 and len(v["seeds"]) >= 4 and len(v["speeds"]) == 2
                  for v in totals.values())
    checks = {name: (r["precision"] >= .8 and r["recall"] >= .8 and r["coverage"] >= .75
                     and r["unknown_alert_fraction"] <= .25 and r["median_absolute_ms"] is not None
                     and r["median_absolute_ms"] <= 100)
              for name,r in results["action_response"].items()}
    minimum_f1 = {m: min(r["f1"] for r in rs.values()) for m,rs in results.items()}
    margin = minimum_f1["action_response"] - max(minimum_f1["progress"], minimum_f1["geometry_r3"])
    return {"support_met": support, "per_class_met": checks, "worst_class_f1": minimum_f1,
            "relative_f1_gain": margin, "passed": support and all(checks.values()) and margin >= .05}


def load_analysis(path, cal):
    report = read_json(path/"report.json")
    metrics = tasks.recheck_case(path)
    params = report["controller_parameters"]
    if (report["controller"] != PROTOCOL or report["criteria"] != tasks.CRITERIA or
        report["tool"]["name"] != "plate" or metrics["timing"]["physics_timestep_s"] != .001 or
        report["settle_frames"] != 27 or report["release_control_frame"] is not None):
        raise ValueError("Original rigid simulation contract changed")
    with np.load(path/"telemetry.npz", allow_pickle=False) as z:
        t, s, q = (z[k] for k in ("timestamps","states","object_quat"))
        inp = features(t, s, q, z["actions"], z["reference_xy"])
        gap, _, _ = mirror.position_proxies(t, s, q, z["reference_xy"], cal)
        truth = labels(t, z["tool_contact"], inp)
        replay = ClockOnlyPreparation(np.zeros(6), params["setup"],params["speed_mm_s"])
        expected = np.array([replay(None)[6:] for _ in range(report["max_active_frames"])])
        if (not np.array_equal(z["actions"][:len(expected),6:], expected)
            or np.any(z["actions"][len(expected):,6:] != 0)
            or set(np.diff(np.rint(t*1000)).astype(int)) != {33,34}):
            raise ValueError("Clock-only experimental schedule or unchanged settle differs")
        init = closed.initial_identity(z["qpos"][0],z["qvel"][0])
    trace = {**inp, "geometry_gap_mm": gap, "truth": truth, "timestamp": t}
    return {"id": path.name, "seed": report["seed"], "task": report["task"]["key"],
            "setup": params["setup"], "speed_mm_s": params["speed_mm_s"], "initial_state": init,
            "label_frames": np.bincount(truth[START:END], minlength=3).tolist(),
            "task_metrics": metrics}, trace


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def blocked_states(frozen, episodes, checkpoint):
    if offline.digest(frozen/"SRTP_R5_PREREG.md") != PREREG:
        raise ValueError("R5 preregistration changed")
    _, demo = closed.input_check(episodes, checkpoint)
    earlier = mirror.verified_prior(frozen)
    for name,sha in r4.R3.items():
        if offline.digest(frozen/name) != sha:
            raise ValueError("Prior R3 manifest changed")
        earlier.update(r["initial_state_sha256"] for r in read_json(frozen/name)["runs"])
    old = frozen/"r4-pilot.json"
    if offline.digest(old) != R4_SHA:
        raise ValueError("Prior R4 pilot manifest changed")
    earlier.update(read_json(old)["initial_states"].values())
    blocked = set(demo) | earlier
    if len(blocked) != 36:
        raise ValueError("Earlier physical identities were not all verified")
    return blocked


def sources():
    here = Path(__file__).resolve().parent
    return {**closed.source_fingerprint(), **{name: offline.digest(here/name) for name in
           ("contact_mirror_study.py", "reapproach_assay.py", "contact_observation.py")}}


def ids_for(rows, phase, blocked):
    expected = {
        (task, seed, setup, v)
        for even,_,_ in SEEDS[phase] for seed in (even,even+1) for task in offline.TASKS
        for setup in SETUPS for v in SPEEDS_MM_S
    }
    ids = {}
    actual = {(r["task"],r["seed"],r["setup"],r["speed_mm_s"]) for r in rows}
    if actual != expected or len(rows) != len(expected):
        raise ValueError("Expected full paired design")
    for r in rows:
        if ids.setdefault(r["seed"], r["initial_state"]) != r["initial_state"]:
            raise ValueError("Physical pairing mismatch")
    if len(set(ids.values())) != len(ids) or set(ids.values()) & blocked:
        raise ValueError("Prior or same-split physical initial state overlap")
    return {str(k):v for k,v in ids.items()}


def verify_preparation(root,rows):
    """Verify reference, mirror declarations and matching through common command spans."""
    grouped = {}
    for r in rows:
        grouped.setdefault((r["seed"],r["task"]),[]).append(r)
    for rs in grouped.values():
        first = rs[0]
        for r in rs[1:]:
            n = START if r["setup"] == first["setup"] else 81
            with np.load(root/first["id"]/"telemetry.npz",allow_pickle=False) as a, np.load(
                    root/r["id"]/"telemetry.npz",allow_pickle=False) as b:
                cut = round(a["timestamps"][n]*1000)
                if (any(not np.array_equal(a[k][:n+1],b[k][:n+1])
                        for k in ("states","qpos","qvel","object_quat","timestamps"))
                    or any(not np.array_equal(a[k],b[k]) for k in ("reference_xy","reference_yaw"))
                    or not np.array_equal(a["actions"][:n],b["actions"][:n])
                    or not np.array_equal(a["tool_contact"][:cut],b["tool_contact"][:cut])
                    or not np.array_equal(a["non_tool_contact"][:cut],b["non_tool_contact"][:cut])):
                    raise ValueError("Required queued preparation prefixes do not match")


def bundle(rows,traces,phase,blocked,fit=None,dev_sha=None):
    if phase == "development":
        fit = train(traces)
    totals, scores = summarize(rows,traces,fit)
    return {"protocol": PROTOCOL,"phase": phase,"prereg_sha256": PREREG,"source_sha256": sources(),
            "initial_states": ids_for(rows,phase,blocked),"raw_runs": rows,
            "truth_events": totals,"model":fit,"metrics":scores,
            "development_sha256":dev_sha,"gate": evaluate_gate(totals,scores)}


def replay(root, cal, phase, blocked, fit=None, dev_sha=None):
    summary = read_json(root/"summary.json")
    rows, traces = zip(*(load_analysis(root/r["id"],cal) for r in summary["raw_runs"]), strict=True)
    for r,d in zip(rows,traces,strict=True):
        with np.load(root/r["id"]/"diagnostic.npz",allow_pickle=False) as x:
            if set(x.files) != set(d) or any(not np.array_equal(x[k], d[k]) for k in d):
                raise ValueError("Archived diagnostic arrays failed recomputation")
    verify_preparation(root,rows)
    if bundle(list(rows),list(traces),phase,blocked,fit,dev_sha) != summary:
        raise ValueError("Archived summary failed recomputation")
    return summary


def run(phase,frozen,episodes,checkpoint,out,development=None):
    if (phase == "heldout") != (development is not None):
        raise ValueError("Heldout requires frozen development")
    blocked = blocked_states(frozen,episodes,checkpoint)
    cal = mirror.calibration(frozen)
    fit, dev_sha = None, None
    if development is not None:
        previous = replay(development,cal,"development",blocked)
        if previous["model"] is None or any(len(r["seeds"]) < 2 for r in previous["truth_events"].values()):
            raise ValueError("Development lacked both labels in both physical starts; holdout not opened")
        blocked.update(previous["initial_states"].values())
        fit, dev_sha = previous["model"], offline.digest(development/"summary.json")
    out.mkdir(parents=True,exist_ok=False)
    rows, traces = [], []
    for even,offset,yaw in SEEDS[phase]:
        for seed,y in ((even,-offset),(even+1,offset)):
            for task in offline.TASKS:
                for setup in SETUPS:
                    for speed in SPEEDS_MM_S:
                        path = out / f"{task.lower()}-{seed}-{setup}-{speed}"
                        provenance = {"controller":PROTOCOL,"trajectory_source":"r5-clock-only-observation",
                                      "source_scope":"fixed scheduled simulated plate; offline diagnostic only",
                                      "controller_parameters":{"setup":setup,"speed_mm_s":speed,"prereg":PREREG}}
                        tasks.run_case(task,path,tool="plate",seed=seed,
                                       initial_lateral_and_yaw=(y,yaw),controller_provenance=provenance,
                                       controller_factory=lambda _ref,arm: ClockOnlyPreparation(arm,setup,speed))
                        row,trace = load_analysis(path,cal)
                        if read_json(path/"report.json")["perturbation"]["object_xy_offset_m"] != [0.,y]:
                            raise ValueError("Mirrored setup has wrong observed initial offset")
                        with (path/"diagnostic.npz").open("xb") as f:
                            np.savez_compressed(f,**trace)
                        rows.append(row)
                        traces.append(trace)
                        print(path.name,row["label_frames"],flush=True)
    verify_preparation(out,rows)
    offline.write_json(out/"summary.json",bundle(rows,traces,phase,blocked,fit,dev_sha))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=SEEDS)
    for name in ("frozen","episodes","checkpoint","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--development",type=Path)
    a = p.parse_args()
    run(a.phase,a.frozen,a.episodes,a.checkpoint,a.output,a.development)


if __name__ == "__main__":
    main()
