"""SHOBS-FLUX run history: one SQLite database (flux_runs.sqlite in the SHOBS data folder).

Every run FLUX keeps (a Check image, a bench run, darks, a saved Sky night) is one row in runs, with its inputs and
results as JSON; every value a run measures is one row in run_values, so the Trends tab (M5) can plot any value
over time and trace it back to its run. SHOBS-P's on-sky log files are recorded in onsky_files when FLUX reads them,
so no night is counted twice.

The schema has a version (PRAGMA user_version); a newer FLUX adds tables or columns and never drops data.
Version 2 (FLUX 0.5) adds runs.removed: a run taken off the Trends tab is only marked (it leaves the list and the
trend plots, and can be put back), so a log once read is never read again by mistake and nothing is lost.
Version 3 (FLUX 1.4.0) adds runs.out: a night taken OUT of its profile. A run only taken off the trends before 1.4.0 still
counts in the profile, as it always did."""
from __future__ import annotations

import functools
import json
import os
import sqlite3
import time

import shobs_profile as sp

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key     TEXT UNIQUE,                 -- e.g. check-20261027-101530-3f2a, written into value records' "run"
    kind        TEXT NOT NULL,               -- check / bench / darks / onsky
    started     TEXT NOT NULL,               -- local ISO time with offset
    finished    TEXT,
    app         TEXT,                        -- "SHOBS-FLUX 0.1.0"
    camera_id   TEXT,
    system_id   TEXT,
    source      TEXT,                        -- the frame, folder or on-sky log the run read
    n_frames    INTEGER,
    status      TEXT,                        -- ok / warn / bad / failed
    summary     TEXT,                        -- JSON
    removed     INTEGER NOT NULL DEFAULT 0   -- 1 = taken off the History page (schema 2)
);
CREATE INDEX IF NOT EXISTS runs_by_camera ON runs(camera_id, started);
CREATE TABLE IF NOT EXISTS run_values (
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    profile_id  TEXT,
    key         TEXT NOT NULL,               -- e.g. gain_e_per_adu, bands.TG.zero_point
    channel     TEXT,                        -- R / G / B / L or a band, or NULL
    value       REAL,
    sigma       REAL,
    unit        TEXT,
    source      TEXT,
    date        TEXT
);
CREATE INDEX IF NOT EXISTS values_by_key ON run_values(profile_id, key, date);
CREATE TABLE IF NOT EXISTS onsky_files (
    path        TEXT PRIMARY KEY,
    size        INTEGER,
    mtime       REAL,
    read_at     TEXT,
    run_id      INTEGER REFERENCES runs(id)
);
"""


def _clean(v):
    """NaN / infinity → None, numpy scalars → plain numbers, so the stored JSON is strict."""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if hasattr(v, "item") and callable(v.item) and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except (TypeError, ValueError):
            return None
    if isinstance(v, float) and v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def db_path() -> str:
    return sp.runs_db_path()


def connect() -> sqlite3.Connection:
    """Open (and create or upgrade) the run database."""
    con = sqlite3.connect(db_path(), timeout=10)
    con.execute("PRAGMA foreign_keys = ON")
    ver = con.execute("PRAGMA user_version").fetchone()[0]
    if ver < SCHEMA_VERSION:
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute("PRAGMA table_info(runs)").fetchall()}
        for col in ("removed", "out"):                         # an older database: add the column, keep every row
            if col in cols:
                continue
            try:
                con.execute(f"ALTER TABLE runs ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:                   # another FLUX added it at the same moment
                if col not in {r[1] for r in con.execute("PRAGMA table_info(runs)").fetchall()}:
                    raise
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    return con


def new_run_key(kind: str) -> str:
    return f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(2).hex()}"


def record_run(kind: str, source: str, summary: dict, camera_id: str | None = None, system_id: str | None = None,
               n_frames: int | None = None, status: str = "ok", app: str = "", values: list | None = None,
               run_key: str | None = None) -> str | None:
    """Store one finished run (and its values: dicts with key, value, unit, source, and optionally channel, sigma,
    profile_id, date). Returns its run key, or None when the database could not be written (never raises)."""
    key = run_key or new_run_key(kind)
    now = sp.now_iso()
    if kind in ("onsky", "darks", "check") and isinstance(summary, dict) and "rules" not in summary:
        summary = dict(summary, rules=RULES_VERSION)          # judged by today's rules: never judged again for them
    try:
        con = connect()
        try:
            cur = con.execute(
                "INSERT INTO runs (run_key, kind, started, finished, app, camera_id, system_id, source, n_frames, "
                "status, summary) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (key, kind, now, now, app, camera_id, system_id, source, n_frames, status,
                 json.dumps(_clean(summary), ensure_ascii=False, default=str, allow_nan=False)))
            rid = cur.lastrowid
            for v in values or []:
                con.execute("INSERT INTO run_values (run_id, profile_id, key, channel, value, sigma, unit, source, "
                            "date) VALUES (?,?,?,?,?,?,?,?,?)",
                            (rid, v.get("profile_id"), v["key"], v.get("channel"), _clean(v.get("value")),
                             _clean(v.get("sigma")),
                             v.get("unit"), v.get("source"), v.get("date") or now[:10]))
            con.commit()
        finally:
            con.close()
        return key
    except (sqlite3.Error, OSError, KeyError, ValueError, TypeError):
        return None


def onsky_file_known(path: str, size: int, mtime: float) -> bool:
    """True when this on-sky log, at this size and modification time, is already in the history (a log SHOBS-P has
    written again since counts as new). Never raises (False when the database cannot be read)."""
    try:
        con = connect()
        try:
            row = con.execute("SELECT size, mtime FROM onsky_files WHERE path = ?",
                              (os.path.normcase(os.path.abspath(path)),)).fetchone()
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return False
    return row is not None and row[0] == int(size) and row[1] is not None and abs(float(row[1]) - float(mtime)) < 1e-3


def mark_onsky_file(path: str, size: int, mtime: float, run_key: str | None = None) -> bool:
    """Remember that this on-sky log (at this size and modification time) is in the history, with the runs.id of the
    run that recorded it. Returns False when the database could not be written (never raises)."""
    try:
        con = connect()
        try:
            rid = None
            if run_key:
                row = con.execute("SELECT id FROM runs WHERE run_key = ?", (run_key,)).fetchone()
                rid = row[0] if row else None
            con.execute("INSERT OR REPLACE INTO onsky_files (path, size, mtime, read_at, run_id) VALUES (?,?,?,?,?)",
                        (os.path.normcase(os.path.abspath(path)), int(size), float(mtime), sp.now_iso(), rid))
            con.commit()
        finally:
            con.close()
        return True
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return False


def recent_runs(limit: int = 50, kind: str | None = None, removed: bool = False) -> list[dict]:
    """The newest runs first. removed=True also lists the runs taken off the Trends tab."""
    try:
        con = connect()
        try:
            con.row_factory = sqlite3.Row
            where = [] if removed else ["removed = 0"]
            if kind:
                where.append("kind = ?")
            q = "SELECT * FROM runs" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
            rows = con.execute(q, ((kind, limit) if kind else (limit,))).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return []


STATUS_ICON = {"bad": "✖", "warn": "⚠", "ok": "✔"}


def status_text(row: dict) -> str:
    """The History list's Status column for one run: the worst finding in a few words ("✖ sky over half the linear
    range", "⚠ gain is a guess", "read-noise-limited": notes carry no icon), or for older runs without it
    the status word with its icon."""
    status = row.get("status") or ""
    try:
        summary = json.loads(row.get("summary") or "{}")
    except (TypeError, ValueError):
        summary = {}
    worst = summary.get("worst") if isinstance(summary, dict) else None
    if isinstance(worst, str) and worst.strip():
        if worst.strip() == "⚠ read-noise-limited":     # 1.3.0 (FLUX-8): logged by an older FLUX, a plain note now
            return "read-noise-limited"
        return worst.strip()
    if (row.get("kind") == "check" and isinstance(summary, dict) and "worst" not in summary and "sky" in summary
            and "kind" not in summary):
        # a check run logged before FLUX said why (0.1): the reason from its stored numbers, by today's rules
        st, why = _check_verdict(summary, row.get("camera_id"))
        return why or f"{STATUS_ICON.get(st, '')} {st}".strip()
    icon = STATUS_ICON.get(status, "")
    return f"{icon} {status}".strip()


def values_for(keys: tuple, profile_ids: list | None = None, limit: int = 2000) -> list[dict]:
    """Measured values from earlier runs (newest first): key, channel, value, sigma, unit, date, profile_id, and the
    run's run_key, kind and started time. profile_ids: only those camera profiles (None: all)."""
    if not keys:
        return []
    try:
        con = connect()
        try:
            con.row_factory = sqlite3.Row
            q = ("SELECT v.key, v.channel, v.value, v.sigma, v.unit, v.date, v.profile_id, r.run_key, r.kind, "
                 "r.started FROM run_values v JOIN runs r ON r.id = v.run_id WHERE r.removed = 0 AND v.key IN (" +
                 ",".join("?" * len(keys)) + ")")
            args = list(keys)
            if profile_ids is not None:
                if not profile_ids:
                    return []
                q += " AND v.profile_id IN (" + ",".join("?" * len(profile_ids)) + ")"
                args += list(profile_ids)
            q += " ORDER BY r.id DESC LIMIT ?"
            args.append(limit)
            return [dict(r) for r in con.execute(q, args).fetchall()]
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return []


# ---- the Trends tab (0.5): setups, trend series, removing a run ----------------------------------------------------

# What each value is called on the Trends tab and in the system report, in the order the drop-down lists them.
VALUE_WORDS = {
    "bands.zero_point": "Zero point at airmass 1",
    "bands.zero_point_at_x": "Zero point at the night's airmass",
    "bands.zero_point_low_scale": "Zero point, older logs (flat left out: too faint)",
    "bands.extinction_k": "Extinction k",
    "bands.fwhm_in_focus": "Seeing in focus (FWHM)",
    "bands.fwhm_defocus": "Star size defocused (FWHM)",
    "bands.fwhm_imaging": "Seeing, imaging focus",
    "bands.sky_brightness": "Sky brightness",
    "bands.scintillation_cy": "Scintillation C_Y",
    "cadence.overhead_s": "Time lost between frames",
    "cadence.interval_s": "Time between frame starts",
    "gain_e_per_adu": "Gain",
    "read_noise_e": "Read noise",
    "full_well_e": "Full well",
    "linear_limit_adu": "Linear limit",
    "bias_level_adu": "Bias level",
    "exposure_offset_s": "Exposure-timing offset",
    "dark_current_e_per_px_s": "Dark current",
    "hot_pixel_ppm": "Hot pixels",
    "glow_e_per_px_s": "Edge glow",
}
# How a stored unit is written on the Trends tab and the report ('' = no unit worth showing).
UNIT_WORDS = {"e-": "e⁻", "e": "e⁻", "e-/ADU": "e⁻/ADU", "e-/px/s": "e⁻/px/s", "arcsec": "″", "″": "″",
              "mag for 1 e-/s": "mag, 1 e⁻/s", "mag/arcsec2": "mag/″²", "mag/airmass": "mag/airmass",
              "Young C_Y": "", "ADU": "ADU", "s": "s", "ppm": "ppm"}
# Units that are the same thing written two ways (→ the first), and the ones a point can be converted from.
UNIT_ALIAS = {"e": "e-", "e⁻": "e-", "″": "arcsec", "e/ADU": "e-/ADU", "e/px/s": "e-/px/s"}
UNIT_CONVERT = {("ms", "s"): 1e-3, ("s", "ms"): 1e3, ("arcmin", "arcsec"): 60.0, ("arcsec", "arcmin"): 1 / 60.0}


def unit_words(unit: str | None) -> str:
    """'e-' → 'e⁻', 'arcsec' → '″', 'mag for 1 e-/s' → 'mag, 1 e⁻/s'; an unknown unit as it is."""
    u = str(unit or "").strip()
    return UNIT_WORDS.get(u, u)


def axis_label(key: str, unit: str | None) -> str:
    """The trend plot's y-axis: '<Value name> (<unit>)', e.g. 'Read noise (e⁻)', 'Seeing in focus, FWHM (″)'."""
    words = VALUE_WORDS.get(key, key).replace(" (FWHM)", ", FWHM")
    u = unit_words(unit)
    return f"{words} ({u})" if u else words


def unify_units(points: list[dict]) -> tuple[list[dict], str, str]:
    """(points, unit, note): every point in one unit. Points written in an alias of the most common unit are taken
    as they are; ones in a unit that converts (ms → s) are converted; any other is left out, and note says so (the
    axis is never labeled with a unit some points are not in)."""
    if not points:
        return [], "", ""
    from collections import Counter

    def norm(u):
        u = str(u or "").strip()
        return UNIT_ALIAS.get(u, u)
    counts = Counter(norm(p.get("unit")) for p in points)
    unit = counts.most_common(1)[0][0]
    if len(counts) == 1:
        return points, points[0].get("unit") or "", ""
    out, dropped = [], Counter()
    for p in points:
        u = norm(p.get("unit"))
        if u == unit:
            out.append(p)
        elif (u, unit) in UNIT_CONVERT:
            f = UNIT_CONVERT[(u, unit)]
            q = dict(p, value=p["value"] * f, unit=unit,
                     sigma=None if p.get("sigma") is None else p["sigma"] * f)
            out.append(q)
        else:
            dropped[u or "no unit"] += 1
    note = ""
    if dropped:
        n = sum(dropped.values())
        note = (f"⚠ {n} point{'s' if n != 1 else ''} left out: recorded in "
                + ", ".join(unit_words(u) or u for u in dropped) + f", not {unit_words(unit) or unit}.")
    return out, unit, note


SYSTEM_KINDS = ("onsky",)              # one row per night; "sky" runs are the combined values a save wrote
CAMERA_KINDS = ("bench", "darks")


def value_words(key: str, channel: str | None = None) -> str:
    """'Zero point at airmass 1 (green (TG))', 'Read noise (R)', 'Dark current (-10 °C)'."""
    import onsky
    words = VALUE_WORDS.get(key, key)
    if not channel:
        return words
    ch = str(channel)
    if ch.endswith("C") and ch[:-1].lstrip("-").replace(".", "", 1).isdigit():
        import display                 # 1.3.0 (FLUX-15): shown in the Temperatures choice (the key stays '-10C')
        return f"{words} ({display.temp(float(ch[:-1]))})"
    return f"{words} ({onsky.BAND_WORDS.get(ch, ch)})"


def parse_system_id(pid: str | None):
    """'ioptron-14-rc-2903mm__zwo…' → ('ioptron-14-rc', 2903.0, 'zwo…'); anything else → (None, None, None)."""
    import re
    m = re.match(r"^(.*?)-(\d+(?:\.\d+)?)mm__(.+)$", str(pid or ""))
    if not m:
        return None, None, None
    return m.group(1), float(m.group(2)), m.group(3)


def same_system(a: str | None, b: str | None, tolerance: float = 0.03) -> bool:
    """Two system ids for the same setup: the same camera id and focal lengths within 3 % (the telescope's name is
    not compared: a night saved before the name was typed, or under an old name, still belongs to the setup)."""
    if not a or not b:
        return False
    if a == b:
        return True
    _ta, fa, ca = parse_system_id(a)
    _tb, fb, cb = parse_system_id(b)
    if ca is None or cb is None or ca != cb or not fa or not fb:
        return False
    return abs(fa - fb) <= tolerance * max(fa, fb)


def is_zero_focal(sid: str | None) -> bool:
    """A system id made without a focal length (no FOCALLEN in the headers): '<telescope>-0mm__<camera>'."""
    _t, f, c = parse_system_id(sid)
    return c is not None and not f


def focal_setups(cam: str, ids: list | None = None) -> list[str]:
    """The setups (one id per telescope, focal lengths within 3 % joined) this camera has WITH a focal length: from
    the saved system profiles and the run history (ids: these instead)."""
    if ids is None:
        ids = [os.path.basename(p)[:-5] for p in sp.list_profiles("systems")]
        ids += [r["system_id"] for r in _rows("SELECT DISTINCT system_id FROM runs WHERE system_id IS NOT NULL AND "
                                             "removed = 0")]
    out: list[str] = []
    for sid in ids:
        _t, f, c = parse_system_id(sid)
        if c != cam or not f:
            continue
        if not any(same_system(sid, o) for o in out):
            out.append(sid)
    return out


def joins_setup(row_sid: str | None, setup_id: str, _cache: dict | None = None) -> str:
    """Why a night recorded without a focal length belongs to this setup: '' when it does not. It joins the setup of
    the same camera when that camera has exactly ONE setup with a focal length (and no saved profile of its own
    without one); with two or more it stays a setup of its own (FLUX cannot tell which telescope it was)."""
    if not is_zero_focal(row_sid) or is_zero_focal(setup_id):
        return ""
    _t, _f, cam = parse_system_id(row_sid)
    _t2, _f2, cam2 = parse_system_id(setup_id)
    if cam != cam2:
        return ""
    cache = _cache if _cache is not None else {}
    if cam not in cache:
        own0 = any(is_zero_focal(os.path.basename(p)[:-5]) and parse_system_id(os.path.basename(p)[:-5])[2] == cam
                   for p in sp.list_profiles("systems"))
        cache[cam] = [] if own0 else focal_setups(cam)
    homes = cache[cam]
    if len(homes) == 1 and same_system(homes[0], setup_id):
        return "no focal length in its headers: joined to this setup, the only one for this camera"
    return ""


def _rows(q: str, args=()) -> list[dict]:
    try:
        con = connect()
        try:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(q, args).fetchall()]
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return []


def setups() -> list[dict]:
    """Every setup the Trends tab can show: each saved system and camera profile, and any setup the run history
    knows without a profile. [{"kind": "system"|"camera", "id", "words", "path" or None}], systems first."""
    out: list[dict] = []
    seen_sys: list[str] = []
    for path in sp.list_profiles("systems"):
        try:
            doc = sp.load(path)
        except sp.ProfileError:
            continue
        pid = doc.get("profile_id") or os.path.basename(path)[:-5]
        tel = doc.get("telescope") or {}
        cam = doc.get("camera_profile") or ""
        words = f"{tel.get('name') or pid.split('__')[0]} + {cam.split('__')[0]}"
        if tel.get("focal_mm"):
            words += f" ({tel['focal_mm']:g} mm)"
        out.append({"kind": "system", "id": pid, "words": words, "path": path})
        seen_sys.append(pid)
    run_ids = [r["system_id"] for r in _rows("SELECT DISTINCT system_id FROM runs WHERE system_id IS NOT NULL AND "
                                             "removed = 0")]
    cache: dict = {}
    for sid in sorted(run_ids, key=is_zero_focal):             # setups with a focal length first
        if sid and is_zero_focal(sid) and any(joins_setup(sid, s, cache) for s in seen_sys):
            continue                                            # joined to its camera's one setup
        if sid and not any(same_system(sid, s) for s in seen_sys):
            _t, f, _c = parse_system_id(sid)
            note = "no profile saved" + ("; no focal length in the headers" if not f else "")
            out.append({"kind": "system", "id": sid, "words": f"{sid} ({note})", "path": None})
            seen_sys.append(sid)
    seen_cam = []
    for path in sp.list_profiles("cameras"):
        pid = os.path.basename(path)[:-5]
        out.append({"kind": "camera", "id": pid, "words": f"Camera {pid}", "path": path})
        seen_cam.append(pid)
    for r in _rows("SELECT DISTINCT camera_id FROM runs WHERE camera_id IS NOT NULL AND removed = 0 AND kind IN "
                   "('check', 'bench', 'darks')"):
        cid = r["camera_id"]
        if cid and cid not in seen_cam:
            out.append({"kind": "camera", "id": cid, "words": f"Camera {cid} (no profile saved)", "path": None})
            seen_cam.append(cid)
    return out


def _setup_rows(kind: str, sid: str, include_removed: bool = False) -> list[dict]:
    """Every value row of one setup with its run (newest run first)."""
    kinds = SYSTEM_KINDS if kind == "system" else CAMERA_KINDS
    q = ("SELECT v.key, v.channel, v.value, v.sigma, v.unit, v.source, v.date, v.profile_id, r.run_key, r.kind, "
         "r.started, r.source AS run_source, r.status, r.system_id, r.camera_id, r.summary, r.removed, r.app "
         "FROM run_values v JOIN runs r ON r.id = v.run_id WHERE r.kind IN (" + ",".join("?" * len(kinds)) + ")")
    args: list = list(kinds)
    if not include_removed:
        q += " AND r.removed = 0"
    q += " ORDER BY r.id DESC"
    rows = _rows(q, args)
    if kind == "system":
        cache: dict = {}
        out = []
        for r in rows:
            rs = r.get("system_id") or r.get("profile_id")
            if same_system(rs, sid):
                out.append(r)
            else:
                why = joins_setup(rs, sid, cache)
                if why:
                    out.append(dict(r, joined=why))
        return out
    return [r for r in rows if (r.get("profile_id") or r.get("camera_id")) == sid]


def available(kind: str, sid: str, only=None) -> list[tuple]:
    """The values one setup has a trend for: [(key, channel, words, n points)], in VALUE_WORDS order."""
    count: dict = {}
    for r in series_points(kind, sid, only=only):
        count[(r["key"], r["channel"])] = count.get((r["key"], r["channel"]), 0) + 1
    order = list(VALUE_WORDS)
    return sorted(((k, c, value_words(k, c), n) for (k, c), n in count.items()),
                  key=lambda t: (order.index(t[0]) if t[0] in order else 99, str(t[1] or "")))


def _night_of(row) -> str:
    """The date a point is plotted at: the night for on-sky rows, the run's (or its data's) date otherwise."""
    d = str(row.get("date") or row.get("started") or "")[:10]
    return d


def series_points(kind: str, sid: str, key: str | None = None, channel: str | None = "*", date_from: str = "",
                  date_to: str = "", include_removed: bool = False, only=None) -> list[dict]:
    """The points of one setup's trends, oldest first: date, value, sigma, unit, key, channel, run_key, kind, started,
    target (on-sky nights), photometric, removed. key / channel narrow it (channel "*" = any). One point per night,
    value and band: when a night was read more than once (a re-run, or the same log after SHOBS-P wrote it again) the
    newest run counts. Dates are YYYY-MM-DD and inclusive. only: these runs (run keys) alone."""
    out: dict = {}
    rows = _setup_rows(kind, sid, include_removed)
    rows.sort(key=lambda r: bool(r.get("removed")))        # stable: live rows (newest first) before removed ones
    for r in rows:
        if only is not None and r["run_key"] not in only:
            continue
        if key is not None and r["key"] != key:
            continue
        if channel != "*" and (r["channel"] or None) != (channel or None):
            continue
        if r.get("value") is None:
            continue
        day = _night_of(r)
        if date_from and day < date_from or date_to and day > date_to:
            continue
        try:
            summ = json.loads(r.get("summary") or "{}")
        except (TypeError, ValueError):
            summ = {}
        if not isinstance(summ, dict):
            summ = {}
        ident = (day, r["key"], r["channel"], summ.get("defocus") or "") if r["kind"] == "onsky" else \
            (r["run_key"], r["key"], r["channel"])
        if ident in out:                               # rows come newest run first: the first one seen counts
            continue
        out[ident] = {"date": day, "value": r["value"], "sigma": r.get("sigma"), "unit": r.get("unit") or "",
                      "key": r["key"], "channel": r["channel"], "run_key": r["run_key"], "kind": r["kind"],
                      "started": r["started"], "target": summ.get("target") or "",
                      "photometric": summ.get("photometric"), "marginal": summ.get("marginal"),
                      "too_short": bool(summ["too_short"]) if "too_short" in summ else       # runs saved before it was kept
                      "too short to judge" in str(summ.get("worst") or "").lower(),
                      "defocus": summ.get("defocus") or "", "source_path": r.get("run_source") or "",
                      "removed": bool(r.get("removed")), "value_source": r.get("source") or "",
                      "judged_by": judged_by(r) if r["kind"] == "onsky" else "",
                      "left_behind": left_behind(r) if r["kind"] == "onsky" else False,
                      "joined": r.get("joined") or ""}
    return sorted(out.values(), key=lambda p: (p["date"], p["started"] or ""))


def set_out(run_keys: list, out: bool = True) -> bool:
    """Mark nights as taken out of their profile (they leave the trends too), or put them back. False: not written."""
    try:
        con = connect()
        try:
            for k in run_keys:
                con.execute("UPDATE runs SET out = ?, removed = ? WHERE run_key = ?", (int(out), int(out), k))
            con.commit()
            return True
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return False


def set_removed(run_key: str, removed: bool = True) -> bool:
    """Take a run off the Trends tab (or put it back). Its rows stay in the database, and an on-sky log it read
    stays known, so the next Sky run does not read that night again. Returns False when it could not be written."""
    try:
        con = connect()
        try:
            cur = con.execute("UPDATE runs SET removed = ? WHERE run_key = ?", (1 if removed else 0, run_key))
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return False


def _saved_profiles_texts(sid: str) -> list[str]:
    """Every value's date and conditions in the system profiles of one setup: the current files and every revision
    kept in history/ (a revision's file name starts with "systems__")."""
    paths = list(sp.list_profiles("systems"))
    hdir = sp.sub_dir("history", make=False)
    if os.path.isdir(hdir):
        paths += sorted(os.path.join(hdir, n) for n in os.listdir(hdir) if n.startswith("systems__")
                        and n.endswith(".json"))
    out = []
    for path in paths:
        try:
            doc = sp.load(path)
        except sp.ProfileError:
            continue
        if doc.get("format") != sp.SYSTEM_FORMAT or not same_system(doc.get("profile_id"), sid):
            continue
        for _where, rec in sp.iter_records(doc):
            for k in ("date", "conditions"):
                if rec.get(k):
                    out.append(str(rec[k]))
    return out


def _names_night(text: str, night: str) -> bool:
    """A value's date or conditions names a night: the date itself, or a range "A to B" that holds it."""
    import re
    if night in text:
        return True
    for a, b in re.findall(r"(\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})", text):
        if a <= night <= b:
            return True
    return False


def unsaved_folder_runs() -> list[dict]:
    """On-sky runs FLUX 0.5.0 recorded for a folder of lights at Run time and that were never saved: the source is a
    FLUX folder log (its file name holds "__flux-") and no system profile of the same setup, current or any
    revision, has a value whose date or conditions names that run's night. [{"id", "run_key", "night", "log"}]."""
    import re
    rows = _rows("SELECT id, run_key, system_id, source, summary FROM runs WHERE kind = 'onsky' AND removed = 0")
    texts: dict = {}
    out = []
    for r in rows:
        log = re.split(r"[\\/]", str(r.get("source") or ""))[-1]
        if "__flux-" not in log.lower():
            continue
        try:
            summ = json.loads(r.get("summary") or "{}")
        except (TypeError, ValueError):
            summ = {}
        night = str((summ if isinstance(summ, dict) else {}).get("night") or log[:10])
        sid = r.get("system_id") or ""
        if sid not in texts:
            texts[sid] = _saved_profiles_texts(sid) if sid else []
        if any(_names_night(t, night) for t in texts[sid]):
            continue
        out.append({"id": r["id"], "run_key": r["run_key"], "night": night, "log": log})
    return out


def remove_unsaved_folder_runs() -> list[dict]:
    """The 0.5.1 clean-up: mark every unsaved folder run removed (nothing is deleted; History can put one back).
    Returns (the runs marked, how many there were to mark)."""
    got = unsaved_folder_runs()
    return [r for r in got if set_removed(r["run_key"], True)], len(got)


# ---- judging older runs again by today's rules (0.5.1) ---------------------------------------------------------------
#
# A run's stored values are what the FLUX that logged it made of its data. When the rules change (0.4.1 made a
# drifting night "marginal"; 0.5 judges a lone night's focus against the setup's own seeing), the Trends tab would
# keep showing the old verdicts. rejudge() reads every run logged before RULES_VERSION again:
#   on-sky nights  their log (still under ~/.shobs/onsky) goes through today's onsky engine with the rest of its
#                  setup's nights, exactly as Add data reads them; the run's values are REPLACED by the fresh ones
#                  and the old values and summary are kept in the run's summary under "before_rejudge" (traceable).
#                  When the log is gone the stored values stay, and their points say "judged by FLUX <version>".
#   dark runs      gain the read noise their summary measured (read_noise_e, source "darks").
#   check runs     logged without a reason (FLUX 0.1) get one from their stored numbers.
# A run judged again carries "rules": RULES_VERSION in its summary; raising RULES_VERSION makes it happen again.

RULES_VERSION = "1.1.0"
# 0.5.2: SHOBS-P 2.3.0 logs (format 2) carry their own electron scale; a zero point from an older log (flat factor
#        left out, ~0.4 mag too faint on an OSC) is kept as bands.zero_point_low_scale, never in the zero point trend.
# 1.1.0: nights judged in photometric stretches (GitHub #5): a night with cloud or dew in part of it gives the zero
#        point and extinction of its clear stretches; a cloudy night is a plain note, not a ⚠. Every system profile
#        with on-sky values is then learned again from its setup's logs and saved as a NEW revision (relearn_profiles;
#        the one before stays in history/, so Roll back on the Systems page puts it back).


def _version(text) -> tuple | None:
    """'SHOBS-FLUX 0.4.0' / '0.4.1' → (0, 4, 1); anything else (a test's 'test') → None."""
    import re
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(text or ""))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def _summary(row) -> dict:
    try:
        s = json.loads(row.get("summary") or "{}")
    except (TypeError, ValueError):
        s = {}
    return s if isinstance(s, dict) else {}


def _camera_now(camera_id: str, cache: dict | None = None) -> dict | None:
    """The camera profile a night of this camera is scaled with now: its own, or the merged name's."""
    if cache is not None and camera_id in cache:
        return cache[camera_id]
    try:
        import systems
        doc = systems.camera_profile_for(camera_id)
    except Exception:
        doc = None
    if cache is not None:
        cache[camera_id] = doc
    return doc


def _stamp(when) -> str:
    """A local ISO time, or a run key ("sky-20261229-123312-5ca9"), as "YYYYMMDDHHMMSS"."""
    import re
    text = str(when or "")
    m = re.search(r"(\d{8})-(\d{6})", text)
    return m[1] + m[2] if m else re.sub(r"\D", "", text[:19]).ljust(14, "0")


@functools.lru_cache(maxsize=256)
def _old_revision(path: str) -> dict | None:
    """A file of the history folder (they never change)."""
    try:
        return sp.load(path)
    except sp.ProfileError:
        return None


def _camera_then(cam: dict | None, when) -> dict | None:
    """The revision of a camera profile that was in use at that time (from the history folder); None when there was none."""
    import re
    if not cam:
        return None
    at, then, later = _stamp(when), cam, []
    for path in sp.history_of("cameras", str(cam.get("profile_id") or "")):
        m = re.search(r"__rev\d+__(\d{8})-(\d{6})", os.path.basename(path))
        if m and m[1] + m[2] > at:
            later.append((m[1] + m[2], path))
    if later:                                                  # the first one replaced after that time
        then = _old_revision(min(later)[1])
    if _stamp((then or cam).get("created")) > at:
        return None
    if then is None or _stamp(then.get("updated")) > at:       # the one of that time is damaged or gone from the folder: a
        days = [str((sp.camera_value(cam, "gain_e_per_adu", ch)[1] or {}).get("date") or "")[:10]        # gain set on that
                for ch in (None, "R", "G", "B")]                                                         # day or later
        return None if re.sub(r"\D", "", max(days)) >= at[:8] else cam                                   # is another one
    return then


def mark_of(mark, band: str, cam: dict | None, when) -> dict:
    """What values were judged with: the mark they carry, or, for those saved before 1.4.0 kept one, the camera profile of
    that time and the thin cloud limit every filter had then."""
    import onsky
    if isinstance(mark, dict):
        return mark
    return dict(onsky.judged_with(band, onsky.gains_of(_camera_then(cam, when))), thin_cloud=onsky.CIRRUS_MAG)


def moved_on(mark, band: str, cam: dict | None, when) -> bool:
    """1.4.0: these values were worked out with another camera gain than the camera profile holds now, or another thin
    cloud limit. when: the time they were worked out."""
    import onsky
    return mark_of(mark, band, cam, when) != onsky.judged_with(band, onsky.gains_of(cam))


def _night_moved_on(row, s: dict, cache: dict) -> bool:
    return moved_on(s.get("judged_with"), str(s.get("band") or ""), _camera_now(row.get("camera_id") or "", cache),
                    row.get("started"))


def _log_stamp(row) -> list:
    """[size, time] of a night's log; [] when it is gone."""
    path = _find_log(row)
    try:
        st = os.stat(path) if path else None
    except OSError:
        st = None
    return [st.st_size, round(st.st_mtime, 3)] if st else []


def _failed_mark(row, s: dict, cache: dict) -> dict:
    """What a night that could not be judged again (its log is gone) remembers, so that it is not tried at every look."""
    import onsky
    return onsky.judged_with(s.get("band"), onsky.gains_of(_camera_now(row.get("camera_id") or "", cache)))


def marks_now(doc: dict) -> dict:
    """{filter: what its values would be judged with today} for a system profile."""
    import onsky
    gains = onsky.gains_of(_camera_now(str(doc.get("camera_profile") or "")))
    return {b: onsky.judged_with(b, gains) for b in doc.get("bands") or {}}


def left_behind(row) -> bool:
    """A night that could not be judged again when the camera's gain or a limit changed: its log is gone or damaged, so
    its values still stand on the earlier ones."""
    s = _summary(row)
    return bool(s.get("judged_failed")) and _night_moved_on(row, s, {})


def judged_by(row) -> str:
    """'' when the run's values follow today's rules; else the FLUX version whose rules they follow ('0.4.0')."""
    s = _summary(row)
    if _version(s.get("rules")) is not None and _version(s["rules"]) >= _version(RULES_VERSION):
        return ""
    v = _version(row.get("app"))
    if v is None or v >= _version(RULES_VERSION):
        return ""
    return ".".join(str(x) for x in v)


def stale_runs() -> list[dict]:
    """The runs logged before today's rules that rejudge() would look at (cheap: no file is read)."""
    rows = _rows("SELECT * FROM runs WHERE kind IN ('onsky', 'darks', 'check') AND removed = 0 ORDER BY id")
    out = []
    cams: dict = {}
    moved = set()
    for r in rows:
        s = _summary(r)
        if r["kind"] == "onsky" and _night_moved_on(r, s, cams):
            if s.get("judged_failed") != _failed_mark(r, s, cams) or \
                    (_find_log(r) and s.get("judged_failed_log") != _log_stamp(r)):
                out.append(r)
            moved.add(r["id"])
    for r in rows:
        if r["id"] in moved or not judged_by(r):
            continue
        s = _summary(r)
        if r["kind"] == "check" and (s.get("worst") is not None or "kind" in s or "sky" not in s):
            continue                                   # already says why, or a calibration frame
        if r["kind"] == "onsky" and s.get("rejudge_failed") == RULES_VERSION:
            continue                                   # its log was gone last time: looked for again below
        out.append(r)
    # on-sky runs whose log was gone last time: only when the log has come back
    for r in rows:
        s = _summary(r)
        if r["id"] not in moved and r["kind"] == "onsky" and judged_by(r) \
                and s.get("rejudge_failed") == RULES_VERSION and _find_log(r):
            out.append(r)
    return out


def _basename(path: str) -> str:
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1]


def _find_log(row) -> str | None:
    """The on-sky log a run read: its own path when it is still there, else the same file name in the on-sky folder
    (a data folder copied from another computer, or a path written on Windows)."""
    src = row.get("source") or ""
    if src and os.path.isfile(src):
        return src
    name = _basename(src) or _basename(_summary(row).get("log") or "")
    if not name:
        return None
    p = os.path.join(sp.onsky_dir(make=False), name)
    return p if os.path.isfile(p) else None


def _check_verdict(s: dict, camera_id: str | None) -> tuple[str, str]:
    """(status, worst) for a check run logged without a reason, from its stored numbers (today's rules where the
    numbers allow: a few saturated field stars are a ⚠ note, not a ✖). "Read-noise-limited" uses the camera
    profile's read noise as it is today, not what was known when the frame was checked."""
    found: list[tuple[str, str]] = []
    n_stars = s.get("n_stars")
    if n_stars == 0:
        found.append(("bad", "no stars found"))
    sky = s.get("sky") if isinstance(s.get("sky"), dict) else {}
    bias, lin = sp._finite(s.get("bias_adu")), sp._finite(s.get("linear_limit"))
    adus = [sp._finite(c.get("adu")) for c in sky.values() if isinstance(c, dict)]
    adus = [a for a in adus if a is not None]
    if adus and bias is not None and lin and lin > bias:
        frac = (max(adus) - bias) / (lin - bias)
        if frac > 0.5:
            found.append(("bad", "sky over half the linear range"))
        elif frac > 0.25:
            found.append(("info", f"sky {frac:.0%} of the linear range"))
    if s.get("gain_source") == "estimate":
        found.append(("warn", "gain is a guess"))
    es = [sp._finite(c.get("e")) for c in sky.values() if isinstance(c, dict)]
    es = [e for e in es if e is not None]
    rn = None
    if camera_id and es:
        cam = sp.find_camera_profile(camera_id)
        rn, _rec = sp.camera_value(cam, "read_noise_e") if cam else (None, None)
        rn = sp._finite(rn)
    if rn and es and min(es) / (rn * rn) < 3:
        found.append(("info", "read-noise-limited"))      # 1.3.0 (FLUX-8): a plain note, not a ⚠
    n_sat, n_lin = s.get("n_saturated_stars") or 0, s.get("n_over_linear") or 0
    if n_sat:
        found.append(("warn", f"{n_sat} field star{'s' if n_sat != 1 else ''} saturated"))
    if n_lin:
        found.append(("info", f"{n_lin} field star{'s' if n_lin != 1 else ''} over the linear limit"))
    for kind, icon in (("bad", "✖ "), ("warn", "⚠ ")):
        words = [w for k, w in found if k == kind]
        if words:
            return kind, icon + "; ".join(words[:2])
    info = [w for k, w in found if k == "info"]
    return "ok", (info[0] if info else "")


def _tel_numbers(cam: str, focal, profile: dict | None) -> tuple:
    """(aperture mm, site elevation m) for a setup: the on-sky Telescope boxes saved for it, else the profile's
    aperture (the elevation is then not known)."""
    ap = el = None
    try:
        import settings
        prefs = settings.load()
        for e in prefs.get("sky_telescopes") or []:
            if not isinstance(e, dict) or e.get("camera_id") != cam:
                continue
            a, b = sp._finite(e.get("focal")), sp._finite(focal)
            if (not a and not b) or (a and b and abs(a - b) <= 0.03 * max(a, b)):
                ap, el = sp._finite(e.get("aperture_mm")), sp._finite(e.get("elevation_m"))
                break
    except Exception:
        pass
    if ap is None:
        ap = sp._finite(((profile or {}).get("telescope") or {}).get("aperture_mm"))
    return ap, el


def _night_status(r) -> str:
    """ok / warn / bad for one night, as Add data records it (1.3.0, FLUX-11: from onsky.py, no Tk)."""
    import onsky
    return onsky.night_status(r)


def _ds_focal(ds):
    return sp._finite(ds.setup.get("focal_header_mm")) or sp._finite(ds.setup.get("focal_mm"))


def _same_setup(a, b) -> bool:
    if a.camera_id != b.camera_id:
        return False
    fa, fb = _ds_focal(a), _ds_focal(b)
    if not fa or not fb:
        return not fa and not fb
    return abs(fa - fb) <= 0.03 * max(fa, fb)


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def rejudge(step=None) -> dict:
    """Judge every run logged before RULES_VERSION again (see above). Returns {"onsky": n judged again, "kept": n
    on-sky runs whose log is gone, "darks": n, "check": n}. Never raises for one bad run (it is left as it was)."""
    import onsky
    out = {"onsky": 0, "kept": 0, "darks": 0, "check": 0}
    stale = stale_runs()
    if not stale:
        return out
    updates: list[tuple] = []                  # (run id, status or None, summary, values or None)
    # ---- check and dark runs: from their stored numbers
    for r in stale:
        s = _summary(r)
        if r["kind"] == "check":
            status, worst = _check_verdict(s, r.get("camera_id"))
            s2 = dict(s, worst=worst or None, rules=RULES_VERSION, status_before_rejudge=r.get("status"))
            updates.append((r["id"], status, s2, None))
            out["check"] += 1
        elif r["kind"] == "darks":
            rn = sp._finite(s.get("read_noise_e"))
            add = None
            if rn is not None:
                have = _rows("SELECT key, date FROM run_values WHERE run_id = ?", (r["id"],))
                if not any(h["key"] == "read_noise_e" for h in have):
                    day = next((h["date"] for h in have if h.get("date")), None) or str(r.get("started") or "")[:10]
                    add = [{"key": "read_noise_e", "value": rn, "sigma": None, "unit": "e-", "source": "darks",
                            "channel": None, "profile_id": r.get("camera_id"), "date": day}]
            updates.append((r["id"], None, dict(s, rules=RULES_VERSION), ("add", add or [])))
            out["darks"] += 1
    # ---- on-sky nights: their logs through today's engine, setup by setup
    sky_runs = [r for r in stale if r["kind"] == "onsky"]
    if sky_runs:
        if step:
            step(f"Judging {len(sky_runs)} saved night{'s' if len(sky_runs) != 1 else ''} again")
        try:                                       # as Add data: folder-run logs never saved are not context nights
            import settings
            skip = {str(n).lower() for n in (settings.load().get("sky_scratch_logs") or [])}
        except Exception:
            skip = set()
        cams: dict = {}
        all_logs, _bad = onsky.read_logs([p for p in onsky.log_files(sp.onsky_dir(make=False))
                                          if os.path.basename(p).lower() not in skip], lambda c: _camera_now(c, cams))
        by_path = {_norm(d.path): d for d in all_logs}
        cache: dict = {}

        def failed(r, s) -> None:
            new = dict(s, rejudge_failed=RULES_VERSION)
            if _night_moved_on(r, s, cams):
                new["judged_failed"], new["judged_failed_log"] = _failed_mark(r, s, cams), _log_stamp(r)
            if new != s:
                updates.append((r["id"], None, new, None))
        for r in sky_runs:
            s = _summary(r)
            path = _find_log(r)
            ds = None
            if path:
                ds = by_path.get(_norm(path))
                if ds is None:
                    got, _b = onsky.read_logs([path], lambda c: _camera_now(c, cams))
                    ds = got[0] if got else None
            if ds is None:
                out["kept"] += 1
                failed(r, s)
                continue
            try:
                res = _judge_night(ds, all_logs, r, cache)
            except Exception as exc:                      # a damaged log never stops the others
                try:
                    import settings
                    settings.log(f"re-judging run {r.get('run_key')} failed: {exc!r}")
                except Exception:
                    pass
                res = None
            if res is None:
                out["kept"] += 1
                failed(r, s)
                continue
            sid = r.get("system_id") or ""
            old_vals = _rows("SELECT key, channel, value, sigma, unit, source, date FROM run_values WHERE run_id = ?",
                             (r["id"],))
            new_vals = onsky.night_values(res, sid)
            if res.cy != res.cy and not cache.get(("tel", ds.camera_id, _ds_focal(ds)), (None, None))[1]:
                # no site elevation known here: keep the scintillation the night was given when it was logged
                new_vals += [dict(v, profile_id=sid) for v in old_vals if v["key"] == "bands.scintillation_cy"]
            s2 = onsky.night_summary(res)
            s2["rules"] = RULES_VERSION
            s2["before_rejudge"] = {"app": r.get("app"), "status": r.get("status"),
                                    "summary": {k: v for k, v in s.items() if k != "before_rejudge"},
                                    "values": old_vals}
            updates.append((r["id"], _night_status(res), s2, ("replace", new_vals)))
            out["onsky"] += 1
    _write_updates(updates)
    return out


def _judge_night(ds, all_logs: list, row: dict, cache: dict):
    """The NightResult for one night's dataset judged with the rest of its setup (newest log per night, the setup's
    system profile), as Add data would today."""
    import onsky
    setup = [d for d in all_logs if _same_setup(d, ds)]
    if not any(d is ds for d in setup):
        setup.append(ds)
    kept, _replaced = onsky.newest_per_night(setup)
    if not any(d is ds for d in kept):                 # an older log of a re-run night: judged in its twin's place
        setup = [d for d in setup if d.key != ds.key] + [ds]
    sid = row.get("system_id") or ""
    prof = None
    p = sp.profile_path("systems", sid, make=False) if sid else ""
    if p and os.path.exists(p):
        try:
            prof = sp.load(p)
        except sp.ProfileError:
            prof = None
    if prof is None:
        try:
            prof = sp.find_system_profile(ds.camera_id, _ds_focal(ds))
        except Exception:
            prof = None
    tel_key = ("tel", ds.camera_id, _ds_focal(ds))
    if tel_key not in cache:
        cache[tel_key] = _tel_numbers(ds.camera_id, _ds_focal(ds), prof)
    ap, el = cache[tel_key]
    key = (tuple(sorted(_norm(d.path) for d in setup)), sid)
    if key not in cache:
        cache[key] = onsky.run_all(setup, prof, ap, el)
    summ = cache[key]
    me = _norm(ds.path)
    return next((n for n in summ.nights if _norm(n.ds.path) == me), None)


def _write_updates(updates: list) -> None:
    if not updates:
        return
    try:
        con = connect()
        try:
            for rid, status, summ, vals in updates:
                js = json.dumps(_clean(summ), ensure_ascii=False, default=str, allow_nan=False)
                if status is None:
                    con.execute("UPDATE runs SET summary = ? WHERE id = ?", (js, rid))
                else:
                    con.execute("UPDATE runs SET summary = ?, status = ? WHERE id = ?", (js, status, rid))
                if vals:
                    how, rows = vals
                    if how == "replace":
                        con.execute("DELETE FROM run_values WHERE run_id = ?", (rid,))
                    for v in rows:
                        con.execute("INSERT INTO run_values (run_id, profile_id, key, channel, value, sigma, unit, "
                                    "source, date) VALUES (?,?,?,?,?,?,?,?,?)",
                                    (rid, v.get("profile_id"), v["key"], v.get("channel"), _clean(v.get("value")),
                                     _clean(v.get("sigma")), v.get("unit"), v.get("source"), v.get("date")))
                con.commit()                           # one run at a time: a run is never half judged
        finally:
            con.close()
    except (sqlite3.Error, OSError, TypeError, ValueError) as exc:   # runs already written stay written
        try:
            import settings
            settings.log(f"re-judge write failed (later runs left as they were): {exc!r}")
        except Exception:
            pass


CSV_COLUMNS = ("date", "value", "sigma", "unit", "value_name", "band_or_channel", "target", "photometric", "run",
               "kind", "recorded", "judged_by")


def write_csv(path: str, points: list[dict], setup_words: str, version: str) -> None:
    """The plotted points as CSV, with a comment line saying what, for which setup, and when it was made (DTG)."""
    import csv
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(f"# {setup_words}\n# Created {dtg()} by SHOBS-FLUX {version}\n")
        w = csv.writer(fh)
        w.writerow(CSV_COLUMNS)
        for p in points:
            w.writerow([p["date"], f"{p['value']:.6g}", "" if p.get("sigma") is None else f"{p['sigma']:.4g}",
                        p.get("unit") or "", VALUE_WORDS.get(p["key"], p["key"]), p.get("channel") or "",
                        p.get("target") or "", "" if p.get("photometric") is None else
                        ("marginal" if p.get("marginal") else ("yes" if p["photometric"] else "no")),
                        p.get("run_key") or "", p.get("kind") or "", p.get("started") or "",
                        f"FLUX {p['judged_by']}" if p.get("judged_by") else
                        "an earlier camera gain or limit" if p.get("left_behind") else ""])


def dtg(when=None) -> str:
    """A military Date Time Group, Zulu, as SHOBS-P stamps its files: "010345Z NOV 26"."""
    from datetime import datetime, timezone
    now = when or datetime.now(timezone.utc)
    month = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")[now.month - 1]
    return now.strftime("%d%H%MZ ") + f"{month} {now:%y}"            # month in English whatever Windows' language


# ---- the system profiles learned again by today's rules (1.1.0) --------------------------------------------------------

def _onsky_profile(doc) -> bool:
    """A system profile holding values its on-sky nights measured."""
    for recs in ((doc or {}).get("bands") or {}).values():
        for key in ("zero_point", "extinction_k", "fwhm_in_focus", "sky_brightness"):
            if (recs or {}).get(key, {}).get("source") == "measured":
                return True
    return False


_lost_once: dict = {}                           # {profile with a lost night: the onsky folder's files when it was tried}


def _onsky_names() -> frozenset:
    try:
        return frozenset(os.listdir(sp.onsky_dir(make=False)))
    except OSError:
        return frozenset()


def relearn_needed() -> list[str]:
    """The system profiles (paths) whose on-sky values were learned before RULES_VERSION, or with another camera gain than
    the camera profile holds now (cheap: profiles only)."""
    out = []
    names = _onsky_names() if _lost_once else None
    import instrument
    for path in instrument.own_profiles("systems"):           # never a stray copy: it would be saved over the real one
        try:
            doc = sp.load(path)
        except sp.ProfileError:
            continue
        if doc.get("format") != sp.SYSTEM_FORMAT or not _onsky_profile(doc):
            continue
        if ((doc.get("learning") or {}).get("rules") != RULES_VERSION or _gain_moved(doc)) and \
                (names is None or _lost_once.get(_norm(path)) != names):
            out.append(path)
    return out


def _learned_when(doc: dict, recs: dict) -> str:
    """When a filter's sky values were worked out: the run that did it (a typed value saves the profile without it)."""
    for key in ("zero_point", "extinction_k", "fwhm_in_focus", "sky_brightness"):
        r = recs.get(key)
        if isinstance(r, dict) and r.get("source") == "measured" and r.get("run"):
            return str(r["run"])
    return str(doc.get("updated") or "")


def _marks_then(doc: dict) -> dict:
    """{filter: judged_with} for every filter with measured sky values, worked out for a profile saved before 1.4.0."""
    import onsky
    cam = _camera_now(str(doc.get("camera_profile") or ""))
    marks = onsky.marks_of(doc)
    return {b: mark_of(marks.get(b), b, cam, _learned_when(doc, recs)) for b, recs in (doc.get("bands") or {}).items()
            if _onsky_profile({"bands": {b: recs}})}


def _gain_moved(doc: dict) -> bool:
    now, then = marks_now(doc), _marks_then(doc)
    tried = (doc.get("learning") or {}).get("judged_tried") or {}
    return any(m != now[b] and tried.get(b) != now[b] for b, m in then.items())


def relearn_profiles(step=None) -> list[dict]:
    """Learn every system profile that needs it again from the saved nights of its setup's on-sky logs, as the on-sky Run
    and Save would today, and save each as a new revision (values you typed are kept; the revision before is kept in
    history/ for Roll back). A profile whose logs are all gone only gets its rules mark. Returns [{"profile",
    "revision", "nights", "changes"}]. Never raises for one profile (it is left as it was)."""
    import onsky
    paths = relearn_needed()
    if not paths:
        return []
    try:
        import settings
        written_by = settings.WRITTEN_BY
        skip = {str(n).lower() for n in (settings.load().get("sky_scratch_logs") or [])}
    except Exception:
        written_by, skip = "SHOBS-FLUX", set()
    # 1.4.0: each profile from its OWN saved nights, never one still waiting, one taken out or another telescope's. (A
    # history that names no on-sky file at all is from a FLUX before 0.4.1: every log of the setup counts, as it did.)
    import systems
    try:
        built = systems.build(systems.LogIndex().read(skip)[0], skip=skip)
    except systems.HistoryError:                          # tried again next start; the profiles stay as they are
        return []
    homes = {_norm(st.system_path): (s, st) for s in built for st in s.settings if st.system_path}
    old_way = not _rows("SELECT 1 FROM onsky_files LIMIT 1")
    all_logs = onsky.read_logs([p for p in onsky.log_files(sp.onsky_dir(make=False))
                                if os.path.basename(p).lower() not in skip])[0] if old_way else []
    out = []
    for path in paths:
        try:
            old = sp.load(path)
            pid = old.get("profile_id") or ""
            cam = old.get("camera_profile") or ""
            tel = old.get("telescope") or {}
            focal = sp._finite(tel.get("focal_header")) or sp._finite(tel.get("focal_mm"))
            mine = [d for d in all_logs if d.camera_id == cam and _ds_focal(d) and focal
                    and abs(_ds_focal(d) - focal) <= 0.03 * max(_ds_focal(d), focal)]
            if not mine and not focal:
                mine = [d for d in all_logs if d.camera_id == cam and not _ds_focal(d)]
            home, st = homes.get(_norm(path), (None, None))
            if not old_way and st is not None and st.now_under:        # its nights count under the newer name: left alone
                mine = []
            elif not old_way and st is not None and st.lost():         # no mark: tried again when the folder changes
                _lost_once[_norm(path)] = _onsky_names()
                out.append({"profile": pid, "revision": old.get("revision"), "nights": 0, "changes": 0,
                            "lost": len(st.lost())})
                continue
            elif not old_way and st is not None:
                mine = onsky.read_logs(st.logs(), home.camera_doc)[0]
            doc = dict(old)
            nights = 0
            changes = 0
            run_key = None
            if mine:
                if step:
                    step(f"Learning system profile {pid} again ({len(mine)} logs)")
                ap, el = _tel_numbers(cam, focal, old)
                ref = dict(old, learning=dict(old.get("learning") or {}, judged_with=_marks_then(old)))
                summ = onsky.run_all(mine, ref, ap, el)
                changes = len(onsky.changes_for(summ, old))
                run_key = new_run_key("sky")
                doc = onsky.apply_to_profile(summ, old, written_by, run_key, keep_user=True)
                nights = len({r.ds.night for r in summ.nights})
            doc = dict(doc)
            learning = dict(doc.get("learning") or {})
            learning["rules"] = RULES_VERSION
            learning["rejudged"] = {"rules": RULES_VERSION, "on": sp.now_iso(), "from_revision": old.get("revision"),
                                    "why": ("nights judged in photometric stretches (SHOBS-FLUX 1.1.0, GitHub #5)"
                                            if (old.get("learning") or {}).get("rules") != RULES_VERSION else
                                            "the camera's gain or the thin cloud limit changed (SHOBS-FLUX 1.4.0)")}
            # once is enough: a filter none of these nights gives, or a merged camera with a gain of its own, cannot come
            # to today's mark, and must not be tried at every look
            learning["judged_tried"] = marks_now(doc)
            doc["learning"] = learning
            if sp.load(path).get("revision") != old.get("revision"):     # saved meanwhile (a typed value, a night taken
                out.append({"profile": pid, "revision": old.get("revision"), "nights": 0, "changes": 0,      # out): that
                            "again": True})                              # one is kept, and learned at the next look
                continue
            sp.save_profile(doc, written_by)
            new = sp.load(path)
            if mine:
                try:
                    import onsky as _onsky              # 1.3.0 (FLUX-11): no Tk page module here
                    record_run("sky", sp.onsky_dir(make=False), _onsky.sky_summary(summ), camera_id=cam,
                               system_id=pid, n_frames=sum(r.n_frames for r in summ.nights),
                               status=_onsky.sky_status(summ), app=written_by,
                               values=_onsky.sky_values(summ, pid), run_key=run_key)
                except Exception as exc:             # the profile is saved; only its history line is missing
                    try:
                        import settings
                        settings.log(f"re-learned profile {pid}: history line not written ({exc!r})")
                    except Exception:
                        pass
            out.append({"profile": pid, "revision": new.get("revision"), "nights": nights, "changes": changes})
        except Exception as exc:
            try:
                import settings
                settings.log(f"learning system profile {path} again failed (left as it was): {exc!r}")
            except Exception:
                pass
    return out
