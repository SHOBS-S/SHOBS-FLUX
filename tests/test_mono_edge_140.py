"""1.4.0: the center-to-edge ratio (mono cameras), ladders shot from NINA's Imaging panel, and panel-off frames in a ladder.
From John's ASI2600MM ladder of 26 Dec 2026: the panel wandered by 3 %, and the time ladder put the linear limit at 13,732 ADU;
the same frames show the sensor straight to at least 58,684."""
import math
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

import bench
import bench_plots
import shobs_profile as sp
import synth_bench

EX = [2.0, 0.1, 0.2, 0.4, 0.6, 0.8, 1.0, 1.4, 1.8, 2.0, 2.4, 2.8, 3.0, 3.2, 3.4, 3.6, 3.8, 4.4, 2.0]


def ladder(tmp, name="a", **kw):
    f = os.path.join(tmp, name)
    args = dict(shape=(800, 1200), bayer=None, exposures=EX, rates={"L": 4000.0}, vignetting=0.25, nonlin=0.0,
                drift_per_frame=0.001, frame_jitter=0.01, bias_pairs=6)
    args.update(kw)
    return f, synth_bench.make_ladder(f, **args)


def bend(t):
    return t["full_well"] * math.sqrt(bench.LIN_TOL_PCT / 100 / t["nonlin"]) / t["gain"] + t["bias"]


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = d.name


class CenterToEdge(Base):
    def test_a_straight_sensor_in_unsteady_light(self):
        f, t = ladder(self.tmp)
        r = bench.run_bench(f, "Central 50 %")
        self.assertIs(r.light_steady, False)
        self.assertEqual(r.lin_method, bench.EDGE_RATIO)
        self.assertTrue(r.linear_is_bound)
        self.assertGreater(r.linear_limit_adu, 50000)
        self.assertLess(r.channels["L"].ladder_limit_adu, 45000, "the time ladder is fooled: that is the point")
        self.assertLess(max(abs(q["dev_pct"]) for q in r.ratio_curve), 0.3)
        text = "\n".join(x for _k, x in r.lines)
        self.assertIn("at least", text)
        self.assertIn("from the center-to-edge ratio", text)
        self.assertNotIn("color", text)
        self.assertEqual([x for k, x in r.lines if k == "warn"], [])

    def test_a_bend_is_found_where_it_is(self):
        for k, nl in enumerate((0.02, 0.04, 0.08)):
            f, t = ladder(self.tmp, f"b{k}", nonlin=nl)
            r = bench.run_bench(f, "Central 50 %")
            self.assertEqual(r.lin_method, bench.EDGE_RATIO)
            self.assertFalse(r.linear_is_bound)
            # on the low side: twice the curve's own error counts too
            self.assertLess(r.linear_limit_adu, bend(t) + 1500, nl)
            self.assertGreater(r.linear_limit_adu, 0.65 * bend(t), nl)
            # the whole curve, not only the limit
            for q in r.ratio_curve:
                s = (q["level"] - t["bias"]) * t["gain"] / t["full_well"]
                self.assertLess(abs(q["dev_pct"] + 100 * nl * s * s), 0.25 + 4 * q["err_pct"] + 12 * nl, q)

    def test_steady_light_keeps_the_lower_answer(self):
        f, t = ladder(self.tmp, nonlin=0.03, drift_per_frame=0.0, frame_jitter=0.0)
        r = bench.run_bench(f, "Central 50 %")
        self.assertIs(r.light_steady, True)
        self.assertLess(abs(r.linear_limit_adu - bend(t)), 4500)
        self.assertAlmostEqual(r.linear_limit_adu, min(r.ratio_limit_adu, r.channels["L"].ladder_limit_adu), delta=0.1)

    def test_when_it_cannot_be_made_it_says_why(self):
        f, _t = ladder(self.tmp, "even", vignetting=0.01)
        r = bench.run_bench(f, "Central 50 %")
        self.assertEqual((r.lin_method, r.ratio_curve), ("time ladder", []))
        warn = [x for k, x in r.lines if k == "warn"]
        self.assertTrue(any("center-to-edge check: the edges of the flats are only" in x for x in warn), warn)
        f, _t = ladder(self.tmp, "nobias", bias_pairs=0)
        r = bench.run_bench(f, "Central 50 %")
        self.assertEqual(r.lin_method, "time ladder")
        self.assertIn("clean bias frames", r.ratio_why_not)
        f, _t = ladder(self.tmp, "small", shape=(64, 100), drift_per_frame=0.0, frame_jitter=0.0)
        r = bench.run_bench(f, "Central 50 %")
        self.assertEqual(r.lin_method, "time ladder")
        self.assertIn("too noisy", r.ratio_why_not)
        self.assertTrue(any(x.startswith("Center-to-edge check: not possible (too noisy") for _k, x in r.lines), r.lines)

    def test_a_gap_in_the_ladder_ends_the_curve(self):
        f, _t = ladder(self.tmp, exposures=[2.0, 0.1, 0.2, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 3.2, 3.6, 2.0])
        with mock.patch.object(bench, "EDGE_GAPS", (2.0, 1.45)):
            r = bench.run_bench(f, "Central 50 %")
        self.assertLess(r.ratio_curve[-1]["level"], 35000)            # 2.0 to 3.2 s: nothing known in between
        self.assertIn("up to a gap in the ladder (nothing between", "\n".join(x for _k, x in r.lines))

    def test_saved_and_drawn(self):
        f, _t = ladder(self.tmp)
        r = bench.run_bench(f, "Central 50 %")
        doc = bench.apply_to_profile(r, None, "t")
        self.assertEqual(sp.validate(doc), [])
        vals, per, lin = bench.measured_records(r)
        self.assertEqual(lin["method"], "center-to-edge ratio")
        self.assertIn("center-to-edge ratio (light-free)", vals["linear_limit_adu"]["note"])
        self.assertIn("center-to-edge ratio (light-free)", per["L"]["linear_limit_adu"]["note"])
        from matplotlib.figure import Figure
        ax = Figure().add_subplot()
        bench_plots._linearity(ax, r)
        self.assertIn("center-to-edge ratio", ax.get_title(loc="left"))
        self.assertTrue(any("center-to-edge" in x.get_text() for x in ax.get_legend().get_texts()))


class NeverTooHigh(Base):
    """Fable's review: an answer that is too high is worse than none. Each of these came out high before the guards."""
    def limit(self, **kw):
        f, t = ladder(self.tmp, "g%d" % len(os.listdir(self.tmp)), **kw)
        r = bench.run_bench(f, "Central 50 %")
        return r, t

    def test_a_bias_level_that_moved(self):
        for shift in (10.0, 20.0):
            r, t = self.limit(nonlin=0.03, bias_shift=shift)
            self.assertTrue(r.lin_method == "time ladder" or r.linear_limit_adu < 1.2 * bend(t), (shift, r.linear_limit_adu))
        self.assertIn("not steady over the dimmest flats", r.ratio_why_not)
        self.assertTrue(any(k == "warn" and "bias frames from another session" in x for k, x in r.lines), r.lines)

    def test_a_step_between_two_rungs(self):
        def step(e):
            return np.where(e > 9700, e * 0.98, e)
        r, _t = self.limit(response=step, exposures=[1.2, .1, .2, .3, .45, .7, 1.05, 1.2, 1.55, 2.3, 3.4, 1.2])
        self.assertTrue(not r.ratio_curve or r.ratio_limit_adu < 39000, r.ratio_limit_adu)

    def test_a_power_law(self):
        r, _t = self.limit(response=lambda e: 15000 * (np.maximum(e, 0) / 15000) ** 0.97)
        self.assertEqual(r.ratio_curve, [])
        self.assertIn("photon noise", r.ratio_why_not)

    def test_a_changing_pattern_without_references(self):
        rising = sorted(set(EX))
        r, t = self.limit(exposures=rising)
        self.assertEqual(r.lin_method, "time ladder")
        self.assertTrue(any(k == "warn" and "one exposure repeated from start to end" in x for k, x in r.lines), r.lines)
        r, t = self.limit(nonlin=0.03, pattern_drift=-0.0001)          # with them it is taken out
        self.assertEqual(r.lin_method, bench.EDGE_RATIO)
        self.assertLess(r.linear_limit_adu, bend(t) + 5000)

    def test_no_answer_rather_than_a_ratio_alone(self):
        for seed in (1, 2):
            r, _t = self.limit(nonlin=0.03, exposures=sorted(set(EX)), pattern_drift=-0.0001, frame_jitter=0.03, seed=seed)
            self.assertNotEqual(r.lin_method, bench.EDGE_RATIO)
            self.assertTrue(any(k == "warn" for k, _x in r.lines))

    def test_dim_pairs_too_close_together(self):
        r, _t = self.limit(nonlin=0.03, bias_shift=20.0,
                           exposures=[2.0, .33, .37, .42, .46, .6, .8, 1., 1.3, 1.6, 2., 2.4, 2.8, 3.2, 3.6, 2.0])
        self.assertEqual(r.lin_method, "time ladder")

    def test_a_ladder_that_starts_too_bright(self):
        r, _t = self.limit(nonlin=0.03, exposures=[2.0, .52, .6, .7, .8, 1., 1.4, 1.8, 2., 2.4, 2.8, 3.2, 3.6, 2.0])
        self.assertEqual(r.lin_method, "time ladder")


class HandLadder(Base):
    def test_frames_labeled_light_are_taken_as_a_ladder(self):
        f, t = ladder(self.tmp, label="LIGHT", panel_off=(5.0,))
        r = bench.run_bench(f, "Central 50 %")
        self.assertLess(abs(r.gain / t["gain"] - 1), 0.02)
        text = "\n".join(x for _k, x in r.lines)
        self.assertIn("The ladder is labeled LIGHT, not FLAT (NINA's Imaging panel writes LIGHT)", text)
        self.assertIn("1 pair at 5 s left out: almost no light (the panel was off).", text)
        self.assertEqual(r.n_flat_pairs, len(EX))
        self.assertGreater(r.linear_limit_adu, 50000)

    def test_flats_in_the_folder_leave_the_lights_out(self):
        f, _t = ladder(self.tmp)
        synth_bench.make_ladder(f, shape=(800, 1200), bayer=None, exposures=(1.0, 2.0, 3.0, 3.5), rates={"L": 100.0}, label="LIGHT",
                                bias_pairs=0, seed=9)
        sc = bench.scan_folder(f)
        self.assertFalse(any("taken as" in x or "used as flats" in x for _k, x in sc.notes))
        self.assertEqual(len(sc.flat_pairs), len(EX))

    def test_a_night_of_lights_is_refused_and_told_why(self):
        f, _t = ladder(self.tmp, exposures=(1.0, 1.0, 1.0), label="LIGHT")
        with self.assertRaises(bench.BenchError) as e:
            bench.run_bench(f, "Central 50 %")
        self.assertIn("no flats were found: the 6 frames here are labeled LIGHT", str(e.exception))

    def test_panel_off_frames_among_labeled_flats(self):
        f, t = ladder(self.tmp, panel_off=(6.0, 3.0))
        r = bench.run_bench(f, "Central 50 %")
        self.assertEqual(r.n_flat_pairs, len(EX))
        self.assertLess(abs(r.gain / t["gain"] - 1), 0.02)
        self.assertTrue(any("2 pairs at 3, 6 s left out" in x for _k, x in r.lines), r.lines)
        # the shortest exposure too, and never dim but real light (dusk flats: a longer exposure can be dimmer)
        f, t = ladder(self.tmp, "short", panel_off=(0.05,))
        r = bench.run_bench(f, "Central 50 %")
        self.assertFalse(r.lit_bias)
        self.assertEqual(r.n_flat_pairs, len(EX))
        f, _t = ladder(self.tmp, "dusk", exposures=(1.0, 2.0, 4.0, 8.0, 12.0, 16.0), rates={"L": 10000.0},
                       jumps={1: .37, 2: .075, 3: .0045, 4: .0021, 5: .0013}, drift_per_frame=0.0, frame_jitter=0.0)
        self.assertEqual(bench.run_bench(f, "Central 50 %").n_flat_pairs, 6)

    def test_a_real_night_is_no_ladder(self):
        f, _t = ladder(self.tmp, exposures=(30.0, 60.0, 120.0, 180.0), rates={"L": 2.0}, label="Light")
        with self.assertRaises(bench.BenchError) as e:
            bench.run_bench(f)
        self.assertIn("no flats were found: the 8 frames here are labeled LIGHT", str(e.exception))
        f, _t = ladder(self.tmp, "nobias", exposures=(30.0, 60.0, 120.0, 180.0), rates={"L": 2.0}, label="Light", bias_pairs=0)
        with self.assertRaises(bench.BenchError) as e:              # no bias frames: how dim the dimmest is, is not known
            bench.run_bench(f)
        self.assertIn("no flats were found", str(e.exception))
        self.assertIn("at least 20 % of the way up the file's range", str(e.exception))
        f, _t = ladder(self.tmp, "wide", exposures=(5.0, 30.0, 60.0, 180.0), rates={"L": 2.0}, label="Light")
        with self.assertRaises(bench.BenchError):                   # 36 times the light, but a night's exposures
            bench.run_bench(f)

    def test_a_12_bit_camera_that_never_reached_its_top(self):
        f, _t = ladder(self.tmp, label="LIGHT", gain=4.0, bias=31.0, read_noise=6.0)      # 3,781 of 4,095 ADU
        sc = bench.scan_folder(f)
        bench._drop_panel_off(sc)                                     # taken as a ladder (it used to be refused)
        self.assertEqual((sc.problems, len(sc.flat_pairs)), ([], len(EX)))
        for name, k in (("own12", dict(gain=4.0, bias=31.0, read_noise=6.0)), ("small", dict(full_well=820.0, rates={"L": 220.0}))):
            f, t = ladder(self.tmp, name, label="LIGHT", **k)
            self.assertLess(abs(bench.run_bench(f, "Central 50 %").gain / t["gain"] - 1), 0.04, name)

    def test_one_test_flat_and_hand_shot_bias_beside_the_ladder(self):
        f, t = ladder(self.tmp, label="LIGHT", bias_pairs=0)
        synth_bench.make_ladder(f, shape=(800, 1200), bayer=None, exposures=(1.0,), rates={"L": 4000.0}, bias_pairs=0, seed=11)
        synth_bench.make_ladder(f, shape=(800, 1200), bayer=None, exposures=(0.0001,) * 5, rates={"L": 0.0}, label="LIGHT",
                                bias_pairs=0, seed=12)
        r = bench.run_bench(f, "Central 50 %")
        self.assertEqual((r.n_flat_pairs, r.n_bias_pairs), (len(EX), 5))
        self.assertTrue(any("The 2 labeled FLAT are left out." in x for _k, x in r.lines), r.lines)
        self.assertLess(abs(r.gain / t["gain"] - 1), 0.02)

    def test_the_plan_leaves_no_gap(self):
        for rate in np.geomspace(60.0, 40000.0, 60):
            p = bench.plan_ladder({"L": float(rate)}, 500.0)
            s = [rate * t / 65035.0 for t in p["exposures"]]
            for a, b in zip(s, s[1:]):
                if b < 1.0:
                    self.assertLessEqual(b / a, bench.EDGE_GAPS[0 if a <= 0.30 else 1], (rate, a, b))

    def test_plan_words(self):
        text = bench.plan_text({"exposures": [0.1, 0.2, 0.4, 0.8], "notes": [], "drift": 0.4}, color=False)
        self.assertIn("edge against its center", text)
        self.assertNotIn("Color camera", text)


if __name__ == "__main__":
    unittest.main()
