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
                       r"recognis\w*|grey(ed|s)?|\w*metres?|colour\w*|behaviour\w*|favour\w*|"
                       r"acknowledgement\w*|per cent|programme|artefact\w*|analogue|organis\w*|normalis\w*|"
                       r"optimis\w*|minimis\w*|maximis\w*|summaris\w*|initialis\w*|capitalis\w*|utilis\w*|"
                       r"afterwards|towards|travell\w*|cancell(ed|ing)|modell\w*|licence|judgement|"
                       r"\w+isation)\b", re.I)
    KEEP = ("'colour'", '"colour ratio"')            # the saved linearity.method value, and its respelling

    def test_strings_and_docs(self):
        import io, tokenize
        from tests.base import APP
        import display
        bad = []
        # Python 3.12 tokenizes an f-string's text as FSTRING_MIDDLE, not STRING (Fable F130-18)
        kinds = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
        pys = [os.path.join(APP, n) for n in sorted(os.listdir(APP)) if n.endswith(".py")]
        pys += sorted(glob.glob(os.path.join(APP, "tools", "*.py")))
        for p in pys:
            name = os.path.relpath(p, APP)
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
            for t in tokenize.generate_tokens(io.StringIO(src).readline):
                if name == "display.py" and t.string.strip("\"'") in display.__dict__["_US_MAP"]:
                    continue                          # the map that respells an older FLUX's notes
                if t.type in kinds and self.WORDS.search(t.string) and t.string not in self.KEEP:
                    bad.append(f"{name}:{t.start[0]} {self.WORDS.search(t.string).group(0)}")
        docs = [os.path.join(APP, "README.md"), os.path.join(APP, "CITATION.cff")]
        docs += sorted(glob.glob(os.path.join(APP, "docs", "manual", "*.md")))
        docs += sorted(glob.glob(os.path.join(APP, "builtin_specs", "*.json")))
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
        self.assertEqual(display.text("photometric nights only; catalogued field stars from APASS DR9"),
                         "photometric nights only; cataloged field stars from APASS DR9")     # F130-17
        self.assertEqual(display.text("grey sky, its neighbours"), "gray sky, its neighbors")
        self.assertEqual(display.text("by J. Grey"), "by J. Grey")                            # F130-29: a name
        self.assertEqual(display.text("field_centre"), "field_centre")                       # not inside a name

    def test_fstrings_are_scanned(self):                                                       # F130-18
        import io, tokenize
        kinds = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
        src = 'x = 1\nmsg = f"The {x} colour is grey"\n'
        texts = [t.string for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type in kinds]
        self.assertTrue(any(self.WORDS.search(t) for t in texts))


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
            # F130-19: a lone slash is not a path (a comet's name, a unit)
            self.assertEqual(display.dates_in("2026-11-04 C/2023 A3 (green (TG))"), "04 Nov 2026 C/2023 A3 (green (TG))")
            self.assertEqual(display.dates_in("0.21 mag/airmass on 2026-11-04"), "0.21 mag/airmass on 04 Nov 2026")
            self.assertEqual(display.dates_in("data/2026-11-04/x"), "data/2026-11-04/x")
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
        synth_lights.make_folder(self.path("lights"), n_frames=3, extra_files=False)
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


class TestR2(TempData):                                                   # Fable R2: F130-13 .. F130-16
    def frame(self, sky_e, gain=0.25, read_noise=1.5, step=16, egain=None, name="f.fit", bias_profile=True,
              shape=(400, 500)):
        d, h = synth.make_star_frame(shape=shape, sky_e=sky_e, gain=gain, read_noise=read_noise, bias=500.0,
                                     adu_step=step, stars=synth.star_list(shape, 12, brightest=2e5))
        if egain is not None:
            h["EGAIN"] = egain
        if bias_profile:
            setup = sp.setup_key(h)
            cam = instrument.CameraInUse(cam_id=setup["camera_id"], setup=setup, adu_step=step)
            for key, (_l, unit) in instrument.CAMERA_KEYS.items():
                cam.records[key] = sp.record(None, unit, "none")
            cam.records["gain_e_per_adu"] = sp.record(gain * step, "e-/ADU", "header")
            doc = instrument.starting_camera_profile(cam, h, "test")
            doc["camera"]["adu_step"], doc["camera"]["adc_bits"] = 1, None        # as 1.2.0 saved it
            doc["values"]["bias_level_adu"] = sp.record(500.0, "ADU", "measured", date="2026-12-01")
            doc["values"]["read_noise_e"] = sp.record(read_noise, "e-", "measured", date="2026-12-01")
            sp.save_profile(doc, "test")
        return synth.write_fits(self.path(name), d, h), h

    def test_quiet_frame_is_checked(self):                                # F130-13
        p, _h = self.frame(0.3)
        r = ic.check_image(p)
        self.assertTrue(any(t.startswith("Gain: EGAIN") for _k, t in r.lines))

    def test_no_agree_beside_a_mismatch(self):                            # F130-16
        for sky in (3.0, 36.0, 400.0):
            p, _h = self.frame(sky, name=f"s{sky}.fit")
            r = ic.check_image(p)
            t = [x for _k, x in r.lines]
            self.assertFalse(any("agrees" in x for x in t) and any("does not match" in x for x in t), t)
            self.assertFalse(any("per FILE ADU, not" in x for x in t), t)

    def test_fourteen_bit_window(self):                                   # F130-16
        p, _h = self.frame(36.0, gain=1.0, read_noise=1.0, step=4)
        r = ic.check_image(p)
        self.assertFalse(any("per FILE ADU, not" in x for _k, x in r.lines))

    def test_step_not_seen_never_multiplies(self):                        # F130-14
        rec = sp.record(0.306, "e-/ADU", "header")
        self.assertIsNone(instrument.profile_gain_per_file(0.306, rec, {"camera": {"adu_step": 16}}, 1)[1])
        self.assertIsNone(instrument.profile_gain_per_file(4.0, rec, {"camera": {"adu_step": 1}}, float("inf"))[1])
        self.assertEqual(instrument.profile_step({"camera": {"adu_step": float("inf")}}), 1)
        self.assertEqual(instrument.profile_step({"camera": {"adu_step": 3}}), 1)

    def test_old_profile_saved_again(self):                              # F130-15
        p, h = self.frame(400.0)
        cid = sp.setup_key(h)["camera_id"]
        r = ic.check_image(p)
        prof = sp.find_camera_profile(cid)
        self.assertEqual(prof["camera"]["adu_step"], 16)
        self.assertAlmostEqual(prof["values"]["gain_e_per_adu"]["value"], 0.25, places=5)
        self.assertTrue(any("older SHOBS-FLUX" in n for n in r.cam.notes))
        self.assertAlmostEqual(r.cam.value("gain_e_per_adu"), 0.25, places=5)
        r2 = ic.check_image(p)                                             # once only
        self.assertFalse(any("older SHOBS-FLUX" in n for n in r2.cam.notes))
        self.assertAlmostEqual(r2.cam.value("gain_e_per_adu"), 0.25, places=5)
        self.assertEqual(prof["revision"], 2)

    def test_old_folder_log_says_so(self):                                # F130-15
        truth = synth_lights.make_folder(self.path("lights"), n_frames=10, adu_step=16)
        res = sky_folder.run_folder(self.path("lights"), catalog=truth["fetch"], cam_lookup=lambda c: None)
        doc = dict(res.doc, setup={k: v for k, v in res.doc["setup"].items() if k != "adu_step"})
        night = onsky.analyse(onsky.load_dataset(doc, cam_lookup=lambda c: None))
        self.assertTrue(any("older than 1.3.0" in t for _k, t in night.lines))
        night2 = onsky.analyse(onsky.load_dataset(res.doc, cam_lookup=lambda c: None))
        self.assertFalse(any("older than 1.3.0" in t for _k, t in night2.lines))


class TestR3(TempData):                                                   # Fable R3: F130-22 .. F130-26
    frame = TestR2.frame

    def test_no_save_when_the_noise_fits_the_raw_gain(self):             # F130-22
        p, h = self.frame(400.0, egain=0.25)                             # this "driver" writes EGAIN per file ADU
        cid = sp.setup_key(h)["camera_id"]
        prof0 = sp.find_camera_profile(cid)
        prof0["values"]["gain_e_per_adu"] = sp.record(0.25, "e-/ADU", "header")
        sp.save_profile(prof0, "test")
        r = ic.check_image(p)
        self.assertTrue(any("per FILE ADU, not" in t for _k, t in r.lines))
        prof = sp.find_camera_profile(cid)
        self.assertEqual(prof["values"]["gain_e_per_adu"]["value"], 0.25)
        self.assertEqual(prof["camera"]["adu_step"], 1)

    def test_roll_back_is_respected(self):                               # F130-22
        import rollback
        p, h = self.frame(400.0)
        cid = sp.setup_key(h)["camera_id"]
        ic.check_image(p)
        self.assertEqual(sp.find_camera_profile(cid)["camera"]["adu_step"], 16)
        path = sp.profile_path("cameras", cid)
        hist = sp.history_of("cameras", cid)
        rollback.roll_back(path, hist[0], "test")
        r = ic.check_image(p)
        self.assertEqual(sp.find_camera_profile(cid)["camera"]["adu_step"], 1)          # left as chosen
        self.assertAlmostEqual(r.cam.value("gain_e_per_adu"), 0.25, places=5)           # still read right

    def test_names_keep_their_spelling(self):                            # F130-23
        import display
        self.assertEqual(display.text("read C:\\data\\grey flats\\centre 01.fit"),
                         "read C:\\data\\grey flats\\centre 01.fit")
        self.assertEqual(display.text("W:/Exoplanet/Catalogue/x.fit"), "W:/Exoplanet/Catalogue/x.fit")
        self.assertEqual(display.text("colours, coloured"), "colors, colored")

    def test_profile_header_gain_line(self):                             # F130-24
        truth = synth_lights.make_folder(self.path("lights"), n_frames=10, adu_step=16)
        import glob as g
        from astropy.io import fits
        h = next(hh for hh in (dict(fits.getheader(q)) for q in sorted(g.glob(os.path.join(self.path("lights"),
                                                                                        "*.fit*"))))
                 if str(hh.get("IMAGETYP")) == "Light")
        doc = old_starting_profile(h, 4.0, read_noise=1.5)
        look = (lambda cid: doc if cid == doc["profile_id"] else None)
        res = sky_folder.run_folder(self.path("lights"), catalog=truth["fetch"], cam_lookup=look)
        old_log = dict(res.doc, setup={k: v for k, v in res.doc["setup"].items() if k != "adu_step"})
        night = onsky.analyse(onsky.load_dataset(old_log, cam_lookup=look))
        t = [x for _k, x in night.lines]
        self.assertFalse(any("older than 1.3.0" in x for x in t), t)
        self.assertFalse(any("there is no camera profile" in x for x in t), t)

    def test_coarse_noise_is_said(self):                                 # F130-25
        p, _h = self.frame(60.0)
        r = ic.check_image(p)
        self.assertTrue(any("too coarse to check" in t for _k, t in r.lines), [t for _k, t in r.lines])


class TestR4(TempData):                                                   # Fable R4: F130-27 .. F130-29
    frame = TestR2.frame

    def test_no_save_unless_the_noise_confirms(self):                    # F130-27
        p, h = self.frame(60.0, name="coarse.fit")                       # noise under 3 steps: not checked
        cid = sp.setup_key(h)["camera_id"]
        r = ic.check_image(p)
        self.assertTrue(any("too coarse to check it against." in t for _k, t in r.lines))
        self.assertEqual(sp.find_camera_profile(cid)["camera"]["adu_step"], 1)
        self.assertAlmostEqual(r.cam.value("gain_e_per_adu"), 0.25, places=5)          # still divided as read

    def test_no_save_without_a_measured_bias(self):                      # F130-27
        p, h = self.frame(400.0, name="nobias.fit")
        cid = sp.setup_key(h)["camera_id"]
        prof = sp.find_camera_profile(cid)
        prof["values"]["bias_level_adu"] = sp.record(None, "ADU", "none")
        sp.save_profile(prof, "test")
        ic.check_image(p)
        self.assertEqual(sp.find_camera_profile(cid)["camera"]["adu_step"], 1)

    def test_derived_full_well_follows_the_gain(self):                   # F130-28
        p, h = self.frame(60.0, name="fw.fit")
        r = ic.check_image(p)
        fw = r.cam.value("full_well_e")
        self.assertLess(fw, (65535 - 500) * 0.25 * 1.05)                  # per file ADU × file range, not × 16

    def test_after_roll_back_it_says_so(self):                           # F130-29
        import rollback
        p, h = self.frame(400.0, name="rb.fit")
        cid = sp.setup_key(h)["camera_id"]
        ic.check_image(p)
        rollback.roll_back(sp.profile_path("cameras", cid), sp.history_of("cameras", cid)[0], "test")
        r = ic.check_image(p)
        self.assertTrue(any("as you put it back" in n for n in r.cam.notes), r.cam.notes)

    def test_gain_line_has_no_stray_bracket(self):                       # F130-29
        p, _h = self.frame(60.0, name="br.fit")
        line = next(t for _k, t in ic.check_image(p).lines if t.startswith("Gain:"))
        self.assertEqual(line.count("("), line.count(")"), line)


class TestR5(TempData):                                                   # Fable R5: F130-30, F130-31
    frame = TestR2.frame

    def test_not_saved_is_said(self):                                     # F130-30
        p, h = self.frame(60.0, name="ns.fit")
        r = ic.check_image(p)
        self.assertTrue(any("read it as it is" in n for n in r.cam.notes), r.cam.notes)
        self.assertEqual(sp.find_camera_profile(sp.setup_key(h)["camera_id"])["camera"]["adu_step"], 1)

    def test_other_roll_back_does_not_block(self):                       # F130-31
        import rollback
        p, h = self.frame(400.0, name="ob.fit")
        cid = sp.setup_key(h)["camera_id"]
        path = sp.profile_path("cameras", cid)
        doc = sp.load(path)
        doc["mode"]["set_temp_c"] = -15.0
        sp.save_profile(doc, "test")                                      # revision 2, then roll back to 1
        rollback.roll_back(path, sp.history_of("cameras", cid)[0], "test")
        self.assertIsInstance(sp.load(path).get("rolled_back"), dict)
        ic.check_image(p)
        self.assertEqual(sp.find_camera_profile(cid)["camera"]["adu_step"], 16)

    def test_capital_at_a_sentence_start(self):                           # F130-31
        import display
        self.assertEqual(display.us_words("Centre of the field. Catalogued stars"), "Center of the field. Cataloged stars")
        self.assertEqual(display.us_words("by J. Grey"), "by J. Grey")
        self.assertEqual(display.us_words("Dr. Grey; NGC 1. Centre"), "Dr. Grey; NGC 1. Centre")   # F130-33

    def test_note_fits_the_case(self):                                    # F130-32
        p, _h = self.frame(60.0, name="q.fit")                            # bias measured, sky too coarse
        n = next(x for x in ic.check_image(p).cam.notes if "older SHOBS-FLUX" in x)
        self.assertIn("more sky", n)
        p2, h2 = self.frame(400.0, egain=0.25, name="raw.fit")             # the undivided gain fits: the ⚠ only
        cid = sp.setup_key(h2)["camera_id"]
        prof = sp.find_camera_profile(cid)
        prof["values"]["gain_e_per_adu"] = sp.record(0.25, "e-/ADU", "header")
        sp.save_profile(prof, "test")
        r = ic.check_image(p2)
        self.assertTrue(any("per FILE ADU, not" in t for _k, t in r.lines))
        self.assertFalse(any("older SHOBS-FLUX" in x for x in r.cam.notes))


class TestMessagesFollowTheChoice(TempData):                             # reshoot find: History's before/after line
    def test_set_msg_and_history_line(self):
        import tkinter as tk
        import display
        import flux_app
        old = display.date_style
        display.date_style = lambda v=None: "dmy"
        try:
            root = tk.Tk()
            try:
                var = tk.StringVar(master=root)
                lab = tk.Label(root)
                flux_app.set_msg(var, lab, "Before 2026-10-20: 20.601 (10); read W:/x/2026-10-20/Lights")
                self.assertEqual(var.get(), "Before 20 Oct 2026: 20.601 (10); read W:/x/2026-10-20/Lights")
            finally:
                root.destroy()
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "history_page.py"),
                      encoding="utf-8") as fh:
                self.assertIn('f"Before {display.day(event)}', fh.read())
        finally:
            display.date_style = old


class TestR8(unittest.TestCase):                                         # Fable R8: F130-34 .. F130-36
    def setUp(self):
        import display
        self.d = display
        self.old = display.date_style
        display.date_style = lambda v=None: "dmy"

    def tearDown(self):
        self.d.date_style = self.old

    def test_live_keeps_names_and_examples(self):
        d = self.d
        self.assertEqual(d.live("✔ Saved to system profile grey-newt-1000mm__x."),
                         "✔ Saved to system profile grey-newt-1000mm__x.")                   # F130-35
        self.assertEqual(d.live(f"type it as {d.ISO_EXAMPLE} or 30 Oct 2026"),
                         f"type it as {d.ISO_EXAMPLE} or 30 Oct 2026")                       # F130-34
        self.assertEqual(d.live("3 lights, one-shot color, plate-solved (TAN), 2026-10-20, Synthetic Field"),
                         "3 lights, one-shot color, plate-solved (TAN), 20 Oct 2026, Synthetic Field")   # F130-36

    def test_pages_say_through_display(self):
        from tests.base import APP
        for name in ("camera_page.py", "sky_page.py", "spec_editor.py"):
            with open(os.path.join(APP, name), encoding="utf-8") as fh:
                src = fh.read()
            body = src[src.index("    def _say("):][:400]
            self.assertIn("display.live(text)", body, name)


if __name__ == "__main__":
    unittest.main()
