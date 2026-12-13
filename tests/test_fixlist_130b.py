"""SHOBS-FLUX 1.3.0, Fable review R1 of the 1.3.0 build (F130-1 .. F130-12).

F130-1  a starting profile saved by 1.2.0 or earlier for a 12/14-bit camera holds the raw EGAIN (per the camera's
        own ADU): it is made per file ADU wherever it is read; a new starting profile stores adu_step / adc_bits;
        the folder run keeps the profile's read noise when the gain is made per file ADU
F130-8  a real 12-bit folder of lights is run end to end (with and without such a profile)
"""
from __future__ import annotations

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
