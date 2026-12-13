"""The Sky page's pictures: one night's zero points and every night's zero point and seeing.

draw(fig, summary, selected) fills a matplotlib Figure (no Tk needed, so the tests and the self-test render it with
Agg), 2 × 2:
  top left      the selected night: each frame's zero point against airmass, with the fitted line ZP1 − k (X − 1)
                (blue = a photometric night, orange = not photometric);
  top right     the selected night's timeline (1.1.0): each frame's zero point moved to airmass 1 against the time
                (hours UT), the clear stretches shaded green, thin cloud gray, dew and cloud labeled, the meridian
                flip dashed;
  bottom left   every night: the zero point at airmass 1 with its error bar (filled = photometric and used, hollow =
                set aside), the combined value as a line with its ± band;
  bottom right  every night: the seeing (in focus = blue dots, defocused = orange triangles, imaging focus = gray
                hollow squares, kept out of the median) and the in-focus median.
With no night selected the top row shows the newest night that has a zero point."""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np

import onsky

INK = "#1c2b33"
GRID = "#e3e9ed"
HINT = "#5d6d76"
BLUE = "#1f5f99"
ORANGE = "#e07b00"
BAND_COLORS = {"TG": "#2e7d32", "V": "#2e7d32", "CV": "#37474f", "TR": "#c62828", "R": "#c62828", "TB": "#1565c0",
               "B": "#1565c0", "I": "#6a1b9a", "SG": "#2e7d32", "SR": "#c62828", "SI": "#6a1b9a", "SZ": "#4e342e",
               "SU": "#283593"}
FONT = 9.5


def _style(ax):
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#9aa7b0")
    ax.tick_params(colors=INK, labelsize=9)
    ax.xaxis.label.set_color(INK)
    ax.yaxis.label.set_color(INK)
    ax.xaxis.label.set_fontsize(FONT)
    ax.yaxis.label.set_fontsize(FONT)


def _title(ax, text):
    ax.set_title(text, fontsize=10, color=INK, loc="left")


def _empty(ax, text):
    ax.text(0.5, 0.5, text, ha="center", va="center", color=HINT, fontsize=FONT, transform=ax.transAxes)
    ax.set_xticks([])
    ax.set_yticks([])


def _finite(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _has_zp(r) -> bool:
    return r is not None and r.zp_frame is not None and np.isfinite(np.asarray(r.zp_frame, dtype=float)).sum() >= 2 \
        and r.ds.airmass is not None and len(r.ds.airmass) == len(r.zp_frame)


def night_for(summary, selected):
    """The night the top row shows: the selected one, else the newest usable night with a zero point."""
    if selected is not None:
        return selected
    for r in (summary.nights if summary else []):
        if r.usable and _has_zp(r):
            return r
    return None


def _day(night: str):
    try:
        return datetime.strptime(night, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def draw(fig, summary, selected=None) -> None:
    fig.clear()
    gs = fig.add_gridspec(2, 2, wspace=0.30, hspace=0.62, left=0.09, right=0.985, top=0.93, bottom=0.11)
    axes = [fig.add_subplot(gs[i, j]) for i in (0, 1) for j in (0, 1)]
    for ax in axes:
        _style(ax)
    r = night_for(summary, selected)
    _zp_airmass(axes[0], r)
    _zp_time(axes[1], r)
    _zp_nights(axes[2], summary)
    _seeing_nights(axes[3], summary)


def _legend_top(ax, ncol: int = 2, room: float = 0.32) -> None:
    """The legend in a band of free space above the data (never over a point)."""
    if not ax.get_legend_handles_labels()[0]:
        return
    lo, hi = ax.get_ylim()
    inverted = lo > hi
    a, b = (hi, lo) if inverted else (lo, hi)
    b = b + room * (b - a)
    ax.set_ylim((b, a) if inverted else (a, b))
    ax.legend(loc="upper right", ncol=ncol, fontsize=9, frameon=True, framealpha=0.95, edgecolor=GRID,
              handlelength=1.6, columnspacing=1.0, borderaxespad=0.3)


def _night_words(r) -> str:
    import display          # 1.3.0 (Fable F130-6): the night in the Dates choice, as the table beside it
    return f"{display.day(r.ds.night) if r.ds.night else ''} {r.ds.target}".strip() if r is not None else ""


def _zp_airmass(ax, r):
    _title(ax, "Zero point against airmass" + (f"  ·  {_night_words(r)}" if r is not None else ""))
    ax.set_xlabel("airmass X")
    ax.set_ylabel("zero point (mag, 1 e⁻/s)")
    if not _has_zp(r):
        _empty(ax, "no zero point this night" if r is not None else "no night with a zero point yet")
        return
    x = np.asarray(r.ds.airmass, dtype=float)
    z = np.asarray(r.zp_frame, dtype=float)
    ok = np.isfinite(x) & np.isfinite(z)
    use = getattr(r, "use_mask", None)
    clear = (np.asarray(use, dtype=bool) & ok) if (r.photometric and use is not None and len(use) == len(z)) \
        else np.zeros(len(z), dtype=bool)
    if (ok & ~clear).any():                        # 1.1.0: only the clear stretches' frames are blue
        ax.scatter(x[ok & ~clear], z[ok & ~clear], s=12, color=ORANGE if not clear.any() else "#9aa7b0",
                   alpha=0.75, zorder=3, label="frames (not photometric)" if not clear.any() else "other frames")
    if clear.any():
        ax.scatter(x[clear], z[clear], s=12, color=BLUE, alpha=0.75, zorder=3, label="frames in clear stretches")
    if _finite(r.zp1) and _finite(r.k_used) and ok.any():
        xs = np.linspace(float(np.min(x[ok])), float(np.max(x[ok])), 20)
        ax.plot(xs, r.zp1 - r.k_used * (xs - 1.0), color=INK, linewidth=1.4, zorder=4,
                label=f"ZP1 {r.zp1:.3f}, k {r.k_used:.3f}")
    _legend_top(ax, ncol=1, room=0.45)


def _hours(jd) -> np.ndarray:
    jd = np.asarray(jd, dtype=float)
    base = math.floor(float(np.nanmin(jd)) - 0.5) + 0.5        # 0 h UT of the day of the first frame
    return (jd - base) * 24.0


def _zp_time(ax, r):
    """1.1.0 (#5): the night's timeline. Frames in a clear stretch blue, the rest gray; clear stretches shaded green,
    thin cloud gray, dew red-orange, cloud or haze blue-gray (labeled); the meridian flip a dashed line."""
    _title(ax, "Zero point at airmass 1 through the night")
    ax.set_xlabel("time (hours UT)")
    ax.set_ylabel("zero point at X = 1 (mag)")
    if not _has_zp(r) or not _finite(r.k_used):
        _empty(ax, "no zero point this night" if r is not None else "no night with a zero point yet")
        return
    x = np.asarray(r.ds.airmass, dtype=float)
    z = np.asarray(r.zp_frame, dtype=float) + r.k_used * (x - 1.0)
    jd = np.asarray(r.ds.jd, dtype=float)
    ok = np.isfinite(z) & np.isfinite(jd)
    if not ok.any():
        _empty(ax, "no zero point this night")
        return
    base = math.floor(float(np.nanmin(jd[ok])) - 0.5) + 0.5

    def hrs(v):
        return (np.asarray(v, dtype=float) - base) * 24.0
    stretches = list(getattr(r, "stretches", []) or [])
    clear = np.zeros(len(jd), dtype=bool)
    for st in stretches:
        if st.counted and st.frames is not None and len(st.frames) == len(jd):
            clear |= st.frames
    shown = set()

    def label(key, words):
        if key in shown:
            return None
        shown.add(key)
        return words
    for st in stretches:
        if st.counted:
            ax.axvspan(float(hrs(st.jd0)), float(hrs(st.jd1)), color="#c8e6c9", alpha=0.7, zorder=1,
                       label=label("clear", "clear stretch"))
        else:
            ax.axvspan(float(hrs(st.jd0)), float(hrs(st.jd1)), color="#e0e0e0", alpha=0.8, zorder=1,
                       label=label("thin", "thin cloud"))
    for p in getattr(r, "bad_parts", []) or []:
        if p.kind == "short":                       # steady, only too short to count: not cloud, left unshaded
            continue
        dew = p.kind == "dew"
        ax.axvspan(float(hrs(p.jd0)), float(hrs(p.jd1)), color="#ffccbc" if dew else "#dfe7ee", alpha=0.75,
                   zorder=1, label=label(p.kind, "dew" if dew else "cloud or haze"))
    in_c, out_c = ok & clear, ok & ~clear
    if out_c.any():
        ax.scatter(hrs(jd[out_c]), z[out_c], s=10, color="#9aa7b0", alpha=0.8, zorder=3)
    if in_c.any():
        ax.scatter(hrs(jd[in_c]), z[in_c], s=12, color=BLUE, alpha=0.8, zorder=3)
    seg = r.ds.segment
    if seg is not None and len(seg) == len(jd):
        flip = np.asarray([str(v or "") == "flip" for v in seg]) & ok
        if flip.any() and (~flip & ok).any():
            ax.axvline(float(hrs(np.min(jd[flip]))), color=INK, linewidth=1.0, linestyle=":", zorder=2,
                       label="meridian flip")
    if _finite(r.zp1) and r.photometric:
        ax.axhline(r.zp1, color=INK, linewidth=1.0, linestyle="--", zorder=2, label=f"ZP1 {r.zp1:.3f}")
    # the whole night shows, but a deep fade (dew, thick cloud) must not flatten the clear part
    if in_c.any():
        lo, hi = float(np.nanmin(z[in_c])), float(np.nanmax(z[in_c]))
        allz = z[ok]
        span = max(hi - lo, 0.05)
        ylo = max(float(np.nanmin(allz)), lo - 4.0 * span)
        yhi = min(float(np.nanmax(allz)), hi + 2.0 * span)
        ax.set_ylim(ylo - 0.1 * span, yhi + 0.1 * span)
    _legend_top(ax, ncol=3, room=0.45)
    from matplotlib.ticker import FuncFormatter
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: f"{v % 24:g}"))


def _zp_nights(ax, summary):
    _title(ax, "Zero point per night (filled = used)")
    ax.set_ylabel("zero point at X = 1 (mag)")
    nights = [r for r in (summary.nights if summary else []) if _finite(r.zp1) and _day(r.ds.night)]
    if not nights:
        _empty(ax, "no night has a zero point yet")
        ax.set_xticks([])
        return
    for band in sorted({r.ds.band for r in nights}):
        bs = summary.bands.get(band)
        col = BAND_COLORS.get(band, INK)
        rs = [r for r in nights if r.ds.band == band]
        used = set(bs.zp_nights) if bs else set()
        for r in rs:
            filled = r.photometric and r.ds.night in used
            ax.errorbar([_day(r.ds.night)], [r.zp1], yerr=[r.zp1_sigma if _finite(r.zp1_sigma) else 0.0],
                        fmt="o", ms=6, color=col, mfc=col if filled else "none", mec=col, elinewidth=1.0,
                        capsize=2, zorder=3)
        if bs is not None and _finite(bs.zp1):
            ax.axhline(bs.zp1, color=col, linewidth=1.2, zorder=2,
                       label=f"{onsky.BAND_WORDS.get(band, band)} {bs.zp1:.3f}")
            if _finite(bs.zp1_sigma):
                ax.axhspan(bs.zp1 - bs.zp1_sigma, bs.zp1 + bs.zp1_sigma, color=col, alpha=0.12, zorder=1)
    _date_axis(ax, [_day(r.ds.night) for r in nights])
    _legend_top(ax, ncol=2)


def _seeing_nights(ax, summary):
    _title(ax, "Seeing per night")
    ax.set_ylabel("FWHM (″)")
    rs = [r for r in (summary.nights if summary else []) if _finite(r.fwhm_arcsec) and _day(r.ds.night)]
    if not rs:
        _empty(ax, "no seeing measured yet")
        ax.set_xticks([])
        return
    img = [r for r in rs if getattr(r, "imaging", False)]
    inf = [r for r in rs if not r.defocused and r not in img]
    dfc = [r for r in rs if r.defocused and r not in img]
    if img:                          # astrophotography (careful focus): shown, never in the photometry median
        ax.scatter([_day(r.ds.night) for r in img], [r.fwhm_arcsec for r in img], s=30, marker="s",
                   facecolors="none", edgecolors=HINT, zorder=3, label="imaging focus")
    if inf:
        ax.scatter([_day(r.ds.night) for r in inf], [r.fwhm_arcsec for r in inf], s=28, color=BLUE, zorder=3,
                   label="in focus")
        med = float(np.median([r.fwhm_arcsec for r in inf]))
        ax.axhline(med, color=BLUE, linewidth=1.0, linestyle="--", zorder=2, label=f"in-focus median {med:.2f}″")
    if dfc:
        ax.scatter([_day(r.ds.night) for r in dfc], [r.fwhm_arcsec for r in dfc], s=34, marker="^", color=ORANGE,
                   zorder=3, label="defocused")
    _date_axis(ax, [_day(r.ds.night) for r in rs])
    top = max(r.fwhm_arcsec for r in rs)
    ax.set_ylim(0, top * 1.15)
    _legend_top(ax, ncol=3, room=0.35)


def _date_axis(ax, days):
    """Dates on the x axis, the limits set from the nights themselves (matplotlib's own margins around one date are
    years wide, which labeled every tick "Jan 01"); one night gets 1.5 days either side."""
    import matplotlib.dates as mdates
    nums = [mdates.date2num(d) for d in days if d is not None]
    if not nums:
        return
    lo, hi = min(nums), max(nums)
    pad = 1.5 if hi - lo < 2 else max(1.0, 0.06 * (hi - lo))
    ax.set_xlim(lo - pad, hi + pad)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=2, maxticks=5))
    import display          # 1.3.0 (FLUX-15): the Dates choice
    ax.xaxis.set_major_formatter(mdates.DateFormatter(display.axis_format(hi - lo)))
