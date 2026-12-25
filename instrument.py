"""The camera values SHOBS-FLUX uses for a frame, each with where it came from.

Order of trust, per value: a saved camera profile (measured or typed by you) → the frame's header (EGAIN) → the
manufacturer's spec read at the frame's gain setting → a plain estimate. Every value keeps its source tag
(measured / header / spec / estimate / user / derived / none), so the Check image page can say which numbers are
measured and which are still guesses. Nothing here writes a file; starting_camera_profile() builds a profile you
can save."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import shobs_profile as sp

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BUILTIN_SPECS = os.path.join(APP_DIR, "builtin_specs")
_LCO_QHY600 = re.compile(r"^sq\d{1,3}-[a-z]{3}-0m4-\d")          # LCO's 0.4 m cameras: "sq41 ELP 0m4-15"

# what the Check image page shows, in its order: key → (label, unit)
CAMERA_KEYS = {
    "gain_e_per_adu": ("Gain", "e-/ADU"),
    "read_noise_e": ("Read noise", "e-"),
    "full_well_e": ("Full well", "e-"),
    "saturation_adu": ("Saturation", "ADU"),
    "linear_limit_adu": ("Linear limit", "ADU"),
    "bias_level_adu": ("Bias level", "ADU"),
    "dark_current_e_per_px_s": ("Dark current", "e-/px/s"),
    "qe_peak": ("Peak QE", "fraction"),
}
DEFAULT_GAIN = 1.0              # e-/ADU, when nothing says otherwise
DEFAULT_READ_NOISE = 3.0        # e-
LINEAR_FRACTION = 0.8           # linear limit estimate: 80 % of saturation until a bench run measures it
DARK_DOUBLING_C = 6.0           # dark current doubles every ~6 °C (CMOS and CCD alike, roughly)


@dataclass
class CameraInUse:
    cam_id: str
    setup: dict
    records: dict = field(default_factory=dict)        # key → value record
    profile_path: str | None = None
    spec_model: str | None = None
    notes: list = field(default_factory=list)
    adu_step: int = 1                                  # the frame's file step (16: 12-bit camera); see frames.adu_step

    def value(self, key: str, default=None):
        return sp.value_of(self.records.get(key), default)

    def source(self, key: str) -> str:
        r = self.records.get(key)
        return r.get("source", "none") if isinstance(r, dict) else "none"


def _set(cam: CameraInUse, key: str, rec: dict) -> None:
    cam.records[key] = rec


GAIN_FROM_HEADER = ("header", "spec")


def profile_gain_per_file(value, rec, profile, file_step):
    """A camera profile's gain made per FILE ADU for a file that steps by file_step (16 for a 12-bit camera).
    1.3.0 (Fable F130-1): only a gain the profile took from EGAIN or a maker's chart (source header / spec) can be
    per the camera's own ADU: a starting profile saved by FLUX 1.2.0 or earlier holds the raw EGAIN with adu_step 1,
    one saved by 1.3.0 holds EGAIN ÷ step with that step in camera.adu_step. Either way value × the profile's step is
    the gain per camera ADU, and ÷ file_step is per file ADU here. A measured or typed gain is used as it is.
    Returns (value, note): note says what was done, None when the value is unchanged."""
    if value is None or not isinstance(rec, dict) or rec.get("source") not in GAIN_FROM_HEADER:
        return value, None
    fs = _step_of(file_step)
    # 1.3.0 (Fable F130-14): a file step of 1 can mean "not seen" (a quiet 12-bit bias has too few distinct values
    # for frames.adu_step), so a gain is only ever divided here, never multiplied back up
    if fs is None or fs == 1:
        return value, None
    ps = profile_step(profile)
    m = re.search(r"per file ADU \(÷ (\d+)", str(rec.get("note") or ""))
    if ps == 1 and m:                                  # the note says it was divided already
        if not _step_of(m.group(1)):
            return value, None                         # a note edited by hand: leave the value as it is
        ps = _step_of(m.group(1))
    if ps == fs:
        return value, None
    new = float(value) * ps / fs
    if ps == 1:
        how = (f"the profile holds {float(value):g} per the camera's own ADU (saved by an older SHOBS-FLUX); "
               f"÷ {fs} per file ADU ({fr_bits(fs)}-bit camera)")
    else:
        how = f"the profile's {float(value):g} is per a file stepping by {ps}; this file steps by {fs}: × {ps} ÷ {fs}"
    return round(new, 6), how


STEPS = (1, 2, 4, 8, 16, 32, 64)                   # the steps frames.adu_step can find (16-bit down to 10-bit)


def _step_of(v):
    """v as a file ADU step (1, 2, 4 … 64), or None when it is not one (Infinity, 3, text)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not (f == f and abs(f) < 1e6) or f != int(f) or int(f) not in STEPS:
        return None
    return int(f)


def profile_step(profile) -> int:
    """The file ADU step a camera profile's numbers are in (camera.adu_step; 1 when not said)."""
    cam = (profile or {}).get("camera") if isinstance((profile or {}).get("camera"), dict) else {}
    return _step_of(cam.get("adu_step") or 1) or 1


def _repaired_before(cam_id: str) -> bool:
    """Has an earlier revision of this profile already been saved per file ADU by repair_old_profile (then rolled
    back by hand, perhaps several saves ago)? Then it is left as you chose."""
    for p in sp.history_of("cameras", cam_id):
        try:
            with open(p, encoding="utf-8") as fh:
                if "(saved by an older SHOBS-FLUX); ÷" in fh.read():
                    return True
        except OSError:
            continue
    return False


def kept_as_chosen(cam_id: str, prof: dict | None = None) -> bool:
    """You rolled this profile back past a repair_old_profile save: it is left alone from then on."""
    prof = prof if prof is not None else sp.find_camera_profile(cam_id)
    return bool(prof) and _repaired_before(cam_id)    # a roll back past the repair (Fable F130-31: any other roll
                                                      # back is no answer to this)


def repair_old_profile(cam_id: str, file_step, written_by: str):
    """1.3.0 (Fable F130-15): a starting profile saved by FLUX 1.2.0 or earlier for a 12- or 14-bit camera holds the
    undivided EGAIN (or chart gain) with adu_step 1, and SHOBS-P, SHOBS-SCHED and Copy for tools read it as it is.
    Once a frame shows the camera's step, the profile is saved again per file ADU (a new revision: Roll back on the
    Systems page puts the old one back). Returns (path, old gain, new gain) or None when nothing needed doing."""
    import copy
    fs = _step_of(file_step)
    if not fs or fs == 1:
        return None
    prof = sp.find_camera_profile(cam_id)
    if not prof or profile_step(prof) != 1:
        return None
    if kept_as_chosen(cam_id, prof):
        return None                     # you rolled back (Fable F130-22): leave it as you chose
    doc = copy.deepcopy(prof)
    changed = None
    recs = [(doc.get("values") or {}, "gain_e_per_adu")]
    recs += [(slot, "gain_e_per_adu") for slot in (doc.get("per_channel") or {}).values() if isinstance(slot, dict)]
    for holder, key in recs:
        rec = holder.get(key)
        if not (isinstance(rec, dict) and rec.get("value") is not None):
            continue
        new, how = profile_gain_per_file(rec["value"], rec, doc, fs)
        if how:
            note = str(rec.get("note") or "")
            holder[key] = dict(rec, value=new, note=(note + "; " if note else "") +
                               f"was {float(rec['value']):g} per the camera's own ADU (saved by an older SHOBS-FLUX); "
                               f"÷ {fs} per file ADU ({fr_bits(fs)}-bit camera)")
            if holder is doc.get("values"):
                changed = (float(rec["value"]), new)
    if changed is None:
        return None
    cam = doc.get("camera") if isinstance(doc.get("camera"), dict) else {}
    cam["adu_step"], cam["adc_bits"] = fs, fr_bits(fs)
    doc["camera"] = cam
    try:
        path = sp.save_profile(doc, written_by)
    except (sp.ProfileError, OSError):
        return None
    return path, changed[0], changed[1]


def spec_gain_per_file(value, profile):
    """1.3.0 (Fable F130-3): a maker's chart gives the gain per the camera's own ADU; beside a measured gain (per
    file ADU) it is divided by the profile's step (16 for a 12-bit camera). None stays None."""
    if value is None:
        return None
    return float(value) / profile_step(profile)


def fr_bits(step: int) -> int:
    """The camera's own bit depth for a file that steps by `step` (16 → 12-bit, 4 → 14-bit)."""
    import frames
    return frames.native_bits(step)


def camera_in_use(setup: dict, file_max_adu: float = 65535.0, temp_c=None,
                  header_saturation: tuple | None = None, adu_step: int = 1) -> CameraInUse:
    """The camera values for a frame with this setup key (shobs_profile.setup_key). file_max_adu = the largest value
    the file can hold (65535 for 16-bit files, less for a scaled 12/14-bit camera); temp_c = the sensor temperature
    of the frame (CCD-TEMP) for the dark-current estimate; header_saturation = (ADU, keyword) when the frame's header
    says where the camera saturates (SATURATE, MAXADU or DATAMAX), used when no saved profile gives it."""
    if not (isinstance(file_max_adu, (int, float)) and file_max_adu == file_max_adu and 0 < file_max_adu < 1e12):
        file_max_adu = 65535.0
    cam = CameraInUse(cam_id=setup.get("camera_id") or "unknown", setup=dict(setup))
    prof = sp.find_camera_profile(cam.cam_id)
    if prof:
        cam.profile_path = sp.profile_path("cameras", cam.cam_id)
        sp.rederive(prof)                  # a worked-out value saved stale by 0.5.0 is used as it should be now
    spec = find_spec(setup.get("instrume"), (prof or {}).get("camera"), setup.get("binning"))
    chart = None if is_binned(setup.get("binning")) else spec          # for the numbers of one unbinned pixel
    if spec:
        cam.spec_model = spec.get("model")
    g_set = setup.get("gain_setting")
    today = None

    def from_profile(key):
        v, rec = sp.camera_value(prof, key)
        return rec if v is not None else None

    # gain
    # 1.3.0 (Fable FLUX-1): EGAIN and a maker's chart give e⁻ per the camera's OWN ADU; a 12- or 14-bit camera's
    # file steps by 16 or 4 (frames.adu_step), so per FILE ADU it is that divided by the step (as the bench run
    # says, bench._findings). A measured profile gain is per file ADU already and is used as it is.
    step = int(adu_step) if isinstance(adu_step, (int, float)) and adu_step and adu_step > 1 else 1
    per_file = (f"; per file ADU (÷ {step}: {fr_bits(step)}-bit camera, file in steps of {step})" if step > 1 else "")
    cam.adu_step = step
    g_factor = 1.0                                     # how much an older profile's gain was scaled by here
    rec = from_profile("gain_e_per_adu")
    if rec is not None:
        v, how = profile_gain_per_file(rec.get("value"), rec, prof, step)
        if how:                                        # 1.3.0 (Fable F130-1): an older starting profile's raw EGAIN
            note = str(rec.get("note") or "")
            g_factor = float(v) / float(rec["value"]) if rec.get("value") else 1.0
            rec = dict(rec, value=v, note=(note + "; " if note else "") + how)
    if rec is None and setup.get("e_per_adu"):
        rec = sp.record(round(float(setup["e_per_adu"]) / step, 5 if step > 1 else 4), "e-/ADU", "header", date=today,
                        conditions=f"EGAIN keyword, gain {g_set:g}" if g_set is not None else "EGAIN keyword",
                        note=("EGAIN " + f"{float(setup['e_per_adu']):g}" + per_file) if step > 1 else None)
    if rec is None:
        v = sp.spec_at(spec, "gain_e_per_adu", g_set)
        if v is not None:
            rec = sp.record(round(v / step, 6) if step > 1 else v, "e-/ADU", "spec",
                            note=f"{spec.get('model')} at gain {g_set:g}" + per_file)
    if rec is None:
        rec = sp.record(DEFAULT_GAIN, "e-/ADU", "estimate",
                        note="no EGAIN in the header and no spec for this camera: 1 e-/ADU assumed")
        cam.notes.append("⚠ The gain (e⁻ per ADU) is a plain guess: every electron count on this page is only as "
                         "good as that. A bench run (Add data) measures it.")
    _set(cam, "gain_e_per_adu", rec)
    gain = sp.value_of(rec, DEFAULT_GAIN)

    # read noise
    rec = from_profile("read_noise_e")
    if rec is None:
        v = sp.spec_at(chart, "read_noise_e", g_set)
        if v is not None:
            rec = sp.record(v, "e-", "spec", note=f"{spec.get('model')} at gain {g_set:g}")
    if rec is None:
        rec = sp.record(DEFAULT_READ_NOISE, "e-", "estimate", note="typical value; not known for this camera")
    _set(cam, "read_noise_e", rec)

    # saturation
    rec = from_profile("saturation_adu")
    if rec is None and header_saturation:
        hv, hk = header_saturation
        rec = sp.record(float(hv), "ADU", "header", note=f"{hk} keyword in the frame's header")
    if rec is None:
        rec = sp.record(float(file_max_adu), "ADU", "estimate", note="the largest value the file can hold")
    _set(cam, "saturation_adu", rec)
    sat = sp.value_of(rec, file_max_adu)

    # full well
    rec = from_profile("full_well_e")
    if rec is not None and g_factor != 1.0 and rec.get("source") == "derived" and rec.get("value") is not None:
        # 1.3.0 (Fable F130-28): worked out from the older profile's undivided gain, so scaled with it
        note = str(rec.get("note") or "")
        rec = dict(rec, value=round(float(rec["value"]) * g_factor), note=(note + "; " if note else "") +
                   "with the gain per file ADU")
    if rec is None:
        v = sp.spec_at(chart, "full_well_e", g_set)
        if v is not None:
            rec = sp.record(v, "e-", "spec", note=f"{spec.get('model')} at gain {g_set:g}")
    if rec is None:
        b = sp.value_of((prof or {}).get("values", {}).get("bias_level_adu")) if prof else None
        rec = sp.record(round((sat - (b or 0.0)) * gain), "e-", "derived",
                        note="(saturation − bias) × gain" if b is not None else "saturation × gain")
    _set(cam, "full_well_e", rec)

    # linear limit
    rec = from_profile("linear_limit_adu")
    if rec is None:
        rec = sp.record(round(LINEAR_FRACTION * sat), "ADU", "estimate",
                        note=f"{LINEAR_FRACTION:.0%} of saturation until a bench run measures it")
    _set(cam, "linear_limit_adu", rec)

    # bias level (from the profile only; the Check image page estimates one from the frame when it has none)
    rec = from_profile("bias_level_adu")
    _set(cam, "bias_level_adu", rec if rec is not None else sp.record(None, "ADU", "none"))

    # dark current
    rec = from_profile("dark_current_e_per_px_s")
    t_now = sp._finite(temp_c)
    if rec is not None and t_now is not None and rec.get("source") == "measured":
        rec = dark_at_temp(prof, spec, t_now) or rec
    if rec is None:
        rec = spec_dark(chart, t_now if t_now is not None else setup.get("set_temp_c"))
    _set(cam, "dark_current_e_per_px_s", rec if rec is not None else sp.record(None, "e-/px/s", "none"))

    # peak QE
    rec = from_profile("qe_peak")
    if rec is None and spec and sp._finite((spec.get("points") or {}).get("qe_peak")) is not None:
        rec = sp.record(float(spec["points"]["qe_peak"]), "fraction", "spec")
    _set(cam, "qe_peak", rec if rec is not None else sp.record(None, "fraction", "none"))
    return cam


def dark_at_temp(profile: dict | None, spec: dict | None, temp_c: float) -> dict | None:
    """A camera profile's measured dark current read at another sensor temperature, as a 'derived' record, or None
    when the profile holds it at (within 1 °C of) that temperature already. Two or more measured temperatures:
    straight lines in log(dark current) between them. One: scaled along the spec's dark-current curve, or doubling
    every DARK_DOUBLING_C °C when there is no curve. An upper limit stays an upper limit."""
    import math
    block = (profile or {}).get("dark") if isinstance((profile or {}).get("dark"), dict) else {}
    pts = [p for p in block.get("by_temp") or [] if isinstance(p, dict) and sp._finite(p.get("temp_c")) is not None
           and sp._finite(p.get("value")) is not None and float(p["value"]) > 0]
    if not pts:
        return None
    near = min(pts, key=lambda p: abs(float(p["temp_c"]) - temp_c))
    if abs(float(near["temp_c"]) - temp_c) <= 1.0:
        # measured at (about) this temperature: that measurement, whichever temperature the profile's headline is
        ul = bool(near.get("upper_limit"))
        return sp.record(float(near["value"]), "e-/px/s", "measured",
                         sigma=None if ul else sp._finite(near.get("sigma")), date=block.get("date"),
                         conditions=f"{float(near['temp_c']):g} °C", run=block.get("run"),
                         note=("at most (2σ upper limit); " if ul else "") +
                         f"measured at {float(near['temp_c']):g} °C")
    firm = [p for p in pts if not p.get("upper_limit")]
    temps = [float(p["temp_c"]) for p in firm]
    at_most = False
    if len(firm) >= 2 and max(temps) - min(temps) >= 4.0:
        v = dark_from_curve([[p["temp_c"], p["value"]] for p in firm], temp_c)
        outside = temp_c < min(temps) or temp_c > max(temps)
        how = ("measured at " + " and ".join(f"{t:g} °C" for t in sorted(temps)) +   # 1.3.0 (F130-12): each with
                                                                                     # its unit, so °F converts all
               (", carried on past them" if outside else ""))
    else:
        p0 = near
        t0, d0 = float(p0["temp_c"]), float(p0["value"])
        at_most = bool(p0.get("upper_limit"))
        curve = ((spec or {}).get("dark_current_curve") or {}).get("points")
        s0 = dark_from_curve(curve, t0) if isinstance(curve, list) and len(curve) >= 2 else None
        s1 = dark_from_curve(curve, temp_c) if s0 else None
        if s0 and s1:
            v = d0 * s1 / s0
            how = f"measured {d0:g} at {t0:g} °C, scaled along the spec's curve"
        else:
            v = d0 * 2 ** ((temp_c - t0) / DARK_DOUBLING_C)
            how = f"measured {d0:g} at {t0:g} °C, doubling every {DARK_DOUBLING_C:g} °C"
    if v is None or not math.isfinite(v):
        return None
    return sp.record(round(v, 7), "e-/px/s", "derived", conditions=f"{temp_c:g} °C",
                     note=("at most: " if at_most else "") + how + f", read at the frame's {temp_c:g} °C")


def dark_from_curve(points, temp_c: float):
    """A dark-current curve [[°C, e-/px/s], ...] read at temp_c: straight lines in log(dark current), so the
    doubling every few degrees is followed; beyond the ends the end segment's doubling rate is carried on."""
    import math
    pts = sorted((float(t), float(v)) for t, v in points if sp._finite(t) is not None and sp._finite(v)
                 and float(v) > 0)
    if len(pts) < 2:
        return None
    if temp_c <= pts[0][0]:
        (t0, v0), (t1, v1) = pts[0], pts[1]
    elif temp_c >= pts[-1][0]:
        (t0, v0), (t1, v1) = pts[-2], pts[-1]
    else:
        i = next(k for k in range(len(pts) - 1) if pts[k][0] <= temp_c <= pts[k + 1][0])
        (t0, v0), (t1, v1) = pts[i], pts[i + 1]
    if t1 == t0:
        return v0
    return math.exp(math.log(v0) + (math.log(v1) - math.log(v0)) * (temp_c - t0) / (t1 - t0))


def _block(doc, key: str) -> dict:
    """A part of a profile, {} when it is missing or damaged."""
    got = doc.get(key) if isinstance(doc, dict) else None
    return got if isinstance(got, dict) else {}


_told: set = set()                                        # files named in flux.log once already


def own_profiles(kind: str) -> list:
    """sp.list_profiles without stray copies ("… - Copy.json", "…_backup.json"). A copy holds another file's profile_id, and
    saving goes by that id, so anything read from a copy and saved would overwrite the real profile. Every loop that saves
    what it reads, or shows what can be saved, goes over these. A file that cannot be read stays in (its reader says so); one left out is named in flux.log."""
    out = []
    for path in sp.list_profiles(kind):
        try:
            pid = sp.load(path).get("profile_id")
        except (sp.ProfileError, OSError, AttributeError):
            pid = None
        if not pid or os.path.normcase(f"{pid}.json") == os.path.normcase(os.path.basename(path)):
            out.append(path)
        elif path not in _told:                               # a renamed file leaves the pages: say why
            _told.add(path)
            import settings
            settings.log(f"{kind} file {os.path.basename(path)} is not used: it holds the profile {pid}, so it should be "
                         f"named {pid}.json")
    return out


def _full_width(camera: dict, binning) -> float | None:
    """The sensor's width in unbinned pixels, None when the profile does not say."""
    w = sp._finite(camera.get("width_px"))
    return w * max(1, sp._finite(binning) or 1) if w else None


def saved_sensor(instrume, camera: dict | None = None, binning=None) -> tuple:
    """(sensor, type) your saved profiles give for the camera with this INSTRUME, (None, None) when none says or when they
    do not agree (one driver name, two cameras: told apart by the sensor's width when both are known)."""
    want, mine = sp.slug(instrume), _full_width(camera or {}, binning)
    found, others = {}, []
    for path in sp.list_profiles("cameras"):
        try:
            doc = sp.load(path)
        except (sp.ProfileError, OSError):
            continue
        block = _block(doc, "camera")
        if sp.slug(block.get("instrume")) != want:
            continue
        w, sensor = _full_width(block, _block(doc, "mode").get("binning")), str(block.get("sensor") or "").strip()
        if mine and w and abs(w - mine) > 0.02 * mine:
            continue
        if sensor:
            found.setdefault(sp.slug(sensor), (sensor, block.get("type"), w))
        elif w:
            others.append(w)
    if len(found) != 1:
        return None, None
    sensor, kind, w = next(iter(found.values()))
    if w and not mine and any(abs(x - w) > 0.02 * w for x in others):
        return None, None
    return sensor, kind


def _words(value) -> list:
    return [x for x in value if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def find_spec(instrume, camera: dict | None = None, binning=None) -> dict | None:
    """sp.find_spec (your own specs folder, then the built-in ones), and two kinds of camera whose frames do not name the
    model: LCO's QHY600s ("sq41 ELP 0m4-15": each has its own name) and a camera behind a general driver ("Andor
    CCD/EMCCD (SDK2) (ASCOM)"), found by the sensor written in its camera profile (camera: that profile's "camera" block;
    left out, or silent about the sensor: the other saved profiles of this INSTRUME are looked at; binning: that profile's,
    for the sensor's width)."""
    got = sp.find_spec(instrume, (BUILTIN_SPECS,)) if instrume else None
    if got or not instrume:
        return got
    if _LCO_QHY600.match(sp.slug(instrume)):
        return sp.find_spec("LCO QHY600", (BUILTIN_SPECS,))
    camera = camera if isinstance(camera, dict) else {}
    sensor = str(camera.get("sensor") or "").strip() or saved_sensor(instrume, camera, binning)[0]
    if not sensor:
        return None
    sensor = f"-{sp.slug(sensor)}-"
    for folder in (sp.sub_dir("specs", make=False), BUILTIN_SPECS):
        for name in sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else ():
            if not name.endswith(".json"):
                continue
            try:
                doc = sp.load(os.path.join(folder, name))
            except (sp.ProfileError, OSError):
                continue
            if doc.get("format") == sp.SPEC_FORMAT and any(f"-{sp.slug(m)}-" in sensor for m in _words(doc.get("matches_sensor"))):
                return doc
    return None


def is_binned(binning) -> bool:
    """The maker's charts are for bin 1: read noise, full well and dark current of a binned pixel are not in them."""
    return (sp._finite(binning) or 1) > 1


def spec_dark(spec: dict | None, temp_c) -> dict | None:
    """The maker's dark current at this sensor temperature as a record: from the curve, else the one number they give
    (doubling every DARK_DOUBLING_C); that number at its own temperature when temp_c is not known. None: the spec has none."""
    t = sp._finite(temp_c)
    points = _block(spec, "dark_current_curve").get("points")
    if t is not None and isinstance(points, list) and len(points) >= 2:
        v = dark_from_curve(points, t)
        if v is not None:
            return sp.record(round(v, 6), "e-/px/s", "spec", conditions=f"{t:g} °C",
                             note=f"{spec.get('model')} dark-current curve at the sensor's temperature")
    one = _block(_block(spec, "points"), "dark_current_e_per_px_s")
    dv, dt = sp._finite(one.get("value")), sp._finite(one.get("at_temp_c"))
    if dv is None:
        return None
    if dt is not None and t is not None and t != dt:
        return sp.record(round(dv * 2 ** ((t - dt) / DARK_DOUBLING_C), 5), "e-/px/s", "derived", conditions=f"{t:g} °C",
                         note=f"spec {dv:g} at {dt:g} °C, doubling every {DARK_DOUBLING_C:g} °C")
    return sp.record(dv, "e-/px/s", "spec", conditions=f"{dt:g} °C" if dt is not None else None)


def refill_from_spec(doc: dict) -> list:
    """Put the maker's numbers where a camera profile still holds a plain guess (a spec that came after the profile was
    made). Measured, typed and header values are never touched. Returns the keys changed."""
    values, mode, cam = _block(doc, "values"), _block(doc, "mode"), _block(doc, "camera")
    if any(k in doc and not isinstance(doc[k], dict) for k in ("values", "mode", "camera")):
        return []                                             # damaged: not ours to put right
    spec = find_spec(cam.get("instrume"), cam, mode.get("binning"))
    if spec is None:
        return []
    g, t = sp._finite(mode.get("gain_setting")), sp._finite(mode.get("set_temp_c"))
    qe = sp._finite(_block(spec, "points").get("qe_peak"))
    want = {"qe_peak": None if qe is None else sp.record(qe, "fraction", "spec")}
    if not is_binned(mode.get("binning")):
        v = sp.spec_at(spec, "read_noise_e", g)
        want["read_noise_e"] = None if v is None else sp.record(
            v, "e-", "spec", note=f"{spec.get('model')} at gain {g:g}" if g is not None else None)
        want["dark_current_e_per_px_s"] = spec_dark(spec, t)
    done = []
    for key, new in want.items():
        rec = values.get(key)
        if new is None or not (rec is None or isinstance(rec, dict)):
            continue
        rec = rec or {}
        guess = rec.get("source") in ("none", "estimate") or not rec
        # the maker's dark current, put in at the temperature of their one number and not the camera's own
        cold = key == "dark_current_e_per_px_s" and rec.get("source") == "spec" and t is not None and \
            rec == spec_dark(spec, None) and rec != new
        if guess or cold:
            values[key] = new
            done.append(key)
    if done:
        doc["values"] = values
        sp.rederive(doc)
    return done


def refill_saved(written_by: str, say=None) -> list:
    """refill_from_spec for every saved camera profile, each change a new revision. [profile id]; never raises: a damaged
    or locked file is left as it is (say(words) is told)."""
    out = []
    for path in own_profiles("cameras"):
        folder, before = None, set()
        try:
            doc = sp.load(path)
            if doc.get("format") != sp.CAMERA_FORMAT or not doc.get("profile_id") or not refill_from_spec(doc):
                continue
            if not os.access(path, os.W_OK):
                raise PermissionError("the file is read-only")
            folder = sp.sub_dir("history")
            before = set(os.listdir(folder))
            sp.save_profile(doc, written_by)
            out.append(doc.get("profile_id"))
        except Exception as exc:                              # one bad file must never keep FLUX from starting
            if folder:                                        # not written: the copy made for it is no earlier revision
                try:
                    for name in set(os.listdir(folder)) - before:
                        if name.startswith(f"cameras__{doc.get('profile_id')}__"):
                            os.remove(os.path.join(folder, name))
                except OSError:
                    pass
            if say:
                say(f"camera profile {os.path.basename(path)}: the maker's numbers not put in ({type(exc).__name__}: {exc})")
    return out


def starting_camera_profile(cam: CameraInUse, frame_header: dict, written_by: str) -> dict:
    """A camera profile in format v1 holding the values in use now (header, spec and estimates, labeled as such).
    Saving it gives SHOBS-P and SHOBS-SCHED something to read, and the bench run replaces each value as it measures
    it. The bias level the page estimated is not stored (an estimate from a light frame is too rough)."""
    s = cam.setup
    now = sp.now_iso()
    step = int(getattr(cam, "adu_step", 1) or 1)
    values = {}
    for key, (_label, unit) in CAMERA_KEYS.items():
        rec = cam.records.get(key)
        values[key] = dict(rec) if isinstance(rec, dict) else sp.record(None, unit, "none")
        if key == "bias_level_adu" and values[key].get("source") != "measured":
            values[key] = sp.record(None, unit, "none", note="not yet measured; FLUX fills it from bias frames")
    bayer = s.get("bayer_pattern")
    color = "OSC" if bayer in ("RGGB", "BGGR", "GRBG", "GBRG") else "mono"
    h = {str(k).upper(): v for k, v in (frame_header or {}).items()}
    camera = {
        "instrume": s.get("instrume"),
        "sensor": None,
        "type": None,                                      # filled in below from this camera's other settings
        "color": color,
        "bayer_pattern": bayer if color == "OSC" else None,
        "pixel_um": s.get("pixel_um"),
        "width_px": sp._finite(h.get("NAXIS1")),
        "height_px": sp._finite(h.get("NAXIS2")),
        "adc_bits": fr_bits(step) if step > 1 else None,     # 1.3.0 (Fable F130-1): the gain stored is per file
        "file_bits": 16,                                   # ADU, so a reader must know the step
        "adu_step": step,
    }
    for k in ("width_px", "height_px"):
        if camera[k] is not None:
            camera[k] = int(camera[k])
    camera["sensor"], camera["type"] = saved_sensor(s.get("instrume"), camera, s.get("binning"))
    return {
        "format": sp.CAMERA_FORMAT,
        "format_version": sp.FORMAT_VERSION,
        "profile_id": cam.cam_id,
        "revision": 1,
        "written_by": written_by,
        "created": now,
        "updated": now,
        "spec_file": None,
        "camera": camera,
        "mode": {
            "gain_setting": s.get("gain_setting"),
            "offset": s.get("offset"),
            "readout_mode": None,
            "binning": s.get("binning") or 1,
            "set_temp_c": s.get("set_temp_c"),
        },
        "values": values,
        "per_channel": ({ch: {"gain_e_per_adu": None, "read_noise_e": None, "linear_limit_adu": None}
                         for ch in ("R", "G", "B")} if color == "OSC" else
                        {"L": {"gain_e_per_adu": None, "read_noise_e": None, "linear_limit_adu": None}}),
        "linearity": {"curve_adu": [], "max_deviation_pct": None, "measured_to_fraction_of_full_scale": None,
                      "source": "none", "date": None},
    }
