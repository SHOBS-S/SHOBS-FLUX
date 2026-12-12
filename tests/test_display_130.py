"""SHOBS-FLUX 1.3.0 (Fable FLUX-15, John 12 Dec 2026: "make it like the other apps"): the Dates and Temperatures
choices, as SHOBS-SCHED's. Display only: what FLUX saves stays ISO and °C."""
from __future__ import annotations

import json
import os
import unittest
from datetime import date

from tests.base import TempData

import display


class TestDisplay(unittest.TestCase):
    def tearDown(self):
        display.set_choice({})

    def test_defaults_are_dmy_and_celsius(self):
        display.set_choice({})
        self.assertEqual(display.day("2026-11-04"), "04 Nov 2026")
        self.assertEqual(display.temp(-10), "-10 °C")
        self.assertEqual(display.unit_label(), "°C")

    def test_same_styles_as_sched(self):
        self.assertEqual(display.DATE_STYLES, {"dmy": "Wed 04 Nov", "mdy": "Wed Nov 04", "iso": "Wed 2026-11-04"})
        for st, want in (("dmy", "Wed 04 Nov 2026"), ("mdy", "Wed Nov 04, 2026"), ("iso", "Wed 2026-11-04")):
            display.set_choice({"date_format": st})
            self.assertEqual(display.day(date(2026, 11, 4), weekday=True), want)

    def test_bad_values_fall_back(self):
        display.set_choice({"date_format": "%d/%m/%Y", "temp_unit": "K"})
        self.assertEqual(display.date_style(), "dmy")
        self.assertEqual(display.temp_unit(), "C")
        self.assertEqual(display.day("not a date"), "not a date")
        self.assertEqual(display.day(None), "")
        self.assertEqual(display.temp(None), "—")
        self.assertEqual(display.temp(float("nan")), "—")

    def test_temperature_and_difference(self):
        display.set_choice({"temp_unit": "F"})
        self.assertEqual(display.temp(-10), "14 °F")
        self.assertEqual(display.temp(0), "32 °F")
        self.assertEqual(display.tdiff(3), "5.4 °F")          # a difference: × 1.8, no + 32
        self.assertAlmostEqual(display.temp_value(-10), 14.0)

    def test_temps_in_knows_differences(self):
        display.set_choice({"temp_unit": "F"})
        t = display.temps_in
        self.assertEqual(t("changed by 3.1 °C during"), "changed by 5.6 °F during")
        self.assertEqual(t("shot at -10.4 °C, not its set -10 °C"), "shot at 13.3 °F, not its set 14 °F")
        self.assertEqual(t("doubles every 6.2 ± 0.4 °C."), "doubles every 11.2 ± 0.7 °F.")
        self.assertEqual(t("within 1 °C of it"), "within 1.8 °F of it")
        self.assertEqual(t("Dark current (−10 °C)"), "Dark current (14 °F)")
        display.set_choice({})
        self.assertEqual(t("changed by 3.1 °C"), "changed by 3.1 °C")

    def test_dates_in_leaves_paths_and_names(self):
        display.set_choice({"date_format": "mdy"})
        d = display.dates_in
        self.assertEqual(d("the night of 2026-10-21 was clear."), "the night of Oct 21, 2026 was clear.")
        self.assertEqual(d("nights 2026-10-21 – 2026-10-24."), "nights Oct 21, 2026 – Oct 24, 2026.")
        for keep in (r"W:\Darks\2026-10-21\a.fit", "log_2026-10-21.json", "x 2026-10-21.fits", "2026-10-21T19:30Z",
                     "/home/j/2026-10-21/"):
            self.assertEqual(d(keep), keep)
        display.set_choice({"date_format": "iso"})
        self.assertEqual(d("the night of 2026-10-21"), "the night of 2026-10-21")

    def test_axis_format(self):
        for st, short, long_ in (("dmy", "%d %b", "%b %Y"), ("mdy", "%b %d", "%b %Y"), ("iso", "%m-%d", "%Y-%m")):
            display.set_choice({"date_format": st})
            self.assertEqual(display.axis_format(10), short)
            self.assertEqual(display.axis_format(400), long_)

    def test_history_dates_read_back_in_every_style(self):
        import history_page
        for st in display.DATE_STYLES:
            display.set_choice({"date_format": st})
            self.assertEqual(history_page.parse_date(display.day(date(2026, 10, 30))), "2026-10-30")
            self.assertEqual(history_page.parse_date(display.day(date(2026, 10, 30), weekday=True)), "2026-10-30")

    def test_history_label_in_the_choice_key_unchanged(self):
        import history
        display.set_choice({"temp_unit": "F"})
        self.assertIn("(14 °F)", history.value_words("dark_current_e_per_px_s", "-10C"))
        display.set_choice({})
        self.assertIn("(-10 °C)", history.value_words("dark_current_e_per_px_s", "-10C"))


class TestCreditsChoice(TempData):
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
        self.app = None
        display.set_choice({})
        super().tearDown()

    def test_choice_saved_shown_and_every_page_redrawn(self):
        import settings
        page = self.app.credits_page
        self.assertEqual(page.date_var.get(), "dmy")
        self.assertEqual(page.temp_var.get(), "C")
        called = []
        for p in self.app.pages:
            if hasattr(p, "redisplay"):
                orig = p.redisplay
                p.redisplay = (lambda o=orig, p=p: (called.append(p), o()))
        page.date_var.set("mdy")
        page.temp_var.set("F")
        page.set_display()
        self.assertEqual(display.date_style(), "mdy")
        self.assertEqual(display.temp_unit(), "F")
        with open(settings.settings_path(), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual((saved["date_format"], saved["temp_unit"]), ("mdy", "F"))
        self.assertIn("Wed Nov 04, 2026", page.msg_var.get())
        self.assertIn("°F", page.msg_var.get())
        self.assertGreaterEqual(len(called), 4)           # check, camera, sky, profiles, history

    def test_choice_read_at_start(self):
        import flux_app
        import settings
        os.makedirs(os.path.dirname(settings.settings_path()), exist_ok=True)
        with open(settings.settings_path(), "w", encoding="utf-8") as fh:
            json.dump({"date_format": "iso", "temp_unit": "F"}, fh)
        self.app.destroy()
        self.app = flux_app.App(testing=True)
        self.app.update()
        self.assertEqual(display.date_style(), "iso")
        self.assertEqual(display.temp_unit(), "F")
        self.assertEqual(self.app.credits_page.temp_var.get(), "F")


    def test_dark_run_on_screen_switches_to_fahrenheit(self):
        import camera_page
        import darks
        import synth_dark
        lib = self.path("darks")
        synth_dark.make_darks(os.path.join(lib, "m10"))
        synth_dark.make_darks(os.path.join(lib, "m0"), temp=0.0, dark_e_s=0.2, seed=3)
        res = darks.run_darks(lib)
        cp = self.app.camera_page
        cp.measure_var.set(camera_page.MEASURES[1][0])
        cp.dres = res
        cp.show_all()
        self.assertIn("Dark current at -10 °C", cp.text.get("1.0", "end"))
        page = self.app.credits_page
        page.temp_var.set("F")
        page.set_display()
        text = cp.text.get("1.0", "end")
        self.assertIn("Dark current at 14 °F", text)
        self.assertIn("Dark current at 32 °F", text)
        self.assertIn("doubles every 9.0", text)                       # 5.0 °C as a difference, not 41 °F
        self.assertNotIn("°C", text)
        rows = {cp.val_tree.item(i)["text"]: cp.val_tree.item(i)["values"] for i in cp.val_tree.get_children()}
        self.assertIn("Sensor (°F)", rows)
        self.assertIn("Doubles every (°F)", rows)
        cp.show_pairs()
        self.assertEqual(cp.pair_tree.heading("temp")["text"], "°F")
        self.assertIn("32.0", [str(cp.pair_tree.item(i)["values"][5]) for i in cp.pair_tree.get_children()])

if __name__ == "__main__":
    unittest.main()
