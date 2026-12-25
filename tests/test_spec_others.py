"""1.4.0 (John, 24 Dec 2026): "spec data on all cameras that are in our saved systems": LCO's QHY600s and Moeller's Andor."""
from __future__ import annotations

import os

from tests.base import TempData

import instrument
import learn
import report
import shobs_profile as sp
import spec_editor
import spec_plots

ANDOR = "Andor CCD/EMCCD (SDK2) (ASCOM)"


def lco(name):
    slug = sp.slug(name)
    return {"instrume": name, "camera_id": f"{slug}__g0p77__ona__bin1", "gain_setting": 0.77, "offset": None,
            "camera_binning": 1, "e_per_adu_header": 0.77, "adu_step": 1, "pixel_um": 3.76}


class TestOthers(TempData):
    def andor(self, sensor):
        key = {"instrume": ANDOR, "camera_id": "andor-ccd-emccd-sdk2-ascom__g1__ona__bin1", "gain_setting": 1.0,
               "offset": None, "camera_binning": 1, "adu_step": 1, "pixel_um": 13.5}
        doc = learn.new_camera_doc(key)
        doc["camera"]["sensor"] = sensor
        doc["values"]["read_noise_e"] = sp.record(11.35, "e-", "user")
        doc["values"]["dark_current_e_per_px_s"] = sp.record(0.121, "e-/px/s", "user")
        sp.save_profile(doc, "t")
        return doc

    def test_every_built_in_spec_is_sound(self):
        for name in os.listdir(instrument.BUILTIN_SPECS):
            doc = sp.load(os.path.join(instrument.BUILTIN_SPECS, name))
            self.assertEqual(spec_editor.check_spec(doc), [], name)
            self.assertEqual(doc["spec_id"] + ".json", name)

    def test_lco_cameras(self):
        for name in ("sq31 ELP 0m4-14", "sq32 TFN 0m4-19", "sq41 ELP 0m4-15"):
            self.assertEqual(instrument.find_spec(name)["spec_id"], "lco-qhy600")
        for name in ("sq41", "fa03 LSC 1m0-05", "ZWO ASI2600MM Mini", None, ""):
            self.assertIsNone(instrument.find_spec(name), name)
        v = learn.new_camera_doc(lco("sq32 TFN 0m4-19"))["values"]
        self.assertEqual((v["read_noise_e"]["value"], v["read_noise_e"]["source"]), (3.3, "spec"))
        self.assertEqual((v["gain_e_per_adu"]["value"], v["gain_e_per_adu"]["source"]), (0.77, "header"))
        self.assertEqual((v["qe_peak"]["value"], v["dark_current_e_per_px_s"]["value"]), (0.8, 0.025))
        got = report.band_qe(instrument.find_spec("sq41 ELP 0m4-15"), "V")
        self.assertAlmostEqual(got["value"], 0.72, delta=0.03)

    def test_the_andor_is_known_by_its_sensor(self):
        self.assertIsNone(instrument.find_spec(ANDOR))                     # any Andor camera has this name
        doc = self.andor("iKon-M 934 BV")
        self.assertIsNone(instrument.find_spec(ANDOR, doc["camera"]))
        doc = self.andor("iKon-L DZ936N-BV-287 (back-illuminated, midband AR)")
        self.assertEqual(report.camera_spec(doc)["spec_id"], "andor-ikon-l-936-bv")
        self.assertEqual(instrument.find_spec(ANDOR)["spec_id"], "andor-ikon-l-936-bv")
        self.assertIsNone(instrument.find_spec("Andor Zyla"))
        instrument.refill_saved("t")
        v = sp.load(sp.profile_path("cameras", doc["profile_id"]))["values"]
        self.assertEqual((v["read_noise_e"]["value"], v["dark_current_e_per_px_s"]["value"]), (11.35, 0.121))
        self.assertAlmostEqual(report.band_qe(report.camera_spec(doc), "SI", doc)["value"], 0.81, delta=0.03)

    def test_measured_points_are_drawn_on_the_lco_spec(self):
        doc = learn.new_camera_doc(lco("sq41 ELP 0m4-15"))
        doc["values"]["read_noise_e"] = sp.record(3.15, "e-", "measured")
        sp.save_profile(doc, "t")
        spec = instrument.find_spec("sq41 ELP 0m4-15")
        self.assertEqual([p["y"] for p in spec_plots.gather(spec, "LCO QHY600")["read_noise_e"]], [3.15])
