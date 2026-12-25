"""1.4.0 (John, 24 Dec 2026): the ASI2600MM Pro's spec, a spec that comes after the profile, one entry for equal copies."""
from __future__ import annotations

import os
import shutil

from tests.base import TempData

import instrument
import learn
import report
import shobs_profile as sp
import spec_editor

MM = {"instrume": "ZWO ASI2600MM Pro", "camera_id": "zwo-asi2600mm-pro__g100__o50__bin1", "gain_setting": 100.0,
      "offset": 50, "camera_binning": 1, "e_per_adu_header": 0.242862924933434, "adu_step": 1, "pixel_um": 3.76}


class TestMono(TempData):
    def test_the_spec_is_found_and_is_consistent(self):
        spec = sp.find_spec("ZWO ASI2600MM Pro", (instrument.BUILTIN_SPECS,))
        self.assertEqual(spec_editor.check_spec(spec), [])
        self.assertEqual(sp.spec_at(spec, "read_noise_e", 100), 1.40)
        self.assertEqual(sp.spec_at(spec, "read_noise_e", 0), 3.17)
        for g, header in ((0, 0.768), (100, 0.2429)):                      # what the camera's own frames say
            self.assertAlmostEqual(sp.spec_at(spec, "gain_e_per_adu", g) / header, 1, delta=0.04)
        for g in (-25, 0, 50, 100, 150, 200, 300, 450):                    # full well = gain × the 16-bit range
            self.assertAlmostEqual(sp.spec_at(spec, "full_well_e", g) / 65535 / sp.spec_at(spec, "gain_e_per_adu", g), 1,
                                   delta=0.05)
        got = report.band_qe(spec, "V")
        self.assertAlmostEqual(got["value"], 0.84, delta=0.02)             # absolute: not scaled by the peak again
        self.assertIsNone(got["peak"])

    def test_a_profile_made_before_the_spec_gets_its_numbers(self):
        real = instrument.BUILTIN_SPECS
        instrument.BUILTIN_SPECS = self.path("none")
        try:
            doc = learn.new_camera_doc(MM)
        finally:
            instrument.BUILTIN_SPECS = real
        self.assertEqual(doc["values"]["read_noise_e"]["source"], "estimate")
        doc["values"]["linear_limit_adu"] = sp.record(50000, "ADU", "user")
        path = sp.save_profile(doc, "t")
        self.assertEqual(instrument.refill_saved("t"), [MM["camera_id"]])
        v = sp.load(path)["values"]
        self.assertEqual((v["read_noise_e"]["value"], v["read_noise_e"]["source"]), (1.4, "spec"))
        self.assertEqual((v["qe_peak"]["value"], v["dark_current_e_per_px_s"]["value"]), (0.91, 0.00012))
        self.assertEqual((v["gain_e_per_adu"]["source"], v["linear_limit_adu"]["value"]), ("header", 50000))
        self.assertEqual(instrument.refill_saved("t"), [])                 # once

    def test_equal_copies_are_one_entry(self):
        src = os.path.join(instrument.BUILTIN_SPECS, "zwo-asi2600mc.json")
        mine = sp.profile_path("specs", "zwo-asi2600mc")
        shutil.copyfile(src, mine)
        self.assertEqual([x[0] for x in spec_editor.list_specs() if "2600" in x[0]],
                         ["ZWO ASI2600MC (IMX571) (built in)", "ZWO ASI2600MM Pro (IMX571) (built in)"])
        doc = sp.load(mine)
        doc["curves"]["gain_e_per_adu"][0][1] = 0.8
        sp.write_json(mine, doc)
        self.assertEqual([x[0] for x in spec_editor.list_specs() if "2600MC" in x[0]],
                         ["ZWO ASI2600MC (IMX571) (yours)", "ZWO ASI2600MC (IMX571) (built in; your copy is used)"])
