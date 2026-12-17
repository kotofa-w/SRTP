"""Review causal contact-state recovery on recorded RGB-derived gaps; no control output."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from math import isfinite
from pathlib import Path
from statistics import median

VERSION = 'srtp-contact-recovery-v1'
PILOT = (11, 21)
TEST = (31, 41, 51, 61)
THRESHOLD_MM = 1.
MATCH_S = .201
CONDITIONS = ('normal', 'retreat')
PILOT_VARIANTS = ('clear', 'isolated', 'variable_burst')
TEST_VARIANTS = (*PILOT_VARIANTS, 'actual_rendered_mask')


@dataclass(frozen=True)
class Configuration:
    recovery_samples: int
    transition_samples: int

    def __post_init__(self):
        if any(type(n) is not int or n < 1 for n in (self.recovery_samples, self.transition_samples)):
            raise ValueError('Require positive integer confirmation lengths')


class Recovery:
    """Unknown on missing input; never emits a state change on reacquisition."""

    def __init__(self, config):
        self.config = config
        self.reset()

    def reset(self):
        self.known = self.candidate = None
        self.count = 0

    def step(self, observation):
        if observation is None:
            self.reset()
            return None, None, 'missing'
        if type(observation) is not bool:
            raise ValueError('Observation must be a Boolean or unknown')
        if self.known is observation:
            self.candidate = None
            self.count = 0
            return self.known, None, 'stable'
        if self.candidate is observation:
            self.count += 1
        else:
            self.candidate = observation
            self.count = 1
        if self.known is None:
            if self.count < self.config.recovery_samples:
                return None, None, 'reacquiring'
            event, reason = None, 'acquired'
        else:
            if self.count < self.config.transition_samples:
                return None, None, 'pending_change'
            event, reason = ('onset' if observation else 'loss'), 'changed'
        self.known, self.candidate, self.count = observation, None, 0
        return observation, event, reason


def read_episode(path):
    clean, masks = {}, {}
    for line in path.read_text(encoding='utf-8').splitlines():
        item = json.loads(line)
        frame, t, gap = item['frame'], item['sim_time_s'], item['gap_mm']
        if (type(frame) is not int or not isfinite(t) or
                (gap is not None and (not isfinite(gap) or gap < 0)) or
                type(item['truth_force_contact']) is not bool):
            raise ValueError('Invalid frame in previous vision-contact evidence')
        target = masks if item['mask'] else clean
        if frame in target:
            raise ValueError('Repeated frame')
        target[frame] = item
    if not clean or not set(masks) <= clean.keys():
        raise ValueError('Missing clear comparison')
    for f, m in masks.items():
        if any(m[k] != clean[f][k] for k in ('frame','sim_time_s','truth_force_contact','truth_normal_n','tcp_world')):
            raise ValueError('Mask and clean images do not share the same simulated state')
    ordered = sorted(clean.values(), key=lambda r: r['frame'])
    for a, b in zip(ordered, ordered[1:]):
        if b['frame'] - a['frame'] != 6 or not .199 <= b['sim_time_s'] - a['sim_time_s'] <= .201:
            raise ValueError('Expected intact 5 Hz per-episode sample grid')
    return ordered, masks


def episode_cases(clear, masks, seed, condition, variant):
    if variant not in TEST_VARIANTS:
        raise ValueError(f'Unknown variant {variant}')
    n = len(clear)
    # Positions are expressed on the original time grid independent of actual labels.
    off = int(condition == 'retreat')
    mask_windows = (
        [(p, 1) for p in (.13, .27, .41, .57, .72, .87)] if variant == 'isolated'
        else list(zip((.23, .49, .76), (2, 3, 5))) if variant == 'variable_burst'
        else [])
    missing = set()
    for i, (fraction, width) in enumerate(mask_windows):
        start = int(n * fraction) + ((seed + off * 2 + i * 3) % 7) - 3
        missing.update(range(max(0, start), min(n, start + width)))
    if variant == 'actual_rendered_mask' and not masks:
        raise ValueError('No actual paired renders available for this episode')
    rows = []
    for i, a in enumerate(clear):
        b = masks.get(a['frame'], a) if variant == 'actual_rendered_mask' else a
        gap = None if i in missing else b['gap_mm']
        rows.append(dict(frame=a['frame'], time_s=a['sim_time_s'], truth=a['truth_force_contact'],
                         observation=None if gap is None else bool(gap <= THRESHOLD_MM),
                         gap_mm=gap,
                         observation_source=('synthesized_missing' if i in missing else
                                             'rendered_mask' if b is not a else 'clear_render')))
    return rows


def _matched_indices(truth, prediction, tolerance=MATCH_S):
    """Maximum-cardinality chronological event matching; least total lag breaks ties."""
    @lru_cache(maxsize=None)
    def visit(i,j):
        if i == len(truth) or j == len(prediction):
            return ()
        candidates = [visit(i+1,j),visit(i,j+1)]
        if abs(truth[i]-prediction[j]) <= tolerance:
            candidates.append(((i,j),)+visit(i+1,j+1))
        return max(candidates, key=lambda pairs:(len(pairs),
                   -sum(abs(prediction[b]-truth[a]) for a,b in pairs)))
    return visit(0,0)


def optimal_pairs(truth, prediction, tolerance=MATCH_S):
    return [prediction[j]-truth[i] for i,j in _matched_indices(truth,prediction,tolerance)]


def score(rows, config):
    gate = Recovery(config)
    trace, previous = [], None
    actual = {'loss': [], 'onset': []}
    called = {'loss': [], 'onset': []}
    invisible = Counter()
    for row in rows:
        obs = row['observation']
        label, event, reason = gate.step(obs)
        trace.append(dict(**row, online_state=label, online_event=event, reason=reason))
        if event is not None:
            called[event].append(row['time_s'])
        if previous is not None and row['truth'] != previous['truth']:
            kind = 'onset' if row['truth'] else 'loss'
            if previous['observation'] is None or obs is None:
                invisible[kind] += 1
            else:
                actual[kind].append(row['time_s'])
        previous = row
    counts = Counter()
    for f in trace:
        state, truth = f['online_state'], f['truth']
        if state is None:
            counts['unknown_contact' if truth else 'unknown_separation'] += 1
        else:
            counts['tp' if state and truth else 'tn' if not state and not truth
                   else 'fp' if state else 'fn'] += 1
    gaps = []
    pos = 0
    while pos < len(trace):
        if trace[pos]['observation'] is not None:
            pos += 1
            continue
        start = pos
        while pos < len(trace) and trace[pos]['observation'] is None:
            pos += 1
        stop = pos
        before = trace[start-1] if start else None
        after = trace[stop] if stop < len(trace) else None
        cursor = stop
        while (cursor < len(trace) and trace[cursor]['observation'] is not None
               and trace[cursor]['online_state'] is None):
            cursor += 1
        acquired = (cursor < len(trace) and trace[cursor]['observation'] is not None)
        gaps.append({'first_unknown_s': trace[start]['time_s'], 'last_unknown_s': trace[stop-1]['time_s'],
                     'n_missing': stop-start, 'left_last_observation_s': None if before is None else before['time_s'],
                     'right_first_observation_s': None if after is None else after['time_s'],
                     'left_observation': None if before is None else before['observation'],
                     'right_observation': None if after is None else after['observation'],
                     'retrospective_exact_transition': 'unobservable',
                     'first_online_state_s': trace[cursor]['time_s'] if acquired else None,
                     'recovery_wait_from_first_valid_s': trace[cursor]['time_s']-after['time_s'] if acquired else None})
    event_metrics={}
    for kind in actual:
        delays=optimal_pairs(actual[kind],called[kind])
        event_metrics[kind]=dict(observable_truth=len(actual[kind]), unobservable_truth=invisible[kind],
                                 emitted=len(called[kind]), matched=len(delays),
                                 unmatched_prediction=len(called[kind])-len(delays),
                                 unmatched_observable_truth=len(actual[kind])-len(delays), delay_s=delays)
    return {'frames': len(trace), 'confusion': dict(counts), 'events':event_metrics,
            'observational_gap_brackets': gaps}, trace



def postgap_diagnostics(report, trace):
    """Truth-scored review only; this does not change online decisions or pilot scoring."""
    by_time = {row['time_s']: i for i,row in enumerate(trace)}
    truth_vis = {'loss': [], 'onset': []}
    calls = {'loss': [], 'onset': []}
    for i,r in enumerate(trace):
        if r['online_event'] is not None:
            calls[r['online_event']].append(r['time_s'])
        if i and r['truth'] != trace[i-1]['truth'] and r['observation'] is not None and trace[i-1]['observation'] is not None:
            truth_vis['onset' if r['truth'] else 'loss'].append(r['time_s'])
    unmatched = set()
    for key in truth_vis:
        matched = {j for _,j in _matched_indices(truth_vis[key],calls[key])}
        unmatched.update(t for j,t in enumerate(calls[key]) if j not in matched)
    diagnostics = []
    for gap in report['observational_gap_brackets']:
        start=by_time[gap['first_unknown_s']]
        end=by_time[gap['last_unknown_s']]
        first=end+1
        after=trace[first] if first<len(trace) else None
        before=trace[start-1] if start else None
        category='edge_censored'
        if before is not None and after is not None:
            truth=[row['truth'] for row in trace[start-1:first+1]]
            if all(x==truth[0] for x in truth):
                category='unchanged'
            elif truth[0] and not truth[-1] and sum(a!=b for a,b in zip(truth,truth[1:]))==1:
                category='lost_stays_absent'
            elif truth[0] and truth[-1] and not all(truth):
                category='entirely_hidden_loss_then_return'
            else:
                category='other_changes'
        available=[]
        for r in trace[first:]:
            if r['observation'] is None:
                break
            available.append(r)
        stable_correct_s=None
        for a,b in zip(available,available[1:]):
            if a['online_state'] is not None and a['online_state']==a['truth']==b['truth']==b['online_state']:
                stable_correct_s=b['time_s']-available[0]['time_s']
                break
        immediate=available[:3]
        diagnostics.append({'truth_scenario_only_for_scoring':category,
                            'first_sustained_correct_confirmed_s_after_first_valid':stable_correct_s,
                            'false_events_first_three_visible_samples':sum(r['time_s'] in unmatched for r in immediate),
                            'observed_samples_in_postgap_window':len(immediate)})
    return diagnostics

def aggregate(reports):
    counts=Counter()
    ev={k: Counter() for k in ('loss','onset')}
    delays={k: [] for k in ev}
    waits=[]
    postgap=[]
    frames=gaps=0
    for item in reports:
        frames+=item['frames']
        gaps+=len(item['observational_gap_brackets'])
        postgap.extend(item.get('postgap_diagnostics', []))
        counts.update(item['confusion'])
        waits.extend(x['recovery_wait_from_first_valid_s'] for x in item['observational_gap_brackets']
                     if x['recovery_wait_from_first_valid_s'] is not None)
        for kind, stats in item['events'].items():
            ev[kind].update({k:v for k,v in stats.items() if k!='delay_s'})
            delays[kind].extend(stats['delay_s'])
    valid=sum(counts[k] for k in ('tp','tn','fp','fn'))
    report=dict(frames=frames, known=valid, unknown=frames-valid, coverage=valid/frames,
                frame_correct_unknown_not_correct=(counts['tp']+counts['tn'])/frames,
                confusion={key:counts[key] for key in ('tp','tn','fp','fn','unknown_contact','unknown_separation')},
                gaps=gaps, recovered_gaps=len(waits), censored_gaps=gaps-len(waits),
                recovery_wait_median_s=median(waits) if waits else None,
                recovery_wait_max_s=max(waits) if waits else None,
                events={k:{**dict(ev[k]),'median_delay_s':median(delays[k]) if delays[k] else None}
                        for k in ev})

    if postgap:
        categories={}
        for entry in postgap:
            categories.setdefault(entry['truth_scenario_only_for_scoring'],[]).append(entry)
        report['postgap_by_truth_scenario']={}
        for category,group in categories.items():
            sustained=[e['first_sustained_correct_confirmed_s_after_first_valid'] for e in group
                       if e['first_sustained_correct_confirmed_s_after_first_valid'] is not None]
            report['postgap_by_truth_scenario'][category]=dict(
                gaps=len(group), first_sustained_correct_observed=len(sustained),
                first_sustained_correct_confirmed_median_s=median(sustained) if sustained else None,
                first_sustained_correct_confirmed_max_s=max(sustained) if sustained else None,
                false_events_first_three_visible_samples=sum(e['false_events_first_three_visible_samples'] for e in group))
    return report


def inputs(root, split):
    seeds=PILOT if split=='pilot' else TEST
    for seed in seeds:
        for condition in CONDITIONS:
            name=f'{split}-{seed}-{condition}'
            path=root/name/'frames.jsonl'
            clear,masks=read_episode(path)
            yield seed,condition,name,clear,masks,hashlib.sha256(path.read_bytes()).hexdigest()


def pilot(root):
    episodes=list(inputs(root,'pilot'))
    table=[]
    ranks=[]
    for recovery in (2,3,4):
        for transitions in (1,2,3):
            config=Configuration(recovery,transitions)
            reports=[score(episode_cases(clear,masks,seed,condition,v),config)[0]
                     for seed,condition,_,clear,masks,_ in episodes for v in PILOT_VARIANTS]
            total=aggregate(reports)
            # A false online event has twice the cost of a missed observable event.
            events=total['events'].values()
            cost=2*sum(x['unmatched_prediction'] for x in events)+sum(x['unmatched_observable_truth'] for x in events)
            rank=(cost,-total['frame_correct_unknown_not_correct'],recovery,transitions)
            ranks.append((rank,config))
            table.append({'recovery_samples':recovery,'transition_samples':transitions,
                          'event_cost':cost,'summary':total})
    _,choice=min(ranks,key=lambda p:p[0])
    return {'protocol':VERSION,'scope':'selection only; no held-out files used for selecting policy',
            'fixed_gap_threshold_mm':THRESHOLD_MM,'pilot_seeds':PILOT,'test_seeds':TEST,
            'pilot_sha256':{x[2]:x[-1] for x in episodes},
            'selection':'minimize 2*false_events+missed_observable_events, maximize all-frame correct coverage, then smaller windows',
            'configuration':{'recovery_samples':choice.recovery_samples,'transition_samples':choice.transition_samples},
            'table':table}


def evaluation(root, freeze, output):
    frozen=json.loads(freeze.read_text(encoding='utf-8'))
    if (frozen['protocol']!=VERSION or frozen['fixed_gap_threshold_mm']!=THRESHOLD_MM
            or frozen['pilot_seeds']!=list(PILOT) or frozen['test_seeds']!=list(TEST)
            or frozen['pilot_sha256']!={x[2]:x[-1] for x in inputs(root,'pilot')}):
        raise ValueError('Freeze does not match pinned pilot protocol/evidence')
    opts={'instant':Configuration(1,1),'gated':Configuration(**frozen['configuration'])}
    output.mkdir(parents=True,exist_ok=False)
    outcomes={variant:{name:[] for name in opts} for variant in TEST_VARIANTS}
    test_sha={}
    for seed,condition,ident,clear,masks,h in inputs(root,'test'):
        test_sha[ident]=h
        for variant in TEST_VARIANTS:
            samples=episode_cases(clear,masks,seed,condition,variant)
            metrics={'case':ident,'variant':variant}
            with (output/f'{ident}-{variant}.json').open('x',encoding='utf-8') as dest:
                for name,config in opts.items():
                    report,trace=score(samples,config)
                    report['postgap_diagnostics']=postgap_diagnostics(report,trace)
                    metrics[name]={'report':report,'trace':trace}
                    outcomes[variant][name].append(report)
                json.dump(metrics,dest,allow_nan=False)
    return {'protocol':VERSION,'configuration':frozen['configuration'],
            'pilot_freeze_sha256':hashlib.sha256(freeze.read_bytes()).hexdigest(),
            'test_sha256':test_sha,
            'boundary':'offline replay only; actual_rendered_mask uses old paired renders; other modified cases simulate missing samples',
            'summary':{v:{n:aggregate(rs) for n,rs in per.items()} for v,per in outcomes.items()}}


def main():
    parser=ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='mode',required=True)
    p=sub.add_parser('pilot')
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--freeze',type=Path,required=True)
    p=sub.add_parser('evaluate')
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--freeze',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.mode=='pilot':
        result=pilot(args.input)
        path=args.freeze
    else:
        result=evaluation(args.input,args.freeze,args.output)
        path=args.output/'summary.json'
    with path.open('x',encoding='utf-8') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print(json.dumps(result.get('configuration'),ensure_ascii=False))


if __name__=='__main__':
    main()
