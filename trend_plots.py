"""The Trends tab's picture: one value of one setup over time (no Tk needed: the tests, the self-test and the system
report draw it with Agg).

draw_trend(fig, points, words, unit, now=None, spec=None, event=None, events=None) fills a Figure with one axis:
  dots          each night or run, with its error bar; on-sky nights that were not photometric are hollow (gray: too
                short to judge), a night that was only marginal (the zero point drifted) is orange
  dashed line   the value the profile holds now (blue, with its source)
  dotted line   the maker's spec at this gain setting (gray), for camera values that have one
  events        what happened to the system ([{"date", "note"}]): a thin vertical line each, with its number; in words under the plot
  event         an optional date to split at (one of the events, or any date): a vertical line, and the mean before and after
stamp(fig, version) writes "Created <DTG> · SHOBS-FLUX <version>" in the lower right corner for an exported PNG."""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np

import sky_plots
from sky_plots import BLUE, HINT, ORANGE

SPEC_GREY = "#7a8a94"
EVENT = "#6a1b9a"


def _display_day(d) -> str:
    """1.3.0 (FLUX-15): a date in the Dates choice."""
    import display
    return display.day(d)


def _day(text):
    try:
        return datetime.strptime(str(text)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def num(x, sign: bool = False) -> str:
    """A number for a sentence: 4 decimals under 1, 3 under 100, 1 above ('+0.0002', '20.158', '16610.0')."""
    if not _finite(x):
        return "—"
    nd = 4 if abs(x) < 1 else (3 if abs(x) < 100 else 1)
    return f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"


def before_after(points: list[dict], event: str) -> dict | None:
    """The weighted mean before the event date and from it on, and the change with its uncertainty. None when either
    side has no point. Each side's ± is the error of its mean (the points' own errors, or their scatter when larger)."""
    ev = _day(event)
    if ev is None:
        return None

    def side(ps):
        vals = np.array([p["value"] for p in ps], float)
        sig = np.array([p["sigma"] if _finite(p.get("sigma")) and p["sigma"] > 0 else np.nan for p in ps], float)
        if not len(vals):
            return None
        if np.all(np.isfinite(sig)):
            w = 1.0 / sig ** 2
            m = float(np.sum(w * vals) / np.sum(w))
            e = float(1.0 / math.sqrt(np.sum(w)))
        else:
            m = float(np.mean(vals))
            e = float("nan")
        if len(vals) > 1:
            e_sc = float(np.std(vals, ddof=1) / math.sqrt(len(vals)))
            e = e_sc if not math.isfinite(e) else max(e, e_sc)
        return {"mean": m, "err": e, "n": len(vals)}
    pts = [p for p in points if _day(p["date"]) is not None and _finite(p.get("value"))]
    b = side([p for p in pts if _day(p["date"]) < ev])
    a = side([p for p in pts if _day(p["date"]) >= ev])
    if not b or not a:
        return None
    d = a["mean"] - b["mean"]
    de = math.hypot(b["err"], a["err"]) if math.isfinite(b["err"]) and math.isfinite(a["err"]) else float("nan")
    return {"before": b, "after": a, "change": d, "change_err": de}


def fields(points: list[dict], event: str, after: bool) -> set:
    """The targets of the nights before the event date, or from it on."""
    import onsky
    return {onsky.name_key(p.get("target")) for p in points if p.get("target") and (str(p["date"])[:10] >= event) == after}


def _unit_words(unit) -> str:
    import history
    return history.unit_words(unit)


def y_label(points: list[dict], words: str, unit: str) -> str:
    """'<Value name> (<unit>)': 'Read noise (e⁻)', 'Seeing in focus, FWHM (″)'. The value's own name when the points
    say which value they are (words may carry a band: 'Zero point at airmass 1 (green (TG))'), else words."""
    import history
    keys = {p.get("key") for p in points or [] if p.get("key")}
    if len(keys) == 1:
        return history.axis_label(keys.pop(), unit)
    name = str(words or "").replace(" (FWHM)", ", FWHM")
    u = _unit_words(unit)
    return f"{name} ({u})" if u else name


def shown_events(points: list[dict], events: list[dict] | None, date_from: str = "", date_to: str = "") -> list[tuple]:
    """[(number, event)]: the events a plot of these points marks, those from its first point on and within the picked dates.
    An event keeps the number it has in the whole list, so every plot of a system calls it the same."""
    days = [str(p["date"])[:10] for p in points if _day(p.get("date")) is not None and _finite(p.get("value"))]
    if not days:
        return []
    first = max(min(days), date_from or "")
    return [(i, e) for i, e in enumerate(events or [], 1) if first <= e["date"] <= (date_to or "9999")]


def _high(ax) -> float:
    """The plot's height in points."""
    return max(20.0, ax.get_position().height * ax.figure.get_figheight() * 72.0)


def _mark_events(ax, marks: list[tuple], split: str | None, compact: bool) -> None:
    """A thin line per event with its number in a flag at the foot; flags that would touch become one."""
    import matplotlib.dates as mdates
    lo, hi = (float(v) for v in ax.get_xlim())
    size = 6.5 if compact else 8
    per_day = max(20.0, ax.get_position().width * ax.figure.get_figwidth() * 72.0) / (hi - lo)         # points

    def said(nums) -> str:
        return ", ".join(nums) if len(nums) < 4 else f"{nums[0]}–{nums[-1]}"

    def wide(nums) -> float:
        return len(said(nums)) * 0.6 * size + 8
    groups: list = []
    for i, e in marks:
        x = float(mdates.date2num(_day(e["date"])))
        if e["date"] != split:
            ax.axvline(x, color=EVENT, linewidth=0.9, linestyle=(0, (2, 2)), zorder=1.5)
        groups.append([x, x, [str(i)]])
        while len(groups) > 1:
            (a0, a1, na), (b0, b1, nb) = groups[-2:]
            if ((b0 + b1) - (a0 + a1)) / 2 * per_day >= (wide(na) + wide(nb)) / 2:
                break
            groups[-2:] = [[a0, b1, na + nb]]
    for x0, x1, nums in groups:
        ax.text((x0 + x1) / 2, 0.02, said(nums), transform=ax.get_xaxis_transform(), ha="center", va="bottom",
                fontsize=size, color=EVENT, zorder=4, clip_on=True,
                bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "edgecolor": EVENT, "linewidth": 0.8})


KEY_SIZE = 8.0                # points
KEY_LINES = 4                 # the most lines of event words under a plot


def _write_key(fig, ax, items: list[str], bottom: float) -> None:
    """The events in words under the dates (the before / after first), with room made for them at the foot of the figure. A
    low figure gets fewer lines, so that the plot itself never shrinks away."""
    import textwrap
    wide = max(30, int(fig.get_figwidth() * 72 * 0.85 / (0.52 * KEY_SIZE)))
    high, step = fig.get_figheight() * 72, KEY_SIZE * 1.35
    lines, line = [], ""
    for item in items:
        for part in textwrap.wrap(item, wide) or [""]:
            if line and len(line) + 5 + len(part) > wide:
                lines.append(line)
                line = part
            else:
                line = f"{line}     {part}" if line else part
    lines.append(line)
    most = max(1, min(KEY_LINES, int((0.38 * high - 30) / step)))
    if len(lines) > most:
        more = " … (all of them: Events…)"
        lines = lines[:most]
        if len(lines[-1]) + len(more) > wide:
            lines[-1] = lines[-1][:wide - len(more)].rstrip()
        lines[-1] += more
    ax.set_xlabel("\n".join(lines), fontsize=KEY_SIZE, color=EVENT, loc="left", linespacing=1.25)
    need = (30 + len(lines) * step) / high
    fig.subplots_adjust(bottom=min(0.5, max(bottom, need)))


def draw_trend(fig, points: list[dict], words: str, unit: str, now: dict | None = None, spec: float | None = None,
               event: str | None = None, title: str | None = None, ax=None, compact: bool = False,
               events: list[dict] | None = None, date_from: str = "", date_to: str = "", bottom: float = 0.14) -> None:
    """points: from history.series_points (date, value, sigma, photometric, marginal). now: the profile's value
    record (value, sigma, source). spec: the maker's value at this gain. ax: draw into this axis (the report) instead
    of clearing the figure."""
    own = ax is None                   # only a plot with a figure of its own says its events in words under it
    if own:
        fig.clear()
        ax = fig.add_subplot(111)
        fig.subplots_adjust(left=0.1, right=0.97, top=0.86, bottom=bottom)
    sky_plots._style(ax)
    sky_plots._title(ax, title or words)
    ax.set_ylabel(y_label(points, words, unit), fontsize=8.5 if compact else 10.5)
    unit = _unit_words(unit)
    pts = [p for p in points if _day(p["date"]) is not None and _finite(p.get("value"))]
    if not pts:
        sky_plots._empty(ax, "nothing measured for this setup in these dates")
        return
    groups = (("used", BLUE, BLUE, "o"),
              ("marginal", ORANGE, ORANGE, "o"),
              ("not photometric", BLUE, "white", "o"),
              ("short", SPEC_GREY, "white", "o"))
    for name, edge, face, marker in groups:
        if name == "used":
            sel = [p for p in pts if p.get("photometric") is not False and not p.get("marginal")]
        elif name == "marginal":
            sel = [p for p in pts if p.get("marginal")]
        else:
            sel = [p for p in pts if p.get("photometric") is False and not p.get("marginal")
                   and bool(p.get("too_short")) == (name == "short")]
        if not sel:
            continue
        x = [_day(p["date"]) for p in sel]
        y = [p["value"] for p in sel]
        e = [p["sigma"] if _finite(p.get("sigma")) else 0.0 for p in sel]
        label = {"used": "measured" if all(p.get("photometric") is None for p in pts) else "photometric night",
                 "marginal": "marginal night (drifting)", "not photometric": "not photometric",
                 "short": "too short to judge the sky"}[name]
        ax.errorbar(x, y, yerr=e, fmt=marker, ms=6, mfc=face, mec=edge, ecolor=edge, elinewidth=1, capsize=2,
                    zorder=3, label=label, linestyle="none")
    old = [p for p in pts if p.get("judged_by")]
    if old:                          # values today's rules could not re-read (their on-sky log is gone): ringed
        vers = sorted({p["judged_by"] for p in old})
        ax.plot([_day(p["date"]) for p in old], [p["value"] for p in old], linestyle="none", marker="o", ms=11,
                mfc="none", mec=SPEC_GREY, mew=1.2, zorder=4, label="judged by FLUX " + ", ".join(vers))
    left = [p for p in pts if p.get("left_behind") and not p.get("judged_by")]
    if left:                         # the camera's gain or a limit changed since, and their log is gone
        ax.plot([_day(p["date"]) for p in left], [p["value"] for p in left], linestyle="none", marker="o", ms=11,
                mfc="none", mec=ORANGE, mew=1.2, zorder=4, label="on an earlier camera gain or limit")
    days = [_day(p["date"]) for p in pts]
    if now and _finite(now.get("value")):
        src = now.get("source") or ""
        ax.axhline(now["value"], color=BLUE, linewidth=1.0, linestyle="--", zorder=2,
                   label=f"profile now {now['value']:g}" + (f" ({src})" if src else ""))
    if _finite(spec):
        ax.axhline(spec, color=SPEC_GREY, linewidth=1.2, linestyle=":", zorder=2, label=f"maker's spec {spec:g}")
    change = ""
    if event and _day(event):
        ev = _day(event)
        ax.axvline(ev, color=EVENT, linewidth=1.2, zorder=2, label=f"event {_display_day(ev)}")
        ba = before_after(pts, event)
        if ba:
            lo, hi = min(days + [ev]), max(days + [ev])
            ax.hlines(ba["before"]["mean"], lo, ev, colors=EVENT, linestyles="-.", linewidth=1.0, zorder=2)
            ax.hlines(ba["after"]["mean"], ev, hi, colors=EVENT, linestyles="-.", linewidth=1.0, zorder=2)
            ch = ba["change"]
            err = ba["change_err"]
            change = f"after − before: {num(ch, True)}" + (f" ± {num(err)}" if math.isfinite(err) else "") + f" {unit}"
        days = days + [ev]
    marks = shown_events(pts, events, date_from, date_to)
    days = days + [_day(e["date"]) for _i, e in marks]
    sky_plots._date_axis(ax, days)
    if marks:
        _mark_events(ax, marks, str(event)[:10] if event else None, compact)
    if own and (marks or change):
        _write_key(fig, ax, ([change] if change else [])
                   + [f"{i}  {_display_day(_day(e['date']))}: {e['note']}" for i, e in marks], bottom)
    ys = [p["value"] for p in pts] + [v for v in ((now or {}).get("value"), spec) if _finite(v)]
    es = [p["sigma"] if _finite(p.get("sigma")) else 0.0 for p in pts]
    lo = min(y - e for y, e in zip([p["value"] for p in pts], es))
    hi = max(y + e for y, e in zip([p["value"] for p in pts], es))
    lo, hi = min([lo] + ys), max([hi] + ys)
    pad = (hi - lo) * 0.15 or abs(hi) * 0.05 or 1.0
    ax.ticklabel_format(axis="y", style="plain", useOffset=False) if max(abs(lo), abs(hi)) >= 1 else None
    top = hi + pad * (3.0 if compact else 2.2)                      # room at the top for the legend
    foot = lo - pad
    if marks:                                                       # and at the foot for the flags, under the lowest point
        f = min(0.35, (17.0 if compact else 21.0) / _high(ax))
        foot = min(foot, lo - f / (1.0 - f) * (top - lo))
    ax.set_ylim(foot, top)
    ax.legend(loc="upper left", fontsize=6.5 if compact else 8, frameon=False, ncol=2 if compact else 3)


def stamp(fig, version: str, setup_words: str = ""):
    """The DTG line on an exported picture (remove it afterward: it is not shown on screen)."""
    import history
    text = f"Created {history.dtg()} · SHOBS-FLUX {version}"
    if setup_words:
        text = f"{setup_words}   ·   {text}"
    return fig.text(0.995, 0.004, text, fontsize=6.5, color=HINT, ha="right", va="bottom")

