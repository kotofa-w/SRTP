"""Opt-in full-frame EGL/CPU pacing qualification for an observer, never a controller."""
from argparse import ArgumentParser
from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from xml.etree import ElementTree as ET

import cv2
import mujoco
import numpy as np

from .push_tasks import run_case
from .simulation import Simulation
from .vision_benchmark import (CORNERS,CUBE_M,FLOOR_Z,INK_Z,MARKER_ID,MARKER_M,
                               Pinhole,Pose,RenderRig,Tracker,pose_error)
from .vision_contact import CAMERA_XYZ, Retreat, planar_gap_mm, rgb_png, write_json
from .vision_contact_shadow import (GAP_MM, MAX_AGE_NS, PHYSICS_ARRAYS, WINDOWS_S, Consumer, Shadow)

PROTOCOL = 'srtp-shadow-opt-7p5hz-isolated-v5'
RATE_HZ = 7.5
MARGINS=(1.,1.15,1.3,1.5,1.8)
PILOT = 31
HELD = (71,83)
PROFILES = {
    'reference': (640,480,None,None),
    'full-2': (640,480,2,None),
    'medium-2': (480,360,2,None),
    'small-2': (320,240,2,None),
    'full-no-msaa': (640,480,2,0),
    'full-no-msaa-4': (640,480,4,0),
    'full-floor-planar-4': (640,480,4,0),
    'raster560-floor-isolated-4': (560,420,4,0),
    'full-two-msaa': (640,480,2,2),
    'medium-no-msaa': (480,360,2,0),
}
CANDIDATES = ('raster560-floor-isolated-4',)
LIMITS = {
    'known_steady_min': .8, 'overrun_rate_max': .1, 'age_max_ms': 300,
    'position_p95_mm_max': 2.5, 'yaw_p95_deg_max': 2., 'paired_detection_min': .95,
    'paired_position_degradation_mm_max': 1., 'paired_yaw_degradation_deg_max': 1.5,
    'contact_balanced_min': .9, 'contact_each_recall_min': .85
}


def truth_pose(q, start):
    x,y,_,w,qx,qy,qz=q[start:start+7]
    yaw=np.arctan2(2*(w*qz+qx*qy),1-2*(qy*qy+qz*qz))
    return Pose(float(x),float(y),float(yaw))


def address(model):
    return int(model.jnt_qposadr[model.body_jntadr[model.body('object').id]])


def in_steady(sim_s):
    s=round(sim_s,3)
    return 1.<=s<=18.4 and not any(start<=s<end+.4 for start,end in WINDOWS_S)


def p95(values):
    return float(np.percentile(values,95)) if len(values) else None


def render_scene(scene, output, samples):
    # This edits a private render XML only. Simulation has already loaded its
    # original models; no pose, forces, or action ever flow back from this copy.
    if samples is None:
        return scene
    root=ET.parse(scene).getroot()
    visual=root.find('visual')
    if visual is None:
        visual=ET.SubElement(root,'visual')
    quality=visual.find('quality')
    if quality is None:
        quality=ET.SubElement(visual,'quality')
    quality.set('offsamples',str(samples))
    target=output/'vision-only-scene.xml'
    ET.ElementTree(root).write(target)
    return target


class MarginConsumer(Consumer):
    # Feed only a normalized copy to the tested old state/timing gate. Raw
    # geometry in every completed-job log remains in physical millimeters.
    def __init__(self, margin_mm):
        super().__init__()
        if margin_mm not in MARGINS:
            raise ValueError('Margin must be from the frozen pilot grid')
        self.margin_mm=margin_mm

    def accept(self, result, now_ns):
        if result is not None and result.gap_mm is not None:
            result=replace(result,gap_mm=result.gap_mm*GAP_MM/self.margin_mm)
        return super().accept(result,now_ns)


class DirectFloorTracker(Tracker):
    """Same established upright-plane branch, without running a discarded tilt fit."""
    def estimate(self,rgb,calibration):
        uv=self._detect(rgb,calibration.pinhole).get(MARKER_ID)
        if uv is None:
            return None
        transform=calibration.T_world_camera
        centre=transform[:3,3]
        rays=np.linalg.solve(calibration.pinhole.K,np.c_[uv,np.ones(4)].T).T @ transform[:3,:3].T
        if np.any(rays[:,2]>=-1e-9):
            return None
        scale=(FLOOR_Z+CUBE_M+INK_Z-centre[2])/rays[:,2]
        xy=centre[:2]+rays[:,:2]*scale[:,None]
        sides=np.linalg.norm(np.roll(xy,-1,axis=0)-xy,axis=1)
        if not np.isfinite(xy).all() or np.max(abs(sides/MARKER_M-1))>.15:
            return None
        a=np.sum(CORNERS*xy)
        b=np.sum(CORNERS[:,0]*xy[:,1]-CORNERS[:,1]*xy[:,0])
        return Pose(*map(float,xy.mean(axis=0)),float(np.arctan2(b,a)))


class ProfileShadow(Shadow):
    """Same causal queue/consumer as prior wave; only opt-in image geometry and logs."""

    def __init__(self,output,profile,margin_mm):
        super().__init__(output,10)
        self.rate=RATE_HZ
        self.stride=int(30/RATE_HZ)
        self.consumer=MarginConsumer(margin_mm)
        w,h,threads,samples=PROFILES[profile]
        if (str(threads) if threads is not None else None) != os.environ.get('LP_NUM_THREADS'):
            raise ValueError('LP_NUM_THREADS must match the profile before EGL is loaded')
        self.pinhole=Pinhole(w,h)
        self.samples=samples
        self.floor_planar=profile in ('full-floor-planar-4','raster560-floor-isolated-4')
        self.render_affinity=None
        self.consumer_affinity=None
        if profile=='raster560-floor-isolated-4':
            if not hasattr(os,'sched_getaffinity'):
                raise RuntimeError('This experimental profile requires Linux CPU affinity')
            eligible=sorted(os.sched_getaffinity(0))
            if len(eligible)<5:
                raise RuntimeError('This experimental profile needs five available logical CPUs')
            self.consumer_affinity=set(eligible[:1])
            self.render_affinity=set(eligible[1:5])
            os.sched_setaffinity(0,self.consumer_affinity)

    def observe(self, sim, frame, sample):
        # Snapshot times originate from the 1 ms integrator. Normalize binary
        # roundoff at e.g. 15.000s before selecting instrumentation's mask.
        super().observe(sim,frame,{**sample,'timestamp':round(float(sample['timestamp']),3)})

    def _work(self,initialized_qpos,width):
        rig=None
        try:
            if self.render_affinity is not None:
                os.sched_setaffinity(0,self.render_affinity)
            scene=render_scene(self.output/'simulation/model/scene.xml',self.output,self.samples)
            rig=RenderRig(scene,self.pinhole,camera_xyz=CAMERA_XYZ)
            tracker=DirectFloorTracker() if self.floor_planar else Tracker()
            calibration_rgb=rig.render(initialized_qpos)
            cal=tracker.calibrate(calibration_rgb,rig.pinhole)
            rgb_png(self.output/'calibration.png',calibration_rgb)
            self.calibration_rms_px=cal.rms_px
            self.actual_samples=int(rig.model.vis.quality.offsamples)
            if self.samples is not None and self.actual_samples!=self.samples:
                raise ValueError('Renderer did not select requested offscreen samples')
            self.worker_ready.set()
            while True:
                job=self.mail.next_job()
                if job is None:
                    break
                started=perf_counter_ns()
                rgb=rig.render(job.qpos,occluded=job.mask)
                rendered=perf_counter_ns()
                pose=tracker.estimate(rgb,cal)
                gap=planar_gap_mm(pose,job.tcp,width)
                done=perf_counter_ns()
                result=self.mail.publish(job,started,rendered,done,gap)
                self.completions.append({'sample':job.sample,'worker_start_ns':result.worker_start_ns,
                                         'rendered_ns':result.rendered_ns,
                                         'detection_done_ns':result.detection_done_ns,
                                         'available_ns':result.available_ns,'gap_mm':result.gap_mm,
                                         'detected':pose is not None,
                                         'pose':None if pose is None else asdict(pose)})
                category=('masked' if job.mask else 'visible','detected' if pose else 'missing')
                if category not in self.image_saved:
                    rgb_png(self.output/('sample-'+str(job.sample)+'-'+'-'.join(category)+'.png'),rgb)
                    self.image_saved.add(category)
        except Exception as e:
            self.worker_error=e
        finally:
            if rig is not None:
                rig.close()
            self.mail.stop()
            self.worker_ready.set()


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def trajectory_identity(base,candidate):
    with np.load(base/'telemetry.npz',allow_pickle=False) as a, np.load(candidate/'telemetry.npz',allow_pickle=False) as b:
        return {k:a[k].shape==b[k].shape and a[k].tobytes()==b[k].tobytes() for k in PHYSICS_ARRAYS}


def fairness(trace_input,margin_mm):
    """Evaluate every processed image after collection, using actual simultaneous cube truth."""
    run=Path(trace_input)
    model=mujoco.MjModel.from_xml_path(str(run/'simulation/model/scene.xml'))
    start=address(model)
    jobs=jsonl(run/'scheduled-jobs.jsonl')
    ticks=jsonl(run/'consumer-ticks.jsonl')
    if [t['frame'] for t in ticks]!=list(range(len(ticks))):
        raise ValueError('Non-contiguous tick clock')
    by_index={j['sample']:j for j in jobs}
    received=[t['result_sample'] for t in ticks if t['result_sample'] is not None]
    if received!=sorted(set(received)):
        raise ValueError('Non-monotonic source order')
    pose_stats=[]
    contact={'tp':0,'tn':0,'fp':0,'fn':0}
    ablation=contact.copy()
    mask_false_contact=0
    valid_source_ns=None
    tick_faults=[]
    with np.load(run/'simulation/telemetry.npz',allow_pickle=False) as meta:
        for t in ticks:
            n=t['result_sample']
            if t['reason']=='expired_without_result':
                valid_source_ns=None
            if n is not None:
                j=by_index[n]; pl=j['payload']
                if not (j['capture_ns']<=j['submit_ns']<=pl['worker_start_ns']<=pl['rendered_ns']
                        <=pl['detection_done_ns']<=pl['available_ns']<=t['received_ns']):
                    tick_faults.append((t['frame'],'invalid or future result'))
                if t['accepted_age_ns'] is not None:
                    valid_source_ns=j['capture_ns']
                    if not (0<=t['accepted_age_ns']<=MAX_AGE_NS) or t['received_ns']-valid_source_ns!=t['accepted_age_ns']:
                        tick_faults.append((t['frame'],'bad accepted result age'))
                    if j['mask']:
                        tick_faults.append((t['frame'],'pose accepted from deliberately blocked target'))
                    q=meta['qpos'][j['frame']]
                    truth=truth_pose(q,start)
                    estimate=Pose(**pl['pose'])
                    pose_stats.append(pose_error(estimate,truth))
                    pred=pl['gap_mm']<=margin_mm
                    conf={ (True,True):'tp',(True,False):'fp',(False,True):'fn',(False,False):'tn' }
                    contact[conf[(bool(pred),j['truth_force_contact'])]]+=1
                    ablation[conf[(bool(pl['gap_mm']<=GAP_MM),j['truth_force_contact'])]]+=1
                    mask_false_contact+=int(j['mask'] and pred and not j['truth_force_contact'])
                else:
                    valid_source_ns=None
                    if t['online_state'] is not None:
                        tick_faults.append((t['frame'],'state leaked from rejected input'))
            if t['online_state'] is not None and (valid_source_ns is None or t['received_ns']-valid_source_ns>MAX_AGE_NS):
                tick_faults.append((t['frame'],'state held past max age'))
    a=np.asarray(pose_stats).reshape(-1,2)
    recalls=[contact['tp']/(contact['tp']+contact['fn']) if contact['tp']+contact['fn'] else None,
             contact['tn']/(contact['tn']+contact['fp']) if contact['tn']+contact['fp'] else None]
    masked=[]
    for begin,end in WINDOWS_S:
        subset=[t for t in ticks if begin<=round(t['sim_s'],3)<end]
        if not subset:
            raise ValueError('No in-window tick')
        first=next((t for t in subset if t['online_state'] is None),None)
        delay=None if first is None else (first['received_ns']-subset[0]['received_ns'])/1e6
        masked.append({'begin_sim_s':begin,'end_sim_s':end,'first_unknown_delay_ms':delay,
                       'known_after_first_unknown':None if first is None else sum(
                           t['online_state'] is not None and t['frame']>first['frame'] for t in subset)})
    steady=[row for row in ticks if in_steady(row['sim_s'])]
    return {'accepted_clear_pose_frames':len(a),'position_p95_mm':p95(a[:,0]),'yaw_p95_deg':p95(a[:,1]),
            'accepted_contact_counts':contact,'same_images_ablation_fixed_1mm':ablation,
            'masked_false_contact':mask_false_contact,'contact_recall':recalls,
            'contact_balanced_accuracy':sum(recalls)/2 if all(x is not None for x in recalls) else None,
            'startup_exclusion_s':1.,'last_steady_s':18.4,'post_mask_clear_exclusion_s':.4,
            'steady_clear_n':len(steady),'steady_known_n':sum(t['online_state'] is not None for t in steady),
            'tick_faults':tick_faults,'mask_unknown_latency':masked,
            'source_deadline_receipts_monotonic':True}


def claim_gate(result, paired):
    rel=paired['p95_delta_candidate_vs_reference']
    x=result['quality']
    sufficient=lambda y,cap:y is not None and y<=cap
    return {
        'bit_exact_physics':all(result['physics'].values()),
        'causal_valid_time':not x['tick_faults'],
        'clear_known_coverage':x['steady_known_n']/x['steady_clear_n']>=LIMITS['known_steady_min'],
        'few_scheduler_overruns':result['timed']['tick_over_one_nominal_period']/result['timed']['tick_n']<=LIMITS['overrun_rate_max'],
        'mask_unknown_cap':all(sufficient(g['first_unknown_delay_ms'],LIMITS['age_max_ms']) and
                               g['known_after_first_unknown']==0 for g in x['mask_unknown_latency']),
        'pose_absolute':sufficient(x['position_p95_mm'],LIMITS['position_p95_mm_max']) and
                        sufficient(x['yaw_p95_deg'],LIMITS['yaw_p95_deg_max']),
        'pose_paired':rel is not None and rel[0]<=LIMITS['paired_position_degradation_mm_max'] and
                      rel[1]<=LIMITS['paired_yaw_degradation_deg_max'] and
                      paired['candidate_detected']/paired['attempts']>=LIMITS['paired_detection_min'] and
                      paired['reference_detected']/paired['attempts']>=LIMITS['paired_detection_min'],
        'contact_balanced_and_classwise':x['contact_balanced_accuracy'] is not None and
             x['contact_balanced_accuracy']>=LIMITS['contact_balanced_min'] and
             all(z>=LIMITS['contact_each_recall_min'] for z in x['contact_recall'])
    }


def reference_episode(output,seed):
    run_case('T5',output,tool='plate',seed=seed,controller_factory=Retreat)


def run_one(out,base,seed,profile,margin_mm):
    out.mkdir(parents=True,exist_ok=False)
    cv2.setNumThreads(1)
    observer=ProfileShadow(out,profile,margin_mm)
    try:
        run_case('T5',out/'simulation',tool='plate',seed=seed,
                 controller_factory=Retreat,observer=observer.observe)
    finally:
        observer.close()
    timed=observer.finish()
    scored={'protocol':PROTOCOL,'seed':seed,'profile':profile,'timed':timed,
            'render_profile':{'size_px':list(PROFILES[profile][:2]),'llvmpipe_threads_setting':PROFILES[profile][2],
                              'requested_backend':os.environ.get('MUJOCO_GL','egl'),
                              'actual_model_egl_offsamples':observer.actual_samples,'floor_planar':observer.floor_planar,
                              'consumer_pinned_cpus':0 if observer.consumer_affinity is None else len(observer.consumer_affinity),
                              'render_pinned_cpus':0 if observer.render_affinity is None else len(observer.render_affinity)},
            'gap_margin_mm':margin_mm,'quality':fairness(out,margin_mm),'physics':trajectory_identity(base,out/'simulation')}
    write_json(out/'qualified.json',scored)


def paired_product(out,base,profile):
    """Same known full frames across profiles, independent of queue starvation."""
    cv2.setNumThreads(1)
    w,h,_,samples=PROFILES[profile]
    scene_dir=out.parent/(profile+'-scene')
    scene_dir.mkdir()
    scene=render_scene(base/'model/scene.xml',scene_dir,samples)
    rig=RenderRig(scene,Pinhole(w,h),camera_xyz=CAMERA_XYZ)
    start=address(rig.model)
    tracker=DirectFloorTracker() if profile in ('full-floor-planar-4','raster560-floor-isolated-4') else Tracker()
    rows=[]
    try:
        with np.load(base/'telemetry.npz',allow_pickle=False) as telemetry:
            cal=tracker.calibrate(rig.render(telemetry['qpos'][0]),rig.pinhole)
            for i in range(0,len(telemetry['qpos']),12):
                q=telemetry['qpos'][i]
                rgb=rig.render(q)
                r=tracker.estimate(rgb,cal)
                rows.append(dict(frame=i,errors=None if r is None else pose_error(r,truth_pose(q,start))))
    finally:
        rig.close()
    write_json(out,{'profile':profile,'sampling':'every 12th saved physics frame (unmasked)',
                    'calibration_rms_px':cal.rms_px,'frames':rows,
                    'size_px':[w,h],'requested_multisamples':samples})


def compare_pairs(ref,candidate):
    if [r['frame'] for r in ref['frames']]!=[r['frame'] for r in candidate['frames']]:
        raise ValueError('Paired source IDs differ')
    matched=[(a['errors'],b['errors']) for a,b in zip(ref['frames'],candidate['frames'])
             if a['errors'] is not None and b['errors'] is not None]
    if matched:
        arr=np.asarray(matched)
        rp=np.percentile(arr[:,0],95,axis=0)
        cp=np.percentile(arr[:,1],95,axis=0)
        rp,cp,delta=rp.tolist(),cp.tolist(),(cp-rp).tolist()
    else:
        rp=cp=delta=None
    return {'attempts':len(ref['frames']),
            'reference_detected':sum(r['errors'] is not None for r in ref['frames']),
            'candidate_detected':sum(r['errors'] is not None for r in candidate['frames']),
            'paired_both_detected':len(matched),'reference_p95_position_mm_yaw_deg':rp,
            'candidate_p95_position_mm_yaw_deg':cp,'p95_delta_candidate_vs_reference':delta}


def call(mode,profile,out,base,seed,margin_mm):
    env=os.environ.copy()
    # EGL on Dot Cloud; an isolated WSL host can declare OSMesa explicitly.
    backend=os.environ.get('MUJOCO_GL','egl')
    if backend not in ('egl','osmesa'):
        raise ValueError('Select offscreen MUJOCO_GL=egl or osmesa before launching')
    env['MUJOCO_GL']=backend
    width,height,threads,samples=PROFILES[profile]
    if threads is None:
        env.pop('LP_NUM_THREADS',None)
    else:
        env['LP_NUM_THREADS']=str(threads)
    proc=subprocess.run([sys.executable,'-m',__spec__.name,mode,'--profile',profile,'--output',str(out),
                          '--baseline',str(base),'--seed',str(seed),'--margin-mm',str(margin_mm)],env=env,check=False)
    if proc.returncode:
        raise RuntimeError(f'Child process for {profile} returned {proc.returncode}')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def assess(root,seed,selected,margin_mm):
    root.mkdir(parents=True,exist_ok=False)
    base=root/'no-observer'
    reference_episode(base,seed)
    profiles=list(dict.fromkeys(('reference',*selected)))
    if seed%2==1 and seed in HELD and seed==HELD[1]:
        profiles.reverse()
    actual={}
    for profile in profiles:
        try:
            call('timed',profile,root/profile,base,seed,1. if profile=='reference' else margin_mm)
            call('pair',profile,root/(profile+'-pair.json'),base,seed,margin_mm)
            actual[profile]=read(root/profile/'qualified.json')
        except RuntimeError as e:
            if seed in HELD or profile=='reference':
                raise
            actual[profile]={'error':str(e)}
    ref=read(root/'reference-pair.json')
    for profile,row in actual.items():
        if 'error' in row:
            continue
        row['paired_source_quality']=compare_pairs(ref,read(root/(profile+'-pair.json')))
        row['passes']=claim_gate(row,row['paired_source_quality'])
    return actual



def study_margin(source):
    metadata=read(source/'qualified.json')
    if metadata['seed']!=PILOT or metadata['profile']!='full-no-msaa-4':
        raise ValueError('Margin grid fits only the matching earlier 6 Hz pilot seed')
    data=jsonl(source/'scheduled-jobs.jsonl')
    telemetry=source/'simulation/telemetry.npz'
    sampled=[row for row in data if row['status']=='valid' and not row['mask']]
    measurements=[]
    with TemporaryDirectory(prefix='srtp-planar-pilot-') as tmp, np.load(telemetry,allow_pickle=False) as saved:
        temp=Path(tmp)
        physics=Simulation(temp/'physics',tool='plate')
        rig=RenderRig(render_scene(temp/'physics/scene.xml',temp,0),Pinhole(560,420),camera_xyz=CAMERA_XYZ)
        tracker=DirectFloorTracker()
        tracker_cv=tracker.calibrate(rig.render(saved['qpos'][0]),rig.pinhole)
        try:
            for source_row in sampled:
                f=source_row['frame']
                q=saved['qpos'][f]
                pose=tracker.estimate(rig.render(q),tracker_cv)
                physics.data.qpos[:]=q
                physics.data.qvel[:]=saved['qvel'][f]
                mujoco.mj_forward(physics.model,physics.data)
                gap=planar_gap_mm(pose,physics.tcp_pose(),physics.tool.width_m)
                measurements.append({'frame':f,'raw_gap_mm':gap,'truth_force_contact':source_row['truth_force_contact']})
        finally:
            rig.close()
    chosen=None
    table=[]
    for margin in MARGINS:
        a,b,c,d=(0,0,0,0)  # TP, TN, FP, FN
        for row in measurements:
            if row['raw_gap_mm'] is None:
                continue
            truth=row['truth_force_contact']
            predicted=row['raw_gap_mm']<=margin
            a+=int(predicted and truth);b+=int(not predicted and not truth)
            c+=int(predicted and not truth);d+=int(not predicted and truth)
        if not (a+d and b+c):
            raise ValueError('Margin calibration requires both truth classes')
        recalls=[a/(a+d),b/(b+c)]
        balanced=sum(recalls)/2
        table.append({'margin_mm':margin,'tp':a,'tn':b,'fp':c,'fn':d,
                      'recalls':recalls,'balanced_accuracy':balanced})
        if chosen is None and balanced>=.92 and min(recalls)>=.90:
            chosen=margin
    return {'seed':PILOT,'source':'560x420 floor re-render of clear accepted earlier 6 Hz cap4 pilot frames only',
            'raw_jobs_sha256':hashlib.sha256((source/'scheduled-jobs.jsonl').read_bytes()).hexdigest(),
            'prior_metadata_sha256':hashlib.sha256((source/'qualified.json').read_bytes()).hexdigest(),
            'source_telemetry_sha256':hashlib.sha256(telemetry.read_bytes()).hexdigest(),
            'flat_measurements':measurements,'selected_margin_mm':chosen,'grid':table}

def main():
    p=ArgumentParser(description=__doc__)
    sp=p.add_subparsers(dest='mode',required=True)
    for cmd in ('pilot','holdout','timed','pair'):
        child=sp.add_parser(cmd)
        child.add_argument('--output',type=Path,required=True)
        if cmd in ('timed','pair'):
            child.add_argument('--profile',choices=PROFILES,required=True)
            child.add_argument('--baseline',type=Path,required=True)
            child.add_argument('--seed',type=int,required=True)
            child.add_argument('--margin-mm',type=float,required=True)
        if cmd=='pilot':
            child.add_argument('--calibration-run',type=Path,required=True)
        if cmd=='holdout':
            child.add_argument('--freeze',type=Path,required=True)
    a=p.parse_args()
    output=a.output.resolve()
    if a.mode=='timed':
        run_one(output,a.baseline.resolve(),a.seed,a.profile,a.margin_mm)
    elif a.mode=='pair':
        paired_product(output,a.baseline.resolve(),a.profile)
    elif a.mode=='pilot':
        calibration=study_margin(a.calibration_run.resolve())
        margin=calibration['selected_margin_mm']
        if margin is None:
            raise ValueError('No pilot margin met the preregistered classwise criterion')
        actual=assess(output,PILOT,CANDIDATES,margin)
        selected=next((name for name in CANDIDATES if all(actual[name].get('passes',{'error':False}).values())),None)
        write_json(output/'pilot-report.json',{'protocol':PROTOCOL,'seed':PILOT,'margin_calibration':calibration,'results':actual})
        write_json(output/'freeze.json',{'protocol':PROTOCOL,'seed':PILOT,'heldout_seeds':HELD,'rate_hz':RATE_HZ,'margin_mm':margin,
                   'selected':selected,'limits':LIMITS,'profile':None if selected is None else PROFILES[selected],
                   'selection_order':CANDIDATES,
                   'pilot_report_sha256':hashlib.sha256((output/'pilot-report.json').read_bytes()).hexdigest()})
    else:
        freeze=a.freeze.resolve()
        x=read(freeze)
        if (x['protocol']!=PROTOCOL or x['seed']!=PILOT or x['heldout_seeds']!=list(HELD) or
            x['limits']!=LIMITS or x['selected'] not in CANDIDATES or
            x['rate_hz']!=RATE_HZ or x['margin_mm'] not in MARGINS or
            x['profile']!=list(PROFILES[x['selected']]) or x['selection_order']!=list(CANDIDATES) or
            x['pilot_report_sha256']!=hashlib.sha256((freeze.parent/'pilot-report.json').read_bytes()).hexdigest()):
            raise ValueError('Need exact frozen qualified pilot before accessing held-out seeds')
        report=read(freeze.parent/'pilot-report.json')
        expected=next((n for n in CANDIDATES if all(report['results'][n].get('passes',{'error':False}).values())),None)
        if expected!=x['selected'] or x['margin_mm']!=report['margin_calibration']['selected_margin_mm']:
            raise ValueError('Frozen profile and margin must match the predeclared pilot-only choices')
        output.mkdir(parents=True,exist_ok=False)
        results={s:assess(output/f'seed-{s}',s,[x['selected']],x['margin_mm']) for s in HELD}
        write_json(output/'summary.json',{'protocol':PROTOCOL,'limits':LIMITS,'selected':x['selected'],
            'freeze_sha256':hashlib.sha256(freeze.read_bytes()).hexdigest(),'rate_hz':RATE_HZ,
            'margin_mm':x['margin_mm'],'seeds':HELD,'results':results,
            'qualified':all(all(result[x['selected']]['passes'].values()) for result in results.values())})


if __name__=='__main__':
    main()
