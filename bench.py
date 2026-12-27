"""The bench run: a photon transfer curve (PTC) from flat pairs and bias pairs, per color.

What the user shoots (one gain, offset, binning and temperature): two flats at each of 10–20 exposures from very
short to past saturation, and 10–20 bias pairs with the camera capped (no light). What FLUX measures, in a central
region of the frame (amp glow and vignetting stay out), for each color of a one-shot-color camera (R, G, B; the two
greens together) or once for a mono camera:

  bias level and read noise      from bias pairs: the mean, and the spread of their difference / √2
  gain (e⁻ per ADU)              the PTC: for each flat pair, signal S (mean above bias) against the temporal
                                 variance V (the variance of the pair's difference / 2). Shot noise gives
                                 V = S / gain + read noise², so the slope of V against S is 1 / gain. Taking the
                                 DIFFERENCE of two frames cancels the flat-field pattern (vignetting, dust, pixel
                                 response); scaling the second frame to the first cancels a panel that flickered
                                 between them.
  full well                      where the PTC turns over (the variance falls as pixels fill), or, when the ADC
                                 tops out first, (saturation − bias) × gain
  linearity and linear limit     the signal against exposure, S = rate × (t + offset), fitted on the low part of
                                 the ladder; every pair's deviation from that line in percent. The linear limit is
                                 the highest raw level (ADU, bias included, as a pixel reads) still within ±LIN_TOL_PCT (0.5 %).
  exposure-timing offset         the offset in that line: the time a camera really exposes beyond (or short of)
                                 the exposure it was given
  panel stability                the two frames of each pair, and pairs repeated at one exposure, must agree

Every result comes with its uncertainty, how many pairs it rests on, and plain-words findings. Nothing here draws or
writes; the bench page shows the result and apply_to_profile() turns it into a camera profile."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field

import numpy as np

import frames as fr
import lco_header   # 1.4.0 (#10)
import shobs_profile as sp

LIN_TOL_PCT = 0.5            # the linear limit: the brightest pair still within this many percent of the line
                             # (0.5 % from FLUX 0.6.1, John 8 Nov 2026; was 1 % and interpolated past the last good pair)
STEADY_PCT = 0.2             # the light counts as steady when repeated exposures agree, and each pair's two frames
                             # agree, to this many percent (1.0.0); beyond it the time ladder cannot judge ±0.5 %
RATIO_MAX_K = 0.9            # color-ratio check: the dimmer color must sit below this fraction of the brighter one,
                             # or a bend at one level shows in both and cancels (blue and green alike, 9 Nov 2026)
RATIO_MIN_POINTS = 3         # color-ratio points above the straight base needed to judge the linear limit
COLOR_RATIO, EDGE_RATIO = "color ratio", "center-to-edge ratio"      # the two light-free checks (color / mono, 1.4.0)
EDGE_MAX_K = 0.96            # center-to-edge ratio: the edge at least 4 % darker than the center
EDGE_GAPS = 2.2, 1.35        # … neighboring levels at most this many times apart: up to 30 % of the range, and above it
EDGE_MAX_ERR = 0.25          # … and its curve known to this many percent
EDGE_BIAS_ERR = 1.0, 0.3     # … ADU: how well the bias frames give the flats' bias level, and the edge's against the center's
EDGE_DIM_PCT = 0.03          # … the ratio steady to this many percent over the dim end it is anchored on
MIN_RUNGS = 4                # different exposures a ladder needs
EDGE_PTC_PCT = 1.0           # … and the noise (which light cannot fool either) in line with its curve to this many percent
DARK_ADU, DARK_SHARE = 20.0, 0.005     # a flat pair under this light, or this share of a shorter exposure's: the panel was off
HAND_TOP = 0.20              # a ladder of LIGHT frames reaches at least this share of the range
HAND_SPAN = 20.0             # … or, from a camera with 12- or 14-bit ADU of its own, spans this much light …
HAND_LONG = 30.0             # … with no exposure longer than this (s): a night's lights are
BIAS_PAIRS = 20              # the shooting plan's bias pairs
BENCH_WORD = " bench"        # how the target name of a ladder shot with FLUX's NINA sequence ends (nina_bench.py)
LOW_LADDER = 0.30            # a ladder that never gets this far up the file's range says nothing about the camera's top
SAT_FRACTION = 0.001         # a pair with more than this fraction of region pixels at saturation is saturated
PAIR_RATIO_TOL = 0.01        # the two frames of a pair must agree to 1 % (panel flicker / drift)
REGIONS = {"Central 25 %": 0.25, "Central 50 %": 0.5, "Central 10 %": 0.10}
DEFAULT_REGION = "Central 25 %"


class BenchError(Exception):
    """A folder FLUX cannot run a bench on (the message is a plain sentence)."""


# ---- the folder --------------------------------------------------------------------------------------------------

@dataclass
class FrameInfo:
    path: str
    kind: str                  # flat / bias / dark / light / unknown
    exptime: float | None
    header: dict
    shape: tuple | None
    bayer: str | None
    when: str                  # DATE-OBS or the file name: shooting order

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


@dataclass(eq=False)
class Pair:
    kind: str                  # flat / bias
    exptime: float
    a: FrameInfo
    b: FrameInfo
    order: int                 # shooting order of the pair (0 = first)
    t_mid: float = float("nan")  # seconds after the first frame (DATE-OBS), the order when the headers give no time


def _secs(when: str) -> float | None:
    """DATE-OBS as seconds (any fixed origin); None when it is not a date."""
    from datetime import datetime
    w = str(when or "").strip().replace("Z", "")
    if len(w) < 19 or w[4] != "-":
        return None
    try:
        return datetime.fromisoformat(w[:26].replace(" ", "T")).timestamp()
    except ValueError:
        return None


@dataclass
class Scan:
    folder: str
    frames: list = field(default_factory=list)
    flat_pairs: list = field(default_factory=list)
    bias_pairs: list = field(default_factory=list)
    setup: dict = field(default_factory=dict)
    bayer: str | None = None
    shape: tuple | None = None
    notes: list = field(default_factory=list)          # (kind, text): kind ok / warn / bad / info
    problems: list = field(default_factory=list)       # stop the run (plain sentences)
    hand: str = ""                                     # a ladder not labeled FLAT: what it is labeled (1.4.0)


def _exp_key(t: float) -> float:
    return round(float(t), 6)


def _setup_word(h: dict) -> tuple:
    return (fr.hfloat(h, "GAIN"), fr.hfloat(h, "OFFSET", "BLKLEVEL"), fr.hfloat(h, "XBINNING", "BINNING") or 1.0)


def _rungs(frames_: list) -> int:
    """How many exposures have two or more of these frames."""
    n: dict = {}
    for f in frames_:
        if f.exptime is not None:
            n[_exp_key(f.exptime)] = n.get(_exp_key(f.exptime), 0) + 1
    return sum(1 for v in n.values() if v >= 2)


def _labels(frames_: list) -> str:
    """What the headers call these frames: 'LIGHT', 'LIGHT and SNAPSHOT', 'nothing'."""
    got = {str(next((f.header[k] for k in ("IMAGETYP", "FRAME", "FRAMETYP", "IMAGETYPE") if f.header.get(k)), "")).strip().upper()
           for f in frames_}
    return " and ".join(sorted(x for x in got if x)) or "nothing"


def _no_flats(n: int, labels: str) -> str:
    return (f"no flats were found: the {n} frame{'s' if n != 1 else ''} here {'are' if n != 1 else 'is'} labeled {labels}. FLUX "
            f"takes frames labeled FLAT (IMAGETYP, or 'Flat' in the file name), or a flat ladder labeled otherwise: two frames "
            f"at each of {MIN_RUNGS} or more exposures, brighter with each, through one filter, the brightest at least {100 * HAND_TOP:.0f} % of the way up the "
            f"file's range (a 12- or 14-bit camera's own numbers: {HAND_SPAN:.0f} times the dimmest, with bias frames and no exposure over {HAND_LONG:g} s)")


def scan_folder(folder: str, step=None, bias_folder: str | None = None) -> Scan:
    """Read the headers of every frame in the folder (not subfolders) and pair them. bias_folder: bias frames shot
    separately (they replace any bias frames in folder). Problems that stop a bench run (no flat pairs, frames from
    different gains or sizes) go in scan.problems; everything else is a note."""
    sc = Scan(folder=folder)
    paths = fr.list_frames(folder)
    if not paths:
        sc.problems.append("there are no FITS or XISF frames in this folder")
        return sc
    bias_paths = []
    if bias_folder and os.path.normcase(os.path.abspath(bias_folder)) != os.path.normcase(os.path.abspath(folder)):
        bias_paths = fr.list_frames(bias_folder)
        if not bias_paths:
            sc.notes.append(("warn", "⚠ The bias folder holds no FITS or XISF frames; bias frames in the flats "
                                     "folder are used, if any."))
    infos = []
    paths = paths + bias_paths
    for i, p in enumerate(paths):
        if step and i % 10 == 0:
            step(f"Reading headers… {i} of {len(paths)}")
        try:
            h = fr.read_header(p)
        except fr.FrameError as exc:
            sc.notes.append(("warn", f"⚠ {os.path.basename(p)} left out: {exc}."))
            continue
        if lco_header.is_master(h):   # 1.4.0 (#10): counts in electrons, another setting
            sc.notes.append(("info", f"{os.path.basename(p)} left out: a master file made by LCO."))
            continue
        nx, ny = fr.hfloat(h, "NAXIS1"), fr.hfloat(h, "NAXIS2")
        shape = (int(ny), int(nx)) if nx and ny else None
        kind = fr.kind_of(h, p)
        t = fr.exptime_of(h)
        when = str(h.get("DATE-OBS") or h.get("DATE") or "")
        if p in bias_paths:
            if kind in ("dark", "unknown", "light") and (t is None or t <= 0.01):
                kind = "bias"                  # in the bias folder, a very short frame is a bias whatever it says
            elif kind != "bias":
                sc.notes.append(("info", f"{os.path.basename(p)} in the bias folder is not a bias frame ({kind}); "
                                         "left out."))
                continue
        infos.append(FrameInfo(p, kind, t, h, shape, fr.bayer_of(h), when or os.path.basename(p)))
    if bias_paths:
        separate = [f for f in infos if f.path in set(bias_paths) and f.kind == "bias"]
        if separate:
            dropped = [f for f in infos if f.kind == "bias" and f.path not in set(bias_paths)]
            infos = [f for f in infos if f not in dropped]
            if dropped:
                sc.notes.append(("info", f"The {len(dropped)} bias frames in the flats folder are left out: the "
                                         f"{len(separate)} in the bias folder are used instead."))
    sc.frames = infos
    if not infos:
        sc.problems.append("none of the frames in this folder could be read")
        return sc

    # frames shot by hand from NINA's Imaging panel are labeled LIGHT (John's MM ladder, 26 Dec 2026): with no flat in the
    # folder, light or unlabeled frames that make a ladder are taken as one, and told
    here = [f for f in infos if f.path not in set(bias_paths)]
    labeled = [f for f in here if f.kind == "flat"]
    if _rungs(labeled) < MIN_RUNGS:
        plain = [f for f in here if f.kind in ("light", "unknown") and f.exptime is not None]
        ladder_ = [f for f in plain if f.exptime > 0.001]
        filters = {str(f.header.get("FILTER") or "").strip() for f in ladder_}
        if _rungs(ladder_) >= MIN_RUNGS and len(filters) == 1:
            sc.hand = _labels(plain)
            for f in plain:
                f.kind = "flat" if f.exptime > 0.001 else "bias"      # as short as a camera goes: a bias frame
            infos = [f for f in infos if not any(f is x for x in labeled)]
            sc.frames = infos
            sc.notes.append(("info", f"The ladder is labeled {sc.hand}, not FLAT (NINA's Imaging panel writes LIGHT): two or more "
                                     f"frames at each of {_rungs(ladder_)} exposures, so they are used as flats." +
                             (f" The {len(labeled)} labeled FLAT {'are' if len(labeled) != 1 else 'is'} left out."
                              if labeled else "")))
        elif not labeled and plain:
            sc.problems.append(_no_flats(len(plain), _labels(plain)))
            return sc

    # a ladder shot with FLUX's NINA sequence says so in OBJECT. Flats taken before it (the test flat the plan came from,
    # dusk flats) are not part of it and would pair up with its exposures: left out. Flats taken during or after it may
    # be the user's own additions: used, and told (Fable review, 26 Dec 2026)
    flats = [f for f in infos if f.kind == "flat"]
    ladder = {id(f) for f in flats if str(f.header.get("OBJECT") or "").strip().lower().endswith(BENCH_WORD)}
    began = min((_secs(f.when) for f in flats if id(f) in ladder and _secs(f.when) is not None), default=None)
    if len(ladder) >= 4 and began is not None:
        others = [f for f in flats if id(f) not in ladder]
        early = {id(f) for f in others if _secs(f.when) is not None and _secs(f.when) < began}
        late = len(others) - len(early)
        if early:
            infos = sc.frames = [f for f in infos if id(f) not in early]
            sc.notes.append(("info", f"{len(early)} flat{'s' if len(early) != 1 else ''} taken before the ladder left out "
                                     "(the test flat, for example)."))
        if late:
            sc.notes.append(("warn", f"⚠ {late} flat{'s' if late != 1 else ''} without the NINA sequence's name used as "
                                     "part of the ladder: move them out of the folder if you did not shoot them for it."))

    # one setup only: gain, offset, binning, frame size
    used = [f for f in infos if f.kind in ("flat", "bias")]
    others = [f for f in infos if f.kind not in ("flat", "bias")]
    if others:
        kinds = sorted({f.kind for f in others})
        sc.notes.append(("info", f"{len(others)} frame{'s' if len(others) != 1 else ''} that are not flats or "
                                 f"biases ({', '.join(kinds)}) left out" +
                                 (" (darks have a run of their own: Measure → Dark current)." if "dark" in kinds
                                  else ".")))
    if not used:
        sc.problems.append("no flat or bias frames found (FLUX reads IMAGETYP, or 'Flat' / 'Bias' in the file name)")
        return sc
    words = {}
    for f in used:
        words.setdefault(_setup_word(f.header), []).append(f)
    if len(words) > 1:
        desc = "; ".join(f"gain {k[0]:g}, offset {k[1]:g}, bin {k[2]:g}: {len(v)} frames" if None not in k else
                         f"{len(v)} frames with gain/offset not given" for k, v in words.items())
        sc.problems.append(f"the frames are from more than one camera setting ({desc}); a bench run needs one gain, "
                           "offset and binning: put each setting in its own folder")
        return sc
    shapes = {f.shape for f in used}
    if len(shapes) > 1:
        sc.problems.append(f"the frames are not all the same size ({', '.join(f'{s[1]}×{s[0]}' for s in shapes if s)})")
        return sc
    sc.shape = next(iter(shapes))
    if sc.shape is None:
        sc.problems.append("the frames' headers give no image size (NAXIS1 / NAXIS2)")
        return sc
    bayers = {f.bayer for f in used}
    sc.bayer = next(iter(bayers)) if len(bayers) == 1 else None
    if len(bayers) > 1:
        sc.notes.append(("warn", "⚠ The frames disagree about the Bayer pattern; treated as mono."))
    sc.setup = sp.setup_key(used[0].header)
    temps = [fr.hfloat(f.header, *fr.TEMP_KEYS) for f in used]
    temps = [t for t in temps if t is not None]
    if temps and max(temps) - min(temps) > 5.0:
        sc.notes.append(("warn", f"⚠ The sensor temperature changed by {max(temps) - min(temps):.1f} °C during the "
                                 "frames: the bias level and dark current move with it. Let the cooler settle first."))
    elif temps and max(temps) - min(temps) > 1.0:
        sc.notes.append(("info", f"The sensor temperature varied by {max(temps) - min(temps):.1f} °C across the "
                                 "frames (small; noted)."))

    # pairs: frames of one kind and exposure, in shooting order, taken two at a time
    groups: dict = {}
    for f in used:
        t = f.exptime if f.exptime is not None else 0.0
        groups.setdefault((f.kind, _exp_key(t)), []).append(f)
    singles = 0
    for (kind, t), fs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        fs.sort(key=lambda f: (f.when, f.name))
        for i in range(0, len(fs) - 1, 2):
            pr = Pair(kind, t, fs[i], fs[i + 1], 0)
            (sc.flat_pairs if kind == "flat" else sc.bias_pairs).append(pr)
        singles += len(fs) % 2
    allp = sorted(sc.flat_pairs + sc.bias_pairs, key=lambda p: (p.a.when, p.a.name))
    for i, p in enumerate(allp):
        p.order = i
    # each flat pair's time (the two frames' mid-point): the reference exposures' drift is taken out against it
    ts = {id(p): [_secs(p.a.when), _secs(p.b.when)] for p in sc.flat_pairs}
    if sc.flat_pairs and all(None not in v for v in ts.values()):
        t0 = min(min(v) for v in ts.values())
        for p in sc.flat_pairs:
            p.t_mid = 0.5 * (ts[id(p)][0] + ts[id(p)][1]) - t0
    else:
        for p in sc.flat_pairs:
            p.t_mid = float(p.order)
    if singles:
        sc.notes.append(("info", f"{singles} frame{'s' if singles != 1 else ''} without a partner at the same "
                                 "exposure left out (pairs only)."))
    if not sc.flat_pairs:
        sc.problems.append("no flat pairs (two flats at the same exposure) were found")
    elif len({p.exptime for p in sc.flat_pairs}) < MIN_RUNGS:
        sc.problems.append(f"only {len({p.exptime for p in sc.flat_pairs})} different flat exposures: a photon "
                           "transfer curve needs at least 4 (10–20 is best)")
    if not sc.bias_pairs:
        sc.notes.append(("warn", "⚠ No bias frames: the gain can still be measured, but the read noise cannot, and "
                                 "the bias level is worked out from the flats."))
    bias_t = [p.exptime for p in sc.bias_pairs]
    if bias_t and max(bias_t) > 0.1:
        sc.notes.append(("warn", f"⚠ The 'bias' frames were exposed for {max(bias_t):g} s: those are darks; bias "
                                 "frames use the shortest exposure the camera allows."))
    return sc


# ---- reading a region -----------------------------------------------------------------------------------------------

def region_of(shape: tuple, fraction: float) -> tuple:
    return fr.central_region(shape, fraction)


def read_region(path: str, region: tuple) -> np.ndarray:
    """The pixels of one region of a frame (float32, file ADU), reading only that part of a FITS file."""
    ys, xs = region
    if not path.lower().endswith((".xisf", ".fz")):   # 1.4.0 (#10): a compressed file is read whole
        try:
            import warnings
            from astropy.io import fits
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with fits.open(path, memmap=True, do_not_scale_image_data=True) as hdul:
                    hdu = next((h for h in hdul if getattr(h, "header", None) is not None
                                and h.header.get("NAXIS", 0) >= 2), None)
                    if hdu is None:
                        raise fr.FrameError("the FITS file holds no image")
                    hd = hdu.header
                    raw = hdu.data[ys, xs] if hd.get("NAXIS") == 2 else hdu.data[0, ys, xs]
                    out = np.asarray(raw, dtype=np.float64)
                    bs, bz = float(hd.get("BSCALE", 1.0) or 1.0), float(hd.get("BZERO", 0.0) or 0.0)
                    if bs != 1.0 or bz != 0.0:
                        out = out * bs + bz
                    return out.astype(np.float32)
        except fr.FrameError:
            raise
        except (OSError, ValueError, TypeError, IndexError) as exc:
            msg = str(exc).lower()
            if "truncat" in msg or "too small" in msg or "reshape" in msg or "mmap" in msg:
                raise fr.FrameError("the FITS file is cut short (an incomplete copy?)") from None
            # fall back to a whole read (unusual FITS layouts)
    frame = fr.read_frame(path)
    return frame.data[ys, xs]


# ---- statistics --------------------------------------------------------------------------------------------------

def clipped_stats(a: np.ndarray, nsig: float = 4.5, iters: int = 4) -> tuple[float, float, int]:
    """Mean, standard deviation and count after clipping hot pixels and cosmic rays (robust start, then
    iterative)."""
    v = np.asarray(a, dtype=np.float64).ravel()
    v = v[np.isfinite(v)]
    if v.size < 10:
        return float("nan"), float("nan"), int(v.size)
    med = np.median(v)
    mad = np.median(np.abs(v - med)) * 1.4826
    s = mad if mad > 0 else np.std(v)
    m = med
    keep = v
    for _ in range(iters):
        if s <= 0:
            break
        keep = v[np.abs(v - m) <= nsig * s]
        if keep.size < 10:
            break
        m2, s2 = float(np.mean(keep)), float(np.std(keep, ddof=1))
        if abs(m2 - m) < 1e-6 * max(1.0, abs(m)) and abs(s2 - s) < 1e-6 * max(1.0, s):
            m, s = m2, s2
            break
        m, s = m2, s2
    return float(m), float(s), int(keep.size)


def channel_planes(data: np.ndarray, bayer: str | None) -> dict:
    """{'R','G','B'} raw pixels for color (greens together), {'L'} for mono."""
    return fr.planes(data, bayer)


@dataclass
class PairStat:
    exptime: float
    order: int
    names: tuple
    mean_raw: float            # mean of the two frames (ADU, bias included)
    signal: float              # mean_raw − bias
    var: float                 # temporal variance per frame (ADU²): var(A − B·k) / 2, quantization removed
    var_err: float
    ratio: float               # mean(A − bias) / mean(B − bias): the panel between the two frames
    sat_frac: float            # fraction of region pixels at saturation (either frame)
    saturated: bool = False
    used_gain: bool = False
    used_lin: bool = False
    deviation_pct: float = float("nan")  # off the time ladder's straight line (light drift taken out when it can be)
    t_mid: float = float("nan")          # when the pair was shot (s after the first flat)
    common_mode: bool = False            # off the line by the same % in every color: the light, not the sensor
    sensor_dev_pct: float = float("nan")  # the color-ratio curve at this pair's level (light-free)


@dataclass
class ChannelResult:
    ch: str
    bias_adu: float = float("nan")
    bias_source: str = "none"          # measured (bias pairs) / derived (from the PTC) / none
    read_noise_adu: float = float("nan")
    gain: float = float("nan")         # e-/ADU (file units)
    gain_sigma: float = float("nan")
    read_noise_e: float = float("nan")
    full_well_e: float = float("nan")
    full_well_how: str = ""            # "well" (the pixels fill first) / "ADC top" / ""
    plateau_adu: float = float("nan")  # the mean level the saturated pairs stop at
    lin_intercept: float = float("nan")  # c in M = c + rate·t (ADU): bias + rate × timing offset
    linear_is_bound: bool = False      # the limit is only "at least": no pair was seen bending
    saturation_adu: float = float("nan")
    rate: float = float("nan")         # ADU/s above bias
    t_offset: float = float("nan")     # s
    t_offset_sigma: float = float("nan")
    linear_limit_adu: float = float("nan")
    linear_limit_how: str = ""
    max_dev_pct: float = float("nan")  # largest |deviation| below the linear limit
    ladder_limit_adu: float = float("nan")  # the time ladder's own answer (kept when the color ratio decides)
    ladder_is_bound: bool = False
    ladder_how: str = ""
    drift_corrected: bool = False      # the time ladder had its light drift taken out (repeated exposures)
    pairs: list = field(default_factory=list)
    n_gain: int = 0
    n_lin: int = 0
    ptc_intercept: float = float("nan")


@dataclass
class BenchResult:
    folder: str
    region: tuple
    region_name: str
    shape: tuple
    bayer: str | None
    adu_step: int
    setup: dict
    channels: dict = field(default_factory=dict)       # ch → ChannelResult
    lines: list = field(default_factory=list)          # (kind, text) findings, worst first is NOT implied
    gain: float = float("nan")                         # camera-wide
    gain_sigma: float = float("nan")
    read_noise_e: float = float("nan")
    full_well_e: float = float("nan")
    saturation_adu: float = float("nan")
    # how saturation_adu is known: "piled" (pixels pile up at the ADC's top), "well" (the pixels fill first: the level
    # they stop at), "header" / "file" (nothing filled: the top the header gives, or the file's), "unknown" (nothing
    # filled, and the ladder stayed far below the file's top: it may not be this camera's)
    saturation_how: str = "piled"
    range_top_adu: float = float("nan")                # the top of the range in use: saturation, or the brightest pair
    linear_limit_adu: float = float("nan")
    linear_is_bound: bool = False
    bias_adu: float = float("nan")
    t_offset: float = float("nan")
    t_offset_sigma: float = float("nan")
    drift_pct: float = float("nan")
    n_flat_pairs: int = 0
    n_bias_pairs: int = 0
    lit_bias: bool = False
    rn_hint_source: str | None = None                  # where the read noise used for a derived bias came from
    bias_light: dict = field(default_factory=dict)     # ch → (correlation with the flat pattern, ADU implied)
    temp_c: float | None = None
    date: str = ""
    thumb: np.ndarray | None = None                   # a small picture of one flat, for the region box
    thumb_scale: int = 1
    summary: dict = field(default_factory=dict)
    shorts: dict = field(default_factory=dict)          # line index → the few words the History list shows
    # 1.0.0: the light and the color-ratio check
    lin_method: str = "time ladder"                     # what set the linear limit: color ratio / time ladder
    ratio_curve: list = field(default_factory=list)     # [{level, dev_pct, direct_pct, hi, lo, exptime, t}] by level
    ratio_limit_adu: float = float("nan")
    ratio_is_bound: bool = False
    ratio_how: str = ""
    ratio_why_not: str = ""                             # why the color-ratio check could not be made
    ratio_name: str = COLOR_RATIO                       # which light-free check: COLOR_RATIO, or EDGE_RATIO (mono)
    edge_pixels: tuple = (0, 0)                         # pixels averaged in the center and in one edge strip
    edge_seen_pct: float = float("nan")                 # share of the levels above 30 % of the range some pair looked at, %
    edge_ptc_pct: float = float("nan")                  # the photon noise against its curve, bright end, %
    edge_gap: tuple = ()                                # levels too far apart, where its curve had to stop
    edge_dark_pct: float = float("nan")                 # how much darker the edge is, %
    ratio_alone_no: str = ""                            # why it may not set the limit alone in unsteady light ("": it may)
    ratio_noise_pct: float = float("nan")               # scatter of the ratio on the straight base (one pair)
    ratio_anchor_pct: float = 12.0                      # the dimmest part of the range the ratio is anchored on
    light_steady: bool | None = None                    # None: no repeated exposure to tell
    worst_pair_pct: float = float("nan")                # the two frames of a pair: the largest disagreement, %
    unsteady_pairs: list = field(default_factory=list)  # exposures whose two frames disagree by > STEADY_PCT
    common_mode: list = field(default_factory=list)     # exposures off the line alike in every color
    ref_exptime: float = float("nan")                   # the repeated (reference) exposure
    ref_n: int = 0
    offset_trusted: bool = True                          # the timing offset is saved only from steady light

    def add(self, kind: str, text: str, short: str | None = None) -> None:
        self.lines.append((kind, text))
        if short and kind in ("bad", "warn"):
            self.shorts[len(self.lines) - 1] = short

    @property
    def bend_hint(self) -> str:
        """Where to shoot more pairs, when the sensor was straight as far as the ladder went."""
        up_to = (f"above {self.linear_limit_adu:,.0f} ADU" if self.saturation_how == "unknown" else
                 f"between {self.linear_limit_adu:,.0f} and {self.saturation_adu:,.0f} ADU")
        return f"A few pairs {up_to} would find where it bends."

    @property
    def plan_top_adu(self) -> float:
        """The top the next ladder is planned to: saturation; not known, a few times this ladder's brightest pair."""
        if not math.isfinite(self.saturation_adu):
            return 65535.0
        return min(self.saturation_adu, 4.0 * self.range_top_adu) if self.saturation_how == "unknown" else self.saturation_adu

    @property
    def status(self) -> str:
        kinds = {k for k, _ in self.lines}
        return "bad" if "bad" in kinds else ("warn" if "warn" in kinds else "ok")

    @property
    def worst(self) -> str:
        """The worst finding in a few words (for the History list)."""
        import re
        for want in ("bad", "warn"):
            for i, (k, t) in enumerate(self.lines):
                if k == want:
                    if i in self.shorts:
                        return f"{'✖' if k == 'bad' else '⚠'} {self.shorts[i]}"
                    return re.split(r"[:(;.]", t)[0].strip()[:70]
        return ""


# ---- the run -------------------------------------------------------------------------------------------------------

def _wls(x, y, w):
    """Weighted straight line y = a + b·x: (a, b, cov 2×2, chi2 per dof)."""
    x, y, w = (np.asarray(v, dtype=float) for v in (x, y, w))
    W = np.sum(w)
    xm, ym = np.sum(w * x) / W, np.sum(w * y) / W
    sxx = np.sum(w * (x - xm) ** 2)
    if sxx <= 0:
        return float("nan"), float("nan"), np.full((2, 2), np.nan), float("nan")
    b = np.sum(w * (x - xm) * (y - ym)) / sxx
    a = ym - b * xm
    dof = max(1, len(x) - 2)
    chi2 = float(np.sum(w * (y - a - b * x) ** 2) / dof)
    var_b = 1.0 / sxx
    var_a = 1.0 / W + xm * xm / sxx
    cov_ab = -xm / sxx
    cov = np.array([[var_a, cov_ab], [cov_ab, var_b]]) * max(chi2, 1.0)
    return float(a), float(b), cov, chi2


def _saturation_level(arrs: list, step: int) -> float | None:
    """The level pixels pile up at in the brightest frames: the frame maximum when many pixels share it, more than sit
    one step below it (an ADC top). None: no pile-up. Full pixels at a level of their own scatter around it, and with few
    ADU per electron many of them share the maximum too, but fewer than sit just below."""
    best = None
    for a in arrs:
        m = float(np.max(a))
        n_at = int(np.count_nonzero(a >= m - 0.5 * step))
        n_below = int(np.count_nonzero((a >= m - 1.5 * step) & (a < m - 0.5 * step)))
        if n_at >= max(20, a.size * 0.0005) and n_at >= n_below:
            best = m if best is None else max(best, m)
    return best


def _well_level(raw: list, chans: tuple) -> tuple[float, float] | None:
    """Where the pixels fill, when they fill before the ADC tops out and so never pile up at one value: the photon noise
    grows with the light and then collapses, because a full pixel reads the same in both frames of a pair. (The mean level
    of the brightest pair past the collapse, how far its pixels scatter around it), any color: one sensor; or None when the
    brightest pairs are still noisy.
    Needs no gain, no bias level and no top of the range: it is what those are worked out from (issue 14)."""
    best = None
    for c in chans:
        pts = []
        for _p, mom in raw:
            m = mom[c]
            k = m.ma / m.mb if m.mb > 0 else 1.0
            pts.append((0.5 * (m.ma + m.mb), (m.va + k * k * m.vb - 2.0 * k * m.cab) / (1.0 + k * k), math.sqrt(max(m.va, 0.0))))
        pts.sort()
        while len(pts) > 2:
            x0, v0, _s = pts[0]
            i = max(range(len(pts)), key=lambda j: pts[j][1])
            slopes = [(v - v0) / (x - x0) for x, v, _s in pts[1:i + 1] if x > x0]
            # one pair far noisier than its neighbors (a flicker during the readout, a passing shadow) is no peak, nor is
            # anything in the dim half of the ladder: the noise peaks just before the pixels fill
            if (pts[i][0] - x0 < 0.5 * (pts[-1][0] - x0)
                    or len(slopes) > 2 and slopes[-1] > 1.5 * float(np.median(slopes))):
                pts.pop(i)
                continue
            break
        else:
            continue
        x, v, sd = pts[-1]
        if i > 0 and i < len(pts) - 1 and v < 0.5 * pts[i][1]:
            best = (x, sd) if best is None else max(best, (x, sd))
    return best


def _drop_panel_off(sc: Scan) -> None:
    """Leaves out flat pairs shot with the panel off (a check for stray light, say): at the bias level, or a longer
    exposure with almost none of a shorter one's light. Reads a small box in the middle of one frame of each pair. A
    ladder that is not labeled FLAT must look like one: brighter with each exposure, and well into the range."""
    ys, xs = region_of(sc.shape, 0.05)

    def level(f):
        return float(np.median(read_region(f.path, (ys, xs))))
    lv = {id(p): level(p.a) for p in sc.flat_pairs}
    floor = level(sc.bias_pairs[0].a) if sc.bias_pairs else min(lv.values())
    off = [p for p in sc.flat_pairs
           if (sc.bias_pairs and lv[id(p)] - floor < DARK_ADU)
           or lv[id(p)] - floor < DARK_SHARE * max(lv[id(q)] - floor for q in sc.flat_pairs if q.exptime <= p.exptime)]
    if sc.hand:
        by_t: dict = {}
        for p in sc.flat_pairs:
            if p not in off:
                by_t.setdefault(p.exptime, []).append(lv[id(p)] - floor)
        s = [float(np.median(by_t[t])) for t in sorted(by_t)]
        peak = max(lv.values())
        top = next((t for t in (4095.0, 16383.0) if 0.98 * t <= peak <= t), 65535.0)    # a 12- or 14-bit camera's own ADU
        # well into the range; a camera's own 12- or 14-bit ADU that never reached its top: a wide spread of light above
        # the bias frames instead (without them the dimmest frame's light is not known), and no pixel past 14 bits
        far = bool(s) and s[-1] >= HAND_TOP * top
        if s and not far and sc.bias_pairs and s[-1] >= HAND_SPAN * max(s[0], 1.0) and max(by_t) <= HAND_LONG:
            brightest = max(sc.flat_pairs, key=lambda p: lv[id(p)]).a
            far = float(np.max(read_region(brightest.path, (slice(0, sc.shape[0]), slice(0, sc.shape[1]))))) <= 16383.0
        if not far or any(b < 0.9 * a for a, b in zip(s, s[1:])):
            raise BenchError(_no_flats(2 * len(sc.flat_pairs), sc.hand))
    if not off or len(off) == len(sc.flat_pairs):
        return
    sc.flat_pairs = [p for p in sc.flat_pairs if p not in off]
    ts = ", ".join(f"{t:g}" for t in sorted({p.exptime for p in off}))
    sc.notes.append(("info", f"{len(off)} pair{'s' if len(off) != 1 else ''} at {ts} s left out: almost no light (the panel "
                             "was off)."))
    if len({p.exptime for p in sc.flat_pairs}) < MIN_RUNGS:
        raise BenchError(f"only {len({p.exptime for p in sc.flat_pairs})} different flat exposures with light on them: a photon "
                         "transfer curve needs at least 4 (10–20 is best)")


def run_bench(folder: str, region_name: str = DEFAULT_REGION, step=None, scan: Scan | None = None,
              bias_folder: str | None = None) -> BenchResult:
    """The whole bench run on a folder (and, optionally, bias frames from a folder of their own). BenchError (plain
    words) when it cannot be done."""
    sc = scan or scan_folder(folder, step, bias_folder)
    if sc.problems:
        raise BenchError(sc.problems[0])
    _drop_panel_off(sc)
    frac = REGIONS.get(region_name, REGIONS[DEFAULT_REGION])
    reg = region_of(sc.shape, frac)
    res = BenchResult(folder=folder, region=reg, region_name=region_name, shape=sc.shape, bayer=sc.bayer,
                      adu_step=1, setup=sc.setup)
    chans = ("R", "G", "B") if sc.bayer in fr.BAYER_PATTERNS else ("L",)
    for c in chans:
        res.channels[c] = ChannelResult(c)
    for k, t in sc.notes:
        res.add(k, t)
    temps = [fr.hfloat(f.header, *fr.TEMP_KEYS) for f in sc.frames]
    temps = [t for t in temps if t is not None]
    res.temp_c = float(np.median(temps)) if temps else None
    res.date = (str(sc.frames[0].header.get("DATE-OBS") or "")[:10]) or sp.now_iso()[:10]
    total = 2 * (len(sc.flat_pairs) + len(sc.bias_pairs))
    done = [0]

    mono = len(chans) == 1
    left, right = _strips(sc.shape)
    zone_of = {}                                       # mono: path → (center, left edge, right edge), raw ADU
    res.edge_pixels = ((reg[0].stop - reg[0].start) * (reg[1].stop - reg[1].start),
                       (reg[0].stop - reg[0].start) * (left.stop - left.start))

    def load(f: FrameInfo) -> np.ndarray:
        done[0] += 1
        if step:
            step(f"Reading frames… {done[0]} of {total}")
        if not mono:
            return read_region(f.path, reg)
        rows = read_region(f.path, (reg[0], slice(0, sc.shape[1])))      # the edges of the same rows too (1.4.0)
        mid = rows[:, reg[1]].copy()
        zone_of[f.path] = tuple(clipped_stats(a, 6.0)[0] for a in (mid, rows[:, left], rows[:, right]))
        return mid

    # ADU step from the first flat: a 12/14-bit camera scaled to 16 bits
    first = load(sc.flat_pairs[0].a)
    res.adu_step = fr.adu_step(first)
    q = res.adu_step ** 2 / 12.0                      # quantization variance per frame
    top_hdr = fr.hfloat(sc.flat_pairs[0].a.header, "DATAMAX", "SATURATE", "MAXADU")

    # bias pairs
    bias_lv = {c: [] for c in chans}
    bias_rn = {c: [] for c in chans}
    bias_blocks = {c: [] for c in chans}
    for p in sc.bias_pairs:
        A, B = load(p.a), load(p.b)
        pa, pb = channel_planes(A, sc.bayer), channel_planes(B, sc.bayer)
        for c in chans:
            ma, _, _ = clipped_stats(pa[c])
            mb, _, _ = clipped_stats(pb[c])
            _, sd, _ = clipped_stats(pa[c] - pb[c])
            bias_lv[c].append(0.5 * (ma + mb))
            bias_rn[c].append(math.sqrt(max(sd * sd / 2.0 - q, 0.0)))
            bias_blocks[c].append(block_mean(0.5 * (pa[c].astype(np.float64) + pb[c])))
    res.n_bias_pairs = len(sc.bias_pairs)

    # flat pairs: raw means and the difference variance (bias not yet subtracted: it cancels in the difference,
    # and the ratio correction is redone once the bias is known)
    ordered = sorted(sc.flat_pairs, key=lambda p: p.exptime)
    # the brightest pairs first: the level the pixels pile up at (saturation) is needed for every pair
    tops = ordered[-2:]
    cache = {}
    for p in tops:
        cache[id(p)] = (first if p.a is sc.flat_pairs[0].a else load(p.a), load(p.b))
    piled = _saturation_level([x for ab in cache.values() for x in ab], res.adu_step)
    peak = max(float(np.max(x)) for ab in cache.values() for x in ab)
    if not (top_hdr and top_hdr >= peak):              # none, or pixels above it: not where this camera stops
        top_hdr = None
    sat_level = piled if piled is not None else top_hdr or 65535.0 - (res.adu_step - 1)
    sat_at = sat_level - 0.5 * res.adu_step
    raw, twins = [], []
    for i, p in enumerate(ordered):
        if id(p) in cache:
            A, B = cache.pop(id(p))
        else:
            A = first if p.a is sc.flat_pairs[0].a else load(p.a)
            B = load(p.b)
        if np.array_equal(A, B) and np.count_nonzero(A >= sat_at) < 0.5 * A.size:
            # one frame twice: no noise between them, as if the pixels were full (two clipped frames are alike by right)
            twins.append(p)
            continue
        pa, pb = channel_planes(A, sc.bayer), channel_planes(B, sc.bayer)
        raw.append((p, {c: pair_moments(pa[c], pb[c], sat_at) for c in chans}))
        if res.thumb is None and i == len(ordered) // 3:
            res.thumb, res.thumb_scale = _thumb(p.a.path, sc.shape)
    if twins:
        sc.flat_pairs = [p for p in sc.flat_pairs if p not in twins]
        res.add("warn", f"⚠ {len(twins)} pair{'s' if len(twins) != 1 else ''} at "
                        + ", ".join(f"{t:g}" for t in sorted({p.exptime for p in twins})) + " s left out: both frames are the "
                        "same picture (a copy), so there is no noise to compare.", short="a flat was copied")
        if len({p.exptime for p in sc.flat_pairs}) < MIN_RUNGS:
            raise BenchError(f"only {len({p.exptime for p in sc.flat_pairs})} different flat exposures are left without the "
                             "pairs whose two frames are the same picture: a photon transfer curve needs at least 4")
    # the range the fits below work in (2 to 70 % of it, …) ends where the light did, not at the top of the file
    range_top = sat_level
    if piled is None:
        well = _well_level(raw, chans)
        brightest = max(0.5 * (mom[c].ma + mom[c].mb) for _p, mom in raw for c in chans)
        if well is not None and well[0] < sat_level:
            res.saturation_how, range_top = "well", well[0]
        else:
            range_top = min(sat_level, brightest)
            res.saturation_how = "header" if top_hdr else "unknown" if brightest < LOW_LADDER * sat_level else "file"
    full_top = range_top if res.saturation_how == "well" else sat_level          # _mark_full: what a full pair is held to
    # full pixels scatter around their level: the saturation saved sits under nearly all of them, or a full pixel in a
    # star would be missed half the time
    res.saturation_adu = full_top - min(3.0 * well[1], 0.02 * full_top) if res.saturation_how == "well" else full_top
    res.range_top_adu = range_top

    # the bias level per channel: measured from the bias pairs, unless those saw light
    lit = False
    if sc.bias_pairs:
        lv = {c: float(np.median(bias_lv[c])) for c in chans}
        rn = {c: float(np.median(bias_rn[c])) for c in chans}
        why = []
        if len(chans) == 3:
            spread = max(lv.values()) - min(lv.values())
            if spread > max(15.0, 4.0 * max(rn.values())):
                lit = True
                why.append("the colors' levels differ")
            # panel light reaches each color in proportion to that color's brightness in the flats; one ADC gives
            # every color the same bias, so a bias level that follows the flats' colors means light got in
            rates = {c: raw[len(raw) // 3][1][c].ma - raw[0][1][c].ma for c in chans}
            if all(r > 0 for r in rates.values()):
                x = np.array([rates[c] for c in chans])
                y = np.array([lv[c] for c in chans])
                k = float(np.polyfit(x, y, 1)[0]) if np.ptp(x) > 0 else 0.0
                leak = k * float(x.max())
                if leak > 4.0 and leak > 0.25 * max(rn.values()) and \
                        np.argmax(y) == np.argmax(x) and np.argmin(y) == np.argmin(x):
                    lit = True
                    why.append("their levels follow the flats' colors")
        dim = min((raw[0][1][c].ma for c in chans), default=float("inf"))
        if any(v > dim for v in lv.values()):
            lit = True
            why.append("they are brighter than the dimmest flat")
        # the flats' pattern in the bias frames: a mid-ladder pair well below saturation
        res.bias_light = {}
        zs = []
        for c in chans:
            mid = [m for _, mom in raw for m in [mom[c]] if m.n_sat == 0 and 0.5 * (m.ma + m.mb) - lv[c] >
                   20 * max(rn[c], 1.0) and 0.5 * (m.ma + m.mb) < lv[c] + 0.6 * (range_top - lv[c])]
            if not mid or not bias_blocks[c]:
                continue
            fb = max(mid, key=lambda m: m.ma).blocks
            bb = np.mean(bias_blocks[c], axis=0)
            z, slope = light_in_bias(bb, fb)
            res.bias_light[c] = (z, slope)
            if math.isfinite(z):
                zs.append((z, slope, rn[c]))
        if zs:
            z_all = sum(z for z, _, _ in zs) / math.sqrt(len(zs))
            if z_all > 5.0 and np.median([s for _, s, _ in zs]) > max(2.0, 0.5 * max(r for _, _, r in zs)):
                lit = True
                why.append("they carry the flats' pattern")
        if lit:
            res.lit_bias = True
            res.add("bad", f"✖ The bias frames saw light ({'; '.join(why) or 'checks'}; levels " +
                    ", ".join(f"{c} {lv[c]:.0f}" for c in chans) + " ADU), so the panel or room light reached the "
                    "sensor. Read noise cannot be measured from them, and the bias level is worked out from the "
                    "flats instead. Shoot bias pairs again with the panel OFF and the scope capped.",
                    short="bias frames saw light")
        else:
            for c in chans:
                ch = res.channels[c]
                ch.bias_adu, ch.bias_source = lv[c], "measured"
                ch.read_noise_adu = rn[c]
            # ZWO cameras put the bias near 10 ADU per OFFSET step (16-bit files): a level well above that hints at
            # a little light the other checks could not see
            h0 = sc.bias_pairs[0].a.header
            off = fr.hfloat(h0, "OFFSET")
            inst = str(h0.get("INSTRUME") or "")
            if off and off > 0 and res.adu_step == 1 and inst.upper().startswith("ZWO"):
                want = 10.0 * off
                got = float(np.mean(list(lv.values())))
                if got > 1.03 * want + 8.0:
                    res.add("warn", f"⚠ The bias level ({got:,.0f} ADU) is above what OFFSET {off:g} gives on a ZWO "
                                    f"camera (about {want:,.0f}): the bias frames may have seen a little light, which "
                                    "would make the read noise come out high. Check that the scope was capped and the "
                                    "panel off.", short="bias higher than OFFSET suggests")

    # per channel PTC; with no clean bias frames, a known read noise (profile or spec) sharpens the derived bias
    rn_hint = None
    res.rn_hint_source = None
    if not any(ch.bias_source == "measured" for ch in res.channels.values()):
        try:
            import instrument
            cam = instrument.camera_in_use(sc.setup)
            if cam.source("read_noise_e") not in ("estimate", "none"):
                rn_hint = cam.value("read_noise_e")
                res.rn_hint_source = cam.source("read_noise_e")
        except Exception:                                  # a hint only: never stops the run
            rn_hint = None
    for c in chans:
        _channel(res.channels[c], raw, c, q, sat_level, range_top, full_top, res.adu_step, rn_hint_e=rn_hint)
    # a bias worked out from the flats: one level for all colors (one ADC), each color's own estimate is noisier
    derived = [res.channels[c].bias_adu for c in chans if res.channels[c].bias_source == "derived"]
    if len(chans) > 1 and len(derived) == len(chans):
        common = float(np.median(derived))
        for c in chans:
            ch = res.channels[c]
            ch.bias_adu = common
            _channel(ch, raw, c, q, sat_level, range_top, full_top, res.adu_step, derive=False, rn_hint_e=rn_hint)
            ch.bias_source = "derived"
    # 1.0.0: pairs off the line alike in every color (the light), the color-ratio curve, the light's steadiness,
    # and which of the two answers sets each color's linear limit; then the gain on the straight part, and full well
    _common_mode(res)
    for c in chans:
        _walk(res.channels[c], res.channels[c].pairs)
    res.drift_pct = _drift(res, raw)
    _ratio_linearity(res)
    if mono:
        _edge_linearity(res, {p.order: (zone_of[p.a.path], zone_of[p.b.path]) for p in sc.flat_pairs},
                        [zone_of[f.path] for p in sc.bias_pairs for f in (p.a, p.b)])
    _light(res)
    _choose_limit(res)
    for c in chans:
        _finish_channel(res.channels[c], sat_level, range_top)
    for c in chans:
        ch = res.channels[c]
        if not math.isnan(ch.gain) and not math.isnan(ch.read_noise_adu):
            ch.read_noise_e = ch.read_noise_adu * ch.gain

    # camera-wide values
    good = [res.channels[c] for c in chans if math.isfinite(res.channels[c].gain)]
    if not good:
        raise BenchError("no flat pairs fell in the straight part of the curve, so the gain cannot be measured "
                         "(are they all saturated, or all very dark?)")
    w = np.array([1.0 / max(ch.gain_sigma, 1e-9) ** 2 for ch in good])
    g = np.array([ch.gain for ch in good])
    res.gain = float(np.sum(w * g) / np.sum(w))
    res.gain_sigma = float(max(1.0 / math.sqrt(np.sum(w)), np.std(g) / math.sqrt(len(g)) if len(g) > 1 else 0.0))
    rne = [ch.read_noise_e for ch in good if math.isfinite(ch.read_noise_e)]
    res.read_noise_e = float(np.median(rne)) if rne else float("nan")
    res.bias_adu = float(np.mean([ch.bias_adu for ch in good])) if all(
        ch.bias_source == "measured" for ch in good) else float("nan")
    fw = [ch.full_well_e for ch in good if math.isfinite(ch.full_well_e)]
    res.full_well_e = float(min(fw)) if fw else float("nan")
    # one ADC reads every color: a level any color stayed linear at holds for all, unless a color bent sooner
    bends = [ch.linear_limit_adu for ch in good if math.isfinite(ch.linear_limit_adu) and not ch.linear_is_bound]
    bounds = [ch.linear_limit_adu for ch in good if math.isfinite(ch.linear_limit_adu) and ch.linear_is_bound]
    if bends:
        res.linear_limit_adu = float(min(bends))
        res.linear_is_bound = False
    elif bounds:
        res.linear_limit_adu = float(max(bounds))
        res.linear_is_bound = True
        # 1.3.0 (Fable FLUX-3): no color bent, and one ADC reads them all: a color whose own "at least" is lower
        # (its ladder stopped before it got that bright) gets the camera's level, so SHOBS-P and SHOBS-SCHED, which
        # read a color's own limit first, do not cut exposures or set stars aside below where the sensor is linear
        for ch in good:
            if (math.isfinite(ch.linear_limit_adu) and ch.linear_is_bound
                    and ch.linear_limit_adu < res.linear_limit_adu - 0.5):      # rounding is no difference
                ch.linear_limit_how = (f"the camera's level (one ADC reads every color; this color's own pairs "
                                       f"reached {ch.linear_limit_adu:,.0f} ADU)")
                ch.linear_limit_adu = res.linear_limit_adu
    off = [(ch.t_offset, ch.t_offset_sigma) for ch in good if math.isfinite(ch.t_offset)]
    if off:
        wo = np.array([1.0 / max(s, 1e-6) ** 2 for _, s in off])
        res.t_offset = float(np.sum(wo * np.array([o for o, _ in off])) / np.sum(wo))
        # the colors share exposures, panel and bias frames: their errors are not independent, so the camera-wide
        # value is no better known than the best single color
        res.t_offset_sigma = float(min(s for _, s in off))
    res.n_flat_pairs = len(sc.flat_pairs)
    _findings(res, sc)
    res.summary = summary_of(res)
    return res


def _thumb(path: str, shape: tuple):
    try:
        f = max(1, int(math.ceil(max(shape) / 600)))
        frame = fr.read_frame(path)
        d = frame.data
        h, w = d.shape[0] // f * f, d.shape[1] // f * f
        return d[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)).astype(np.float32), f
    except (fr.FrameError, ValueError, MemoryError):
        return None, 1


@dataclass
class Moments:
    """What one pair leaves behind in one color (so no pixels are kept): the two clipped means, the variances of
    each frame and their covariance on the same clipped pixels, and the top of each frame's pixel values."""
    ma: float
    mb: float
    va: float
    vb: float
    cab: float
    n: int
    n_sat: int                      # pixels at saturation (the larger count of the two frames)
    size: int
    blocks: np.ndarray | None = None  # the pair's average in 16×16 blocks: its large-scale pattern


BLOCK = 16


def block_mean(a: np.ndarray, n: int = BLOCK) -> np.ndarray:
    h, w = a.shape[0] // n * n, a.shape[1] // n * n
    if h == 0 or w == 0:
        return np.zeros((0, 0))
    return a[:h, :w].reshape(h // n, n, w // n, n).mean(axis=(1, 3))


def pair_moments(A: np.ndarray, B: np.ndarray, sat_at: float) -> Moments:
    a = np.asarray(A, dtype=np.float64).ravel()
    b = np.asarray(B, dtype=np.float64).ravel()
    ma0, mb0 = float(np.median(a)), float(np.median(b))
    k0 = ma0 / mb0 if mb0 > 0 else 1.0
    d = a - k0 * b
    _, sd, _ = clipped_stats(d)
    md = float(np.median(d))
    keep = np.isfinite(d) & (np.abs(d - md) <= 5.0 * sd) if sd > 0 else np.isfinite(d)
    a, b = a[keep], b[keep]
    ma, mb = float(a.mean()), float(b.mean())
    va = float(np.mean((a - ma) ** 2))
    vb = float(np.mean((b - mb) ** 2))
    cab = float(np.mean((a - ma) * (b - mb)))
    n_sat = max(int(np.count_nonzero(A >= sat_at)), int(np.count_nonzero(B >= sat_at)))
    blocks = block_mean(0.5 * (np.asarray(A, dtype=np.float64) + np.asarray(B, dtype=np.float64)))
    return Moments(ma, mb, va, vb, cab, int(a.size), n_sat, int(A.size), blocks)


def light_in_bias(bias_blocks: np.ndarray, flat_blocks: np.ndarray) -> tuple[float, float]:
    """Did light reach the bias frames? Their large-scale pattern is compared with a flat's (vignetting, dust): a
    bias that saw the panel carries the flat's pattern. Returns (significance z of the bias's share of the flat
    pattern, the light level in ADU it implies). The slope is unbiased even when the leaked light's own noise hides
    the pattern, so its significance (slope / its standard error) is the test, not the correlation."""
    if bias_blocks.size < 12 or bias_blocks.shape != flat_blocks.shape:
        return float("nan"), float("nan")
    f = flat_blocks / max(float(np.mean(flat_blocks)), 1e-9) - 1.0
    b = bias_blocks - float(np.mean(bias_blocks))
    sf = float(np.std(f))
    if sf <= 0:
        return 0.0, 0.0
    slope = float(np.mean(f * b) / (sf * sf))          # ADU of bias pattern per unit of relative flat pattern
    resid = b - slope * f
    se = float(np.std(resid)) / (sf * math.sqrt(f.size))
    return (slope / se if se > 0 else 0.0), slope


def _channel(ch: ChannelResult, raw: list, c: str, q: float, sat_level: float, range_top: float, full_top: float, step: int,
             derive: bool = True, rn_hint_e: float | None = None) -> None:
    """Fill one color's PTC, linearity and timing from the flat pairs (raw: [(Pair, {ch: Moments})]). derive=False:
    keep ch.bias_adu as given (a common level for all colors)."""
    stats = []
    for p, mom in raw:
        m = mom[c]
        sat_frac = m.n_sat / max(m.size, 1)
        stats.append((p, m, sat_frac))

    def measure(bias):
        out = []
        for p, m, sat_frac in stats:
            sa, sb = m.ma - bias, m.mb - bias
            k = sa / sb if sb > 0 else 1.0
            vd = m.va + k * k * m.vb - 2.0 * k * m.cab
            var = vd / (1.0 + k * k) - q
            mean_raw = 0.5 * (m.ma + m.mb)
            ps = PairStat(p.exptime, p.order, (p.a.name, p.b.name), mean_raw, mean_raw - bias, var,
                          abs(var) * math.sqrt(2.0 / max(m.n, 2)), (sa / sb) if sb > 0 else float("nan"), sat_frac,
                          t_mid=p.t_mid if math.isfinite(p.t_mid) else float(p.order))
            ps.saturated = sat_frac > SAT_FRACTION or mean_raw >= sat_level - 2 * step
            out.append(ps)
        return out

    def fit(pts, bias):
        _fit_gain(ch, pts, range_top - bias)
        if _mark_full(ch, pts, full_top - bias):
            _fit_gain(ch, pts, range_top - bias)

    bias = ch.bias_adu if math.isfinite(ch.bias_adu) else 0.0     # provisional 0: the PTC slope does not care
    pts = measure(bias)
    fit(pts, bias)
    if derive and ch.bias_source != "measured" and math.isfinite(ch.gain) and math.isfinite(ch.ptc_intercept):
        # V = (M − bias)/g + RN²  →  intercept on raw means = −bias/g + RN²; RN² is small next to bias/g
        rn2 = ch.read_noise_adu ** 2 if math.isfinite(ch.read_noise_adu) else ((rn_hint_e or 0.0) / ch.gain) ** 2
        b_est = (rn2 - ch.ptc_intercept) * ch.gain
        lo = min(s[1].ma for s in stats)
        if 0 <= b_est < lo:
            ch.bias_adu, ch.bias_source = b_est, "derived"
            pts = measure(b_est)
            fit(pts, b_est)
    ch.pairs = pts
    ch.saturation_adu = full_top
    _fit_linearity(ch, pts, range_top)


def _finish_channel(ch: ChannelResult, sat_level: float, range_top: float) -> None:
    """Once the linear limit is settled (time ladder or color ratio): the gain again on the straight part only (a
    bending response bends the variance three times as fast), and the full well."""
    pts = ch.pairs
    if not math.isfinite(ch.bias_adu):
        return
    if math.isfinite(ch.linear_limit_adu):
        lin_top = ch.linear_limit_adu - ch.bias_adu
        for tol in (0.3, 0.5):
            def dev(p):
                # the light-free curve when there is one (an unsteady panel makes the time ladder's deviations noise)
                return p.sensor_dev_pct if math.isfinite(p.sensor_dev_pct) else p.deviation_pct
            straight = [p for p in pts if not p.saturated and 0 < p.signal <= lin_top and p.var > 0 and
                        (not math.isfinite(dev(p)) or abs(dev(p)) <= tol)]
            if len(straight) >= 4:
                _fit_gain(ch, pts, range_top - ch.bias_adu, only=straight)
                break
    _full_well(ch, pts, sat_level)


def _mark_full(ch: ChannelResult, pts: list, top: float) -> bool:
    """Pairs whose pixels are full (the well, not the ADC, stopped them, so no pile-up at one value): the variance
    has collapsed far below what the gain predicts. Marked saturated; True when any were newly marked."""
    if not math.isfinite(ch.gain):
        return False
    new = False
    for p in pts:
        if not p.saturated and p.signal > 0.3 * top and p.var < 0.5 * p.signal / ch.gain:
            p.saturated = True
            new = True
    return new


def _fit_gain(ch: ChannelResult, pts: list, top: float, only: list | None = None) -> None:
    """The straight part of the PTC: pairs between 2 % and 70 % of the range (not saturated), refitted after
    dropping points more than 4 σ off the line (a flickering pair, a pixel defect). only: use just these pairs."""
    ok = only if only is not None else [p for p in pts if not p.saturated and p.var > 0
                                        and 0.02 * top <= p.signal <= 0.70 * top]
    if only is None and len(ok) < 3:
        ok = [p for p in pts if not p.saturated and p.var > 0 and p.signal > 0]
        ok = sorted(ok, key=lambda p: p.signal)[: max(3, len(ok) * 2 // 3)]
    for p in pts:
        p.used_gain = False
    if len(ok) < 3:
        ch.gain = ch.gain_sigma = float("nan")
        return
    for _ in range(3):
        x = np.array([p.signal for p in ok])
        y = np.array([p.var for p in ok])
        w = 1.0 / np.array([max(p.var_err, 1e-6) for p in ok]) ** 2
        a, b, cov, chi2 = _wls(x, y, w)
        if not (b > 0):
            ch.gain = ch.gain_sigma = float("nan")
            return
        resid = (y - a - b * x) / np.sqrt(1.0 / w) / math.sqrt(max(chi2, 1.0))
        bad = np.abs(resid) > 4.0
        if not bad.any() or len(ok) - bad.sum() < 3:
            break
        ok = [p for p, bd in zip(ok, bad) if not bd]
    for p in ok:
        p.used_gain = True
    ch.gain = 1.0 / b
    ch.gain_sigma = math.sqrt(cov[1, 1]) / (b * b)
    ch.ptc_intercept = a
    ch.n_gain = len(ok)


def _reference(pts: list) -> tuple[float, list]:
    """The repeated (reference) exposure: the unsaturated exposure shot as the most pairs (ties: the widest spread in
    time). (exposure, its pairs in time order); (nan, []) when nothing was repeated."""
    by_t: dict = {}
    for p in pts:
        if not p.saturated and p.signal > 0 and p.exptime > 0:
            by_t.setdefault(p.exptime, []).append(p)
    rep = [v for v in by_t.values() if len(v) > 1]
    if not rep:
        return float("nan"), []
    best = max(rep, key=lambda v: (len(v), max(q.t_mid for q in v) - min(q.t_mid for q in v)))
    return best[0].exptime, sorted(best, key=lambda q: q.t_mid)


def _light_at(refs: list, t: float, value) -> float:
    """The reference exposure's value(pair) at time t, relative to its mean: straight lines between the reference pairs,
    flat beyond the first and last."""
    tr = np.array([q.t_mid for q in refs], dtype=float)
    vr = np.array([value(q) for q in refs], dtype=float)
    return float(np.interp(t, tr, vr) / np.mean(vr))


def _fit_linearity(ch: ChannelResult, pts: list, range_top: float) -> None:
    """The time ladder: the raw mean level against exposure, M = c + rate·t, fitted on the pairs between 2 % and 30 %
    of the range; each pair's deviation from that line, in percent of its exposure's signal (rate·t). When an exposure
    was repeated through the ladder (reference pairs), the light's drift between them is taken out first: each pair's
    signal is divided by the reference's level at that time (straight lines between the references). The linear
    limit: _walk(). Working on raw levels keeps the linearity independent of the bias: c is the bias plus rate ×
    timing offset, and the offset comes out only when the bias was measured."""
    ch.linear_limit_adu, ch.linear_limit_how, ch.linear_is_bound = float("nan"), "", False
    ch.max_dev_pct = ch.rate = ch.t_offset = ch.t_offset_sigma = ch.lin_intercept = float("nan")
    ch.n_lin = 0
    ch.drift_corrected = False
    for p in pts:
        p.used_lin = False
        p.deviation_pct = float("nan")
    good = [p for p in pts if not p.saturated and p.exptime > 0]
    if len(good) < 3:
        return
    floor = ch.bias_adu if math.isfinite(ch.bias_adu) else 0.0
    level = {id(p): p.mean_raw for p in pts}
    _t_ref, refs = _reference(pts)
    if refs and math.isfinite(ch.bias_adu) and len({q.t_mid for q in refs}) > 1:
        for p in pts:
            if p.exptime > 0 and p.signal > 0:
                level[id(p)] = ch.bias_adu + p.signal / _light_at(refs, p.t_mid, lambda q: q.signal)
        ch.drift_corrected = True
    lo_raw = min(level[id(p)] for p in good)
    rng = range_top - (ch.bias_adu if math.isfinite(ch.bias_adu) else lo_raw)
    base = [p for p in good if 0.02 * rng <= level[id(p)] - floor <= 0.30 * rng]
    if len({p.exptime for p in base}) < 3:
        base = sorted(good, key=lambda p: p.exptime)[: max(3, len(good) // 2)]
    if len({p.exptime for p in base}) < 2:
        return
    t = np.array([p.exptime for p in base])
    m = np.array([level[id(p)] for p in base])
    w = 1.0 / np.maximum((m - floor) * 0.002, 1.0) ** 2            # ~0.2 % per pair: panel and photon noise
    c, b, cov, _ = _wls(t, m, w)
    if not (b > 0):
        return
    ch.rate = b
    if ch.bias_source == "measured":
        ch.t_offset = (c - ch.bias_adu) / b
        ch.t_offset_sigma = math.sqrt(cov[0, 0] / b ** 2 + (c - ch.bias_adu) ** 2 * cov[1, 1] / b ** 4
                                      - 2 * (c - ch.bias_adu) * cov[0, 1] / b ** 3) \
            if np.all(np.isfinite(cov)) else float("nan")
    ch.lin_intercept = c
    for p in base:
        p.used_lin = True
    ch.n_lin = len(base)
    for p in pts:
        if p.exptime > 0:
            p.deviation_pct = 100.0 * (level[id(p)] - c - b * p.exptime) / (b * p.exptime)
    _walk(ch, pts)


def _walk(ch: ChannelResult, pts: list) -> None:
    """The time ladder's linear limit: walk up the ladder; the last pair within ±LIN_TOL_PCT before the first one
    outside it (0.6.1, #3: the measured pair itself, never interpolated toward the first bad one). A pair off the line
    by the same amount in every color (common_mode, 1.0.0) is the light at that exposure, not the sensor: stepped
    over, and named. Fills ch.linear_limit_* and ch.ladder_* (the time ladder's own answer)."""
    ch.linear_limit_adu, ch.linear_limit_how, ch.linear_is_bound = float("nan"), "", False
    ch.max_dev_pct = float("nan")
    ladder = sorted([p for p in pts if p.exptime > 0 and math.isfinite(p.deviation_pct)], key=lambda p: p.signal)
    last_ok, first_bad = None, None
    skipped = []
    for p in ladder:
        if p.saturated:
            first_bad = first_bad or p
            break
        if abs(p.deviation_pct) <= LIN_TOL_PCT:
            last_ok = p
        elif p.common_mode:
            skipped.append(p)
        else:
            first_bad = p
            break
    note = ""
    if skipped:
        note = ("; stepped over " + ", ".join(f"{q.exptime:g} s ({q.deviation_pct:+.2f} %)" for q in skipped) +
                ": off by the same amount in every color, so the light changed at that exposure, not the sensor "
                "(repeat it to check)")
    if last_ok is None:
        ch.ladder_limit_adu, ch.ladder_is_bound, ch.ladder_how = float("nan"), False, ""
        return
    lim = last_ok.mean_raw
    if first_bad is not None and not first_bad.saturated and math.isfinite(first_bad.deviation_pct):
        how = (f"the last pair within ±{LIN_TOL_PCT:g} % ({last_ok.mean_raw:,.0f} ADU, {last_ok.deviation_pct:+.2f} %); "
               f"the next, at {first_bad.mean_raw:,.0f} ADU, is off by {first_bad.deviation_pct:+.2f} %")
        back = [q for q in ladder if q.signal > first_bad.signal and not q.saturated
                and abs(q.deviation_pct) <= LIN_TOL_PCT]
        if back:
            how += (f"; {len(back)} brighter pair{'s' if len(back) > 1 else ''} came back within tolerance, so that "
                    "pair may be a stray (flicker): repeat that exposure to check")
    elif first_bad is not None and first_bad.saturated:
        how = (f"straight up to the brightest unsaturated pair ({last_ok.mean_raw:,.0f} ADU); the next pair "
               "saturated, so the limit is at least that")
        ch.linear_is_bound = True
    else:
        how = "straight up to the brightest pair shot; the limit may be higher"
        ch.linear_is_bound = True
    ch.linear_limit_adu = float(lim)
    ch.linear_limit_how = how + note
    below = [abs(p.deviation_pct) for p in ladder if p.mean_raw <= lim and math.isfinite(p.deviation_pct)
             and not p.common_mode]
    ch.max_dev_pct = float(max(below)) if below else float("nan")
    ch.ladder_limit_adu, ch.ladder_is_bound, ch.ladder_how = ch.linear_limit_adu, ch.linear_is_bound, ch.linear_limit_how


def _full_well(ch: ChannelResult, pts: list, sat_level: float) -> None:
    """Full well: the level the mean signal stops at (the plateau of the saturated pairs) times the gain. When that
    plateau is the ADC's top (pixels pile up at one value), the ADC stops first and the sensor's true well may be
    deeper: said so."""
    if not math.isfinite(ch.gain):
        return
    full = [p for p in pts if p.saturated]
    if not full:
        return
    near_top = sat_level - 0.01 * (sat_level - ch.bias_adu)
    # 1.3.0 (Fable FLUX-6): a pair counts as saturated once 0.1 % of its pixels clip, but only a pair that is MOSTLY
    # clipped (over half its pixels, or its mean within 1 % of the top) shows the plateau; a pair that only grazes
    # the top has a mean 1-2 % under it and would read low, and as "the pixels fill first"
    deep = [p for p in full if p.sat_frac > 0.5 or p.mean_raw >= near_top]
    top = max(full, key=lambda p: p.mean_raw)
    below = [p for p in pts if not p.saturated and p.signal > 0 and p.exptime < top.exptime]
    prev = max(below, key=lambda p: p.exptime) if below else None
    still_rising = bool(prev and top.sat_frac > 0 and
                        top.mean_raw - ch.bias_adu >= 0.97 * prev.signal * top.exptime / prev.exptime)
    if deep:
        plateau = max(p.mean_raw for p in deep)
    elif still_rising:
        # only grazing pairs, their mean still on the straight line (not a plateau): the pixels that clipped
        # stopped at the saturation level, which is where the camera stops recording
        plateau = float(sat_level)
    else:
        plateau = max(p.mean_raw for p in full)   # a real plateau under the top (the pixels fill unevenly)
    if plateau >= near_top:
        plateau = float(sat_level)                # the ADC tops out first: (saturation − bias) × gain, as documented
    ch.full_well_e = (plateau - ch.bias_adu) * ch.gain
    ch.full_well_how = "ADC top" if plateau >= near_top else "well"
    ch.plateau_adu = plateau


def _drift(res: BenchResult, raw: list) -> float:
    """Panel drift, %: pairs repeated at one exposure compared (in the brightest linear channel); NaN when no
    exposure was repeated (the frame-to-frame ratio of each pair is reported separately, as flicker)."""
    c = max(res.channels, key=lambda k: res.channels[k].rate if math.isfinite(res.channels[k].rate) else -1)
    ch = res.channels[c]
    by_t: dict = {}
    for p in ch.pairs:
        if not p.saturated and p.signal > 0:
            by_t.setdefault(p.exptime, []).append(p)
    rep = [sorted(v, key=lambda p: p.order) for v in by_t.values() if len(v) > 1]
    if rep:
        worst = max(rep, key=lambda v: abs(v[-1].signal / v[0].signal - 1))
        return 100.0 * (worst[-1].signal / worst[0].signal - 1.0)
    return float("nan")


def _by_order(res: BenchResult) -> list:
    """[(order, {ch: PairStat})] for the flat pairs, in shooting order."""
    out: dict = {}
    for c, ch in res.channels.items():
        for p in ch.pairs:
            out.setdefault(p.order, {})[c] = p
    return sorted(out.items())


def _common_mode(res: BenchResult) -> None:
    """A pair off the time ladder's line by the same amount in every color, while the colors sit at clearly different
    levels, is the light at that exposure (flicker, a step in the panel's power): a sensor bend depends on the level, so
    it would hit the colors differently. Marked common_mode in every color (1.0.0; 8 Nov 2026, Ladder 27Oct26)."""
    res.common_mode = []
    if len(res.channels) < 2:
        return
    for _o, by in _by_order(res):
        ps = [p for p in by.values() if not p.saturated and p.signal > 0 and math.isfinite(p.deviation_pct)]
        if len(ps) < 2:
            continue
        lv = [p.signal for p in ps]
        if min(lv) / max(lv) > RATIO_MAX_K:
            continue                                    # colors too alike in level to tell light from a bend
        d = [p.deviation_pct for p in ps]
        if min(abs(x) for x in d) <= LIN_TOL_PCT or not (all(x > 0 for x in d) or all(x < 0 for x in d)):
            continue
        mean = float(np.mean(np.abs(d)))
        if max(d) - min(d) <= max(0.25 * mean, 0.3):
            for p in by.values():
                p.common_mode = True
            res.common_mode.append(ps[0].exptime)


def _ratio_linearity(res: BenchResult) -> None:
    """The color-ratio check (one-shot-color cameras): in every frame the colors see the SAME light, so the ratio of
    a dimmer color to a brighter one cancels the panel's brightness, its drift and its steps. One sensor and one ADC
    read every color, so the response f(level) is one curve: the ratio (dim/bright, over its value on the straight
    base) is f(dim level) / f(bright level). Walking up the brighter color's level and taking f at the dimmer level
    from the points already found (f = 1 on the base, 2–30 % of the range, as the time ladder assumes) chains the
    ratios into the whole curve, a gentle bend included. A color drift in time (the panel's color changes as it
    warms) is taken out from the repeated (reference) exposure, like the time ladder's brightness drift."""
    res.ratio_curve, res.ratio_limit_adu, res.ratio_is_bound, res.ratio_how = [], float("nan"), False, ""
    res.ratio_why_not, res.ratio_noise_pct = "", float("nan")
    chans = list(res.channels)
    if len(chans) < 3:
        return                                          # mono: _edge_linearity
    if not all(math.isfinite(res.channels[c].bias_adu) for c in chans):
        res.ratio_why_not = "the bias level is not known"
        return
    if not all(res.channels[c].bias_source == "measured" for c in chans):
        # a bias error δ puts δ(1 − k)/S into the ratio, largest on the dim pairs the curve is anchored on: a linear
        # sensor could come out "bending" (Fable review 1.0.0, MUST 2)
        res.ratio_why_not = ("the bias level was worked out from the flats, not measured from clean bias frames; the "
                             "color ratio needs it to a few ADU")
        return
    sat = res.range_top_adu
    rng = {c: sat - res.channels[c].bias_adu for c in chans}
    rows, allok = [], []
    for _o, by in _by_order(res):
        if len(by) < len(chans) or next(iter(by.values())).exptime <= 0:
            continue
        ok = {c: p for c, p in by.items() if not p.saturated and p.signal > 0.02 * rng[c]}
        if len(ok) < 2:
            continue
        allok.append(ok)
        hi = max(ok, key=lambda c: ok[c].signal)
        lows = [c for c in ok if c != hi and ok[c].signal <= RATIO_MAX_K * ok[hi].signal]
        if not lows:
            continue
        lo = min(lows, key=lambda c: ok[c].signal)                  # the most contrast: the fewest chain steps
        rows.append((ok[hi], ok[lo], hi, lo))
    if not allok:
        res.ratio_why_not = "no pair had two unsaturated colors above 2 % of the range"
        return
    if not rows:
        res.ratio_why_not = (f"the colors were too alike in brightness (within {100 * (1 - RATIO_MAX_K):.0f} % of "
                             "each other): a bend would show in both and cancel. A light with a color cast (a warm "
                             "panel, or paper over it) makes the check work")
        return
    combos = {(h, l) for _a, _b, h, l in rows}
    # the anchor zone: the dimmest 12 % of the range, where the response is surely straight; a ladder too bright for
    # two pairs there in every color pairing (27 Oct 2026) is anchored on 20 % (a bend there is ~0.1 %), and says so.
    # Never further up: a base that has begun to bend makes the whole curve soft (Fable review 1.0.0)
    def n_dim(hc, lc, z):
        return sum(1 for ok in allok if hc in ok and lc in ok and ok[hc].signal <= z * rng[hc])
    zone = 0.12 if all(n_dim(h, l, 0.12) >= 2 for h, l in combos) else 0.20
    res.ratio_anchor_pct = 100.0 * zone
    rho0, refs = {}, {}
    noise = []
    for hc, lc in combos:
        # every pair where both colors were measured (not only those where this pairing was picked): a pairing taken
        # up once the brightest color saturates still has its own straight base and reference exposures
        these = [(ok[hc], ok[lc]) for ok in allok if hc in ok and lc in ok]
        # the color drift: the ratio at the reference exposure, through time
        _t, rp = _reference([a for a, _b in these])
        rb = {a.order: b for a, b in these}
        rp = [q for q in rp if q.order in rb]
        refs[(hc, lc)] = [(q.t_mid, rb[q.order].signal / q.signal) for q in rp] if len(rp) > 1 else []

        def drift(a, key=(hc, lc)):
            r = refs[key]
            if len(r) < 2 or len({t for t, _v in r}) < 2:
                return 1.0
            tr = np.array([t for t, _v in r])
            vr = np.array([v for _t, v in r])
            return float(np.interp(a.t_mid, tr, vr) / np.mean(vr))
        # the ratio's own value: from the pairs in the anchor zone
        base = [b.signal / a.signal / drift(a) for a, b in these if a.signal <= zone * rng[hc]]
        if len(base) >= 2:
            rho0[(hc, lc)] = (float(np.median(base)), drift)
            if len(base) >= 3:
                med = float(np.median(base))
                noise.append(100.0 * 1.4826 * float(np.median(np.abs(np.array(base) / med - 1.0))))
    if noise:
        res.ratio_noise_pct = float(np.median(noise))
    rows = [r for r in rows if (r[2], r[3]) in rho0]
    if not rows:
        res.ratio_why_not = (f"fewer than 2 pairs in the dimmest {100 * zone:.0f} % of the range to anchor the color "
                             "ratio on (shoot a few shorter exposures)")
        return
    rows.sort(key=lambda r: r[0].mean_raw)
    levels, devs = [], []
    curve = []
    for a, b, hc, lc in rows:
        r0, drift = rho0[(hc, lc)]
        rho = b.signal / a.signal / drift(a) / r0                    # f(lo level) / f(hi level)
        direct = 100.0 * (rho - 1.0)
        # f at the dimmer level: 1 in the anchor zone (the dimmest 12 or 20 % of the range, where the ratio's own value
        # comes from), else from the points already found
        if b.signal <= zone * rng[lc]:
            d_lo = 0.0
        elif levels and b.mean_raw <= max(levels):
            d_lo = float(np.interp(b.mean_raw, levels, devs))
        else:
            continue                                                 # the dimmer level is not on the curve yet
        d = 100.0 * ((1.0 + d_lo / 100.0) / rho - 1.0)
        # keep the curve's points sorted by level for np.interp
        i = int(np.searchsorted(levels, a.mean_raw))
        levels.insert(i, a.mean_raw)
        devs.insert(i, d)
        curve.append({"level": round(a.mean_raw, 1), "dev_pct": round(d, 4), "direct_pct": round(direct, 4),
                      "hi": hc, "lo": lc, "exptime": a.exptime, "t": a.t_mid,
                      "base": 0.02 * rng[hc] <= a.signal <= 0.30 * rng[hc]})
    # measured against the straight base like the time ladder (whose line is fitted on 2–30 %): the curve is moved so
    # the base averages zero, so a bend that has already begun inside the base counts as it does there
    on_base = [q["dev_pct"] for q in curve if q["base"]]
    if on_base:
        shift = float(np.mean(on_base))
        for q in curve:
            q["dev_pct"] = round(q["dev_pct"] - shift, 4)
        devs = [d - shift for d in devs]
    res.ratio_curve = curve
    if not curve:
        res.ratio_why_not = (f"the dimmest pairs start above {100 * zone:.0f} % of the range, so the color ratio has "
                             "nothing straight to anchor on (shoot a few shorter exposures)")
        return
    _ratio_limit(res, curve, levels, devs)


def _ratio_limit(res: BenchResult, curve: list, levels: list, devs: list) -> None:
    """The linear limit from a light-free curve (color ratio or center-to-edge ratio): the last level within
    ±LIN_TOL_PCT before the first one outside it."""
    above = [p for p in curve if not p["base"]]
    if len(above) < RATIO_MIN_POINTS:
        res.ratio_why_not = (f"only {len(above)} pair{'s' if len(above) != 1 else ''} above the straight base" +
                             (" with colors far enough apart in brightness" if res.ratio_name == COLOR_RATIO else ""))
        return
    # the limit: the last level within ±LIN_TOL_PCT before the first outside it
    last_ok, first_bad = None, None
    for pt in sorted(curve, key=lambda q: q["level"]):
        if abs(pt["dev_pct"]) + 2.0 * pt.get("err_pct", 0.0) <= LIN_TOL_PCT:      # center to edge: twice its own error counts too
            last_ok = pt
        else:
            first_bad = pt
            break
    if last_ok is None:
        res.ratio_why_not = f"no level on its curve was within ±{LIN_TOL_PCT:g} %"
        return
    res.ratio_limit_adu = float(last_ok["level"])
    if first_bad is not None and all(abs(q["dev_pct"]) <= LIN_TOL_PCT for q in curve):
        res.ratio_is_bound = True                      # not seen bending: the curve's own error reaches the band
        res.ratio_how = (f"{res.ratio_name}: within ±{LIN_TOL_PCT:g} % up to {last_ok['level']:,.0f} ADU; above that the check is "
                         "not certain enough")
    elif first_bad is not None:
        res.ratio_is_bound = False
        res.ratio_how = (f"{res.ratio_name}: the last level within ±{LIN_TOL_PCT:g} % ({last_ok['level']:,.0f} ADU, "
                         f"{last_ok['dev_pct']:+.2f} %); at {first_bad['level']:,.0f} ADU the sensor is off by "
                         f"{first_bad['dev_pct']:+.2f}" + (f" ± {first_bad['err_pct']:.2f}" if first_bad.get("err_pct") else "") + " %")
    else:
        res.ratio_is_bound = True
        top_sat = any(p.saturated for ch in res.channels.values() for p in ch.pairs
                      if p.exptime > 0 and p.mean_raw > last_ok["level"])
        res.ratio_how = (f"{res.ratio_name}: within ±{LIN_TOL_PCT:g} % up to the brightest unsaturated level "
                         f"({last_ok['level']:,.0f} ADU)" + ("; the next pair saturated, so the limit is at least that"
                                                            if top_sat else "; the limit may be higher"))
    # the light-free curve at every pair's own level (the gain refit and the plot use it)
    top = max(levels)
    for ch in res.channels.values():
        for p in ch.pairs:
            p.sensor_dev_pct = (float(np.interp(p.mean_raw, levels, devs)) if p.exptime > 0 and not p.saturated
                                and p.mean_raw <= top else float("nan"))


def _strips(shape: tuple) -> tuple:
    """The columns of the frame's left and right edges the center-to-edge ratio uses: 8 % of the width each, 1 % in."""
    w = shape[1]
    m, n = max(1, round(0.01 * w)), max(4, round(0.08 * w))
    return slice(m, m + n), slice(w - m - n, w - m)


def _edge_linearity(res: BenchResult, zones: dict, bias_zones: list) -> None:
    """The center-to-edge ratio (mono cameras, 1.4.0; John's MM ladder of 26 Dec 2026, a panel that wandered by 3 %): the
    telescope darkens the edges of every flat, so the edge sees the SAME light as the center, times a fixed share k. The
    ratio edge/center cancels the light's brightness, its drift and its flicker; only f(k·S) / f(S) is left, the
    sensor's response f at two levels. Same rows for both, so a panel that flickers while the rows are read out does not
    enter. Over that small step, the ratio's change is the response's slope there (percent per e-fold of signal);
    added up from the straight, dim end, the slopes give the whole curve. zones: pair order → [(center, left, right) for
    its two frames], raw ADU; bias_zones: the same from the bias frames, so each place has its own bias taken off."""
    ch = res.channels["L"]
    res.ratio_name = EDGE_RATIO
    if ch.bias_source != "measured" or not bias_zones:
        res.ratio_why_not = "it needs clean bias frames"
        return
    if not math.isfinite(ch.gain):
        res.ratio_why_not = "the gain is not known"
        return
    bz = np.median(np.array(bias_zones, dtype=float), axis=0)
    rng = res.range_top_adu - ch.bias_adu
    use = [p for p in ch.pairs if not p.saturated and p.exptime > 0 and p.signal > 0.02 * rng and p.order in zones]
    if len(use) < 4:
        res.ratio_why_not = "too few unsaturated pairs"
        return
    z = {p.order: np.array(zones[p.order], dtype=float) - bz for p in use}
    if any(np.any(v <= 0) for v in z.values()):
        res.ratio_why_not = "an edge of the frame is as dark as the bias frames"
        return
    mid = z[sorted(use, key=lambda p: p.signal)[len(use) // 2].order].mean(axis=0)
    side = 1 if mid[1] <= mid[2] else 2                                 # the darker edge: the most contrast
    y2 = {o: np.log(v[:, side] / v[:, 0]) for o, v in z.items()}        # the two frames, each its own ratio
    y = {o: float(v.mean()) for o, v in y2.items()}
    # the light's pattern may change as a panel warms: taken out from the repeated (reference) exposure
    _t, refs = _reference(use)
    if len({q.t_mid for q in refs}) > 1:
        tr, vr = [q.t_mid for q in refs], [y[q.order] for q in refs]
        y = {p.order: y[p.order] - float(np.interp(p.t_mid, tr, vr)) + float(np.mean(vr)) for p in use}
    use.sort(key=lambda p: p.signal)
    S = np.array([p.signal for p in use])
    Y = np.array([y[p.order] for p in use])
    # each ratio's own error: photon and read noise over the edge strip and the center, and how far the two frames differ
    n_c, n_e = res.edge_pixels
    rn2 = (ch.read_noise_adu if math.isfinite(ch.read_noise_adu) else 0.0) ** 2
    k0 = float(np.exp(np.median(Y)))
    sig = np.sqrt(((S / ch.gain + rn2) / S ** 2 / n_c + (k0 * S / ch.gain + rn2) / (k0 * S) ** 2 / n_e) / 2.0)
    split = np.array([abs(y2[p.order][0] - y2[p.order][1]) for p in use]) / 2.0
    sig = np.maximum(sig * max(1.0, float(np.median(split / sig)) / 0.6745), 1e-5)
    zone = 0.12 if int(np.count_nonzero(S <= 0.12 * rng)) >= 2 else 0.20
    dim = S <= zone * rng
    if int(np.count_nonzero(dim)) < 2:
        res.ratio_why_not = (f"fewer than 2 pairs in the dimmest {100 * zone:.0f} % of the range to anchor it on (shoot a few "
                             "shorter exposures)")
        return
    res.ratio_anchor_pct = 100.0 * zone
    wa = np.where(dim, 1.0 / sig ** 2, 0.0)
    wa /= wa.sum()
    c = float(np.sum(wa * Y))                                            # ln k, where the response is surely straight
    # the ratio must hold still over the dim end, or everything above inherits the error (Fable review): a bias level that
    # moved since the bias frames, or a shutter that uncovers the edge later, shows there first
    wob = 100.0 * np.abs(Y[dim] - c)
    if np.any(wob > np.maximum(EDGE_DIM_PCT, 400.0 * sig[dim])):
        res.ratio_why_not = (f"the edge-to-center ratio is not steady over the dimmest flats ({wob.max():.2f} %): bias frames from "
                             "another session, or stray light")
        return
    span = [q.t_mid for q in refs]
    every = [p.t_mid for p in ch.pairs]
    if zone > 0.12:
        res.ratio_alone_no = "too few pairs in the dimmest 12 % of the range to rely on it alone"
    elif S[dim].max() < 2.0 * S[dim].min():
        res.ratio_alone_no = "its dimmest pairs are too close in brightness to show a wrong bias level"
    elif len(set(span)) < 2 or max(span) - min(span) < 0.5 * (max(every) - min(every)):
        res.ratio_alone_no = ("without one exposure repeated from start to end, a change in the panel's pattern cannot be told from "
                              "a bend")
    if c > math.log(EDGE_MAX_K):
        res.ratio_why_not = (f"the edges of the flats are only {100 * (1 - math.exp(c)):.1f} % darker than the center; it needs "
                             f"{100 * (1 - EDGE_MAX_K):.0f} %")
        return
    # levels too far apart say nothing about what lies between them: the curve stops at such a gap
    top = len(S)
    for i in range(1, len(S)):
        if not dim[i] and S[i] / S[i - 1] > EDGE_GAPS[0 if S[i - 1] <= 0.30 * rng else 1]:
            top = i
            break
    res.edge_gap = (use[top - 1].mean_raw, use[top].mean_raw) if top < len(S) else ()
    use, S, Y, sig, dim, wa = use[:top], S[:top], Y[:top], sig[:top], dim[:top], wa[:top]
    x0 = math.log(S[dim].max())
    lx = np.log(S)
    base = (S >= 0.02 * rng) & (S <= 0.30 * rng)

    def curve_of(yy, slopes=False):
        """The response (ln f) at every pair's center level, zero on average over the straight base (or its slope there)."""
        slope = (float(np.sum(wa * yy)) - yy) / -c                       # d ln f / d ln S, at the middle of each step
        nodes = {x0: [0.0]}                                             # straight up to the top of the anchor zone
        for x, h, d in zip(lx + c / 2.0, slope, dim):
            if not d:
                nodes.setdefault(max(float(x), x0 + 1e-6), []).append(float(h))
        xs = np.array(sorted(nodes))
        # pairs at nearly one level (the references): one node, their average
        groups = [[xs[0]]]
        for x in xs[1:]:
            if x - groups[-1][0] < 0.03 and groups[-1][0] != x0:
                groups[-1].append(x)
            else:
                groups.append([x])
        gx = np.array([np.mean(g) for g in groups])
        gh = np.array([np.mean([h for x in g for h in nodes[x]]) for g in groups])
        if slopes:
            return np.interp(np.maximum(lx, x0), gx, gh)
        fine = np.unique(np.concatenate([np.linspace(x0, max(lx.max(), x0 + 1e-6), 400), gx, np.maximum(lx, x0)]))
        hh = np.interp(fine, gx, gh)
        acc = np.concatenate([[0.0], np.cumsum(0.5 * (hh[1:] + hh[:-1]) * np.diff(fine))])
        g = np.interp(np.maximum(lx, x0), fine, acc)
        return g - float(np.mean(g[base])) if base.any() else g

    g = curve_of(Y)
    n = len(Y)
    J = np.array([(curve_of(Y + 1e-4 * np.eye(n)[i]) - g) / 1e-4 for i in range(n)]).T
    k = math.exp(c)
    both = EDGE_BIAS_ERR[0] * (1.0 / (k * S) - 1.0 / S)                  # the bias level, a little off for both places
    one = EDGE_BIAS_ERR[1] / (k * S)                                     # … and for the edge alone
    err = 100.0 * np.sqrt(np.sum((J * sig) ** 2, axis=1) + (J @ both) ** 2 + (J @ one) ** 2)
    devs = [float(100.0 * (math.exp(v) - 1.0)) for v in g]
    levels = [p.mean_raw for p in use]
    curve = [{"level": round(p.mean_raw, 1), "dev_pct": round(d, 4), "err_pct": round(float(e), 4),
              "direct_pct": round(100.0 * (math.exp(float(v) - c) - 1.0), 4), "hi": "center", "lo": "edge",
              "exptime": p.exptime, "t": p.t_mid, "base": bool(b)}
             for p, d, e, v, b in zip(use, devs, err, Y, base)]
    res.ratio_curve = curve
    res.ratio_noise_pct = float(100.0 * np.median(sig))
    if float(err.max()) > EDGE_MAX_ERR:
        res.ratio_why_not = f"too noisy here (± {err.max():.2f} % at the top)"
        res.ratio_curve = []
        return
    # the photon noise does not care about the light either: with the response f, variance / signal goes as
    # f·(1 + d ln f / d ln S)². A step between two levels, or a response that is a power law all the way, shows there
    want = np.exp(g) * (1.0 + curve_of(Y, slopes=True)) ** 2
    q_v = np.array([(p.var - rn2) / p.signal for p in use]) / want
    ok = np.isfinite(q_v) & (q_v > 0) & (np.abs(g) < 0.01)      # not the bent part, where small errors in the slope count most,
    ok &= S <= 0.9 * max(p.signal for p in ch.pairs)             # nor near the top, where filling pixels lose their noise
    if ok.sum() >= 6:                                    # its trend over the ladder, from the dim end to the bright end
        x, v = lx[ok], np.log(q_v[ok])
        i, j = np.triu_indices(len(x), 1)
        apart = np.abs(x[j] - x[i]) > 0.3                 # a robust slope (the median over pairs well apart in level)
        b = float(np.median((v[j] - v[i])[apart] / (x[j] - x[i])[apart])) if apart.any() else 0.0
        rest = v - b * x
        rms = 1.4826 * float(np.median(np.abs(rest - np.median(rest))))
        reach = float(np.ptp(x))
        off = 100.0 * b * reach
        res.edge_ptc_pct = off
        if abs(off) > max(EDGE_PTC_PCT, 300.0 * rms * reach / math.sqrt(float(np.sum((x - x.mean()) ** 2)))):
            res.ratio_why_not = f"the photon noise does not agree with it (by {off:+.1f} % at the bright end)"
            res.ratio_curve = []
            return
    res.edge_dark_pct = 100.0 * (1.0 - k)
    # how much of the range above the base some pair looked at (from the edge's level to the center's)
    fine = np.linspace(math.log(0.30 * rng), lx.max(), 500) if S.max() > 0.30 * rng else np.array([])
    res.edge_seen_pct = 100.0 * float(np.mean([np.any((f <= lx) & (f >= lx + c)) for f in fine])) if fine.size else float("nan")
    _ratio_limit(res, curve, levels, devs)
    if not math.isfinite(res.ratio_limit_adu):
        res.ratio_curve = []


def _light(res: BenchResult) -> None:
    """Was the light steady? The repeated (reference) exposures, each pair's two frames, and pairs off the line alike in
    every color. None when nothing was repeated and nothing else gave it away."""
    lead = max(res.channels.values(), key=lambda ch: ch.rate if math.isfinite(ch.rate) else -1)
    t_ref, refs = _reference(lead.pairs)
    res.ref_exptime, res.ref_n = t_ref, len(refs)
    mism = [(abs(p.ratio - 1.0) * 100.0, p.exptime) for p in lead.pairs
            if not p.saturated and p.signal > 0 and math.isfinite(p.ratio)]
    res.worst_pair_pct = max((m for m, _t in mism), default=float("nan"))
    res.unsteady_pairs = sorted({t for m, t in mism if m > STEADY_PCT})
    shaky = bool(res.unsteady_pairs or res.common_mode)
    if refs:
        res.light_steady = not shaky and not (math.isfinite(res.drift_pct) and abs(res.drift_pct) > STEADY_PCT)
    else:
        res.light_steady = False if shaky else None
    res.offset_trusted = res.light_steady is not False


def _choose_limit(res: BenchResult) -> None:
    """Which answer sets each color's linear limit. The color-ratio curve (mono: center to edge) is light-free: with unsteady light it alone
    decides (the time ladder cannot judge ±0.5 % then); otherwise the lower of the two, since the time ladder also
    sees a bend the ratio might soften. No light-free curve: the time ladder."""
    has_ratio = math.isfinite(res.ratio_limit_adu)
    res.lin_method = "time ladder"
    if not has_ratio:
        return
    curve_lv = [(q["level"], q["dev_pct"]) for q in res.ratio_curve]
    for ch in res.channels.values():
        ladder = (ch.ladder_limit_adu, ch.ladder_is_bound, ch.ladder_how)
        ratio = (res.ratio_limit_adu, res.ratio_is_bound, res.ratio_how)
        if res.light_steady is False and res.ratio_alone_no:
            pick = ladder                              # neither can be trusted: the time ladder's (or none), with its warning
        elif res.light_steady is False or not math.isfinite(ladder[0]):
            pick = ratio
        else:
            # the lower answer, except that an "at least" level at or below a measured bend does not contradict it:
            # the measured one is then the information (Fable 1.0.0); at equal levels the measured one wins too.
            # 1.3.0 (Fable FLUX-3): when BOTH are "at least" levels, the higher one is the information (the color
            # stayed linear at least that far), so it is taken, not the lower.
            lo, hi = sorted((ratio, ladder), key=lambda x: (x[0], not x[1]))
            pick = hi if lo[1] else lo
        ch.linear_limit_adu, ch.linear_is_bound, ch.linear_limit_how = pick
        if pick is ratio:
            below = [abs(d) for lv, d in curve_lv if lv <= pick[0]]
            ch.max_dev_pct = float(max(below)) if below else float("nan")
    name = res.ratio_name
    picks = {(name if ch.linear_limit_how.startswith(name) else "time ladder") for ch in res.channels.values()}
    res.lin_method = name if picks == {name} else (
        "time ladder" if picks == {"time ladder"} else f"{name} and time ladder")


def _exps(ts: list) -> str:
    ts = sorted(set(ts))
    return ", ".join(f"{t:g}" for t in ts[:6]) + " s" + (f" and {len(ts) - 6} more" if len(ts) > 6 else "")


def _light_findings(res: BenchResult) -> None:
    """The light: steady, unknown (nothing repeated) or not steady, and what that did to the answer."""
    why = []
    if math.isfinite(res.drift_pct) and abs(res.drift_pct) > STEADY_PCT:
        why.append(f"repeated exposures differ by {res.drift_pct:+.1f} %")
    if res.unsteady_pairs:
        n = len(res.unsteady_pairs)
        why.append(f"the two frames of {n} pair{'s' if n != 1 else ''} differ by up to {res.worst_pair_pct:.2f} % "
                   f"({_exps(res.unsteady_pairs)})")
    if res.common_mode:
        why.append(f"pairs at {_exps(res.common_mode)} are off the line by the same amount in every color")
    if res.light_steady:
        res.add("ok", f"✔ Light steady: repeated exposures ({res.ref_exptime:g} s × {res.ref_n}) agree to "
                      f"{res.drift_pct:+.2f} %, and each pair's two frames to {res.worst_pair_pct:.2f} % or better.")
    elif res.light_steady is None:
        res.add("info", "No exposure was repeated, so the light's drift during the ladder cannot be measured or taken "
                        "out. Shoot one exposure (the Shooting plan's reference, e.g. 8 s) at the start, the middle "
                        "and the end of the ladder.")
    elif res.lin_method == res.ratio_name:
        res.add("info", "The light was not steady (" + "; ".join(why) + "), so the time ladder cannot judge "
                        f"±{LIN_TOL_PCT:g} %; the {res.ratio_name}, which the light's brightness cancels out of, sets the "
                        "linear limit instead. The gain is not affected (each pair's two frames are scaled to each "
                        "other).")
    else:
        res.add("warn", "⚠ The light was not steady (" + "; ".join(why) + "): the linear limit from the time ladder "
                        "carries that doubt" + (f" (center-to-edge check: {res.ratio_why_not or res.ratio_alone_no})"
                                                if res.ratio_name == EDGE_RATIO and (res.ratio_why_not or res.ratio_alone_no)
                                                else "") + ". Let the panel run 30 minutes first, keep the camera off "
                        "it, and shoot the reference exposure at the start, middle and end.",
                short="light not steady")
    flick = []
    for c in res.channels:
        for p in res.channels[c].pairs:
            if not p.saturated and math.isfinite(p.ratio) and abs(p.ratio - 1) > PAIR_RATIO_TOL:
                flick.append(p.exptime)
    if flick:
        res.add("info", f"The two frames of {len(set(flick))} pair{'s' if len(set(flick)) != 1 else ''} differ by "
                        f"more than {100 * PAIR_RATIO_TOL:g} % (panel flicker); corrected by scaling one to the other.")


def _findings(res: BenchResult, sc: Scan) -> None:
    chans = list(res.channels)
    g = res.gain
    eg = fr.hfloat(sc.flat_pairs[0].a.header, "EGAIN")
    unit = "e⁻/ADU" + (f" (file units; × {res.adu_step} for the camera's own {fr.native_bits(res.adu_step)}-bit ADU)"
                        if res.adu_step > 1 else "")
    gl = "Gain " + ", ".join(f"{c} {res.channels[c].gain:.4f}" for c in chans if math.isfinite(res.channels[c].gain))
    res.add("ok", f"✔ {gl} {unit}; camera {g:.4f} ± {res.gain_sigma:.4f}." +
            (f" The header's EGAIN says {eg:.4f}" + (f" per camera ADU, i.e. {eg / res.adu_step:.4f} per file ADU"
                                                       if res.adu_step > 1 else "") +
             f" ({100 * (g * res.adu_step / eg - 1):+.1f} %)." if eg else ""))
    gains = [res.channels[c].gain for c in chans if math.isfinite(res.channels[c].gain)]
    sig = [res.channels[c].gain_sigma for c in chans if math.isfinite(res.channels[c].gain)]
    spread_sig = math.sqrt(2.0) * max((x for x in sig if math.isfinite(x)), default=0.0)
    if len(gains) > 1 and (max(gains) - min(gains)) / g > 0.04 and (max(gains) - min(gains)) > 3.0 * spread_sig:
        res.add("warn", f"⚠ The colors disagree on the gain by {100 * (max(gains) - min(gains)) / g:.0f} % (it is one "
                        "sensor, so they should agree within a few %): the panel may have drifted, or one color "
                        "has too few pairs in its straight part.",
                short="colors disagree on the gain")
    if math.isfinite(res.read_noise_e):
        res.add("ok", f"✔ Read noise {res.read_noise_e:.2f} e⁻ (" + ", ".join(
            f"{c} {res.channels[c].read_noise_e:.2f}" for c in chans if math.isfinite(res.channels[c].read_noise_e))
            + f"); bias level {res.bias_adu:,.1f} ADU from {res.n_bias_pairs} bias pairs.")
    else:
        b = [res.channels[c].bias_adu for c in chans if math.isfinite(res.channels[c].bias_adu)]
        res.add("info", "Read noise: not measured (needs bias pairs shot with no light)." +
                (f" Bias level worked out from the flats: about {np.mean(b):,.0f} ADU" +
                 (f" (using the {res.rn_hint_source} read noise)." if res.rn_hint_source else
                  " (a few ADU low: the read noise is not known yet)." ) if b else ""))
    if math.isfinite(res.full_well_e):
        hows = {res.channels[c].full_well_how for c in chans if res.channels[c].full_well_how}
        res.add("ok", f"✔ Full well {res.full_well_e:,.0f} e⁻ (" + (
            "the pixels fill before the ADC tops out" if hows == {"well"} else
            "the ADC tops out first, so this is the most the camera can record; the sensor's well may be deeper") + f"); saturation {res.saturation_adu:,.0f} ADU.")
    else:
        res.add("info", "Full well: not reached (no pair went to saturation). Add a few longer exposures past the "
                        "top to measure it.")
    if math.isfinite(res.linear_limit_adu):
        per = ", ".join(f"{c} {res.channels[c].linear_limit_adu:,.0f}" + ("+" if res.channels[c].linear_is_bound else "")
                        for c in chans if math.isfinite(res.channels[c].linear_limit_adu))
        if res.lin_method == EDGE_RATIO:
            mx = max((ch.max_dev_pct for ch in res.channels.values() if math.isfinite(ch.max_dev_pct)), default=None)
            big = f", largest {mx:.2f} %" if mx is not None else ""
            why = (f"In every flat the edge is {res.edge_dark_pct:.0f} % darker than the center and sees the same light, so their "
                   "ratio does not care how bright or steady the light was."
                   + (f" The pairs looked at {res.edge_seen_pct:.0f} % of the levels above 30 % of the range; a step between them "
                      "would not show." if res.edge_seen_pct < 95 else ""))
            far = ("up to a gap in the ladder (nothing between " f"{res.edge_gap[0]:,.0f} and {res.edge_gap[1]:,.0f} ADU)"
                   if res.edge_gap else "up to there; above it the check is not certain enough" if "not certain" in res.ratio_how
                   else "up to the brightest unsaturated pair")
            if res.linear_is_bound:
                res.add("ok", f"✔ Linear limit at least {res.linear_limit_adu:,.0f} ADU, from the center-to-edge ratio: the "
                              f"sensor stays within ±{LIN_TOL_PCT:g} %{big}, {far}. {why}")
            else:
                res.add("ok", f"✔ Linear limit {res.linear_limit_adu:,.0f} ADU (±{LIN_TOL_PCT:g} %{big}), {res.ratio_how}. {why}")
        elif res.lin_method == COLOR_RATIO:
            mx = max((ch.max_dev_pct for ch in res.channels.values() if math.isfinite(ch.max_dev_pct)), default=None)
            big = f" (largest {mx:.2f} %)" if mx is not None else ""
            if res.linear_is_bound:
                res.add("ok", f"✔ Linear limit at least {res.linear_limit_adu:,.0f} ADU, from the color ratio: the "
                              f"sensor stays within ±{LIN_TOL_PCT:g} %{big} right up to the brightest unsaturated level. "
                              "The colors share each frame's light, so their ratio does not care how bright or steady the "
                              "light was; one ADC reads them all, so it is one curve for every color. " + res.bend_hint)
            else:
                res.add("ok", f"✔ Linear limit {res.linear_limit_adu:,.0f} ADU (±{LIN_TOL_PCT:g} %"
                              + (f", largest {mx:.2f} % below it" if mx is not None else "") + f"), {res.ratio_how}. "
                              "The colors share each frame's light, so their ratio does not care how bright or steady "
                              "the light was; one ADC reads them all, so it is one curve for every color.")
        elif res.linear_is_bound and len(chans) == 1:     # FLUX-9 (1.3.0): mono, no color wording
            res.add("ok", f"✔ Linear limit at least {res.linear_limit_adu:,.0f} ADU: it stayed within "
                          f"±{LIN_TOL_PCT:g} % of a straight line right up to its last unsaturated pair. " + res.bend_hint)
        elif res.linear_is_bound:
            # 1.3.0 (Fable F130-12): each color's OWN last pair, not the camera's level it was lifted to
            def reach(ch):
                return ch.ladder_limit_adu if math.isfinite(ch.ladder_limit_adu) else ch.linear_limit_adu
            own = ", ".join(f"{c} {reach(res.channels[c]):,.0f}+"
                            for c in chans if math.isfinite(reach(res.channels[c])))
            res.add("ok", f"✔ Linear limit at least {res.linear_limit_adu:,.0f} ADU: every color stayed within "
                          f"±{LIN_TOL_PCT:g} % of a straight line right up to its last unsaturated pair ({own}). One "
                          "ADC reads all colors, so the highest of those holds for the camera. " + res.bend_hint)
        else:
            worst = min((c for c in chans if math.isfinite(res.channels[c].linear_limit_adu)
                         and not res.channels[c].linear_is_bound), key=lambda c: res.channels[c].linear_limit_adu)
            res.add("ok", f"✔ Linear limit {res.linear_limit_adu:,.0f} ADU (±{LIN_TOL_PCT:g} %; {per}). "
                          f"{worst}: {res.channels[worst].linear_limit_how}.")
        if res.lin_method != res.ratio_name and math.isfinite(res.ratio_limit_adu):
            # 1.3.0 (Fable FLUX-3): "the time ladder found the lower limit" only when it really did
            lower = res.linear_limit_adu < res.ratio_limit_adu - 0.5
            res.add("info", f"{'Center-to-edge' if res.ratio_name == EDGE_RATIO else 'Color-ratio'} check (light-free): " + ("at least " if res.ratio_is_bound else "") +
                            f"{res.ratio_limit_adu:,.0f} ADU" +
                            ("; the time ladder found the lower limit, which is used." if lower else "."))
    else:
        res.add("warn", "⚠ The linear limit could not be found: " + (
                    "the light was not steady, and nothing else could judge it." if res.light_steady is False and res.ratio_alone_no
                    else "too few unsaturated pairs at different exposures."),
                short="linear limit not found")
    if len(chans) == 3 and res.ratio_why_not:
        res.add("info", f"Color-ratio check: not possible ({res.ratio_why_not}).")
    elif len(chans) == 1 and res.ratio_why_not and res.light_steady is not False:      # else the light's line says it
        res.add("info", f"Center-to-edge check: not possible ({res.ratio_why_not}).")
    elif res.ratio_curve and res.ratio_anchor_pct > 12.0:
        res.add("info", f"The {res.ratio_name} is anchored on the dimmest {res.ratio_anchor_pct:.0f} % of the range (too few "
                        "pairs below 12 %); a few shorter exposures would anchor it lower.")
    if math.isfinite(res.t_offset):
        sig = res.t_offset_sigma if math.isfinite(res.t_offset_sigma) else 0.0
        if not res.offset_trusted:
            res.add("info", f"Exposure-timing offset {1000 * res.t_offset:+.1f} ± {1000 * sig:.1f} ms: not saved, "
                            "because the light was not steady (it comes from the time ladder).")
        else:
            longer = "longer" if res.t_offset > 0 else "shorter"
            if abs(res.t_offset) < 3 * sig:
                word = "the camera exposes as long as it is told"
            elif abs(res.t_offset) < 0.002:      # FLUX-10 (1.3.0): real (over 3 sigma) but tiny; never "as told"
                word = f"each exposure is really a little {longer} than asked, too little to matter above about 1 s"
            else:
                word = f"each exposure is really {longer} than asked"
            res.add("ok" if abs(res.t_offset) < max(3 * sig, 0.01) else "info",
                    (("✔ " if abs(res.t_offset) < max(3 * sig, 0.01) else "") +
                     f"Exposure-timing offset {1000 * res.t_offset:+.1f} ± {1000 * sig:.1f} ms: {word}."))
    _light_findings(res)
    n_sat = sum(1 for p in next(iter(res.channels.values())).pairs if p.saturated)
    usable = res.n_flat_pairs - n_sat
    if n_sat and n_sat > res.n_flat_pairs / 2:
        res.add("warn", f"⚠ {n_sat} of the {res.n_flat_pairs} flat pairs are saturated: the ladder's top half is "
                        "wasted. The panel is brighter than planned; use the Shooting plan to fit the exposures.",
                short="most flat pairs saturated")
    elif n_sat:
        res.add("info", f"{n_sat} saturated pair{'s' if n_sat != 1 else ''} at the top of the ladder (good: that is "
                        "how full well and saturation are found).")
    if usable < 6:
        res.add("warn", f"⚠ Only {usable} unsaturated flat pairs: the curve rests on few points.",
                short="few unsaturated pairs")


def summary_of(res: BenchResult) -> dict:
    def f(v, nd=4):
        return round(float(v), nd) if v is not None and math.isfinite(v) else None
    out = {"kind": "bench", "region": res.region_name, "adu_step": res.adu_step, "bayer": res.bayer,
           "gain_e_per_adu": f(res.gain), "gain_sigma": f(res.gain_sigma, 5), "read_noise_e": f(res.read_noise_e, 3),
           "full_well_e": f(res.full_well_e, 0), "saturation_adu": f(res.saturation_adu, 0),
           "linear_limit_adu": f(res.linear_limit_adu, 0), "linear_limit_at_least": res.linear_is_bound,
           "bias_adu": f(res.bias_adu, 1),
           "exposure_offset_s": f(res.t_offset, 5), "drift_pct": f(res.drift_pct, 3), "lit_bias": res.lit_bias,
           "n_flat_pairs": res.n_flat_pairs, "n_bias_pairs": res.n_bias_pairs, "temp_c": res.temp_c,
           "worst": res.worst, "linear_method": res.lin_method, "light_steady": res.light_steady,
           "ratio_limit_adu": f(res.ratio_limit_adu, 0), "channels": {}}
    for c, ch in res.channels.items():
        out["channels"][c] = {"gain": f(ch.gain), "gain_sigma": f(ch.gain_sigma, 5),
                              "read_noise_e": f(ch.read_noise_e, 3), "bias_adu": f(ch.bias_adu, 1),
                              "bias_source": ch.bias_source, "full_well_e": f(ch.full_well_e, 0),
                              "linear_limit_adu": f(ch.linear_limit_adu, 0), "rate_adu_s": f(ch.rate, 2),
                              "t_offset_s": f(ch.t_offset, 5), "max_dev_pct": f(ch.max_dev_pct, 3),
                              "n_gain": ch.n_gain, "n_lin": ch.n_lin}
    return out


def run_values(res: BenchResult, profile_id: str, run_key: str | None = None) -> list:
    """The measured values as rows for the run database (Trends tab)."""
    date = res.date
    rows = []

    def add(key, v, unit, sigma=None, ch=None):
        if v is not None and math.isfinite(v):
            rows.append({"key": key, "value": float(v), "sigma": sigma, "unit": unit, "source": "measured",
                         "channel": ch, "profile_id": profile_id, "date": date})
    add("gain_e_per_adu", res.gain, "e-/ADU", res.gain_sigma)
    add("read_noise_e", res.read_noise_e, "e-")
    add("full_well_e", res.full_well_e, "e-")
    add("linear_limit_adu", res.linear_limit_adu, "ADU")
    add("bias_level_adu", res.bias_adu, "ADU")
    add("exposure_offset_s", res.t_offset, "s", res.t_offset_sigma)
    for c, ch in res.channels.items():
        add("gain_e_per_adu", ch.gain, "e-/ADU", ch.gain_sigma, c)
        add("read_noise_e", ch.read_noise_e, "e-", None, c)
        add("linear_limit_adu", ch.linear_limit_adu, "ADU", None, c)
    return rows


# ---- writing the profile ----------------------------------------------------------------------------------------

def _rec(v, unit, sigma=None, n=None, date=None, conditions=None, run=None, note=None, nd=4):
    if v is None or not math.isfinite(v):
        return None
    return sp.record(round(float(v), nd), unit, "measured", sigma=None if sigma is None or not math.isfinite(sigma)
                     else round(float(sigma), nd + 1), n=n, date=date, conditions=conditions, run=run, note=note)


def measured_records(res: BenchResult, run_key: str | None = None) -> tuple[dict, dict, dict]:
    """(camera-wide values, per-channel values, linearity block) as format-v1 records; only what was measured."""
    cond = (f"gain {res.setup.get('gain_setting')}, offset {res.setup.get('offset')}"
            + (f", {res.temp_c:g} °C" if res.temp_c is not None else "") + f", {res.region_name.lower()}")
    d = res.date
    vals = {}
    for key, v, unit, sig, n, nd, note in (
            ("gain_e_per_adu", res.gain, "e-/ADU", res.gain_sigma, _gain_pairs_used(res), 4,
             "photon transfer curve, flat pairs" + (f"; per file ADU (× {res.adu_step} native)" if res.adu_step > 1
                                                     else "")),
            ("read_noise_e", res.read_noise_e, "e-", None, res.n_bias_pairs, 3, "bias pairs"),
            ("full_well_e", res.full_well_e, "e-", None, None, 0,
             "where the pixels fill" if {c.full_well_how for c in res.channels.values() if c.full_well_how} == {"well"}
             else "ADC top: (saturation − bias) × gain"),
            ("saturation_adu", res.saturation_adu, "ADU", None, None, 0,
             {"piled": "level the brightest flats pile up at", "well": "the level the brightest flats stop at (the pixels fill before the ADC tops out)",
              "header": "from the frame header: the flats did not reach it"}.get(
                 res.saturation_how, "the top of the file's range: the flats did not reach it")),
            ("linear_limit_adu", res.linear_limit_adu, "ADU", None, None, 0,
             (f"{res.ratio_name} (light-free), one curve for the sensor: " if res.lin_method == res.ratio_name else "") +
             (f"at least: straight (±{LIN_TOL_PCT:g} %) to the brightest unsaturated pair" if res.linear_is_bound
              else f"last pair within ±{LIN_TOL_PCT:g} % of the straight line (lowest color)")),
            ("bias_level_adu", res.bias_adu, "ADU", None, res.n_bias_pairs, 1, "bias pairs"),
            ("exposure_offset_s", res.t_offset if res.offset_trusted else float("nan"), "s", res.t_offset_sigma,
             None, 4, "linearity fit")):
        if key == "saturation_adu" and res.saturation_how == "unknown":
            continue                                    # nothing measured: a 12-bit camera must not be saved as 65,535
        r = _rec(v, unit, sig, n, d, cond, run_key, note, nd)
        if r is not None:
            vals[key] = r
    per = {}
    for c, ch in res.channels.items():
        per[c] = {"gain_e_per_adu": _rec(ch.gain, "e-/ADU", ch.gain_sigma, ch.n_gain, d, cond, run_key),
                  "read_noise_e": _rec(ch.read_noise_e, "e-", None, res.n_bias_pairs, d, cond, run_key, nd=3),
                  "linear_limit_adu": _rec(ch.linear_limit_adu, "ADU", None, None, d, cond, run_key,
                                           _limit_note(ch), nd=0)}
    lead = res.channels.get("G") or next(iter(res.channels.values()))
    ladder = [[round(p.mean_raw, 1), round(p.deviation_pct, 3)] for p in sorted(lead.pairs, key=lambda p: p.signal)
              if math.isfinite(p.deviation_pct) and not p.saturated]
    by_ratio = lead.linear_limit_how.startswith(res.ratio_name) and bool(res.ratio_curve)
    curve = ([[q["level"], round(q["dev_pct"], 3)] for q in sorted(res.ratio_curve, key=lambda q: q["level"])]
             if by_ratio else ladder)
    top = res.saturation_adu if math.isfinite(res.saturation_adu) else 65535.0
    # the SAVED method value stays "colour ratio" (stored data, read back by earlier FLUX versions; 1.3.0 respelled
    # only what is shown, Fable FLUX-14 / X-22)
    lin = {"curve_adu": curve, "method": (EDGE_RATIO if res.ratio_name == EDGE_RATIO else "colour ratio") if by_ratio else "time ladder",
           "max_deviation_pct": None if not math.isfinite(lead.max_dev_pct) else
           round(lead.max_dev_pct, 3),
           # the fraction the max deviation holds to: the linear limit, not the top of the whole curve (0.6.1)
           "measured_to_fraction_of_full_scale": (round(lead.linear_limit_adu / top, 3)
                                                  if math.isfinite(lead.linear_limit_adu) and res.saturation_how != "unknown"
                                                  else None) if curve else None,
           "source": "measured", "date": d}
    if by_ratio:
        lin["time_ladder_curve_adu"] = ladder
        lin["light_steady"] = res.light_steady
    return vals, per, lin


def _gain_pairs_used(res) -> int:
    """FLUX-12 (1.3.0): how many flat pairs the camera-wide gain rests on: the pairs inside the fit (every color
    uses the same pairs, so the most any color used), not every pair shot."""
    ns = [ch.n_gain for ch in res.channels.values() if math.isfinite(ch.gain) and ch.n_gain]
    return max(ns) if ns else res.n_flat_pairs


def _limit_note(ch: ChannelResult) -> str:
    if ch.linear_limit_how.startswith("the camera's level"):        # 1.3.0 (FLUX-3)
        return "at least: " + ch.linear_limit_how
    pre = next((f"{n} (light-free), one curve for the sensor: " for n in (COLOR_RATIO, EDGE_RATIO)
                if ch.linear_limit_how.startswith(n)), "")
    return pre + (f"at least: straight (±{LIN_TOL_PCT:g} %) to the brightest unsaturated level" if ch.linear_is_bound
                  and pre else f"at least: straight (±{LIN_TOL_PCT:g} %) to this color's brightest unsaturated pair"
                  if ch.linear_is_bound else f"last level within ±{LIN_TOL_PCT:g} % of the straight line" if pre
                  else f"this color's last pair within ±{LIN_TOL_PCT:g} % of the straight line")


def changes_for(res: BenchResult, doc: dict | None) -> list[tuple[str, object, str, object]]:
    """[(key, old value, old source, new value)] that saving would make (camera-wide values)."""
    vals, _, _ = measured_records(res)
    out = []
    for k, r in vals.items():
        old = ((doc or {}).get("values") or {}).get(k) or {}
        out.append((k, old.get("value"), old.get("source", "none"), r["value"]))
    return out


def apply_to_profile(res: BenchResult, doc: dict | None, written_by: str, run_key: str | None = None,
                     keep_user: bool = False, instrume_fallback: str | None = None) -> dict:
    """The camera profile with this run's measured values in it: doc (an existing profile) is updated, or a new one
    is made from the frames' setup. keep_user=True keeps values the user typed (source 'user'). Values the run
    could not measure keep what the profile had."""
    import copy
    vals, per, lin = measured_records(res, run_key)
    s = res.setup
    if doc is None:
        now = sp.now_iso()
        color = "OSC" if res.bayer in fr.BAYER_PATTERNS else "mono"
        doc = {
            "format": sp.CAMERA_FORMAT, "format_version": sp.FORMAT_VERSION,
            "profile_id": s.get("camera_id") or sp.camera_id(instrume_fallback, s.get("gain_setting"),
                                                             s.get("offset"), s.get("binning")),
            "revision": 1, "written_by": written_by, "created": now, "updated": now, "spec_file": None,
            "camera": {"instrume": s.get("instrume") or instrume_fallback, "sensor": None, "type": None,
                       "color": color, "bayer_pattern": res.bayer if color == "OSC" else None,
                       "pixel_um": s.get("pixel_um"), "width_px": res.shape[1], "height_px": res.shape[0],
                       "adc_bits": fr.native_bits(res.adu_step), "file_bits": 16, "adu_step": res.adu_step},
            "mode": {"gain_setting": s.get("gain_setting"), "offset": s.get("offset"), "readout_mode": None,
                     "binning": s.get("binning") or 1, "set_temp_c": s.get("set_temp_c")},
            "values": {}, "per_channel": {}, "linearity": {},
        }
        import instrument
        cam = doc["camera"]
        cam["sensor"], cam["type"] = instrument.saved_sensor(cam["instrume"], cam, s.get("binning"))
    else:
        doc = copy.deepcopy(doc)
    doc.setdefault("values", {})
    if "linear_limit_adu" not in vals:
        # no linear limit this run: an old measured one must not stand in for it (a typed one stays)
        old = doc["values"].get("linear_limit_adu")
        if isinstance(old, dict) and old.get("source") == "measured":
            doc["values"].pop("linear_limit_adu", None)
    if "saturation_adu" not in vals:
        # FLUX 1.3.0 and earlier saved 65,535 as measured from a ladder that never got there (no full well with it), even
        # for a 12-bit camera: not kept as if this run agreed
        old, well = doc["values"].get("saturation_adu"), doc["values"].get("full_well_e")
        if isinstance(old, dict) and old.get("source") == "measured" and not (
                isinstance(well, dict) and well.get("source") == "measured"):
            doc["values"].pop("saturation_adu", None)
    for k, r in vals.items():
        old = doc["values"].get(k)
        if keep_user and isinstance(old, dict) and old.get("source") == "user":
            continue
        doc["values"][k] = r
    pc = doc.get("per_channel")
    if not isinstance(pc, dict):
        pc = doc["per_channel"] = {}
    for c, recs in per.items():
        slot = pc.get(c) if isinstance(pc.get(c), dict) else {}
        for k, r in recs.items():
            if r is not None:
                old = slot.get(k)
                if keep_user and isinstance(old, dict) and old.get("source") == "user":
                    continue
                slot[k] = r
            elif k == "linear_limit_adu":
                # a re-run that could not find this color's linear limit: its old measured value (an older rule, or
                # a run the light spoiled) must not stand in for it; a value the user typed stays (Fable 0.6.1 note)
                old = slot.get(k)
                if not (isinstance(old, dict) and old.get("source") == "user"):
                    slot[k] = None
            else:
                slot.setdefault(k, None)
        pc[c] = slot
    doc["linearity"] = lin
    cam = doc.get("camera") if isinstance(doc.get("camera"), dict) else {}
    g_old = (doc.get("values") or {}).get("gain_e_per_adu")
    if isinstance(g_old, dict) and g_old.get("source") in ("header", "spec") and g_old.get("value") is not None:
        # 1.3.0 (Fable F130-1): a gain this run did not replace, taken from EGAIN or a chart by an older starting
        # profile, is made per file ADU before the profile's step changes under it
        import instrument
        v, how = instrument.profile_gain_per_file(g_old["value"], g_old, doc, res.adu_step)
        if how:
            doc["values"]["gain_e_per_adu"] = dict(g_old, value=v,
                                                   note=(str(g_old.get("note") or "") + "; " if g_old.get("note")
                                                         else "") + how)
    cam["adu_step"] = res.adu_step
    if res.adu_step > 1:
        cam["adc_bits"] = fr.native_bits(res.adu_step)
    doc["camera"] = cam
    return doc


# ---- the shooting plan --------------------------------------------------------------------------------------------

NICE = (0.001, 0.002, 0.005, 0.01, 0.015, 0.02, 0.03, 0.04, 0.05, 0.06, 0.075, 0.09, 0.1, 0.125, 0.15, 0.175, 0.2, 0.25,
        0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1.0, 1.1, 1.2, 1.25, 1.4, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75,
        3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 7.5, 8.0, 9.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0, 60.0, 90.0,
        120.0)


def _nice(t: float) -> float:
    return min(NICE, key=lambda n: abs(math.log(n / t)))


def plan_ladder(rates: dict, bias: float, sat_adu: float = 65535.0, steps: int = 16, knee_pairs: int = 4,
                min_exp: float = 0.001) -> dict:
    """A flat-pair ladder for a panel whose signal rate per color is known (ADU/s above bias, e.g. from a test flat
    or from a bench run): exposures spread evenly in log from ~1 % to ~120 % of the brightest color's range, plus
    extra steps near each color's top (60–100 % of its range), where linearity bends. Returns {'exposures': [...],
    'drift': t, 'notes': [...]}."""
    rates = {c: r for c, r in rates.items() if r and r > 0}
    if not rates:
        raise BenchError("no signal rate to plan from")
    rng = sat_adu - bias
    rmax, rmin = max(rates.values()), min(rates.values())
    t_lo, t_hi = 0.01 * rng / rmax, 1.2 * rng / rmin
    ts = set()
    for i in range(steps):
        ts.add(_nice(t_lo * (t_hi / t_lo) ** (i / max(1, steps - 1))))
    for c, r in rates.items():
        for f in np.linspace(0.6, 1.0, knee_pairs):
            ts.add(_nice(f * rng / r))
    ts = sorted(t for t in ts if t >= min_exp)
    if len(rates) == 1:                                 # mono: no step the center-to-edge ratio would stop at
        for a, b in list(zip(ts, ts[1:])):
            if 0.25 * rng < b * rmax and a * rmax < rng and b / a > 0.96 * EDGE_GAPS[1]:
                ts += [m for m in (float(f"{math.sqrt(a * b):.3g}"),) if a < m < b]
        ts.sort()
    notes = []
    if t_lo < min_exp * 2:
        notes.append(f"The panel is bright: the shortest useful exposure ({t_lo * 1000:.1f} ms) is near the camera's "
                     "minimum. Dim the panel (or add a layer of paper) for a better ladder.")
    drift = _nice(0.4 * rng / rmax)
    return {"exposures": ts, "drift": drift, "notes": notes}


def plan_text(plan: dict, gain_setting=None, offset=None, temp=None, bias_pairs: int = BIAS_PAIRS, color: bool = True,
              binning=None) -> str:
    ex = plan["exposures"]

    def num(x, unknown):
        return f"{x:g}" if isinstance(x, (int, float)) else str(x) if x is not None else unknown

    def fmt(t):
        return f"{t * 1000:g} ms" if t < 1 else f"{t:g} s"
    half = (len(ex) + 1) // 2
    ref = fmt(plan["drift"])
    lines = ["SHOBS-FLUX bench ladder: shooting plan",
             f"Camera: gain {num(gain_setting, '(as for your lights)')}, offset "
             f"{num(offset, '(as for your lights)')}, "
             f"{num(temp, 'your usual')} °C, bin {int(binning or 1)}. Same settings for every frame.",
             "",
             f"1. Bias: panel OFF, scope capped, shortest exposure the camera allows: {2 * bias_pairs} frames "
             f"({bias_pairs} pairs).",
             f"2. Reference: panel ON and left on 30 minutes first; 2 flats at {ref}.",
             f"3. Flat pairs, 2 frames at each exposure, first half ({half} exposures):"]

    def rows(part):
        return ["     " + ", ".join(fmt(t) for t in part[i:i + 6]) for i in range(0, len(part), 6)]
    lines += rows(ex[:half])
    lines += [f"4. Reference again: 2 flats at {ref}.",
              f"5. Flat pairs, second half ({len(ex) - half} exposures):"]
    lines += rows(ex[half:])
    lines += [f"6. Reference again: 2 flats at {ref}.",
              "",
              "The reference flats show how the light drifted, and FLUX takes that out. Keep the camera off the panel "
              "(resting on it warms both), and don't touch the panel or the scope during the ladder."]
    if color:
        lines.append("Color camera: FLUX also checks linearity from the colors' ratio in each frame, which a "
                     "drifting light cannot spoil. That needs one color clearly dimmer than another (a warm panel, or "
                     "a sheet of paper over it, does it); with all three colors equally bright it cannot be made.")
    else:
        lines.append("Mono camera: FLUX also checks linearity from each flat's edge against its center, which a drifting light "
                     "cannot spoil. That needs clean bias frames and flats through the telescope, whose edges are a few % darker "
                     "than the center (do not even them out).")
    lines += ["",
              "ASIAIR: use the flat frame type with the exposure typed by hand (not auto-flat), or a Plan with one "
              "line per exposure.",
              "NINA: Save as NINA sequence… (in the Shooting plan window) writes steps 2 to 6 (and step 1 when ticked) as a file NINA runs. Not the "
              "Flat Wizard: it changes the exposure to reach one brightness.",
              "Put every frame in one folder (the bias frames may go in a folder of their own), then Add data → Flats, bias and darks → "
              "Flats folder… (and Bias folder…) → Run."]
    lines += [""] + plan["notes"] if plan["notes"] else []
    return "\n".join(lines)


TEST_FLAT_MAX_ADU = 62000.0     # a test flat this bright says nothing about the panel


def rates_from_test_flat(path: str, bias: float | None = None) -> tuple[dict, float, float]:
    """A test flat's signal rate per color (ADU/s above bias), the bias used, and its exposure."""
    frame = fr.read_frame(path)
    if not frame.exptime:
        raise BenchError("the test flat has no exposure time in its header")
    reg = fr.central_region(frame.data.shape, 0.25)
    pl = channel_planes(frame.data[reg], frame.bayer)
    if bias is None:
        off = fr.hfloat(frame.header, "OFFSET")
        bias = 10.0 * off if off is not None else 0.0          # ZWO: about 10 ADU per offset step at 16 bits
    level = {c: clipped_stats(v)[0] for c, v in pl.items()}
    # pixels piled up at one top value: a full well, or a 12- or 14-bit camera at its own top
    piled = any(float(lo) == float(hi) and hi - bias > 1000.0
                for lo, hi in (np.nanpercentile(v, (95, 99.95), method="nearest") for v in pl.values()))
    if piled or max(level.values()) >= TEST_FLAT_MAX_ADU:
        raise BenchError(f"the test flat is saturated ({max(level.values()):,.0f} ADU): shoot it shorter, or dim the "
                         "panel (about half of the camera's range is good, 30,000 ADU for most)")
    rates = {c: (v - bias) / frame.exptime for c, v in level.items()}
    return rates, bias, frame.exptime


