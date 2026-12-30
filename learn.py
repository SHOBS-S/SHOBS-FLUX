"""Add data's engine (1.4.0): what a few new nights would change in ONE setting of ONE system, and saving them.

A Batch is one system + one gain, offset and binning, with the nights being added. read() loads the logs of the nights
already saved for that setting and of the new ones; learn() works out the profile's sky values from the saved nights plus
the new ones still ticked; table() is "Now" beside "With these nights"; save() writes the profile (the old revision is
kept), then puts the ticked nights in the run history. A night that is waiting but not ticked is never read into it.
No Tk: read(), learn() and save() run in a worker thread or a test."""
from __future__ import annotations

import math
import os
from collections import Counter
from dataclasses import dataclass, field

import history
import instrument
import onsky
import settings
import shobs_profile as sp
import sky_words
import systems


class LearnError(Exception):
    """Why these nights cannot be added (a plain sentence)."""


@dataclass
class NewSystem:
    """The boxes of the New system window."""
    name: str = ""                          # what FLUX calls it
    telescope: str = ""                     # the telescope alone: SHOBS-SCHED finds the profile by it
    aperture_mm: float | None = None
    focal_mm: float | None = None
    camera: str = ""
    pixel_um: float | None = None
    gain: float | None = None               # typed (None = what the header says)
    read_noise: float | None = None
    linear_limit: float | None = None
    elevation_m: float | None = None


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(p))


def new_camera_doc(setup: dict, box: NewSystem | None = None) -> dict:
    """A starting camera profile for a setting FLUX has none for: the header's and spec's values, and yours typed in the
    New system window (source "user"). Not saved here."""
    key = dict(setup)
    key.setdefault("e_per_adu", setup.get("e_per_adu_header"))
    key.setdefault("binning", setup.get("camera_binning"))
    cam_id = setup.get("camera_id") or sp.camera_id(setup.get("instrume"), setup.get("gain_setting"),
                                                    setup.get("offset"), setup.get("camera_binning") or 1)
    key["camera_id"] = cam_id
    if box and box.pixel_um:
        key["pixel_um"] = box.pixel_um
    step = sp._finite(setup.get("adu_step")) or 1            # a 12- or 14-bit camera's file steps by 16 or 4
    cam = instrument.camera_in_use(key, adu_step=int(step))
    doc = instrument.starting_camera_profile(cam, {}, settings.WRITTEN_BY)
    doc["profile_id"] = cam_id
    today = sp.now_iso()[:10]
    if box:
        for name, value, unit in (("gain_e_per_adu", box.gain, "e-/ADU"), ("read_noise_e", box.read_noise, "e-"),
                                  ("linear_limit_adu", box.linear_limit, "ADU")):
            if value is not None:
                doc["values"][name] = sp.record(value, unit, "user", date=today, note="typed when the system was added")
    sp.rederive(doc)
    return doc


@dataclass
class Batch:
    system: systems.System
    camera_id: str                              # the setting's own camera id (its profile's, when it has one)
    nights: list                                # systems.Night, being added
    setting: systems.Setting | None = None      # the saved setting they go into (None: a new one)
    box: NewSystem | None = None                # a system FLUX has nothing saved for
    extra: list = field(default_factory=list)   # [(log, path it will get)]: a folder of lights, still in memory
    lines: list = field(default_factory=list)   # a folder of lights' own findings
    left_out: set = field(default_factory=set)  # paths of nights unticked on What will change
    old: dict | None = None                     # the system profile now
    camera_doc: dict | None = None              # a camera profile this save will make
    datasets: list = field(default_factory=list)
    bad: list = field(default_factory=list)
    summary: object = None
    saved: bool = False
    unread: int = 0                             # saved nights whose log would not read this time
    tel_row: dict | None = None                 # what the window keeps in its settings after a save

    # ---- words
    @property
    def words(self) -> str:
        return f"{self.name} › {self.setting.words if self.setting else systems.setting_words(self.camera_id)}"

    @property
    def name(self) -> str:
        return (self.box.name if self.box and self.box.name else "") or self.system.name

    @property
    def new_system(self) -> bool:
        return not self.system.known

    # ---- reading
    def _camera(self, cam_id: str):
        doc = self.system.camera_doc(cam_id)
        return doc if doc is not None else self.camera_doc

    def read(self, step=None) -> None:
        self.old = self.setting.system_doc if self.setting else None
        saved = self.setting.logs() if self.setting else []
        if self.system.camera_doc(self.camera_id) is None:
            path = sp.profile_path("cameras", self.camera_id, make=False)
            if os.path.exists(path):                           # never learned with guessed numbers, never replaced
                raise LearnError(f"the camera profile {path} is there but cannot be read: fix or move it first")
            setup = (self.nights[0].setup if self.nights else (self.extra[0][0].get("setup") or {}))
            self.camera_doc = new_camera_doc(dict(setup, camera_id=self.camera_id), self.box)
        self.datasets, self.bad, self.unread = [], [], 0
        paths = list(dict.fromkeys(saved + [n.path for n in self.nights]))
        for i, p in enumerate(paths):
            if step:
                step(f"Reading night {i + 1} of {len(paths)}")
            got, bad = onsky.read_logs([p], self._camera)
            self.datasets += got
            self.bad += bad
            self.unread += bool(bad and p in saved)
        for doc, path in self.extra:
            self.datasets.append(onsky.load_dataset(doc, self._camera, path=path))
        if not self._new_sets():
            why = f": {self.bad[0][1]}" if self.bad else ""
            raise LearnError(f"none of these nights can be learned from{why}")

    def _new_paths(self) -> set:
        return {_norm(n.path) for n in self.nights} | {_norm(p) for _d, p in self.extra}

    def _new_sets(self) -> list:
        new = self._new_paths()
        return [d for d in self.datasets if _norm(d.path) in new]

    def ticked(self) -> list:
        out = {_norm(p) for p in self.left_out}
        return [d for d in self._new_sets() if _norm(d.path) not in out]

    def tick(self, path: str, on: bool) -> None:
        self.left_out = {p for p in self.left_out if _norm(p) != _norm(path)} | (set() if on else {path})

    def short(self) -> int:
        """How many nights the profile rests on now that are not there to be read: their logs were moved, deleted or
        damaged, or the run history does not know them. Saving would quietly give up what they measured."""
        if not self.old:
            return 0
        new = {(d.night, onsky.name_key(d.target), d.band, d.camera_id) for d in self.ticked()}
        lost = len({n.key for n in self.setting.lost()} - new) + self.unread
        fresh = self._new_paths()
        for band in {d.band for d in self.ticked()}:
            had = self.setting.rests_on(band)
            have = {d.night for d in self.datasets if d.band == band and _norm(d.path) not in fresh}
            have |= {d.night for d in self.ticked() if d.band == band and self.setting.names(d.night)}     # reduced again
            have |= {n.key[0] for n in self.setting.saved if n.key[2] == band and n.out}       # taken out on purpose
            lost = max(lost, had - len(have))
        return lost

    # ---- learning
    def telescope_numbers(self) -> tuple:
        """(aperture mm, site elevation m)."""
        focal = focal_of(self.datasets)
        ap, el = telescope_numbers(self.system, self.camera_id, focal, self.old)
        if self.box:
            ap = self.box.aperture_mm if self.box.aperture_mm else ap
            el = self.box.elevation_m if self.box.elevation_m is not None else el
        return ap, el

    def learn(self, step=None):
        """The setting's sky values from the saved nights and the ticked new ones (None when no new one is ticked)."""
        use = self.ticked()
        if not use:
            self.summary = None
            return None
        new = self._new_paths()
        ap, el = self.telescope_numbers()
        self.summary = onsky.run_all([d for d in self.datasets if _norm(d.path) not in new] + use, self.old, ap, el,
                                     step)
        return self.summary

    def results(self) -> dict:
        """{path: NightResult} of the new nights in the last learn()."""
        new = self._new_paths()
        return {_norm(r.ds.path): r for r in (self.summary.nights if self.summary else []) if _norm(r.ds.path) in new}

    def table(self) -> list[dict]:
        """[{"filter", "key", "label", "now", "new", "nd", "unit", "source"}] with the value records: every sky value
        these nights measure, filter by filter, the ones a run between frames gives last."""
        if self.summary is None:
            return []
        bands, cad = onsky.measured_records(self.summary)
        added = {d.band for d in self.ticked()}
        rows = []

        def add(band, key, label, unit, nd, now, new):
            now = now if sp.is_record(now) and sp.value_of(now) is not None else None
            rows.append({"filter": band, "key": key, "label": label, "unit": unit, "nd": nd, "now": now, "new": new})
        for band in sorted(bands):
            if band not in added:
                continue                                       # a filter none of these nights is in does not change
            have = ((self.old or {}).get("bands") or {}).get(band) or {}
            for key, rec in bands[band].items():
                label, unit, nd = onsky.LABELS.get(key, (key, "", 3))
                if key == "fwhm_defocus":
                    for dk, dr in rec.items():
                        words = "Seeing, defocused" + ("" if dk == "defocused" else " " + dk.replace(" steps", ""))
                        add(band, f"{key}.{dk}", words, unit, nd, (have.get(key) or {}).get(dk), dr)
                else:
                    add(band, key, label, unit, nd, have.get(key), rec)
        for key, rec in cad.items():
            label, unit, nd = onsky.LABELS.get(key, (key, "", 3))
            add("", key, label, unit, nd, ((self.old or {}).get("cadence") or {}).get(key), rec)
        return rows

    def findings(self) -> list[tuple[str, str]]:
        """What FLUX has to say about the numbers as a whole: [(kind, line)] ("warn" needs a look)."""
        s = self.summary
        if s is None:
            return []
        out = list(s.lines)
        for band in sorted({d.band for d in self.ticked()} & set(s.bands)):
            b = s.bands[band]
            if b.zp_scale_inexact_only and math.isfinite(b.zp1):
                out.append(("warn", f"⚠ The {systems.filter_words(band)} zero point rests only on logs whose electron scale is not the real one "
                                    "(older SHOBS-P logs leave out the master flat: up to ~0.4 mag too faint on a color "
                                    "camera). Reduce a photometric night again in SHOBS-P 2.3.0 or later before saving."))
            if "(two nights)" in b.zp_out:
                out.append(("warn", f"⚠ {systems.filter_words(band)}: {b.zp_out['(two nights)']}."))
        for path, why in self.bad:
            out.append(("warn", f"⚠ {os.path.basename(path)} was not read: {why}."))
        return out

    def night_words(self, r) -> str:
        """What became of one new night: its worst finding, why its zero point was set aside, or 'used'."""
        worst = onsky.night_summary(r)["worst"]
        b = self.summary.bands.get(r.ds.band)
        why = (b.zp_out.get(f"{r.ds.night} {r.ds.target}") or b.zp_out.get(r.ds.night)) if b else None
        if worst:
            return worst
        if why and r.photometric:
            return ("⚠ " if why.startswith("disagrees") else "") + f"its zero point is set aside: {why}"
        return "used"

    def typed(self) -> list[str]:
        """The values you typed yourself that these nights would replace."""
        return [r["label"] for r in self.table() if r["now"] and r["now"].get("source") == "user"]

    # ---- saving
    def profile_id(self) -> str:
        if self.old:
            return self.old["profile_id"]
        focal = (self.box.focal_mm if self.box else None) or focal_of(self.datasets)
        return sp.system_id(self.telescope_name(), focal, self.camera_id)

    def telescope_name(self) -> str:
        """The name in the profile (SHOBS-SCHED finds the profile by it): this profile's, else the system's other
        profiles', so every gain of one telescope carries one name, else what the New system window says. Never
        FLUX's own name for the system."""
        for doc in [self.old] + [s.system_doc for s in self.system.settings]:
            name = ((doc or {}).get("telescope") or {}).get("name")
            if name:
                return name
        if self.box and self.box.telescope:
            return self.box.telescope
        raise LearnError("this system has no telescope name yet: go Back and read its nights again, and FLUX asks for it")

    def save(self, keep_user: bool = False) -> dict:
        """Write the profile(s), then the run history. Returns {"path", "revision", "nights"}. LearnError when nothing
        could be saved; the text says when only the history is missing."""
        s = self.summary
        use = self.ticked()
        if s is None or not use:
            raise LearnError("no night is ticked")
        if self.saved:
            raise LearnError("these nights are already saved")
        focal = (self.box.focal_mm if self.box else None) or focal_of(self.datasets)
        ap, el = self.telescope_numbers()
        newest = max(use, key=lambda d: (d.night, d.written))
        tel = {"name": self.telescope_name(), "aperture_mm": ap, "focal_mm": round(focal) if focal else None,
               "focal_header": sp._finite(newest.setup.get("focal_header_mm")),
               "telescop_header": newest.setup.get("telescop_header")}
        pid = self.profile_id()
        target = sp.profile_path("systems", pid, make=False)
        if self.old is None and os.path.exists(target):
            try:
                sp.load(target)
            except sp.ProfileError as exc:
                raise LearnError(f"the system profile {pid} cannot be read ({exc}), so it was not replaced") from None
            raise LearnError("this system was saved meanwhile (another FLUX window?): go Back and read its nights again")
        if self.old is not None:                               # another window saved it since: never written over
            try:
                now = sp.load(target)
            except sp.ProfileError as exc:
                raise LearnError(f"the system profile {pid} cannot be read any more ({exc}), so it was not replaced") \
                    from None
            if now.get("revision") != self.old.get("revision"):
                raise LearnError("this system was saved again since these nights were read: go Back and read them again")
        run_key = history.new_run_key("sky")
        doc = onsky.apply_to_profile(s, self.old, settings.WRITTEN_BY, run_key, keep_user, system_id=pid,
                                     cam_id=self.camera_id, telescope=tel, setup=newest.setup)
        doc["profile_id"] = pid
        shown = {d.band for d in use}                          # only the filters What will change showed are written
        was = (self.old or {}).get("bands") or {}
        doc["bands"] = {b: (recs if b in shown else was[b]) for b, recs in doc["bands"].items() if b in shown or b in was}
        marks, old_marks = onsky.marks_of(doc), onsky.marks_of(self.old)       # a filter left as it was keeps its mark
        doc["learning"]["judged_with"] = {b: m for b, m in {**old_marks, **{b: marks[b] for b in shown if b in marks}}.items()
                                          if b in doc["bands"]}
        try:
            path = sp.save_profile(doc, settings.WRITTEN_BY)
        except (sp.ProfileError, OSError) as exc:
            raise LearnError(f"the profile could not be saved ({exc})") from None
        self.saved = True
        problems = []
        try:                                                   # after the system profile: never a camera left alone
            if self.camera_doc is not None and not os.path.exists(
                    sp.profile_path("cameras", self.camera_doc["profile_id"], make=False)):
                sp.save_profile(self.camera_doc, settings.WRITTEN_BY)
        except (sp.ProfileError, OSError) as exc:
            problems.append(f"the camera's starting numbers could not be saved ({exc})")
        self.tel_row = {"camera_id": self.camera_id, "focal": focal, "name": self.telescope_name(), "aperture_mm": ap,
                        "elevation_m": el}
        if self.box:
            try:
                systems.adopt(self.system, self.box.name, focal)
            except (systems.RegistryError, OSError) as exc:
                problems.append(f"its name could not be kept ({exc})")
        lost = self._write_logs()
        if lost:
            problems.append(lost)
        done = self._record(use, pid)
        history.record_run("sky", newest.path, onsky.sky_summary(s), camera_id=self.camera_id, system_id=pid,
                           n_frames=sum(r.n_frames for r in s.nights), status=onsky.sky_status(s),
                           app=settings.WRITTEN_BY, run_key=run_key,
                           values=[v for v in onsky.sky_values(s, pid) if not v.get("channel") or v["channel"] in shown])
        settings.log(f"{done} night(s) added to {path} (run {run_key})")
        if done < len(use) and not lost:
            problems.append(f"{len(use) - done} of its nights could not be written in the run history (is another FLUX "
                            "open?), so they still show as waiting")
        if problems:
            raise LearnError("the sky numbers are saved, but " + "; ".join(problems))
        return {"path": path, "revision": sp.load(path).get("revision"), "nights": done}

    def _write_logs(self) -> str:
        """A folder of lights' log is written only now; '' or what went wrong."""
        ticked = {_norm(d.path) for d in self.ticked()}
        for doc, path in self.extra:
            if _norm(path) not in ticked:
                continue
            try:
                import sky_folder
                new = sky_folder.save_log(doc)
            except Exception as exc:                           # noqa: BLE001 - said, never lost
                settings.log(f"folder log write failed: {exc!r}")
                return f"the night's log could not be written ({exc}), so the night is not in the run history"
            for d in self.datasets:
                if _norm(d.path) == _norm(path):
                    d.path = new
        return ""

    def _record(self, use: list, pid: str) -> int:
        n = 0
        by_ds = {id(r.ds): r for r in self.summary.nights}
        for ds in use:
            r = by_ds.get(id(ds))
            try:
                st = os.stat(ds.path)
            except OSError:
                continue
            if r is None:
                continue
            key = history.record_run("onsky", ds.path, onsky.night_summary(r), camera_id=ds.camera_id, system_id=pid,
                                     n_frames=r.n_frames, status=onsky.night_status(r), app=settings.WRITTEN_BY,
                                     values=onsky.night_values(r, pid))
            if key and history.mark_onsky_file(ds.path, st.st_size, st.st_mtime, key):
                n += 1
        return n


def focal_of(datasets) -> float | None:
    f = sorted(x for x in (sp._finite(d.setup.get("focal_header_mm")) or sp._finite(d.setup.get("focal_mm"))
                           for d in datasets) if x)
    return f[len(f) // 2] if f else None


def batches(all_systems: list, ticked: list, boxes: dict | None = None) -> list[Batch]:
    """The ticked nights as Batches: one per system and setting, in the order the systems are listed. boxes: {system id:
    NewSystem} for the systems whose telescope FLUX does not know."""
    want = {_norm(n.path) for n in ticked}
    out = []
    for s in all_systems:
        groups: dict = {}
        for n in s.waiting:
            if _norm(n.path) in want:
                st = s.setting_for(n.camera_id, n.focal)
                groups.setdefault(id(st) if st else systems.split_camera_id(n.camera_id)[1:], (st, []))[1].append(n)
        for st, nights in groups.values():
            cam_id = st.camera_id if st else Counter(n.camera_id for n in nights).most_common(1)[0][0]
            out.append(Batch(s, cam_id, nights, st, (boxes or {}).get(s.id)))
    return out


def telescope_numbers(system, camera_id: str, focal, profile: dict | None) -> tuple:
    """(aperture mm, site elevation m) for a setting: what is kept for it, else for another gain of the same system, else
    SHOBS-P's settings when the telescope is yours (the names are the same)."""
    ap, el = history._tel_numbers(camera_id, focal, profile)
    for st in system.settings:
        if ap is not None and el is not None:
            break
        if st.system_doc:
            a, e = history._tel_numbers(st.camera_id, st.focal, st.system_doc)
            ap, el = (ap if ap is not None else a), (el if el is not None else e)
    if ap is None or el is None:
        own = sky_words.shobs_p_telescope()
        names = {sp.slug(((st.system_doc or {}).get("telescope") or {}).get("name")) for st in system.settings
                 if st.system_doc}
        if own.get("name") and sp.slug(own["name"]) in names:
            ap, el = (ap if ap is not None else own.get("aperture_mm")), (el if el is not None else own.get("elevation_m"))
    if el is None:
        el = systems.lco_elevation(camera_id)
    return ap, el


def keep_telescope(prefs: dict, row: dict) -> None:
    """Keep a setting's telescope numbers in FLUX's settings (never in a profile: the elevation is the site's). The
    window's thread does this."""
    rows = prefs.get("sky_telescopes")
    if not isinstance(rows, list):
        rows = prefs["sky_telescopes"] = []
    have = sky_words.tel_entry(rows, row["camera_id"], row["focal"])
    if have is None:
        have = {"camera_id": row["camera_id"], "focal": row["focal"]}
        rows.append(have)
    for k in ("name", "aperture_mm", "elevation_m"):
        if row.get(k) not in (None, ""):
            have[k] = row[k]


def set_telescope(system, name: str, aperture: float | None, elevation: float | None) -> list[dict]:
    """Your numbers for a system's telescope: the aperture goes into each profile with its name (a new revision), both into
    FLUX's settings. Returns the settings rows for keep_telescope(). They count from the next save on."""
    rows = []
    for st in system.settings:
        if not st.system_path or st.telescope != name:
            continue
        doc = sp.load(st.system_path)
        tel = dict(doc.get("telescope") or {})
        if aperture is not None and tel.get("aperture_mm") != aperture:
            tel["aperture_mm"] = aperture
            sp.save_profile(dict(doc, telescope=tel), settings.WRITTEN_BY)
        rows.append({"camera_id": st.camera_id, "focal": st.focal, "name": tel.get("name"), "aperture_mm": aperture,
                     "elevation_m": elevation})
    return rows


def value_words(rec, nd: int) -> str:
    v = sp.value_of(rec) if rec else None
    if v is None:
        return "—"
    sg = sp._finite(rec.get("sigma"))
    return f"{v:.{nd}f}" + (f" ± {sg:.{nd}f}" if sg is not None else "")


def change_words(row: dict) -> str:
    """'−0.002', 'none', or 'new'."""
    if not row["now"]:
        return "new"
    d = sp.value_of(row["new"]) - sp.value_of(row["now"])
    if not math.isfinite(d) or round(abs(d), row["nd"]) == 0:
        return "none"
    return f"{d:+.{row['nd']}f}".replace("-", "−")


def nights_words(row: dict) -> str:
    a, b = (row["now"] or {}).get("n"), row["new"].get("n")
    if row["key"] == "overhead_s":                             # its n counts frames, not nights
        return ""
    return f"{a} → {b}" if a is not None else str(b if b is not None else "")


def take_out(profile_id: str, run_key: str, revision, out: bool = True) -> dict:
    """Leave one saved night out of its profile (or put it back): the sky values are worked out again from the nights that
    stay, as a new revision. Every reduction of that night goes out with it. A measured value none of them gives goes; typed
    values stay. Everything is read again here, never taken from what a window showed. LearnError, with nothing changed,
    when it cannot be done."""
    infos, _bad = systems.LogIndex().read(systems.scratch_logs())
    found = next(((s, st) for s in systems.build(infos) for st in s.settings
                  if st.system_doc and st.system_doc.get("profile_id") == profile_id), None)
    if found is None:
        raise LearnError("there is no system profile to work out again")
    system, st = found
    if st.system_doc.get("revision") != revision:
        raise LearnError("this system was saved meanwhile (another FLUX window?): look at it again, then try once more")
    me = next((n for n in st.saved if n.run_key == run_key), None)
    if me is None:
        raise LearnError("this night is not one of the profile's")
    lost = [n for n in st.lost() if n.key != me.key]
    if lost:
        raise LearnError(f"{len(lost)} other saved night{'s have' if len(lost) != 1 else ' has'} no log that can be read, "
                         "so the profile cannot be worked out again without losing what they gave")
    if not out and not me.log:
        raise LearnError("this night's log is gone or cannot be read, so it cannot count again")
    mine = [n for n in st.saved if n.key == me.key and not n.out] if out else [me]
    stay = [n for n in st.saved if not n.out and n not in mine] + ([] if out else [me])
    data, bad = onsky.read_logs(list(dict.fromkeys(n.log for n in stay if n.log)), system.camera_doc)
    if bad:
        raise LearnError(f"{os.path.basename(bad[0][0])} cannot be read: {bad[0][1]}")
    ap, el = telescope_numbers(system, st.camera_id, st.focal, st.system_doc)
    s = onsky.run_all(data, st.system_doc, ap, el)
    key = history.new_run_key("sky")
    doc = onsky.apply_to_profile(s, st.system_doc, settings.WRITTEN_BY, key, keep_user=True)
    _forget(doc, *onsky.measured_records(s))
    if sp.load(st.system_path).get("revision") != revision:
        raise LearnError("this system was saved meanwhile (another FLUX window?): look at it again, then try once more")
    keys = [n.run_key for n in mine]
    if not history.set_out(keys, out):
        raise LearnError("the run history could not be written (is another FLUX open?)")
    try:
        path = sp.save_profile(doc, settings.WRITTEN_BY)
    except (sp.ProfileError, OSError) as exc:
        history.set_out(keys, not out)                         # as it was
        raise LearnError(f"the profile could not be saved ({exc}); nothing was changed") from None
    if data:
        history.record_run("sky", max(data, key=lambda d: (d.night, d.written)).path, onsky.sky_summary(s),
                           camera_id=st.camera_id, system_id=profile_id, n_frames=sum(r.n_frames for r in s.nights),
                           status=onsky.sky_status(s), app=settings.WRITTEN_BY, values=onsky.sky_values(s, profile_id),
                           run_key=key)
    settings.log(f"night {run_key} {'taken out of' if out else 'put back into'} {path}")
    return sp.load(path)


def _forget(doc: dict, bands: dict, cad: dict) -> None:
    """Drop the measured values no night gives any more; what you typed stays."""
    def gone(rec, name, have):
        return sp.is_record(rec) and rec.get("source") == "measured" and name not in have
    for band in list(doc.get("bands") or {}):
        slot, have = doc["bands"][band], bands.get(band) or {}
        for name in list(slot):
            if name == "fwhm_defocus" and not sp.is_record(slot[name]):
                slot[name] = {k: r for k, r in slot[name].items() if not gone(r, k, have.get(name) or {})}
                if not slot[name]:
                    del slot[name]
            elif gone(slot[name], name, have):
                del slot[name]
        if not slot:
            del doc["bands"][band]
    doc["cadence"] = {k: r for k, r in (doc.get("cadence") or {}).items() if not gone(r, k, cad)}
