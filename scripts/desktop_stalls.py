"""Inspect native preview reports offline, without importing Qt, WSL or MuJoCo."""
import argparse
import json
from pathlib import Path
from statistics import median, quantiles


def stats(samples, start, end):
    import numpy as np  # Only raw-sample statistics require the preview's NumPy.

    events = [(t, seq) for t, seq in samples if start <= t < end]
    unique = {}
    for t, seq in events:
        unique.setdefault(seq, t)
    gaps = np.diff([start, *unique.values(), end]) * 1000
    return dict(swaps=len(events), distinct=len(unique), hz=round(len(unique)/(end-start), 3),
                skipped=sum(max(0, b-a-1) for a, b in zip(unique, list(unique)[1:])),
                p95_ms=round(float(np.percentile(gaps, 95)), 3), max_ms=round(float(max(gaps)), 3))


def benchmark_stats(samples, elapsed, complete):
    rounds = [stats(samples, 10+i*180, 190+i*180) for i in range(3) if elapsed >= 190+i*180]
    complete = complete and len(rounds) == 3
    # Round limits clip gaps crossing 190 or 370 s. Recheck the same distinct
    # poses without those cuts, excluding warmup and any shutdown overrun.
    measurement_max_ms = stats(samples, 10, 550)['max_ms'] if complete else None
    passed = complete and measurement_max_ms <= 100 and all(
        row['hz'] >= 58 and row['p95_ms'] <= 22 and row['max_ms'] <= 100 for row in rounds)
    return dict(rounds=rounds, complete=complete, measurement_max_ms=measurement_max_ms, passed=passed)


def segment(seconds):
    """Label a Windows playback timestamp, not a simulation frame."""
    if seconds < 10:
        return 'warmup'
    if seconds >= 550:
        return 'after'
    index = int((seconds - 10) // 60)
    return f"R{index // 3 + 1}:{('base', 'arm', 'orbit')[index % 3]}"


def interval(event):
    end = event['at']
    previous = round(end - event['gap_ms'] / 1000, 6)
    # Each field is an independent peak, not a breakdown. Do not subtract
    # CPU from wall, or infer GPU wait from a fence observed after submission.
    phases = event['phase_max_ms']
    fields = ('render', 'render_thread_cpu', 'draw_submit', 'gpu_ready_after_submit', 'swap')
    return dict(previous_swap_s=previous, swap_s=end, gap_ms=event['gap_ms'],
                start_segment=segment(previous), end_segment=segment(end),
                phase_max_ms={k: phases.get(k) for k in fields},
                longest_render=event.get('longest_render'))


def summarize(data):
    if 'rounds' in data:
        # Older reports may lack raw gap events. Lack of a trace is not
        # evidence of zero stalls. Preserve original completeness and verdict.
        gaps = data.get('long_gaps')
        return dict(live=data['live'], complete=data['complete'], passed=data['passed'],
                    round_max_ms=[r['max_ms'] for r in data['rounds']],
                    measurement_max_ms=data.get('measurement_max_ms'),
                    max_receive_gap_ms=data.get('max_receive_gap_ms'),
                    intervals=None if gaps is None else [interval(g) for g in gaps])
    if data.get('inputs') and 'swap_latency' in data and data.get('complete'):
        rows = data['inputs']
        # Pair by the same key dispatch. The two independent P95s cannot be
        # subtracted. A delayed receipt can produce a negative signed delta.
        delta = [r['swap_ms'] - r['command_ms'] for r in rows]
        p95 = quantiles(delta, n=100, method='inclusive')[94] if len(delta) > 1 else delta[0]
        return dict(inputs=len(rows), released=data['released'],
                    same_sequence=sum(r['first_sequence'] == r['swapped'] for r in rows),
                    signed_swap_minus_reply_ms=dict(median=round(median(delta), 3),
                                                    p95=round(p95, 3), max=round(max(delta), 3)))
    raise ValueError('Expected a native benchmark or completed native input report')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs='*', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / 'evidence' / 'lekiwi'
    paths = args.reports or [root / f'desktop-{name}-swap-1213.json'
                             for name in ('local', 'live', 'native-input')]
    output = []
    for path in paths:
        try:
            output.append(dict(report=path.name, **summarize(json.loads(path.read_bytes()))))
        except (OSError, KeyError, ValueError) as error:
            parser.error(f'{path}: {error}')
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
