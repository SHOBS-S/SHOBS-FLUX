"""1.4.0: Systems and Add data (John's layout of 24 Dec 2026). What is saved and what is waiting never mix: a profile is
learned from its saved nights plus the ticked ones, a night left out stays waiting, nothing is written before Save, the
pulldowns list saved data only, names and merges never touch a profile file, and the telescope name SHOBS-SCHED looks for
is the telescope's alone."""
from __future__ import annotations

import json
import os
import sys
import types
import unittest
from unittest import mock

from tests import m5_data
from tests.base import TempData

import history
import learn
import onsky
import shobs_profile as sp
import synth_sky
import systems

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False

CAM = "zwo-asi2600mc-air__g100__o50__bin1"
LCO = dict(synth_sky.ZWO, camera_id="sq31-elp-0m4-06__g0p77__ona__bin1", instrume="sq31 ELP 0m4-06",
           focal_header_mm=1048.0, telescop_header="LCO ELP 0m4-06")


def log(n=40, **kw) -> str:
    doc, _t = synth_sky.make_log(n_frames=n, **kw)
    return synth_sky.write_log(doc)


def tree_bytes(folder: str) -> dict:
    out = {}
    for d, _s, names in os.walk(folder):
        for x in names:
            if not x.endswith((".log", ".sqlite", ".sqlite-journal")):
                with open(os.path.join(d, x), "rb") as fh:
                    out[os.path.join(d, x)] = fh.read()
    return out


class Case(TempData):
    def setUp(self):
        super().setUp()
        self.d = m5_data.make(self.tmp)
        self.saved = {}
        for key, r in zip(self.d["run_keys"], self.d["summary"].nights):
            p = synth_sky.write_log(sp.load(r.ds.path))
            st = os.stat(p)
            history.mark_onsky_file(p, st.st_size, st.st_mtime, key)
            self.saved[r.ds.night] = (p, key)
        self.index = systems.LogIndex()

    def look(self) -> list:
        self.infos, self.bad = self.index.read()
        self.all = systems.build(self.infos, "14in RC")
        return self.all

    def batch(self, *paths, boxes=None):
        self.look()
        nights = [n for s in self.all for n in s.waiting if n.path in paths]
        got = learn.batches(self.all, nights, self.infos, boxes)
        for b in got:
            b.read()
            b.learn()
        return got


class TestGrouping(Case):
    def test_saved_and_waiting_are_apart(self):
        new = log(night="2026-11-02", seed=9)
        (s,) = self.look()
        self.assertEqual(s.name, "14in RC + ASI2600MC Air")
        self.assertEqual([n.path for n in s.waiting], [new])
        self.assertFalse(s.waiting[0].again)
        self.assertEqual([(x.words, x.filters) for x in s.settings], [("Gain 100, offset 50, bin 1", ["TG"])])

    def test_only_the_newest_log_waits_and_a_rerun_is_said(self):
        log(night="2026-10-18", seed=8, run_id="a", written="2026-12-01T10:00:00-05:00")
        last = log(night="2026-10-18", seed=8, run_id="b", written="2026-12-02T10:00:00-05:00")
        (s,) = self.look()
        self.assertEqual([(n.path, n.again) for n in s.waiting], [(last, True)])

    def test_focal_lengths_within_3_percent_are_one_system(self):
        log(night="2026-11-02", seed=9, setup=dict(synth_sky.ZWO, focal_header_mm=2931.0))
        log(night="2026-11-03", seed=9, setup=dict(synth_sky.ZWO, focal_header_mm=2102.0))       # a reducer: another one
        got = self.look()
        self.assertEqual([len(s.waiting) for s in got], [1, 1])
        self.assertEqual([s.saved for s in got], [True, False])
        self.assertNotEqual(got[0].name, got[1].name)

    def test_a_waiting_setting_and_filter_are_not_listed_as_saved(self):
        log(night="2026-11-05", seed=7, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mc-air__g120__o50__bin1"))
        log(night="2026-11-06", seed=7, band="TR")
        (s,) = self.look()
        self.assertEqual(len(s.waiting), 2)
        self.assertEqual([x.key for x in s.settings], [("100", "50", "1")])
        self.assertEqual(s.settings[0].filters, ["TG"])

    def test_names(self):
        self.assertEqual(systems.suggest_name("sq31 ELP 0m4-06"), "LCO Texas sq31")
        self.assertEqual(systems.suggest_name("sq32 TFN 0m4-14"), "LCO Tenerife sq32")
        self.assertEqual(systems.suggest_name("ZWO ASI2600MM Pro", "iOptron 14 RC"), "iOptron 14 RC + ASI2600MM Pro")
        self.assertEqual(systems.suggest_name("Cecilia"), "Cecilia (MicroObservatory)")
        self.assertEqual(systems.split_camera_id("a-cam__g2p5__om10__bin2"), ("a-cam", "2.5", "-10", "2"))

    def test_damaged_and_newer_logs_are_said(self):
        doc, _t = synth_sky.make_log(n_frames=5, night="2026-11-09")
        doc["format_version"] = 99
        synth_sky.write_log(doc)
        with open(os.path.join(sp.onsky_dir(), "broken.json"), "w") as fh:
            fh.write("{")
        self.look()
        self.assertEqual(len(self.bad), 2)


class TestRegistry(Case):
    def test_rename_not_now_merge_and_apart_change_no_profile(self):
        log(night="2026-11-02", seed=9, setup=dict(synth_sky.ZWO, camera_id="zwo-new-driver__g100__o50__bin1"))
        a, b = self.look()
        before = {k: v for k, v in tree_bytes(sp.data_dir()).items()}
        systems.rename(a, "My RC")
        systems.set_not_now(b)
        a, b = self.look()
        self.assertEqual((a.name, b.not_now), ("My RC", True))
        systems.merge(a, b)
        (one,) = self.look()
        self.assertEqual((one.name, len(one.waiting), len(one.members)), ("My RC", 1, 2))
        after = tree_bytes(sp.data_dir())
        self.assertEqual({k: v for k, v in after.items() if not k.endswith("flux_systems.json")}, before)
        systems.separate(one)
        self.assertEqual([len(s.waiting) for s in self.look()], [0, 1])

    def test_a_merged_camera_name_learns_into_the_one_profile(self):
        p = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8),
                setup=dict(synth_sky.ZWO, camera_id="zwo-new-driver__g100__o50__bin1"))
        a, b = self.look()
        systems.merge(a, b)
        (got,) = self.batch(p)
        self.assertEqual(got.camera_id, CAM)
        self.assertIsNone(got.camera_doc)                             # the camera's own numbers are used, none made up
        self.assertTrue(got.ticked()[0].has_profile)
        self.assertEqual(got.ticked()[0].read_noise_e, 1.2)
        got.save()
        self.assertEqual(len(sp.list_profiles("systems")), 1)
        self.assertEqual(self.look()[0].waiting, [])
        self.assertIn(p, systems.saved_logs(self.all[0], CAM, self.infos))

    def test_a_damaged_file_is_not_written_over(self):
        with open(systems.registry_path(), "w") as fh:
            fh.write("{oops")
        (s,) = self.look()                                            # still shown
        with self.assertRaises(systems.RegistryError):
            systems.rename(s, "x")
        with open(systems.registry_path()) as fh:
            self.assertEqual(fh.read(), "{oops")


class TestLearning(Case):
    def test_waiting_nights_never_count(self):
        """A night waiting beside the one being added is not read into the profile, and stays waiting."""
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        b = log(night="2026-11-03", seed=10, airmass=(1.1, 1.8), zp1=20.05)
        (got,) = self.batch(a)
        nights = {r.ds.night for r in got.summary.nights}
        self.assertIn("2026-11-02", nights)
        self.assertNotIn("2026-11-03", nights)
        got.save()
        (s,) = self.look()
        self.assertEqual([n.path for n in s.waiting], [b])
        self.assertNotIn("2026-11-03", sp.dumps(sp.load(self.d["system_path"])))

    def test_reading_writes_nothing(self):
        a = log(night="2026-11-02", seed=9)
        before, runs = tree_bytes(sp.data_dir()), len(history.recent_runs(500))
        (got,) = self.batch(a)
        got.table()
        self.assertEqual(tree_bytes(sp.data_dir()), before)
        self.assertEqual(len(history.recent_runs(500)), runs)

    def test_unticked_night_is_left_out_and_still_waits(self):
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        b = log(night="2026-11-03", seed=10, airmass=(1.1, 1.8))
        (got,) = self.batch(a, b)
        both = got.summary.bands["TG"].zp_nights
        got.tick(b, False)
        got.learn()
        self.assertEqual(set(both) - set(got.summary.bands["TG"].zp_nights), {"2026-11-03"})
        self.assertEqual(got.save()["nights"], 1)
        self.assertEqual([n.path for n in self.look()[0].waiting], [b])

    def test_nothing_ticked_saves_nothing(self):
        a = log(night="2026-11-02", seed=9)
        (got,) = self.batch(a)
        got.tick(a, False)
        self.assertIsNone(got.learn())
        self.assertEqual(got.table(), [])
        with self.assertRaises(learn.LearnError):
            got.save()

    def test_save_updates_the_profile_in_place_once(self):
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8), setup=dict(synth_sky.ZWO, focal_header_mm=2902.0))
        (got,) = self.batch(a)
        out = got.save()
        self.assertEqual((out["path"], out["revision"], out["nights"]), (self.d["system_path"], 2, 1))
        self.assertEqual(sp.load(out["path"])["telescope"]["focal_header"], 2902.0)
        with self.assertRaises(learn.LearnError):
            got.save()
        self.assertEqual(sum(1 for r in history.recent_runs(500, "onsky")), 4)

    def test_saved_by_another_window_meanwhile_is_not_written_over(self):
        a = log(night="2026-11-02", seed=9)
        (got,) = self.batch(a)
        doc = sp.load(self.d["system_path"])
        doc["bands"]["TG"]["zero_point"]["value"] = 20.9
        sp.save_profile(doc, "other")
        with self.assertRaisesRegex(learn.LearnError, "saved again"):
            got.save()
        self.assertEqual(len(self.look()[0].waiting), 1)

    def test_damaged_profiles_block_the_save(self):
        a = log(night="2026-11-02", seed=9)
        (got,) = self.batch(a)
        with open(self.d["system_path"], "w") as fh:
            fh.write("{")
        with self.assertRaises(learn.LearnError):
            got.save()
        with open(self.d["system_path"]) as fh:
            self.assertEqual(fh.read(), "{")
        with open(self.d["camera_path"], "w") as fh:
            fh.write("{")
        self.look()
        nights = [n for s in self.all for n in s.waiting]
        with self.assertRaisesRegex(learn.LearnError, "cannot be read"):
            learn.batches(self.all, nights, self.infos)[0].read()

    def test_typed_values_can_be_kept(self):
        doc = sp.load(self.d["system_path"])
        doc["bands"]["TG"]["extinction_k"] = sp.record(0.205, "mag/airmass", "user")
        sp.save_profile(doc, "t")
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        (got,) = self.batch(a)
        self.assertEqual(got.typed(), ["Extinction"])
        got.save(keep_user=True)
        self.assertEqual(sp.load(self.d["system_path"])["bands"]["TG"]["extinction_k"]["value"], 0.205)

    def test_a_new_system(self):
        a = log(night="2026-12-19", seed=4, setup=LCO)
        self.look()
        sid = next(s.id for s in self.all if not s.saved)
        box = learn.NewSystem(name="LCO Texas sq31", telescope="LCO ELP 0m4-06", aperture_mm=350, focal_mm=1048,
                              read_noise=3.2)
        (got,) = self.batch(a, boxes={sid: box})
        doc = sp.load(got.save()["path"])
        self.assertEqual(doc["telescope"]["name"], "LCO ELP 0m4-06")          # never FLUX's display name
        cam = sp.find_camera_profile(LCO["camera_id"])
        self.assertEqual((cam["values"]["read_noise_e"]["value"], cam["values"]["read_noise_e"]["source"]), (3.2, "user"))
        self.assertEqual(cam["values"]["gain_e_per_adu"]["source"], "header")
        s = next(x for x in self.look() if x.name == "LCO Texas sq31")
        self.assertTrue(s.saved)
        self.assertEqual(s.waiting, [])

    def test_a_new_gain_keeps_the_telescope_name(self):
        a = log(night="2026-11-05", seed=7, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mc-air__g120__o50__bin1"))
        self.look()
        systems.rename(self.all[0], "Something else")
        (got,) = self.batch(a)
        self.assertEqual(sp.load(got.save()["path"])["telescope"]["name"], "14in RC")
        self.assertEqual([x.key[0] for x in self.look()[0].settings], ["100", "120"])

    def test_learning_again_after_an_update_leaves_waiting_nights_out(self):
        log(night="2026-11-03", seed=10, airmass=(1.1, 1.8))
        doc = sp.load(self.d["system_path"])
        doc["learning"]["rules"] = "0.5.2"
        sp.save_profile(doc, "old")
        (got,) = history.relearn_profiles()
        self.assertEqual(got["nights"], 3)
        self.assertNotIn("2026-11-03", sp.dumps(sp.load(self.d["system_path"])))


class TestFindings(Case):
    def test_a_system_that_changed_is_said_before_saving(self):
        paths = [log(n=120, night=f"2026-11-0{i}", seed=10 + i, airmass=(1.2, 1.22), zp1=20.12) for i in (2, 3, 4)]
        (got,) = self.batch(*paths)
        self.assertTrue(any(k == "warn" and "below your established zero point" in t for k, t in got.findings()),
                        got.findings())

    def test_a_cloudy_night_is_a_plain_word(self):
        doc, _t = synth_sky.make_log(n_frames=80, night="2026-11-02", seed=3)
        (got,) = self.batch(synth_sky.write_log(synth_sky.ragged_cloud(doc)))
        (r,) = got.results().values()
        self.assertIn("clouds", got.night_words(r))
        self.assertNotIn("⚠", got.night_words(r))


class TestTakeOut(Case):
    def test_out_and_back(self):
        (s,) = self.look()
        before = sp.load(self.d["system_path"])["bands"]["TG"]["zero_point"]
        self.assertEqual(before["n"], 2)
        key = self.saved["2026-10-18"][1]
        doc = learn.take_out(s, CAM, key, self.infos)
        self.assertEqual((doc["revision"], doc["bands"]["TG"]["zero_point"]["n"]), (2, 1))
        (s,) = self.look()
        self.assertEqual(s.waiting, [])                               # taken out is not waiting
        doc = learn.take_out(s, CAM, key, self.infos, out=False)
        self.assertEqual(doc["bands"]["TG"]["zero_point"]["value"], before["value"])
        self.assertEqual(doc["bands"]["TG"]["zero_point"]["n"], 2)

    def test_a_value_no_night_gives_any_more_goes(self):
        for night in ("2026-10-18", "2026-10-19"):
            (s,) = self.look()
            doc = learn.take_out(s, CAM, self.saved[night][1], self.infos)
        self.assertNotIn("zero_point", doc["bands"]["TG"])            # only the cloudy night is left
        self.assertIn("fwhm_in_focus", doc["bands"]["TG"])

    def test_a_missing_log_stops_it_with_nothing_changed(self):
        os.remove(self.saved["2026-10-19"][0])
        os.remove(self.d["summary"].nights[1].ds.path)
        (s,) = self.look()
        self.assertEqual(systems.missing_logs(s, CAM), 1)
        with open(self.d["system_path"], "rb") as fh:
            before = fh.read()
        with self.assertRaisesRegex(learn.LearnError, "no log left"):
            learn.take_out(s, CAM, self.saved["2026-10-18"][1], self.infos)
        with open(self.d["system_path"], "rb") as fh:
            self.assertEqual(fh.read(), before)
        self.assertFalse(any(r["removed"] for r in history.recent_runs(500, removed=True)))


@unittest.skipUnless(HAVE_TK, "needs a display (run under xvfb-run)")
class TestPages(Case):
    def setUp(self):
        super().setUp()
        self.p = mock.patch("sky_words.shobs_p_telescope", return_value={"name": "14in RC", "aperture_mm": 356.0,
                                                                         "elevation_m": 300.0})
        self.p.start()

    def open(self):
        import flux_app
        self.app = flux_app.App(testing=True)
        self.app.update()
        return self.app

    def tearDown(self):
        self.p.stop()
        try:
            self.app.destroy()
        except Exception:
            pass
        self.app = None
        import gc
        gc.collect()
        super().tearDown()

    def answer(self, what):
        """Answer the New system window when it opens."""
        import add_page
        return mock.patch.object(add_page.NewSystemDialog, "ask", what)

    def test_opens_on_systems_with_saved_data_only(self):
        log(night="2026-12-19", seed=4, setup=LCO)
        log(night="2026-11-06", seed=7, band="TR")
        app = self.open()
        page = app.systems_page
        self.assertEqual(app.title_var.get(), "Systems")
        self.assertEqual([s.name for s in page.systems], ["14in RC + ASI2600MC Air"])
        self.assertIn("2 new nights", page.add_btn.cget("text"))
        self.assertIn("1 more system has nights waiting", page.more_var.get())
        page.open(page.systems[0])
        for key in ("System", "Gain", "Offset", "Binning", "Filter"):          # one choice each: grayed
            self.assertEqual(str(page.boxes[key].cget("state")), "disabled", key)
        self.assertEqual(page.vars["Filter"].get(), "Green (TG)")
        for t in page.tabs.values():
            page.nb.select(t)
            app.update()
        self.assertEqual(len(page.night_rows), 3)

    def test_defaults_tick_read_and_save(self):
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        log(night="2026-10-18", seed=8, run_id="again", written="2026-12-01T10:00:00-05:00")
        log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        self.assertEqual([n.path for n in page.picked()], [a])                 # not the re-run, not the new system
        page.read_ticked()
        self.assertTrue(app.jobs.wait(60))
        view = page.review
        self.assertIn("Zero point", " ".join(view.table.item(i, "text") for g in view.table.get_children()
                                             for i in view.table.get_children(g)))
        iid = next(iter(view.night_rows))
        view._toggle(iid)
        self.assertTrue(app.jobs.wait(60))
        self.assertEqual(str(view.save_btn.cget("state")), "disabled")          # nothing ticked
        view._toggle(next(iter(view.night_rows)))
        self.assertTrue(app.jobs.wait(60))
        view.save()
        self.assertTrue(app.jobs.wait(60))
        self.assertEqual(app.title_var.get(), "Systems")
        self.assertTrue(app.systems_page.opened)
        self.assertEqual(sp.load(self.d["system_path"])["revision"], 2)
        self.assertEqual(page.waiting(), 2)

    def test_new_system_window(self):
        import add_page
        a = log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        s = next(x for x in page.systems if not x.saved)
        dlg = add_page.NewSystemDialog(app, s, s.waiting, [x for x in page.systems if x.saved])
        app.update()
        self.assertEqual((dlg.vars["name"].get(), dlg.vars["telescope"].get(), dlg.vars["aperture"].get()),
                         ("LCO Texas sq31", "LCO ELP 0m4-06", "350"))
        self.assertEqual(dlg.vars["elevation"].get(), "")                       # never your own site for a borrowed scope
        dlg.vars["aperture"].set("wide")
        dlg.ok()
        self.assertIn("not a number", dlg.msg_var.get())
        dlg.vars["aperture"].set("350")
        dlg.ok()
        box = dlg.answer[1]
        self.assertIsNone(box.gain)                                             # the header's own: not marked as typed
        page.ticks[a] = True
        with self.answer(lambda _d: ("new", box)):
            page.read_ticked()
        self.assertTrue(app.jobs.wait(60))
        page.review.save()
        self.assertTrue(app.jobs.wait(60))
        self.assertEqual(app.systems_page.system().name, "LCO Texas sq31")

    def test_cancel_and_leave_out_write_nothing(self):
        a = log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        before = tree_bytes(sp.data_dir())
        for what in ("cancel", "out"):
            app.add_page.ticks[a] = True
            with self.answer(lambda _d, w=what: (w, None)):
                app.add_page.read_ticked()
            self.assertTrue(app.jobs.wait(60))
        self.assertEqual(tree_bytes(sp.data_dir()), before)

    def test_own_new_camera_offers_shobs_ps_telescope(self):
        import add_page
        log(night="2026-12-21", seed=4, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mm-pro__g100__o50__bin1",
                                                   instrume="ZWO ASI2600MM Pro"))
        app = self.open()
        s = next(x for x in app.add_page.systems if not x.saved)
        self.assertEqual(s.name, "14in RC + ASI2600MM Pro")
        dlg = add_page.NewSystemDialog(app, s, s.waiting, [])
        self.assertEqual(dlg.vars["telescope"].get(), "14in RC")                # what SHOBS-SCHED's Setup says
        dlg.destroy()

    def test_not_now_hides_and_comes_back(self):
        log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        row = next(i for i, x in page.rows.items() if isinstance(x, systems.System) and not x.saved)
        page.tree.selection_set(row)
        app.update()
        page.not_now()
        self.assertEqual(page.shown(), [])
        self.assertEqual(page.waiting(), 0)
        page.show_var.set("Not now")
        page.fill()
        self.assertEqual(len(page.shown()), 1)

    def test_folder_of_lights_is_written_only_on_save(self):
        doc, _t = synth_sky.make_log(n_frames=40, night="2026-11-07", seed=3, airmass=(1.1, 1.8), run_id="flux-1")
        doc["written_by"] = "SHOBS-FLUX 1.4.0"
        import sky_folder
        fake = types.SimpleNamespace(
            scan=lambda f, **_k: {"n_lights": 40, "osc": True}, run_folder=lambda f, **_k: types.SimpleNamespace(
                doc=json.loads(json.dumps(doc)), lines=[("info", "40 lights")]), save_log=sky_folder.save_log,
            SkyFolderError=sky_folder.SkyFolderError)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        folder = self.path("lights")
        os.makedirs(folder)
        n = len(onsky.log_files())
        with mock.patch.dict(sys.modules, {"sky_folder": fake}):
            page.set_folder(folder)
            self.assertTrue(app.jobs.wait(30))
            page.kind_var.set("imaging")
            page.read_folder()
            self.assertTrue(app.jobs.wait(60))
            self.assertEqual(len(onsky.log_files()), n)
            self.assertEqual(sp.load(self.d["system_path"])["revision"], 1)
            page.review.save()
            self.assertTrue(app.jobs.wait(60))
        self.assertEqual(len(onsky.log_files()), n + 1)
        self.assertIn("fwhm_imaging", sp.load(self.d["system_path"])["bands"]["TG"])
        self.assertEqual(page.waiting(), 0)

    def test_failed_profile_save_leaves_the_night_waiting(self):
        a = log(night="2026-11-02", seed=9)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        page.read_ticked()
        self.assertTrue(app.jobs.wait(60))
        with mock.patch("shobs_profile.save_profile", side_effect=OSError("disk full")):
            page.review.save()
            self.assertTrue(app.jobs.wait(60))
        self.assertIn("disk full", page.review.msg_var.get())
        page.back()
        self.assertEqual([n.path for n in page.picked()], [a])

    def test_take_out_from_the_nights_tab(self):
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0])
        page.nb.select(page.tabs["Nights"])
        app.update()
        iid = next(i for i, r in page.night_rows.items() if history._summary(r)["night"] == "2026-10-18")
        page.night_tree.selection_set(iid)
        app.update()
        page.take_out()
        self.assertTrue(app.jobs.wait(60))
        self.assertIn("out of the profile", page.msg_var.get())
        self.assertEqual(sp.load(self.d["system_path"])["bands"]["TG"]["zero_point"]["n"], 1)
        page.night_tree.selection_set(next(iter(page.night_rows)))
        app.update()
        page.look()
        self.assertTrue(app.jobs.wait(60))
        page.look_dialog.destroy()

    def test_pulldowns_follow_each_other(self):
        a = log(night="2026-11-05", seed=7, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mc-air__g120__o50__bin1"))
        b = log(night="2026-11-06", seed=7, band="TR")
        for x in self.batch(a, b):
            x.save()
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0], page.systems[0].setting(("100", "50", "1")))
        self.assertEqual(list(page.boxes["Gain"].cget("values")), ["100", "120"])
        self.assertEqual(len(page.boxes["Filter"].cget("values")), 2)
        page.boxes["Gain"].current(1)
        page.picked("Gain")
        self.assertEqual(page.setting().key, ("120", "50", "1"))
        self.assertEqual(str(page.boxes["Filter"].cget("state")), "disabled")

    def test_headings_fit(self):
        import style
        app = self.open()
        for t in (app.add_page.tree, app.systems_page.tree, app.systems_page.night_tree, app.add_page.review.table):
            for c in t["columns"]:
                self.assertGreaterEqual(int(t.column(c, "width")), style.heading_width(t, t.heading(c, "text")), c)


if __name__ == "__main__":
    unittest.main()
