"""1.4.0 (#10): Las Cumbres Observatory frames: compressed files, frame types, site, gain, and one setup per site."""
from __future__ import annotations

import hashlib
import os
import unittest

from tests import lco_sample as lco
from tests.base import TempData

import frames as fr
import lco_header
import onsky
import shobs_profile as sp
import sky_folder

SHA = "2d63b93d705ac468349a87be1dddaabe79622aed8aa46894d0ac07b547aa9a72"


class TestHeader(unittest.TestCase):
    def test_the_shared_copy(self):
        with open(lco_header.__file__, "rb") as fh:
            text = fh.read().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(text).hexdigest(), SHA, "lco_header.py changed: change SHOBS-P's copy and "
                                                               "both tests' hash with it")

    def test_usual_keywords(self):
        h = lco_header.translate(lco.header())
        self.assertEqual((h["TELESCOP"], h["INSTRUME"]), ("LCO ELP 0m4-15", "sq41 ELP 0m4-15"))
        self.assertEqual((h["IMAGETYP"], h["SITELAT"], h["SITELONG"], h["SITEELEV"]),
                         ("Light Frame", 30.679967, -104.015036, 2042.08))
        self.assertEqual((h["EGAIN"], h["XPIXSZ"], h["APTDIA"], h["XBINNING"], h["CCD-TEMP"]), (0.78, 3.76, 350.0, 1, 5.0))
        self.assertAlmostEqual(h["FOCALLEN"], 1048, delta=1)
        self.assertEqual(lco_header.translate(h), h)                       # twice changes nothing

    def test_others_are_left_alone(self):
        for h in ({"TELESCOP": "ZWO AM5", "GAIN": 100, "OBSTYPE": "BIAS"}, {}, {"ORIGIN": "Harvard-Smithsonian CfA"}):
            self.assertIs(lco_header.translate(h), h)
        self.assertEqual(lco_header.translate(lco.header(EGAIN=0.5, FOCALLEN=900.0))["EGAIN"], 0.5)

    def test_other_lco_telescopes(self):
        h = lco_header.translate(lco.header(TELID="1m0a", TELESCOP="1m0-08", INSTRUME="fa05", SITEID="tfn",
                                            DETECTID="DB-29", CCDXPIXE=1.5e-05, PIXSCALE=0.389))
        self.assertEqual((h["TELESCOP"], h["APTDIA"], h["XPIXSZ"]), ("LCO TFN 1m0-08", 1000.0, 15.0))
        old = lco_header.translate(lco.header(INSTRUME="kb27", DETECTID="SBIG"))
        self.assertNotIn("APTDIA", old)                                    # an older 0.4 m Meade: not guessed

    def test_values_that_say_nothing(self):
        h = lco_header.translate(lco.header(GAIN="N/A", CCDATEMP="UNKNOWN", HEIGHT="N/A", PIXSCALE="N/A", OBSTYPE="BPM"))
        for k in ("EGAIN", "CCD-TEMP", "SITEELEV", "FOCALLEN", "IMAGETYP"):
            self.assertNotIn(k, h)

    def test_a_camera_that_moved_is_another_setup(self):
        ids = {sp.setup_key(lco_header.translate(lco.header(SITEID=s, TELESCOP=t, INSTRUME="sq35")))["camera_id"]
               for s, t in (("lsc", "0m4-12"), ("ogg", "0m4-06"))}
        self.assertEqual(len(ids), 2)
        self.assertTrue(all(lco_header.is_lco_camera_id(i) for i in ids))
        self.assertFalse(lco_header.is_lco_camera_id("zwo-asi2600mc-air__g100__o50__bin1"))


class TestFrames(TempData):
    def test_compressed_frames_by_kind(self):
        for name, obstype, kind in (("e00", "EXPOSE", "light"), ("b00", "BIAS", "bias"), ("d00", "DARK", "dark"),
                                    ("f00", "SKYFLAT", "flat")):
            p = lco.write(self.path(f"elp0m400-sq41-20261220-0112-{name}.fits.fz"), OBSTYPE=obstype)
            self.assertEqual(fr.kind_of(fr.read_header(p), p), kind)
            f = fr.read_frame(p)
            self.assertEqual((f.kind, f.data.shape), (kind, (112, 190)))    # without the overscan strip
            self.assertGreater(float(f.data.min()), 400.0)
        self.assertEqual(len(fr.list_frames(os.path.dirname(p))), 4)

    def test_pieces_are_refused_in_words(self):
        p = lco.write(self.path("elp1m008-fa16-20261220-0001-e00.fits.fz"), pieces=4)
        with self.assertRaisesRegex(fr.FrameError, "4 pieces"):
            fr.read_frame(p)

    def test_bench_region_of_a_compressed_frame(self):
        import bench
        p = lco.write(self.path("a-f00.fits.fz"), OBSTYPE="SKYFLAT")
        got = bench.read_region(p, (slice(10, 40), slice(20, 60)))
        self.assertEqual(got.shape, (30, 40))
        self.assertTrue((got == fr.read_frame(p).data[10:40, 20:60]).all())

    def test_folder_scan(self):
        for i in range(3):
            lco.write(self.path(f"elp0m400-sq41-20261220-{i:04d}-e00.fits.fz"),
                      **{"DATE-OBS": f"2026-12-21T01:30:{17 + 10 * i}.0"})
        lco.write(self.path("elp0m400-sq41-20261220-0030-b00.fits.fz"), OBSTYPE="BIAS")
        r = sky_folder.scan(os.path.dirname(self.path("x")), site={"lat": 35.0, "lon": 100.0})
        self.assertEqual((r["n_lights"], r["others"], r["band"], r["night"]), (3, {"bias": 1}, "V", "2026-12-20"))
        self.assertEqual(r["telescope"], {"name": "LCO ELP 0m4-15", "aperture_mm": 350.0, "elevation_m": 2042.08,
                                          "lat": 30.679967, "lon": -104.015036})
        self.assertAlmostEqual(r["focal"], 1048, delta=1)

    def test_telescop_word(self):
        self.assertIsNone(onsky._telescop_word("LCO ELP 0m4-15"))
        self.assertEqual(onsky._telescop_word("ZWO AM5"), "mount name, not a telescope")


if __name__ == "__main__":
    unittest.main()
