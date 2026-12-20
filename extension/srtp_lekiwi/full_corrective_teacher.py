"""R10 opt-in straight T2 geometry teachers. Not navigation, production, or BC training."""
from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np

from . import reachable_correction as r9
from . import flow_closed_loop as closed
from . import flow_offline as offline
from . import push_tasks as tasks
from . import slow_push_chain as io
from .push_metrics import wrap_angle, yaw_of

BASE = "35f4fb6ead60977bf205232cc410998608f4ac2a"
PROTOCOL = "srtp-t2-full-corrective-teacher-r10-v1"
FREEZE = "e12724a5c238493eb36ba0390dc3ceede2062ee71c549f2aa44ad90f24984f6a"
R9 = {"pilot": "8b4672dff773cedc712d24a7506cc6aac0b1252138772916174e76cf98d6f57e",
      "train": "d10357e0abd78ceb5fa87732e7cc721aa79193728246634f028cc627e6d024d4",
      "heldout": "f9e4585a195dd84fd625de1c5ca4484fa37e5b2fe3575f21e6cc0b8d09861c33"}
SEEDS = {"development": ((350, -.0020, .65), (351, .0020, .65)),
         "heldout": ((360, -.0028, -1.25), (361, .0028, -1.25),
                     (362, -.0031, 1.80), (363, .0031, 1.80))}
MODES = ("original", "forward", "aligned")


def world_guide(xy, start, axis, end):
    """Return signed distance to termination and a guide that cannot turn backward at station clipping."""
    ahead = start + (float((xy-start)@axis)+.027)*axis
    aim = ahead-xy
    return float((end-xy)@axis), float(np.arctan2(aim[1],aim[0]))


def cap_tip_forward(tip, axis, remaining):
    wanted = float(tip@axis)
    limit = float(np.clip(2.6*remaining,0.,.095))
    return tip-max(0.,wanted-limit)*axis


def planar_basis(yaw):
    return np.array([np.cos(yaw), np.sin(yaw)])


class FullTeacher:
    def __init__(self, ref, arm, mode):
        self.ref, self.arm, self.mode = ref, np.asarray(arm), mode
        self.previous = np.zeros(3)
        self.stop_requested = False
        self.u = (ref.xy[-1]-ref.xy[0])/ref.length
        self.v = np.array([-self.u[1],self.u[0]])
        self.yaw = float(np.arctan2(self.u[1], self.u[0]))
        if mode not in MODES[1:] or not np.isclose(ref.length,.15) or not np.allclose(
                (ref.xy-ref.xy[0])@self.v, 0., atol=1.e-10):
            raise ValueError("The isolated teacher comparison supports only fixed straight T2")

    def __call__(self, obs):
        xy = obs.state[9:11]
        yaw = float(yaw_of(obs.object_quat))
        theta = obs.state[8]
        tcp = obs.tcp_pose[:2,3]
        station,_ = self.ref.project(xy)
        left_clipped = float(self.ref.length-station)
        goal_error = float(np.linalg.norm(self.ref.xy[-1]-xy))
        error = float(wrap_angle(self.ref.yaw[-1]-yaw))
        if goal_error < .009 and abs(error) < np.radians(8) and left_clipped < min(.012,.055*self.ref.length):
            self.stop_requested = True
            return np.r_[self.arm,0.,0.,0.]
        remaining,guide = world_guide(xy,self.ref.xy[0],self.u,self.ref.xy[-1])
        body_guide = float(wrap_angle(guide-yaw))
        if self.mode == "forward":
            f = planar_basis(yaw)
            side = np.array([-f[1],f[0]])
            heading = yaw+float(np.clip(.68*error+.25*body_guide,-.32,.32))
            offset = float(np.clip(-.065*error-.008*body_guide,-.030,.030))
            target = xy-.034*f+offset*side
            feed_heading = yaw+float(np.clip(.55*body_guide,-.55,.55))
        else:
            support = .040*(abs(np.cos(error))+abs(np.sin(error)))
            offset = float(np.clip(-.045*error,-.015,.015))
            target = xy-(support-.006)*self.u+offset*self.v
            heading = feed_heading = self.yaw+float(np.clip(wrap_angle(guide-self.yaw),-.12,.12))
        approach = float(np.linalg.norm(target-tcp))
        speed = (.012+min(.024,left_clipped*.32)) if obs.tool_contact or approach<.024 else .042
        tip=cap_tip_forward(2.6*(target-tcp)+speed*planar_basis(feed_heading),self.u,remaining)
        tcp_yaw = float(np.arctan2(obs.tcp_pose[1,0],obs.tcp_pose[0,0]))
        omega = float(np.clip(2.6*wrap_angle(heading-tcp_yaw),-.48,.48))
        lever = tcp-obs.state[6:8]
        cmd = tip-omega*np.array([-lever[1],lever[0]])
        cmd *= .095/max(.095,float(np.linalg.norm(cmd)))
        msg = np.r_[cmd@planar_basis(theta),cmd@planar_basis(theta+np.pi/2),np.degrees(omega)]
        limit = np.array([.006,.006,2.5])
        self.previous += np.clip(msg-self.previous,-limit,limit)
        return np.r_[self.arm,self.previous]


def initial_lineage(freeze, episodes, checkpoint):
    if offline.digest(freeze/"SRTP_R10_PREREG.md") != FREEZE:
        raise ValueError("R10 preregistration mismatch")
    old = r9.older(freeze,episodes,checkpoint)
    for stage,sha in R9.items():
        p = freeze/f"r9-{stage}.json"
        if offline.digest(p)!=sha:
            raise ValueError("Frozen R9 initial lineage missing or changed")
        old.update(io.read_json(p)["initial_states"].values())
    if len(old)!=80:
        raise ValueError("R9 lineage incomplete")
    return old


def design(stage):
    for seed,y,yaw in SEEDS[stage]:
        for slot,(lateral,hist) in enumerate(r9.CELLS):
            yield {"seed":seed,"side":1 if y>0 else -1,"initial_y":y,"yaw":yaw,
                   "cell":[lateral,hist],"slot":slot,"bias_mm":r9.SIDE[lateral]}


def read_case(path):
    s=io.read_json(path/"r10.json")
    p=io.read_json(path/"report.json")
    mode=s["mode"]
    if not (p["controller"]==PROTOCOL and p["controller_parameters"]=={k:v for k,v in s.items() if k not in ("handoff","geometry")}
            and mode in MODES and p["criteria"]==tasks.CRITERIA and p["settle_frames"]==27
            and p["tool"]["name"]=="plate" and p["control_target_hz"]==30):
        raise ValueError("Changed R10 design or upstream official scoring")
    m=tasks.recheck_case(path)
    with np.load(path/"telemetry.npz",allow_pickle=False) as q:
        admit=r9.admission(q,s,p)
        initial=closed.initial_identity(q["qpos"][0],q["qvel"][0])
        r=q["reference_xy"]
        x=1000.*((q["states"][:,9:11]-r[0])@((r[-1]-r[0])/.15))
        signed_end=float(x[-1]-150.)
        signed_peak=float(x.max()-150.)
    return {"id":path.name,"spec":s,"qualification":admit,"metrics":m,"initial":initial,"signed_final_mm":signed_end,
            "signed_peak_mm":signed_peak,"raw_sha256":p["assets_sha256"]["telemetry.npz"],
            "receipt_sha256":offline.digest(path/"r10.json")}


def key(d,mode):
    return f"b{d['seed']}-s{d['slot']}-{mode}"


def run_case(out,d,mode):
    holders=[]
    metadata={**d,"mode":mode}
    def factory(ref,arm):
        c=r9.Reachable(ref,arm,d["side"],d["bias_mm"],d["cell"][1],"teacher",None,d["seed"])
        if mode!="original":
            c.learner=FullTeacher(ref,arm,mode)
        holders.append(c)
        return c
    def observe(sim,frame,sample):
        r9.observe_first_handoff(holders,sim,frame,sample)
    path=out/key(d,mode)
    tasks.run_case("T2",path,tool="plate",seed=d["seed"],controller_factory=factory,observer=observe,
                   initial_lateral_and_yaw=(d["initial_y"],d["yaw"]),
                   controller_provenance={"controller":PROTOCOL,"trajectory_source":"r10-"+mode,
                     "source_scope":"Causal simulator state/TCP/contact geometry teacher; not learner, human or hardware",
                     "controller_parameters":metadata})
    c=holders[0]
    offline.write_json(path/"r10.json",{**metadata,"handoff":c.handoff,"geometry":c.geometry})
    return read_case(path)


def verify_prefix(root,r,base):
    handoff=base["spec"]["handoff"]
    if r["spec"]["handoff"]!=handoff or r["initial"]!=base["initial"]:
        raise ValueError("Altered actual preparation or handoff event")
    with np.load(root/base["id"]/"telemetry.npz",allow_pickle=False) as a,np.load(
        root/r["id"]/"telemetry.npz",allow_pickle=False) as b:
        stop=len(a["timestamps"]) if handoff is None else handoff+1
        tick=round(a["timestamps"][stop-1]*1000)
        for k in ("qpos","qvel","states","tcp_world","timestamps","object_quat"):
            if not np.array_equal(a[k][:stop],b[k][:stop]):
                raise ValueError("Different preparation: "+k)
        if not np.array_equal(a["actions"][:stop-1],b["actions"][:stop-1]):
            raise ValueError("Different prepared applied command")
        for k in ("tool_contact","non_tool_contact"):
            if not np.array_equal(a[k][:tick],b[k][:tick]):
                raise ValueError("Different prepared 1ms contact mask: "+k)


def gate(rows,mode,stage):
    cells={(r["spec"]["seed"],r["spec"]["slot"],r["spec"]["mode"]):r for r in rows}
    trials=[r for r in rows if r["spec"]["mode"]==mode]
    comparisons=[(r,cells[r["spec"]["seed"],r["spec"]["slot"],"original"]) for r in trials]
    near_losses = [r["id"] for r,b in comparisons if r["spec"]["cell"][0]=="near"
                  and b["metrics"]["passed"] and not r["metrics"]["passed"]]
    new_gains = [r["id"] for r,b in comparisons if r["spec"]["cell"][0]=="offset"
                 and not b["metrics"]["passed"] and r["metrics"]["passed"]]
    offset=[r for r in trials if r["spec"]["cell"][0]=="offset"]
    foreign=[r["id"] for r in trials if r["metrics"]["contact"]["non_tool_robot_steps"]]
    passed=sum(r["metrics"]["passed"] for r in offset)
    qualified=all(r["qualification"]["qualified"] for r,_ in comparisons)
    oks={"qualified":qualified,"near_losses":near_losses,"offset_gains":new_gains,
         "offset_passes":passed,"offset_total":len(offset),"non_tool":foreign}
    oks["passed"]=bool(qualified and passed==len(offset)==(4 if stage=="development" else 8) and not near_losses
                      and not foreign and (stage=="development" or new_gains))
    return oks


def evaluate(root,rows,stage,blocked,modes):
    expected={key(d,mode):{**d,"mode":mode} for d in design(stage) for mode in modes}
    if len(rows)!=len(expected) or {r["id"] for r in rows}!=set(expected):
        raise ValueError("Unfrozen case matrix")
    groups={}
    for r in rows:
        s=r["spec"]
        if any(s[k]!=v for k,v in expected[r["id"]].items()):
            raise ValueError("Changed factors")
        if groups.setdefault(str(s["seed"]),r["initial"])!=r["initial"]:
            raise ValueError("Unmatched actual qpos and qvel")
    if len(set(groups.values()))!=len(groups) or set(groups.values())&blocked:
        raise ValueError("Previously used physical initial states")
    index={r["id"]:r for r in rows}
    for d in design(stage):
        b=index[key(d,"original")]
        for mode in modes[1:]:
            verify_prefix(root,index[key(d,mode)],b)
    summary={mode:gate(rows,mode,stage) for mode in modes[1:]}
    selection=next((mode for mode in modes[1:] if summary[mode]["passed"]),None)
    return {"protocol":PROTOCOL,"private_base":BASE,"prereg_sha256":FREEZE,"source_sha256":offline.digest(Path(__file__)),
            "stage":stage,"initial_groups":groups,"all_preparations_qualified":all(r["qualification"]["qualified"] for r in rows),
            "selected":selection,"gates":summary,"rows":rows}


def verify_stage(path,stage,blocked,modes):
    frozen=io.read_json(path/"summary.json")
    computed=evaluate(path,[read_case(path/key(d,m)) for d in design(stage) for m in modes],stage,blocked,modes)
    if computed!=frozen:
        raise ValueError("Frozen archived score, cases, or threshold do not match")
    return computed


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
            p.error("Restore the checked and frozen development archive before independent execution")
        previous=verify_stage(a.development,"development",blocked,MODES)
        if not previous["all_preparations_qualified"] or not previous["selected"]:
            raise ValueError("Frozen development gate failed; independent physics must remain unopened")
        blocked.update(previous["initial_groups"].values())
        modes=MODES[:1]+(previous["selected"],)
    a.output.mkdir(exist_ok=False)
    rows=[]
    for d in design(a.stage):
        for mode in modes:
            r=run_case(a.output,d,mode)
            rows.append(r)
            m=r["metrics"]
            print(r["id"],r["qualification"]["qualified"],m["passed"],m["failure_reasons"],
                  f"{r['signed_final_mm']:.2f}mm",flush=True)
    result=evaluate(a.output,rows,a.stage,blocked,modes)
    offline.write_json(a.output/"summary.json",result)
    print(result["gates"],flush=True)


if __name__=="__main__":
    main()
