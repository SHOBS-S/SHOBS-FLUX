"""1.4.0: Systems and Add data (John's layout of 24 Dec 2026). What is saved and what is waiting never mix: a profile is
learned from its saved nights plus the ticked ones, a night left out stays waiting, nothing is written before Save, the
pulldowns list saved data only, names and merges never touch a profile file, and the telescope name SHOBS-SCHED looks for
is the telescope's alone."""
from __future__ import annotations

import copy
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
        self.all = systems.build(self.infos, {"name": "14in RC", "aperture_mm": 356.0, "focal_mm": 2900.0})
        return self.all

    def take(self, key, out=True):
        return learn.take_out(self.d["system_id"], key, sp.load(self.d["system_path"])["revision"], out)

    def batch(self, *paths, boxes=None):
        self.look()
        nights = [n for s in self.all for n in s.waiting if n.path in paths]
        got = learn.batches(self.all, nights, boxes)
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
        systems.set_aside(b.waiting)
        a, b = self.look()
        self.assertEqual((a.name, systems.load_aside()), ("My RC", {b.waiting[0].key}))
        systems.merge(a, b)
        (one,) = self.look()
        self.assertEqual((one.name, len(one.waiting), len(one.members), one.merged), ("My RC", 1, 2, True))
        after = tree_bytes(sp.data_dir())
        self.assertEqual({k: v for k, v in after.items() if not k.endswith("flux_systems.json")}, before)
        self.assertEqual(systems.load_aside(), {b.waiting[0].key})     # kept through a rename and a merge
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
        self.assertIn(p, self.all[0].settings[0].logs())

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
            learn.batches(self.all, nights)[0].read()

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


class TestReview(Case):
    """The Fable review of 24 Dec 2026, finding by finding."""

    def camera_only(self):
        os.remove(self.d["system_path"])
        import sqlite3
        con = sqlite3.connect(sp.runs_db_path())
        con.execute("DELETE FROM onsky_files")
        con.execute("DELETE FROM runs")
        con.commit()
        con.close()

    def test_f1_a_camera_measured_first_still_asks_for_the_telescope(self):
        self.camera_only()
        (s,) = self.look()
        self.assertEqual((s.saved, s.known, len(s.waiting)), (True, False, 3))
        (got,) = self.batch(*[n.path for n in s.waiting])
        with self.assertRaisesRegex(learn.LearnError, "no telescope name"):
            got.save()
        self.assertEqual(sp.list_profiles("systems"), [])
        (got,) = self.batch(*[n.path for n in s.waiting], boxes={s.id: learn.NewSystem(name="My RC", telescope="14in RC")})
        doc = sp.load(got.save()["path"])
        self.assertEqual(doc["telescope"]["name"], "14in RC")
        (s,) = self.look()
        self.assertEqual((s.name, s.known, s.waiting), ("My RC", True, []))

    def test_f1_no_camera_profile_is_left_behind_by_a_failed_save(self):
        a = log(night="2026-12-19", seed=4, setup=LCO)
        self.look()
        sid = next(s.id for s in self.all if not s.saved)
        (got,) = self.batch(a, boxes={sid: learn.NewSystem(name="x", telescope="LCO ELP 0m4-06")})
        real = sp.save_profile

        def full(doc, *a, **kw):
            if doc.get("kind") == "camera":
                return real(doc, *a, **kw)
            raise OSError("disk full")
        with mock.patch("shobs_profile.save_profile", side_effect=full), self.assertRaises(learn.LearnError):
            got.save()
        self.assertEqual(len(sp.list_profiles("cameras")), 1)

    def test_f2_a_data_folder_that_moved_keeps_its_nights(self):
        import shutil
        new = os.path.join(self.tmp, "elsewhere")
        shutil.move(sp.data_dir(), new)
        os.environ["SHOBS_DATA_HOME"] = new
        shutil.rmtree(os.path.join(self.tmp, "logs"))
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        (s,) = self.look()
        self.assertEqual([n.path for n in s.waiting], [a])
        self.assertEqual((len(s.settings[0].logs()), s.settings[0].lost()), (3, []))
        (got,) = self.batch(a)
        self.assertEqual(got.summary.bands["TG"].zp_nights, ["2026-10-18", "2026-10-19", "2026-11-02"])
        self.assertEqual(got.short(), 0)

    def test_f2_an_unreadable_history_stops_everything(self):
        with open(sp.runs_db_path(), "wb") as fh:
            fh.write(b"not a database" * 200)
        with self.assertRaises(systems.HistoryError):
            self.look()

    def test_f3_two_profiles_at_one_setting_are_both_there(self):
        """A second telescope name within 3 %, and one with no focal length: each keeps its own nights."""
        cam = sp.load(self.d["camera_path"])
        for name, focal, nights, seed in (("Other Scope", 2950.0, ("2026-11-10", "2026-11-11"), 5),
                                          ("Annex", None, ("2026-11-12",), 7)):
            paths = []
            for i, night in enumerate(nights):
                doc, _t = synth_sky.make_log(n_frames=60, night=night, seed=seed + i, zp1=19.0)
                doc["setup"]["focal_header_mm"] = focal
                paths.append(synth_sky.write_log(doc))
            ds, _b = onsky.read_logs(paths, cam_lookup=lambda _c: cam)
            s = onsky.run_all(ds, None, 356, 300)
            pid = sp.system_id(name, focal, CAM)
            sp.save_profile(onsky.apply_to_profile(s, None, "1.3.0", "k", system_id=pid, cam_id=CAM,
                                                   telescope={"name": name, "focal_mm": focal}, setup=ds[0].setup), "t")
            for r in s.nights:
                k = history.record_run("onsky", r.ds.path, onsky.night_summary(r), camera_id=CAM, system_id=pid, app="t")
                st = os.stat(r.ds.path)
                history.mark_onsky_file(r.ds.path, st.st_size, st.st_mtime, k)
        self.look()
        got = {st.system_doc["profile_id"]: len(st.logs()) for s in self.all for st in s.settings}
        self.assertEqual(sorted(got.values()), [1, 2, 3])
        self.assertEqual(len({(s.id, st.pick) for s in self.all for st in s.settings}), 3)
        self.assertEqual(sum(len(s.waiting) for s in self.all), 0)
        a = log(night="2026-12-02", seed=9, airmass=(1.1, 1.8))
        (b,) = self.batch(a)
        self.assertEqual(b.old["profile_id"], self.d["system_id"])               # 2900 mm: the nearest one
        self.assertEqual(len(b.datasets), 4)

    def test_f3_a_night_without_focal_length_has_one_home_or_none(self):
        doc, _t = synth_sky.make_log(n_frames=30, night="2026-11-20", seed=3)
        doc["setup"]["focal_header_mm"] = None
        synth_sky.write_log(doc)
        self.assertEqual(len(self.look()[0].waiting), 1)                         # the camera's one telescope
        other = sp.load(self.d["system_path"])
        other["profile_id"] = sp.system_id("Small one", 530, CAM)
        other["telescope"] = dict(other["telescope"], name="Small one", focal_mm=530)
        sp.save_profile(other, "t")
        self.look()
        self.assertEqual([len(s.waiting) for s in self.all if s.known], [0, 0])  # two telescopes: it cannot tell
        self.assertEqual([len(s.waiting) for s in self.all if not s.known], [1])

    def test_f4_other_filters_are_not_touched(self):
        doc = sp.load(self.d["system_path"])
        doc["bands"]["TR"] = {"zero_point": sp.record(19.5, "mag for 1 e-/s", "user")}
        sp.save_profile(doc, "t")
        a = log(night="2026-11-01", seed=8, band="TR", airmass=(1.1, 1.8))
        (got,) = self.batch(a)
        got.save(keep_user=True)
        b = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        (got,) = self.batch(b)
        self.assertEqual({r["filter"] for r in got.table()}, {"TG", ""})
        got.save()
        self.assertEqual(sp.load(self.d["system_path"])["bands"]["TR"]["zero_point"]["value"], 19.5)

    def test_f5_off_the_trends_is_not_out_of_the_profile(self):
        history.set_removed(self.saved["2026-10-18"][1], True)
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        (got,) = self.batch(a)
        self.assertIn("2026-10-18", got.summary.bands["TG"].zp_nights)

    def test_f6_a_damaged_saved_log_is_said_and_stops_a_take_out(self):
        with open(self.saved["2026-10-19"][0], "w") as fh:
            fh.write("{")
        import shutil
        shutil.rmtree(os.path.join(self.tmp, "logs"))
        with self.assertRaisesRegex(learn.LearnError, "no log that can be read"):
            self.take(self.saved["2026-10-18"][1])
        a = log(night="2026-11-02", seed=9)
        (got,) = self.batch(a)
        self.assertEqual(got.short(), 1)

    def test_f7_a_night_with_no_log_cannot_come_back_but_can_go(self):
        import shutil
        shutil.rmtree(os.path.join(self.tmp, "logs"))
        path, key = self.saved["2026-10-18"]
        os.remove(path)
        self.assertEqual(self.take(key)["bands"]["TG"]["zero_point"]["n"], 1)
        with self.assertRaisesRegex(learn.LearnError, "cannot count again"):
            self.take(key, False)
        self.take(self.saved["2026-10-20"][1])                                   # and the setting is not locked

    def test_f8_a_take_out_reads_everything_again(self):
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        rev = sp.load(self.d["system_path"])["revision"]
        self.batch(a)[0].save()                                                  # another window
        with self.assertRaisesRegex(learn.LearnError, "saved meanwhile"):
            learn.take_out(self.d["system_id"], self.saved["2026-10-20"][1], rev)
        self.take(self.saved["2026-10-20"][1])
        self.assertEqual(sp.load(self.d["system_path"])["bands"]["TG"]["zero_point"]["n"], 3)

    def test_f9_a_new_gain_takes_the_telescopes_numbers(self):
        import settings
        prefs = settings.load()
        (s,) = self.look()
        for row in learn.set_telescope(s, "14in RC", 356.0, 300.0):
            learn.keep_telescope(prefs, row)
        settings.save(prefs)
        a = log(night="2026-11-05", seed=7, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mc-air__g120__o50__bin1"))
        (got,) = self.batch(a)
        self.assertEqual(got.telescope_numbers(), (356.0, 300.0))
        self.assertEqual(sp.load(got.save()["path"])["telescope"]["aperture_mm"], 356.0)

    def test_f10_your_telescope_is_offered_only_when_it_fits(self):
        own = {"name": "14in RC", "aperture_mm": 356.0, "focal_mm": 2900.0, "elevation_m": 300.0}
        for focal, inst, want in ((2905.0, "ZWO ASI2600MM Pro", "14in RC"), (4250.0, "Andor", None),
                                  (2905.0, "Cecilia", None)):
            log(night="2026-12-01", seed=3, setup=dict(synth_sky.ZWO, instrume=inst, focal_header_mm=focal,
                                                       camera_id=sp.camera_id(inst, 1, None, 1)))
            self.look()
            n = next(n for s in self.all for n in s.waiting if n.instrume == inst)
            self.assertEqual(systems.telescope_for(n, self.all, own).get("name"), want, inst)
            os.remove(n.path)

    def test_f13_every_reduction_of_a_night_goes(self):
        a = log(n=80, night="2026-10-18", seed=1, run_id="again", written="2026-12-01T10:00:00-05:00")
        self.batch(a)[0].save()
        (s,) = self.look()
        n = next(x for x in s.settings[0].saved if x.log == a)
        self.assertEqual(self.take(n.run_key)["bands"]["TG"]["zero_point"]["n"], 1)

    def test_f16_a_name_that_cannot_be_kept_is_said(self):
        a = log(night="2026-12-19", seed=4, setup=LCO)
        self.look()
        sid = next(s.id for s in self.all if not s.saved)
        (got,) = self.batch(a, boxes={sid: learn.NewSystem(name="x", telescope="LCO ELP 0m4-06")})
        with open(systems.registry_path(), "w") as fh:
            fh.write("{oops")
        with self.assertRaisesRegex(learn.LearnError, "its name could not be kept"):
            got.save()
        self.assertTrue(got.saved)

    def second(self, name, focal, nights, learned_from=None, seed=5, zp1=19.0) -> str:
        """Another profile of this camera, as 1.3.0 saved it: learned from its nights (and `learned_from`)."""
        cam = sp.load(self.d["camera_path"])
        paths = []
        for i, night in enumerate(nights):
            doc, _t = synth_sky.make_log(n_frames=60, night=night, seed=seed + i, zp1=zp1)
            doc["setup"]["focal_header_mm"] = focal
            paths.append(synth_sky.write_log(doc))
        ds, _b = onsky.read_logs((learned_from or []) + paths, cam_lookup=lambda _c: cam)
        s = onsky.run_all(ds, None, 356, 300)
        pid = sp.system_id(name, focal, CAM)
        doc = onsky.apply_to_profile(s, None, "1.3.0", "k", system_id=pid, cam_id=CAM,
                                     telescope={"name": name, "focal_mm": focal}, setup=ds[-1].setup)
        doc["created"] = doc["updated"] = "2099-01-01T00:00:00Z"
        sp.write_json(sp.profile_path("systems", pid), doc)
        for r in s.nights:
            if r.ds.path in paths:
                k = history.record_run("onsky", r.ds.path, onsky.night_summary(r), camera_id=CAM, system_id=pid, app="t",
                                       values=onsky.night_values(r, pid))
                st = os.stat(r.ds.path)
                history.mark_onsky_file(r.ds.path, st.st_size, st.st_mtime, k)
        return pid

    def nights_of(self) -> dict:
        self.look()
        return {st.telescope: sorted(n.key[0][-5:] for n in st.saved) for s in self.all for st in s.settings}

    def test_g1_nights_go_with_a_renamed_telescope(self):
        old = [p for p, _k in self.saved.values()]
        self.second("iOptron 14 RC", 2900.0, ("2026-11-10", "2026-11-11"), learned_from=old, zp1=20.2)
        self.assertEqual(self.nights_of(), {"14in RC": [], "iOptron 14 RC": ["10-18", "10-19", "10-20", "11-10", "11-11"]})
        a = log(night="2026-12-01", seed=9, n=80)
        (b,) = self.batch(a)
        self.assertEqual((b.old["telescope"]["name"], b.short(), len(b.datasets)), ("iOptron 14 RC", 0, 6))

    def renamed(self) -> str:
        return self.second("iOptron 14 RC", 2900.0, ("2026-11-10", "2026-11-11"),
                           learned_from=[p for p, _k in self.saved.values()], zp1=20.2)

    def test_h1_a_rename_stays_settled(self):
        """Out and back of the earliest night, which the profile's words name no more, changes nobody's home."""
        pid = self.renamed()
        self.look()
        self.assertEqual(systems.load_renamed(), {self.d["system_id"]: pid})
        key = self.saved["2026-10-18"][1]
        every = {"14in RC": [], "iOptron 14 RC": ["10-18", "10-19", "10-20", "11-10", "11-11"]}
        for out in (True, False):
            doc = learn.take_out(pid, key, sp.load(sp.profile_path("systems", pid))["revision"], out)
            self.assertEqual(doc["profile_id"], pid)
            self.assertEqual(self.nights_of(), every)
        self.assertEqual(sp.load(self.d["system_path"])["revision"], 1)
        s = self.all[0]
        self.assertEqual(s.name, "iOptron 14 RC + ASI2600MC Air")
        self.assertEqual([st.now_under for st in s.settings], ["", "iOptron 14 RC"])
        self.assertEqual(s.setting_for(CAM, 2900.0).telescope, "iOptron 14 RC")
        pts = history.series_points("system", pid, "bands.zero_point", "TG", only={n.run_key for n in s.settings[0].saved})
        self.assertEqual([p["date"][-5:] for p in pts], ["10-18", "10-19", "11-10", "11-11"])       # 20 Oct was cloudy
        systems.rename(s, "My scope")                       # the file's other half stays
        self.assertEqual(systems.load_renamed(), {self.d["system_id"]: pid})

    def test_k1_the_earlier_name_used_once_more(self):
        """The profile learned last holds every night, whichever name it has."""
        self.renamed()
        old = [i["path"] for i in self.index.read()[0]]
        cam = sp.load(self.d["camera_path"])
        a = log(night="2026-11-15", seed=7, n=60)
        ds, _b = onsky.read_logs(old + [a], cam_lookup=lambda _c: cam)
        s = onsky.run_all(ds, None, 356, 300)
        doc = onsky.apply_to_profile(s, sp.load(self.d["system_path"]), "1.3.0", "k", system_id=self.d["system_id"], cam_id=CAM)
        doc["updated"] = "2099-02-01T00:00:00Z"
        sp.write_json(self.d["system_path"], doc)
        k = history.record_run("onsky", a, {"night": "2026-11-15", "target": ds[-1].target, "band": "TG"}, camera_id=CAM,
                               system_id=self.d["system_id"], app="t")
        st = os.stat(a)
        history.mark_onsky_file(a, st.st_size, st.st_mtime, k)
        self.assertEqual({n: len(v) for n, v in self.nights_of().items()}, {"14in RC": 6, "iOptron 14 RC": 0})

    def test_h1_three_names_in_a_row(self):
        self.renamed()
        self.look()
        old = [i["path"] for i in self.infos]
        self.second("Truss", 2900.0, ("2026-11-20",), learned_from=old, zp1=20.2, seed=8)
        got = self.nights_of()
        self.assertEqual({k: len(v) for k, v in got.items()}, {"14in RC": 0, "iOptron 14 RC": 0, "Truss": 6})

    def test_h2_two_real_telescopes_taking_turns_never_mix(self):
        """One counts more nights than were saved in it (a roll-back, a log never saved): still not a rename."""
        self.second("Other Scope", 2950.0, ("2026-10-17", "2026-10-21"))
        p = next(p for p in sp.list_profiles("systems") if sp.load(p)["telescope"]["name"] == "Other Scope")
        doc = sp.load(p)
        doc["bands"]["TG"]["zero_point"]["n"] = 3
        sp.write_json(p, doc)
        self.assertEqual(self.nights_of(), {"14in RC": ["10-18", "10-19", "10-20"], "Other Scope": ["10-17", "10-21"]})
        self.assertEqual(systems.load_renamed(), {})

    def test_h3_the_nearest_focal_length_wins(self):
        self.second("Other Scope", 2920.0, ("2026-11-10",))
        (s,) = [s for s in self.look() if s.known]
        self.assertEqual([s.setting_for(CAM, f).telescope for f in (2900.0, 2902.0, 2920.0)],
                         ["14in RC", "14in RC", "Other Scope"])

    def test_h4_a_profile_with_a_lost_night_is_not_marked(self):
        import shutil
        shutil.rmtree(os.path.join(self.tmp, "logs"))
        os.rename(self.saved["2026-10-19"][0], os.path.join(self.tmp, "away.json"))
        doc = sp.load(self.d["system_path"])
        doc["learning"]["rules"] = "1.0.0"
        sp.write_json(self.d["system_path"], doc)
        (got,) = history.relearn_profiles()
        self.assertEqual((got["lost"], sp.load(self.d["system_path"])["revision"]), (1, 1))
        self.assertEqual((history.relearn_needed(), history.relearn_profiles()), ([], []))      # once, not over and over
        os.rename(os.path.join(self.tmp, "away.json"), self.saved["2026-10-19"][0])
        (got,) = history.relearn_profiles()
        self.assertEqual((got["nights"], history.relearn_needed()), (3, []))

    def test_g1_another_telescope_keeps_its_own(self):
        self.second("Other Scope", 2950.0, ("2026-11-10", "2026-11-11"))
        self.assertEqual(self.nights_of(), {"14in RC": ["10-18", "10-19", "10-20"], "Other Scope": ["11-10", "11-11"]})

    def test_g2_learning_again_keeps_two_profiles_apart(self):
        self.second("Other Scope", 2950.0, ("2026-11-10", "2026-11-11"))
        before = {}
        for p in sp.list_profiles("systems"):
            doc = sp.load(p)
            before[p] = doc["bands"]["TG"]["zero_point"]["value"]
            doc["learning"]["rules"] = "1.0.0"
            sp.write_json(p, doc)
        self.assertEqual(len(history.relearn_profiles()), 2)
        for p, zp in before.items():
            self.assertAlmostEqual(sp.load(p)["bands"]["TG"]["zero_point"]["value"], zp, places=2)

    def test_g3_the_labels_stay_after_a_save(self):
        pid = self.second("Other Scope", 2950.0, ("2026-11-10", "2026-11-11"))

        def labels():
            return {st.system_doc["profile_id"]: st.words for s in self.look() for st in s.settings}
        was = labels()
        self.assertEqual(sorted(was.values()), ["Gain 100, offset 50, bin 1 (14in RC)",
                                                "Gain 100, offset 50, bin 1 (Other Scope)"])
        doc = sp.load(next(p for p in sp.list_profiles("systems") if sp.load(p)["profile_id"] == pid))
        sp.save_profile(doc, "t")
        self.assertEqual(labels(), was)

    def test_g6_a_waiting_night_the_profile_counted_is_not_missed(self):
        import sqlite3
        path, key = self.saved["2026-10-19"]
        con = sqlite3.connect(sp.runs_db_path())
        with con:
            con.execute("DELETE FROM run_values WHERE run_id IN (SELECT id FROM runs WHERE run_key=?)", (key,))
            con.execute("DELETE FROM onsky_files WHERE run_id IN (SELECT id FROM runs WHERE run_key=?)", (key,))
            con.execute("DELETE FROM runs WHERE run_key=?", (key,))
        con.close()
        (b,) = self.batch(path)
        self.assertEqual(b.short(), 0)

    def test_g7_a_deleted_profiles_nights_wait_and_join_no_neighbor(self):
        pid = self.second("Other Scope", 2950.0, ("2026-11-10", "2026-11-11"))
        os.remove(next(p for p in sp.list_profiles("systems") if sp.load(p)["profile_id"] == pid))
        self.assertEqual(self.nights_of(), {"14in RC": ["10-18", "10-19", "10-20"]})
        self.assertEqual(sorted(n.night for s in self.all for n in s.waiting), ["2026-11-10", "2026-11-11"])

    def test_g9_telescope_numbers_go_to_that_telescope_only(self):
        self.second("Other Scope", 2950.0, ("2026-11-10", "2026-11-11"))
        self.look()
        s = next(s for s in self.all if len(s.settings) == 2)
        learn.set_telescope(s, "Other Scope", 200.0, None)
        got = {d["telescope"]["name"]: d["telescope"].get("aperture_mm") for d in map(sp.load, sp.list_profiles("systems"))}
        self.assertEqual(got["Other Scope"], 200.0)
        self.assertNotEqual(got["14in RC"], 200.0)

    def test_a_profile_that_was_deleted_gives_its_nights_back(self):
        os.remove(self.d["system_path"])
        (s,) = self.look()
        self.assertEqual((s.known, len(s.waiting)), (False, 3))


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
        doc = self.take(key)
        self.assertEqual((doc["revision"], doc["bands"]["TG"]["zero_point"]["n"]), (2, 1))
        (s,) = self.look()
        self.assertEqual(s.waiting, [])                               # taken out is not waiting
        doc = self.take(key, False)
        self.assertEqual(doc["bands"]["TG"]["zero_point"]["value"], before["value"])
        self.assertEqual(doc["bands"]["TG"]["zero_point"]["n"], 2)

    def test_a_value_no_night_gives_any_more_goes(self):
        for night in ("2026-10-18", "2026-10-19"):
            (s,) = self.look()
            doc = self.take(self.saved[night][1])
        self.assertNotIn("zero_point", doc["bands"]["TG"])            # only the cloudy night is left
        self.assertIn("fwhm_in_focus", doc["bands"]["TG"])

    def test_a_missing_log_stops_it_with_nothing_changed(self):
        os.remove(self.saved["2026-10-19"][0])
        os.remove(self.d["summary"].nights[1].ds.path)
        (s,) = self.look()
        self.assertEqual(len(s.settings[0].lost()), 1)
        with open(self.d["system_path"], "rb") as fh:
            before = fh.read()
        with self.assertRaisesRegex(learn.LearnError, "no log that can be read"):
            self.take(self.saved["2026-10-18"][1])
        with open(self.d["system_path"], "rb") as fh:
            self.assertEqual(fh.read(), before)
        self.assertFalse(any(r["removed"] for r in history.recent_runs(500, removed=True)))


@unittest.skipUnless(HAVE_TK, "needs a display (run under xvfb-run)")
class TestNightWords(unittest.TestCase):
    def test_plain_words(self):
        import systems_page
        for worst, clear, want in (
                ("", True, "Used"), ("not photometric: clouds or haze", False, "Cloudy, zero point not used"),
                ("not photometric: probably thin cloud", False, "Thin cloud, zero point not used"),
                ("⚠ Not photometric: the zero point moved 0.220 mag", False, "Cloudy, zero point not used"),
                ("⚠ Marginal: clear for 1.7 of 2.7 h", True, "Zero point drifted, kept in reserve"),
                ("⚠ Zero point scale: an older SHOBS-P log", True, "Used. Zero point may be too faint"),
                ("⚠ Looks like dew from 03:42 UT: the zero point faded", False, "Dew from 03:42 UT, zero point not used"),
                ("⚠ No zero point: too few frames.", False, "⚠ No zero point: too few frames.")):
            row = {"kind": "onsky", "status": "ok", "summary": json.dumps({"worst": worst, "photometric": clear})}
            self.assertEqual(systems_page.night_words(row), want)


class TestPages(Case):
    def setUp(self):
        super().setUp()
        self.p = mock.patch("sky_words.shobs_p_telescope", return_value={"name": "14in RC", "aperture_mm": 356.0,
                                                                         "elevation_m": 300.0})
        self.p.start()
        self.clock = mock.patch("add_page.time", types.SimpleNamespace(time=lambda: 1796083200.0))     # 1 Dec 2026
        self.clock.start()

    def review(self, night: str = ""):
        """Press Review and add on the first line (or on the one holding this night)."""
        page = self.app.add_page
        g = next(g for g in page.groups if not night or any(n.night == night for n in g.nights))
        page.buttons[g.id][0].invoke()
        self.assertTrue(self.app.jobs.wait(60))

    def open(self):
        import flux_app
        self.app = flux_app.App(testing=True)
        self.app.update()
        return self.app

    def tearDown(self):
        self.clock.stop()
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

    def test_a_short_run_is_known_by_its_finding(self):
        rows = [dict(run_key=f"r{i}", kind="onsky", key="bands.zero_point_at_x", channel="V", value=20.96, date=f"2026-12-2{i}",
                     started="", status="ok", summary=json.dumps({"photometric": False, "worst": w}))
                for i, w in enumerate(("too short to judge the sky", "not photometric: clouds or haze"))]
        with mock.patch.object(history, "_setup_rows", return_value=rows):
            self.assertEqual([p["too_short"] for p in history.series_points("system", "x")], [True, False])
        self.app = None

    def test_runs_too_short_to_judge_are_shown_not_denied(self):
        """John, 24 Dec 2026: LCO visits of six minutes. Overview said nothing was measured; Trends had the points."""
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0])
        st, band = page.setting(), page.filter()
        self.assertTrue(page._zero_points(st, band)[1])                    # nights that count: as before
        real = history.series_points

        def only_short(kind, sid, key=None, *a, **kw):
            if key == "bands.zero_point":
                return []
            return [dict(p, photometric=False, marginal=False, too_short=True) for p in real(kind, sid, key, *a, **kw)]
        doc = copy.deepcopy(st.system_doc)
        for k in ("zero_point", "extinction_k"):
            doc["bands"][band].pop(k, None)
        with mock.patch.object(history, "series_points", only_short), mock.patch.object(st, "system_doc", doc):
            page.show_overview()
            ax = page.fig.axes[0]
            self.assertIn("not counted", ax.get_title(loc="left") + ax.get_title())
            self.assertIn("too short to judge the sky", [t.get_text() for t in ax.get_legend().get_texts()])
            self.assertEqual(ax.yaxis.get_major_formatter().get_offset(), "")
            self.assertIn("too short", page.note_var.get())
            first = page.sky_table.item(page.sky_table.get_children()[0])
            self.assertEqual(list(first["values"]), ["Not measured", "Runs too short"])

    def test_opens_on_systems_with_saved_data_only(self):
        log(night="2026-12-19", seed=4, setup=LCO)
        log(night="2026-11-06", seed=7, band="TR")
        app = self.open()
        page = app.systems_page
        self.assertEqual(app.title_var.get(), "Systems")
        self.assertEqual([s.name for s in page.systems], ["14in RC + ASI2600MC Air"])
        self.assertEqual(app.step_buttons[1].cget("text"), "2   Add data (2)")      # the only hint: systems to review
        words = " ".join(w.cget("text") for w in page.list.body.winfo_children() if "text" in w.keys())
        self.assertIn("14in RC + ASI2600MC Air", words)
        self.assertIn("20 Oct 2026", words)
        for no in ("aiting", "Gain", "LCO", "not saved"):
            self.assertNotIn(no, words)
        page.open(page.systems[0])
        for key in ("System", "Gain", "Offset", "Binning", "Filter"):          # one choice each: grayed
            self.assertEqual(str(page.boxes[key].cget("state")), "disabled", key)
        self.assertEqual(page.vars["Filter"].get(), "Green (TG)")
        self.assertEqual(app.title_var.get(), "14in RC + ASI2600MC Air")
        self.assertIn("3 saved nights, the last on 20 Oct 2026", app.subtitle_var.get())
        for t in page.tabs.values():
            page.nb.select(t)
            app.update()
        self.assertEqual(len(page.night_rows), 3)
        self.assertEqual(sorted(page.night_tree.set(i, "status") for i in page.night_rows),
                         ["Cloudy, zero point not used", "Used", "Used"])
        app.step_buttons[0].invoke()                                           # Systems is always the list
        self.assertEqual((app.title_var.get(), page.opened), ("Systems", False))

    def test_review_and_save(self):
        a = log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        again = log(night="2026-10-18", seed=8, run_id="again", written="2026-12-01T10:00:00-05:00")
        log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        self.assertEqual([([n.path for n in g.nights], g.older) for g in page.groups if g.system.known],
                         [([a], False), ([again], True)])                      # the re-run is folded away
        self.review("2026-11-02")
        view = page.review
        self.assertEqual(len(view.night_rows), 1)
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
        self.assertEqual(app.title_var.get(), "Add data")                      # back to the list, for the next one
        self.assertIn("1 night added to 14in RC + ASI2600MC Air", page.msg_var.get())
        self.assertEqual([g.system.name for g in page.new_groups()], ["LCO Texas sq31"])
        page.open_btn.invoke()
        self.assertTrue(app.systems_page.opened)
        self.assertEqual(app.title_var.get(), "14in RC + ASI2600MC Air")
        self.assertEqual(sp.load(self.d["system_path"])["revision"], 2)
        self.assertEqual(page.waiting(), 2)

    def test_new_system_window(self):
        import add_page
        a = log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        s = next(x for x in page.systems if not x.saved)
        dlg = add_page.NewSystemDialog(app, s, s.waiting, page.systems)
        app.update()
        self.assertEqual((dlg.vars["name"].get(), dlg.vars["telescope"].get(), dlg.vars["aperture"].get()),
                         ("LCO Texas sq31", "LCO ELP 0m4-06", "350"))
        self.assertEqual(dlg.vars["elevation"].get(), "2070")                   # LCO's own number, never your site's
        dlg.vars["aperture"].set("wide")
        dlg.ok()
        self.assertIn("not a number", dlg.msg_var.get())
        dlg.vars["aperture"].set("350")
        dlg.ok()
        box = dlg.answer[1]
        self.assertIsNone(box.gain)                                             # the header's own: not marked as typed
        with self.answer(lambda _d: ("new", box)):
            self.review("2026-12-19")
        page.review.save()
        self.assertTrue(app.jobs.wait(60))
        page.open_btn.invoke()
        self.assertEqual(app.systems_page.system().name, "LCO Texas sq31")
        self.assertIn("header and the maker's data sheet", app.systems_page.note_var.get())
        self.assertTrue(a)

    def test_cancel_writes_nothing(self):
        log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        before = tree_bytes(sp.data_dir())
        with self.answer(lambda _d: ("cancel", None)):
            self.review()
        self.assertEqual(tree_bytes(sp.data_dir()), before)

    def test_own_new_camera_offers_shobs_ps_telescope(self):
        import add_page
        log(night="2026-12-21", seed=4, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mm-pro__g100__o50__bin1",
                                                   instrume="ZWO ASI2600MM Pro"))
        app = self.open()
        s = next(x for x in app.add_page.systems if not x.saved)
        self.assertEqual(s.name, "14in RC + ASI2600MM Pro")
        dlg = add_page.NewSystemDialog(app, s, s.waiting, app.add_page.systems)
        self.assertEqual(dlg.vars["telescope"].get(), "14in RC")                # what SHOBS-SCHED's Setup says
        dlg.destroy()

    def test_f14_a_name_in_use_is_refused(self):
        import add_page
        log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        s = next(x for x in app.add_page.systems if not x.saved)
        dlg = add_page.NewSystemDialog(app, s, s.waiting, app.add_page.systems)
        dlg.vars["name"].set("14in RC + ASI2600MC Air")
        dlg.ok()
        self.assertIn("already called", dlg.msg_var.get())
        dlg.destroy()

    def test_f12_a_save_that_ends_late_leaves_the_new_list_alone(self):
        a = log(night="2026-11-02", seed=9)
        log(night="2026-11-05", seed=7, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mc-air__g120__o50__bin1"))
        app = self.open()
        app.show_page(1)
        page, view = app.add_page, app.add_page.review
        self.review()
        old = list(view.list)
        view.save()
        view.list, view.at = [old[1], old[0]], 0                 # another list opened while it saves
        self.assertTrue(app.jobs.wait(60))
        self.assertEqual(view.at, 0)
        self.assertTrue(a)

    def test_unreadable_history_is_said_on_both_pages(self):
        with open(sp.runs_db_path(), "wb") as fh:
            fh.write(b"not a database" * 200)
        app = self.open()
        self.assertIn("run history cannot be read", app.systems_page.list_msg.get())
        app.show_page(1)
        self.assertIn("run history cannot be read", app.add_page.msg_var.get())
        self.assertEqual(app.add_page.buttons, {})
        self.assertNotIn("caught up", self.words(app.add_page.list.body))

    def test_telescope_numbers_can_be_typed(self):
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0])
        page.telescope()
        dlg = page.tel_dialog
        dlg.vars[0].set("350")
        dlg.vars[1].set("310")
        dlg.ok()
        self.assertEqual(sp.load(self.d["system_path"])["telescope"]["aperture_mm"], 350.0)
        self.assertNotIn("310", sp.dumps(sp.load(self.d["system_path"])["telescope"]))
        self.assertEqual(learn.telescope_numbers(page.system(), CAM, 2900.0, None), (350.0, 310.0))

    def test_first_look_runs_on_the_busy_bar(self):
        log(night="2026-11-02", seed=9)
        app = self.open()
        (g,) = app.add_page.groups
        app.testing = False
        app.add_page.index.warm = False
        got = []
        app.add_page.load(lambda: got.append(1))
        self.assertEqual(got, [])
        page = app.add_page
        self.assertEqual(page.buttons, {})
        self.assertIn("Looking at your nights", self.words(page.list.body))
        page.review_group(g)                                                     # a click meanwhile does nothing
        self.assertEqual(page.msg_var.get(), "")
        self.assertTrue(app.jobs.wait(60))
        self.assertEqual(got, [1])
        self.assertEqual(list(page.buttons), [g.id])
        app.testing = True

    def test_j1_a_lost_night_does_not_start_learning_again_over_and_over(self):
        import shutil
        shutil.rmtree(os.path.join(self.tmp, "logs"))
        os.remove(self.saved["2026-10-19"][0])
        doc = sp.load(self.d["system_path"])
        doc["learning"]["rules"] = "1.0.0"
        sp.write_json(self.d["system_path"], doc)
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0])
        real, calls = history.relearn_profiles, []
        with mock.patch("history.relearn_profiles", side_effect=lambda step=None: (calls.append(1), real(step))[1]):
            page.nb.select(page.tabs["Trends"])
            for _ in range(5):
                app.update()
                app.jobs.wait(30)
                page.refresh()
        self.assertEqual(len(calls), 1)

    def test_j2_a_damaged_names_file_is_said(self):
        with open(systems.registry_path(), "w") as fh:
            fh.write("{")
        app = self.open()
        self.assertIn("system names and events is damaged", app.systems_page.list_msg.get())

    def test_j4_a_night_an_older_flux_added_since_is_said(self):
        import sqlite3
        con = sqlite3.connect(sp.runs_db_path())
        with con:
            con.execute("UPDATE runs SET system_id=?, run_key='onsky-20990101-000000-abcd' WHERE run_key=?",
                        (sp.system_id("Old name", 2900, CAM), self.saved["2026-10-19"][1]))
        con.close()
        doc = sp.load(self.d["system_path"])
        doc["learning"]["last_onsky_run"] = "sky-20261101-000000-abcd"
        sp.save_profile(doc, "t")
        systems.save_registry([], {sp.system_id("Old name", 2900, CAM): self.d["system_id"]})
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0])
        page.nb.select(page.tabs["Nights"])
        app.update()
        self.assertIn("1 of them counts from your next save on", page.night_words.get())

    def test_h5_a_folder_that_cannot_be_read_is_said(self):
        app = self.open()
        with mock.patch.object(app.add_page.index, "read", side_effect=PermissionError(13, "Access is denied")):
            app.add_page.refresh()
        self.assertIn("cannot be read", app.add_page.msg_var.get())
        app.add_page.refresh()
        self.assertEqual(app.add_page.error, "")

    def test_f11_saving_on_fewer_nights_asks_first(self):
        import shutil
        log(night="2026-11-02", seed=9, airmass=(1.1, 1.8))
        os.remove(self.saved["2026-10-19"][0])
        shutil.rmtree(os.path.join(self.tmp, "logs"))
        app = self.open()
        app.show_page(1)
        page = app.add_page
        self.review()
        app.testing = False
        try:
            with mock.patch("add_page.messagebox.askyesno", return_value=False) as ask:
                page.review.save()
            self.assertIn("cannot be found any more", str(ask.call_args))
            self.assertEqual(sp.load(self.d["system_path"])["revision"], 1)
        finally:
            app.testing = True

    def words(self, w) -> str:
        got = [w.cget("text")] if "text" in w.keys() else []
        return " ".join(got + [self.words(x) for x in w.winfo_children()])

    def test_not_now_moves_these_nights_only(self):
        log(night="2026-12-19", seed=4, setup=LCO)
        app = self.open()
        app.show_page(1)
        page = app.add_page
        self.assertIn("New system", self.words(page.list.body))
        page.buttons[page.groups[0].id][1].invoke()
        self.assertEqual([g.older for g in page.groups], [True])
        self.assertIn("You're all caught up.", self.words(page.list.body))
        self.assertEqual(app.step_buttons[1].cget("text"), "2   Add data")
        self.assertEqual(page.buttons, {})                                      # folded
        log(night="2026-12-21", seed=5, setup=LCO)                              # the next night of that telescope shows
        page.refresh()
        self.assertEqual([(g.older, [n.night for n in g.nights]) for g in page.groups],
                         [(False, ["2026-12-21"]), (True, ["2026-12-19"])])
        page.older_btn.invoke()
        go, back = page.buttons[page.groups[1].id]
        self.assertEqual((go.cget("text"), back.cget("text")), ("Review and add", "Put back"))
        back.invoke()
        self.assertEqual([len(g.nights) for g in page.groups], [2])

    def test_l1_the_first_nights_are_never_folded(self):
        import shutil
        shutil.rmtree(sp.data_dir())
        log(night="2025-07-04", seed=4, written="2026-10-05T10:00:00-05:00")
        app = self.open()
        self.assertEqual([len(g.nights) for g in app.add_page.new_groups()], [1])
        self.assertNotIn("caught up", self.words(app.add_page.list.body))

    def test_l4_credits_keeps_its_heading(self):
        app = self.open()
        app.systems_page.buttons[app.systems_page.systems[0].id].invoke()
        app.show_credits()
        app.systems_page.refresh()
        self.assertEqual(app.title_var.get(), "Credits and sources")

    def test_l3_a_night_set_aside_says_so(self):
        import systems_page
        row = {"kind": "onsky", "status": "ok", "summary": json.dumps({"night": "2026-10-18", "target": "x", "worst": "",
                                                                       "photometric": True})}
        self.assertEqual(systems_page.night_words(row, {"2026-10-18": "disagrees with the other nights (20.60)"}),
                         "Zero point set aside: it disagrees with the other nights")

    def test_lco_sites_have_their_elevation(self):
        """John, 24 Dec: the New system window left it blank for TFN, and for every LCO site."""
        for site, m in (("tfn", 2330), ("elp", 2070), ("ogg", 3055), ("lsc", 2198), ("cpt", 1760), ("coj", 1116)):
            self.assertEqual(systems.lco_elevation(f"sq32-{site}-0m4-19__g0p77__ona__bin1"), m)
        self.assertIsNone(systems.lco_elevation(CAM))
        a = log(night="2026-12-19", seed=4, setup=LCO)                          # saved with the box left blank: still known
        self.look()
        s = next(s for s in self.all if any(n.path == a for n in s.waiting))
        self.assertEqual(learn.telescope_numbers(s, LCO["camera_id"], 1048.0, None)[1], 2070)

    def test_ignore_takes_a_night_off_the_list_and_no_file(self):
        """John, 24 Dec: ignore some of the older nights right there."""
        a = log(night="2025-07-04", seed=4, written="2026-11-05T10:00:00-05:00")
        b = log(night="2025-07-05", seed=5, written="2026-11-05T10:00:00-05:00")
        app = self.open()
        app.show_page(1)
        page = app.add_page
        page.older_btn.invoke()
        page.line_btns[a].invoke()
        self.assertTrue(os.path.isfile(a))
        self.assertEqual([[n.path for n in g.nights] for g in page.groups if not g.ignored], [[b]])
        self.assertIn("Older nights (1)", page.older_btn.cget("text"))
        self.assertIn("No file was deleted", page.msg_var.get())
        page.line_btns[b].invoke()                                       # the last one: Ignored nights is still there
        self.assertIsNone(page.older_btn)
        systems.rename(page.systems[0], "My scope")                      # kept through other changes
        page.refresh()
        page.ignored_btn.invoke()
        page.line_btns[a].invoke()
        self.assertEqual([[n.path for n in g.nights] for g in page.groups if not g.ignored], [[a]])
        self.assertIn("is back on the list", page.msg_var.get())
        c = log(night="2025-07-05", seed=5, run_id="new", written="2026-11-30T10:00:00-05:00")    # reduced again: shown again
        page.refresh()
        self.assertEqual([[n.path for n in g.nights] for g in page.new_groups()], [[c]])

    def test_old_nights_are_folded_unless_just_reduced(self):
        log(night="2025-07-04", seed=4, written="2026-11-05T10:00:00-05:00")
        fresh = log(night="2025-07-05", seed=5, written="2026-11-30T10:00:00-05:00")
        app = self.open()
        page = app.add_page
        self.assertEqual([[n.path for n in g.nights] for g in page.new_groups()], [[fresh]])
        self.assertEqual(sum(g.older for g in page.groups), 1)

    def test_a_stranger_that_looks_like_yours_starts_on_the_same(self):
        import add_page
        doc = sp.load(self.d["system_path"])
        doc["camera_profile"] = "andor-ccd-emccd-sdk2-ascom__g100__o50__bin1"
        doc["profile_id"] = sp.system_id("14in RC", 2900, doc["camera_profile"])
        sp.write_json(sp.profile_path("systems", doc["profile_id"]), doc)
        log(night="2026-12-20", seed=4, setup=dict(synth_sky.ZWO, camera_id="ascom-driver-for-andor-ccd-cameras__g1__ona__bin1",
                                                   instrume="Ascom Driver for Andor CCD Cameras"))
        app = self.open()
        page = app.add_page
        g = next(g for g in page.new_groups() if not g.system.known)
        self.assertIn("New camera name. Is it 14in RC + Andor", page.note(g))
        dlg = add_page.NewSystemDialog(app, g.system, g.nights, page.systems)
        self.assertEqual((dlg.what.get(), str(dlg.ok_btn.cget("state"))), ("", "disabled"))      # yours to say
        dlg.what.set("same")
        dlg._show()
        self.assertEqual((dlg.same.get(), str(dlg.ok_btn.cget("state"))), ("14in RC + Andor", "normal"))
        self.assertIn("(new camera name)", g.system.name)
        dlg.ok()
        systems.merge(dlg.answer[1], g.system)
        self.assertIn("14in RC + Andor", [s.name for s in page.scan()])          # no suffix sticks to it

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
        self.review()
        with mock.patch("shobs_profile.save_profile", side_effect=OSError("disk full")):
            page.review.save()
            self.assertTrue(app.jobs.wait(60))
        self.assertIn("disk full", page.review.msg_var.get())
        page.back()
        self.assertEqual([n.path for g in page.new_groups() for n in g.nights], [a])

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

    def test_opens_on_the_setting_with_the_most_nights(self):
        """John, 24 Dec: one night saved later at gain 120 hid the 43 nights and the bench run at gain 100."""
        a = log(night="2026-11-05", seed=7, setup=dict(synth_sky.ZWO, camera_id="zwo-asi2600mc-air__g120__o50__bin1"))
        (b,) = self.batch(a)
        b.save()
        doc = sp.load(b.system_path if hasattr(b, "system_path") else sp.profile_path("systems", b.profile_id()))
        doc["updated"] = "2099-01-01T00:00:00Z"
        sp.write_json(sp.profile_path("systems", b.profile_id()), doc)
        app = self.open()
        page = app.systems_page
        page.buttons[page.systems[0].id].invoke()
        self.assertEqual(page.vars["Gain"].get(), "100")
        self.assertEqual(page.note_var.get(), "")
        page.boxes["Gain"].current(1)
        page.picked("Gain")
        self.assertIn("with 1 saved night. Most of this system's nights are at gain 100, offset 50, bin 1: pick it above.",
                      page.note_var.get())

    def test_every_tab_follows_the_filter(self):
        """John, 24 Dec: All values and Trends showed the same whichever filter was picked."""
        a = log(night="2026-11-06", seed=7, band="TR", zp1=19.1)
        (b,) = self.batch(a)
        b.save()
        app = self.open()
        page = app.systems_page
        page.open(page.systems[0])

        def under(tree, iid=""):
            return [t for i in tree.get_children(iid) for t in [" ".join([tree.item(i, "text")] + [
                str(v) for v in tree.item(i, "values")])] + under(tree, i)]
        got = {}
        for i, band in enumerate(page.choices["Filter"]):
            page.boxes["Filter"].current(i)
            page.picked("Filter")
            for t in page.tabs:
                page.nb.select(page.tabs[t])
                app.update()
                page.show_tab()
                tree = {"Overview": page.sky_table, "Nights": page.night_tree, "All values": page.values.tree}.get(t)
                got[band, t] = under(tree) if tree is not None else [x[1] for x in page.trends.series] \
                    if t == "Trends" else under(page.bench_table)
        for t in ("Overview", "Nights", "All values", "Trends"):
            self.assertNotEqual(got["TG", t], got["TR", t], t)
        self.assertEqual(got["TG", "Camera bench"], got["TR", "Camera bench"])          # one camera, every filter
        self.assertNotIn("TG", " ".join(got["TR", "All values"]))
        self.assertNotIn("TG", [c for c in got["TR", "Trends"] if c])

    def test_headings_fit(self):
        import style
        app = self.open()
        for t in (app.systems_page.night_tree, app.systems_page.sky_table, app.add_page.review.table):
            for c in t["columns"]:
                self.assertGreaterEqual(int(t.column(c, "width")), style.heading_width(t, t.heading(c, "text")), c)


if __name__ == "__main__":
    unittest.main()
