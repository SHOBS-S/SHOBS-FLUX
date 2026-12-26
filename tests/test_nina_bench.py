"""The bench ladder as a NINA sequence (1.4.0, John 26 Dec 2026)."""
from __future__ import annotations

import json
import os
import unittest

from tests.base import TempData
from tests.test_camera_page import HAVE_TK

import bench
import nina_bench as nb
import synth_bench

HERE = os.path.dirname(os.path.abspath(__file__))
SETUP = {"instrume": "ZWO ASI2600MM Pro", "gain_setting": 100.0, "offset": 50.0, "set_temp_c": -10.0, "binning": 1}


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def kind(o):
    return o["$type"].split(",")[0].split(".")[-1]


def leaves(root):
    """The instructions in the order NINA runs them (no container repeats)."""
    out = []
    for x in root["Items"]["$values"]:
        out += leaves(x) if "Items" in x else [x]
    return out


class TestSequence(unittest.TestCase):
    def setUp(self):
        self.plan = bench.plan_ladder({"L": 30000.0}, 500.0)

    def test_order_matches_the_written_plan(self):
        run = leaves(nb.sequence(self.plan, SETUP))
        self.assertEqual([kind(x) for x in run[:3]], ["MessageBox", "CoolCamera", "WaitForTimeSpan"])
        self.assertEqual((run[1]["Temperature"], run[2]["Time"]), (-10.0, 1800.0))
        self.assertEqual(kind(run[-1]), "WarmCamera")
        shots = run[3:-1]
        self.assertEqual({kind(x) for x in shots}, {"TakeExposure"})
        self.assertEqual({(x["ImageType"], x["Gain"], x["Offset"], x["Binning"]["X"]) for x in shots},
                         {("FLAT", 100, 50, 1)})
        ex, r = self.plan["exposures"], self.plan["drift"]
        h = (len(ex) + 1) // 2
        want = [r] + ex[:h] + [r] + ex[h:] + [r]
        self.assertEqual([x["ExposureTime"] for x in shots], [t for t in want for _k in range(2)])
        self.assertEqual(len(shots), nb.frame_counts(self.plan, False)[0])

    def test_bias_first(self):
        run = leaves(nb.sequence(self.plan, SETUP, bias=True))
        self.assertEqual([kind(x) for x in run[:2]], ["MessageBox", "CoolCamera"])
        self.assertIn("Panel OFF", run[0]["Text"])
        self.assertEqual({(x["ImageType"], x["ExposureTime"]) for x in run[2:42]}, {("BIAS", 0.0)})
        self.assertIn("Panel ON", run[42]["Text"])
        self.assertEqual(kind(run[43]), "WaitForTimeSpan")
        self.assertEqual(sum(kind(x) == "CoolCamera" for x in run), 1)

    def test_nothing_moves(self):
        for bias in (False, True):
            used = {o["$type"].split(",")[0] for o in walk(nb.sequence(self.plan, SETUP, bias)) if "$type" in o}
            items = {t.split("SequenceItem.")[1] for t in used if ".SequenceItem." in t and "ObservableColl" not in t}
            self.assertEqual(items, {"Camera.CoolCamera", "Camera.WarmCamera", "Imaging.TakeExposure",
                                     "Utility.MessageBox", "Utility.WaitForTimeSpan"})

    def test_format_is_ninas(self):
        with open(os.path.join(HERE, "nina_template.json"), encoding="utf-8") as fh:
            theirs = {o["$type"]: list(o) for o in walk(json.load(fh)) if "$type" in o}
        root = nb.sequence(self.plan, SETUP, True)
        ours = {o["$type"]: list(o) for o in walk(root) if "$type" in o}
        for t, keys in ours.items():
            if t in theirs:
                self.assertEqual(keys, theirs[t], t)
        self.assertEqual({t.split(",")[0].split(".")[-1] for t in set(ours) - set(theirs)}, {"MessageBox"})
        ids = [int(o["$id"]) for o in walk(root) if "$id" in o]
        self.assertEqual(ids, list(range(1, len(ids) + 1)))
        by = {o["$id"]: o for o in walk(root) if "$id" in o}
        for o in list(by.values()):
            if "Items" in o:
                for x in o["Items"]["$values"]:
                    self.assertEqual(x["Parent"], {"$ref": o["$id"]})
        self.assertEqual(json.loads(nb.text(root)), root)

    def test_settings_not_known(self):
        root = nb.sequence(self.plan, {"gain_setting": None, "offset": None, "set_temp_c": None})
        run = leaves(root)
        self.assertFalse({"CoolCamera", "WarmCamera"} & {kind(x) for x in run})
        shot = next(x for x in run if kind(x) == "TakeExposure")
        self.assertEqual((shot["Gain"], shot["Offset"], shot["Binning"]["X"]), (-1, -1, 1))

    def test_name(self):
        self.assertEqual(nb.bench_name(SETUP), "ZWO ASI2600MM Pro gain 100 bench")
        self.assertEqual(nb.bench_name({"instrume": "A/B: «x»", "gain_setting": None}), "A B x bench")
        self.assertEqual(nb.bench_name({}), "Camera bench")


class TestTestFlat(TempData):
    def flat(self, level, t=1.0):
        import numpy as np
        from astropy.io import fits
        h = fits.Header()
        h["EXPTIME"], h["IMAGETYP"], h["GAIN"], h["OFFSET"] = t, "FLAT", 100, 50
        h["INSTRUME"], h["SET-TEMP"], h["XBINNING"] = "ZWO ASI2600MM Pro", -10.0, 1
        d = np.clip(np.random.default_rng(1).normal(level, 50, (300, 400)), 0, 65535).astype("uint16")
        p = self.path(f"flat{int(level)}.fits")
        fits.PrimaryHDU(d, h).writeto(p, overwrite=True)
        return p

    def test_saturated_is_refused(self):
        with self.assertRaisesRegex(bench.BenchError, "saturated"):
            bench.rates_from_test_flat(self.flat(65535))
        rates, bias, t = bench.rates_from_test_flat(self.flat(30000))
        self.assertAlmostEqual(list(rates.values())[0], 29500, delta=30)

    @unittest.skipUnless(HAVE_TK, "needs a display (run under xvfb-run)")
    def test_dialog(self):
        import camera_page
        import flux_app
        app = flux_app.App(testing=True)
        self.addCleanup(app.destroy)
        app.update()
        d = camera_page.PlanDialog(app.camera_page)
        self.assertTrue(d.nina_btn.instate(["disabled"]) and d.copy_btn.instate(["disabled"]), "no plan yet")
        d.flat_path = self.flat(65535)
        d.make()
        self.assertIn("✖ No plan: the test flat is saturated", d.text.get("1.0", "end"))
        self.assertTrue(d.nina_btn.instate(["disabled"]))
        d.flat_path = self.flat(30000)
        d.make()
        self.assertTrue(d.nina_btn.instate(["!disabled"]))
        self.assertIn("gain 100, offset 50, -10 °C, bin 1", d.text.get("1.0", "end"))
        out = self.path("bench.json")
        real = camera_page.filedialog.asksaveasfilename
        asked = {}
        camera_page.filedialog.asksaveasfilename = lambda **k: asked.update(k) or out
        try:
            d.nina_btn.invoke()
        finally:
            camera_page.filedialog.asksaveasfilename = real
        self.assertEqual(asked["initialfile"], "FLUX ZWO ASI2600MM Pro gain 100 bench.json")
        with open(out, encoding="utf-8") as fh:
            run = leaves(json.load(fh))
        self.assertEqual(run[1]["Temperature"], -10.0)
        self.assertTrue(d.msg.get().startswith("✔ Saved bench.json"))
        self.assertIn("Bias folder…", d.msg.get())
        d.destroy()


class TestFluxReadsIt(TempData):
    def test_frames_as_nina_saves_them(self):
        """A ladder split into NINA's FLAT and BIAS folders runs with Flats folder and Bias folder."""
        import shutil
        src = self.path("all")
        synth_bench.make_ladder(src, shape=(200, 300))
        from astropy.io import fits
        os.makedirs(self.path("BIAS"))
        for f in sorted(os.listdir(src)):
            p = os.path.join(src, f)
            if f.lower().endswith((".fits", ".fit")) and "bias" in str(fits.getheader(p).get("IMAGETYP", "")).lower():
                shutil.move(p, self.path("BIAS"))
        sc = bench.scan_folder(src, bias_folder=self.path("BIAS"))
        self.assertFalse(sc.problems, sc.problems)


if __name__ == "__main__":
    unittest.main()
