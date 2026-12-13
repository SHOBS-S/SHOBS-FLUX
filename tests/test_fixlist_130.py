"""SHOBS-FLUX 1.3.0 (Fable review of 1.2.0): the small findings fixed with the kit sync.

FLUX-3  when both linear-limit answers are 'at least', the higher one is taken (a dim colour's ladder that
        stopped early no longer becomes that colour's limit)
FLUX-7  Check image's Star box: the star's whole light and its 95 %-light radius (labels match what is measured)
FLUX-9  a mono camera's "at least" linear limit has no colour wording
FLUX-10 an exposure-timing offset well above its error is never called "as long as it is told"
FLUX-12 the camera-wide gain's n is the pairs used in the fit, not the pairs shot
FLUX-8  a read-noise-limited sky is a plain note, not a ⚠ (house rule 6); older History rows too
FLUX-13 one set of sensor-temperature keys (frames.TEMP_KEYS) for the scan, the run, Check image, darks, folder runs
"""
from __future__ import annotations

import glob
import os
import unittest

from tests.base import APP, TempData

import bench
import frames
import synth_bench

SHAPE = (300, 360)
REGION = "Central 50 %"


class TestBenchWords(TempData):
    def _run(self, name, **kw):
        folder = self.path(name)
        kw.setdefault("shape", SHAPE)
        synth_bench.make_ladder(folder, **kw)
        return bench.run_bench(folder, REGION)

    def test_mono_limit_has_no_colour_words(self):            # FLUX-9
        r = self._run("mono", bayer=None, nonlin=0.0, full_well=60000.0)
        lim = [t for _k, t in r.lines if "Linear limit" in t]
        self.assertTrue(lim, r.lines)
        for t in lim:
            self.assertNotIn("every color", t)
            self.assertNotIn("One ADC reads all colors", t)

    def test_gain_n_is_pairs_used(self):                      # FLUX-12
        r = self._run("osc")
        used = max(ch.n_gain for ch in r.channels.values())
        self.assertEqual(bench._gain_pairs_used(r), used)
        self.assertLessEqual(used, r.n_flat_pairs)
        vals, _per, _lin = bench.measured_records(r)
        self.assertEqual(vals["gain_e_per_adu"]["n"], used)

    def test_real_small_offset_not_called_as_told(self):      # FLUX-10
        r = self._run("offset", t_offset=0.0015)
        self.assertGreater(abs(r.t_offset), 3 * r.t_offset_sigma)     # measured well above its error...
        self.assertLess(abs(r.t_offset), 0.002)                       # ...but under the 2 ms floor
        line = next(t for _k, t in r.lines if "Exposure-timing offset" in t)
        self.assertNotIn("as long as it is told", line)
        self.assertIn("a little longer than asked, too little to matter above about 1 s", line)

    def test_no_offset_is_as_told(self):
        r = self._run("nooffset", t_offset=0.0)
        line = next(t for _k, t in r.lines if "Exposure-timing offset" in t)
        if abs(r.t_offset) < 3 * r.t_offset_sigma:
            self.assertIn("as long as it is told", line)


class TestTempKeys(TempData):                                  # FLUX-13
    def test_one_tuple_used_everywhere(self):
        self.assertEqual(frames.TEMP_KEYS, ("CCD-TEMP", "CCD_TEMP", "SENSOR-TEMP", "TEMPERAT"))
        for name in ("bench.py", "image_check.py", "darks.py", "sky_folder.py"):
            with open(os.path.join(APP, name), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn('hfloat(f.header, "CCD-TEMP"', src, name)
            self.assertNotIn('hfloat(hdr, "CCD-TEMP"', src, name)
            self.assertNotIn('hfloat(h, "CCD-TEMP"', src, name)

    def test_sensor_temp_only_reaches_the_bench_record(self):
        from astropy.io import fits
        folder = self.path("st")
        synth_bench.make_ladder(folder, shape=SHAPE, bayer=None)
        n = 0
        for p in glob.glob(os.path.join(folder, "**", "*.fit*"), recursive=True):
            with fits.open(p, mode="update") as hl:
                h = hl[0].header
                if "CCD-TEMP" in h:
                    h["SENSOR-TEMP"] = h["CCD-TEMP"]
                    del h["CCD-TEMP"]
                    n += 1
        self.assertGreater(n, 0)
        r = bench.run_bench(folder, REGION)
        self.assertIsNotNone(r.temp_c)
        self.assertAlmostEqual(r.temp_c, -10.0, places=3)


class TestStarBoxLabels(unittest.TestCase):                    # FLUX-7
    def test_labels(self):
        with open(os.path.join(APP, "image_check.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("Star's light (all of it)", src)
        self.assertIn('"95 %-light radius"', src)
        self.assertNotIn('"Light in aperture"', src)
        with open(os.path.join(APP, "docs", "manual", "04-check-image.md"), encoding="utf-8") as fh:
            man = fh.read()
        self.assertIn("**Star's light (all of it)**", man)
        self.assertIn("**95 %-light radius**", man)


class TestReadNoiseNote(unittest.TestCase):                    # FLUX-8
    def test_older_runs_show_it_without_the_icon(self):
        import json
        import history
        row = {"kind": "check", "status": "warn", "summary": json.dumps({"worst": "⚠ read-noise-limited"})}
        self.assertEqual(history.status_text(row), "read-noise-limited")
        row = {"kind": "check", "status": "warn", "summary": json.dumps({"worst": "⚠ gain is a guess"})}
        self.assertEqual(history.status_text(row), "⚠ gain is a guess")

    def test_no_warn_icon_in_the_source(self):
        with open(os.path.join(APP, "image_check.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn('"⚠ Read-noise-limited', src)
        self.assertIn('res.add("info", f"Read-noise-limited:', src)


class TestHigherBoundWins(TempData):                            # FLUX-3
    def test_dim_colour_gets_the_higher_at_least(self):
        folder = self.path("lad")
        synth_bench.make_ladder(folder, shape=SHAPE, nonlin=0.0, full_well=16000.0,
                                rates={"R": 9000.0, "G": 13000.0, "B": 4000.0},
                                exposures=(0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5))
        r = bench.run_bench(folder, REGION)
        b = r.channels["B"]
        self.assertTrue(b.ladder_is_bound)
        self.assertLess(b.ladder_limit_adu, 0.5 * r.linear_limit_adu)      # B's own ladder stopped low...
        self.assertTrue(b.linear_is_bound)
        self.assertAlmostEqual(b.linear_limit_adu, r.linear_limit_adu, delta=1.0)   # ...but it gets the higher bound
        _vals, per, _lin = bench.measured_records(r)
        self.assertGreater(per["B"]["linear_limit_adu"]["value"], 0.9 * r.linear_limit_adu)
        self.assertFalse(any("time ladder found the lower limit" in t for _k, t in r.lines), r.lines)


if __name__ == "__main__":
    unittest.main()
