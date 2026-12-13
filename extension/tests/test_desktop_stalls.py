"""Offline evidence checks. Optional native integration uses no GL context or window."""
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
with patch.object(sys, 'path', [str(ROOT / 'scripts'), *sys.path]):
    from desktop_stalls import benchmark_stats, interval, summarize


def report(name):
    return summarize(json.loads((ROOT / 'evidence' / 'lekiwi' / f'desktop-{name}.json').read_bytes()))


class DesktopStallsTests(unittest.TestCase):
    def test_previous_swap_and_missing_fields(self):
        baseline = report('live-1213')
        self.assertEqual(baseline['intervals'][0]['start_segment'], 'warmup')
        first = baseline['intervals'][1]
        second = report('live-swap-1213')['intervals'][0]
        self.assertEqual((first['start_segment'], second['start_segment']), ('R2:base', 'R2:base'))
        self.assertAlmostEqual(first['previous_swap_s'] - second['previous_swap_s'], .001874)
        self.assertIsNone(first['phase_max_ms']['render'])
        self.assertIsNone(second['longest_render'])
        self.assertIsNone(report('local-1213')['intervals'])
        self.assertFalse(report('local-swap-1213')['passed'])

    def test_round_boundary(self):
        row = interval(dict(at=190.08, gap_ms=160, phase_max_ms={}))
        self.assertEqual((row['start_segment'], row['end_segment']), ('R1:orbit', 'R2:base'))

    @unittest.skipUnless(find_spec('numpy'), 'Raw-sample metrics require NumPy')
    def test_round_cut_must_not_hide_a_pause(self):
        # 60 Hz except for nine missing poses. A repeated swap is not a new pose.
        samples = [(i/60, i) for i in range(10*60, 550*60)]
        for cut in (190, 370):
            k = (cut-10)*60
            for middle in ([], [(cut, samples[k-5][1])]):
                paused = samples[:k-4] + middle + samples[k+5:]
                row = benchmark_stats(paused, 550, True)
                self.assertTrue(all(r['hz'] >= 58 and r['p95_ms'] <= 22 and r['max_ms'] <= 100
                                    for r in row['rounds']))
                self.assertEqual(row['measurement_max_ms'], 166.667)
                self.assertFalse(row['passed'])
        k = (190-10)*60
        limit = benchmark_stats(samples[:k-2] + samples[k+3:], 550, True)
        self.assertEqual(limit['measurement_max_ms'], 100)
        self.assertTrue(limit['passed'])
        clean = benchmark_stats([(1, -1), *samples, (551, 40000)], 552, True)
        self.assertTrue(clean['passed'])
        self.assertEqual(clean['measurement_max_ms'], 16.667)
        self.assertIsNone(benchmark_stats(samples, 549, True)['measurement_max_ms'])
        self.assertIsNone(report('live-swap-1213')['measurement_max_ms'])

    def test_paired_key_receipts(self):
        row = report('native-input-swap-1213')
        self.assertEqual((row['inputs'], row['same_sequence'], row['released']), (40, 40, True))
        self.assertEqual(row['signed_swap_minus_reply_ms'], dict(median=2.934, p95=4.147, max=4.569))
        delayed = dict(command_ms=15, swap_ms=12, first_sequence=2, swapped=3)
        row = summarize(dict(inputs=[delayed], complete=True, released=True, swap_latency={}))
        self.assertEqual(row['signed_swap_minus_reply_ms']['p95'], -3)
        self.assertEqual(row['same_sequence'], 0)
        with self.assertRaises(ValueError):
            summarize(dict(inputs=[], complete=True, swap_latency={}))

    @unittest.skipUnless(all(find_spec(name) for name in ('PySide6', 'mujoco', 'OpenGL', 'psutil')),
                         'Requires the native preview environment')
    def test_same_call_and_reset_at_each_swap(self):
        with patch.object(sys, 'path', [str(ROOT / 'scripts'), *sys.path]):
            import desktop_preview as preview
        mj = preview.mj
        model = mj.MjModel.from_xml_string('<mujoco/>')
        v = SimpleNamespace(m=model, d=mj.MjData(model), opt=mj.MjvOption(), plate=0,
                            camera=mj.MjvCamera(), scene=mj.MjvScene(model, maxgeom=20),
                            devicePixelRatio=lambda: 1, width=lambda: 32, height=lambda: 32,
                            source=SimpleNamespace(latest=None), args=SimpleNamespace(benchmark=True),
                            start=100, phase_ms={}, samples=[], meta={}, context_mj=None,
                            longest_render=None, long_gaps=[], painted=(1, 0))
        v.mark = lambda *args: preview.Preview.mark(v, *args)
        now, cpu = 120., 2.
        timings = iter([(.120, .020), (.080, .078), (.060, .050)])

        def render(*_):
            nonlocal now, cpu
            wall, active = next(timings)
            now += wall
            cpu += active
            v.source.latest = (1, v.pending[1] + 4, 0, None)

        def paint(seq):
            v.pending = v.source.latest = (1, seq, 0, v.d.qpos.copy())
            preview.Preview.paintGL(v)

        with patch.object(preview, 'clock', lambda: now), patch.object(preview, 'thread_time', lambda: cpu), \
                patch.object(mj, 'mjr_render', render):
            preview.Preview.swapped(v)
            paint(1)
            paint(5)
            preview.Preview.swapped(v)
            paint(9)
            preview.Preview.swapped(v)  # 60 ms: slow render, no gap
            now += .150
            preview.Preview.swapped(v)  # gap without any render

        first, second = json.loads(json.dumps(v.long_gaps))
        self.assertEqual(first['gap_ms'], 200)
        self.assertEqual(first['phase_max_ms']['render_thread_cpu'], 78)
        call = interval(first)['longest_render']
        self.assertEqual(call['start_perf_s'], 120.)
        self.assertEqual(call['end_perf_s'], 120.12)
        self.assertAlmostEqual(call['wall_ms'], 120)
        self.assertEqual(call['thread_cpu_ms'], 20)
        self.assertEqual((call['pose'], call['latest_before'], call['latest_after']), ([1, 1], [1, 1], [1, 5]))
        self.assertIsNone(second['longest_render'])
