"""SHOBS-FLUX 1.3.0 (Fable review of 1.2.0): the small findings fixed with the kit sync.

FLUX-1  header EGAIN (and a maker's spec gain) is per the camera's own ADU: ÷ the file's ADU step (16 for 12-bit)
FLUX-2  a FLUX folder run names its night by the site's longitude (one local night, one date, anywhere)
FLUX-3  when both linear-limit answers are 'at least', the higher one is taken (a dim colour's ladder that
        stopped early no longer becomes that colour's limit)
FLUX-6  full well: a pair that only grazes the ADC top no longer reads 1-2 % low and 'the pixels fill first'
FLUX-7  Check image's Star box: the star's whole light and its 95 %-light radius (labels match what is measured)
FLUX-9  a mono camera's "at least" linear limit has no colour wording
FLUX-10 an exposure-timing offset well above its error is never called "as long as it is told"
FLUX-11 history.py (no window) no longer imports the Sky page: the sky run's summary lives in onsky.py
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


class TestEgainPerFileAdu(TempData):                            # FLUX-1
    """EGAIN is per the camera's own ADU; a 12-bit camera's file steps by 16, so per file ADU it is EGAIN / 16."""

    def test_check_image_12_and_14_bit(self):
        import image_check as ic
        import synth
        for step in (1, 4, 16):
            d, h = synth.make_star_frame(shape=(400, 500), sky_e=60.0, gain=0.25, read_noise=3.0, bias=500.0,
                                         adu_step=step, stars=synth.star_list((400, 500), 12, brightest=2e5))
            self.assertAlmostEqual(h["EGAIN"], 0.25 * step)
            r = ic.check_image(synth.write_fits(self.path(f"s{step}.fit"), d, h))
            self.assertAlmostEqual(r.cam.value("gain_e_per_adu"), 0.25, places=4)
            self.assertEqual(r.cam.source("gain_e_per_adu"), "header")
            for c in r.channels.values():
                self.assertLess(abs(c["sky_e"] - 60.0), 8.0, (step, c["sky_e"]))
            self.assertGreater(r.bias[0], 450.0)                              # was 0 for a 12-bit camera
            if step > 1:
                rec = r.cam.records["gain_e_per_adu"]
                self.assertIn(f"÷ {step}", rec.get("note") or "")

    def test_spec_gain_divided_too(self):
        import instrument
        setup = {"camera_id": "nobody", "instrume": "ZWO ASI2600MC Duo", "gain_setting": 100}
        g1 = instrument.camera_in_use(setup).value("gain_e_per_adu")
        g16 = instrument.camera_in_use(setup, adu_step=16).value("gain_e_per_adu")
        self.assertEqual(instrument.camera_in_use(setup).source("gain_e_per_adu"), "spec")   # the built-in chart
        self.assertAlmostEqual(g16, g1 / 16, places=5)

    def test_dark_run_gain(self):
        import darks
        per, src, g = darks._gain_for({"camera_id": "nobody", "e_per_adu": 4.0}, ("R", "G", "B"), 16)
        self.assertEqual(src, "header")
        self.assertAlmostEqual(g, 0.25)
        self.assertTrue(all(abs(v - 0.25) < 1e-9 for v in per.values()))

    def test_on_sky_reader(self):
        import onsky
        self.assertAlmostEqual(onsky.camera_numbers(None, "G", 4.0, 16)["gain"], 0.25)
        self.assertAlmostEqual(onsky.camera_numbers(None, "G", 4.0)["gain"], 4.0)        # an older log: as before
        self.assertAlmostEqual(onsky.camera_numbers(None, "G", 4.0, None)["gain"], 4.0)
        with open(os.path.join(APP, "sky_folder.py"), encoding="utf-8") as fh:
            self.assertIn('"adu_step": step0', fh.read())                                # the folder run writes it


class TestFullWellGrazing(TempData):                             # FLUX-6
    def _fw(self, name, top, **kw):
        folder = self.path(name)
        synth_bench.make_ladder(folder, shape=SHAPE, bayer=None, **kw,
                                exposures=(0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 1.0, 1.1, 1.15, top))
        return bench.run_bench(folder, REGION)

    def test_grazing_pair_reads_the_adc_top(self):
        truth = (65535 - 500) * 0.25
        for top in (1.205, 1.225, 1.24, 1.4):        # 0.4 %, 17 %, 54 %, 100 % of the top pair's pixels clipped
            r = self._fw(f"g{top}", top, full_well=40000.0, nonlin=0.0, rates={"L": 13300.0})
            ch = r.channels["L"]
            self.assertEqual(ch.full_well_how, "ADC top", top)
            self.assertLess(abs(r.full_well_e / truth - 1), 0.01, (top, r.full_well_e))
            self.assertTrue(any("ADC tops out first" in t for _k, t in r.lines), r.lines)

    def test_well_limited_camera_unchanged(self):
        r = self._fw("w", 10.0, full_well=12000.0)
        self.assertEqual(r.channels["L"].full_well_how, "well")
        self.assertLess(abs(r.full_well_e / 12000.0 - 1), 0.03, r.full_well_e)


class TestHistoryNeedsNoTk(unittest.TestCase):                   # FLUX-11
    def test_relearn_without_tk(self):
        import subprocess
        import sys
        code = ("import sys, unittest\n"
                "sys.modules['tkinter'] = None\n"
                f"sys.path.insert(0, {APP!r})\n"
                "import tests.test_fixlist_110 as t\n"
                "s = unittest.TestLoader().loadTestsFromName('TestRelearnProfiles.test_new_revision_once', t)\n"
                "r = unittest.TextTestRunner(stream=open('/dev/null', 'w') if sys.platform != 'win32' else None)"
                ".run(s)\n"
                "assert 'sky_page' not in sys.modules, 'sky_page was imported'\n"
                "sys.exit(0 if r.wasSuccessful() else 1)\n")
        r = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_names_moved_to_onsky(self):
        import onsky
        for name in ("onsky_nights", "sky_summary", "sky_status", "sky_values", "night_status"):
            self.assertTrue(callable(getattr(onsky, name)), name)
        with open(os.path.join(APP, "history.py"), encoding="utf-8") as fh:
            self.assertNotIn("import sky_page", fh.read())


class TestNightBySiteLongitude(unittest.TestCase):              # FLUX-2
    @staticmethod
    def jd(y, mo, d, h, mi):
        from datetime import datetime, timezone
        return datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp() / 86400.0 + 2440587.5

    def test_one_local_night_one_date_east_of_utc8(self):
        import onsky
        a = onsky.night_of(self.jd(2026, 12, 10, 9, 30), 151.2)     # Sydney 20:30 local
        b = onsky.night_of(self.jd(2026, 12, 10, 14, 30), 151.2)    # Sydney 01:30 local, the same night
        self.assertEqual((a, b), ("2026-12-10", "2026-12-10"))
        self.assertEqual(onsky.night_of(self.jd(2026, 12, 10, 9, 30)), "2026-12-09")   # no longitude: the old rule

    def test_americas_unchanged(self):
        import onsky
        for h, mi in ((0, 0), (5, 0), (10, 30)):                    # NC 19:00, 00:00, 05:30 EST
            t = self.jd(2026, 12, 11, h, mi)
            self.assertEqual(onsky.night_of(t, -81.9), "2026-12-10")
            self.assertEqual(onsky.night_of(t), "2026-12-10")

    def test_east_longitude_written_0_to_360(self):
        import onsky
        t = self.jd(2026, 12, 11, 5, 0)
        self.assertEqual(onsky.night_of(t, 200.0), onsky.night_of(t, -160.0))
        self.assertEqual(onsky.night_of(t, "nonsense"), onsky.night_of(t))


class TestButtonsDarkenWhenPressed(TempData):                     # Fable X-13 (house rule)
    def test_every_button_style(self):
        import tkinter as tk
        from tkinter import ttk
        import style
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        try:
            root.withdraw()
            style.setup(root)
            st = ttk.Style(root)

            def lum(c):
                r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
                return 0.299 * r + 0.587 * g + 0.114 * b
            for name in ("Green.TButton", "Step.TButton", "StepOn.TButton", "TButton"):
                base = st.lookup(name, "background")
                pressed = st.lookup(name, "background", ("pressed",))
                disabled = st.lookup(name, "background", ("disabled",))
                self.assertLess(lum(pressed), lum(base), (name, base, pressed))       # darker, never paler
                self.assertNotEqual(disabled, base, name)                              # a disabled button looks it
                self.assertEqual(str(st.lookup(name, "relief", ("pressed",))), "sunken", name)
        finally:
            root.destroy()

    def test_no_dim_swap_left(self):
        with open(os.path.join(APP, "style.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("GreenDim", src)
        self.assertNotIn("GREEN_DIM", src)


if __name__ == "__main__":
    unittest.main()
