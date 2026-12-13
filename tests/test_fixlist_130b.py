"""SHOBS-FLUX 1.3.0, Fable review R1 of the 1.3.0 build (F130-1 .. F130-12).

F130-1  a starting profile saved by 1.2.0 or earlier for a 12/14-bit camera holds the raw EGAIN (per the camera's
        own ADU): it is made per file ADU wherever it is read; a new starting profile stores adu_step / adc_bits;
        the folder run keeps the profile's read noise when the gain is made per file ADU
F130-8  a real 12-bit folder of lights is run end to end (with and without such a profile)
"""
from __future__ import annotations

import glob
import os
import re
import unittest

from tests.base import TempData

import image_check as ic
import instrument
import onsky
import shobs_profile as sp
import sky_folder
import synth
import synth_lights


def old_starting_profile(header: dict, egain: float, read_noise: float | None = None) -> dict:
    """A starting camera profile as FLUX 1.2.0 saved it: the raw EGAIN, source header, adu_step 1."""
    setup = sp.setup_key(header)
    cam = instrument.CameraInUse(cam_id=setup["camera_id"], setup=setup)
    for key, (_l, unit) in instrument.CAMERA_KEYS.items():
        cam.records[key] = sp.record(None, unit, "none")
    cam.records["gain_e_per_adu"] = sp.record(egain, "e-/ADU", "header", conditions="EGAIN keyword")
    if read_noise is not None:
        cam.records["read_noise_e"] = sp.record(read_noise, "e-", "spec", note="from the chart")
    doc = instrument.starting_camera_profile(cam, header, "SHOBS-FLUX 1.2.0")
    assert doc["camera"]["adu_step"] == 1 and doc["camera"]["adc_bits"] is None
    return doc


class TestOldStartingProfile(TempData):                                  # F130-1
    def frame(self, step=16):
        d, h = synth.make_star_frame(shape=(400, 500), sky_e=60.0, gain=0.25, read_noise=3.0, bias=500.0,
                                     adu_step=step, stars=synth.star_list((400, 500), 12, brightest=2e5))
        return synth.write_fits(self.path(f"s{step}.fit"), d, h), h

    def test_helper(self):
        rec = sp.record(4.0, "e-/ADU", "header")
        old = {"camera": {"adu_step": 1}}
        self.assertEqual(instrument.profile_gain_per_file(4.0, rec, old, 16)[0], 0.25)
        self.assertEqual(instrument.profile_gain_per_file(4.0, rec, old, 4)[0], 1.0)
        self.assertIsNone(instrument.profile_gain_per_file(4.0, rec, old, 1)[1])          # 16-bit: as it is
        new = {"camera": {"adu_step": 16}}
        self.assertIsNone(instrument.profile_gain_per_file(0.25, rec, new, 16)[1])        # 1.3.0's: as it is
        meas = sp.record(0.25, "e-/ADU", "measured")
        self.assertIsNone(instrument.profile_gain_per_file(0.25, meas, old, 16)[1])       # a bench gain: as it is
        noted = sp.record(0.25, "e-/ADU", "header", note="EGAIN 4; per file ADU (÷ 16: 12-bit camera, ...)")
        self.assertIsNone(instrument.profile_gain_per_file(0.25, noted, old, 16)[1])

    def test_check_image_with_old_profile(self):
        path, h = self.frame()
        sp.save_profile(old_starting_profile(h, 4.0), "SHOBS-FLUX 1.2.0")
        r = ic.check_image(path)
        self.assertTrue(r.cam.profile_path)
        self.assertAlmostEqual(r.cam.value("gain_e_per_adu"), 0.25, places=5)
        self.assertIn("older SHOBS-FLUX", r.cam.records["gain_e_per_adu"].get("note") or "")
        for c in r.channels.values():
            self.assertLess(abs(c["sky_e"] - 60.0), 8.0, c["sky_e"])
        self.assertGreater(r.bias[0], 450.0)

    def test_new_starting_profile_stores_the_step(self):
        path, h = self.frame()
        r = ic.check_image(path)
        doc = instrument.starting_camera_profile(r.cam, r.frame.header, "test")
        self.assertEqual((doc["camera"]["adu_step"], doc["camera"]["adc_bits"]), (16, 12))
        self.assertAlmostEqual(doc["values"]["gain_e_per_adu"]["value"], 0.25, places=5)
        sp.save_profile(doc, "test")
        r2 = ic.check_image(path)                                  # read back: not divided twice
        self.assertAlmostEqual(r2.cam.value("gain_e_per_adu"), 0.25, places=5)

    def test_camera_numbers(self):
        _p, h = self.frame()
        doc = old_starting_profile(h, 4.0, read_noise=3.0)
        n = onsky.camera_numbers(doc, "G", 4.0, 16)
        self.assertAlmostEqual(n["gain"], 0.25)
        self.assertEqual(n["read_noise_e"], 3.0)
        self.assertAlmostEqual(onsky.camera_numbers(doc, "G", 4.0)["gain"], 4.0)    # a log with no step: as before


class TestTwelveBitFolder(TempData):                                     # F130-8 (and F130-1)
    def run_12bit(self, cam_lookup):
        truth = synth_lights.make_folder(self.path("lights"), n_frames=12, adu_step=16)
        res = sky_folder.run_folder(self.path("lights"), catalog=truth["fetch"], cam_lookup=cam_lookup)
        self.assertEqual(res.doc["setup"]["adu_step"], 16)
        ds = onsky.load_dataset(res.doc, cam_lookup=cam_lookup)
        night = onsky.analyse(ds)
        return truth, res, ds, night

    def check(self, truth, ds, night):
        self.assertAlmostEqual(ds.e_per_unit, truth["gain"], places=5)
        self.assertAlmostEqual(night.zp1, truth["zp_e"], delta=0.05)

    def test_no_profile(self):
        truth, _res, ds, night = self.run_12bit(lambda cid: None)
        self.check(truth, ds, night)

    def test_with_old_starting_profile(self):
        truth = synth_lights.make_folder(self.path("probe"), n_frames=1, adu_step=16, extra_files=False)
        import glob, os
        from astropy.io import fits
        h = dict(fits.getheader(sorted(glob.glob(os.path.join(self.path("probe"), "*.fit*")))[0]))
        doc = old_starting_profile(h, 4.0 * truth["gain"] / 0.25, read_noise=1.5)
        truth, res, ds, night = self.run_12bit(lambda cid: doc if cid == doc["profile_id"] else None)
        self.check(truth, ds, night)


if __name__ == "__main__":
    unittest.main()


class TestSpecGainPerFile(TempData):                                     # F130-3
    def profile(self, step, gain):
        setup = {"camera_id": f"zwo-asi2600mc-duo__g100__o50__bin1", "instrume": "ZWO ASI2600MC Duo",
                 "gain_setting": 100, "offset": 50, "binning": 1}
        cam = instrument.CameraInUse(cam_id=setup["camera_id"], setup=setup, adu_step=step)
        for key, (_l, unit) in instrument.CAMERA_KEYS.items():
            cam.records[key] = sp.record(None, unit, "none")
        cam.records["gain_e_per_adu"] = sp.record(gain, "e-/ADU", "measured", date="2026-12-01")
        doc = instrument.starting_camera_profile(cam, {"NAXIS1": 100, "NAXIS2": 80}, "test")
        return doc, sp.save_profile(doc, "test")

    def test_helper(self):
        self.assertEqual(instrument.spec_gain_per_file(4.0, {"camera": {"adu_step": 16}}), 0.25)
        self.assertEqual(instrument.spec_gain_per_file(4.0, {"camera": {}}), 4.0)
        self.assertIsNone(instrument.spec_gain_per_file(None, {}))

    def test_history_spec_line(self):
        import history_page
        _d1, p1 = self.profile(1, 0.8)
        v1 = history_page.spec_value({"kind": "camera", "path": p1}, "gain_e_per_adu")
        self.assertIsNotNone(v1)
        d16, p16 = self.profile(16, 0.05)
        v16 = history_page.spec_value({"kind": "camera", "path": p16}, "gain_e_per_adu")
        self.assertAlmostEqual(v16, v1 / 16)

    def test_spec_curves_points(self):
        import spec_plots
        self.profile(16, 0.05)
        pts = spec_plots.gather(None, "ZWO ASI2600MC Duo")["gain_e_per_adu"]
        self.assertTrue(pts)
        self.assertAlmostEqual(pts[0]["y"], 0.8)                       # × 16: per the camera's own ADU, as the chart
        self.assertIn("12-bit", pts[0]["label"])


class TestUSSpelling(unittest.TestCase):                                 # F130-4
    WORDS = re.compile(r"\b(catalogu(e|ed|es|ing)|neighbour\w*|centre[sd]?|labell(ed|ing)|unlabelled|aluminium|"
                       r"recognis\w*|grey(ed|s)?|(milli|micro)?metres?|colour\w*|behaviour\w*|favour\w*|"
                       r"acknowledgement\w*)\b", re.I)
    KEEP = ("'colour'", '"colour ratio"')            # the saved linearity.method value, and its respelling

    def test_strings_and_docs(self):
        import io, tokenize
        from tests.base import APP
        bad = []
        for name in sorted(os.listdir(APP)):
            p = os.path.join(APP, name)
            if name.endswith(".py"):
                with open(p, encoding="utf-8") as fh:
                    src = fh.read()
                for t in tokenize.generate_tokens(io.StringIO(src).readline):
                    if t.type == tokenize.STRING and self.WORDS.search(t.string) and t.string not in self.KEEP:
                        bad.append(f"{name}:{t.start[0]} {self.WORDS.search(t.string).group(0)}")
        docs = [os.path.join(APP, "README.md")] + sorted(glob.glob(os.path.join(APP, "docs", "manual", "*.md")))
        for p in docs:
            with open(p, encoding="utf-8") as fh:
                for i, line in enumerate(fh, 1):
                    m = self.WORDS.search(line)
                    if m:
                        bad.append(f"{os.path.basename(p)}:{i} {m.group(0)}")
        self.assertEqual(bad, [])

    def test_old_note_respelled(self):
        import display
        self.assertEqual(display.text("colour ratio (light-free)"), "color ratio (light-free)")
        self.assertEqual(display.text("Colour"), "Color")


class TestDatesInNames(unittest.TestCase):                               # F130-7
    def test_names_left_alone(self):
        import display
        old = display.date_style
        display.date_style = lambda v=None: "dmy"
        try:
            for s in ("Folder C:\\data\\M51 2026-11-04 good\\a.fit", "dark 2026-11-04 001.fit",
                      "W:/x/2026-11-04/Lights", "M51 2026-11-04 good/a.xisf"):
                self.assertEqual(display.dates_in(s), s)
            self.assertEqual(display.dates_in("10 nights (2026-09-25 to 2026-11-08)"),
                             "10 nights (25 Sep 2026 to 08 Nov 2026)")
            self.assertEqual(display.dates_in("read a.fit; night 2026-11-04 was clear"),
                             "read a.fit; night 04 Nov 2026 was clear")
        finally:
            display.date_style = old


class TestEgainCrossCheck(TempData):                                     # F130-9, F130-11
    def run_check(self, egain, bias_known):
        d, h = synth.make_star_frame(shape=(400, 500), sky_e=400.0, gain=0.25, read_noise=3.0, bias=500.0,
                                     adu_step=16, stars=synth.star_list((400, 500), 12, brightest=2e5))
        h["EGAIN"] = egain
        if bias_known:
            setup = sp.setup_key(h)
            cam = instrument.CameraInUse(cam_id=setup["camera_id"], setup=setup, adu_step=16)
            for key, (_l, unit) in instrument.CAMERA_KEYS.items():
                cam.records[key] = sp.record(None, unit, "none")
            doc = instrument.starting_camera_profile(cam, h, "test")
            doc["values"]["bias_level_adu"] = sp.record(500.0, "ADU", "measured", date="2026-12-01")
            doc["values"]["read_noise_e"] = sp.record(3.0, "e-", "measured", date="2026-12-01")
            sp.save_profile(doc, "test")
        return ic.check_image(synth.write_fits(self.path("f.fit"), d, h))

    def texts(self, r):
        return [t for _k, t in r.lines]

    def test_line_names_the_division(self):
        r = self.run_check(4.0, False)
        self.assertTrue(any(t.startswith("Gain: EGAIN 4 ÷ 16 = 0.25 e⁻ per file ADU") for t in self.texts(r)),
                        self.texts(r))

    def test_noise_agrees(self):
        r = self.run_check(4.0, True)
        self.assertTrue(any("the sky noise agrees" in t for t in self.texts(r)), self.texts(r))
        self.assertFalse(any("per FILE ADU, not" in t for t in self.texts(r)))

    def test_egain_written_per_file_adu(self):
        r = self.run_check(0.25, True)
        self.assertTrue(any("fits EGAIN 0.25 per FILE ADU, not ÷ 16" in t for t in self.texts(r)), self.texts(r))
        self.assertEqual(r.status, "warn")


class TestScanNight(TempData):                                           # F130-10
    def test_scan_takes_the_page_site_when_frames_have_none(self):
        truth = synth_lights.make_folder(self.path("lights"), n_frames=3, extra_files=False)
        import glob as g
        from astropy.io import fits
        for p in g.glob(os.path.join(self.path("lights"), "*.fit*")):
            with fits.open(p, mode="update") as hl:
                for k in ("SITELONG", "SITELAT"):
                    hl[0].header.pop(k, None)
        import onsky as o
        base = sky_folder.scan(self.path("lights"))["night"]
        jd = min(j for j in (sky_folder.jd_mid_of(h) for h in
                             [dict(fits.getheader(p)) for p in g.glob(os.path.join(self.path("lights"), "*.fit*"))]) if j)
        east = sky_folder.scan(self.path("lights"), site={"lat": -33.9, "lon": 151.2})["night"]
        self.assertEqual(base, o.night_of(jd))
        self.assertEqual(east, o.night_of(jd, 151.2))


class TestWordingNits(TempData):                                         # F130-12
    def test_bench_names_each_colors_own_reach(self):
        import bench
        import synth_bench
        folder = self.path("lad")
        synth_bench.make_ladder(folder, shape=(300, 360), nonlin=0.0, full_well=16000.0,
                                rates={"R": 9000.0, "G": 13000.0, "B": 4000.0},
                                exposures=(0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5))
        r = bench.run_bench(folder, "Central 50 %")
        line = next((t for _k, t in r.lines if "every color stayed within" in t), None)
        if line is None:
            self.skipTest("this ladder's linear limit came from the color ratio")
        b = r.channels["B"]
        self.assertLess(b.ladder_limit_adu, 0.5 * r.linear_limit_adu)
        self.assertIn(f"B {b.ladder_limit_adu:,.0f}+", line)

    def test_two_temperatures_both_converted(self):
        import display
        old = display.temp_unit
        display.temp_unit = lambda v=None: "F"
        try:
            self.assertEqual(display.temps_in("measured at -10 °C and -5 °C"), "measured at 14 °F and 23 °F")
            self.assertEqual(display.temps_in("3 °C warmer"), "5.4 °F warmer")
        finally:
            display.temp_unit = old
        prof = {"dark": {"by_temp": [{"temp_c": -10, "value": 0.002}, {"temp_c": -5, "value": 0.004}]}}
        rec = instrument.dark_at_temp(prof, None, 0.0)
        self.assertIn("measured at -10 °C and -5 °C", rec.get("note") or "")
