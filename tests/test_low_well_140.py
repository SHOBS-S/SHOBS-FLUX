"""1.4.0, issue 14: a camera whose pixels fill below the top of the file (its own 12- or 14-bit ADU, or a 16-bit one with
a shallow well) shows no pile-up, and FLUX took the top as 65,535 ADU: no pair fell in the straight part of the curve."""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.dirname(HERE), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import bench                    # noqa: E402
import shobs_profile as sp      # noqa: E402
import synth_bench              # noqa: E402
from base import TempData           # noqa: E402

EX = synth_bench.DEFAULT_EXPOSURES
C12 = dict(gain=4.0, bias=31.0, read_noise=6.0, full_well=15000.0)       # fills at 3,781 of 4,095 ADU
C14 = dict(gain=1.0, bias=120.0, read_noise=3.0, full_well=15000.0)      # 15,120 of 16,383
C16 = dict(gain=1.0, bias=500.0, read_noise=8.0, full_well=20000.0)      # 20,500 of 65,535


class LowWell(TempData):
    def go(self, name, **k):
        f = os.path.join(self.tmp, name)
        t = synth_bench.make_ladder(f, **{"bayer": None, **k})
        return bench.run_bench(f, "Central 50 %"), t

    def check(self, r, t):
        stop = t["bias"] + t["full_well"] / t["gain"]
        self.assertLess(abs(r.gain / t["gain"] - 1), 0.04)
        self.assertLess(abs(r.full_well_e / t["full_well"] - 1), 0.05)
        self.assertEqual({c.full_well_how for c in r.channels.values()}, {"well"})
        self.assertEqual(r.saturation_how, "well")
        self.assertLess(abs(r.saturation_adu - stop), 0.01 * stop)
        self.assertLess(r.linear_limit_adu, r.saturation_adu)

    def test_mono_12_14_and_16_bit(self):
        for name, cam in (("12", C12), ("14", C14), ("16", C16)):
            with self.subTest(name):
                r, t = self.go(name, **cam)
                self.check(r, t)
                self.assertLess(abs(r.read_noise_e / t["read_noise"] - 1), 0.08)

    def test_color(self):
        for name, cam in (("12", C12), ("14", C14)):
            with self.subTest(name):
                r, t = self.go("c" + name, bayer="RGGB", **cam)
                self.check(r, t)

    def test_without_bias_frames(self):
        r, t = self.go("nobias", bias_pairs=0, **C14)
        self.check(r, t)
        # a bias level worked out from the flats reads some 30 e- low (12 seeds: 42 at most), as it does for a 16-bit camera
        self.assertLess(abs(r.channels["L"].bias_adu - 120.0), 50.0)

    def test_a_straight_sensor_to_the_brim(self):
        r, t = self.go("straight", nonlin=0.0, exposures=EX + (1.2, 1.1), **C12)
        self.check(r, t)
        text = "\n".join(x for _k, x in r.lines)
        self.assertNotIn("65,535", text)
        self.assertNotIn("nan", text)

    def with_top(self, top, **k):
        f = os.path.join(self.tmp, f"hdr{top}")
        head = synth_bench.header
        try:
            synth_bench.header = lambda *a, **kw: {**head(*a, **kw), "DATAMAX": top}
            t = synth_bench.make_ladder(f, bayer=None, **{**C12, **k})
        finally:
            synth_bench.header = head
        return bench.run_bench(f, "Central 50 %"), t

    def test_full_pixels_reach_the_saved_saturation(self):
        import frames
        for name, cam in (("12", C12), ("16", C16)):
            r, _t = self.go("reach" + name, **cam)
            last = max(frames.list_frames(os.path.join(self.tmp, "reach" + name)),
                       key=lambda p: float(frames.read_header(p).get("EXPTIME") or 0))
            full = bench.read_region(last, r.region)
            self.assertGreater(float(np.mean(full >= r.saturation_adu)), 0.98)

    def test_a_stuck_pixel_does_not_make_clipped_pairs_copies(self):
        frame = synth_bench.flat_frame
        for stuck in (0.0, 1200.0):
            def one(*a, **k):
                d = frame(*a, **k)
                d[d.shape[0] // 2, d.shape[1] // 2] = stuck
                return d
            synth_bench.flat_frame = one
            try:
                r, _t = self.go(f"stuck{stuck:g}", full_well=30000.0)
            finally:
                synth_bench.flat_frame = frame
            self.assertEqual((r.n_flat_pairs, r.saturation_how), (len(EX), "piled"))
            self.assertTrue(np.isfinite(r.full_well_e))
            self.assertFalse(any("same picture" in x for _k, x in r.lines))

    def test_a_top_in_the_header_right_or_wrong(self):
        for top in (4095, 65535, 3000):                       # 3,000: pixels go past it, so it is no top
            with self.subTest(top):
                self.check(*self.with_top(top))
        r, _t = self.with_top(4095.5, exposures=(0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7))
        self.assertEqual((r.saturation_how, r.saturation_adu), ("header", 4095.5))

    def test_a_ladder_that_never_filled(self):
        """The top is not known: the gain is measured, and 65,535 is not saved as this camera's saturation."""
        for name, cam in (("12", C12), ("14", C14)):
            with self.subTest(name):
                r, t = self.go("dim" + name, exposures=(0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7), **cam)
                self.assertLess(abs(r.gain / t["gain"] - 1), 0.05)
                self.assertEqual(r.saturation_how, "unknown")
                self.assertFalse(np.isfinite(r.full_well_e))
                vals, _per, _lin = bench.measured_records(r)
                self.assertNotIn("saturation_adu", vals)
                self.assertEqual(sp.validate(bench.apply_to_profile(r, None, "t")), [])
                self.assertNotIn("65,535", "\n".join(x for _k, x in r.lines))
                self.assertLess(r.plan_top_adu, 40000)
                self.assertIsNone(_lin["measured_to_fraction_of_full_scale"])
                # a 65,535 an earlier version saved from such a ladder goes; one that came with a full well stays
                old = bench.apply_to_profile(r, None, "t")
                old["values"]["saturation_adu"] = sp.record(65535.0, "ADU", "measured")
                self.assertNotIn("saturation_adu", bench.apply_to_profile(r, old, "t")["values"])
                old["values"]["full_well_e"] = sp.record(16000.0, "e-", "measured")
                self.assertIn("saturation_adu", bench.apply_to_profile(r, old, "t")["values"])

    def test_a_straight_ladder_that_never_filled_says_where_to_shoot(self):
        r, _t = self.go("dimstraight", nonlin=0.0, exposures=(0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7), **C12)
        text = "\n".join(x for _k, x in r.lines)
        self.assertIn(" ADU would find where it bends.", text)
        self.assertIn("A few pairs above ", text)
        self.assertNotIn("65,535", text)

    def copied(self, exptime, exposures):
        """A 16-bit camera that never fills, one frame of a pair copied over the other."""
        import shutil
        import frames
        f = os.path.join(self.tmp, f"copy{exptime}_{len(exposures)}")
        t = synth_bench.make_ladder(f, bayer=None, gain=0.25, bias=500.0, full_well=30000.0, exposures=exposures)
        two = [p for p in frames.list_frames(f) if (h := frames.read_header(p)).get("IMAGETYP") == "Flat"
               and abs(float(h["EXPTIME"]) - exptime) < 1e-6]
        shutil.copyfile(two[0], two[1])
        return bench.run_bench(f, "Central 50 %"), t

    def test_a_copied_frame_is_no_full_well(self):
        ex = (0.01, 0.02, 0.03, 0.05, 0.07, 0.09, 0.12, 0.15, 0.2, 0.24, 0.27, 0.3)
        for e in (0.3, 0.09):
            with self.subTest(e):
                r, t = self.copied(e, ex)
                self.assertFalse(np.isfinite(r.full_well_e))
                self.assertNotIn("saturation_adu", bench.measured_records(r)[0])
                self.assertLess(abs(r.gain / t["gain"] - 1), 0.03)
                self.assertEqual(r.n_flat_pairs, len(ex) - 1)
                self.assertTrue(any(k == "warn" and "both frames are the same picture" in x for k, x in r.lines))
        with self.assertRaises(bench.BenchError) as err:
            self.copied(0.3, (0.05, 0.1, 0.2, 0.3))
        self.assertIn("same picture", str(err.exception))

    def test_the_saved_saturation_says_what_it_is(self):
        r, _t = self.go("saved", **C12)
        vals, _per, _lin = bench.measured_records(r)
        self.assertAlmostEqual(vals["saturation_adu"]["value"], 3781, delta=10)
        self.assertIn("the pixels fill before the ADC tops out", vals["saturation_adu"]["note"])

    def test_a_camera_that_piles_up_is_left_as_it_was(self):
        for name, k in (("adc", dict(full_well=30000.0)), ("12s", dict(adc_bits=12, full_well=30000.0))):
            r, _t = self.go(name, **k)
            self.assertEqual((r.saturation_how, r.range_top_adu), ("piled", r.saturation_adu))

    # ---- the collapse itself, on made-up pairs
    def well(self, pts):
        def m(x, v):
            return bench.Moments(x, x, v, v, 0.0, 10000, 0, 10000)
        got = bench._well_level([(None, {"L": m(x, v)}) for x, v in pts], ("L",))
        return got and got[0]

    def test_collapse(self):
        line = [(100.0 + s, 2.0 + s / 4) for s in (50, 100, 200, 400, 800, 1600, 3000)]
        self.assertIsNone(self.well(line))
        self.assertEqual(self.well(line + [(3780.0, 3.0), (3781.0, 2.0)]), 3781.0)
        # one noisy pair low on a ladder that never filled is no collapse; on one that did, it does not hide it
        for i in range(len(line) - 1):
            noisy = line[:i] + [(line[i][0], 5000.0)] + line[i + 1:]
            with self.subTest(i):
                self.assertIsNone(self.well(noisy))
                self.assertEqual(self.well(noisy + [(3781.0, 2.0)]), 3781.0)
        self.assertIsNone(self.well(line[:1]))


if __name__ == "__main__":
    unittest.main()
