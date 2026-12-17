import unittest

import numpy as np

from srtp_lekiwi.vision_contact_shadow import (MAX_AGE_NS, Consumer, Job, Mailbox, Result, freeze_array)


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


if __name__=='__main__':
    unittest.main()
