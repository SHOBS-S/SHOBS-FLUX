"""SHOBS-FLUX 1.2.0 (SHOBS-DATA M6, John 3 Dec 2026): FLUX reads SHOBS-DATA, a convenience only.

- folder and file pickers that have nowhere better to start open in SHOBS-DATA's library;
- the Sky page's folder line adds SHOBS-DATA's quality-check verdict as a plain note (no ⚠ or ✖); FLUX's own
  photometric stretches still judge the night and no frame is left out because of it;
- with no SHOBS-DATA nothing shows and nothing changes (the stand-alone rule)."""
from __future__ import annotations

import json
import os
import sys
import types
import unittest
from unittest import mock

from tests.base import TempData

import shobs_data_link as link
import sky_page


def _result(night, verdict="marginal", summary="Cloud 19:23–19:48."):
    os.makedirs(os.path.join(night, "Lights"), exist_ok=True)
    with open(os.path.join(night, "night_quality.json"), "w", encoding="utf-8") as fh:
        json.dump({"format": "shobs-data-quality", "format_version": 1, "verdict": verdict,
                   "checked": "2026-12-03T21:20:00Z", "summary": summary,
                   "frames": [{"file": "a.fit", "cloud": True}], "checks": [], "notes": []}, fh)
    return os.path.join(night, "Lights")


class TestQualityWords(TempData):
    def test_link_version(self):
        import hashlib
        self.assertEqual(link.SHOBS_DATA_LINK_VERSION, "1.0.0")   # raise with a new copy from SHOBS-DATA
        here_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        here = open(os.path.join(here_dir, "shobs_data_link.py"), "rb").read()
        self.assertEqual(hashlib.sha256(here).hexdigest(), "54e2bfac86a6ec737ce2aaa244470e4f12bf5b66b175a317e0825f48f598ea8b")   # M6 review S11: the bytes, not just the version
        master = os.path.join(os.path.dirname(here_dir), "shobs-data", "shobs_data_link.py")
        if os.path.exists(master):
            self.assertEqual(here, open(master, "rb").read())

    def test_plain_note_never_an_icon(self):
        for verdict, word in (("ok", "worth reducing"), ("marginal", "marginal"), ("bad", "not worth reducing")):
            lights = _result(self.path(f"n_{verdict}"), verdict)
            words = sky_page.quality_words(link.find_quality(lights))
            self.assertIn(f"called this night {word}: Cloud 19:23–19:48.", words)
            self.assertIn("FLUX judges the night itself", words)
            for icon in ("⚠", "✖", "✔"):
                self.assertNotIn(icon, words)

    def test_none_and_problems(self):
        self.assertEqual(sky_page.quality_words(None), "")
        lights = _result(self.path("n"))
        with open(os.path.join(self.path("n"), "night_quality.json"), "w", encoding="utf-8") as fh:
            fh.write("{bad")
        self.assertIn("is not used (its results file can't be read)",
                      sky_page.quality_words(link.find_quality(lights)))


class TestSkyPageNote(TempData):
    def setUp(self):
        super().setUp()
        self.p_settings = mock.patch("sky_page.shobs_p_settings_path", return_value=self.path("none.json"))
        self.p_settings.start()
        import flux_app
        self.app = flux_app.App(testing=True)
        self.app.update()
        self.page = self.app.sky_page

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        self.app = None
        import gc
        gc.collect()
        self.p_settings.stop()
        super().tearDown()

    def _scan(self, folder):
        fake = types.SimpleNamespace(scan=lambda f: {"n_lights": 60, "osc": True, "band": None, "solved": True,
                                                       "night": "2026-12-02", "target": "S033"})
        with mock.patch.dict(sys.modules, {"sky_folder": fake}):
            self.app.show_page(2)
            self.page.source_var.set(sky_page.SOURCES[1][0])
            self.page.source_changed()
            self.page.set_folder(folder)
            self.assertTrue(self.app.jobs.wait(30))
        return self.page.scan_var.get()

    def test_folder_line_carries_the_verdict(self):
        line = self._scan(_result(self.path("W/Variables/S033/2Dec26")))
        self.assertIn("60 lights", line)
        self.assertIn("SHOBS-DATA's quality check (", line)
        self.assertIn("called this night marginal", line)

    def test_no_shobs_data_no_note(self):
        folder = self.path("plain")
        os.makedirs(folder)
        line = self._scan(folder)
        self.assertIn("60 lights", line)
        self.assertNotIn("SHOBS-DATA", line)

    def test_scan_failure_shows_no_note_and_no_error(self):
        """M6 review N8: a failed folder scan (the worker raised) leaves the line as before; the note never breaks it."""
        boom = types.SimpleNamespace(scan=mock.Mock(side_effect=RuntimeError("no frames")))
        folder = _result(self.path("W/Variables/S033/3Dec26"))
        with mock.patch.dict(sys.modules, {"sky_folder": boom}):
            self.app.show_page(2)
            self.page.source_var.set(sky_page.SOURCES[1][0])
            self.page.source_changed()
            self.page.set_folder(folder)
            self.assertTrue(self.app.jobs.wait(30))
        self.assertNotIn("SHOBS-DATA", self.page.scan_var.get())

    def test_quality_lookup_raising_never_breaks_the_scan(self):
        with mock.patch.object(sky_page.data_link, "find_quality", side_effect=RuntimeError("odd")):
            line = self._scan(_result(self.path("W/Variables/S033/4Dec26")))
        self.assertIn("60 lights", line)
        self.assertNotIn("SHOBS-DATA", line)

    def test_gone_folder_falls_through_to_the_library(self):
        lib = self.path("W2")
        os.makedirs(lib)
        os.makedirs(os.environ["SHOBS_DATA_HOME"], exist_ok=True)
        with open(os.path.join(os.environ["SHOBS_DATA_HOME"], "data_settings.json"), "w", encoding="utf-8") as fh:
            json.dump({"library": lib}, fh)
        link.forget_library()
        self.page.folder_var.set(self.path("gone"))
        self.app.prefs["last_folder"] = self.path("gone too")
        seen = {}
        with mock.patch.object(sky_page.filedialog, "askdirectory", lambda **k: seen.update(k) or ""):
            self.page.pick_folder()
        self.assertEqual(seen.get("initialdir"), os.path.normpath(lib))
        link.forget_library()

    def test_sky_picker_opens_in_the_library(self):
        link.forget_library()
        lib = self.path("W")
        os.makedirs(lib)
        os.makedirs(os.environ["SHOBS_DATA_HOME"], exist_ok=True)
        with open(os.path.join(os.environ["SHOBS_DATA_HOME"], "data_settings.json"), "w", encoding="utf-8") as fh:
            json.dump({"library": lib}, fh)
        self.page.folder_var.set("")
        self.app.prefs.pop("last_folder", None)
        seen = {}
        with mock.patch.object(sky_page.filedialog, "askdirectory", lambda **k: seen.update(k) or ""):
            self.page.pick_folder()
        self.assertEqual(seen.get("initialdir"), os.path.normpath(lib))
        cam = self.app.camera_page
        cam.folder_var.set("")
        cam.darks_var.set("")
        self.assertEqual(cam._start_dir(""), os.path.normpath(lib))
        link.forget_library()


if __name__ == "__main__":
    unittest.main()
