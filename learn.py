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
    saved_paths: list = field(default_factory=list)
    box: NewSystem | None = None                # a system FLUX has nothing saved for
    extra: list = field(default_factory=list)   # [(log, path it will get)]: a folder of lights, still in memory
    lines: list = field(default_factory=list)   # a folder of lights' own findings
    left_out: set = field(default_factory=set)  # paths of nights unticked on What will change
    old: dict | None = None                     # the system profile now
    camera_doc: dict | None = None              # a camera profile this save will make
    datasets: list = field(default_factory=list)
    bad: list = field(default_factory=list)
    missing: int = 0
    summary: object = None
    saved: bool = False

    # ---- words
    @property
    def words(self) -> str:
        return f"{self.name} › {systems.setting_words(self.camera_id)}"

    @property
    def name(self) -> str:
        return (self.box.name if self.box and self.box.name else "") or self.system.name

    @property
    def new_system(self) -> bool:
        return not self.system.saved

    # ---- reading
    def _camera(self, cam_id: str):
        doc = self.system.camera_doc(cam_id)
        return doc if doc is not None else self.camera_doc

    def read(self, step=None) -> None:
        setting = self.system.setting(systems.split_camera_id(self.camera_id)[1:])
        self.old = setting.system_doc if setting else None
        if self.system.camera_doc(self.camera_id) is None:
            path = sp.profile_path("cameras", self.camera_id, make=False)
            if os.path.exists(path):                           # never learned with guessed numbers, never replaced
                raise LearnError(f"the camera profile {path} is there but cannot be read: fix or move it first")
            setup = (self.nights[0].setup if self.nights else (self.extra[0][0].get("setup") or {}))
            self.camera_doc = new_camera_doc(dict(setup, camera_id=self.camera_id), self.box)
        self.datasets, self.bad = [], []
        paths = list(dict.fromkeys(self.saved_paths + [n.path for n in self.nights]))
        for i, p in enumerate(paths):
            if step:
                step(f"Reading night {i + 1} of {len(paths)}")
            got, bad = onsky.read_logs([p], self._camera)
            self.datasets += got
            self.bad += bad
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

    # ---- learning
    def telescope_numbers(self) -> tuple:
        """(aperture mm, site elevation m): the New system window's, else what is kept for this setup, else the
        profile's aperture; for your own telescope, SHOBS-P's settings."""
        focal = focal_of(self.datasets)
        ap, el = history._tel_numbers(self.camera_id, focal, self.old)
        if ap is None or el is None:
            for other in {d.camera_id for d in self.datasets} - {self.camera_id}:       # a merged camera name's boxes
                a, e = history._tel_numbers(other, focal, None)
                ap, el = (ap if ap is not None else a), (el if el is not None else e)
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
                out.append(("warn", f"⚠ The {band} zero point rests only on logs whose electron scale is not the real one "
                                    "(older SHOBS-P logs leave out the master flat: up to ~0.4 mag too faint on a color "
                                    "camera). Reduce a photometric night again in SHOBS-P 2.3.0 or later before saving."))
            if "(two nights)" in b.zp_out:
                out.append(("warn", f"⚠ {band}: {b.zp_out['(two nights)']}."))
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
        """The name in the profile (SHOBS-SCHED finds the profile by it): the system's other profiles' first, so every
        gain of one telescope carries one name."""
        for s in self.system.settings:
            name = ((s.system_doc or {}).get("telescope") or {}).get("name")
            if name:
                return name
        return (self.box.telescope if self.box else "") or self.name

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
            raise LearnError(f"the system profile {pid} exists but cannot be read, so it was not replaced")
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
        try:
            if self.camera_doc is not None and not os.path.exists(
                    sp.profile_path("cameras", self.camera_doc["profile_id"], make=False)):
                sp.save_profile(self.camera_doc, settings.WRITTEN_BY)
            path = sp.save_profile(doc, settings.WRITTEN_BY)
        except (sp.ProfileError, OSError) as exc:
            raise LearnError(f"the profile could not be saved ({exc})") from None
        self.saved = True
        self._keep_telescope(ap, el, focal)
        if self.box:
            try:
                systems.adopt(self.system, self.box.name, focal)
            except (systems.RegistryError, OSError) as exc:
                settings.log(f"the name {self.box.name} was not kept: {exc!r}")
        problem = self._write_logs()
        done = self._record(use, pid)
        history.record_run("sky", newest.path, onsky.sky_summary(s), camera_id=self.camera_id, system_id=pid,
                           n_frames=sum(r.n_frames for r in s.nights), status=onsky.sky_status(s),
                           app=settings.WRITTEN_BY, values=onsky.sky_values(s, pid), run_key=run_key)
        settings.log(f"{done} night(s) added to {path} (run {run_key})")
        if problem or done < len(use):
            raise LearnError("the profile is saved, but " + (problem or f"{len(use) - done} of its nights could not be "
                             "written in the run history (is another FLUX open?), so they still show as waiting"))
        return {"path": path, "revision": sp.load(path).get("revision"), "nights": done}

    def _keep_telescope(self, aperture, elevation, focal) -> None:
        """What judging these nights again needs (the aperture and elevation for scintillation), per setup."""
        prefs = settings.load()
        rows = prefs.get("sky_telescopes")
        if not isinstance(rows, list):
            rows = prefs["sky_telescopes"] = []
        row = next((e for e in rows if isinstance(e, dict) and e.get("camera_id") == self.camera_id
                    and systems.same_focal(e.get("focal"), focal)), None)
        if row is None:
            row = {"camera_id": self.camera_id, "focal": focal}
            rows.append(row)
        for k, v in (("name", self.telescope_name()), ("aperture_mm", aperture), ("elevation_m", elevation)):
            if v not in (None, ""):
                row[k] = v
        settings.save(prefs)
        self.telescopes = rows                                 # the window's own copy of the settings takes these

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


def batches(all_systems: list, ticked: list, infos: list, boxes: dict | None = None) -> list[Batch]:
    """The ticked nights as Batches: one per system and setting, in the order the systems are listed. boxes: {system id:
    NewSystem} for the systems FLUX has nothing saved for."""
    want = {_norm(n.path) for n in ticked}
    out = []
    for s in all_systems:
        groups: dict = {}
        for n in s.waiting:
            if _norm(n.path) in want:
                groups.setdefault(n.setting, []).append(n)
        for key, nights in groups.items():
            st = s.setting(key)
            cam_id = st.camera_id if st else Counter(n.camera_id for n in nights).most_common(1)[0][0]
            b = Batch(s, cam_id, nights, systems.saved_logs(s, cam_id, infos), (boxes or {}).get(s.id))
            b.missing = systems.missing_logs(s, cam_id)
            out.append(b)
    return out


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


def take_out(system, camera_id: str, run_key: str, infos: list, out: bool = True) -> dict:
    """Leave one saved night out of its system's profile (or put it back): its run is marked, and the sky values are
    worked out again from the nights that stay, as a new revision. A measured value none of them gives goes; typed values
    stay. LearnError, with nothing changed, when it cannot be done."""
    st = system.setting(systems.split_camera_id(camera_id)[1:])
    if st is None or not st.system_doc:
        raise LearnError("there is no system profile to work out again")
    gone = systems.missing_logs(system, camera_id)
    if gone:
        raise LearnError(f"{gone} saved night{'s have' if gone != 1 else ' has'} no log left to read, so the profile "
                         "cannot be worked out again without losing what they gave")
    if not history.set_removed(run_key, out):
        raise LearnError("the run history could not be written (is another FLUX open?)")
    try:
        paths = systems.saved_logs(system, camera_id, infos)
        b = Batch(system, camera_id, [], paths, old=st.system_doc)
        data, _bad = onsky.read_logs(paths, b._camera)
        b.datasets = data
        ap, el = b.telescope_numbers() if data else (None, None)
        s = onsky.run_all(data, st.system_doc, ap, el)
        key = history.new_run_key("sky")
        doc = onsky.apply_to_profile(s, st.system_doc, settings.WRITTEN_BY, key, keep_user=True)
        bands, cad = onsky.measured_records(s)
        for band in list(doc.get("bands") or {}):
            slot = doc["bands"][band]
            for name in list(slot):
                have = (bands.get(band) or {}).get(name)
                if name == "fwhm_defocus" and isinstance(slot[name], dict):
                    for dk in [k for k, r in slot[name].items() if r.get("source") == "measured" and k not in (have or {})]:
                        del slot[name][dk]
                    if not slot[name]:
                        del slot[name]
                elif have is None and sp.is_record(slot[name]) and slot[name].get("source") == "measured":
                    del slot[name]
            if not slot:
                del doc["bands"][band]
        for name in [k for k, r in (doc.get("cadence") or {}).items()
                     if sp.is_record(r) and r.get("source") == "measured" and k not in cad]:
            del doc["cadence"][name]
        path = sp.save_profile(doc, settings.WRITTEN_BY)
        if data:
            history.record_run("sky", max(data, key=lambda d: (d.night, d.written)).path, onsky.sky_summary(s),
                               camera_id=camera_id, system_id=doc["profile_id"],
                               n_frames=sum(r.n_frames for r in s.nights), status=onsky.sky_status(s),
                               app=settings.WRITTEN_BY, values=onsky.sky_values(s, doc["profile_id"]), run_key=key)
    except Exception as exc:
        history.set_removed(run_key, not out)                  # as it was
        raise LearnError(f"the profile could not be worked out again ({exc}); nothing was changed") from exc
    settings.log(f"night {run_key} {'taken out of' if out else 'put back into'} {path}")
    return sp.load(path)
