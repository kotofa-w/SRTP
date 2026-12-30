import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from srtp_lekiwi.vision_contact_shadow import (MAX_AGE_NS, Consumer, Job, Mailbox, Result, Shadow, freeze_array)


def job(seq, captured):
    return Job(seq,seq*6,seq*.2,captured,captured+1,freeze_array([0.]),freeze_array(np.eye(4)),False)


def result(seq,captured,gap):
    j=job(seq,captured)
    return Result(j,captured+2,captured+20_000_000,captured+25_000_000,captured+26_000_000,gap)


class ShadowBounds(unittest.TestCase):
    def test_latest_waiting_replaces_old_pending_only(self):
        box=Mailbox()
        box.submit(job(0,0))
        active=box.next_job()
        box.submit(job(1,10))
        box.submit(job(2,15))
        self.assertEqual(box.replaced_waiting,[1])
        self.assertEqual(active.sample,0)
        self.assertEqual(box.next_job().sample,2)

    def test_unread_result_replacement_and_stop_are_visible(self):
        box=Mailbox()
        box.publish(job(1,0),3,4,5,0.2)
        box.publish(job(2,6),9,10,11,0.2)
        r, now=box.poll()
        self.assertEqual(box.replaced_ready,[1])
        self.assertEqual(r.job.sample,2)
        self.assertLessEqual(r.available_ns,now)
        box.submit(job(3,15))
        box.stop()
        self.assertEqual(box.cancelled_waiting,[3])
        self.assertIsNone(box.next_job())

    def test_future_or_reordered_results_rejected(self):
        c=Consumer()
        r=result(0,0,.1)
        with self.assertRaises(ValueError):
            c.accept(r,r.available_ns-1)
        c.accept(r,r.available_ns)
        with self.assertRaises(ValueError):
            c.accept(r,r.available_ns+1)

    def test_old_held_state_expires_and_stale_result_rejected(self):
        c=Consumer()
        for n,t in enumerate([0,200_000_000]):
            r=result(n,t,.2)
            c.accept(r,r.available_ns)
        self.assertTrue(c.state)
        self.assertEqual(c.accept(None,200_000_000+MAX_AGE_NS+1)[0],'expired_without_result')
        self.assertIsNone(c.state)
        stale=result(2,400_000_000,.2)
        self.assertEqual(c.accept(stale,400_000_000+MAX_AGE_NS+1)[0],'stale_result')
        self.assertIsNone(c.state)

    def test_missing_pose_and_missing_sample_reset_no_gap_event(self):
        c=Consumer()
        for i,gap in [(0,.1),(1,.2),(2,None),(4,5.),(5,5.)]:
            r=result(i,i*200_000_000,gap)
            _,event,jump,_=c.accept(r,r.available_ns)
            self.assertIsNone(event)
            if i in (0,2,4):
                self.assertIsNone(c.state)
            if i==4:
                self.assertTrue(jump)
        self.assertFalse(c.state)

    def test_max_age_inclusive_and_frozen_input(self):
        c=Consumer()
        r=result(0,0,0.0)
        _,_,_,age=c.accept(r,MAX_AGE_NS)
        self.assertEqual(age,MAX_AGE_NS)
        with self.assertRaises(ValueError):
            r.job.qpos[0]=1.

    def test_relabelled_source_cannot_supply_second_vote_or_be_rewritten(self):
        a,b=result(0,0,.1),result(1,130_000_000,.1)
        for field in ('capture_ns','frame'):
            with self.subTest(field=field):
                c=Consumer()
                c.accept(a,a.available_ns)
                replay=replace(b,job=replace(b.job,**{field:0}))
                with self.assertRaises(ValueError):
                    c.accept(replay,b.available_ns)
                self.assertIsNone(c.state)
                with self.assertRaises(ValueError):
                    c.accept(b,b.available_ns)
                for i in (2,3):
                    r=result(i,i*130_000_000,.1)
                    reason,event,_,_=c.accept(r,r.available_ns)
                    self.assertEqual(reason,'reacquiring' if i==2 else 'acquired')
                    self.assertIsNone(event)

    def test_invalid_packet_or_clock_revokes_held_state(self):
        a,b,d=[result(i,i*100_000_000,.1) for i in range(3)]
        for packet,now in [(b,b.available_ns),(d,d.available_ns-1),(None,b.available_ns-1),
                           (replace(d,gap_mm=float('nan')),d.available_ns),
                           (replace(d,gap_mm=-.1),d.available_ns)]:
            with self.subTest(packet=packet,now=now):
                c=Consumer()
                c.accept(a,a.available_ns)
                c.accept(b,b.available_ns)
                self.assertTrue(c.state)
                with self.assertRaises(ValueError):
                    c.accept(packet,now)
                self.assertIsNone(c.state)
                self.assertIsNone(c.source_received_ns)
                for i in (3,4):
                    r=result(i,i*100_000_000,.1)
                    c.accept(r,r.available_ns)
                    self.assertIs(c.state,None if i==3 else True)

    @patch('srtp_lekiwi.vision_contact_shadow.perf_counter_ns')
    def test_archived_poll_receipt_use_and_unread_are_distinct(self,clock):
        # Non-sampling ticks exercise the actual poll and export without a renderer.
        with tempfile.TemporaryDirectory() as tmp:
            s=Shadow(tmp,5)
            s.worker=object()
            s.wall_origin_ns=1_000_000_000
            s.calibration_wall_ms=s.calibration_rms_px=0.
            def publish(i):
                cap=s.wall_origin_ns+i*100_000_000
                j=job(i,cap)
                clock.return_value=cap+5
                r=s.mail.publish(j,cap+2,cap+3,cap+4,.2)
                s.jobs.append(dict(sample=i,mask=False,capture_ns=cap,sim_s=j.sim_s))
                s.completions.append(dict(sample=i,worker_start_ns=cap+2,rendered_ns=cap+3,
                                          detection_done_ns=cap+4,available_ns=r.available_ns,detected=True))
            def tick(frame,offset):
                now=s.wall_origin_ns+offset
                clock.side_effect=[now,now,now+1]
                s.observe(None,frame,{'timestamp':frame/30})
                clock.side_effect=None
            publish(0)
            tick(1,50_000_000)
            publish(1)
            tick(2,110_000_000)
            tick(3,399_999_999)
            tick(4,400_000_000)
            publish(2)
            publish(3)
            s.worker=None
            s.close()
            s.finish()
            def records(name):
                return [json.loads(x) for x in (Path(tmp)/name).read_text().splitlines()]
            ticks=records('consumer-ticks.jsonl')
            jobs=records('scheduled-jobs.jsonl')
            self.assertEqual([t['used_sample'] for t in ticks],[None,1,1,None])
            self.assertEqual(ticks[2]['used_capture_ns'],100_000_000)
            self.assertEqual(ticks[2]['used_available_ns'],100_000_005)
            self.assertEqual(ticks[2]['used_received_ns'],110_000_000)
            self.assertIsNone(ticks[2]['result_received_ns'])
            self.assertEqual(ticks[2]['used_ns'],400_000_000)
            self.assertEqual(ticks[2]['used_age_ns'],MAX_AGE_NS)
            self.assertEqual(ticks[3]['reason'],'expired_before_use')
            self.assertIsNone(ticks[3]['used_ns'])
            self.assertEqual([j['received_ns'] for j in jobs],[50_000_000,110_000_000,None,None])
            self.assertEqual([j['status'] for j in jobs[2:]],['superseded_after_completion',
                                                               'completed_without_tick_before_exit'])


if __name__=='__main__':
    unittest.main()
