"""FLUX 1.1.0 (1 Dec 2026): GitHub SHOBS-FLUX #5, on-sky nights judged in photometric stretches (John's calls: k
needs an airmass span of 0.25, the shortest stretch is 30 minutes / 3 bins, the cirrus guard is 0.05 mag fainter
than the established zero point, every saved run is judged again and each system profile is learned again as a new
revision), dew told from cloud, the night's timeline plot, and the nits: whole cell text on hover in the Sky table,
the status line's zero point to three places, the busy bar's 1-pixel spacer."""
from __future__ import annotations

import math
import os
import unittest

import numpy as np

from tests.base import TempData

import onsky  # noqa: E402
import shobs_profile as sp  # noqa: E402
import synth_sky  # noqa: E402


def lookup(_cid):
    return synth_sky.camera_profile()


def analyse(doc, k_prior=None, zp_ref=None):
    return onsky.analyse(onsky.load_dataset(doc, lookup), k_prior, 356, 300, zp_ref)


def dim(doc, mags):
    """Dim every star of frame i by mags[i] (thin cloud, dew)."""
    for f, a in zip(doc["frames"], mags):
        for st in f["stars"].values():
            st["flux"] = round(st["flux"] * 10 ** (-0.4 * a), 3)
    return doc


class TestStretches(unittest.TestCase):
    def test_clear_night_is_one_stretch(self):
        doc, t = synth_sky.make_log(n_frames=160)
        r = analyse(doc)
        self.assertTrue(r.photometric)
        self.assertEqual(len(r.stretches), 1)
        self.assertGreaterEqual(r.phot_hours, 0.95 * r.run_hours)
        self.assertLess(abs(r.zp1 - t["zp1"]), 0.01)
        self.assertLess(abs(r.k - t["k"]), 0.02)
        self.assertTrue(any(x.startswith("✔ Photometric for all") for _, x in r.lines), r.lines)
        s = onsky.night_summary(r)
        self.assertEqual(len(s["stretches"]), 1)
        self.assertAlmostEqual(s["phot_hours"], r.phot_hours, places=2)

    def test_cloud_in_the_middle_keeps_both_ends(self):
        doc, t = synth_sky.make_log(n_frames=200, airmass=(1.2, 1.25))
        n = len(doc["frames"])
        dim(doc, [0.3 if 0.4 * n <= i < 0.6 * n else 0.0 for i in range(n)])
        r = analyse(doc)
        clear = [s for s in r.stretches if s.counted]
        self.assertEqual(len(clear), 2, [(s.zp1, s.cirrus) for s in r.stretches])
        self.assertLess(abs(r.zp1 - t["zp1"]), 0.01)                  # the cloud is not in the night's zero point
        self.assertTrue(clear[0].jd1 < clear[1].jd0)
        thin = [s for s in r.stretches if s.cirrus]                   # the steady 0.3 mag dim part
        self.assertEqual(len(thin), 1)
        self.assertEqual(thin[0].cirrus_words, "the night's clearest stretch")
        self.assertFalse(any(k == "warn" for k, _ in r.lines), r.lines)   # cloud: plain notes only
        import sky_page
        self.assertEqual(sky_page.night_status(r), "ok")
        self.assertTrue(sky_page.phot_words(r).startswith("✔ "))
        self.assertIn("/", sky_page.phot_words(r))

    def test_shortest_stretch_is_30_minutes(self):
        # 63 s frames: a clear 25-minute window between clouds is not a stretch, a 35-minute one is
        for minutes, want in ((25, 0), (35, 1)):
            doc, _t = synth_sky.make_log(n_frames=200, airmass=(1.2, 1.22))
            jd = np.array([f["jd_mid"] for f in doc["frames"]])
            mid = jd[len(jd) // 2]
            clear = np.abs(jd - mid) * 1440.0 <= minutes / 2.0
            synth_sky.ragged_cloud(doc)
            for f, c, j in zip(doc["frames"], clear, jd):
                a = synth_sky.RAGGED[int((j - jd.min()) * 144.0) % len(synth_sky.RAGGED)]
                for st in f["stars"].values():                     # clear inside the window, 0.2 mag more cloud
                    st["flux"] = st["flux"] * 10 ** (0.4 * a if c else -0.4 * 0.2)  # outside it
            r = analyse(doc)
            got = [s for s in r.stretches if s.counted]
            self.assertEqual(len(got), want, (minutes, [(s.n_bins, s.hours) for s in got]))
            if got:
                self.assertGreaterEqual(got[0].hours * 60.0 + 1.5, onsky.STRETCH_MIN_MINUTES)

    def test_meridian_flip_starts_a_new_stretch_and_steps_are_not_cloud(self):
        doc, t = synth_sky.make_log(n_frames=160, airmass=(1.1, 1.18), flip_after=80, flip_step=0.04)
        r = analyse(doc)
        self.assertTrue(r.photometric)
        sides = {s.side for s in r.stretches if s.counted}
        self.assertEqual(sides, {"", "flip"})
        self.assertAlmostEqual(r.pier_step, -0.04, delta=0.01)           # the flip side 0.04 mag fainter
        self.assertTrue(any(x.startswith("Pier-side zero-point step") for _, x in r.lines))
        self.assertFalse(r.bad_parts)                                 # the step is not cloud
        self.assertAlmostEqual(onsky.night_summary(r)["pier_step"], r.pier_step, places=3)

    def test_k_needs_airmass_span_025_inside_a_stretch(self):
        doc, _t = synth_sky.make_log(n_frames=160, airmass=(1.1, 1.3))       # 0.20: not enough
        r = analyse(doc, (0.21, "profile"))
        self.assertTrue(math.isnan(r.k))
        self.assertEqual(r.k_used_source, "profile")
        self.assertTrue(any("spanned airmass" in x and "needs 0.25" in x for _, x in r.lines), r.lines)
        doc, t = synth_sky.make_log(n_frames=160, airmass=(1.1, 1.4))       # 0.30: measured
        r = analyse(doc)
        self.assertLess(abs(r.k - t["k"]), 0.02)
        self.assertEqual(r.k_used_source, "this night")

    def test_typical_k_does_not_chop_a_long_clear_run(self):
        # true k 0.32 over airmass 1.05–2.0, judged first with the typical 0.20: still one clear run, k measured
        doc, t = synth_sky.make_log(n_frames=200, airmass=(1.05, 2.0), k=0.32)
        r = analyse(doc)
        self.assertTrue(r.photometric)
        self.assertLess(abs(r.k - 0.32), 0.02)
        self.assertGreaterEqual(r.phot_hours, 0.9 * r.run_hours)

    def test_cirrus_guard(self):
        doc, t = synth_sky.make_log(n_frames=160, airmass=(1.2, 1.22))
        r = analyse(doc, zp_ref=(t["zp1"] + 0.06, "profile"))        # 0.06 fainter than established
        self.assertFalse(r.photometric)
        self.assertTrue(all(s.cirrus for s in r.stretches))
        line = next(x for _, x in r.lines if x.startswith("Probably thin cloud"))
        self.assertIn("fainter than your established", line)
        self.assertFalse(any(k == "warn" for k, _ in r.lines), r.lines)
        self.assertEqual(onsky.night_summary(r)["worst"], "not photometric: probably thin cloud")
        r = analyse(doc, zp_ref=(t["zp1"] + 0.04, "profile"))        # within 0.05: clear
        self.assertTrue(r.photometric)
        r = analyse(doc, zp_ref=None)                                  # no established zero point: no guard
        self.assertTrue(r.photometric)

    def test_cirrus_guard_needs_the_real_electron_scale(self):
        doc, t = synth_sky.make_log(n_frames=160, airmass=(1.2, 1.22), format_version=1)
        r = analyse(doc, zp_ref=(t["zp1"] + 0.5, "profile"))
        self.assertFalse(any(s.cirrus for s in r.stretches))          # an older log's scale is ~0.4 faint anyway

    def test_zp_ref_from_profile(self):
        prof = {"bands": {"TG": {"zero_point": sp.record(20.6, "mag for 1 e-/s", "measured")}}}
        self.assertEqual(onsky.zp_ref_from(prof, "TG"), (20.6, "profile"))
        self.assertIsNone(onsky.zp_ref_from(prof, "TR"))
        prof["bands"]["TG"]["zero_point"]["source"] = "spec"
        self.assertIsNone(onsky.zp_ref_from(prof, "TG"))


class TestDewOrCloud(unittest.TestCase):
    def _fade(self, recover=False, grow=1.25):
        doc, t = synth_sky.make_log(n_frames=200, airmass=(1.2, 1.22))
        n = len(doc["frames"])
        start = n // 2
        mags = []
        for i in range(n):
            a = 0.0 if i < start else 0.006 * (i - start)              # a smooth fade, 0.6 mag by the end
            if recover and i >= start + 40:
                a = 0.0
            mags.append(a)
        dim(doc, mags)
        for i, f in enumerate(doc["frames"]):
            if i >= start and not (recover and i >= start + 40):
                f["fwhm_px"] = round(f["fwhm_px"] * (1 + (grow - 1) * (i - start) / (n - start)), 3)
        return doc, t

    def test_smooth_fade_with_growing_stars_is_dew(self):
        doc, t = self._fade()
        r = analyse(doc)
        self.assertTrue(r.photometric)                                 # the clear first half still counts
        self.assertIsNotNone(r.dew)
        line = next(x for k, x in r.lines if k == "warn")
        self.assertTrue(line.startswith("⚠ Looks like dew from "), line)
        self.assertIn("Check the dew heater", line)
        self.assertIn("the stars grew", line)
        s = onsky.night_summary(r)
        self.assertTrue(s["dew_onset"].endswith("Z"))
        import sky_page
        self.assertEqual(sky_page.night_status(r), "warn")             # dew is actionable: ⚠

    def test_fade_that_clears_again_is_cloud(self):
        doc, t = self._fade(recover=True)
        r = analyse(doc)
        self.assertIsNone(r.dew)
        self.assertTrue(any(p.kind == "cloud" for p in r.bad_parts))


class TestTimelinePlot(unittest.TestCase):
    def test_draws_stretches_dew_and_flip(self):
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib.figure import Figure
        import sky_plots
        doc, _t = synth_sky.make_log(n_frames=200, airmass=(1.2, 1.22), flip_after=60, flip_step=0.02)
        n = len(doc["frames"])
        dim(doc, [0.0 if i < 120 else 0.006 * (i - 120) for i in range(n)])
        for i, f in enumerate(doc["frames"]):
            if i >= 120:
                f["fwhm_px"] = round(f["fwhm_px"] * (1 + 0.3 * (i - 120) / 80), 3)
        r = analyse(doc)
        s = onsky.combine([r])
        fig = Figure(figsize=(8, 6))
        sky_plots.draw(fig, s, r)
        ax = fig.axes[1]
        labels = ax.get_legend_handles_labels()[1]
        for want in ("clear stretch", "dew", "meridian flip"):
            self.assertIn(want, labels)


class TestRelearnProfiles(TempData):
    def _setup(self):
        from tests import m5_data
        d = m5_data.make(self.tmp)
        doc = sp.load(d["system_path"])
        doc["learning"].pop("rules", None)                     # learned by an older FLUX
        p = sp.profile_path("systems", d["system_id"])
        sp.write_json(p, doc)
        import shutil
        for name in os.listdir(os.path.join(self.tmp, "logs")):
            shutil.copy(os.path.join(self.tmp, "logs", name), sp.onsky_dir())
        return d

    def test_new_revision_once(self):
        import history
        d = self._setup()
        before = sp.load(d["system_path"])["revision"]
        self.assertEqual(len(history.relearn_needed()), 1)
        got = history.relearn_profiles()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["nights"], 3)
        doc = sp.load(d["system_path"])
        self.assertEqual(doc["revision"], before + 1)
        self.assertEqual(doc["learning"]["rules"], history.RULES_VERSION)
        self.assertEqual(doc["learning"]["rejudged"]["from_revision"], before)
        self.assertEqual(len(sp.history_of("systems", d["system_id"])), 1)     # the one before: Roll back
        self.assertEqual(history.relearn_needed(), [])
        self.assertEqual(history.relearn_profiles(), [])                       # once
        runs = history.recent_runs(kind="sky")
        self.assertTrue(any(r["run_key"] == doc["learning"]["last_onsky_run"] for r in runs))

    def test_sky_save_stamps_todays_rules(self):
        import history
        d = self._setup()
        doc = sp.load(d["system_path"])
        s = onsky.combine([])
        new = onsky.apply_to_profile(s, doc, "test")
        self.assertEqual(new["learning"]["rules"], history.RULES_VERSION)


class TestReviewFixes(TempData):
    """The Fable review of 1.1.0 (1 Dec 2026)."""

    def test_cloud_fade_with_steady_sky_counts_is_not_dew(self):
        # a cloud bank fading in smoothly, sky counts and star sizes untouched: the old test measured the sky
        # against the faded stars and called it dew
        doc, t = synth_sky.make_log(n_frames=200, airmass=(1.2, 1.22))
        n = len(doc["frames"])
        dim(doc, [0.0 if i < n // 2 else 0.006 * (i - n // 2) for i in range(n)])
        r = analyse(doc)
        self.assertIsNone(r.dew, r.lines)
        self.assertFalse(any(k == "warn" for k, _ in r.lines))

    def test_cloud_fade_with_brighter_sky_counts_is_dew(self):
        doc, t = synth_sky.make_log(n_frames=200, airmass=(1.2, 1.22))
        n = len(doc["frames"])
        dim(doc, [0.0 if i < n // 2 else 0.006 * (i - n // 2) for i in range(n)])
        for i, f in enumerate(doc["frames"]):
            if i >= n // 2:
                f["sky"] = round(f["sky"] * (1 + 0.4 * (i - n // 2) / (n // 2)), 3)   # dew scatters light
        r = analyse(doc)
        self.assertIsNotNone(r.dew)
        self.assertIn("the sky brightened", next(x for k, x in r.lines if k == "warn"))

    def test_pier_step_with_a_short_flip_side_is_not_dew(self):
        doc, t = synth_sky.make_log(n_frames=120, airmass=(1.1, 1.15), flip_after=100, flip_step=0.07)
        r = analyse(doc)
        self.assertIsNone(r.dew, r.lines)

    def test_clear_but_short_is_not_cloud(self):
        doc, t = synth_sky.make_log(n_frames=26, airmass=(1.2, 1.21))        # 27 clear minutes
        r = analyse(doc)
        self.assertFalse(r.photometric)
        self.assertFalse(any(x.startswith("Clouds or haze") for _, x in r.lines), r.lines)
        self.assertFalse(any("fell 0.00" in x or "moved 0.000" in x for _, x in r.lines), r.lines)

    def test_typical_k_doubt_widens_the_same_night_guard(self):
        # no profile, true k 0.30 (typical 0.20), two clear stretches far apart in airmass, neither spanning 0.25
        doc, t = synth_sky.make_log(n_frames=240, airmass=(1.1, 1.8), k=0.30)
        n = len(doc["frames"])
        synth_sky.ragged_cloud(doc)
        jd = np.array([f["jd_mid"] for f in doc["frames"]])
        for i, f in enumerate(doc["frames"]):
            a = synth_sky.RAGGED[int((jd[i] - jd.min()) * 144.0) % len(synth_sky.RAGGED)]
            clear = i < 45 or i >= n - 45
            for st in f["stars"].values():
                st["flux"] = st["flux"] * 10 ** (0.4 * a) if clear else st["flux"]
        r = analyse(doc)
        far = [s for s in r.stretches if s.cirrus and s.cirrus_words == "the night's clearest stretch"]
        for s in far:                                   # only a real cloud may be flagged, not the k error
            self.assertGreater(s.cirrus_ref - s.zp1, onsky.CIRRUS_MAG + 0.02 * 0.5)

    def test_night_zero_point_uses_the_k_it_names(self):
        # a stretch measures k but drifts (left out); the night must not keep zero points made with that k
        doc, t = synth_sky.make_log(n_frames=240, airmass=(1.05, 1.6), haze_mag=0.06)
        r = analyse(doc, (0.20, "profile"))
        if not math.isfinite(r.k):
            self.assertEqual(r.k_used_source, "profile")
            for s in r.stretches:
                if s.counted and not s.marginal:
                    flat = r.zp_frame + 0.20 * (r.ds.airmass - 1.0)
                    self.assertAlmostEqual(s.zp1, float(np.mean(flat[s.keep])), places=6)
        self.assertFalse(any(", but ;" in x for _, x in r.lines), r.lines)

    def test_roll_back_is_not_learned_again(self):
        import history
        import rollback
        from tests import m5_data
        d = m5_data.make(self.tmp)
        import shutil
        for name in os.listdir(os.path.join(self.tmp, "logs")):
            shutil.copy(os.path.join(self.tmp, "logs", name), sp.onsky_dir())
        path = d["system_path"]
        doc = sp.load(path)
        doc["learning"].pop("rules", None)
        doc["bands"]["TG"]["zero_point"]["value"] = 20.0
        sp.save_profile(doc, "test")                         # an older revision, older rules
        history.relearn_profiles()                           # learned again: new revision
        before = [p for p in sp.history_of("systems", d["system_id"])
                  if sp.load(p)["bands"]["TG"]["zero_point"]["value"] == 20.0]
        self.assertTrue(before)
        rollback.roll_back(path, before[-1], "test")
        self.assertEqual(sp.load(path)["bands"]["TG"]["zero_point"]["value"], 20.0)
        self.assertEqual(history.relearn_needed(), [])       # your choice sticks
        self.assertEqual(history.relearn_profiles(), [])

    def test_lockout_is_said(self):
        rs = []
        for i, night in enumerate(("2026-11-01", "2026-11-02", "2026-11-03")):
            doc, t = synth_sky.make_log(n_frames=120, night=night, seed=10 + i, airmass=(1.2, 1.22))
            rs.append(analyse(doc, zp_ref=(t["zp1"] + 0.08, "profile")))
        self.assertTrue(all(not r.photometric for r in rs))
        s = onsky.combine(rs)
        line = next(x for k, x in s.lines if k == "warn")
        self.assertIn("Set a value", line)


class TestPageWords(unittest.TestCase):
    def test_status_line_three_places(self):
        import sky_page
        doc, _t = synth_sky.make_log(n_frames=160)
        r = analyse(doc)
        s = onsky.combine([r])
        txt = sky_page.status_text(s)
        self.assertRegex(txt, r"zero point TG \d+\.\d{3} ± \d\.\d{3}")


try:
    import tkinter as _tk
    _r = _tk.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs a display (run under xvfb-run)")
class TestWidgets(TempData):
    def setUp(self):
        super().setUp()
        import flux_app
        self.app = flux_app.App(testing=True)
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        import gc
        gc.collect()
        super().tearDown()

    def test_status_words_back_at_the_left_after_the_busy_bar(self):
        app = self.app
        app.set_status("Something")
        app.update()
        x0 = app.status_label.winfo_x()
        bb = app.busy_bar
        tok = bb.begin("Working on something long")
        bb._show()
        app.update()
        self.assertGreater(app.status_label.winfo_x(), x0 + 50)
        bb.end(tok)
        app.update()
        self.assertLessEqual(app.status_label.winfo_x(), x0 + 2)

    def test_cut_off_cell_shows_whole(self):
        page = self.app.sky_page
        tr = page.tree
        long = "⚠ Looks like dew from 02:56 UT: the zero point faded smoothly by 0.30 mag. " * 3
        iid = tr.insert("", "end", values=("2026-12-01", "HD 219134", "TG", 10, "SHOBS-P", "", "", "", "", "", "",
                                           "", long))
        self.app.show_page(2)
        self.app.update()
        tr.xview_moveto(1.0)                                     # the Status column in view
        self.app.update()
        bbox = tr.bbox(iid, "status")
        self.assertTrue(bbox)
        x, y, w, h = bbox
        self.assertEqual(page.head_tips.cell_text_at(x + 5, y + h // 2), long)
        tr.xview_moveto(0.0)
        self.app.update()
        bbox = tr.bbox(iid, "band")
        self.assertIsNone(page.head_tips.cell_text_at(bbox[0] + 3, bbox[1] + bbox[3] // 2))   # "TG" fits


if __name__ == "__main__":
    unittest.main()
