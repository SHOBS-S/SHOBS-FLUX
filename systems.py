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

import json
import os
import re
from dataclasses import dataclass, field

import history
import lco_header
import onsky
import shobs_profile as sp

REG_FORMAT = "shobs-flux-systems"
FOCAL_TOL = 0.03
LCO_SITES = {"ELP": "Texas", "TFN": "Tenerife", "OGG": "Hawaii", "LSC": "Chile", "CPT": "South Africa",
             "COJ": "Australia"}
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
    return t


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


def load_registry(strict: bool = False) -> list[dict]:
    """[{"name", "members": [{"camera", "focal"}], "not_now"}]. A damaged file reads as empty; strict raises instead."""
    try:
        with open(registry_path(), encoding="utf-8") as fh:
            got = json.load(fh)
        rows = got["systems"]
        if got.get("format") != REG_FORMAT or not isinstance(rows, list):
            raise ValueError("not a SHOBS-FLUX systems file")
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        if strict:
            raise RegistryError(f"{registry_path()} cannot be read ({exc})") from None
        return []
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        members = [{"camera": str(m["camera"]), "focal": sp._finite(m.get("focal"))}
                   for m in r.get("members") or [] if isinstance(m, dict) and m.get("camera")]
        if members:
            out.append({"name": str(r.get("name") or ""), "members": members, "not_now": bool(r.get("not_now"))})
    return out


def save_registry(rows: list[dict]) -> None:
    sp.write_json(registry_path(), {"format": REG_FORMAT, "format_version": 1, "systems": rows})


def _member_of(row: dict, camera: str, focal) -> bool:
    return any(m["camera"] == camera and same_focal(m["focal"], focal) for m in row["members"])


def _entry(rows: list[dict], members: list[dict]) -> dict:
    """The registry row holding any of these members (made, with all of them, when there is none)."""
    for row in rows:
        if any(_member_of(row, m["camera"], m["focal"]) for m in members):
            break
    else:
        row = {"name": "", "members": [], "not_now": False}
        rows.append(row)
    for m in members:
        if not _member_of(row, m["camera"], m["focal"]):
            row["members"].append(dict(m))
    return row


def rename(system: "System", name: str) -> None:
    rows = load_registry(strict=True)
    _entry(rows, system.members)["name"] = name.strip()
    save_registry(rows)


def adopt(system: "System", name: str, focal) -> None:
    """A new system's first save: its name, and the focal length you gave beside the headers'."""
    rows = load_registry(strict=True)
    row = _entry(rows, system.members)
    row["name"], row["not_now"] = name.strip(), False
    camera = system.members[0]["camera"]
    if not _member_of(row, camera, focal):
        row["members"].append({"camera": camera, "focal": sp._finite(focal)})
    save_registry(rows)


def set_not_now(system: "System", hide: bool = True) -> None:
    rows = load_registry(strict=True)
    _entry(rows, system.members)["not_now"] = bool(hide)
    save_registry(rows)


def merge(keep: "System", other: "System") -> None:
    """other's telescope + camera names are keep's from now on. No profile file is changed."""
    rows = load_registry(strict=True)
    row = _entry(rows, keep.members)
    name = row["name"] or keep.name
    members = list(row["members"]) + list(other.members)
    rows = [r for r in rows if r is not row and not any(_member_of(r, m["camera"], m["focal"]) for m in other.members)]
    new = {"name": name, "members": [], "not_now": False}
    for m in members:
        if not _member_of(new, m["camera"], m["focal"]):
            new["members"].append(dict(m))
    save_registry(rows + [new])


def separate(system: "System") -> None:
    """Undo merges: every camera name of this system is a system of its own again (the first keeps the name)."""
    rows = load_registry(strict=True)
    row = _entry(rows, system.members)
    rows = [r for r in rows if r is not row]
    first, rest = row["members"][0], row["members"][1:]
    rows.append({"name": row["name"], "members": [first], "not_now": False})
    rows += [{"name": "", "members": [m], "not_now": False} for m in rest]
    save_registry(rows)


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

    @property
    def words(self) -> str:
        return setting_words(self.camera_id)

    @property
    def filters(self) -> list[str]:
        """The filters with SAVED values (measured or typed), in name order."""
        out = []
        for band, recs in ((self.system_doc or {}).get("bands") or {}).items():
            if any(sp.value_of(rec) is not None for _p, rec in sp.iter_records(recs)):
                out.append(band)
        return sorted(out)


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

    @property
    def setting(self) -> tuple:
        return split_camera_id(self.camera_id)[1:]


@dataclass
class System:
    name: str
    members: list                               # [{"camera", "focal"}]
    settings: list = field(default_factory=list)
    waiting: list = field(default_factory=list)
    not_now: bool = False
    named: bool = False                         # the name was given, not worked out

    @property
    def saved(self) -> bool:
        return any(s.camera_path or s.system_path for s in self.settings)

    @property
    def id(self) -> str:
        m = self.members[0]
        return f"{m['camera']}@{int(round(m['focal'])) if m['focal'] else 0}"

    def has(self, camera: str, focal) -> bool:
        return _member_of({"members": self.members}, camera, focal)

    def setting(self, key: tuple) -> Setting | None:
        return next((s for s in self.settings if s.key == tuple(key)), None)

    def camera_doc(self, camera_id: str) -> dict | None:
        """The camera profile for a log of this system: its own, else the one a merged camera name holds at the same
        gain, offset and binning."""
        own = sp.find_camera_profile(camera_id)
        if own is not None:
            return own
        s = self.setting(split_camera_id(camera_id)[1:])
        return s.camera_doc if s else None


def _count_frames(doc: dict) -> int:
    fr = doc.get("frames")
    return len(fr) if isinstance(fr, list) else 0


class LogIndex:
    """What each on-sky log says, read once per file (kept by size and time: 100 logs are not read again at every
    click)."""

    def __init__(self):
        self._seen: dict = {}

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
        self._seen = now
        return good, bad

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


def _saved_nights() -> tuple[set, set, set]:
    """(log files in the history, those whose run was taken off, night keys with a saved run)."""
    files, off, keys = set(), set(), set()
    for r in history._rows("SELECT f.path, f.size, f.mtime, r.removed FROM onsky_files f LEFT JOIN runs r "
                           "ON r.id = f.run_id"):
        k = (r["path"], r["size"])
        files.add(k)
        if r["removed"]:
            off.add(k)
    for r in history._rows("SELECT camera_id, summary FROM runs WHERE kind = 'onsky' AND removed = 0"):
        s = history._summary(r)
        if s.get("night"):
            keys.add((str(s["night"]), onsky.name_key(s.get("target")), str(s.get("band") or "").upper(),
                      r["camera_id"]))
    return files, off, keys


def _file_key(i: dict) -> tuple:
    return (os.path.normcase(os.path.abspath(i["path"])), int(i["size"]))


def night_of(i: dict, again: bool = False) -> Night:
    return Night(i["path"], i["camera_id"], i["camera"], i["focal"], i["night"], i["target"], i["band"], i["frames"],
                 again, str(i["setup"].get("instrume") or ""), str(i["setup"].get("telescop_header") or ""), i["setup"],
                 i["size"], i["mtime"])


def sort_logs(infos: list[dict]) -> tuple[list[Night], list[dict]]:
    """(waiting nights, saved logs). Waiting = the newest log of a night, target and filter, when that file is not in
    the run history. Saved = every log in the history whose run was not taken off."""
    files, off, keys = _saved_nights()
    newest: dict = {}
    for i in infos:
        k = _night_key(i)
        cur = newest.get(k)
        if cur is None or (onsky._utc(i["written"]), i["run_id"]) > (onsky._utc(cur["written"]), cur["run_id"]):
            newest[k] = i
    waiting = []
    for k, i in newest.items():
        if _file_key(i) in files:
            continue
        waiting.append(night_of(i, k in keys))
    waiting.sort(key=lambda n: (n.night, n.target), reverse=True)
    return waiting, [i for i in infos if _file_key(i) in files and _file_key(i) not in off]


def _load(path: str) -> dict | None:
    try:
        return sp.load(path)
    except sp.ProfileError:
        return None


def build(infos: list[dict], telescope: str = "") -> list[System]:
    """Every system FLUX knows: the saved ones first (by name), then those with only waiting nights (newest first).
    telescope: the name typed in SHOBS-P, for a new system's suggested name."""
    out: list[System] = []
    for row in load_registry():
        out.append(System(row["name"], [dict(m) for m in row["members"]], not_now=row["not_now"],
                          named=bool(row["name"])))

    def find(camera, focal) -> System | None:
        return next((s for s in out if s.has(camera, focal)), None)

    def home(camera, focal) -> System:
        s = find(camera, focal)
        if s is None and not focal:                 # no focal length: the camera's one system, when there is only one
            mine = [x for x in out if any(m["camera"] == camera and m["focal"] for m in x.members)]
            s = mine[0] if len(mine) == 1 else None
        if s is None:
            s = System("", [{"camera": camera, "focal": focal}])
            out.append(s)
        return s

    def setting(s: System, cam_id: str) -> Setting:
        key = split_camera_id(cam_id)[1:]
        got = s.setting(key)
        if got is None:
            got = Setting(key, camera_id=cam_id)
            s.settings.append(got)
        return got

    docs = [(p, _load(p)) for p in sp.list_profiles("systems")]
    docs = [(p, d) for p, d in docs if d and d.get("format") == sp.SYSTEM_FORMAT]
    docs.sort(key=lambda t: not sp._finite((t[1].get("telescope") or {}).get("focal_mm")))    # with a focal length first
    for path, doc in docs:
        cam_id = str(doc.get("camera_profile") or "")
        tel = doc.get("telescope") or {}
        s = home(split_camera_id(cam_id)[0], sp._finite(tel.get("focal_mm")))
        st = setting(s, cam_id)
        if not st.system_path or (doc.get("updated") or "") > ((st.system_doc or {}).get("updated") or ""):
            st.system_path, st.system_doc, st.camera_id = path, doc, cam_id
        if not s.name:
            s.name = suggest_name(split_camera_id(cam_id)[0], tel.get("name") or "")
    waiting, _saved = sort_logs(infos)
    for n in waiting:
        home(n.camera, n.focal).waiting.append(n)
    # a camera profile belongs to every system with that camera; one with no telescope yet is an entry of its own
    for path in sp.list_profiles("cameras"):
        doc = _load(path)
        if not doc or doc.get("format") != sp.CAMERA_FORMAT:
            continue
        cam_id = str(doc.get("profile_id") or os.path.basename(path)[:-5])
        cam = split_camera_id(cam_id)[0]
        homes = [s for s in out if any(m["camera"] == cam for m in s.members)]
        onsky_homes = [s for s in homes if any(x.system_path for x in s.settings)]
        for s in (onsky_homes or homes or [home(cam, None)]):
            st = setting(s, cam_id)
            if not st.camera_path or st.camera_id == cam_id:
                st.camera_path, st.camera_doc = path, doc
        for s in homes:
            if not s.name:
                s.name = ""
    for s in out:
        s.settings = sorted((x for x in s.settings if x.camera_path or x.system_path),
                            key=lambda x: tuple(sp._finite(v) if sp._finite(v) is not None else -1.0 for v in x.key))
        if not s.name:
            n = s.waiting[0] if s.waiting else None
            cam = (n.instrume if n else "") or s.members[0]["camera"]
            yours = telescope if n and not lco_header.is_lco_camera_id(n.camera_id) else ""
            s.name = suggest_name(cam, yours, n.telescop if n else "")
    out = [s for s in out if s.saved or s.waiting]
    saved = sorted((s for s in out if s.saved), key=lambda s: s.name.casefold())
    new = sorted((s for s in out if not s.saved), key=lambda s: max(n.night for n in s.waiting), reverse=True)
    _tell_apart(saved + new)
    return saved + new


def _tell_apart(systems: list[System]) -> None:
    """Two systems never show one name: a worked-out name that is used twice gets its focal length."""
    seen: dict = {}
    for s in systems:
        seen.setdefault(s.name.casefold(), []).append(s)
    for same in seen.values():
        if len(same) > 1:
            for s in same:
                f = s.members[0]["focal"]
                if not s.named:
                    s.name += f" ({f:.0f} mm)" if f else " (no focal length)"


# ---- learning: the saved nights plus the ones being added ------------------------------------------------------------

def saved_logs(system: System, camera_id: str, infos: list[dict]) -> list[str]:
    """The logs behind one setting of a system: only nights in the run history."""
    key = split_camera_id(camera_id)[1:]
    _w, saved = sort_logs(infos)
    out = []
    for i in saved:
        if split_camera_id(i["camera_id"])[1:] != key:
            continue
        if system.has(i["camera"], i["focal"]) or (not i["focal"] and any(m["camera"] == i["camera"]
                                                                         for m in system.members)):
            out.append(i["path"])
    return out


def missing_logs(system: System, camera_id: str) -> int:
    """How many saved nights of this setting have no log left to read (their files were moved or deleted). Learning
    without them would quietly give fewer nights than the profile rests on now."""
    key = split_camera_id(camera_id)[1:]
    n = 0
    for r in history._rows("SELECT camera_id, system_id, source, summary FROM runs WHERE kind = 'onsky' AND removed = 0"):
        cam, *rest = split_camera_id(r["camera_id"])
        if tuple(rest) != key:
            continue
        _t, focal, _c = history.parse_system_id(r["system_id"])
        if (system.has(cam, focal) or (not focal and any(m["camera"] == cam for m in system.members))) \
                and history._find_log(r) is None:
            n += 1
    return n
