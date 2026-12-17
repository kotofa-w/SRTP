"""Exploratory same-control swivel and shallow concave simulated face concepts only.
Keep these outside production profiles. Use the paired baseline from the main study.
"""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
from importlib.util import module_from_spec,spec_from_file_location
import json
from math import atan2,hypot,cos,sin
from pathlib import Path
import sys
from unittest.mock import patch
from xml.etree import ElementTree as ET

import mujoco as m
import numpy as np
from srtp_lekiwi import simulation as sm,tools

bridge=spec_from_file_location('srtp_phase2_study',Path(__file__).with_name('check-lekiwi-effector-study.py'))
study=module_from_spec(bridge);sys.modules[bridge.name]=study;bridge.loader.exec_module(study)
SW=((-.25,.25),.30,.012)
FACET=(.52,.003)
JOINT='Exploratory_Passive_Swivel'
BASE='Exploratory_Swivel_Mount'

def vec(values):return ' '.join(str(float(v)) for v in values)
def readvec(node,key):return np.array([float(v) for v in node.get(key).split()])


def install_variant(original,kind):
    def install(robot,folder,tool):
        rp=original(robot,folder,tool)
        arm_path=Path(ET.parse(rp).find("asset/model[@name='so_arm100']").get('file'))
        arm=ET.parse(arm_path);stock=arm.find(".//body[@name='PushPlate']")
        inertial=stock.find('inertial');face=stock.find("geom[@name='push_face']");site=stock.find("site[@name='srtp_tool_tcp']")
        center=readvec(face,'pos');extent=2.*readvec(face,'size');axes=readvec(face,'xyaxes').reshape(2,3)
        base=np.column_stack([*axes,np.cross(*axes)])
        if kind=='swivel':
            # Mass and principal inertias at rest are conserved. Centre-mounted yaw spring is not actuated.
            stock.set('name',BASE)
            for elm in (face,site):stock.remove(elm)
            angle,k,c=SW
            moving=ET.SubElement(stock,'body',name='PushPlate',pos=vec(center),xyaxes=face.get('xyaxes'))
            ET.SubElement(moving,'joint',name=JOINT,type='hinge',axis='0 0 1',limited='true',
                          range=vec(angle),ref='0',springref='0',stiffness=str(k),damping=str(c),
                          frictionloss='0',armature='0',solreflimit='.002 1',solimplimit='.995 .999 .0002')
            mov_mass=float(inertial.get('mass'))*.75
            ET.SubElement(moving,'inertial',mass=str(mov_mass),pos='0 0 0',diaginertia=vec(readvec(inertial,'diaginertia')*.75))
            inertial.set('mass',str(float(inertial.get('mass'))*.25));inertial.set('diaginertia',vec(readvec(inertial,'diaginertia')*.25))
            tcp=base.T@(readvec(site,'pos')-center)
            face.set('pos','0 0 0');face.set('xyaxes','1 0 0 0 1 0');moving.append(face)
            site.set('pos',vec(tcp));site.set('xyaxes','1 0 0 0 1 0');moving.append(site)
        elif kind=='concave':
            fraction,depth=FACET
            t,w,h=extent; central=w*fraction; run=(w-central)/2.
            template=deepcopy(face)
            face.set('size',vec((t/2.,central/2.,h/2.)))
            for side,name in ((-1,'left'),(1,'right')):
                wing=deepcopy(template);wing.set('name','concept_wing_'+name)
                angle=-side*atan2(depth,run)
                rz=np.array([[cos(angle),-sin(angle),0.],[sin(angle),cos(angle),0.],[0.,0.,1.]])
                ax=base@rz
                wing.set('xyaxes',vec(np.r_[ax[:,0],ax[:,1]]))
                wing.set('pos',vec(center+base@np.array([depth/2.,side*(central/2.+run/2.),0.])))
                wing.set('size',vec([t/2.,hypot(depth,run)/2.+.00005,h/2.]))
                stock.append(wing)
        else:raise ValueError(kind)
        arm.write(arm_path)
        return rp
    return install


def check_swivel(s):
    model,d=s.model,m.MjData(s.model)
    jo=model.joint(JOINT).id
    assert not any(model.actuator_trnid[i,0]==jo for i in range(model.nu))
    q,v=int(model.jnt_qposadr[jo]),int(model.jnt_dofadr[jo]); limit,k,c=SW
    np.testing.assert_allclose(model.jnt_range[jo],limit,atol=1e-12,rtol=0)
    out=[]
    for a,b in ((-.10,.09),(.10,-.09),(.04,.20)):
        m.mj_resetData(model,d);d.qpos[q]=a;d.qvel[v]=b;m.mj_forward(model,d)
        force=float(d.qfrc_passive[v]); np.testing.assert_allclose(force,-k*a-c*b,atol=3e-10,rtol=0)
        out.append(dict(angle_rad=a,rate_rad_s=b,passive_torque_nm=force))
    return q,out


def measure(job):
    kind,path,scenes,reference=job
    nominal=tools.configure_tool('plate')
    modern=tools.configure_tool('plate',profile_updates={'inertia_kg_m2':list(nominal.effective_inertia_kg_m2)})
    with patch.object(sm,'install_tool',install_variant(sm.install_tool,kind)):
        sim=sm.Simulation(path,tool=modern)
    model=sim.model
    found={str(model.geom(g).name):model.geom_size[g].tolist() for g in range(model.ngeom)
           if model.geom_bodyid[g]==sim.tool_body and model.geom_contype[g]}
    mass=float(model.body_mass[sim.tool_body]);address=tests=None
    if kind=='swivel':
        address,tests=check_swivel(sim)
        mass+=float(model.body_mass[model.body(BASE).id]);assert set(found)=={'push_face'}
    else:assert set(found)=={'push_face','concept_wing_left','concept_wing_right'}
    np.testing.assert_allclose(mass,nominal.mass_kg,atol=1e-11,rtol=0)
    rows=[]
    for sc in scenes:
        angle_max=0.;original=m.mj_step
        def wrapped(*args,**kwargs):
            nonlocal angle_max
            original(*args,**kwargs)
            angle_max=max(angle_max,abs(float(sim.data.qpos[address])))
        if address is not None:
            with patch.object(m,'mj_step',wrapped):row,_=study.one(sim,sc,reference)
        else:row,_=study.one(sim,sc,reference)
        row.update(variant=kind,maximum_swivel_deg=float(np.degrees(angle_max)) if address is not None else None)
        rows.append(row)
    if address is not None:
        assert max(row['maximum_swivel_deg'] for row in rows)>.1
    return kind,rows,{'nominal_total_mass_kg':mass,'contact_geoms_half_axis_m':found,
        'passive_hinge_proof':tests,'phase1_controller_unchanged':True,'standalone_generated_mjcf_only':True}


def compare(rows,baseline):
    ids=[r['id'] for r in rows]; p={r['id']:r for r in baseline if r['variant']=='rigid_flat' and r['run_group']=='matched_grid'}
    assert len(ids)==len(set(ids)) and set(ids)<=p.keys()
    actual=[a['strict_success'] for a in rows]; ref=[p[i]['strict_success']=='True' for i in ids]
    force_delta=[r['normal_force_peak_n']-float(p[r['id']]['normal_force_peak_n']) for r in rows]
    max_force=max(r['normal_force_peak_n'] for r in rows)
    cross_delta=[r['abs_lateral_mm']-float(p[r['id']]['abs_lateral_mm']) for r in rows]
    return dict(paired_cases=len(ids),rigid_successes=sum(ref),concept_successes=sum(actual),
                changes_up=sum(a and not b for a,b in zip(actual,ref)),changes_down=sum(b and not a for a,b in zip(actual,ref)),
                median_normal_peak_force_delta_n=float(np.median(force_delta)),concept_max_peak_force_n=max_force,
                median_absolute_lateral_delta_mm=float(np.median(cross_delta)),concept_outcomes=dict(Counter(r['outcome'] for r in rows)))


def main():
    arg=argparse.ArgumentParser(description=__doc__);arg.add_argument('--output',type=Path,required=True);arg.add_argument('--baseline',type=Path,required=True);arg.add_argument('--jobs',type=int,default=2);a=arg.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    ref=study.stock_reference(a.output/'generated-models'/'reference')
    grid,*_=study.designs(False)
    # Predesign: x=0mm, y=0 or ±70mm, every yaw and both speeds. Compare exactly these 18 cells, never select on outcome.
    scenes=[sc for sc in grid if sc.gap_mm==0. and abs(sc.cross_mm) in (0.,70.)];assert len(scenes)==18
    variant_dirs=[(v,a.output/'generated-models'/v,scenes,ref) for v in ('swivel','concave')]
    with ProcessPoolExecutor(max_workers=max(1,a.jobs)) as pool:
        found=list(pool.map(measure,variant_dirs))
    rows={kind:vals for kind,vals,_ in found};meta={kind:v for kind,_,v in found}
    study.write(a.output/'concept_episodes.json',rows)
    with a.baseline.open(encoding='utf-8') as f:baseline=list(csv.DictReader(f))
    summary={'scope':'Exploratory simulation-only prototypes: not Phase II main comparison, products, CAD or tested hardware.',
             'base_episodes_sha256':study.hash_at(a.baseline),'source_sha256':study.hash_at(__file__),
             'study_source_sha256':study.hash_at(study.__file__),'mujoco':m.__version__,
             'matched_cell_ids':[s.id for s in scenes],
             'swivel':{'parameters_unmeasured':{'angle_limit_rad':SW[0],'torsion_k_nm_rad':SW[1],'torsion_c_nm_s_rad':SW[2]},
                       'max_actuated_by_contact_only_deg':max(x['maximum_swivel_deg'] for x in rows['swivel']),
                       'model_checks':meta['swivel'],'observed':compare(rows['swivel'],baseline)},
             'concave':{'parameters_unmeasured':{'nominal_center_fraction_of_total_span':FACET[0],'nominal_lip_depth_m':FACET[1]},
                        'warning':'Three slightly overlapping convex facets approximate one shallow face; seam/shape can alter contact constraints.',
                        'model_checks':meta['concave'],'observed':compare(rows['concave'],baseline)}}
    study.write(a.output/'concept_summary.json',summary);print(json.dumps({k:summary[k]['observed'] for k in ('swivel','concave')},ensure_ascii=False))

if __name__=='__main__':main()
