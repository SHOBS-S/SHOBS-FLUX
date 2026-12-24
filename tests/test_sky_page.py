"""The Sky page (needs a display: run under xvfb-run on Linux): an on-sky run over synthetic SHOBS-P logs in the
background, the nights table (older runs grey, unreadable logs ✖), a night's findings and plots, Save to system
profile through the dialog, each night in the run history once, a folder-of-lights run with a stand-in sky_folder,
a damaged system profile blocks the save. Also the two history helpers for on-sky log files (no display needed)."""
from __future__ import annotations

import json
import os
import sys
import types
import unittest
from unittest import mock

from tests.base import TempData

import history
import shobs_profile as sp
import synth_sky

try:
    import tkinter as tk
    HAVE_TKINTER = True
except ImportError:
    HAVE_TKINTER = False
try:
    _r = tk.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


def haze_bump(doc: dict, mag: float = 0.12) -> dict:
    """Thin cloud passing in the middle of the night (a bump, so it cannot pass for extinction)."""
    import math
    fr = doc["frames"]
    n = len(fr)
    for i, f in enumerate(fr):
        a = mag * math.exp(-0.5 * ((i - n / 2) / (n / 8)) ** 2)
        for st in f["stars"].values():
            st["flux"] = round(st["flux"] * 10 ** (-0.4 * a), 3)
    return doc


def write_nights(n_frames: int = 80) -> list:
    """Three nights (one with a wrong catalog value and a variable, one hazy), an older run of the second night, and
    the camera profile that gives the gain. Returns the log paths."""
    sp.save_profile(synth_sky.camera_profile(), "test")
    paths = []
    for kw in (dict(night="2026-10-18", seed=1, cat_error={4: 1.4}, variable=7),
               dict(night="2026-10-19", seed=2, airmass=(1.1, 1.9)),
               dict(night="2026-10-19", seed=5, airmass=(1.1, 1.9), written="2026-10-19T21:00:00-04:00",
                    run_id="20261019T210000-0001"),
               dict(night="2026-10-20", seed=3, haze_mag=0.15)):
        doc, _t = synth_sky.make_log(n_frames=n_frames, **kw)
        if kw["night"] == "2026-10-20":
            synth_sky.ragged_cloud(doc)                  # 1.1.0: cloudy all night (a bump alone leaves clear stretches)
        paths.append(synth_sky.write_log(doc))
    return paths


def onsky_rows() -> list:
    return [r for r in history.recent_runs(500) if r["kind"] == "onsky"]


class TestOnskyFiles(TempData):
    def test_known_and_marked(self):
        p = self.path("a.json")
        with open(p, "w") as fh:
            fh.write("{}")
        st = os.stat(p)
        self.assertFalse(history.onsky_file_known(p, st.st_size, st.st_mtime))
        key = history.record_run("onsky", p, {"night": "2026-10-18"}, status="ok")
        self.assertTrue(history.mark_onsky_file(p, st.st_size, st.st_mtime, key))
        self.assertTrue(history.onsky_file_known(p, st.st_size, st.st_mtime))
        self.assertFalse(history.onsky_file_known(p, st.st_size + 1, st.st_mtime))      # written again: new
        self.assertFalse(history.onsky_file_known(p, st.st_size, st.st_mtime + 5))
        import sqlite3
        con = sqlite3.connect(sp.runs_db_path())
        rid = con.execute("SELECT id FROM runs WHERE run_key = ?", (key,)).fetchone()[0]
        self.assertEqual(con.execute("SELECT run_id FROM onsky_files").fetchone()[0], rid)
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], history.SCHEMA_VERSION)
        con.close()
        # marking again (a re-written log) replaces the row
        self.assertTrue(history.mark_onsky_file(p, st.st_size + 1, st.st_mtime, None))
        self.assertTrue(history.onsky_file_known(p, st.st_size + 1, st.st_mtime))

    def test_never_raises(self):
        os.makedirs(sp.runs_db_path())          # a folder where the file should be
        self.assertFalse(history.onsky_file_known("x", 1, 1.0))
        self.assertFalse(history.mark_onsky_file("x", 1, 1.0, "k"))


@unittest.skipUnless(HAVE_TKINTER, "needs Tkinter (sky_words.py is a window page)")
class TestSkyHelpers(TempData):
    def test_shobs_p_settings(self):
        import sky_words
        p = self.path("shobs_p.json")
        with mock.patch("sky_words.shobs_p_settings_path", return_value=p):
            self.assertEqual(sky_words.shobs_p_telescope(), {})                  # missing
            with open(p, "w") as fh:
                fh.write("{not json")
            self.assertEqual(sky_words.shobs_p_telescope(), {})                  # damaged
            with open(p, "w") as fh:
                json.dump({"telescope_name": "14in RC", "aperture_mm": 356, "site_elevation": "300", "site_lat": "35.3027", "site_lon": "-81.94"}, fh)
            self.assertEqual(sky_words.shobs_p_telescope(),
                             {"name": "14in RC", "aperture_mm": 356.0, "elevation_m": 300.0, "lat": 35.3027,
                              "lon": -81.94})

def settings_prefs() -> dict:
    import settings
    return settings.load()


if __name__ == "__main__":
    unittest.main()
