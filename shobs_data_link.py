"""SHOBS-DATA link, format v1: what the other SHOBS apps may read from SHOBS-DATA (read only, never written).

ONE FILE, COPIED BYTE FOR BYTE. Maintained centrally for all SHOBS apps: SHOBS-DATA, SHOBS-P, SHOBS-FLUX and
SHOBS-SCHED carry an identical copy, and an app's copy is never edited (the next build replaces it). A change to its
code raises SHOBS_DATA_LINK_VERSION; each app's tests check the version it was built against; SHOBS-DATA's own tests
check this file against its settings and quality-check code, so the two cannot drift. Standard library only (each
app ships as a plain zip).

Three things are read, all a convenience only (the stand-alone rule: every app works fully without SHOBS-DATA):
  library()          the library folder the user chose in SHOBS-DATA (data_settings.json in the SHOBS data folder),
                     so folder pickers open there. "" when SHOBS-DATA is not installed, not set up, or the folder is
                     not there (a drive not plugged in).
  find_quality(dir)  SHOBS-DATA's quality-check result for the night whose lights are in dir: night_quality.json in
                     the night folder (a library night: <night>/Lights), or for a folder outside the library the copy
                     in <data folder>/data_quality/. None when there is none. A file that can't be used comes back
                     as {"problem": "..."} (shown, never acted on).
  night_lights(names, night)  1.1.0: the lights folder of one target's night in the library
                     (<library>/<Exoplanet|Variables|Discovery>/<target>/<night>/Lights), found by the target's
                     name (or any alias) and the night's date, whatever style the night folder is named in
                     (night_from_folder). "" when there is no library or no such folder. SHOBS-SCHED uses it to
                     pre-fill a block's Lights folder when it is marked Done or Partial. An LCO run of the same night
                     (<target>/LCO/<telescope>/<night>) is never the answer: it is not the user's own telescope.

A reader never moves, removes or changes a frame because of a quality result: the user is asked (SHOBS-P), or the
verdict is shown as a note (SHOBS-FLUX)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import date, datetime, timezone

SHOBS_DATA_LINK_VERSION = "1.3.0"

SETTINGS_NAME = "data_settings.json"
RESULT_NAME = "night_quality.json"
OUTSIDE_FOLDER = "data_quality"
FORMAT = "shobs-data-quality"
FORMAT_VERSION = 1
# 1.2.0 (Fable review S-11 / X-18): one set of plain words for the verdict in every app; clouds are not a fault, so no
# ✔/⚠/✖ (SHOBS-P and SHOBS-FLUX already show it as a plain note). The stored keys "ok"/"marginal"/"bad" are unchanged.
VERDICT_WORDS = {"ok": "Worth reducing", "marginal": "Marginal", "bad": "Not worth reducing"}
# A night's lights folder, named as SHOBS-DATA's catalogue knows it (catalogue._LIGHT_DIR_RX): Lights, Light, Science,
# 'Lights post-flip'… A result is looked for in the night folder above such a folder, up to two levels inside it.
LIGHT_DIR_RX = re.compile(r"^(lights?|science)(?![a-z0-9_])", re.I)
FITS_EXT = (".fit", ".fits", ".fts", ".fits.fz", ".fit.fz", ".fts.fz")   # 1.3.0: Las Cumbres Observatory's fpacked frames
RAW_DIR = "raw"                 # 1.3.0: the lights folder of an LCO run filed by hand (LCO/Texas sq31/<run>/raw)
LIBRARY_TTL_S = 30.0            # library() is asked on the UI thread: answered from memory for this long
NEWER = "its results file was written by a newer SHOBS-DATA"
FOREIGN = "its results file is not one SHOBS-DATA wrote"
UNREADABLE = "its results file can't be read"
NO_VERDICT = "its results file has no verdict"
OTHER_FRAMES = "none of these frames is one it looked at"


def data_home() -> str:
    """The SHOBS data folder (~/.shobs, or $SHOBS_DATA_HOME for tests). Never created here."""
    return os.environ.get("SHOBS_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".shobs")


_LIB = {"at": None, "home": None, "value": ""}


def library() -> str:
    """SHOBS-DATA's library folder, or "" (no SHOBS-DATA, not set, a damaged settings file, or not there now).
    Answered from memory for LIBRARY_TTL_S seconds: pickers call it on the UI thread, and a library on a network drive
    that is asleep can take a long time to answer (only the first ask in a while waits for it)."""
    now = time.monotonic()
    home = data_home()
    if _LIB["at"] is not None and _LIB["home"] == home and now - _LIB["at"] < LIBRARY_TTL_S:
        return _LIB["value"]
    value = _library_now()
    _LIB.update(at=time.monotonic(), home=home, value=value)
    return value


def forget_library() -> None:
    """Ask the disk again next time (tests; a changed setting)."""
    _LIB["at"] = None


def _library_now() -> str:
    try:
        with open(os.path.join(data_home(), SETTINGS_NAME), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return ""
    lib = got.get("library") if isinstance(got, dict) else None
    if not isinstance(lib, str) or not lib.strip():
        return ""
    lib = os.path.normpath(lib.strip())
    if re.fullmatch(r"[A-Za-z]:", lib):   # a bare drive ("W:") means the drive's root, not its current folder
        lib += "\\"
    try:
        return lib if os.path.isdir(lib) else ""
    except (OSError, ValueError):
        return ""


def start_folder(current: str = "") -> str:
    """Where a folder or file picker should open: the folder already in the box (or the file's folder) when it is
    there, else SHOBS-DATA's library, else "" (the picker's own default)."""
    cur = (current or "").strip()
    if cur:
        try:
            if os.path.isdir(cur):
                return cur
            parent = os.path.dirname(cur)
            if parent and os.path.isdir(parent):
                return parent
        except (OSError, ValueError):
            pass
    return library()


def outside_store(folder: str) -> str:
    """Where SHOBS-DATA keeps the result for a folder outside its library (the same name SHOBS-DATA gives it)."""
    h = hashlib.sha1(os.path.normcase(os.path.abspath(folder)).encode("utf-8")).hexdigest()[:16]
    return os.path.join(data_home(), OUTSIDE_FOLDER, f"{h}.json")


def _candidates(lights_dir: str) -> list:
    """The folders a quality result may be filed under, nearest first: the night folder above a lights folder (the
    folder itself, or one or two levels inside it), then the folder itself (an outside folder checked as it is)."""
    d = os.path.normpath(os.path.abspath(lights_dir))
    out = []
    cur = d
    for _ in range(3):
        parent = os.path.dirname(cur)
        if not parent or parent == cur:
            break
        if LIGHT_DIR_RX.match(os.path.basename(cur)) or os.path.basename(cur).lower() == RAW_DIR:
            out.append(parent)
            break
        cur = parent
    out.append(d)
    return out


def _checked_local(stamp) -> str:
    """'3 Dec 16:20' (local time) from the result's UTC stamp, or ""."""
    try:
        t = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""
    return f"{t.day} {t.strftime('%b')} {t.strftime('%H:%M')}"


def _read(path: str, folder: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {"problem": UNREADABLE, "path": path, "folder": folder}
    if not isinstance(got, dict) or got.get("format") != FORMAT:
        return {"problem": FOREIGN, "path": path, "folder": folder}
    v = got.get("format_version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        return {"problem": FOREIGN, "path": path, "folder": folder}
    if v > FORMAT_VERSION:
        return {"problem": NEWER, "path": path, "folder": folder}
    verdict = got.get("verdict")
    frames = got.get("frames", [])
    if not isinstance(verdict, str) or verdict not in VERDICT_WORDS:
        return {"problem": NO_VERDICT, "path": path, "folder": folder}
    if not isinstance(frames, list) or not all(isinstance(f, dict) for f in frames):
        return {"problem": UNREADABLE, "path": path, "folder": folder}
    cloud, names = [], []
    for f in frames:
        key = _frame_key(f)
        if key is None:
            continue
        names.append(key)
        if f.get("cloud") is True:
            cloud.append(key)
    summary = got.get("summary")
    return {"problem": None, "path": path, "folder": folder, "verdict": verdict,
            "verdict_words": VERDICT_WORDS[verdict], "summary": summary if isinstance(summary, str) else "",
            "checked": _checked_local(got.get("checked")), "written_by": str(got.get("written_by") or ""),
            "target": str(got.get("target") or ""), "frames": names, "cloud": cloud,
            "checked_utc": str(got.get("checked") or "")}


def _frame_key(f: dict):
    """(folder inside the result's folder or None, file name lower-cased, size or None) of a frame in the file."""
    name = f.get("file")
    if not isinstance(name, str) or not name:
        return None
    d = f.get("dir")
    d = os.path.normcase(os.path.normpath(d)) if isinstance(d, str) else None
    if d == os.curdir:
        d = ""
    size = f.get("size")
    size = size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else None
    return (d, os.path.normcase(name), size)


def _key_matches(key, path: str, folder: str) -> bool:
    d, name, size = key
    if os.path.normcase(os.path.basename(path)) != name or not _under(path, folder):
        return False
    if d is not None:
        rel = os.path.relpath(os.path.dirname(os.path.abspath(path)), os.path.abspath(folder))
        rel = "" if rel == os.curdir else os.path.normcase(os.path.normpath(rel))
        if rel != d:
            return False
    if size is not None:
        try:
            if os.path.getsize(path) != size:
                return False
        except OSError:
            return False
    return True


def _known(keys, paths: list, folder: str, first: bool = False) -> list:
    """The paths the check looked at (folder, name and size match). first=True: stop at the first one (a yes/no)."""
    by_name: dict = {}
    for k in keys:
        by_name.setdefault(k[1], []).append(k)
    out = []
    for p in paths:
        if any(_key_matches(k, p, folder) for k in by_name.get(os.path.normcase(os.path.basename(p)), ())):
            out.append(p)
            if first:
                break
    return out


def _fits_in(folder: str) -> list:
    try:
        # not dot files, and not masters (a master beside the lights is not a frame the check could have seen)
        return [os.path.join(folder, n) for n in os.listdir(folder)
                if not n.startswith(".") and not n.lower().startswith("master") and n.lower().endswith(FITS_EXT)
                and os.path.isfile(os.path.join(folder, n))]
    except OSError:
        return []


def find_quality(lights_dir: str):
    """SHOBS-DATA's quality result for the night whose lights are in lights_dir: a dict (see _read), or None."""
    if not lights_dir or not str(lights_dir).strip():
        return None
    lights_dir = str(lights_dir).strip()
    other = None
    try:
        here = None
        for folder in _candidates(lights_dir):
            for p in (os.path.join(folder, RESULT_NAME), outside_store(folder)):
                if os.path.isfile(p):
                    q = _read(p, folder)
                    if not q.get("problem"):
                        here = _fits_in(lights_dir) if here is None else here
                        # a folder used again for another night keeps the old result: not these frames, not used
                        # (a nearer result that isn't for these frames lets a farther one be tried)
                        if here and not _known(q["frames"], here, folder, first=True):
                            other = other or {"problem": OTHER_FRAMES, "path": p, "folder": folder}
                            continue
                    return q
    except Exception:   # never raises (a damaged file, an odd path, a drive that went away)
        return None
    return other


def _under(path: str, folder: str) -> bool:
    a = os.path.normcase(os.path.abspath(path))
    b = os.path.normcase(os.path.abspath(folder)).rstrip("\\/") + os.sep
    return a.startswith(b)


def cloud_frames(quality, paths: list) -> list:
    """The frames among paths (in their order) that the quality result marks cloud-hit: same file name, inside the
    folder the result belongs to."""
    if not quality or quality.get("problem"):
        return []
    return _known(quality.get("cloud") or [], paths, quality.get("folder") or "")


def unchecked_frames(quality, paths: list) -> list:
    """The frames among paths that the quality result does not know (added to the night after it was checked)."""
    if not quality or quality.get("problem"):
        return []
    known = set(_known(quality.get("frames") or [], paths, quality.get("folder") or ""))
    return [p for p in paths if p not in known]


_VERDICT_SENTENCES = {"worth reducing.", "not worth reducing.", "don't bother."}


def summary_words(quality) -> str:
    """The result's summary without a last sentence that only repeats the verdict ("Clear all run. Worth reducing."
    shown after "✔ Worth reducing" reads twice)."""
    text = str((quality or {}).get("summary") or "").strip()
    parts = re.split(r"(?<=[.!?])\s+", text)
    while len(parts) > 1 and parts[-1].strip().lower() in _VERDICT_SENTENCES:
        parts.pop()
    return " ".join(parts).strip()


# ---- 1.1.0: a target's night folder in the library ----------------------------------------------------------------

WORK_DIRS = ("Exoplanet", "Variables", "Discovery")      # SHOBS-DATA's work folders (ingest.WORK_DIRS)
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# "15Nov26 MOBS (Joanna)", "4Dec26_MOBS", "4Dec26MOBS": someone else's (MicroObservatory) frames. 1.2.1 (Fable
# S151-4, K105-3): not \b, which sees no boundary between "_" or a digit and "m", so "4Dec26_MOBS" would pass for the
# user's own night; only letters around it make it part of another word ("gizmobs").
MOBS_RX = re.compile(r"(?<![a-z])mobs(?![a-z])", re.I)


# A transient's designation: survey prefix, then a year; the letters after it are the name, not a planet letter.
# 1.2.0: SN 2024b, AT 2024abc (four-digit year). 1.2.1 (Fable S151-6, K105-1/2/4/5/6): any of SN, AT, ASAS-SN
# (ASASSN, ASAS SN, ASAS_SN), ZTF, ATLAS, PSN, TCP and Pan-STARRS (PS, PS1) with a two- to four-digit year ("SN 24b"
# keeps its letter too); a Gaia alert (Gaia24b: two digits, letters attached, so planets "Gaia-1 b", "Gaia-10 b" still
# lose theirs); a nova (Nova Sct 2024b, nova_sct_2024b, Nova2024b); an M31 nova (M31N 2008-12b).
_TRANSIENT_RX = re.compile(r"^\s*(?:(?:sn|at|asas[\s_-]?sn|ztf|atlas|psn|tcp|ps1?)[\s_-]*\d{2,4}"
                           r"|gaia\s?\d{2}[a-z]|nova(?![a-z])[^0-9]*\d{2,4}|m31n[\s_-]*\d{4})", re.I)
_CANDIDATE_RX = re.compile(r"^\s*(?:c?toi|koi)[\s_-]*\d+(\.\d{1,2})(?:[\s_-]*[b-h])?$", re.I)  # TOI-3462.01 (b)
_PAIR_RX = re.compile(r"\s*\((?:AB|BC|AC|ABC)\)")    # "Kepler-16 (AB) b": a pair of stars, not part of the name;
                                                       # one star, "Alpha Cen (A)", is kept (K105-9)


def norm_name(name: str) -> str:
    """For matching target names (SHOBS-DATA's ingest uses this one): lower case, letters and digits only, and a planet
    letter b-h at the end dropped when it is one ("HD 219134 b", "HD219134" -> "hd219134"; "TOI-2046 b", "TOI-2046b"
    -> "toi2046"; "55 Cnc e" -> "55cnc"). 1.2.0 (Fable review X-12): a letter standing alone after a space, hyphen or
    underscore is a planet letter after a name too when written in lower case ("55 Cnc e"; "Alpha Cen B" keeps its B);
    after a number it is one only when the name is not a transient's designation ("SN 2024b" and "SN 2024c" stay
    apart). 1.2.1: trailing punctuation no longer hides the letter ("WASP-12 b." -> "wasp12"); the transient guard
    knows more surveys (_TRANSIENT_RX); a TOI/KOI candidate number is a planet's too ("TOI-3462.01" -> "toi3462");
    a bracketed star pair is left out ("Kepler-16 (AB) b", "Kepler-16 (AB)" -> "kepler16"). A letter in brackets or
    after other punctuation is a planet's only in lower case ("HD 219134 (b)", "55 Cnc (e)"; "M31 (B)" keeps its B)."""
    raw = _PAIR_RX.sub("", str(name or "")).strip()      # 1.2.1 (K105-7)
    n = re.sub(r"[^a-z0-9]", "", raw.lower())
    if len(n) < 2:
        return n
    raw = re.sub(r"[^A-Za-z0-9]+$", "", raw)     # 1.2.1 (Fable S151-5): "HD 219134 b.", "WASP-12 b*", "HD 219134 (b)"
    m = _CANDIDATE_RX.match(raw)
    if m:
        return re.sub(r"[^a-z0-9]", "", raw[:m.start(1)].lower())     # "TOI-3462.01" -> "toi3462" (K105-6)
    after_number = (re.search(r"\d[\s_-]*[b-h]$", raw, re.I)            # "HD 219134 b", "TOI-2046b" (as 1.0.0-1.2.0)
                    or (re.search(r"\d[^A-Za-z0-9]+[b-h]$", raw) and raw[-1].islower()))  # "HD 219134 (b)", not "M31 (B)"
    if after_number and not _TRANSIENT_RX.match(raw):
        return n[:-1]
    if re.search(r"[a-z)][^A-Za-z0-9]+[b-h]$", raw, re.I) and raw[-1].islower():  # "16 Cyg (B) b", "55 Cnc (e)"
        return n[:-1]           # alone after a name, lower case as planets are written: "55 Cnc e" (not "Alpha Cen B")
    return n


_YEAR_RX = r"(\d{4}|\d{2})(?!\d)"


def night_from_folder(name: str):
    """The night (a date: the local date the night starts on) a night folder is named for, in any of SHOBS-DATA's
    styles (29Nov26, 29-30Nov26, "17-18Oct 26", 30Nov-1Dec26, 2026-11-29, "15Nov26 MOBS (Joanna)"); None if none.
    1.2.0 (Fable review DATA-10, X-12): folders named by hand are read too: a four-digit year ("29Nov2026",
    "29 Nov 2026"), yyyymmdd ("20261129") and words after an underscore ("29Nov26_run2")."""
    s = str(name or "")
    m = re.match(r"^\s*(\d{4})-(\d{2})-(\d{2})(?!\d)", s) or re.match(r"^\s*(\d{4})(\d{2})(\d{2})(?!\d)", s)
    if m:
        try:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
        return d if 1990 <= d.year <= 2099 else None
    m = re.match(r"^\s*(\d{1,2})(?:\s*-\s*\d{1,2})?\s*([A-Za-z]{3})(?:\s*-\s*\d{1,2}\s*[A-Za-z]{3})?\s*" + _YEAR_RX, s)
    if not m:
        return None
    try:
        year = int(m[3]) if len(m[3]) == 4 else 2000 + int(m[3])
        return date(year, [x.lower() for x in MON].index(m[2].lower()) + 1, int(m[1]))
    except ValueError:
        return None


def _dirs(folder: str) -> list:
    try:
        return sorted(n for n in os.listdir(folder)
                      if not n.startswith((".", "_")) and os.path.isdir(os.path.join(folder, n)))
    except OSError:
        return []


def night_lights(names, night, library_dir: str | None = None) -> str:
    """The lights folder of a target's night in SHOBS-DATA's library, or "". names: the target's name and any
    aliases (matched as norm_name does, so "HD 219134 b" finds the folder "HD 219134"); night: a date (or ISO
    text) = the local date the night starts on. Your own night folder is preferred to a MicroObservatory one of the
    same night ("4Dec26" before "4Dec26 MOBS"). Inside the night folder the first folder named like Lights
    (LIGHT_DIR_RX) is the answer; a night folder with FITS files loose in it is its own lights folder. Read only;
    never raises."""
    try:
        if isinstance(night, str):
            night = date.fromisoformat(night.strip()[:10])
        if not isinstance(night, date):
            return ""
        if isinstance(names, str):
            names = [names]
        keys = {norm_name(n) for n in (names or ()) if norm_name(n)}
        lib = library() if library_dir is None else library_dir
        if not keys or not lib:
            return ""
        for work in WORK_DIRS:
            wdir = os.path.join(lib, work)
            for t in _dirs(wdir):
                if norm_name(t) not in keys:
                    continue
                tdir = os.path.join(wdir, t)
                nights = [n for n in _dirs(tdir) if night_from_folder(n) == night]
                nights.sort(key=lambda n: (bool(MOBS_RX.search(n)), len(n), n))
                for n in nights:
                    ndir = os.path.join(tdir, n)
                    subs = [d for d in _dirs(ndir) if LIGHT_DIR_RX.match(d)]
                    subs.sort(key=lambda d: (d.lower() != "lights", len(d), d))
                    for d in subs:
                        return os.path.join(ndir, d)
                    if _fits_in(ndir):
                        return ndir
    except Exception:           # a damaged path, a drive that went away: no pre-fill, nothing else
        return ""
    return ""

