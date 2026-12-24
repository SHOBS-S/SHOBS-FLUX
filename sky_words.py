"""Words and small facts about on-sky nights for the window (1.4.0; Add data they came from is gone: Add data reads
the nights now, and the Systems page shows them). SHOBS-P's telescope settings, a folder of lights in one line,
SHOBS-DATA's quality verdict as a plain note, and the 0.5.1 clean-up. No Tk."""
from __future__ import annotations

import json
import math
import os

import frames
import history
import onsky
import settings
import shobs_profile as sp
import shobs_data_link as data_link   # 1.2.0 (SHOBS-DATA M6): the library folder, a night's quality check

SOURCES = (("SHOBS-P's on-sky logs (every night)", "logs"), ("A folder of lights", "folder"))
SOURCE_WORDS = {k: w for w, k in SOURCES}
COLORS = (("Green (TG)", "TG"), ("Red (TR)", "TR"), ("Blue (TB)", "TB"))
COLOR_WORDS = {k: w for w, k in COLORS}
COLOR_HINT = "for one-shot-color cameras; a mono camera uses its FILTER"
FOCAL_TOL = 0.03                     # a log belongs to a setup when its focal length is within 3 % (plate solves)
GREY = "#8a969c"
OLD_RUN = "older run of this night (not counted)"
FRAMES_ARE = (("Photometry", "photometry"), ("Imaging (astrophotography)", "imaging"))
FRAMES_WORDS = {k: w for w, k in FRAMES_ARE}
FRAMES_HINT = ("Imaging = guided long exposures focused with care: their star size is kept as “Seeing, imaging "
               "focus”, apart from the photometry seeing. Zero point, extinction and sky count as usual.")
CLEANUP_PREF = "cleanup_051_unsaved_folder_runs"     # the one-time clean-up of 0.5.1 has been done
SCRATCH_PREF = "sky_scratch_logs"                    # folder-run logs never saved: not read again


TEL_FIELDS = ("name", "aperture_mm", "elevation_m", "lat", "lon")
# the nights table: (heading, width at 100 %, what the column means: the heading's hover note)
NIGHT_HEADS = (("Night", 86, "The night's date (the evening's date); “imaging” for astrophotography frames."),
               ("Target", 150, "The field's target as the log names it."),
               ("Band", 44, "TG / TR / TB: the green, red or blue pixels of a color camera; a mono camera's filter."),
               ("Frames", 54, "Frames used from this night's log."),
               ("From", 64, "Who measured the night: SHOBS-P (its on-sky log) or FLUX (a folder of lights)."),
               ("Zero point", 76, "Magnitude that gives 1 e⁻/s at airmass 1."),
               ("k", 130, "Extinction (mag per airmass): this night's own, or where it came from."),
               ("Photometric", 100, "✔ = the zero point held steady in 10-minute bins all run; 2.9/4.9 h = the clear "
                                   "stretches' share of the run; marginal = it drifted; — = no clear stretch."),
               ("Seeing ″", 150, "Star size (FWHM) in arcseconds; defocused and imaging runs are marked."),
               ("Sky mag/″²", 80, "Sky brightness in magnitudes per square arcsecond (bigger = darker)."),
               ("C_Y", 46, "Young's scintillation coefficient (Osborn et al. 2015)."),
               ("Between frames s", 108, "Seconds lost between frames (download, save and any delay you set)."),
               ("Status", 420, "What the night was used for, or its worst finding (hover over a cut-off cell to read "
                                   "it whole)."))


def why_words(exc) -> str:
    """Why a run failed, in plain words (its class name only for an error nobody foresaw)."""
    known = [onsky.OnSkyError, frames.FrameError, sp.ProfileError]
    import sys
    sf = sys.modules.get("sky_folder")
    if sf is not None:
        known.append(sf.SkyFolderError)
    return str(exc).rstrip(".") if isinstance(exc, tuple(known)) else f"{type(exc).__name__}: {exc}"


def same_focal(a, b) -> bool:
    """Two focal lengths are one setup within 3 % (both unknown counts as the same)."""
    a, b = sp._finite(a), sp._finite(b)
    if not a or not b:
        return not a and not b
    return abs(a - b) <= FOCAL_TOL * max(a, b)


def tel_entry(entries, cam, focal) -> dict | None:
    """The Telescope boxes saved for one setup (camera id + focal length within 3 %), or None."""
    for e in entries or []:
        if isinstance(e, dict) and e.get("camera_id") == cam and same_focal(e.get("focal"), focal):
            return e
    return None


def shobs_p_settings_path() -> str:
    """SHOBS-P's own settings file (read only: the telescope name, aperture and elevation typed there)."""
    return os.path.join(os.path.expanduser("~"), ".shobs_p_settings.json")


def shobs_p_telescope() -> dict:
    """{"name", "aperture_mm", "elevation_m", "lat", "lon"} from SHOBS-P's settings ({} when the file is missing or
    damaged)."""
    try:
        with open(shobs_p_settings_path(), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    if not isinstance(got, dict):
        return {}
    out = {}
    name = got.get("telescope_name")
    if isinstance(name, str) and name.strip():
        out["name"] = name.strip()
    # SHOBS-P keeps the site as site_lat / site_lon / site_elevation (text); older names as a fallback
    for keys, mine in ((("aperture_mm",), "aperture_mm"), (("site_elevation", "elevation"), "elevation_m"),
                       (("site_lat", "lat"), "lat"), (("site_lon", "lon"), "lon")):
        for key in keys:
            v = sp._finite(str(got.get(key)).strip().replace(",", "") if got.get(key) is not None else None)
            if v is not None:
                out[mine] = v
                break
    return out


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# ---- the logs, grouped by setup --------------------------------------------------------------------------------------

def folder_log_path(doc: dict) -> str:
    """Where a folder run's on-sky log goes when it is saved (the name sky_folder.save_log gives it)."""
    return os.path.join(sp.onsky_dir(make=False), f"{doc['night']}__{sp.slug(doc['target'])}__{doc['run_id']}.json")


def cleanup_unsaved_folder_runs(prefs: dict) -> list:
    """Once, on the first start of 0.5.1: FLUX 0.5.0 put every folder-of-lights Run into the run history at once,
    saved or not. Those never saved are marked removed (nothing is deleted; the Trends tab can put one back), and
    their on-sky logs are no longer read as nights. The marker in the settings makes it run once; flux.log says
    what it did. Returns the runs marked."""
    if prefs.get(CLEANUP_PREF):
        return []
    try:
        got, wanted = history.remove_unsaved_folder_runs()
    except Exception as exc:                              # never stops FLUX from opening; tried again next start
        settings.log(f"0.5.1 clean-up of unsaved folder runs failed: {exc!r}")
        return []
    skip = [str(n) for n in (prefs.get(SCRATCH_PREF) or [])]
    for r in got:
        if r["log"] and r["log"] not in skip:
            skip.append(r["log"])
    prefs[SCRATCH_PREF] = skip
    if len(got) == wanted:                                # all marked: done for good; else tried again next start
        prefs[CLEANUP_PREF] = sp.now_iso()
    else:
        settings.log(f"0.5.1 clean-up: only {len(got)} of {wanted} unsaved folder runs could be marked; "
                     "trying again next start")
    settings.save(prefs)
    if got:
        settings.log("0.5.1 clean-up: " + _plural(len(got), "folder-of-lights run") + " never saved taken off the "
                     "Trends tab (nothing deleted): " + ", ".join(f"run {r['id']} ({r['night']}, {r['log']})"
                                                                     for r in got))
    else:
        settings.log("0.5.1 clean-up: no unsaved folder-of-lights runs in the history")
    return got


# ---- words and numbers for the page ----------------------------------------------------------------------------------

def phot_words(r) -> str:
    """The Photometric column (1.1.0): ✔ for a night clear all through, the clear share in hours ('✔ 2.9/4.9 h')
    when only stretches of it were, 'marginal' when they drifted, — when none was clear."""
    if not r.photometric:
        return "—"
    if r.marginal:
        return "marginal"
    run, ph = getattr(r, "run_hours", float("nan")), getattr(r, "phot_hours", float("nan"))
    if math.isfinite(run) and math.isfinite(ph) and ph < 0.95 * run:
        return f"✔ {ph:.1f}/{run:.1f} h"
    return "✔"


# 1.3.0 (Fable FLUX-11): the run-history summary of a sky run lives in onsky.py (no Tk), so history.py
# never imports this page; the old names stay here for the page and the tests
onsky_nights = onsky.onsky_nights
sky_summary = onsky.sky_summary
sky_status = onsky.sky_status
sky_values = onsky.sky_values
night_status = onsky.night_status


QUALITY_PLAIN = {"ok": "worth reducing", "marginal": "marginal", "bad": "not worth reducing"}


def quality_words(q) -> str:
    """1.2.0 (SHOBS-DATA M6, John 3 Dec 2026): SHOBS-DATA's verdict on these lights as a plain note (no ⚠ or ✖: FLUX's
    own photometric stretches judge the night; DATA's verdict is shown, never acted on). "" when there is none."""
    if not q:
        return ""
    if q.get("problem"):
        return f"SHOBS-DATA's quality check of these lights is not used ({q['problem']})."
    when = f" ({q['checked']})" if q.get("checked") else ""
    summary = data_link.summary_words(q)   # without a last sentence that only repeats the verdict
    return (f"SHOBS-DATA's quality check{when} called this night {QUALITY_PLAIN.get(q.get('verdict'), 'checked')}"
            + (f": {summary}" if summary else ".") + " FLUX judges the night itself, by its photometric stretches.")


def scan_line(info) -> str:
    """One short line about a folder of lights from sky_folder.scan (a sentence, or the facts it found)."""
    if info is None:
        return ""
    if isinstance(info, str):
        return info
    for attr in ("line", "text", "summary_line"):
        v = getattr(info, attr, None)
        if isinstance(v, str) and v:
            return v
    get = info.get if isinstance(info, dict) else (lambda k, d=None: getattr(info, k, d))
    bits = []
    n = get("n_lights")
    if n is not None:
        bits.append(_plural(int(n), "light"))
    osc = get("osc")
    if osc is not None:
        bits.append("one-shot color" if osc else "mono")
    band = get("band") or get("filter")
    if band:
        bits.append(f"band {band}")
    bits.append(solution_words(get))
    for k in ("night", "target"):
        if get(k):
            bits.append(str(get(k)))
    return ", ".join(b for b in bits if b)


def solution_words(get) -> str:
    """'plate-solved (TAN-SIP)', '11 of 12 plate-solved (TAN-SIP)', 'no plate solution', or '' when the scan does not
    say. A folder counts as solved when ANY light carries a solution (the run uses them; ASIAIR often leaves the
    last light of a sequence unsolved), not only when every one does."""
    n_wcs, n, solved = get("n_wcs"), get("n_lights"), get("solved")
    proj = get("projection") or ""
    tail = f" ({proj})" if proj else ""
    if isinstance(n_wcs, (int, float)) and not isinstance(n_wcs, bool):
        if n_wcs <= 0:
            return "no plate solution"
        if isinstance(n, (int, float)) and 0 < n_wcs < n:
            return f"{int(n_wcs)} of {int(n)} plate-solved{tail}"
        return f"plate-solved{tail}"
    if solved is None:
        return f"plate-solved{tail}" if proj else ""
    return f"plate-solved{tail}" if solved or proj else "no plate solution"
