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
        self.assertEqual([x["ErrorBehavior"] for x in run[:4]], [0, 2, 0, 0], "a camera that stays warm stops the run")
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
        long = nb.bench_name({"instrume": "X" * 90, "gain_setting": 100})
        self.assertLessEqual(len(long), 60)
        self.assertTrue(long.endswith(" gain 100 bench"))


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
        import numpy as np
        from astropy.io import fits
        for top, name in ((4095, "12 bit"), (16383, "14 bit"), (60000, "full well")):
            p = self.flat(30000)
            h = fits.getheader(p)
            d = np.clip(np.random.default_rng(2).normal(top * 1.02, top * 0.02, (300, 400)), 0, top).astype("uint16")
            fits.PrimaryHDU(d, h).writeto(p, overwrite=True)
            with self.assertRaisesRegex(bench.BenchError, "saturated", msg=name):
                bench.rates_from_test_flat(p)
        bench.rates_from_test_flat(self.flat(3000))                       # dim, but honest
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
    def shoot(self, stray=()):
        """The sequence's frames as NINA 3.2 writes them (headers and FLAT / BIAS folders). stray: (exposure, light)
        flats shot before it, without its name."""
        import datetime as dt
        import numpy as np
        import synth
        cam = dict(gain=0.25, read_noise=1.4, bias=500.0, full_well=15500.0, nonlin=0.0, bayer=None, adc_bits=16)
        rate = next(r for r in range(8000, 60000, 500) if (lambda p: p["drift"] in p["exposures"])(
            bench.plan_ladder({"L": float(r)}, 500.0)))          # the reference is a ladder exposure too
        plan = bench.plan_ladder({"L": float(rate)}, 500.0)
        rng, when = np.random.default_rng(3), dt.datetime(2026, 12, 26, 20, 0)
        shots = [("FLAT", t if t else plan["drift"], f, "") for t, f in stray]
        for x in leaves(nb.sequence(plan, SETUP, True)):
            if kind(x) == "TakeExposure":
                shots.append((x["ImageType"], max(x["ExposureTime"], 0.000032), 1.0, nb.bench_name(SETUP)))
        for n, (typ, t, light, name) in enumerate(shots):
            lit = typ == "FLAT"
            d = synth_bench.flat_frame((200, 300), {"L": rate * cam["gain"] * light if lit else 0.0}, t if lit else 0.0,
                                       rng=rng, **cam)
            when += dt.timedelta(seconds=t + 1.7)
            h = {"IMAGETYP": typ, "EXPOSURE": t, "EXPTIME": t, "DATE-OBS": when.isoformat(timespec="milliseconds"),
                 "XBINNING": 1, "GAIN": 100, "OFFSET": 50, "INSTRUME": SETUP["instrume"], "SET-TEMP": -10.0,
                 "CCD-TEMP": -10.0, "OBJECT": name}
            os.makedirs(self.path(typ), exist_ok=True)
            synth.write_fits(os.path.join(self.path(typ), f"{n:04d}_{t:.2f}s.fits"), d, h)
        return cam

    def test_run(self):
        """The reference exposure is a ladder exposure too, and the test flat (dimmer) lies in the same folder."""
        cam = self.shoot(stray=((None, 0.985),))
        sc = bench.scan_folder(self.path("FLAT"), bias_folder=self.path("BIAS"))
        self.assertEqual(sc.problems, [])
        self.assertTrue(any("1 flat taken before the ladder left out" in t for _k, t in sc.notes), sc.notes)
        res = bench.run_bench(self.path("FLAT"), scan=sc)
        self.assertAlmostEqual(res.gain, cam["gain"], delta=0.01)
        self.assertAlmostEqual(res.read_noise_e, cam["read_noise"], delta=0.1)
        self.assertTrue(res.light_steady)

    def test_hand_made_additions_are_kept(self):
        """Fable round 2: a ladder finished or extended by hand keeps every frame, and says so."""
        from astropy.io import fits
        self.shoot()
        files = sorted(os.listdir(self.path("FLAT")))
        for renamed in (files[4:], files[-6:]):
            for f in files:
                fits.setval(os.path.join(self.path("FLAT"), f), "OBJECT",
                            value="" if f in renamed else nb.bench_name(SETUP).upper())
            sc = bench.scan_folder(self.path("FLAT"), bias_folder=self.path("BIAS"))
            self.assertEqual((sc.problems, 2 * len(sc.flat_pairs)), ([], len(files)))
            self.assertTrue(any(t.startswith(f"⚠ {len(renamed)} flats without") for _k, t in sc.notes), sc.notes)

    def test_ordinary_flats_are_left_alone(self):
        folder = self.path("plain")
        synth_bench.make_ladder(folder, shape=(200, 300))
        sc = bench.scan_folder(folder)
        self.assertFalse([t for _k, t in sc.notes if "left out" in t])


if __name__ == "__main__":
    unittest.main()
