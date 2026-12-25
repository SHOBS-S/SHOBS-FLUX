"""1.4.0, Fable review 8 (24 Dec 2026): damaged and locked camera profiles, the Andor's sensor, binned cameras, the spec's
dark current at the camera's own temperature, runs too short to judge, and the Spec curves and Add data windows."""
import copy
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import history  # noqa: E402
import instrument  # noqa: E402
import learn  # noqa: E402
import report  # noqa: E402
import shobs_profile as sp  # noqa: E402
from test_spec_others import ANDOR  # noqa: E402
from test_systems_140 import TempData, TestPages, log  # noqa: E402

NO_SPECS = mock.patch.object(instrument, "BUILTIN_SPECS", os.path.join(HERE, "no such folder"))


def key(name="ZWO ASI2600MM Pro", gain=100.0, binning=1, **more):
    return {"instrume": name, "camera_id": sp.camera_id(name, gain, 50, binning), "gain_setting": gain, "offset": 50,
            "camera_binning": binning, "e_per_adu_header": 0.2428, "adu_step": 1, "pixel_um": 3.76, **more}


def before_the_spec(**kw):
    with NO_SPECS:
        return learn.new_camera_doc(key(**kw))


class TestProfiles(TempData):
    def put(self, doc, name=None):
        path = os.path.join(sp.sub_dir("cameras"), (name or doc["profile_id"]) + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    def folder(self):
        out = {}
        for name in os.listdir(sp.sub_dir("cameras")):
            with open(os.path.join(sp.sub_dir("cameras"), name), encoding="utf-8") as fh:
                out[name] = fh.read()
        return out

    def test_a_damaged_profile_is_left_alone_and_never_raises(self):
        number = before_the_spec()
        number["values"]["read_noise_e"] = 5.0
        number["values"]["dark_current_e_per_px_s"] = sp.record(0.1, "e-/px/s", "measured")
        number["values"]["qe_peak"] = sp.record(0.9, "fraction", "user")
        whole = before_the_spec()
        for part in ({"mode": "x"}, {"mode": [1]}, {"camera": "ZWO"}, {"values": "x"}, {"values": []}, number):
            self.put(dict(copy.deepcopy(whole), **part))                    # under its own name, so it would be written
            was = self.folder()
            self.assertEqual(instrument.refill_saved("t"), [], part)
            for name in ("ZWO ASI2600MM Pro", ANDOR):
                instrument.find_spec(name)
            self.assertEqual(self.folder(), was)
        self.assertEqual(os.listdir(sp.sub_dir("history")), [])

    def test_a_stray_copy_never_overwrites_the_measured_profile(self):
        doc = before_the_spec()
        self.put(doc, doc["profile_id"] + " - Copy")
        for k, v in (("read_noise_e", 1.52), ("dark_current_e_per_px_s", 0.0004), ("gain_e_per_adu", 0.2511)):
            doc["values"][k] = sp.record(v, doc["values"][k]["unit"], "measured")
        doc["values"]["qe_peak"] = sp.record(0.9, "fraction", "user")
        self.put(doc)
        was = self.folder()
        for _ in range(2):
            self.assertEqual(instrument.refill_saved("t"), [])
        self.assertEqual(self.folder(), was)

    def test_stray_copies_are_neither_learned_nor_shown(self):
        import systems
        cam = before_the_spec()
        self.put(cam)
        for word in (" - Copy", "_backup"):
            self.put(dict(copy.deepcopy(cam), values=dict(cam["values"], gain_e_per_adu=sp.record(9.99, "e-/ADU", "estimate"))),
                     cam["profile_id"] + word)
        doc = {"format": sp.SYSTEM_FORMAT, "format_version": sp.FORMAT_VERSION, "profile_id": "real", "camera_profile": cam["profile_id"],
               "telescope": {"name": "14 RC", "focal_mm": 2900.0, "aperture_mm": 356.0}, "revision": 1,
               "learning": {"rules": "old"}, "bands": {}}
        for name in ("real", "real - Copy", "real_backup"):
            sp.write_json(os.path.join(sp.sub_dir("systems"), name + ".json"), doc)
        import settings
        with mock.patch.object(settings, "log") as said:
            for _ in range(2):
                self.assertEqual([os.path.basename(p) for p in instrument.own_profiles("systems")], ["real.json"])
        self.assertEqual(said.call_count, 2)                                # each of the two copies, once
        with mock.patch.object(history, "_onsky_profile", return_value=True):
            self.assertEqual([os.path.basename(p) for p in history.relearn_needed()], ["real.json"])
        got = systems.build([])
        settings = [st for s in got for st in s.settings]
        self.assertEqual({os.path.basename(st.camera_path) for st in settings if st.camera_path}, {cam["profile_id"] + ".json"})
        self.assertEqual({os.path.basename(st.system_path) for st in settings if st.system_path}, {"real.json"})

    def test_a_binned_andor_without_its_sensor_finds_the_spec(self):
        self.andor(1.0, "DZ936N-BV", 2048)
        doc = learn.new_camera_doc(key(ANDOR, 1.0, 2, pixel_um=13.5))
        doc["camera"].update(sensor=None, width_px=1024, height_px=1024)
        self.assertEqual(report.camera_spec(doc)["spec_id"], "andor-ikon-l-936-bv")

    def test_a_locked_profile_leaves_no_copies_in_history(self):
        self.put(before_the_spec())
        with mock.patch.object(sp, "write_json", side_effect=PermissionError("in use")):
            for _ in range(3):
                self.assertEqual(instrument.refill_saved("t"), [])
        self.assertEqual(os.listdir(sp.sub_dir("history")), [])
        self.assertEqual(len(instrument.refill_saved("t")), 1)
        self.assertEqual(instrument.refill_saved("t"), [])
        self.assertEqual(len(os.listdir(sp.sub_dir("history"))), 1)

    def test_dark_current_at_the_cameras_own_temperature(self):
        doc = before_the_spec()
        doc["mode"]["set_temp_c"] = 0
        spec = instrument.find_spec("ZWO ASI2600MM Pro")
        want = round(instrument.dark_from_curve(spec["dark_current_curve"]["points"], 0), 6)
        instrument.refill_from_spec(doc)
        rec = doc["values"]["dark_current_e_per_px_s"]
        self.assertEqual((rec["value"], rec["conditions"], rec["source"]), (want, "0 °C", "spec"))
        # an earlier 1.4.0 build put in the maker's one number, at its own temperature
        doc["values"]["dark_current_e_per_px_s"] = instrument.spec_dark(spec, None)
        self.assertEqual(instrument.refill_from_spec(doc), ["dark_current_e_per_px_s"])
        self.assertEqual(doc["values"]["dark_current_e_per_px_s"]["value"], want)
        self.assertEqual(instrument.refill_from_spec(doc), [])
        for source in ("measured", "user", "header"):
            doc["values"]["dark_current_e_per_px_s"] = dict(rec, value=0.5, source=source)
            self.assertEqual(instrument.refill_from_spec(doc), [])

    def test_a_binned_camera_is_the_same_before_and_after_the_spec(self):
        early, late = before_the_spec(binning=2), learn.new_camera_doc(key(binning=2))
        instrument.refill_from_spec(early)
        for k in ("read_noise_e", "dark_current_e_per_px_s", "qe_peak", "full_well_e"):
            self.assertEqual((early["values"][k]["value"], early["values"][k]["source"]),
                             (late["values"][k]["value"], late["values"][k]["source"]), k)
        self.assertEqual(late["values"]["read_noise_e"]["source"], "estimate")

    def test_a_value_without_a_source_is_not_a_guess(self):
        doc = before_the_spec()
        doc["values"]["read_noise_e"] = {"value": 9.9, "unit": "e-"}
        instrument.refill_from_spec(doc)
        self.assertEqual(doc["values"]["read_noise_e"]["value"], 9.9)

    def andor(self, gain, sensor, width):
        doc = learn.new_camera_doc(key(ANDOR, gain, pixel_um=13.5))
        doc["camera"].update(sensor=sensor, width_px=width, height_px=width)
        self.put(doc)
        return doc

    def test_another_setting_of_the_andor_keeps_its_sensor(self):
        self.andor(1.0, "DZ936N-BV", 2048)
        doc = learn.new_camera_doc(key(ANDOR, 2.0, pixel_um=13.5))
        self.assertEqual(doc["camera"]["sensor"], "DZ936N-BV")
        self.assertEqual(report.camera_spec(doc)["spec_id"], "andor-ikon-l-936-bv")
        doc["camera"]["sensor"] = None                                      # one an earlier build made
        self.assertEqual(report.camera_spec(doc)["spec_id"], "andor-ikon-l-936-bv")

    def test_two_andors_are_not_mixed_up(self):
        self.andor(1.0, "DZ936N-BV", 2048)
        other = self.andor(3.0, None, 1024)
        self.assertIsNone(instrument.find_spec(ANDOR))                      # which one? the driver's name does not say
        self.assertIsNone(instrument.find_spec(ANDOR, other["camera"]))
        self.assertIsNotNone(instrument.find_spec(ANDOR, {"width_px": 2048}))
        self.assertEqual(instrument.saved_sensor(ANDOR, {"width_px": 1024}, 2)[0], "DZ936N-BV")

    def test_a_hand_made_spec_with_a_wrong_sensor_list(self):
        self.andor(1.0, "DZ936N-BV", 2048)
        import spec_editor
        for wrong in (5, "BV", [5]):
            doc = dict(spec_editor.new_spec("Mine"), matches_sensor=wrong)
            self.assertTrue(spec_editor.check_spec(doc))
            sp.write_json(os.path.join(sp.sub_dir("specs"), "mine.json"), doc)
            self.assertEqual(instrument.find_spec(ANDOR)["spec_id"], "andor-ikon-l-936-bv")

    def test_too_short_is_kept_with_the_night(self):
        rows = [{"value": 20.0, "sigma": 0.1, "unit": "mag", "key": "bands.zero_point_at_x", "channel": "V", "kind": "onsky",
                 "run_key": str(i), "started": f"2026-12-2{i}T01:00:00", "summary": json.dumps(s)}
                for i, s in enumerate(({"too_short": True, "worst": "⚠ gain assumed", "night": "2026-12-20"},
                                       {"worst": "too short to judge the sky", "night": "2026-12-21"},
                                       {"too_short": False, "worst": "", "night": "2026-12-22"}))]
        with mock.patch.object(history, "_setup_rows", return_value=rows):
            got = [p["too_short"] for p in history.series_points("system", "x", "bands.zero_point_at_x", "V")]
        self.assertEqual(got, [True, True, False])
        import onsky
        path = log(n=14, night="2026-11-28", seed=4)
        res = onsky.analyse(onsky.load_dataset(path))
        self.assertIs(res.too_short, True)
        self.assertIs(onsky.night_summary(res)["too_short"], True)


class TestWindows(TestPages):
    for _name in [n for n in dir(TestPages) if n.startswith("test_")]:
        locals()[_name] = None                                              # only its helpers are wanted here

    def test_spec_curves(self):
        import spec_editor
        app = self.open()
        app.page_index = 0
        app.spec_curves()
        dlg = app.spec_dialog
        app.spec_curves()
        self.assertIs(app.spec_dialog, dlg)                                 # the open one comes forward
        labels = list(dlg.pick.cget("values"))
        was = dlg.pick_var.get()
        dlg.save()
        self.assertIn("Nothing was changed", dlg.msg_var.get())
        dlg.model_var.set("Changed")
        app.testing = False
        try:
            with mock.patch.object(spec_editor.messagebox, "askyesno", return_value=False) as ask:
                dlg.pick_var.set(next(x for x in labels if x != was))
                dlg.choose()
                self.assertEqual((dlg.pick_var.get(), dlg.doc["model"]), (was, "Changed"))
                dlg.import_file("nowhere.json")
                self.assertEqual(ask.call_count, 2)
                self.assertEqual(dlg.doc["model"], "Changed")
        finally:
            app.testing = True
        dlg.edit_points()
        dlg.x_var.set("no number")
        dlg.add_point()
        self.assertEqual(str(dlg.editor.msg.cget("style")), str(dlg.msg.cget("style")))
        self.assertNotEqual(str(dlg.msg.cget("style")), "Card.TLabel")
        dlg.new("My camera")
        dlg.save()
        self.assertEqual(dlg.msg_var.get(), "✔ Saved.")
        dlg.save()
        self.assertIn("Nothing was changed", dlg.msg_var.get())
        dlg.destroy()

    def test_the_older_nights_fit_and_gray_out(self):
        for i in (4, 5, 6):
            log(night=f"2025-07-0{i}", seed=i, target="TOI-3462.01", written="2026-11-05T10:00:00-05:00")
        for i in range(8):                                                  # no filter, and enough nights for the scroll bar
            log(night=f"2025-05-1{i}", seed=i, band="CV", mono=True, target="TOI-3462.01", written="2026-11-05T10:00:00-05:00")
        log(night="2026-11-28", seed=7)
        app = self.open()
        page = app.add_page
        for wide in (1041, 1060, 1090, 1120, 1280, 1420, 1480, 1700):
            app.geometry(f"{wide}x800")
            app.show_page(1)
            app.update()
            page.show_older = True
            for g in page.groups:                                           # as if SHOBS-P had reduced them again
                for n in g.nights:
                    n.again = True
            page.fill()
            app.update()
            self.assertTrue(any(n.target == "TOI-3462.01" for g in page.groups for n in g.nights))
            self.assertLessEqual(page.list.body.winfo_reqwidth(), page.list.canvas.winfo_width(), wide)
        g = next(g for g in page.groups if g.older)
        self.assertIn(g.id, page.line_btns)
        page.busy = True
        page._buttons()
        self.assertEqual({str(b.cget("state")) for b in page.line_btns.values()}, {"disabled"})
        page.busy = False
        page._buttons()


del TestPages, TempData                                                     # theirs run in their own files

if __name__ == "__main__":
    unittest.main()
