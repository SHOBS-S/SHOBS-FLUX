"""The Trends tab (0.5): the runs in FLUX's history (Check images, bench and dark runs, saved Sky nights), and any value of any setup over time.

Top: the setup (a system = telescope + camera, or a camera on its own), the value, the dates, and the system's events (a
mirror cleaning, a collimation): all are marked on the plot, and one, or any date, compares before and after. Export PNG (stamped with the date-time group)
and Export CSV save what is plotted; System report… makes the PDF report of a telescope + camera.
Middle: the trend plot (trend_plots.draw_trend). Bottom: the runs of this setup; a run can be taken off the page
(a bad night, a test) and put back: nothing is deleted."""
from __future__ import annotations

import json
import os
import re
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox, ttk

import display      # 1.3.0 (FLUX-15): Dates and Temperatures choices
import history
import settings
import shobs_profile as sp
import style
from style import px

RANGES = ("All dates", "Last 30 days", "Last 90 days", "Last year", "These dates")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}


def parse_date(text: str) -> str | None:
    """'2026-10-30', '30 Oct 2026', 'Oct 30, 2026', '30Oct26', '10/30/2026' → '2026-10-30'; '' → ''; anything else
    → None. Every form the Dates choice shows (1.3.0) reads back."""
    t = (text or "").strip()
    if not t:
        return ""
    t = re.sub(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+", "", t)       # 1.3.0: a date as FLUX shows it, weekday and all
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%m/%d/%Y", "%d%b%y", "%d %b %y", "%b %d, %Y", "%b %d %Y",
                "%B %d, %Y"):
        try:
            return datetime.strptime(t, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    m = re.match(r"^(\d{1,2})\s*([A-Za-z]{3})[a-z]*\s*(\d{2,4})$", t)
    if m and m.group(2).lower() in MONTHS:
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            return datetime(y, MONTHS[m.group(2).lower()], int(m.group(1))).strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


NO_SPLIT = "(no split)"


def event_words(e: dict) -> str:
    """'29 Dec 2026: Collimation', as the Before / after box lists it."""
    return f"{display.day(e['date'])}: {e['note']}"


def parse_event(text: str) -> str | None:
    """The date in the Before / after box, picked from the list or typed: '' when there is none, None when it is no date."""
    t = (text or "").strip()
    return "" if t in ("", NO_SPLIT) else parse_date(t.split(": ", 1)[0])


def safe_name(text: str) -> str:
    return re.sub(r"\s+", " ", "".join(c if c.isalnum() or c in " .+-_()" else "-" for c in text)).strip()


def downloads_dir() -> str:
    d = os.path.join(os.path.expanduser("~"), "Downloads")
    return d if os.path.isdir(d) else os.path.expanduser("~")


def now_record(setup: dict, key: str, channel):
    """The value the setup's profile holds now for key (and channel), as a value record, or None."""
    path = setup.get("path")
    if not path:
        return None
    try:
        doc = sp.load(path)
    except sp.ProfileError:
        return None
    if setup["kind"] == "system":
        part, _, name = key.partition(".")
        if part == "bands":
            rec = ((doc.get("bands") or {}).get(channel) or {}).get(name)
            if name == "fwhm_defocus" and isinstance(rec, dict) and not sp.is_record(rec):
                return None                       # one value per defocus setting: no single line
            return rec if sp.is_record(rec) else None
        rec = (doc.get(part) or {}).get(name)
        return rec if sp.is_record(rec) else None
    if channel and not str(channel).endswith("C"):
        _v, rec = sp.camera_value(doc, key, channel)
    else:
        _v, rec = sp.camera_value(doc, key)
    return rec


def spec_value(setup: dict, key: str):
    """The maker's spec at the camera's gain setting, for gain / read noise / full well (camera setups)."""
    if setup["kind"] != "camera" or not setup.get("path") or key not in ("gain_e_per_adu", "read_noise_e",
                                                                          "full_well_e"):
        return None
    try:
        doc = sp.load(setup["path"])
    except sp.ProfileError:
        return None
    import report
    spec = report.camera_spec(doc)
    v = sp.spec_at(spec, key, (doc.get("mode") or {}).get("gain_setting"))
    if key == "gain_e_per_adu":
        import instrument                      # 1.3.0 (Fable F130-3): per file ADU, as the measured points
        v = instrument.spec_gain_per_file(v, doc)
    return v


def runs_for(setup: dict, removed: bool = False) -> list[dict]:
    """The runs of one setup, newest first (system: its on-sky nights and saves; camera: its checks, bench and dark
    runs)."""
    out = []
    cache: dict = {}
    for r in history.recent_runs(2000, removed=removed):
        if setup["kind"] == "system":
            if r["kind"] in ("onsky", "sky"):
                if history.same_system(r.get("system_id"), setup["id"]):
                    out.append(r)
                else:
                    why = history.joins_setup(r.get("system_id"), setup["id"], cache)
                    if why:
                        out.append(dict(r, joined=why))
        elif r["kind"] in ("check", "bench", "darks") and r.get("camera_id") == setup["id"]:
            out.append(r)
    return out


KIND_WORDS = {"onsky": "night", "sky": "saved", "check": "check", "bench": "bench", "darks": "darks"}


def _nights_words(nights: list) -> str:
    nights = sorted({str(n) for n in nights if n})
    if not nights:
        return ""
    if len(nights) == 1:
        return f"night {nights[0]}"
    return f"{len(nights)} nights, {nights[0]} to {nights[-1]}"


def read_words(r: dict, runs: list | None = None) -> str:
    """The "What it read" column. A night run: its on-sky log. A SAVED run (0.6.0): the log(s) and night(s) it
    saved, like a night run ("…\\onsky\\2026-10-22__hd-219134__….json and 3 more logs · 4 nights, 2026-10-19 to
    2026-10-22"), or the folder of lights and its night; a run saved by FLUX before 0.6.0 kept only the onsky folder:
    the nights recorded with it (same setup, same minute) are named when there are any. runs: the rows on the page."""
    src = str(r.get("source") or "")
    if r.get("kind") != "sky":
        return src
    try:
        summ = json.loads(r.get("summary") or "{}")
    except (TypeError, ValueError):
        summ = {}
    summ = summ if isinstance(summ, dict) else {}
    logs = [str(x) for x in (summ.get("logs") or []) if x]
    nights = list(summ.get("night_list") or [])
    folder_run = bool(src) and not src.lower().endswith(".json") and os.path.normcase(os.path.normpath(src)) != \
        os.path.normcase(os.path.normpath(sp.onsky_dir(make=False)))
    if not logs:                                       # saved before 0.6.0: the nights recorded with it
        when = str(r.get("started") or "")[:16]
        mine = [q for q in runs or [] if q.get("kind") == "onsky" and str(q.get("started") or "")[:16] == when
                and q.get("system_id") == r.get("system_id")]
        logs = [_base(q.get("source")) for q in mine if q.get("source")]
        for q in mine:
            try:
                n = (json.loads(q.get("summary") or "{}") or {}).get("night")
            except (TypeError, ValueError, AttributeError):
                n = None
            if n:
                nights.append(n)
        if not logs and not folder_run:
            return (f"{src} (the on-sky logs of this setup; FLUX before 0.6.0 did not keep which ones; the nights "
                    "it used are the night runs saved before it)")
    nw = _nights_words(nights)
    if folder_run:                                     # the lights folder, its own log, and the setup's other logs
        own = next((x for x in logs if "__flux-" in x.lower()), "")
        more = len([x for x in logs if x != own])
        return (src + (f" (its log {own})" if own else "")
                + (f" and {more} more log{'s' if more != 1 else ''}" if more > 0 else "") + (f" · {nw}" if nw else ""))
    folder = os.path.dirname(src) if src.lower().endswith(".json") else (src or sp.onsky_dir(make=False))
    first = logs[0] if logs else _base(src)
    more = len(logs) - 1
    return (os.path.join(folder, first) + (f" and {more} more log{'s' if more != 1 else ''}" if more > 0 else "")
            + (f" · {nw}" if nw else ""))


def _base(path) -> str:
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1]


class HistoryPage:
    title = "History"

    def __init__(self, app, parent):
        self.app = app
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.setups: list[dict] = []
        self.only: list | None = None         # the setting the Systems page has open (its sky and its camera)
        self.series: list[tuple] = []
        self.points: list[dict] = []
        self.fig = self.canvas = None
        self.run_rows: dict[str, dict] = {}
        self.system = None                      # whose events these are (the Systems page sets it)

        top = ttk.Frame(self.frame, style="Card.TFrame")
        top.pack(fill=tk.X)
        ttk.Label(top, text="Show", style="Card.TLabel").pack(side=tk.LEFT)
        self.setup_var = tk.StringVar()
        self.setup_box = ttk.Combobox(top, textvariable=self.setup_var, state="readonly", width=48)
        self.setup_box.pack(side=tk.LEFT, padx=(px(app, 6), px(app, 12)))
        self.setup_box.bind("<<ComboboxSelected>>", lambda _e: self.pick_setup())
        ttk.Label(top, text="Value", style="Card.TLabel").pack(side=tk.LEFT)
        self.value_var = tk.StringVar()
        self.value_box = ttk.Combobox(top, textvariable=self.value_var, state="readonly", width=44)
        self.value_box.pack(side=tk.LEFT, padx=(px(app, 6), 0))
        self.value_box.bind("<<ComboboxSelected>>", lambda _e: self.redraw())

        row2 = ttk.Frame(self.frame, style="Card.TFrame")
        row2.pack(fill=tk.X, pady=(px(app, 6), 0))
        ttk.Label(row2, text="Dates", style="Card.TLabel").pack(side=tk.LEFT)
        self.range_var = tk.StringVar(value=RANGES[0])
        rb = ttk.Combobox(row2, textvariable=self.range_var, state="readonly", values=RANGES, width=14)
        rb.pack(side=tk.LEFT, padx=(px(app, 6), px(app, 6)))
        rb.bind("<<ComboboxSelected>>", lambda _e: self.pick_range())
        self.from_var, self.to_var, self.event_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._dates_seen = ("", "", "")         # what the date boxes held at the last redraw
        ttk.Label(row2, text="from", style="Card.TLabel").pack(side=tk.LEFT)
        self.from_entry = ttk.Entry(row2, textvariable=self.from_var, width=12)
        self.from_entry.pack(side=tk.LEFT, padx=px(app, 4))
        ttk.Label(row2, text="to", style="Card.TLabel").pack(side=tk.LEFT)
        self.to_entry = ttk.Entry(row2, textvariable=self.to_var, width=12)
        self.to_entry.pack(side=tk.LEFT, padx=px(app, 4))
        ttk.Label(row2, text="   Before / after", style="Card.TLabel").pack(side=tk.LEFT)
        self.event_entry = ttk.Combobox(row2, textvariable=self.event_var, width=34, postcommand=self._fill_events)
        self.event_entry.pack(side=tk.LEFT, padx=px(app, 4))
        self.event_entry.bind("<<ComboboxSelected>>", lambda _e: self._picked_event())
        self.events_btn = ttk.Button(row2, text="Events…", command=self.edit_events, state="disabled")
        self.events_btn.pack(side=tk.LEFT, padx=(px(app, 4), 0))
        for e in (self.from_entry, self.to_entry, self.event_entry):
            e.bind("<Return>", lambda _e: self.typed_dates())
            e.bind("<FocusOut>", lambda _e: self.typed_dates())
        row3 = ttk.Frame(self.frame, style="Card.TFrame")
        row3.pack(fill=tk.X, pady=(px(app, 6), 0))
        ttk.Button(row3, text="Export PNG…", command=self.export_png).pack(side=tk.LEFT)
        ttk.Button(row3, text="Export CSV…", command=self.export_csv).pack(side=tk.LEFT, padx=(px(app, 6), 0))
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(row3, textvariable=self.msg_var, style="Card.TLabel", justify=tk.LEFT)
        self.msg.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(px(app, 12), 0))
        from flux_app import follow_wrap
        follow_wrap(self.msg, row3, px(app, 420))

        self.pane = ttk.PanedWindow(self.frame, orient=tk.VERTICAL)
        self.pane.pack(fill=tk.BOTH, expand=True, pady=(px(app, 4), 0))
        self.pic = ttk.Frame(self.pane, style="Card.TFrame")
        self.pane.add(self.pic, weight=3)
        self.hint = ttk.Label(self.pic, style="Hint.TLabel", justify=tk.LEFT,
                              text="Pick what to show and a value: the telescope and sky from the saved nights, or the "
                                   "camera from its checks, bench and dark runs.")
        self.hint.pack(anchor="nw", fill=tk.X)
        from flux_app import follow_wrap
        follow_wrap(self.hint, self.pic, px(app, 10))       # 1.0.1: wraps, never widens the page
        lower = ttk.Frame(self.pane, style="Card.TFrame")
        self.pane.add(lower, weight=2)
        bar = ttk.Frame(lower, style="Card.TFrame")
        bar.pack(fill=tk.X, pady=(px(app, 4), px(app, 2)))
        ttk.Label(bar, text="Runs of this setup", style="Section.TLabel").pack(side=tk.LEFT)
        self.removed_var = tk.BooleanVar(value=False)
        self.removed_box = ttk.Checkbutton(bar, text="Show runs taken off", variable=self.removed_var,
                                           command=self.show_runs, style="Card.TCheckbutton")
        self.removed_box.pack(side=tk.LEFT, padx=px(app, 12))
        self.restore_btn = ttk.Button(bar, text="Put back", command=lambda: self.take_off(False))
        self.restore_btn.pack(side=tk.RIGHT)
        self.remove_btn = ttk.Button(bar, text="Take off the trends…", command=lambda: self.take_off(True))
        self.remove_btn.pack(side=tk.RIGHT, padx=px(app, 6))
        tf = ttk.Frame(lower, style="Card.TFrame")
        tf.pack(fill=tk.BOTH, expand=True)
        cols = ("kind", "when", "status", "source")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", height=6, selectmode="browse")
        for c, w, words in zip(cols, (70, 170, 330, 420), ("Kind", "When", "Status", "What it read")):
            self.tree.heading(c, text=words)
            self.tree.column(c, width=px(app, w), stretch=(c in ("status", "source")))
        self.tree.tag_configure("off", foreground="#9aa7b0")
        vb = ttk.Scrollbar(tf, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vb.set)
        # the selected run in full, wrapped (a list row cannot wrap; 1.0.0: long statuses were cut off)
        self.detail_var = tk.StringVar(value="")
        self.detail = ttk.Label(lower, textvariable=self.detail_var, style="Hint.TLabel", justify=tk.LEFT)
        self.detail.pack(side=tk.BOTTOM, anchor="w", fill=tk.X, pady=(px(app, 4), 0))
        from flux_app import follow_wrap
        follow_wrap(self.detail, lower, px(app, 10))
        vb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._buttons())
        self.tree.bind("<Configure>", lambda _e: self._fit_status())

    # ---- events
    def set_system(self, system):
        """The system the Trends tab now belongs to. An event picked for another one does not come along."""
        was, self.system = self.system, system
        if was is not None and system is not None and was.id != system.id and ": " in self.event_var.get():
            self.event_var.set("")
        self.events_btn.state(["!disabled"] if system is not None else ["disabled"])

    def events(self) -> list:
        import systems
        return systems.events(self.system)

    def _fill_events(self):
        self.event_entry.configure(values=[NO_SPLIT] + [event_words(e) for e in reversed(self.events())])

    def _picked_event(self):
        if self.event_var.get() == NO_SPLIT:
            self.event_var.set("")
        self.event_entry.selection_clear()
        self.typed_dates()

    def edit_events(self):
        if self.system is None:
            return
        old = getattr(self, "events_dialog", None)               # one window, of the system that is open
        if old is not None and old.winfo_exists():
            if old.system.id == self.system.id:
                old.lift()
                old.focus_set()
                return
            old.destroy()
        self.events_dialog = EventsDialog(self.app, self.system, self._events_changed)

    def _events_changed(self):
        """An event was added, changed or removed: the box forgets one that is gone, and the plot shows the list as it is."""
        t = self.event_var.get()
        if ": " in t and t not in [event_words(e) for e in self.events()]:
            self.event_var.set("")
        self.redraw()
        self.app.systems_page.events_changed()

    # ---- what is shown
    def say(self, text: str):
        from flux_app import set_msg
        set_msg(self.msg_var, self.msg, text)

    def setup(self) -> dict | None:
        i = self.setup_box.current()
        return self.setups[i] if 0 <= i < len(self.setups) else None

    def refresh(self):
        self._show()
        self.rejudge_older()

    def redisplay(self):
        """1.3.0 (FLUX-15): the Dates or Temperatures choice changed: the lists, labels and plot again, on the same
        value (its label may have changed: a dark-current temperature now in °F)."""
        idx = self.value_box.current()
        t = self.event_var.get()
        if ": " in t and parse_event(t):                      # the picked event in the new date style
            self.event_var.set(event_words({"date": parse_event(t), "note": t.split(": ", 1)[1]}))
        self._show()
        names = list(self.value_box.cget("values") or ())
        if 0 <= idx < len(names) and self.value_box.current() != idx:
            self.value_box.current(idx)
            self.redraw()
            self.show_runs()

    def rejudge_older(self) -> bool:
        """Runs logged by an older FLUX are judged again by today's rules (history.rejudge), on the busy bar, the
        first time the page opens after an update (and whenever a run with older rules turns up). True when started."""
        if getattr(self, "_rejudging", False):
            self._look_again = True                       # something was saved while the job runs: looked at when it is done
            return False
        self._look_again = False
        try:
            stale = history.stale_runs()
        except Exception:
            stale = []
        try:
            relearn = history.relearn_needed()
        except Exception:
            relearn = []
        if not stale and not relearn:
            return False
        self._rejudging = True
        n = len(stale)

        def work(step):
            # 1.1.0: each system profile learned again by today's rules first, saved as a new revision (Roll back
            # is there), so the older runs are then judged against the zero point Add data now uses
            profiles = history.relearn_profiles(step)
            got = {}
            if n:
                step(f"Judging {n} saved run{'s' if n != 1 else ''} again")
                got = history.rejudge(step)
            got["profiles"] = profiles
            return got

        def done(got, exc):
            self._rejudging = False
            if exc is not None:
                settings.log(f"re-judging saved runs failed: {exc!r}")
                return
            if any(p.get("again") for p in got.get("profiles") or []):
                self._look_again = True
            settings.log(f"older runs judged again by the {history.RULES_VERSION} rules: {got}")
            try:
                if not self.frame.winfo_exists():
                    return
            except tk.TclError:
                return
            self._show()
            try:                                     # the Systems page shows the new revision (1.1.0)
                if any(not p.get("lost") for p in got.get("profiles") or []):
                    self.app.systems_page.refresh()
            except Exception:
                pass
            bits = []
            if got.get("onsky"):
                bits.append(f"{got['onsky']} night{'s' if got['onsky'] != 1 else ''}")
            if got.get("check") or got.get("darks"):
                m = got.get("check", 0) + got.get("darks", 0)
                bits.append(f"{m} camera run{'s' if m != 1 else ''}")
            prof = [p for p in got.get("profiles") or [] if p.get("nights")]
            text = ""
            if bits:
                text = (f"✔ {' and '.join(bits)} judged again by today's rules and camera gain (the old values are "
                        "kept in each run).")
            if prof:
                text += (" " if text else "") + (
                    "✔ System profile " + ", ".join(f"{p['profile']} (revision {p['revision']})" for p in prof)
                    + " learned again from its nights by today's rules and camera gain; Roll back on the Systems page puts the "
                    "revision before back.")
            gone = [p for p in got.get("profiles") or [] if p.get("lost")]
            if gone:
                text += (" " if text else "") + (
                    "⚠ Not learned again: " + ", ".join(p["profile"] for p in gone) + ". The logs of some of its nights are "
                    "missing from the onsky folder; its numbers stay as they are. Put the logs back and it is done then.")
            if text:
                if got.get("kept"):
                    text += (f" ⚠ {got['kept']} night{'s' if got['kept'] != 1 else ''} kept as judged then: "
                             "the on-sky log is gone.")
                if not self.msg_var.get():
                    self.say(text)
                self.app.set_status(text)
            if self._look_again:
                self.rejudge_older()
        self.app.jobs.run(work, done, "Judging saved runs again")
        return True

    def _show(self):
        old = self.setup()
        self.setups = history.setups() if self.only is None else list(self.only)
        self.setup_box.configure(values=[s["words"] for s in self.setups])
        idx = 0
        if old:
            for i, s in enumerate(self.setups):
                if s["kind"] == old["kind"] and s["id"] == old["id"]:
                    idx = i
                    break
        if self.setups:
            self.setup_box.current(idx)
        else:
            self.setup_var.set("")
        self.pick_setup(keep_value=True)

    def pick_setup(self, keep_value: bool = False):
        st = self.setup()
        old = self.value_var.get() if keep_value else ""
        at = self.value_box.current()
        was = self.series[at][0] if keep_value and 0 <= at < len(self.series) else ""      # the same value, another filter
        self.series = history.available(st["kind"], st["id"], st.get("only")) if st else []
        names = [f"{w}   ({n} point{'s' if n != 1 else ''})" for _k, _c, w, n in self.series]
        self.value_box.configure(values=names)
        pick = next((i for i, x in enumerate(self.series) if x[0] == was), 0)
        for i, n in enumerate(names):
            if old and n.split("   (")[0] == old.split("   (")[0]:
                pick = i
                break
        if names:
            self.value_box.current(pick)
        else:
            self.value_var.set("")
        self.redraw()
        self.show_runs()

    def pick_range(self):
        r = self.range_var.get()
        self._range_set = None
        today = datetime.now()
        if r == "All dates":
            self.from_var.set("")
            self.to_var.set("")
        elif r != "These dates":
            days = {"Last 30 days": 30, "Last 90 days": 90, "Last year": 365}[r]
            self.from_var.set(display.day(today - timedelta(days=days)))      # 1.3.0: the Dates choice
            self.to_var.set("")
        self._range_set = (self.from_var.get(), self.to_var.get())
        self.redraw()

    def typed_dates(self, force: bool = False):
        """Return or leaving a date box: redraw only when something changed (leaving a box with a bad date in it
        would otherwise warn again at every click)."""
        try:
            if not self.frame.winfo_exists():
                return
        except tk.TclError:
            return
        now = (self.from_var.get().strip(), self.to_var.get().strip(), self.event_var.get().strip())
        if now == self._dates_seen and not force:
            return
        if (now[0], now[1]) != getattr(self, "_range_set", None) and (now[0] or now[1]):
            self.range_var.set("These dates")
        elif not (now[0] or now[1]):
            self.range_var.set("All dates")
        self.redraw()

    def dates(self):
        """(from, to, event) as YYYY-MM-DD ('' when empty), or None after saying which one is not a date."""
        self._dates_seen = (self.from_var.get().strip(), self.to_var.get().strip(), self.event_var.get().strip())
        out = []
        for var, words in ((self.from_var, "From"), (self.to_var, "To"), (self.event_var, "Before / after")):
            d = parse_event(var.get()) if var is self.event_var else parse_date(var.get())
            if d is None:
                self.say(f"⚠ {words}: “{var.get().strip()}” is not a date (type it as "
                         f"{display.ISO_EXAMPLE} or 30 Oct 2026).")
                return None
            out.append(d)
        return tuple(out)

    def chosen(self):
        i = self.value_box.current()
        return self.series[i] if 0 <= i < len(self.series) else None

    def redraw(self):
        st = self.setup()
        ser = self.chosen()
        dts = self.dates()
        if dts is None:
            return
        self.say("")
        d_from, d_to, event = dts
        if not st:
            self.points = []
            self.say("Nothing in the history yet: saved nights, bench and dark runs and Check image record here.")
            return
        if not ser:
            self.points = []
            self._figure()
            import trend_plots
            trend_plots.draw_trend(self.fig, [], "No values yet", "")
            self.canvas.draw_idle()
            return
        key, channel, words, _n = ser
        pts = history.series_points(st["kind"], st["id"], key, channel, d_from, d_to,
                                    only=st.get("only"))
        self.points, unit, unit_note = history.unify_units(pts)
        notes = [unit_note] if unit_note else []
        old = sorted({p["judged_by"] for p in self.points if p.get("judged_by")})
        if old:
            n = sum(1 for p in self.points if p.get("judged_by"))
            notes.append(f"⚠ {n} point{'s' if n != 1 else ''} (ringed) judged by FLUX {', '.join(old)}: "
                         f"{'their' if n != 1 else 'its'} on-sky log is gone, so today's rules cannot read "
                         f"{'them' if n != 1 else 'it'} again.")
        n = sum(1 for p in self.points if p.get("left_behind"))
        if n:
            notes.append(f"⚠ {n} point{'s stand' if n != 1 else ' stands'} on an earlier camera gain or limit (ringed): "
                         f"{'their' if n != 1 else 'its'} on-sky log is gone or damaged, so FLUX cannot judge "
                         f"{'them' if n != 1 else 'it'} again.")
        joined = [p for p in self.points if p.get("joined")]
        if joined:
            notes.append(f"{len(joined)} night{'s' if len(joined) != 1 else ''} with no focal length in the headers "
                         "joined to this setup (the only one for this camera).")
        now = now_record(st, key, channel)
        spec = spec_value(st, key)
        self._figure()
        import trend_plots
        trend_plots.draw_trend(self.fig, self.points, words, unit, now=now, spec=spec, event=event or None,
                               events=self.events(), date_from=d_from, date_to=d_to)
        for ax in self.fig.axes:                              # the title names the value; the long label was cut off
            ax.set_ylabel(history.unit_words(unit))
        self.canvas.draw_idle()
        uw = history.unit_words(unit)
        if event:
            ba = trend_plots.before_after(self.points, event)
            if ba:
                e = ba["change_err"]
                tp = trend_plots
                notes.insert(0, f"Before {display.day(event)}: {tp.num(ba['before']['mean'])} ({ba['before']['n']}); from it on: "
                             f"{tp.num(ba['after']['mean'])} ({ba['after']['n']}); change "
                             f"{tp.num(ba['change'], True)}" + (f" ± {tp.num(e)}" if e == e else "")
                             + (f" {uw}" if uw else "") + ".")
                if key == "bands.zero_point" and channel == "CV":
                    old_f, new_f = (trend_plots.fields(self.points, event, side) for side in (False, True))
                    if old_f and new_f and old_f != new_f:
                        notes.insert(1, "⚠ Not the same fields before and after: in Clear, star colors alone can move the "
                                        "zero point by about 0.1 mag.")
            else:
                notes.insert(0, f"⚠ No point on one side of {display.day(event)} in these dates, so there is no before / after "
                                "yet.")
        if notes:
            self.say("  ".join(notes))

    def _figure(self):
        if self.canvas is None:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            self.hint.pack_forget()
            self.fig = Figure(figsize=(8, 4), dpi=100)
            self.canvas = FigureCanvasTkAgg(self.fig, master=self.pic)
            w = self.canvas.get_tk_widget()
            w.configure(width=px(self.app, 300), height=px(self.app, 200))
            w.pack(fill=tk.BOTH, expand=True)

    def show_runs(self):
        tr = self.tree
        tr.delete(*tr.get_children())
        self.run_rows = {}
        st = self.setup()
        if not st:
            self._buttons()
            return
        rows = [r for r in runs_for(st, removed=self.removed_var.get())
                if st.get("only") is None or r["kind"] != "onsky" or r["run_key"] in st["only"]]
        for r in rows:
            off = bool(r.get("removed"))
            status = ("(taken off)  " if off else "") + display.text(history.status_text(r))
            if r["kind"] == "onsky" and history.judged_by(r):
                status += f"  (judged by FLUX {history.judged_by(r)})"
            if r["kind"] == "onsky" and history.left_behind(r):
                status += "  (on an earlier camera gain or limit)"
            src = read_words(r, rows)
            if r.get("joined"):
                src = f"{src}  ({r['joined']})"
            started = str(r["started"])[:16].replace("T", " ")
            iid = tr.insert("", "end", values=(KIND_WORDS.get(r["kind"], r["kind"]),
                                               (display.day(started[:10]) + started[10:]) if len(started) >= 10
                                               else started, status, display.text(src)),
                            tags=("off",) if off else ())
            self.run_rows[iid] = r
        self._fit_status()
        self._buttons()

    def _fit_status(self):
        """The Status column as wide as its longest entry, up to 60 % of the list (What it read gives way)."""
        from tkinter import font as tkfont
        try:
            f = tkfont.nametofont("TkDefaultFont")
            longest = max((f.measure(str(self.tree.set(i, "status"))) for i in self.tree.get_children()), default=0)
            total = self.tree.winfo_width()
            if total <= 1:
                return
            fixed = int(self.tree.column("kind", "width")) + int(self.tree.column("when", "width"))
            want = longest + px(self.app, 24)
            status_w = max(px(self.app, 200), min(want, int(0.6 * total)))
            self.tree.column("status", width=status_w)
            self.tree.column("source", width=max(px(self.app, 150), total - fixed - status_w - 4))
        except (tk.TclError, ValueError):
            pass

    def _buttons(self):
        sel = self.tree.selection()
        r = self.run_rows.get(sel[0]) if sel else None
        if r is not None and sel:
            vals = self.tree.item(sel[0], "values")
            self.detail_var.set(f"{vals[1]}  {vals[0]}:  {vals[2]}\nRead: {vals[3]}" if len(vals) >= 4 else "")
        else:
            self.detail_var.set("Pick a run to see its status and what it read in full." if self.run_rows else "")
        night = bool(r) and r["kind"] == "onsky"          # a night counts in the profile: the Nights tab takes it out
        self.remove_btn.state(["!disabled"] if r and not night and not r.get("removed") else ["disabled"])
        # a night taken off the trends by an older FLUX can come back here; one taken out comes back on the Nights tab
        self.restore_btn.state(["!disabled"] if r and r.get("removed") and not r.get("out") else ["disabled"])
        if night and not (r.get("removed") and not r.get("out")):
            self.detail_var.set(self.detail_var.get() + "\nThe Nights tab takes a night out of the profile, or puts it "
                                "back.")

    def take_off(self, remove: bool):
        sel = self.tree.selection()
        r = self.run_rows.get(sel[0]) if sel else None
        if not r:
            return
        if remove and not self.app.testing and not messagebox.askyesno(
                settings.APP_NAME, f"Take this {KIND_WORDS.get(r['kind'], r['kind'])} off the trends?\n\n"
                f"{r.get('source') or ''}\n\nIts values leave the trend plots and the system report. Nothing is "
                "deleted: tick “Show runs taken off” to put it back. No saved number changes.", parent=self.app):
            return
        if not history.set_removed(r["run_key"], remove):
            self.say("✖ The run history could not be written (is another FLUX open?).")
            return
        settings.log(f"run {r['run_key']} {'taken off' if remove else 'put back'}")
        before = self.value_var.get().split("   (")[0]
        self.pick_setup(keep_value=True)
        after = self.value_var.get().split("   (")[0]
        text = "✔ Taken off the trends." if remove else "✔ Put back."
        if before and after != before:
            text += f" {before} has no point left, so {after or 'nothing'} is shown."
        self.say(text)

    # ---- saving
    def _export_name(self, ext: str) -> str:
        st, ser = self.setup(), self.chosen()
        return safe_name(f"{(st.get('title') or st['words']) if st else 'FLUX'} - {ser[2] if ser else 'history'} - "
                         f"{datetime.now():%d %b %Y}") + ext

    def export_png(self):
        if not self.points or self.fig is None:
            self.say("⚠ Nothing plotted to save.")
            return
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".png", initialdir=downloads_dir(),
                                            initialfile=self._export_name(".png"), filetypes=[("PNG picture", "*.png")])
        if path:
            self.save_png(path)

    def save_png(self, path: str) -> bool:
        import trend_plots
        old = self.fig.get_size_inches().copy()
        mark = None
        try:
            self.fig.set_size_inches(10, 5.4, forward=False)
            st = self.setup()
            mark = trend_plots.stamp(self.fig, settings.APP_VERSION, (st.get("title") or st["words"]) if st else "")
            self.fig.savefig(path, dpi=130, facecolor="#ffffff")
        except OSError as exc:
            self.say(f"✖ Not saved ({exc.strerror or exc}).")
            return False
        finally:
            if mark is not None:
                mark.remove()
            self.fig.set_size_inches(old, forward=False)
            self.canvas.draw_idle()
        self.say(f"✔ Saved {os.path.basename(path)}.")
        return True

    def export_csv(self):
        if not self.points:
            self.say("⚠ Nothing plotted to save.")
            return
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".csv", initialdir=downloads_dir(),
                                            initialfile=self._export_name(".csv"), filetypes=[("CSV", "*.csv")])
        if path:
            self.save_csv(path)

    def save_csv(self, path: str) -> bool:
        st = self.setup()
        try:
            history.write_csv(path, self.points, (st.get("title") or st["words"]) if st else "", settings.APP_VERSION)
        except OSError as exc:
            self.say(f"✖ Not saved ({exc.strerror or exc}: is the file open in Excel?).")
            return False
        self.say(f"✔ Saved {os.path.basename(path)} ({len(self.points)} rows).")
        return True


# ---- the events window -------------------------------------------------------------------------------------------------

NOTE_IDEAS = ("Collimation", "Mirror cleaning", "Back plate or focuser work", "Camera or filter change", "Shroud on", "Shroud off")


class EventsDialog(tk.Toplevel):
    """What was done to one system, and when: add, change, remove. Every trend plot of the system and its report mark them."""

    def __init__(self, app, system, changed=None):
        super().__init__(app)
        self.app, self.system, self.changed = app, system, changed
        self.title(f"{settings.APP_NAME}: Events")
        self.configure(bg=style.CARD)
        self.transient(app)
        body = ttk.Frame(self, style="Card.TFrame", padding=(px(app, 16), px(app, 12)))
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text=f"Events of {system.name}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text="Work that may have changed the telescope or the camera. Each event is marked on this system's trend "
                             "plots and in its report. No saved number changes.", style="Hint.TLabel",
                  wraplength=px(app, 560), justify=tk.LEFT).pack(anchor="w", pady=(0, px(app, 8)))
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 10), 0))
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(body, textvariable=self.msg_var, style="Card.TLabel", wraplength=px(app, 560), justify=tk.LEFT)
        self.msg.pack(side=tk.BOTTOM, anchor="w", fill=tk.X, pady=(px(app, 6), 0))
        line = ttk.Frame(body, style="Card.TFrame")
        line.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 8), 0))
        ttk.Label(line, text="Date", style="Card.TLabel").pack(side=tk.LEFT)
        self.date_var, self.note_var = tk.StringVar(), tk.StringVar()
        self.date_entry = ttk.Entry(line, textvariable=self.date_var, width=14)
        self.date_entry.pack(side=tk.LEFT, padx=(px(app, 6), px(app, 12)))
        ttk.Label(line, text="What was done", style="Card.TLabel").pack(side=tk.LEFT)
        self.note_box = ttk.Combobox(line, textvariable=self.note_var, width=44, values=NOTE_IDEAS)
        self.note_box.pack(side=tk.LEFT, padx=(px(app, 6), 0), fill=tk.X, expand=True)
        tf = ttk.Frame(body, style="Card.TFrame")
        tf.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(tf, columns=("date", "note"), show="headings", height=8, selectmode="browse")
        for c, w, t in (("date", 120, "Date"), ("note", 440, "What was done")):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=px(app, w), stretch=c == "note", anchor="w")
        bar = ttk.Scrollbar(tf, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._picked())
        self.add_btn = style.green_button(btns, "Add", self.add)
        self.add_btn.pack(side=tk.LEFT)
        self.change_btn = ttk.Button(btns, text="Save the change", command=self.change)
        self.change_btn.pack(side=tk.LEFT, padx=px(app, 8))
        self.remove_btn = ttk.Button(btns, text="Remove", command=self.remove)
        self.remove_btn.pack(side=tk.LEFT)
        ttk.Button(btns, text="Close", command=self.destroy).pack(side=tk.RIGHT)
        self.note_box.bind("<Return>", lambda _e: self.change() if self.picked() else self.add())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.fill()
        self.date_entry.focus_set()

    def say(self, text):
        from flux_app import set_msg
        set_msg(self.msg_var, self.msg, text)

    def fill(self, pick: dict | None = None):
        import systems
        self.rows = {}
        self.tree.delete(*self.tree.get_children())
        for e in reversed(systems.events(self.system)):
            iid = self.tree.insert("", "end", values=(display.day(e["date"]), e["note"]))
            self.rows[iid] = e
            if e == pick:
                self.tree.selection_set(iid)
                self.tree.see(iid)
        self._picked()

    def picked(self) -> dict | None:
        sel = self.tree.selection()
        return self.rows.get(sel[0]) if sel else None

    def _picked(self):
        e = self.picked()
        for b in (self.change_btn, self.remove_btn):
            b.state(["!disabled"] if e else ["disabled"])
        if e:
            self.date_var.set(display.day(e["date"]))
            self.note_var.set(e["note"])

    def _do(self, act, done: str) -> bool:
        import systems
        try:
            got = act()
        except (systems.EventError, systems.RegistryError, OSError) as exc:
            self.say(f"✖ Not kept: {exc}.")
            return False
        self.fill(got)
        self.say(done)
        if self.changed:
            self.changed()
        return True

    def _typed(self) -> str | None:
        d = parse_date(self.date_var.get())
        if not d:
            self.say(f"⚠ Type the date as {display.ISO_EXAMPLE} or 30 Oct 2026.")
            return None
        return d

    def add(self):
        import systems
        d = self._typed()
        if d and self._do(lambda: systems.set_event(self.system, d, self.note_var.get()), "✔ Added."):
            self.tree.selection_set(())
            self.date_var.set("")
            self.note_var.set("")

    def change(self):
        import systems
        e, d = self.picked(), self._typed()
        if e and d:
            self._do(lambda: systems.set_event(self.system, d, self.note_var.get(), was=e), "✔ Changed.")

    def remove(self):
        import systems
        e = self.picked()
        if e and self._do(lambda: systems.remove_event(self.system, e), f"✔ Removed: {event_words(e)}. Add puts it back."):
            self.tree.selection_set(())


# ---- the system report window ----------------------------------------------------------------------------------------

class ReportDialog(tk.Toplevel):
    """Pick a system, check the optics the photon budget needs, an optional event date, shared or full; Make report."""

    def __init__(self, app, system_path: str | None = None, event: str = ""):
        import report
        super().__init__(app)
        self.app = app
        self.title(f"{settings.APP_NAME}: System report")
        self.configure(bg=style.CARD)
        self.transient(app)
        body = ttk.Frame(self, style="Card.TFrame", padding=(px(app, 16), px(app, 12)))
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text="System report", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        intro = ttk.Label(body, style="Hint.TLabel", justify=tk.LEFT, wraplength=px(app, 560),
                          text="A PDF of one telescope + camera: the setup, every number with where it came from, the "
                               "nights behind them, the throughput against a photon budget, how it changed over "
                               "time, and the methods and caveats. Made from the saved profiles and the run history.")
        intro.grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, px(app, 10)))
        ttk.Label(body, text="System", style="Card.TLabel").grid(row=2, column=0, sticky="w")
        self.paths = sp.list_profiles("systems")
        self.names = []
        for p in self.paths:
            try:
                doc = sp.load(p)
                tel = doc.get("telescope") or {}
                self.names.append(f"{tel.get('name') or os.path.basename(p)[:-5]} + "
                                  f"{str(doc.get('camera_profile') or '').split('__')[0]}")
            except sp.ProfileError:
                self.names.append(os.path.basename(p)[:-5] + " (cannot be read)")
        self.sys_var = tk.StringVar()
        self.sys_box = ttk.Combobox(body, textvariable=self.sys_var, state="readonly", values=self.names, width=52)
        self.sys_box.grid(row=2, column=1, columnspan=2, sticky="w", pady=px(app, 2))
        self.sys_box.bind("<<ComboboxSelected>>", lambda _e: self._picked_system())
        ttk.Label(body, text="For the photon budget (blank = assumed, shown in the report):",
                  style="Section.TLabel").grid(row=3, column=0, columnspan=3, sticky="w", pady=(px(app, 10), 2))
        self.opt_vars: dict[str, tk.StringVar] = {}
        self.opt_hints: dict[str, tk.StringVar] = {}
        for i, (key, words, _default, _why) in enumerate(report.OPTICS):
            ttk.Label(body, text=words, style="Card.TLabel").grid(row=4 + i, column=0, sticky="w")
            v = tk.StringVar()
            ttk.Entry(body, textvariable=v, width=10).grid(row=4 + i, column=1, sticky="w", padx=px(app, 6))
            h = tk.StringVar()
            ttk.Label(body, textvariable=h, style="Hint.TLabel").grid(row=4 + i, column=2, sticky="w")
            self.opt_vars[key], self.opt_hints[key] = v, h
        r = 4 + len(report.OPTICS)
        ttk.Label(body, text="Before / after (optional)", style="Card.TLabel").grid(row=r, column=0, sticky="w",
                                                                                pady=(px(app, 10), 0))
        self.event_var = tk.StringVar(value=event)
        self.event_box = ttk.Combobox(body, textvariable=self.event_var, width=42, postcommand=self._fill_events)
        self.event_box.grid(row=r, column=1, columnspan=2, sticky="w", padx=px(app, 6), pady=(px(app, 10), 0))
        self.event_box.bind("<<ComboboxSelected>>", lambda _e: self.event_var.set(
            "" if self.event_var.get() == NO_SPLIT else self.event_var.get()))
        self.share_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="Shared copy: leave out the site (latitude, longitude, elevation) and the file "
                                   "locations on this computer", variable=self.share_var).grid(
            row=r + 1, column=0, columnspan=3, sticky="w", pady=(px(app, 10), 0))
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(body, textvariable=self.msg_var, style="Card.TLabel", wraplength=px(app, 560),
                             justify=tk.LEFT)
        self.msg.grid(row=r + 2, column=0, columnspan=3, sticky="w", pady=(px(app, 8), 0))
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.grid(row=r + 3, column=0, columnspan=3, sticky="ew", pady=(px(app, 10), 0))
        self.make_btn = style.green_button(btns, "Make report…", self.make)
        self.make_btn.pack(side=tk.LEFT)
        ttk.Button(btns, text="Close", command=self.destroy).pack(side=tk.RIGHT)
        if not self.paths:
            self.say("⚠ No system is saved yet: Add data saves its first nights.")
            self.make_btn.state(["disabled"])
        else:
            i = self.paths.index(system_path) if system_path in self.paths else 0
            self.sys_box.current(i)
            self.load_optics()
        self.bind("<Escape>", lambda _e: self.destroy())

    def say(self, text):
        from flux_app import set_msg
        set_msg(self.msg_var, self.msg, text)

    def _picked_system(self):
        if ": " in self.event_var.get():                     # an event of the system shown before
            self.event_var.set("")
        self.load_optics()

    def _fill_events(self):
        import systems
        path, rows = self.path(), []
        try:
            doc = sp.load(path) if path else {}
            rows = systems.events_for(doc.get("camera_profile"), (doc.get("telescope") or {}).get("focal_mm"))
        except sp.ProfileError:
            pass
        self.event_box.configure(values=[NO_SPLIT] + [event_words(e) for e in reversed(rows)])

    def path(self) -> str | None:
        i = self.sys_box.current()
        return self.paths[i] if 0 <= i < len(self.paths) else None

    def load_optics(self):
        import report
        path = self.path()
        try:
            doc = sp.load(path) if path else {}
        except sp.ProfileError as exc:
            self.say(f"✖ That profile cannot be read: {exc}.")
            return
        cam = sp.find_camera_profile(doc.get("camera_profile") or "") if doc else None
        tel = doc.get("telescope") or {}
        assumed = report.optics_values({"telescope": {}}, cam)
        for key, _words, _d, _w in report.OPTICS:
            v = sp._finite(tel.get(key))
            self.opt_vars[key].set("" if v is None else f"{v:g}")
            a = assumed[key]
            self.opt_hints[key].set(f"blank = {a['value']:g} ({a['how']}" + (f": {a['why']}" if a.get("why") else "")
                                    + ")")
        self.say("")

    def optics(self) -> dict | None:
        """The typed optics ({key: float}); None after saying what is wrong."""
        limits = {"central_obstruction_fraction": (0.0, 0.9), "mirrors": (0, 8)}
        out = {}
        import report
        for key, words, _d, _w in report.OPTICS:
            t = self.opt_vars[key].get().strip().replace(",", ".")
            if not t:
                out[key] = None
                continue
            try:
                v = float(t.rstrip("%")) / (100.0 if t.endswith("%") else 1.0)
            except ValueError:
                self.say(f"✖ {words}: “{t}” is not a number.")
                return None
            lo, hi = limits.get(key, (0.0, 1.0))
            if not lo <= v <= hi:
                self.say(f"✖ {words}: {v:g} is outside {lo:g} to {hi:g}" +
                         (" (a fraction: 96 % is 0.96)." if hi == 1.0 else "."))
                return None
            out[key] = int(round(v)) if key == "mirrors" else v
        return out

    def save_optics(self, path: str, optics: dict) -> bool:
        """Keep the typed optics in the system profile (a new revision only when something changed)."""
        try:
            doc = sp.load(path)
        except sp.ProfileError as exc:
            self.say(f"✖ That profile cannot be read: {exc}.")
            return False
        tel = dict(doc.get("telescope") or {})
        changed = False
        for k, v in optics.items():
            if tel.get(k) != v and not (v is None and k not in tel):
                tel[k] = v
                changed = True
        if not changed:
            return True
        doc["telescope"] = tel
        try:
            sp.save_profile(doc, settings.WRITTEN_BY)
        except (sp.ProfileError, OSError) as exc:
            self.say(f"✖ The optics were not saved to the profile ({exc}).")
            return False
        settings.log(f"report optics saved to {path}: {optics}")
        return True

    def make(self, out_path: str | None = None):
        import report
        path = self.path()
        if not path:
            return
        optics = self.optics()
        if optics is None:
            return
        event = parse_event(self.event_var.get())
        if event is None:
            self.say(f"✖ Before / after: “{self.event_var.get().strip()}” is not a date ("
                     f"{display.ISO_EXAMPLE} or 30 Oct 2026).")
            return
        share = self.share_var.get()
        try:
            info = report.gather(path, prefs=self.app.prefs, event=event, optics_override=optics)
        except report.ReportError as exc:
            self.say(f"✖ {exc}")
            return
        if out_path is None:
            out_path = filedialog.asksaveasfilename(parent=self, defaultextension=".pdf", initialdir=downloads_dir(),
                                                    initialfile=report.default_name(info, share),
                                                    filetypes=[("PDF", "*.pdf")])
            if not out_path:
                return                                  # nothing saved, the profile untouched
        if not self.save_optics(path, optics):
            return
        try:
            info = report.gather(path, prefs=self.app.prefs, event=event)
        except report.ReportError as exc:
            self.say(f"✖ {exc}")
            return
        report.prepare_fonts()                          # here, on the window's thread, before the worker draws
        self.last_path = out_path
        self.make_btn.state(["disabled"])
        self.say("Making the report…")

        def work(step):
            step("Laying out the pages")
            return report.write_pdf(info, out_path, share=share, version=settings.APP_VERSION)

        def done(n, exc):
            try:
                self.make_btn.state(["!disabled"])
            except tk.TclError:
                pass
            if exc is not None:
                text = (f"✖ Not saved: {exc.strerror or exc} (is the PDF open in a viewer?)" if isinstance(exc, OSError)
                        else f"✖ The report could not be made ({exc}). Details are in {settings.log_path()}.")
                self._say_safe(text)
                return
            settings.log(f"system report {out_path} ({n} pages, {'shared' if share else 'full'})")
            self._say_safe(f"✔ Saved {os.path.basename(out_path)} ({n} pages).")
            self.app.set_status(f"✔ System report saved: {out_path}")
            if not self.app.testing:
                from flux_app import open_folder
                open_folder(out_path)
        self.app.jobs.run(work, done, "Making the system report")

    def _say_safe(self, text):
        try:
            self.say(text)
        except tk.TclError:                  # the window was closed while the report was being made
            pass
