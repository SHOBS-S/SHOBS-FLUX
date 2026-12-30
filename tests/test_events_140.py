"""1.4.0 (John, 30 Dec 2026): events of a system (a collimation, a cleaning) kept and marked on every trend plot; saved nights
and profiles follow the camera's gain; the thin cloud limit is 0.10 mag in Clear, where a field's star colors move the zero
point, and 0.05 everywhere else."""
from __future__ import annotations

import json
import math
import os
import time
import unittest

import history
import learn
import onsky
import report
import rollback
import shobs_profile as sp
import synth_sky
import systems
import trend_plots
from tests.test_systems_140 import CAM, HAVE_TK, Case, log

COL = "Collimation, back plate locked"


class TestEvents(Case):
    def test_kept_sorted_changed_and_removed_without_touching_a_profile(self):
        (s,) = self.look()
        with open(self.d["system_path"], "rb") as fh:
            before = fh.read()
        b = systems.set_event(s, "2026-10-20", " Collimation ")
        a = systems.set_event(s, "2026-10-01", "Mirror cleaning")
        self.assertEqual([(e["date"], e["note"]) for e in systems.events(s)],
                         [("2026-10-01", "Mirror cleaning"), ("2026-10-20", "Collimation")])
        systems.set_event(s, "2026-10-21", COL, was=b)
        self.assertEqual([e["note"] for e in systems.events(s)], ["Mirror cleaning", COL])
        systems.remove_event(s, a)
        self.assertEqual([e["date"] for e in systems.events(s)], ["2026-10-21"])
        with self.assertRaises(systems.EventError):                         # the one shown is gone meanwhile
            systems.set_event(s, "2026-10-02", "x", was=a)
        with open(self.d["system_path"], "rb") as fh:
            self.assertEqual(fh.read(), before)
        doc = sp.load(self.d["system_path"])
        self.assertEqual([e["note"] for e in systems.events_for(doc["camera_profile"], doc["telescope"]["focal_mm"])], [COL])

    def test_what_is_refused(self):
        (s,) = self.look()
        systems.set_event(s, "2026-10-20", "Collimation")
        for day, note in (("2026-10-20", "collimation"), ("2026-10-20", " "), ("", "x"), ("2026-13-01", "x"),
                          ("2199-01-01", "x"), ("2026-10-20", "x" * 81)):
            with self.assertRaises(systems.EventError):
                systems.set_event(s, day, note)
        self.assertEqual(len(systems.events(s)), 1)

    def test_other_changes_keep_the_events(self):
        (s,) = self.look()
        systems.set_event(s, "2026-10-20", "Collimation")
        systems.rename(s, "Big one")
        path = log(night="2026-11-02", seed=9)
        (s,) = self.look()
        systems.set_aside(s.waiting)
        systems.set_ignored(s.waiting)
        self.assertTrue(path)
        (s,) = self.look()
        self.assertEqual(s.name, "Big one")
        self.assertEqual(len(systems.events(s)), 1)

    def test_merge_brings_them_together_and_undo_takes_them_apart(self):
        log(night="2026-11-03", seed=9, setup=dict(synth_sky.ZWO, focal_header_mm=2102.0))
        a, b = self.look()
        systems.set_event(a, "2026-10-20", "Mine")
        systems.set_event(b, "2026-10-21", "Theirs")
        systems.merge(a, b)
        (m,) = [x for x in self.look() if x.merged]
        self.assertEqual([e["note"] for e in systems.events(m)], ["Mine", "Theirs"])
        systems.set_event(m, "2026-10-22", "After the merge")
        systems.separate(m)
        got = {x.members[0]["focal"]: [e["note"] for e in systems.events(x)] for x in self.look()}
        self.assertEqual(sorted(got.values()), [["Mine", "After the merge"], ["Theirs"]])

    def test_a_damaged_file_is_not_written_over(self):
        (s,) = self.look()
        with open(systems.registry_path(), "w") as fh:
            fh.write("{")
        with self.assertRaises(systems.RegistryError):
            systems.set_event(s, "2026-10-20", "Collimation")
        self.assertEqual(systems.events(s), [])

    def test_the_plot_marks_them_by_number(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        pts = [{"date": d, "value": 20.0, "sigma": 0.01, "photometric": True} for d in ("2026-10-18", "2026-10-22")]
        ev = [{"date": "2026-01-01", "note": "Long ago"}, {"date": "2026-10-20", "note": "Collimation"},
              {"date": "2026-10-25", "note": "Cleaning"}]
        self.assertEqual([i for i, _e in trend_plots.shown_events(pts, ev)], [2, 3])      # before the first point: left out
        self.assertEqual([i for i, _e in trend_plots.shown_events(pts, ev, "", "2026-10-24")], [2])
        self.assertEqual(trend_plots.shown_events([], ev), [])
        fig = Figure(figsize=(8, 3))
        FigureCanvasAgg(fig)
        trend_plots.draw_trend(fig, pts, "Zero point", "mag", events=ev, event="2026-10-20")
        ax = fig.axes[0]
        self.assertEqual([t.get_text() for t in ax.texts], ["2", "3"])
        for words in ("Collimation", "Cleaning", "after − before"):
            self.assertIn(words, ax.get_xlabel())
        fig.canvas.draw()
        self.assertGreaterEqual(ax.xaxis.label.get_window_extent().y0, 0)                 # the words are on the picture

    def test_many_events_in_a_low_plot(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        pts = [{"date": f"2026-10-{d:02d}", "value": 20.0, "sigma": 0.01, "photometric": True} for d in range(1, 28)]
        ev = [{"date": f"2026-10-{d:02d}", "note": "Collimation " * 5} for d in range(1, 28)]
        for size in ((11, 3.2), (9, 1.9)):
            fig = Figure(figsize=size)
            FigureCanvasAgg(fig)
            trend_plots.draw_trend(fig, pts, "Zero point", "mag", events=ev, event="2026-10-12")
            ax = fig.axes[0]
            self.assertTrue(ax.get_xlabel().startswith("after − before"))
            self.assertGreater(ax.get_position().height, 0.4)
            fig.canvas.draw()
            boxes = [t.get_window_extent() for t in ax.texts]
            for a, b in zip(boxes, boxes[1:]):
                self.assertLess(a.x1, b.x0)                                       # no flag runs into the next
            low = ax.transData.transform((0, 19.99))[1]
            self.assertGreater(low, max(b.y1 for b in boxes))                     # nor over the lowest point

    def test_four_events_a_day_do_not_become_one_flag(self):
        from matplotlib.figure import Figure
        pts = [{"date": f"2026-10-{d:02d}", "value": 20.0, "sigma": 0.01, "photometric": True} for d in range(1, 12)]
        ev = [{"date": f"2026-10-{d:02d}", "note": f"n{i}"} for d in range(1, 11) for i in range(4)]
        fig = Figure(figsize=(11, 3.2))
        trend_plots.draw_trend(fig, pts, "Zero point", "mag", events=ev)
        got = [t.get_text() for t in fig.axes[0].texts]
        self.assertEqual((got[0], got[-1], len(got)), ("1–4", "37–40", 10))

    def test_the_report_lists_them(self):
        (s,) = self.look()
        systems.set_event(s, "2026-10-19", COL)
        info = report.gather(self.d["system_path"], event="2026-10-19")
        self.assertEqual([e["note"] for e in info["events"]], [COL])
        self.assertGreaterEqual(report.write_pdf(info, self.path("r.pdf")), 6)


class TestGain(Case):
    def new_gain(self, factor=1.06, day=None):
        doc = sp.load(self.d["camera_path"])
        for ch in [doc["values"]] + list((doc.get("per_channel") or {}).values()):
            r = ch.get("gain_e_per_adu")
            if r and r.get("value"):
                r["value"], r["source"], r["date"] = r["value"] * factor, "measured", day or sp.now_iso()[:10]
        sp.save_profile(doc, "test")

    def zps(self):
        return {p["date"]: p["value"] for p in history.series_points("system", self.d["system_id"], "bands.zero_point", "TG")}

    def profile_zp(self):
        return sp.load(self.d["system_path"])["bands"]["TG"]["zero_point"]["value"]

    def settle(self):
        history.relearn_profiles()
        history.rejudge()

    def test_a_new_gain_moves_every_saved_night_and_the_profile(self):
        self.settle()
        self.assertEqual((history.stale_runs(), history.relearn_needed()), ([], []))
        was, prof = self.zps(), self.profile_zp()
        self.new_gain()
        self.assertEqual(len(history.stale_runs()), len(self.saved))
        self.assertEqual(len(history.relearn_needed()), 1)
        self.settle()
        step = 2.5 * math.log10(1.06)
        now = self.zps()
        self.assertEqual(set(now), set(was))
        for d in was:
            self.assertAlmostEqual(now[d] - was[d], step, delta=0.003)
        self.assertAlmostEqual(self.profile_zp() - prof, step, delta=0.003)
        self.assertEqual((history.stale_runs(), history.relearn_needed()), ([], []))      # once is enough

    def test_a_lower_gain_does_not_look_like_thin_cloud(self):
        self.settle()
        n = len(self.zps())
        self.new_gain(0.9)                                                    # 0.11 mag fainter: over the 0.05 limit
        self.settle()
        self.assertEqual(len(self.zps()), n)

    def test_a_night_without_its_log_is_tried_once_and_ringed(self):
        self.settle()
        p, _key = self.saved["2026-10-18"]
        with open(p, "rb") as fh:
            keep = fh.read()
        os.remove(p)
        for r in self.d["summary"].nights:                                    # the test data's own copies
            if r.ds.night == "2026-10-18" and os.path.exists(r.ds.path):
                os.remove(r.ds.path)
        self.new_gain()
        self.settle()
        pt = [x for x in history.series_points("system", self.d["system_id"], "bands.zero_point", "TG")
              if x["date"] == "2026-10-18"]
        self.assertTrue(pt[0]["left_behind"])
        self.assertEqual(history.stale_runs(), [])
        with open(p, "wb") as fh:                                             # its log is back: judged again
            fh.write(keep)
        self.assertEqual(len(history.stale_runs()), 1)
        history.rejudge()
        self.assertEqual(history.stale_runs(), [])

    def test_saved_before_flux_kept_the_gain(self):
        def cam(gain, source, created="2026-12-20T10:00:00-05:00"):
            return {"format": sp.CAMERA_FORMAT, "format_version": 1, "profile_id": "x__g1__o1__bin1", "created": created,
                    "values": {"gain_e_per_adu": sp.record(gain, "e-/ADU", source)}, "per_channel": {}}
        now = cam(0.25, "measured")
        os.makedirs(sp.sub_dir("history"), exist_ok=True)
        for rev, stamp, doc in ((1, "20261224-120000", cam(0.24, "header")), (2, "20261227-120000", cam(0.26, "measured"))):
            sp.write_json(os.path.join(sp.sub_dir("history"), f"cameras__x__g1__o1__bin1__rev{rev}__{stamp}-000001.json"), doc)
        for when, moved in (("2026-12-23T09:00:00-05:00", True), ("2026-12-26T09:00:00-05:00", True),
                            ("2026-12-28T09:00:00-05:00", False), ("sky-20261226-090000-ab12", True),
                            ("sky-20261228-090000-ab12", False), ("2026-12-01T09:00:00-05:00", True)):
            self.assertEqual(history.moved_on(None, "TG", now, when), moved, when)
        self.assertTrue(history.moved_on(None, "CV", now, "2026-12-28T09:00:00-05:00"))     # the Clear limit is new
        self.assertFalse(history.moved_on(None, "V", None, "2026-12-24"))

    def test_the_revision_of_that_time_is_gone_or_damaged(self):
        self.settle()
        time.sleep(1.1)
        self.unmark()
        time.sleep(1.1)
        self.new_gain()
        n = len(history.stale_runs())
        self.assertEqual(n, 3)
        path = sp.history_of("cameras", sp.load(self.d["camera_path"])["profile_id"])[-1]
        with open(path, "w") as fh:
            fh.write("{")
        history._old_revision.cache_clear()
        self.assertEqual(len(history.stale_runs()), n)
        os.remove(path)
        self.assertEqual(len(history.stale_runs()), n)

    def unmark(self):
        """As FLUX 1.3.0 saved them: no night and no filter says what it was judged with."""
        con = history.connect()
        for rid, summ in con.execute("SELECT id, summary FROM runs").fetchall():
            s = json.loads(summ)
            s.pop("judged_with", None)
            con.execute("UPDATE runs SET summary = ? WHERE id = ?", (json.dumps(s), rid))
        con.commit()
        con.close()
        doc = sp.load(self.d["system_path"])
        for k in ("judged_with", "judged_tried"):
            doc["learning"].pop(k, None)
        doc["bands"]["TG"]["zero_point"]["run"] = history.new_run_key("sky")
        sp.write_json(self.d["system_path"], doc)

    def test_nights_and_profile_move_together_after_a_typed_value(self):
        self.settle()
        time.sleep(1.1)                                                       # the history folder counts seconds
        self.unmark()
        self.assertEqual((history.stale_runs(), history.relearn_needed()), ([], []))
        was = self.profile_zp()
        time.sleep(1.1)
        self.new_gain()
        doc = sp.load(self.d["system_path"])
        doc["telescope"]["aperture_mm"] = 350.0                               # saved after the bench run, never learned again
        sp.save_profile(doc, "test")
        self.assertEqual((len(history.stale_runs()), len(history.relearn_needed())), (3, 1))
        self.settle()
        self.assertAlmostEqual(self.profile_zp() - was, 2.5 * math.log10(1.06), delta=0.003)

    def test_it_settles_when_a_filter_has_no_night(self):
        self.settle()
        doc = sp.load(self.d["system_path"])
        doc["bands"]["TR"] = json.loads(json.dumps(doc["bands"]["TG"]))
        sp.save_profile(doc, "test")
        self.new_gain()
        self.settle()
        self.assertEqual((history.stale_runs(), history.relearn_needed()), ([], []))
        self.new_gain()                                                       # and it is tried again for another gain
        self.assertEqual(len(history.relearn_needed()), 1)

    def test_it_settles_with_two_merged_cameras_of_different_gain(self):
        other = "zwo-asi2600mc-duo__g100__o50__bin1"
        cam = sp.load(self.d["camera_path"])
        cam["profile_id"] = other
        for ch in [cam["values"]] + list((cam.get("per_channel") or {}).values()):
            ch["gain_e_per_adu"]["value"] *= 1.02
        sp.save_profile(cam, "test")
        path = log(night="2026-09-01", seed=5, setup=dict(synth_sky.ZWO, camera_id=other))
        a, b = sorted(self.look(), key=lambda s: not s.known)
        systems.merge(a, b)
        (x,) = self.batch(path)
        x.save()
        self.settle()
        rev = sp.load(self.d["system_path"])["revision"]
        self.assertEqual((history.stale_runs(), history.relearn_needed()), ([], []))
        self.settle()
        self.assertEqual(sp.load(self.d["system_path"])["revision"], rev)

    def test_what_you_save_meanwhile_is_kept(self):
        self.settle()
        self.new_gain()

        def step(words):
            if words.startswith("Learning"):
                doc = sp.load(self.d["system_path"])
                doc["telescope"]["aperture_mm"] = 111.0
                sp.save_profile(doc, "test")
        (got,) = history.relearn_profiles(step)
        self.assertTrue(got["again"])
        self.assertEqual(sp.load(self.d["system_path"])["telescope"]["aperture_mm"], 111.0)
        self.settle()                                                         # the next look learns it, with your value
        self.assertEqual(sp.load(self.d["system_path"])["telescope"]["aperture_mm"], 111.0)
        self.assertEqual(history.relearn_needed(), [])

    def test_a_roll_back_is_not_learned_over(self):
        self.settle()
        self.new_gain()
        self.settle()
        rollback.roll_back(self.d["system_path"], rollback.revisions(self.d["system_path"])[0]["path"], "test")
        self.assertEqual(history.relearn_needed(), [])

    def test_a_filter_left_alone_keeps_its_mark(self):
        (b,) = self.batch(log(night="2026-11-06", seed=7, band="TR"))
        b.save()
        marks = onsky.marks_of(sp.load(self.d["system_path"]))
        self.assertIn("TR", marks)
        self.new_gain()
        (b,) = self.batch(log(night="2026-11-07", seed=8, band="TR"))
        b.save()
        got = onsky.marks_of(sp.load(self.d["system_path"]))
        self.assertEqual(got.get("TG"), marks.get("TG"))
        self.assertNotEqual(got["TR"], marks["TR"])
        self.assertEqual(len(history.relearn_needed()), 1)


class TestClear(unittest.TestCase):
    def test_the_limit_is_wider_in_clear_only(self):
        self.assertEqual([onsky.cirrus_mag(b) for b in ("CV", "V", "TG", "B", None)], [0.10, 0.05, 0.05, 0.05, 0.05])


class TestClearNights(Case):
    def judge(self, band, below):
        doc, t = synth_sky.make_log(n_frames=80, band=band, setup=dict(synth_sky.ZWO, bayer_pattern=None))
        ds = onsky.load_dataset(json.loads(json.dumps(doc)), lambda _c: sp.load(self.d["camera_path"]))
        zp = onsky.analyse(ds).zp1
        return ds, onsky.analyse(ds, zp_ref=(zp + below, "profile"))

    def test_a_bluer_field_counts_in_clear_and_not_in_v(self):
        ds, r = self.judge("CV", 0.08)
        self.assertTrue(ds.scale_exact)
        self.assertTrue(r.photometric)
        self.assertFalse(self.judge("CV", 0.14)[1].photometric)
        self.assertFalse(self.judge("V", 0.08)[1].photometric)


@unittest.skipUnless(HAVE_TK, "needs a display (run under xvfb-run)")
class TestWindows(Case):
    def setUp(self):
        super().setUp()
        import flux_app
        self.app = flux_app.App(testing=True)
        self.app.update()
        self.app.jobs.wait(60)
        self.page = self.app.systems_page

    def tearDown(self):
        self.app.destroy()
        super().tearDown()

    def test_add_pick_change_and_remove(self):
        import history_page
        self.page.open(self.page.systems[0])
        self.page.nb.select(self.page.tabs["Trends"])
        self.app.update()
        self.app.jobs.wait(60)
        hp = self.page.trends
        hp.edit_events()
        d = hp.events_dialog
        self.app.update()
        self.assertTrue(d.remove_btn.instate(["disabled"]))
        d.date_var.set("someday")
        d.add()
        self.assertIn("Type the date", d.msg_var.get())
        d.date_var.set("19 Oct 2026")
        d.note_var.set(COL)
        d.add()
        self.assertIn("✔", d.msg_var.get())
        hp._fill_events()
        hp.event_var.set(hp.event_entry.cget("values")[1])
        hp._picked_event()
        self.assertIn("Before", hp.msg_var.get())
        self.assertIn(COL, hp.fig.axes[0].get_xlabel())
        self.page.report()
        self.assertEqual(history_page.parse_event(self.page.report_dialog.event_var.get()), "2026-10-19")
        self.page.report_dialog.destroy()
        d.tree.selection_set(d.tree.get_children()[0])
        self.app.update()
        self.assertFalse(d.remove_btn.instate(["disabled"]))
        hp.edit_events()
        self.assertIs(hp.events_dialog, d)                                    # one window
        d.note_var.set("Collimation: again")
        d.change()
        self.assertEqual(hp.event_var.get(), "")                              # the picked one is not there under that name
        self.assertEqual([e["note"] for e in hp.events()], ["Collimation: again"])
        self.assertEqual(history_page.parse_event(history_page.event_words(hp.events()[0])), "2026-10-19")
        d.remove()
        self.assertEqual(hp.events(), [])
        d.destroy()


if __name__ == "__main__":
    unittest.main()
