"""Matched simulation-only end-effector comparisons on frozen Phase I. No hardware."""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import asdict,dataclass
from hashlib import sha256
import itertools
import json
from pathlib import Path
from time import monotonic
from math import degrees,acos

import mujoco as m
import numpy as np
from srtp_lekiwi import simulation as sm, tools
from srtp_lekiwi.pushing import prepare_push_scene

PHASE1_ZIP='580f3951823acd10dea5535eb123cddffeb8d645fab4e236866fa05f9657d923'
UPSTREAM_REF='32cf6a69eb320cc22620cdaa529e35f20fc12b1f'
X_GOAL=.050
Y_LIMIT=.020
TRAVEL=.270
HOLD=.3
STOP=.6
LOAD=.05 # numerical threshold for active load, not a calibrated sensor

@dataclass(frozen=True)
class Scene:
    id: str
    gap_mm: float
    cross_mm: float
    yaw_deg: float
    speed_m_s: float
    group: str

VARIANTS={
    'rigid_flat':{'base':'plate','description':'Phase I legacy rigid flat comparison; unchanged'},
    'spring_nominal':{'base':'compliant','description':'Phase I nominal bounded axial spring; unchanged'},
    'spring_soft':{'base':'compliant','compliance':{'stiffness_n_m':200.},'description':'stiffness reduced only; damping and travel fixed'},
    'spring_stiff':{'base':'compliant','compliance':{'stiffness_n_m':800.},'description':'stiffness increased only; damping and travel fixed'},
    'spring_low_damping':{'base':'compliant','compliance':{'damping_n_s_m':3.},'description':'damping reduced only; stiffness and travel fixed'},
    'spring_short_travel':{'base':'compliant','compliance':{'travel_m':.003},'description':'upper travel limit reduced only; stiffness/damping fixed'},
    'rigid_high_friction_proxy':{'base':'plate','dimensions':{'friction':1.2},'description':'friction-only proxy for a grippier face, NOT model of rubber material'},
}

def hash_at(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def assert_physics(model,data,ref):
    if not np.isfinite(data.qpos).all() or not np.isfinite(data.qvel).all():
        raise RuntimeError('Non-finite MuJoCo state; inspect scenario and do not drop it')
    if model.njnt<3 or data.ncon<0 or any(w.number for w in data.warning):
        raise RuntimeError('Invalid MuJoCo state; inspect scenario and do not drop it')
    assert np.array_equal(data.qfrc_applied,ref['external_qfrc_zero'])
    assert np.array_equal(data.xfrc_applied,ref['external_xfrc_zero'])


def joint_map(model):
    """Stable identities even for stock free joints whose MJCF name is empty."""
    width={int(m.mjtJoint.mjJNT_FREE):7,int(m.mjtJoint.mjJNT_BALL):4,
           int(m.mjtJoint.mjJNT_SLIDE):1,int(m.mjtJoint.mjJNT_HINGE):1}
    result={}
    for j in range(model.njnt):
        name=model.joint(j).name
        kind=int(model.jnt_type[j])
        body=model.body(model.jnt_bodyid[j]).name
        key=(name or '@'+body,kind)
        assert key not in result, key
        idx=int(model.jnt_qposadr[j]);result[key]=slice(idx,idx+width[kind])
    return result


def stock_reference(out):
    sim=sm.Simulation(out,tool='plate');prepare_push_scene(sim)
    d=sim.data;model=sim.model
    return {'qpos':{p:d.qpos[x].copy() for p,x in joint_map(model).items()},
            'tcp':sim.tcp_pose().copy(),'cube_anchor':d.xpos[sim.object].copy(),
            'pose':tuple(sim.tool.pose),'mass':float(model.body_mass[sim.object]),
            'cube_friction':model.geom_friction[sim.object_geom].copy(),
            'cube_size':model.geom_size[sim.object_geom].copy(),
            'gravity':model.opt.gravity.copy(),'actuator_names':tuple(model.actuator(i).name for i in range(model.nu)),
            'base':d.xpos[sim.base].copy(),'floor_id':model.geom('floor').id,
            'arm_names':tuple(model.joint(int(j)).name for j in sim.arm_joint_ids)}


def init(sim,scene,ref):
    model,d=sim.model,sim.data
    m.mj_resetData(model,d)
    slots=joint_map(model)
    assert ref['qpos'].keys()<=slots.keys()
    for name,values in ref['qpos'].items():
        d.qpos[slots[name]]=values
    d.qvel[:]=0.
    def validate(name,actual,expected):
        if not np.array_equal(actual,expected):raise RuntimeError(f'Unmatched {name}: {actual!r} != {expected!r}')
    validate('arm names',tuple(model.joint(int(j)).name for j in sim.arm_joint_ids),ref['arm_names'])
    validate('actuator names',tuple(model.actuator(i).name for i in range(model.nu)),ref['actuator_names'])
    validate('gravity',model.opt.gravity,ref['gravity'])
    validate('cube size',model.geom_size[sim.object_geom],ref['cube_size'])
    validate('cube friction',model.geom_friction[sim.object_geom],ref['cube_friction'])
    validate('cube mass',model.body_mass[sim.object],ref['mass'])
    validate('tool reference command',sim.tool.pose,ref['pose'])
    a=model.jnt_qposadr[model.body_jntadr[sim.object]]
    center=ref['cube_anchor']+np.array((scene.gap_mm,scene.cross_mm,0.))*.001
    half_yaw=np.radians(scene.yaw_deg)/2.
    d.qpos[a:a+7]=[*center,np.cos(half_yaw),0.,0.,np.sin(half_yaw)]
    initial_command=sim.send_action([*ref['pose'],0.,0.,0.]); m.mj_forward(model,d)
    assert initial_command.shape==(9,) and initial_command[5]==0
    np.testing.assert_allclose(d.xpos[sim.base],ref['base'],atol=7e-9,rtol=0)
    np.testing.assert_allclose(d.xpos[sim.object],center,atol=7e-9,rtol=0)
    np.testing.assert_allclose(sim.tcp_pose(),ref['tcp'],atol=2e-6,rtol=0)
    for c in d.contact:
        if sim.object_geom in (c.geom1,c.geom2):
            other=c.geom2 if c.geom1==sim.object_geom else c.geom1
            if model.geom_bodyid[other]!=0:
                raise RuntimeError(f'{scene.id}: starts in robot contact {model.geom(other).name}')
    return center


def pair_simulation(root,key,ref):
    definition=VARIANTS[key]
    profile_updates={'compliance':definition['compliance']} if 'compliance' in definition else None
    spec=tools.configure_tool(definition['base'],dimensions=definition.get('dimensions'),profile_updates=profile_updates)
    sim=sm.Simulation(root,tool=spec)
    return sim


def measured_mass(sim):
    model=sim.model
    roles=[sim.tool_body]
    if (parent:=model.body('CompliantMount').id if sim.tool.profile.compliance else None) is not None:
        roles.append(parent)
    return sum(float(model.body_mass[i]) for i in roles)


def one(sim,sc,ref,*,keep_trace=False):
    model,d=sim.model,sim.data
    if model.opt.integrator==m.mjtIntegrator.mjINT_RK4:
        raise ValueError('Contact sampling requires a single-stage MuJoCo integrator')
    start=init(sim,sc,ref)
    dt=float(model.opt.timestep)
    tool=m.mj_name2id(model,m.mjtObj.mjOBJ_JOINT,'Tool_Compression')
    qadr=int(model.jnt_qposadr[tool]) if tool>=0 else None
    qbase=float(d.qpos[qadr]) if qadr is not None else None
    limit=float(model.jnt_range[tool,1]) if tool>=0 else None
    wrench=np.zeros(6,dtype=float)
    jac_obj=np.zeros((3,model.nv));jac_other=np.zeros_like(jac_obj)
    ndrive=round(TRAVEL/sc.speed_m_s/dt) if sc.speed_m_s else 0
    phases=((round(HOLD/dt),0.),(ndrive,sc.speed_m_s),(round(STOP/dt),0.))
    steps=loaded=nonface_steps=peak_level_steps=0
    slide_slip=impulse=force_peak=0.
    jaw_first=first_load_xy=None
    other_names={}; friction_values={}; lat_peak=slide_peak=over_limit=tilt_peak=0.
    sample_rate=max(1,round(.005/dt));trace_rate=max(1,round(.030/dt));trace=[]
    tool_geoms={g for g in range(model.ngeom) if model.body(model.geom_bodyid[g]).name in sim.tool.contact_bodies
                and model.geom_contype[g] and model.geom_conaffinity[g]}
    assert sim.tool_geom in tool_geoms
    for num,speed in phases:
        sent=sim.send_action([*ref['pose'],speed,0.,0.]);assert sent[5]==0. and sent[6]==speed
        for _ in range(num):
            # mj_step advances qpos/qvel but leaves contacts and Jacobian inputs at step start.
            # Keep the original one-based sampling cadence for both the slip and trace.
            sample_this_step=(steps+1)%sample_rate==0
            trace_this_step=keep_trace and (steps==0 or (steps+1)%trace_rate==0)
            if sample_this_step:
                solve_qvel=d.qvel.copy()
            if trace_this_step:
                solve_travel=float(d.qpos[qadr])-qbase if qadr is not None else 0.
            m.mj_step(model,d);steps+=1
            object_xyz=d.xpos[sim.object];actual_xy=object_xyz[:2]-start[:2]
            lat_peak=max(lat_peak,abs(float(actual_xy[1])))
            tilt_peak=max(tilt_peak,degrees(acos(min(1.,max(-1.,float(d.xmat[sim.object,8]))))))
            normal=0.;cross_contact=False
            slip_force=0.
            for i,c in enumerate(d.contact):
                if sim.object_geom not in (c.geom1,c.geom2):continue
                other=c.geom2 if c.geom1==sim.object_geom else c.geom1
                body=int(model.geom_bodyid[other]);
                if body==0 or c.efc_address<0:continue
                m.mj_contactForce(model,d,i,wrench)
                load=float(wrench[0])
                if other not in tool_geoms:
                    if load>LOAD:
                        cross_contact=True
                        name=model.body(body).name
                        other_names[name]=other_names.get(name,0)+1
                    continue
                normal+=load
                if load>1e-5:
                    coeff=float(c.friction[0]);friction_values[coeff]=friction_values.get(coeff,0)+1
                if sample_this_step and load>1e-5:
                    m.mj_jac(model,d,jac_obj,None,c.pos,sim.object)
                    m.mj_jac(model,d,jac_other,None,c.pos,body)
                    rel=(jac_obj-jac_other)@solve_qvel
                    norm=c.frame[:3]
                    tang=rel-norm*np.dot(rel,norm)
                    slip_force+=load*float(np.linalg.norm(tang))
            if cross_contact:nonface_steps+=1
            if normal>LOAD:
                if jaw_first is None:
                    jaw_first=(steps-1)*dt
                    first_load_xy=actual_xy.tolist()
                loaded+=1
                if sample_this_step:slide_slip+=slip_force/normal*dt*sample_rate
            impulse+=normal*dt
            force_peak=max(force_peak,normal)
            if qadr is not None:
                q=float(d.qpos[qadr]-qbase)
                slide_peak=max(slide_peak,q)
                over_limit=max(over_limit,q-limit)
                if q>=.95*limit:peak_level_steps+=1
            if trace_this_step:
                trace.append([(steps-1)*dt,*actual_xy,normal,solve_travel])
    m.mj_forward(model,d)
    assert_physics(model,d,{'external_qfrc_zero':np.zeros_like(d.qfrc_applied),'external_xfrc_zero':np.zeros_like(d.xfrc_applied)})
    delta=d.xpos[sim.object]-start;rxm=d.xmat[sim.object].reshape(3,3)
    yaw=float((np.degrees(np.arctan2(rxm[1,0],rxm[0,0]))-sc.yaw_deg+180.)%360.-180.)
    # Report both the project's planar criterion and a stricter tool-comparison criterion.
    planar=bool(delta[0]>=X_GOAL and abs(delta[1])<=Y_LIMIT)
    toppled=bool(tilt_peak>=45. or abs(float(delta[2]))>.050)
    reason=('unintended_robot_contact' if nonface_steps else 'topple_or_fall' if toppled else
            'no_tool_contact' if not loaded else 'forward_short' if delta[0]<X_GOAL else
            'lateral_excess' if abs(delta[1])>Y_LIMIT else 'success')
    success=(reason=='success')
    return dict(**asdict(sc),steps=steps,dt_ms=1e3*dt, commanded_drive_mm=1e3*ndrive*sc.speed_m_s*dt,
                initial_x_mm=1e3*float(start[0]),initial_y_mm=1e3*float(start[1]),initial_z_mm=1e3*float(start[2]),
                base_travel_mm=1e3*float(d.xpos[sim.base,0]-ref['base'][0]),
                forward_mm=1e3*float(delta[0]),lateral_mm=1e3*float(delta[1]),abs_lateral_mm=1e3*abs(float(delta[1])),
                peak_lateral_mm=1e3*lat_peak,net_yaw_change_deg=yaw,abs_yaw_change_deg=abs(yaw),
                max_tilt_deg=tilt_peak, toppled=toppled,first_contact_s=jaw_first,loaded_steps=loaded,
                loaded_duration_s=loaded*dt, first_loaded_delta_xy_mm=None if first_load_xy is None else [v*1e3 for v in first_load_xy],
                normal_force_peak_n=force_peak,normal_impulse_n_s=impulse,tangential_slip_estimate_mm=1e3*slide_slip,
                model_contact_friction_values=friction_values,maximum_spring_travel_mm=None if qbase is None else 1e3*slide_peak,
                time_at_95pct_spring_travel_s=None if qbase is None else peak_level_steps*dt,
                soft_limit_overshoot_mm=None if qbase is None else 1e3*over_limit,
                other_robot_contact_steps=nonface_steps,other_robot_contact_bodies=other_names,
                planar_criteria_met=planar,strict_success=success,outcome=reason),trace


def worker(job):
    key,scenes,path,reference,step,group=job
    sim=pair_simulation(Path(path),key,reference)
    if step!=.001:sim.model.opt.timestep=step
    results=[];examples={}
    spec=sim.tool.to_dict();mass=measured_mass(sim)
    np.testing.assert_allclose(mass,spec['mass_kg'],rtol=0,atol=2e-12)
    for sc in scenes:
        keep=sc.id in {'g+0_y+0_r+0_s40','g+0_y+70_r+20_s60','g+0_y-70_r-20_s60','g+0_y+35_r+0_s40'}
        row,trace=one(sim,sc,reference,keep_trace=keep)
        row.update(variant=key,run_group=group)
        results.append(row)
        if trace:examples[sc.id]=trace
    return key,group,results,examples,dict(tool=spec,physical_mass_kg=mass,**VARIANTS[key])


def scenario_id(g,y,r,s):
    return f'g{g:+d}_y{y:+d}_r{r:+d}_s{round(1e3*s):02d}'


def designs(smoke):
    if smoke:
        triad=[(0,0,0,.04),(0,-70,-20,.06),(0,70,20,.06)]
        rows=[Scene(scenario_id(*f),*f,'smoke') for f in triad]
    else:
        grid=itertools.product((-15,0,15),(-70,-35,0,35,70),(-20,0,20),(.04,.06))
        rows=[Scene(scenario_id(*f),*f,'grid') for f in grid]
    # The ablation and timestep subsets are specified by geometry before observing outcomes.
    ablation=[s for s in rows if s.gap_mm==0]
    fine=[s for s in rows if s.gap_mm==0 and ((s.yaw_deg==0. and abs(s.cross_mm)==0.)
          or (abs(s.cross_mm)==70. and s.cross_mm*s.yaw_deg>0. and s.speed_m_s==.06))]
    controls=[Scene('away_left',0.,-160.,0.,.06,'negative_control'),
              Scene('away_right',0.,160.,0.,.06,'negative_control'),
              Scene('stationary',0.,0.,0.,0.,'negative_control')]
    return rows,ablation,fine,controls


def angle_summary(array):
    return {'median':float(np.median(array)),'p10':float(np.quantile(array,.1)),'p90':float(np.quantile(array,.9))}


def stats(rows):
    pa={}
    for a in rows:pa[(a['variant'],a['run_group'],a['id'])]=a
    def pick(v,g):return {i:a for (v2,g2,i),a in pa.items() if (v2,g2)==(v,g)}
    def paired(base,chall,gr,subset=None):
        p=pick(base,'matched_grid' if gr=='ablation' else gr);q=pick(chall,gr)
        p={k:p[k] for k in q if k in p}
        if subset is not None:p={k:row for k,row in p.items() if subset(row)}
        ids=sorted(p)
        out={'cases':len(ids),'reference':base,'candidate':chall}
        if not ids:return out
        a=[p[k] for k in ids];b=[q[k] for k in ids]
        old=np.array([int(x['strict_success']) for x in a]);new=np.array([int(x['strict_success']) for x in b]);n=len(a)
        # Interval describes resampling this deterministic design's cells, not physics-repeat or target-population uncertainty.
        indices=np.random.default_rng(321217).integers(n,size=(4000,n))
        d=new-old
        out.update(reference_successes=int(old.sum()),candidate_successes=int(new.sum()),
                   favorable_pairs=int((d==1).sum()),unfavorable_pairs=int((d==-1).sum()),
                   success_change_pp=100.*float(np.mean(d)),
                   design_cell_bootstrap_success_delta_pp=[float(x) for x in 100.*np.quantile(d[indices].mean(axis=1),[.025,.975])])
        out['outcomes_reference']={c:sum(v['outcome']==c for v in a) for c in sorted({v['outcome'] for v in a})}
        out['outcomes_candidate']={c:sum(v['outcome']==c for v in b) for c in sorted({v['outcome'] for v in b})}
        out['metrics_candidate_minus_reference']={}
        for col in ('forward_mm','abs_lateral_mm','abs_yaw_change_deg','normal_force_peak_n','normal_impulse_n_s','tangential_slip_estimate_mm'):
            av=np.array([x[col] for x in a]);bv=np.array([x[col] for x in b]);delta=bv-av
            out['metrics_candidate_minus_reference'][col]={**angle_summary(delta),
                'reference_median':float(np.median(av)),'candidate_median':float(np.median(bv)),
                'design_cell_bootstrap_median_delta_ci':[float(x) for x in np.quantile(np.median(delta[indices],axis=1),[.025,.975])]}
        return out
    p=paired('rigid_flat','spring_nominal','matched_grid')
    p['subgroups']={label:paired('rigid_flat','spring_nominal','matched_grid',pred) for label,pred in (
        ('center_abs_y_0',lambda r:abs(r['cross_mm'])==0),('middle_abs_y_35',lambda r:abs(r['cross_mm'])==35),
        ('edge_abs_y_70',lambda r:abs(r['cross_mm'])==70),('speed40',lambda r:r['speed_m_s']==.04),
        ('speed60',lambda r:r['speed_m_s']==.06),('yaw0',lambda r:r['yaw_deg']==0.),('yaw20',lambda r:r['yaw_deg']!=0.))}
    ab={v:paired('rigid_flat' if v=='rigid_high_friction_proxy' else 'spring_nominal',v,'ablation')
        for v in VARIANTS if v not in ('rigid_flat','spring_nominal')}
    fine={}
    for v in ('rigid_flat','spring_nominal'):
        coarse=pick(v,'matched_grid');finer=pick(v,'half_timestep')
        if finer:
            fine[v]={'cases':len(finer),'outcome_changes':sum(coarse[k]['outcome']!=q['outcome'] for k,q in finer.items()),
                     'max_forward_change_mm':max(abs(coarse[k]['forward_mm']-q['forward_mm']) for k,q in finer.items()),
                     'max_lateral_change_mm':max(abs(coarse[k]['lateral_mm']-q['lateral_mm']) for k,q in finer.items())}
    return {'matched':p,'ablations':ab,'timestep_sensitivity':fine}


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--smoke',action='store_true',help='three repeated comparison cases + negative controls')
    parser.add_argument('--matched-only',action='store_true',help='phase the experiment: skip sensitivity variants and fine dt')
    a=parser.parse_args();time_start=monotonic();a.output.mkdir(parents=True,exist_ok=False)
    ref=stock_reference(a.output/'generated-models'/'reference')
    main_grid,ablation,fine,controls=designs(a.smoke)
    tasks=[]
    for variant in ('rigid_flat','spring_nominal'):
        tasks.extend((variant,main_grid[i:i+15],'matched_grid',.001) for i in range(0,len(main_grid),15))
        tasks.append((variant,controls,'negative_controls',.001))
        if not a.matched_only:tasks.append((variant,fine,'half_timestep',.0005))
    if not a.matched_only:
        tasks.extend((v,ablation,'ablation',.001) for v in VARIANTS if v not in ('rigid_flat','spring_nominal'))
    args=[(v,sc,a.output/'generated-models'/f'{v}-{g}-{i:02d}',ref,dt,g) for i,(v,sc,g,dt) in enumerate(tasks)]
    rows=[]; traces={};models={}
    with ProcessPoolExecutor(max_workers=max(1,a.jobs)) as pool:
        for v,g,data,paths,spec in pool.map(worker,args):
            print(f'{v} {g}: {len(data)} runs',flush=True)
            rows.extend(data)
            traces.setdefault(v+'/'+g,{}).update(paths)
            models[v]=spec
    negative=[r for r in rows if r['run_group']=='negative_controls']
    assert len(negative)==6 and all(r['outcome']=='no_tool_contact' and abs(r['forward_mm'])<1. for r in negative),negative
    assert not any(r['strict_success'] and not r['planar_criteria_met'] for r in rows)
    keys=rows[0].keys()
    with (a.output/'episodes.csv').open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader()
        w.writerows({k:(json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v) for k,v in row.items()} for row in rows)
    write(a.output/'traces.json',{'fields':['seconds','delta_x_m','delta_y_m','tool_normal_n','spring_travel_m_or_zero_when_rigid'],'traces':traces})
    write(a.output/'protocol.json',{'phase1_zip_sha256':PHASE1_ZIP,'upstream_lekiwi_reference':UPSTREAM_REF,
           'implementation_sha256':hash_at(__file__),'model_code_sha256':{n:hash_at(Path(sm.__file__).with_name(n)) for n in ('simulation.py','tool_mjcf.py','tool_profiles.json','tools.py','pushing.py')},
           'mujoco_version':m.__version__,'numpy_version':np.__version__,'fixed_start_tcp_world':ref['tcp'].tolist(),'cube_reference_center_m':ref['cube_anchor'].tolist(),
           'cube_width_mm':2e3*float(ref['cube_size'][0]),'cube_mass_kg':ref['mass'],'cube_friction':ref['cube_friction'].tolist(),
           'command_arm_pose_deg':ref['pose'],'approach_command_distance_mm':TRAVEL*1e3,'prehold_seconds':HOLD,'coast_seconds':STOP,
           'sample_timing':{'contact_and_trace':'All trace fields and first contact use step start (step number - 1) * dt.',
                            'slip':'Every 5 ms on the original selected steps, using step-start qvel, Jacobians and load.',
                            'spring_summary':'Travel peaks and time near the limit use post-step qpos.'},
           'thresholds':{'forward_goal_mm':X_GOAL*1e3,'maximum_final_cross_track_mm':Y_LIMIT*1e3,'signal_force_n':LOAD},
           'friction_law':'Configured MuJoCo contact coefficients; actual tool contact friction recorded per episode. No measured materials.',
           'models':models,'scenarios_before_runs':[asdict(s) for s in main_grid],
           'ablation_case_ids':[s.id for s in ablation],'timestep_case_ids':[s.id for s in fine],
           'same_conditions':'Matched shared joint pose/velocity, object position/orientation/mass/size/friction, gravity, control mapping, unmodified model assets. No post-start edits or external forces.',
           'runtime_s':round(monotonic()-time_start,3)})
    result={'data_scope':'Educational simulation only; no comparison to real sensors, material, durability, force limits or vehicle/hardware operation.',
            'reported_uncertainty':'Resampling deterministic grid cells (fixed seed), design sensitivity only; not repeat noise or population/hardware confidence.',
            'rows':len(rows),'negative_controls':len(negative),**stats(rows)}
    write(a.output/'summary.json',result)
    print(json.dumps({k:result['matched'][k] for k in ('cases','reference_successes','candidate_successes','favorable_pairs','unfavorable_pairs')},ensure_ascii=False))

if __name__=='__main__':main()
