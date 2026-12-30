"""Systems, settings, filters and waiting nights (1.4.0, John's layout of 24 Dec 2026). No Tk here: the Systems and Add
data pages, the tests and the self-test all use it.

A SYSTEM is a telescope + camera. Inside it a SETTING (gain, offset, binning) holds the camera's numbers, and each FILTER
inside a setting holds the sky's numbers. The profile files stay as they always were, because SHOBS-P and SHOBS-SCHED
read them: one camera profile per setting, one system profile per telescope + setting, the filters inside it. This
module only groups them.

Two kinds of data, never mixed:
  saved     what is in a profile and the run history: the Systems page shows only this
  waiting   SHOBS-P on-sky logs that are not in the run history yet: the Add data page shows only this
Saving moves a night from waiting to saved. A profile is learned from its SAVED nights plus the ones being added, never
from a night that is still waiting.

A system is recognized by its camera's name and focal length (within 3 %: plate solves move FOCALLEN a few mm). What the
headers cannot say is kept in flux_systems.json in the SHOBS data folder: a name you gave, other camera names that are
the same system (a driver that changed its name), and Not now. The names there are FLUX's own; a profile's telescope name
never changes with them, because SHOBS-SCHED finds a profile by it."""
from __future__ import annotations

import functools
import json
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime

import history
import instrument
import lco_header
import onsky
import shobs_profile as sp

REG_FORMAT = "shobs-flux-systems"
FOCAL_TOL = 0.03
STRANGER = " (new camera name)"                # beside a system that looks like one you have
OLDER_DAYS, JUST_DONE_DAYS = 30, 7           # Add data folds a night shot longer ago, unless SHOBS-P just finished it
_LOCK = threading.RLock()                     # flux_systems.json is read, changed and written in one go
LCO_SITES = {"ELP": "Texas", "TFN": "Tenerife", "OGG": "Hawaii", "LSC": "Chile", "CPT": "South Africa",
             "COJ": "Australia"}
# LCO's own list of its sites (lco.global/observatory/sites, read 24 Dec 2026), in meters. SHOBS-P's log does not carry it.
LCO_ELEVATION = {"ELP": 2070.0, "TFN": 2330.0, "OGG": 3055.0, "LSC": 2198.0, "CPT": 1760.0, "COJ": 1116.0}
MOBS_TELESCOPES = ("annie", "ben", "cecilia", "donald", "ed")
_SETTING = re.compile(r"^(?P<cam>.+?)__g(?P<gain>[^_]+)__o(?P<off>[^_]+)__bin(?P<bin>\d+)$")
_LCO_CAM = re.compile(r"^([a-z]{2}\d{1,3})-([a-z]{3})-\dm\d-")


# ---- names and settings ----------------------------------------------------------------------------------------------

def split_camera_id(cam_id) -> tuple[str, str, str, str]:
    """'zwo-asi2600mc-air__g100__o50__bin1' → ('zwo-asi2600mc-air', '100', '50', '1'). A part that is not known is ''."""
    m = _SETTING.match(str(cam_id or ""))
    if not m:
        return str(cam_id or "unknown").split("__")[0], "", "", "1"

    def num(t):
        return "" if t == "na" else re.sub(r"^m(?=\d)", "-", t).replace("p", ".")
    return m["cam"], num(m["gain"]), num(m["off"]), m["bin"]


def setting_words(cam_id) -> str:
    """'Gain 100, offset 50, bin 1'; what the headers do not say is left out."""
    _c, g, o, b = split_camera_id(cam_id)
    bits = ([f"gain {g}"] if g else []) + ([f"offset {o}"] if o else []) + [f"bin {b}"]
    text = ", ".join(bits)
    return text[0].upper() + text[1:]


def filter_words(band: str) -> str:
    w = onsky.BAND_WORDS.get(band, "")
    if not w or w == band:
        return band
    return w[0].upper() + w[1:]


def plain_camera(slug_or_name) -> str:
    """A short camera name: 'zwo-asi2600mc-air' → 'ASI2600MC Air'; anything unknown as it is."""
    t = str(slug_or_name or "").strip()
    m = re.match(r"(?i)^(?:zwo[- ]?)?asi[- ]?(\d+)([a-z]*)[- ]?(.*)$", t)
    if m:
        rest = m[3].replace("-", " ").strip()
        return f"ASI{m[1]}{m[2].upper()}" + (f" {rest.title()}" if rest else "")
    if re.search(r"(?i)\bandor\b", t.replace("-", " ")):          # "Ascom Driver for Andor CCD Cameras", and the like
        return "Andor"
    return t


def looks_like(system: "System", systems: list["System"]) -> "System | None":
    """The known system a stranger is most likely to be: the same telescope and make of camera under another driver name."""
    if system.known or lco_header.is_lco_camera_id(system.members[0]["camera"]):
        return None
    m = system.members[0]
    fits = [s for s in systems if s.known and s is not system and m["focal"] and any(
        same_focal(x["focal"], m["focal"]) and x["focal"] and plain_camera(x["camera"]) == plain_camera(m["camera"])
        for x in s.members)]
    return fits[0] if len(fits) == 1 else None


def suggest_name(camera: str, telescope: str = "", telescop: str = "") -> str:
    """The name a new system's box starts with, from its headers ('LCO Texas sq31', 'iOptron 14 RC + ASI2600MC Air')."""
    m = _LCO_CAM.match(sp.slug(camera))
    if m:
        site = m[2].upper()
        return f"LCO {LCO_SITES.get(site, site)} {m[1]}"
    for word in (telescope, telescop, camera):
        if sp.slug(word) in MOBS_TELESCOPES:
            return f"{str(word).strip().title()} (MicroObservatory)"
    cam = plain_camera(camera)
    return f"{telescope.strip()} + {cam}" if telescope and telescope.strip() else cam


def lco_elevation(camera) -> float | None:
    """The site elevation of an LCO camera ('sq32-tfn-0m4-19…'), m; None for any other camera."""
    m = _LCO_CAM.match(sp.slug(str(camera or "").split("__")[0]))
    return LCO_ELEVATION.get(m[2].upper()) if m else None


def same_focal(a, b) -> bool:
    """Within 3 %; both unknown counts as the same."""
    a, b = sp._finite(a), sp._finite(b)
    if not a or not b:
        return not a and not b
    return abs(a - b) <= FOCAL_TOL * max(a, b)


# ---- what you told FLUX about systems (flux_systems.json) --------------------------------------------------------------

def registry_path() -> str:
    return os.path.join(sp.data_dir(), "flux_systems.json")


class RegistryError(Exception):
    """flux_systems.json is there but cannot be read, so it is not written over."""


class HistoryError(Exception):
    """The run history cannot be read. Nothing may be read or saved then: every saved night would look unsaved."""



def _one_at_a_time(fn):
    @functools.wraps(fn)
    def locked(*a, **kw):
        with _LOCK:
            return fn(*a, **kw)
    return locked


def registry_trouble() -> str:
    """Why your names, merges and Not now are not in use: '' when all is well."""
    try:
        load_registry(strict=True)
        return ""
    except RegistryError as exc:
        return str(exc)


def load_registry(strict: bool = False) -> list[dict]:
    """[{"name", "members": [{"camera", "focal"}], "events": [{"date", "note"}]}]. A damaged file reads as empty; strict raises instead."""
    try:
        with open(registry_path(), encoding="utf-8") as fh:
            got = json.load(fh)
        rows = got["systems"]
        if got.get("format") != REG_FORMAT or not isinstance(rows, list):
            raise ValueError("not a SHOBS-FLUX systems file")
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        if strict:
            raise RegistryError(f"the file with your system names and events is damaged ({registry_path()}). Move it "
                                "away and try again; no saved number is in it") from None
        return []
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        events = [{"date": str(e["date"])[:10], "note": str(e.get("note") or ""), "from": str(e.get("from") or "")}
                  for e in r.get("events") or [] if isinstance(e, dict) and _iso(e.get("date"))]
        members = [{"camera": str(m["camera"]), "focal": sp._finite(m.get("focal")), "from": str(m.get("from") or "")}
                   for m in r.get("members") or [] if isinstance(m, dict) and m.get("camera")]
        if members:
            out.append({"name": str(r.get("name") or ""), "members": members, "events": events})
    return out


def _iso(text) -> bool:
    try:
        datetime.strptime(str(text)[:10], "%Y-%m-%d")
        return True
    except ValueError:
        return False


def load_renamed() -> dict:
    """{profile id under a telescope's earlier name: the id its nights count in now}. Worked out once (_find_renames)."""
    try:
        with open(registry_path(), encoding="utf-8") as fh:
            return {str(a): str(b) for a, b in json.load(fh)["renamed"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _kept(key: str) -> set:
    try:
        with open(registry_path(), encoding="utf-8") as fh:
            return {str(x) for x in json.load(fh)[key]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def load_aside() -> set:
    """The nights you pressed Not now on, as Night.key words."""
    return _kept("aside")


def load_ignored() -> set:
    """The logs you pressed Ignore on, by file name. A night SHOBS-P reduces again has a new log, so it shows again."""
    return _kept("ignored")


def save_registry(rows: list[dict], renamed: dict | None = None, aside: set | None = None,
                  ignored: set | None = None) -> None:
    sp.write_json(registry_path(), {"format": REG_FORMAT, "format_version": 1, "systems": rows,
                                    "renamed": load_renamed() if renamed is None else renamed,
                                    "aside": sorted(load_aside() if aside is None else aside),
                                    "ignored": sorted(load_ignored() if ignored is None else ignored)})


def _member_of(row: dict, camera: str, focal) -> bool:
    return any(m["camera"] == camera and same_focal(m["focal"], focal) for m in row["members"])


def _entry(rows: list[dict], members: list[dict]) -> dict:
    """The registry row holding any of these members (made, with all of them, when there is none)."""
    for row in rows:
        if any(_member_of(row, m["camera"], m["focal"]) for m in members):
            break
    else:
        row = {"name": "", "members": []}
        rows.append(row)
    for m in members:
        if not _member_of(row, m["camera"], m["focal"]):
            row["members"].append(dict(m))
    return row


@_one_at_a_time
def rename(system: "System", name: str) -> None:
    rows = load_registry(strict=True)
    _entry(rows, system.members)["name"] = name.strip()
    save_registry(rows)


@_one_at_a_time
def adopt(system: "System", name: str, focal) -> None:
    """A new system's first save: its name, and the focal length you gave beside the headers'."""
    rows = load_registry(strict=True)
    row = _entry(rows, system.members)
    row["name"] = name.strip()
    camera = system.members[0]["camera"]
    if not _member_of(row, camera, focal):
        row["members"].append({"camera": camera, "focal": sp._finite(focal)})
    save_registry(rows)


@_one_at_a_time
def set_aside(nights: list, on: bool = True) -> None:
    """Not now: these nights move to Add data's older nights (or back). Later nights of the system are not touched."""
    rows = load_registry(strict=True)
    keys = {n.key for n in nights}
    save_registry(rows, aside=load_aside() | keys if on else load_aside() - keys)


@_one_at_a_time
def set_ignored(nights: list, on: bool = True) -> None:
    """Ignore: these logs leave Add data's list (or come back). No file is deleted or changed."""
    rows = load_registry(strict=True)
    names = {os.path.basename(n.path) for n in nights}
    save_registry(rows, ignored=load_ignored() | names if on else load_ignored() - names)


@_one_at_a_time
def merge(keep: "System", other: "System") -> None:
    """other's telescope + camera names are keep's from now on. No profile file is changed."""
    rows = load_registry(strict=True)
    row = _entry(rows, keep.members)
    name = row["name"]                              # none given: still worked out from its profiles
    gone = [r for r in rows if r is not row and any(_member_of(r, m["camera"], m["focal"]) for m in other.members)]
    rows = [r for r in rows if r is not row and not any(r is g for g in gone)]
    came = other.name.removesuffix(STRANGER)
    new = {"name": name, "members": [], "events": list(row.get("events") or []) + [
        dict(e, **{"from": e.get("from") or came}) for g in gone for e in g.get("events") or []]}
    for m in list(row["members"]) + [dict(m, **{"from": m.get("from") or other.name.removesuffix(STRANGER)}) for m in other.members]:
        if not _member_of(new, m["camera"], m["focal"]):
            new["members"].append(dict(m))
    save_registry(rows + [new])


@_one_at_a_time
def separate(system: "System") -> None:
    """Undo merges: what was merged in is a system of its own again, under the name it had."""
    rows = load_registry(strict=True)
    row = _entry(rows, system.members)
    rows = [r for r in rows if r is not row]
    groups: dict = {}
    for m in row["members"]:
        groups.setdefault(m.get("from") or "", []).append(dict(m, **{"from": ""}))
    for was, members in groups.items():
        rows.append({"name": was or row["name"], "members": members, "events": [
            dict(e, **{"from": ""}) for e in row.get("events") or []
            if (e.get("from") or "") == was or (not was and (e.get("from") or "") not in groups)]})
    save_registry(rows)


# ---- what happened to a system (1.4.0, John 30 Dec 2026): a collimation, a cleaning ------------------------------------

NOTE_MAX = 80


class EventError(Exception):
    """Why an event was not kept (a plain sentence)."""


def _sorted_events(rows) -> list[dict]:
    return sorted((dict(e) for e in rows or []), key=lambda e: (e["date"], e["note"].casefold()))


def events(system: "System | None") -> list[dict]:
    """[{"date": "2026-12-29", "note": "Collimation", "from": ""}], oldest first."""
    if system is None:
        return []
    return _sorted_events(e for r in load_registry()
                          if any(_member_of(r, m["camera"], m["focal"]) for m in system.members) for e in r["events"])


def events_for(camera_id: str, focal) -> list[dict]:
    """The events of the system a profile belongs to (the system report starts from a profile file)."""
    camera = split_camera_id(camera_id)[0]
    rows = load_registry()
    mine = [r for r in rows if _member_of(r, camera, focal)]
    if not mine and not sp._finite(focal):
        mine = [r for r in rows if any(m["camera"] == camera for m in r["members"])]
        mine = mine if len(mine) == 1 else []
    return _sorted_events(e for r in mine for e in r["events"])


@_one_at_a_time
def set_event(system: "System", date: str, note: str, was: dict | None = None) -> dict:
    """Keep an event (in place of was, when it is one being changed)."""
    note = " ".join(str(note or "").split())
    if not _iso(date):
        raise EventError("the date is missing")
    if not note:
        raise EventError("say in a few words what was done")
    if len(note) > NOTE_MAX:
        raise EventError(f"the note is {len(note)} characters long; {NOTE_MAX} is the most that fits beside a plot")
    if date > datetime.now().strftime("%Y-%m-%d"):
        raise EventError("that day is still to come")
    rows = load_registry(strict=True)
    row = _entry(rows, system.members)
    have = list(row.get("events") or [])
    if was is not None:
        if was not in have:
            raise EventError("it was changed meanwhile (another FLUX window?): look at the list again")
        have.remove(was)
    if any(e["date"] == date and e["note"].casefold() == note.casefold() for e in have):
        raise EventError("it is in the list already")
    new = {"date": date, "note": note, "from": (was or {}).get("from") or ""}
    row["events"] = _sorted_events(have + [new])
    save_registry(rows)
    return new


@_one_at_a_time
def remove_event(system: "System", event: dict) -> None:
    """Take an event off the list."""
    rows = load_registry(strict=True)
    row = _entry(rows, system.members)
    if event not in (row.get("events") or []):
        raise EventError("it was changed or removed meanwhile (another FLUX window?): look at the list again")
    row["events"] = [e for e in row["events"] if e != event]
    save_registry(rows)


def camera_profile_for(camera_id: str) -> dict | None:
    """The camera profile a night of this camera id is scaled with: its own, else the one a merged camera name holds at the
    same gain, offset and binning (as System.camera_doc, without looking at any log)."""
    own = sp.find_camera_profile(camera_id)
    if own is not None or not camera_id:
        return own
    camera = split_camera_id(camera_id)[0]
    tail = str(camera_id)[len(camera):]
    for r in load_registry():
        names = [m["camera"] for m in r["members"]]
        if tail and camera in names:
            for other in names:
                doc = sp.find_camera_profile(other + tail) if other != camera else None
                if doc is not None:
                    return doc
    return None


# ---- the systems -----------------------------------------------------------------------------------------------------

@dataclass
class Setting:
    """One gain, offset and binning of a system, with its saved profiles."""
    key: tuple                                  # (gain, offset, binning) as text, '' = not known
    camera_path: str = ""
    camera_doc: dict | None = None
    system_path: str = ""
    system_doc: dict | None = None
    camera_id: str = ""
    variant: str = ""                           # tells two profiles at one gain, offset and binning apart
    now_under: str = ""                         # the telescope was renamed: its nights count under this name now
    saved: list = field(default_factory=list)   # SavedNight: every night in the run history that belongs here

    @property
    def words(self) -> str:
        return setting_words(self.camera_id) + (f" ({self.variant})" if self.variant else "")

    @property
    def pick(self) -> tuple:
        """What the Gain, Offset and Binning pulldowns call it (one setting each)."""
        return (self.key[0] + (f" ({self.variant})" if self.variant else ""),) + tuple(self.key[1:])

    @property
    def focal(self) -> float | None:
        return sp._finite(((self.system_doc or {}).get("telescope") or {}).get("focal_mm"))

    @property
    def telescope(self) -> str:
        return str(((self.system_doc or {}).get("telescope") or {}).get("name") or "")

    def rests_on(self, band: str = "") -> int:
        """The most nights any measured value (of one filter) says it rests on."""
        bands = (self.system_doc or {}).get("bands") or {}
        return max((int(r["n"]) for b, recs in bands.items() if not band or b == band for _p, r in sp.iter_records(recs)
                    if r.get("source") == "measured" and isinstance(r.get("n"), (int, float))), default=0)

    def names(self, night: str) -> bool:
        """The profile's own words name this night, or a span of nights around it."""
        bands = (self.system_doc or {}).get("bands") or {}
        return any(history._names_night(str(r.get(k) or ""), night) for _p, r in sp.iter_records(bands)
                   for k in ("date", "conditions"))

    def logs(self) -> list[str]:
        """The logs the profile rests on: its saved nights, without the ones taken out."""
        return list(dict.fromkeys(n.log for n in self.saved if n.log and not n.out))

    def lost(self) -> list:
        """Saved nights whose log is gone or cannot be read: what they gave cannot be worked out again."""
        have = {n.key for n in self.saved if n.log and not n.out}
        return [n for n in self.saved if not n.log and not n.out and n.key not in have]

    @property
    def filters(self) -> list[str]:
        """The filters with SAVED values (measured or typed), in name order."""
        out = []
        for band, recs in ((self.system_doc or {}).get("bands") or {}).items():
            if any(sp.value_of(rec) is not None for _p, rec in sp.iter_records(recs)):
                out.append(band)
        return sorted(out)


@dataclass
class SavedNight:
    """One night in the run history."""
    run_key: str
    key: tuple                                  # (night, target, filter, camera id)
    camera_id: str
    system_id: str
    log: str = ""                               # its log now ('' = gone, or it cannot be read)
    out: bool = False                           # taken out of the profile
    focal: float | None = None                  # what its log says


@dataclass
class Night:
    """One waiting night: the newest log of a night, target and filter."""
    path: str
    camera_id: str
    camera: str                                 # the camera's name as a slug (the id's first part)
    focal: float | None
    night: str
    target: str
    band: str
    frames: int
    again: bool                                 # this night is already saved: SHOBS-P only reduced it again
    instrume: str = ""
    telescop: str = ""
    setup: dict = field(default_factory=dict)
    size: int = 0
    mtime: float = 0.0
    written: str = ""                           # when SHOBS-P finished it

    @property
    def key(self) -> str:
        """The night, whichever of its logs is the newest."""
        return "|".join((self.night, onsky.name_key(self.target), self.band, self.camera_id))

    def older(self, aside: set, now: float) -> bool:
        """Listed under Older nights: put aside, only reduced again, or shot over 30 days ago and not reduced this week."""
        if self.again or self.key in aside:
            return True
        shot, done = onsky._utc(self.night), onsky._utc(self.written)
        return bool(shot) and now - shot > OLDER_DAYS * 86400 and now - done > JUST_DONE_DAYS * 86400


@dataclass
class System:
    name: str
    members: list                               # [{"camera", "focal"}]
    settings: list = field(default_factory=list)
    waiting: list = field(default_factory=list)
    named: bool = False                         # the name was given, not worked out

    @property
    def saved(self) -> bool:
        """Something is saved: it is on the Systems page."""
        return any(s.camera_path or s.system_path for s in self.settings)

    @property
    def known(self) -> bool:
        """Its telescope is saved. A camera measured on the bench alone is saved but not known: its first night still
        has to say which telescope it was."""
        return any(s.system_path for s in self.settings)

    @property
    def merged(self) -> bool:
        return any(m.get("from") for m in self.members)

    @property
    def id(self) -> str:
        m = self.members[0]
        return f"{m['camera']}@{int(round(m['focal'])) if m['focal'] else 0}"

    def nights(self) -> tuple[int, str]:
        """(how many different nights are saved, the last of them)"""
        got = {n.key[0] for st in self.settings for n in st.saved if not n.out and n.key[0]}
        return len(got), max(got, default="")

    def main(self) -> "Setting":
        """The setting a system opens on: the one most of its nights are saved in, then the one last written."""
        def nights(st):
            return len({n.key[0] for n in st.saved if not n.out})
        return max(self.settings, key=lambda st: (bool(st.system_path), not st.now_under, nights(st),
                                                  str((st.system_doc or {}).get("updated") or "")))

    def has(self, camera: str, focal) -> bool:
        return _member_of({"members": self.members}, camera, focal)

    def setting(self, pick: tuple) -> Setting | None:
        return next((s for s in self.settings if s.pick == tuple(pick)), None)

    def setting_for(self, camera_id: str, focal=None) -> Setting | None:
        """The one setting a night of this camera id and focal length belongs to."""
        key = split_camera_id(camera_id)[1:]
        focal = sp._finite(focal)
        fits = sorted((s for s in self.settings if s.key == key), reverse=True,
                      key=lambda s: str((s.system_doc or {}).get("updated") or ""))

        def off(s):
            return round(abs(s.focal - focal)) if s.focal and focal else 0
        return min(fits, key=lambda s: (not s.system_path, bool(s.now_under), s.camera_id != camera_id,
                                        bool(s.focal) != bool(focal), off(s)), default=None)

    def camera_doc(self, camera_id: str) -> dict | None:
        """The camera profile for a log of this system: its own, else the one a merged camera name holds at the same
        gain, offset and binning."""
        own = sp.find_camera_profile(camera_id)
        if own is not None:
            return own
        key = split_camera_id(camera_id)[1:]
        return next((s.camera_doc for s in self.settings if s.key == key and s.camera_doc), None)


def _count_frames(doc: dict) -> int:
    fr = doc.get("frames")
    return len(fr) if isinstance(fr, list) else 0


class LogIndex:
    """What each on-sky log says, read once per file (kept by size and time: 100 logs are not read again at every
    click)."""

    def __init__(self):
        self._seen: dict = {}
        self.warm = False                           # the files were read once: the next look is quick

    def read(self, skip=()) -> tuple[list[dict], list[tuple[str, str]]]:
        """([{path, camera_id, focal, night, target, band, frames, written, run_id, ...}], [(path, why not)])."""
        skip = {str(n).lower() for n in skip or ()}
        good, bad, now = [], [], {}
        for path in onsky.log_files(sp.onsky_dir(make=False)):
            if os.path.basename(path).lower() in skip:
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            stamp = (st.st_size, st.st_mtime)
            got = self._seen.get(path)
            if got is None or got[0] != stamp:
                got = (stamp, self._info(path, st))
            now[path] = got
            (bad.append((path, got[1])) if isinstance(got[1], str) else good.append(got[1]))
        self._seen, self.warm = now, True
        return good, bad

    @staticmethod
    def readable(path: str) -> bool:
        try:
            return not isinstance(LogIndex._info(path, os.stat(path)), str)
        except OSError:
            return False

    @staticmethod
    def _info(path: str, st):
        try:
            doc = sp.load(path)
        except sp.NewerFormatError:
            return f"{onsky.NEWER_WORDS}: update SHOBS-FLUX; the file is fine, leave it where it is"
        except sp.ProfileError as exc:
            return f"it cannot be read: {exc}"
        if doc.get("format") != sp.ONSKY_FORMAT:
            return "it is not an on-sky log"
        return LogIndex.info_of(doc, path, st.st_size, st.st_mtime)

    @staticmethod
    def info_of(doc: dict, path: str, size: int = 0, mtime: float = 0.0) -> dict:
        """What a log says, without judging it (also for a folder of lights' log, still in memory)."""
        s = doc.get("setup") if isinstance(doc.get("setup"), dict) else {}
        cam = s.get("camera_id") or sp.camera_id(s.get("instrume") or "unknown camera", s.get("gain_setting"),
                                                 s.get("offset"), s.get("camera_binning") or 1)
        return {"path": path, "camera_id": str(cam), "camera": split_camera_id(cam)[0],
                "focal": sp._finite(s.get("focal_header_mm")) or sp._finite(s.get("focal_mm")),
                "night": str(doc.get("night") or ""), "target": str(doc.get("target") or ""),
                "band": str(doc.get("band") or "").upper() or "CV", "frames": _count_frames(doc),
                "written": str(doc.get("written") or ""), "run_id": str(doc.get("run_id") or ""), "setup": dict(s),
                "size": size, "mtime": mtime}


def _night_key(i: dict) -> tuple:
    return (i["night"], onsky.name_key(i["target"]), i["band"], i["camera_id"])


def scratch_logs() -> list:
    """Folder-run logs of FLUX 0.5.0 that were never saved (the 0.5.1 clean-up lists them): neither saved nor waiting."""
    import settings
    return list(settings.load().get("sky_scratch_logs") or [])


def _base(path) -> str:
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1].lower()


def _norm(path) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


def saved_nights(infos: list[dict], skip=()) -> list[SavedNight]:
    """Every night in the run history, with its log as it is found NOW: by its own path, else by its file name (a data
    folder that was moved, or copied from another computer). HistoryError when the history cannot be read."""
    skip = {_base(n) for n in skip or ()}
    try:
        con = history.connect()
        try:
            rows = con.execute("SELECT r.run_key, r.camera_id, r.system_id, r.source, r.summary, r.out, f.path, f.size "
                               "FROM runs r LEFT JOIN onsky_files f ON f.run_id = r.id WHERE r.kind = 'onsky'").fetchall()
        finally:
            con.close()
    except (history.sqlite3.Error, OSError) as exc:
        raise HistoryError(f"the run history cannot be read ({exc}). Is another SHOBS-FLUX busy saving? Nothing is read "
                           "or saved until it can be") from None
    by_path = {_norm(i["path"]): i for i in infos}
    by_name = {_base(i["path"]): i for i in infos}
    out = []
    for run_key, cam, sid, source, summary, gone, path, size in rows:
        name = _base(path or source)
        if name in skip:
            continue
        s = history._summary({"summary": summary})
        hit = by_path.get(_norm(path)) or by_name.get(name) or by_path.get(_norm(source))
        log = hit["path"] if hit else ""
        if hit and size is not None and int(size) != hit["size"]:
            log = ""                                           # written again since: the new one waits
        if not hit and source and os.path.isfile(source) and LogIndex.readable(source):
            log = source                                       # kept outside the on-sky folder
        out.append(SavedNight(run_key, (str(s.get("night") or ""), onsky.name_key(s.get("target")),
                                        str(s.get("band") or "").upper(), cam or ""), cam or "", sid or "", log,
                              bool(gone), hit["focal"] if hit else None))
    return out


def night_of(i: dict, again: bool = False) -> Night:
    return Night(i["path"], i["camera_id"], i["camera"], i["focal"], i["night"], i["target"], i["band"], i["frames"],
                 again, str(i["setup"].get("instrume") or ""), str(i["setup"].get("telescop_header") or ""), i["setup"],
                 i["size"], i["mtime"], i["written"])


def _load(path: str) -> dict | None:
    try:
        return sp.load(path)
    except sp.ProfileError:
        return None


def is_mobs(*names) -> bool:
    """A MicroObservatory telescope, by any of its header names."""
    return any(w in MOBS_TELESCOPES for n in names for w in sp.slug(n).split("-"))


def telescope_for(night: Night, systems: list["System"], own: dict | None = None) -> dict:
    """What is known of the telescope a stranger's night was shot with: {"name", "aperture_mm"} of a saved system of the
    same focal length (your telescope with a new camera), else SHOBS-P's when its focal length fits (own = its settings),
    or when nothing is saved yet and SHOBS-P does not say. {} for a network's telescope and for anything else."""
    if lco_header.is_lco_camera_id(night.camera_id) or is_mobs(night.instrume, night.telescop, night.camera):
        return {}
    if night.focal:
        for s in systems:
            for st in s.settings:
                tel = (st.system_doc or {}).get("telescope") or {}
                if tel.get("name") and same_focal(tel.get("focal_mm"), night.focal) and not is_mobs(tel["name"]) \
                        and not lco_header.is_lco_camera_id(st.camera_id):
                    return {"name": tel["name"], "aperture_mm": tel.get("aperture_mm"), "yours": True}
    own = dict(own or {})
    if own.get("name") and ((own.get("focal_mm") and same_focal(own["focal_mm"], night.focal)) or
                            (not own.get("focal_mm") and not any(s.known for s in systems))):
        return dict(own, yours=True)
    return {}


def build(infos: list[dict], own: dict | None = None, skip=None) -> list[System]:
    """Every system FLUX knows: the saved ones first (by name), then those with only waiting nights (newest first), each
    setting with its saved nights and each system with its waiting ones. own: SHOBS-P's telescope settings.
    HistoryError when the run history cannot be read."""
    runs = saved_nights(infos, scratch_logs() if skip is None else skip)
    out: list[System] = []
    for row in load_registry():
        out.append(System(row["name"], [dict(m) for m in row["members"]],
                          named=bool(row["name"])))

    def find(camera, focal) -> System | None:
        s = next((s for s in out if s.has(camera, focal)), None)
        if s is None and not sp._finite(focal):     # no focal length: the camera's one system, when there is only one
            mine = [x for x in out if any(m["camera"] == camera and m["focal"] for m in x.members)]
            s = mine[0] if len(mine) == 1 else None
        return s

    def home(camera, focal) -> System:
        s = find(camera, focal)
        if s is None:
            s = System("", [{"camera": camera, "focal": sp._finite(focal), "from": ""}])
            out.append(s)
        return s

    # the system profiles: with a focal length first, then the oldest first, so nothing changes its name after a save; a
    # second one at the same gain, offset and binning is a setting of its own
    docs = [(p, _load(p)) for p in instrument.own_profiles("systems")]
    docs = [(p, d) for p, d in docs if d and d.get("format") == sp.SYSTEM_FORMAT]
    docs.sort(key=lambda t: (str(t[1].get("created") or ""), str(t[1].get("profile_id") or "")))
    docs.sort(key=lambda t: not sp._finite((t[1].get("telescope") or {}).get("focal_mm")))
    renamed = load_renamed()
    by_pid: dict = {}
    for path, doc in docs:
        cam_id = str(doc.get("camera_profile") or "")
        tel = doc.get("telescope") or {}
        cam, *key = split_camera_id(cam_id)
        s = home(cam, tel.get("focal_mm"))
        st = Setting(tuple(key), system_path=path, system_doc=doc, camera_id=cam_id)
        s.settings.append(st)
        by_pid[str(doc.get("profile_id") or "")] = st
        if not s.name:
            s.name = suggest_name(cam, tel.get("name") or "")
    def where(n) -> System | None:
        return find(split_camera_id(n.camera_id)[0], history.parse_system_id(n.system_id)[1] or n.focal)

    more = _find_renames(runs, out, where, renamed)
    if more:                                        # kept, so that a night taken out later cannot change the answer
        renamed = dict(renamed, **more)
        try:
            with _LOCK:
                save_registry(load_registry(strict=True), dict(load_renamed(), **more))
        except (RegistryError, OSError):            # worked out again at the next look; the page says what is wrong
            pass

    def now(pid: str) -> str:
        seen = set()
        while renamed.get(pid) in by_pid and pid not in seen:
            seen.add(pid)
            pid = renamed[pid]
        return pid
    for pid, st in by_pid.items():
        if now(pid) != pid:
            st.now_under = by_pid[now(pid)].telescope
    for s in out:
        s.settings.sort(key=lambda st: bool(st.now_under))
        _label(s.settings)
        first = next((st for st in s.settings if st.system_doc and st.telescope), None)
        if first is not None and not s.named:
            s.name = suggest_name(split_camera_id(first.camera_id)[0], first.telescope)
    # each saved night has one home: the profile it was saved in, else the one its telescope's name or focal length says
    files = set()
    keys = set()
    for n in runs:
        st = by_pid.get(now(n.system_id))
        if st is None:
            tel, focal, _c = history.parse_system_id(n.system_id)
            s = where(n)
            st = s.setting_for(n.camera_id, focal or n.focal) if s else None
            if st is not None and tel not in (None, "unknown", sp.slug(st.telescope)):
                st = None                           # another telescope's
        if st is None or not st.system_path:
            continue                                # its profile is gone: the night waits again
        st.saved.append(n)
        keys.add(n.key)
        if n.log:
            files.add(_norm(n.log))
    newest: dict = {}
    for i in infos:
        k = _night_key(i)
        cur = newest.get(k)
        if cur is None or (onsky._utc(i["written"]), i["run_id"]) > (onsky._utc(cur["written"]), cur["run_id"]):
            newest[k] = i
    waiting = [night_of(i, k in keys) for k, i in newest.items() if _norm(i["path"]) not in files]
    for n in sorted(waiting, key=lambda n: (n.night, n.target), reverse=True):
        home(n.camera, n.focal).waiting.append(n)
    # a camera profile belongs to every telescope with that camera; with none, it is an entry of its own
    for path in instrument.own_profiles("cameras"):
        doc = _load(path)
        if not doc or doc.get("format") != sp.CAMERA_FORMAT:
            continue
        cam_id = str(doc.get("profile_id") or os.path.basename(path)[:-5])
        cam, *key = split_camera_id(cam_id)
        homes = [s for s in out if any(m["camera"] == cam for m in s.members)]
        for s in [s for s in homes if s.known] or homes or [home(cam, None)]:
            fits = [x for x in s.settings if x.key == tuple(key)]
            own_id = [x for x in fits if x.camera_id == cam_id]
            for x in own_id or [x for x in fits if not x.camera_path]:
                x.camera_path, x.camera_doc = path, doc
            if not fits:
                s.settings.append(Setting(tuple(key), camera_path=path, camera_doc=doc, camera_id=cam_id))
    for s in out:
        s.settings.sort(key=lambda x: tuple(sp._finite(v) if sp._finite(v) is not None else -1.0 for v in x.key)
                        + (bool(x.now_under), x.variant))
        if not s.name:
            n = s.waiting[0] if s.waiting else None
            s.name = suggest_name((n.instrume if n else "") or s.members[0]["camera"],
                                  telescope_for(n, out, own).get("name") or "" if n else "", n.telescop if n else "")
    out = [s for s in out if s.saved or s.waiting]
    saved = sorted((s for s in out if s.saved), key=lambda s: s.name.casefold())
    new = sorted((s for s in out if not s.saved), key=lambda s: max(n.night for n in s.waiting), reverse=True)
    _tell_apart(saved + new)
    return saved + new


def _label(settings: list[Setting]) -> None:
    """Tell apart the profiles at one gain, offset and binning, each with a label of its own."""
    groups: dict = {}
    for st in settings:
        groups.setdefault(st.key, []).append(st)
    for same in groups.values():
        if len(same) < 2:
            continue
        for ways in (lambda x: x.telescope, lambda x: plain_camera(split_camera_id(x.camera_id)[0]),
                     lambda x: f"{x.focal:.0f} mm" if x.focal else "", lambda x: (x.system_doc or {}).get("profile_id")):
            words = [ways(x) if x.focal or not any(y.focal for y in same) else "no focal length" for x in same]
            if all(words) and len(set(words)) == len(words):
                break
        for x, w in zip(same, words):
            x.variant = str(w)


def _find_renames(runs: list, systems: list["System"], where, renamed: dict) -> dict:
    """{old profile id: new one} not known yet. SHOBS-FLUX 1.3.0 learned a profile from every night of its camera and focal
    length, also the ones saved under the telescope's earlier name. That is a rename when all of the earlier name's nights
    came before the first one saved under the new name (or the focal length is the same to 1 mm), and the new profile
    counts more nights than were saved in it and names some of theirs. (Two real telescopes take turns, or do not name
    each other's nights.)"""
    groups: dict = {}
    for n in runs:
        if n.system_id:
            groups.setdefault(n.system_id, []).append(n)
    updated = {}
    for s in systems:
        for st in s.settings:
            if st.system_doc:
                updated[st.system_doc.get("profile_id")] = str(st.system_doc.get("updated") or "")
    got: dict = {}
    for s in systems:
        for st in sorted((x for x in s.settings if x.system_path and x.focal), reverse=True,
                         key=lambda x: str(x.system_doc.get("updated") or "")):
            pid = st.system_doc.get("profile_id")
            own = groups.get(pid)
            if not own or pid in renamed or pid in got:
                continue
            count: dict = {}
            for n in own:
                count.setdefault(n.key[2], set()).add(n.key[0])
            if not any(st.rests_on(band) > len(count.get(band, ())) for band in st.filters):
                continue
            first = min(n.key[0] for n in own)
            for old, nights in groups.items():
                if old == pid or old in renamed or old in got or updated.get(old, "") > updated[pid]:
                    continue
                focal = history.parse_system_id(old)[1]
                if nights[0].camera_id == st.camera_id and where(nights[0]) is s \
                        and (max(n.key[0] for n in nights) < first or (focal and abs(focal - st.focal) <= 1)) and any(st.names(n.key[0]) for n in nights):
                    got[old] = pid
    return got


def _tell_apart(systems: list[System]) -> None:
    """Two systems never show one name: a worked-out name that is used twice gets its focal length. A stranger that looks
    like a saved system says so, and the saved one keeps its name."""
    seen: dict = {}
    for s in systems:
        like = looks_like(s, systems)
        if like is not None and not s.named and s.name.casefold() == like.name.casefold():
            s.name += STRANGER
        seen.setdefault(s.name.casefold(), []).append(s)
    for same in seen.values():
        if len(same) > 1:
            for s in same:
                f = s.members[0]["focal"]
                if not s.named:
                    s.name += f" ({f:.0f} mm)" if f else " (no focal length)"
