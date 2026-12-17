import unittest

from srtp_lekiwi.vision_contact_recovery import (Configuration, Recovery, episode_cases, optimal_pairs, postgap_diagnostics, score)


class RecoveryTests(unittest.TestCase):
    def test_gap_invalidates_old_state_and_never_emits_a_transition(self):
        gate=Recovery(Configuration(2,2))
        self.assertEqual([gate.step(x)[:2] for x in [True,True,None,False,False]],
                         [(None,None),(True,None),(None,None),(None,None),(False,None)])

    def test_consecutive_consistency_within_visible_segment(self):
        gate=Recovery(Configuration(2,2))
        for i in [False,False]:
            gate.step(i)
        self.assertEqual(gate.step(True)[:2], (None,None))
        self.assertEqual(gate.step(False)[:2], (False,None))
        self.assertEqual(gate.step(True)[:2], (None,None))
        self.assertEqual(gate.step(True)[:2], (True,'onset'))

    def test_missing_discards_pending_transition_and_recovery(self):
        gate=Recovery(Configuration(2,2))
        seen=[gate.step(x)[:2] for x in [True,True,False,None,False,None,False,False]]
        self.assertEqual(seen,[(None,None),(True,None),(None,None),(None,None),(None,None),
                               (None,None),(None,None),(False,None)])

    def test_retrospective_brackets_never_resolve_hidden_events(self):
        observations=[True,None,None,True,True]
        truth=[True,False,False,True,True]
        rows=[dict(frame=6*i,time_s=.2*i,truth=b,observation=a) for i,(a,b) in enumerate(zip(observations,truth))]
        report,trace=score(rows,Configuration(2,2))
        gap=report['observational_gap_brackets'][0]
        self.assertEqual((gap['left_observation'],gap['right_observation']),(True,True))
        self.assertEqual(gap['retrospective_exact_transition'],'unobservable')
        self.assertAlmostEqual(gap['recovery_wait_from_first_valid_s'],.2)
        self.assertEqual(report['events']['loss']['unobservable_truth'],1)
        self.assertEqual(report['events']['onset']['unobservable_truth'],1)
        self.assertTrue(all(r['online_event'] is None for r in trace))

    def test_postgap_fixtures_score_unchanged_loss_and_completely_hidden_return(self):
        cases=(
            ('unchanged',[True,True,True,True,True,True,True]),
            ('lost_stays_absent',[True,True,False,False,False,False,False]),
            ('entirely_hidden_loss_then_return',[True,True,False,False,True,True,True]))
        for expected, truth in cases:
            rows=[dict(frame=6*i,time_s=i*.2,truth=y,observation=None if i in (2,3) else y)
                  for i,y in enumerate(truth)]
            for window,confirm in ((1,.2),(2,.4)):
                result,trace=score(rows,Configuration(window,2))
                review=postgap_diagnostics(result,trace)
                self.assertEqual(review[0]['truth_scenario_only_for_scoring'],expected)
                self.assertAlmostEqual(review[0]['first_sustained_correct_confirmed_s_after_first_valid'],confirm)
                self.assertEqual(review[0]['false_events_first_three_visible_samples'],0)
                self.assertFalse(any(r['online_event'] for r in trace))

    def test_censored_recovery_is_not_a_zero_delay(self):
        xs=[False,False,None,True,None]
        rows=[dict(frame=6*i,time_s=.2*i,truth=False,observation=x) for i,x in enumerate(xs)]
        result,_=score(rows,Configuration(2,2))
        self.assertEqual([a['recovery_wait_from_first_valid_s'] for a in result['observational_gap_brackets']],
                         [None,None])

    def test_matching_prioritizes_cardinality_over_a_single_closer_pair(self):
        found=optimal_pairs([0,.20],[.19,.39])
        self.assertEqual(len(found),2)
        for delay in found:
            self.assertAlmostEqual(delay,.19)
        self.assertEqual(optimal_pairs([0.],[.3]),[])

    def test_synthetic_mask_depends_on_seed_not_truth_and_preserves_time(self):
        source=[dict(frame=6*i,sim_time_s=.2*i,truth_force_contact=True,gap_mm=.5) for i in range(95)]
        alternate=[dict(**r) for r in source]
        for r in alternate:
            r['truth_force_contact']=False
        a=episode_cases(source,{},31,'normal','variable_burst')
        b=episode_cases(alternate,{},31,'normal','variable_burst')
        self.assertEqual([r['time_s'] for r in a],[r['time_s'] for r in b])
        self.assertEqual([r['observation'] for r in a],[r['observation'] for r in b])
        self.assertEqual(sum(r['observation'] is None for r in a),10)
        self.assertTrue(all(r['truth'] for r in a))
        self.assertTrue(all(not r['truth'] for r in b))


if __name__=='__main__':
    unittest.main()
