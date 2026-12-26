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

SHA = "8dd6d1845f248d78ca520a747e7320b983a18f3fb4de0f563296169f466ddefc"


class TestOpenWindow(unittest.TestCase):
    def test_every_frame_kind_is_listed(self):
        """John, 26 Dec: "image check can't open a .fz frame": it could read one, but the window hid them."""
        import fnmatch
        for ext in fr.FRAME_EXTS:
            for name in ("tfn0m419-sq32-20261224-0169-e00" + ext, "A" + ext.upper()):
                self.assertTrue(any(fnmatch.fnmatchcase(name, p) for p in fr.FRAME_FILETYPE[1].split()), name)
        for module in ("flux_app.py", "camera_page.py"):
            with open(os.path.join(os.path.dirname(fr.__file__), module), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("filetypes=[frames.FRAME_FILETYPE", text)
            self.assertNotIn("*.xisf", text)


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
        h = lco_header.translate(lco.header(GAIN="N/A", CCDATEMP="UNKNOWN", HEIGHT="N/A", PIXSCALE="N/A", OBSTYPE="GUIDE"))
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

    def test_darks_page_takes_compressed_frames(self):
        import darks
        folder = os.path.dirname(self.path("x"))
        for i in range(3):
            lco.write(self.path(f"elp0m400-sq41-20261220-{i:04d}-b00.fits.fz"), OBSTYPE="BIAS", EXPTIME=0.0)
        lco.write(self.path("elp0m415-sq41-20261220-bias-bin1x1.fits.fz"), OBSTYPE="BIAS", RLEVEL=91, ISMASTER=True)
        sc = darks.scan_darks(folder)
        self.assertEqual([n for n, _w in sc.left_out], ["elp0m415-sq41-20261220-bias-bin1x1.fits.fz"])
        self.assertIn("master", sc.left_out[0][1])

    def test_pointing_is_not_a_plate_solution(self):
        raw = fr.read_header(lco.write(self.path("a-e00.fits.fz")))
        self.assertFalse(sky_folder.has_wcs(raw))
        self.assertIsNotNone(sky_folder.pointing_of(raw))
        self.assertTrue(sky_folder.has_wcs(fr.read_header(lco.write(self.path("a-e91.fits.fz"), RLEVEL=91, WCSERR=0))))

    def test_bench_leaves_lco_masters_out(self):
        import bench
        folder = os.path.dirname(self.path("x"))
        for i in range(4):
            lco.write(self.path(f"elp0m400-sq41-20261220-{i:04d}-b00.fits.fz"), OBSTYPE="BIAS", EXPTIME=0.0)
        lco.write(self.path("elp0m415-sq41-20261220-bias-bin1x1.fits.fz"), OBSTYPE="BIAS", RLEVEL=91, ISMASTER=True, GAIN=1.0)
        lco.write(self.path("elp0m415-sq41-20260505-bpm-full_frame.fits.fz"), OBSTYPE="BPM")
        sc = bench.scan_folder(folder)
        self.assertEqual((len(sc.frames), sum("made by LCO" in t for _k, t in sc.notes)), (4, 2))
        self.assertFalse(any("camera setting" in t for t in sc.problems))

    def test_a_strip_that_stays_is_said(self):
        lco.write(self.path("a-e00.fits.fz"))
        h = lco_header.translate(lco.header(TRIMSEC="[25:200,1:112]", NAXIS1=200, NAXIS2=120))
        self.assertIn("overscan strip", lco_header.strip_words(h))
        self.assertIs(lco_header.trim_header(h), h)

    def test_a_frame_someone_solved_keeps_its_solution(self):
        self.assertIn("CRVAL1", lco_header.translate(lco.header(PLTSOLVD=True)))
        self.assertIn("CRVAL1", lco_header.translate(lco.header(A_ORDER=2)))
        self.assertNotIn("CRVAL1", lco_header.translate(lco.header()))

    def test_a_reduced_frame_counts_as_calibrated(self):
        f = fr.read_frame(lco.write(self.path("a-e91.fits.fz"), RLEVEL=91, GAIN=1.0))
        self.assertTrue(sky_folder._calibrated(f.header, f.history, f.float_samples))
        self.assertEqual(f.setup["e_per_adu"], 1.0)

    def test_telescop_word(self):
        self.assertIsNone(onsky._telescop_word("LCO ELP 0m4-15"))
        self.assertEqual(onsky._telescop_word("ZWO AM5"), "mount name, not a telescope")


class TestFolderRun(TempData):
    def test_a_raw_night_with_only_pointing_coordinates(self):
        """A synthetic night with a known zero point, written as LCO writes one: compressed, an overscan strip, GAIN in
        e-/ADU, and sky coordinates that are 88 arcseconds off."""
        import numpy as np
        from astropy.io import fits
        import synth_lights
        truth = synth_lights.make_folder(self.path("made"), n_frames=10, osc=False, filter="V", wcs=False,
                                         focal_mm=1048.0, pixel_um=3.76, size=(900, 700), seeing_arcsec=2.6,
                                         extra_files=False, ra=348.35, dec=57.17)
        os.makedirs(self.path("lco"))
        for i, p in enumerate(truth["files"]):
            p = p if os.path.isabs(p) else os.path.join(self.path("made"), p)
            with fits.open(p) as hd:
                data, h0 = np.asarray(hd[0].data).astype(np.uint16), dict(hd[0].header)
            full = np.full((data.shape[0] + 34, data.shape[1] + 24), 500, np.uint16)
            full[:data.shape[0], :data.shape[1]] = data
            h = fits.Header()
            for k, v in lco.header(GAIN=truth["gain"], EXPTIME=h0["EXPTIME"], AIRMASS=h0["AIRMASS"], RA=h0["RA"],
                                   DEC=h0["DEC"], CRVAL1=348.35, CRVAL2=57.17 + 88 / 3600, CRPIX1=450.0, CRPIX2=350.0,
                                   TRIMSEC=f"[1:{data.shape[1]},1:{data.shape[0]}]", OBJECT="Field",
                                   **{"DATE-OBS": h0["DATE-OBS"]}).items():
                h[k] = v
            fits.HDUList([fits.PrimaryHDU(), fits.CompImageHDU(full, h, name="SCI")]).writeto(
                self.path(f"lco/elp0m400-sq41-20261220-{i:04d}-e00.fits.fz"))
        res = sky_folder.run_folder(self.path("lco"), catalog=truth["fetch"], cam_lookup=lambda _c: None,
                                    step=lambda _s: None)
        ds = onsky.load_dataset(res.doc, cam_lookup=lambda _c: None)
        night = onsky.analyse(ds)
        self.assertEqual(res.n_frames, 10)
        self.assertAlmostEqual(ds.e_per_unit, truth["gain"], places=6)
        self.assertAlmostEqual(night.zp1, truth["zp_e"], delta=0.04)
        self.assertEqual(ds.camera_id, "sq41-elp-0m4-15__g" + sp._num_part(truth["gain"]) + "__ona__bin1")


if __name__ == "__main__":
    unittest.main()
