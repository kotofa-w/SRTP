"""Clock-paced, non-actuating visual shadow monitor on a scripted MuJoCo T5 episode."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Condition, Event, Thread
from time import perf_counter_ns, sleep
import json

import cv2
import mujoco
import numpy as np

from .push_tasks import run_case
from .vision_benchmark import RenderRig, Tracker
from .vision_contact import (CAMERA_XYZ, FORCE_THRESHOLD_N, Retreat, planar_gap_mm, rgb_png,
                             same_frame_truth, write_json)
from .vision_contact_recovery import Configuration, Recovery

PROTOCOL = 'srtp-contact-shadow-v1'
SEED = 31
CLOCK_HZ = 30
RATES_HZ = (5, 10)
MAX_AGE_NS = 300_000_000
GAP_MM = 1.
WINDOWS_S = ((5.,5.8),(11.,11.5),(15.,16.))
PHYSICS_ARRAYS = ('timestamps','qpos','qvel','actions','tool_contact','non_tool_contact')


@dataclass(frozen=True)
class Job:
    sample: int
    frame: int
    sim_s: float
    capture_ns: int
    submit_ns: int
    qpos: np.ndarray
    tcp: np.ndarray
    mask: bool


@dataclass(frozen=True)
class Result:
    job: Job
    worker_start_ns: int
    rendered_ns: int
    detection_done_ns: int
    available_ns: int
    gap_mm: float | None


class Mailbox:
    """At most one pending job and one unread result, independent of worker latency."""

    def __init__(self):
        self.cv = Condition()
        self.waiting = self.ready = None
        self.stopped = False
        self.replaced_waiting = []
        self.replaced_ready = []
        self.cancelled_waiting = []

    def submit(self, job):
        with self.cv:
            if self.stopped:
                raise RuntimeError('Submit to closed mailbox')
            if self.waiting is not None:
                self.replaced_waiting.append(self.waiting.sample)
            self.waiting = job
            self.cv.notify_all()

    def next_job(self):
        with self.cv:
            self.cv.wait_for(lambda: self.waiting is not None or self.stopped)
            job, self.waiting = self.waiting, None
            return job

    def publish(self, job, worker_start_ns, rendered_ns, detection_done_ns, gap_mm):
        with self.cv:
            if self.ready is not None:
                self.replaced_ready.append(self.ready.job.sample)
            result = Result(job,worker_start_ns,rendered_ns,detection_done_ns,perf_counter_ns(),gap_mm)
            self.ready = result
            return result

    def poll(self):
        with self.cv:
            result, self.ready = self.ready, None
            # This receipt follows publication while holding the same lock.
            return result, perf_counter_ns()

    def stop(self):
        with self.cv:
            if self.waiting is not None:
                self.cancelled_waiting.append(self.waiting.sample)
                self.waiting = None
            self.stopped = True
            self.cv.notify_all()


class Consumer:
    """Only results available at the consumer tick can change the displayed state."""

    def __init__(self):
        self.latch = Recovery(Configuration(2,2))
        self.last_sample = -1
        self.last_frame = self.last_capture_ns = self.last_clock_ns = -1
        self.reset()

    def reset(self):
        # Losing confidence must not make an old source eligible again.
        self.latch.reset()
        self.active_capture_ns = self.source_received_ns = self.source_available_ns = None
        self.state = None

    def expire(self, now_ns):
        if type(now_ns) is not int or now_ns < self.last_clock_ns:
            self.reset()
            raise ValueError('Invalid or decreasing consumer clock')
        self.last_clock_ns = now_ns
        if self.active_capture_ns is not None and now_ns-self.active_capture_ns>MAX_AGE_NS:
            self.reset()
            return True
        return False

    def accept(self, result, now_ns):
        expired = self.expire(now_ns)
        if result is None:
            return ('expired_without_result' if expired else 'waiting'), None, False, None
        job = result.job
        times=(job.capture_ns,job.submit_ns,result.worker_start_ns,result.rendered_ns,
               result.detection_done_ns,result.available_ns,now_ns)
        if (any(type(v) is not int or v<0 for v in (job.sample,job.frame,*times))
                or any(a>b for a,b in zip(times,times[1:])) or job.sample<=self.last_sample):
            self.reset()
            raise ValueError('Future, out-of-order or duplicate result')
        jumped = job.sample!=self.last_sample+1
        self.last_sample = job.sample
        # A new envelope alone does not establish a new simulation snapshot.
        if job.frame<=self.last_frame or job.capture_ns<=self.last_capture_ns:
            self.reset()
            raise ValueError('Repeated or decreasing source frame or capture clock')
        self.last_frame,self.last_capture_ns = job.frame,job.capture_ns
        if jumped:
            self.reset()
        age = now_ns-job.capture_ns
        if age>MAX_AGE_NS or result.gap_mm is None:
            self.reset()
            return ('stale_result' if age>MAX_AGE_NS else 'pose_unavailable'),None,jumped,None
        if (not isinstance(result.gap_mm,(int,float)) or isinstance(result.gap_mm,bool)
                or not np.isfinite(result.gap_mm) or result.gap_mm<0):
            self.reset()
            raise ValueError('Invalid planar gap')
        self.active_capture_ns = job.capture_ns
        self.source_available_ns,self.source_received_ns = result.available_ns,now_ns
        self.state, event, reason = self.latch.step(bool(result.gap_mm<=GAP_MM))
        return reason,event,jumped,age


def freeze_array(value):
    data=np.array(value,copy=True)
    data.setflags(write=False)
    return data


class Shadow:
    """Observer owns no command channel. Worker operates a cloned render rig only."""

    def __init__(self, output, rate):
        if rate not in RATES_HZ:
            raise ValueError('Expected declared 5 or 10 Hz rates')
        self.output=Path(output)
        self.rate=rate
        self.stride=CLOCK_HZ//rate
        self.mail=Mailbox()
        self.consumer=Consumer()
        self.worker_ready=Event()
        self.worker=None
        self.worker_error=None
        self.jobs=[]
        self.completions=[]
        self.ticks=[]
        self.image_saved=set()

    def _work(self, initialized_qpos, width):
        rig=None
        try:
            rig=RenderRig(self.output/'simulation/model/scene.xml',camera_xyz=CAMERA_XYZ)
            tracker=Tracker()
            image=rig.render(initialized_qpos)
            calibration=tracker.calibrate(image,rig.pinhole)
            rgb_png(self.output/'calibration.png',image)
            self.calibration_rms_px=calibration.rms_px
            self.worker_ready.set()
            while True:
                job=self.mail.next_job()
                if job is None:
                    break
                begin=perf_counter_ns()
                image=rig.render(job.qpos,occluded=job.mask)
                rendered=perf_counter_ns()
                pose=tracker.estimate(image,calibration)
                gap=planar_gap_mm(pose,job.tcp,width)
                done=perf_counter_ns()
                result=self.mail.publish(job,begin,rendered,done,gap)
                self.completions.append({'sample':job.sample,'worker_start_ns':result.worker_start_ns,
                                         'rendered_ns':result.rendered_ns,
                                         'detection_done_ns':result.detection_done_ns,
                                         'available_ns':result.available_ns,'gap_mm':result.gap_mm,
                                         'detected':pose is not None})
                category=('masked' if job.mask else 'visible','detected' if pose is not None else 'missing')
                if category not in self.image_saved:
                    rgb_png(self.output/('sample-'+str(job.sample)+'-'+'-'.join(category)+'.png'),image)
                    self.image_saved.add(category)
        except Exception as e:
            self.worker_error=e
        finally:
            if rig is not None:
                rig.close()
            self.mail.stop()
            self.worker_ready.set()

    def observe(self, sim, frame, sample):
        """Paces wall time; clones read-only data; does not issue or return actions."""
        if self.worker is None:
            self.scratch=mujoco.MjData(sim.model)
            started=perf_counter_ns()
            self.worker=Thread(target=self._work,args=(freeze_array(sim.data.qpos),sim.tool.width_m),name='srtp-shadow-egl')
            self.worker.start()
            if not self.worker_ready.wait(30):
                raise RuntimeError('Renderer failed to initialize within 30 seconds')
            self.wall_origin_ns=perf_counter_ns()
            self.calibration_wall_ms=(self.wall_origin_ns-started)/1e6
        if self.worker_error is not None:
            self.consumer.reset()
            raise RuntimeError('Shadow worker failed') from self.worker_error
        # No accelerated simulated clock masquerading as real-time scheduling.
        target=self.wall_origin_ns+round(frame*1e9/CLOCK_HZ)
        remaining=target-perf_counter_ns()
        if remaining>0:
            sleep(remaining/1e9)
        result, now=self.mail.poll()
        reason,event,jumped,accepted_age=self.consumer.accept(result,now)
        # The observer reads its estimate after validation. A held estimate keeps
        # the original receipt, even on ticks where poll returned no result.
        used=perf_counter_ns()
        if self.consumer.expire(used):
            reason,event='expired_before_use',None
        known=self.consumer.state is not None
        self.ticks.append({'frame':frame,'sim_s':float(sample['timestamp']),
                           'due_ns':target,'received_ns':now,
                           'result_received_ns':None if result is None else now,
                           'result_sample':None if result is None else result.job.sample,
                           'result_capture_ns':None if result is None else result.job.capture_ns,
                           'result_available_ns':None if result is None else result.available_ns,
                           'result_age_ns':None if result is None else now-result.job.capture_ns,
                           'accepted_age_ns':accepted_age,'reason':reason,'discontinuity':jumped,
                           'used_sample':self.consumer.last_sample if known else None,
                           'used_frame':self.consumer.last_frame if known else None,
                           'used_capture_ns':self.consumer.active_capture_ns if known else None,
                           'used_available_ns':self.consumer.source_available_ns if known else None,
                           'used_received_ns':self.consumer.source_received_ns if known else None,
                           'used_ns':used if known else None,
                           'used_age_ns':used-self.consumer.active_capture_ns if known else None,
                           'online_state':self.consumer.state,'online_event':event})
        if frame%self.stride:
            return
        captured=perf_counter_ns()
        qpos=freeze_array(sim.data.qpos)
        tcp,manifold,normal_n=same_frame_truth(sim,self.scratch)
        tcp=freeze_array(tcp)
        sim_s=float(sample['timestamp'])
        mask=any(start<=sim_s<end for start,end in WINDOWS_S)
        seq=len(self.jobs)
        submitted=perf_counter_ns()
        job=Job(seq,frame,sim_s,captured,submitted,qpos,tcp,mask)
        self.jobs.append({'sample':seq,'frame':frame,'sim_s':sim_s,'capture_ns':captured,'submit_ns':submitted,
                          'mask':mask,'truth_manifold':manifold,
                          'truth_normal_n':normal_n,'truth_force_contact':normal_n>=FORCE_THRESHOLD_N})
        self.mail.submit(job)

    def close(self):
        self.consumer.reset()
        self.mail.stop()
        if self.worker is not None:
            self.worker.join(timeout=30)
            if self.worker.is_alive():
                raise RuntimeError('Renderer failed to stop within 30 seconds')
        if self.worker_error is not None:
            raise RuntimeError('Shadow worker failed') from self.worker_error

    def finish(self):
        present={r['sample']:r for r in self.completions}
        consumed={t['result_sample']:t for t in self.ticks if t['result_sample'] is not None}
        kinds=Counter()
        by_mask={'clear':Counter(),'blocked':Counter()}
        all_jobs=[]
        for job in self.jobs:
            seq=job['sample']
            payload=present.get(seq)
            tick=consumed.get(seq)
            if tick is not None:
                status='valid' if tick['accepted_age_ns'] is not None else tick['reason']
            elif seq in self.mail.replaced_waiting:
                status='superseded_before_render'
            elif seq in self.mail.cancelled_waiting:
                status='cancelled_at_exit'
            elif seq in self.mail.replaced_ready:
                status='superseded_after_completion'
            elif payload is not None:
                status='completed_without_tick_before_exit'
            else:
                raise RuntimeError('Missing job disposition')
            kinds[status]+=1
            counter=by_mask['blocked' if job['mask'] else 'clear']
            counter['sampled']+=1
            counter[status]+=1
            if payload is not None:
                counter['rendered']+=1
                counter['detected']+=int(payload['detected'])
            all_jobs.append({**job,'payload':payload,'status':status,
                             'received_ns':None if tick is None else tick['received_ns']})
        t0=self.wall_origin_ns
        def relative(x):
            if isinstance(x,dict):
                return {k:(v-t0 if isinstance(v,int) and k.endswith('_ns') and 'age' not in k else relative(v))
                        for k,v in x.items()}
            return x
        for name,rows in [('scheduled-jobs.jsonl',all_jobs),('consumer-ticks.jsonl',self.ticks)]:
            with (self.output/name).open('x',encoding='utf-8') as f:
                for row in rows:
                    f.write(json.dumps(relative(row),allow_nan=False)+'\n')
        spans=[c['available_ns']-next(j['capture_ns'] for j in self.jobs if j['sample']==c['sample'])
               for c in self.completions]
        ages=[t['accepted_age_ns'] for t in self.ticks if t['accepted_age_ns'] is not None]
        lateness=[t['received_ns']-t['due_ns'] for t in self.ticks]
        recovery=[]
        for start,end in WINDOWS_S:
            # Gate returns only once it accepts a post-mask source, not on a stale hold.
            fresh=[t for t in self.ticks if t['result_sample'] is not None and t['accepted_age_ns'] is not None
                   and self.jobs[t['result_sample']]['sim_s']>=end]
            after=[t for t in fresh if t['reason']=='acquired']
            next_start=next((a for a,b in WINDOWS_S if a>end),float('inf'))
            first=fresh[0] if fresh and fresh[0]['sim_s']<next_start else None
            acquired=after[0] if after and after[0]['sim_s']<next_start else None
            recovery.append(dict(start_sim_s=start,end_sim_s=end,first_new_valid_tick_sim_s=None if first is None else first['sim_s'],
                                 acquired_tick_sim_s=None if acquired is None else acquired['sim_s'],
                                 wait_from_first_valid_ms=None if first is None or acquired is None else
                                 (acquired['received_ns']-first['received_ns'])/1e6))
        result={'protocol':PROTOCOL,'sample_hz_requested':self.rate,'control_hz_requested':CLOCK_HZ,
                'tick_n':len(self.ticks),'tick_over_one_nominal_period':sum(x>1e9/CLOCK_HZ for x in lateness),
                'tick_lateness_ms':stats(lateness),'max_age_ms':MAX_AGE_NS/1e6,
                'sim_span_s':self.ticks[-1]['sim_s'],'consumer_wall_span_s':(self.ticks[-1]['received_ns']-t0)/1e9,
                'cold_calibration_wall_ms':self.calibration_wall_ms,
                'calibration_rms_px':self.calibration_rms_px,'sample_n':len(self.jobs),
                'counts_by_disposition':dict(kinds),'image_conditions':{k:dict(v) for k,v in by_mask.items()},
                'render_ms':stats([c['rendered_ns']-c['worker_start_ns'] for c in self.completions]),
                'pose_gap_ms':stats([c['detection_done_ns']-c['rendered_ns'] for c in self.completions]),
                'capture_to_worker_output_ms':stats(spans),'accepted_capture_to_consumer_ms':stats(ages),
                'known_ticks':sum(t['online_state'] is not None for t in self.ticks),
                'unknown_ticks':sum(t['online_state'] is None for t in self.ticks),
                'online_events':dict(Counter(t['online_event'] for t in self.ticks if t['online_event'])),
                'recovery':recovery}
        write_json(self.output/'summary.json',result)
        return result


def stats(ns):
    if not ns:
        return None
    return {'median_ms':float(np.median(ns)/1e6),'p95_ms':float(np.percentile(ns,95)/1e6),'max_ms':max(ns)/1e6}


def run_study(output):
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    cv2.setNumThreads(1)
    baseline=output/'baseline'
    run_case('T5',baseline,tool='plate',seed=SEED,controller_factory=Retreat)
    summaries=[]
    for rate in RATES_HZ:
        out=output/f'shadow-{rate}hz'
        out.mkdir()
        shadow=Shadow(out,rate)
        try:
            run_case('T5',out/'simulation',tool='plate',seed=SEED,controller_factory=Retreat,observer=shadow.observe)
        finally:
            shadow.close()
        summary=shadow.finish()
        with np.load(baseline/'telemetry.npz',allow_pickle=False) as a, np.load(out/'simulation/telemetry.npz',allow_pickle=False) as b:
            equivalent={key:bool(a[key].shape==b[key].shape and a[key].tobytes()==b[key].tobytes()) for key in PHYSICS_ARRAYS}
        summary['bit_exact_physics_vs_unpaced_baseline']=equivalent
        if not all(equivalent.values()):
            raise RuntimeError('Observer changed physical samples')
        summaries.append(summary)
    overall={'protocol':PROTOCOL,'scope':'offline/live wall-paced MuJoCo only, visual block pose plus exact simulated TCP, no commands',
             'seed':SEED,'occlusion_windows_s':WINDOWS_S,'runs':summaries,
             'version':{'mujoco':mujoco.__version__,'opencv':cv2.__version__,'numpy':np.__version__}}
    write_json(output/'summary.json',overall)
    return overall


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(run_study(args.output),indent=2,allow_nan=False))


if __name__=='__main__':
    main()
