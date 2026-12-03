"""SHOBS-DATA link, format v1: what SHOBS-P and SHOBS-FLUX may read from SHOBS-DATA (read only, never written).

ONE FILE, COPIED BYTE FOR BYTE. The master copy lives in the SHOBS-DATA repository; SHOBS-P and SHOBS-FLUX carry an
identical copy. Change it only in SHOBS-DATA, raise SHOBS_DATA_LINK_VERSION, and copy it into the other apps. Each
app's tests check the version it was built against; SHOBS-DATA's own tests check this file against its settings and
quality-check code, so the two cannot drift. Standard library only (each app ships as a plain zip).

Two things are read, both a convenience only (the stand-alone rule: every app works fully without SHOBS-DATA):
  library()          the library folder the user chose in SHOBS-DATA (data_settings.json in the SHOBS data folder),
                     so folder pickers open there. "" when SHOBS-DATA is not installed, not set up, or the folder is
                     not there (a drive not plugged in).
  find_quality(dir)  SHOBS-DATA's quality-check result for the night whose lights are in dir: night_quality.json in
                     the night folder (a library night: <night>/Lights), or for a folder outside the library the copy
                     in <data folder>/data_quality/. None when there is none. A file that can't be used comes back
                     as {"problem": "..."} (shown, never acted on).

A reader never moves, removes or changes a frame because of a quality result: the user is asked (SHOBS-P), or the
verdict is shown as a note (SHOBS-FLUX)."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

SHOBS_DATA_LINK_VERSION = "1.0.0"

SETTINGS_NAME = "data_settings.json"
RESULT_NAME = "night_quality.json"
OUTSIDE_FOLDER = "data_quality"
FORMAT = "shobs-data-quality"
FORMAT_VERSION = 1
VERDICT_WORDS = {"ok": "✔ Worth reducing", "marginal": "⚠ Marginal", "bad": "✖ Don't bother"}
LIGHTS_NAME = "lights"          # a library night keeps its lights in <night>/Lights (more may sit in folders inside)

NEWER = "its results file was written by a newer SHOBS-DATA"
FOREIGN = "its results file is not one SHOBS-DATA wrote"
UNREADABLE = "its results file can't be read"
NO_VERDICT = "its results file has no verdict"


def data_home() -> str:
    """The SHOBS data folder (~/.shobs, or $SHOBS_DATA_HOME for tests). Never created here."""
    return os.environ.get("SHOBS_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".shobs")


def library() -> str:
    """SHOBS-DATA's library folder, or "" (no SHOBS-DATA, not set, a damaged settings file, or not there now)."""
    try:
        with open(os.path.join(data_home(), SETTINGS_NAME), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return ""
    lib = got.get("library") if isinstance(got, dict) else None
    if not isinstance(lib, str) or not lib.strip():
        return ""
    lib = os.path.normpath(lib.strip())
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
    """The folders a quality result may be filed under, nearest first: the night folder above a Lights folder (and
    above a folder inside Lights), then the folder itself (an outside folder checked as it is)."""
    d = os.path.normpath(os.path.abspath(lights_dir))
    out = []
    parent = os.path.dirname(d)
    if os.path.basename(d).lower() == LIGHTS_NAME:
        out.append(parent)
    elif os.path.basename(parent).lower() == LIGHTS_NAME:
        out.append(os.path.dirname(parent))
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
    if verdict not in VERDICT_WORDS:
        return {"problem": NO_VERDICT, "path": path, "folder": folder}
    if not isinstance(frames, list) or not all(isinstance(f, dict) for f in frames):
        return {"problem": UNREADABLE, "path": path, "folder": folder}
    cloud, names = [], []
    for f in frames:
        name = f.get("file")
        if not isinstance(name, str) or not name:
            continue
        names.append(name)
        if f.get("cloud") is True:
            cloud.append(name)
    summary = got.get("summary")
    return {"problem": None, "path": path, "folder": folder, "verdict": verdict,
            "verdict_words": VERDICT_WORDS[verdict], "summary": summary if isinstance(summary, str) else "",
            "checked": _checked_local(got.get("checked")), "written_by": str(got.get("written_by") or ""),
            "target": str(got.get("target") or ""), "frames": names, "cloud": cloud}


def find_quality(lights_dir: str):
    """SHOBS-DATA's quality result for the night whose lights are in lights_dir: a dict (see _read), or None."""
    if not lights_dir or not str(lights_dir).strip():
        return None
    try:
        for folder in _candidates(str(lights_dir).strip()):
            for p in (os.path.join(folder, RESULT_NAME), outside_store(folder)):
                if os.path.isfile(p):
                    return _read(p, folder)
    except (OSError, ValueError):
        return None
    return None


def _under(path: str, folder: str) -> bool:
    a = os.path.normcase(os.path.abspath(path))
    b = os.path.normcase(os.path.abspath(folder)).rstrip("\\/") + os.sep
    return a.startswith(b)


def cloud_frames(quality, paths: list) -> list:
    """The frames among paths (in their order) that the quality result marks cloud-hit: same file name, inside the
    folder the result belongs to."""
    if not quality or quality.get("problem"):
        return []
    cloud = set(quality.get("cloud") or [])
    folder = quality.get("folder") or ""
    return [p for p in paths if os.path.basename(p) in cloud and _under(p, folder)]


def unchecked_frames(quality, paths: list) -> list:
    """The frames among paths that the quality result does not know (added to the night after it was checked)."""
    if not quality or quality.get("problem"):
        return []
    known = set(quality.get("frames") or [])
    return [p for p in paths if os.path.basename(p) not in known]
