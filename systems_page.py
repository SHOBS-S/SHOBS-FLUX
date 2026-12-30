"""The Systems page (1.4.0, John's layout of 24 Dec 2026): what is saved, and only that.

The list: one line per telescope + camera, its number of saved nights and the last of them. Nothing here is about waiting
nights: adding is done on Add data. Open shows one system: the pulldowns (System, Gain, Offset, Binning, Filter) list saved
data only and are grayed when there is nothing to choose, and five tabs show the setting picked: Overview, Nights, Camera
bench, Trends, All values."""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import display
import history
import instrument
import learn
import onsky
import settings
import shobs_profile as sp
import style
import systems
from add_page import number, plural
from row_list import RowList
from style import px

TABS = ("Overview", "Nights", "Camera bench", "Trends", "All values")
PICKS = ("System", "Gain", "Offset", "Binning", "Filter")
NOT_GIVEN = "not given"
SKY_ROWS = (("zero_point", "Zero point", "mag", 3), ("extinction_k", "Extinction", "mag/airmass", 3),
            ("fwhm_in_focus", "Seeing, in focus", "″", 2), ("fwhm_defocus", "Seeing, defocused", "″", 2),
            ("fwhm_imaging", "Seeing, imaging focus", "″", 2), ("sky_brightness", "Sky", "mag/″²", 2),
            ("scintillation_cy", "Scintillation (C_Y)", "", 2))
CAMERA_ROWS = (("linear_limit_adu", "Linear limit", "ADU", 0), ("gain_e_per_adu", "Gain", "e⁻/ADU", 4),
               ("read_noise_e", "Read noise", "e⁻", 2), ("full_well_e", "Full well", "e⁻", 0),
               ("saturation_adu", "Saturation", "ADU", 0), ("dark_current_e_per_px_s", "Dark current", "e⁻/px/s", None))
SOURCE = {"measured": "measured", "user": "typed", "header": "header", "spec": "spec", "estimate": "estimate",
          "derived": "worked out"}


def shown(rec, unit: str, nd) -> str:
    v = sp._finite(sp.value_of(rec))
    if v is None:
        return "—"
    return (f"{v:.2g}" if nd is None else f"{v:,.{nd}f}") + (f" {unit}" if unit else "")


FROM = {"user": "Typed", "header": "Header", "spec": "Data sheet", "estimate": "Estimate", "derived": "Worked out"}


def camera_from(key: str, rec) -> str:
    """Where a camera number came from: 'Flats, 9 Nov 2026', 'Header', 'Data sheet'."""
    src = (rec or {}).get("source")
    words = ("Darks" if key.startswith("dark") else "Flats") if src == "measured" else FROM.get(src, "Not known")
    return words + (f", {display.day(rec['date'])}" if (rec or {}).get("date") and src in ("measured", "user") else "")


def night_words(row: dict, aside: dict | None = None) -> str:
    """What FLUX made of a saved night, in a few plain words (Look at this night has the whole of it). aside: the nights
    whose zero point the last save set aside, {"night star" or night: why}."""
    s = history._summary(row)
    why = (aside or {}).get(f"{s.get('night')} {s.get('target')}") or (aside or {}).get(s.get("night")) or ""
    if why.startswith("disagrees"):
        return "Zero point set aside: it disagrees with the other nights"
    t = display.text(history.status_text(row)).strip()
    low = t.lower().lstrip("✔⚠✖ ")
    clear = s.get("photometric")
    if low in ("", "ok", "used"):
        return "Used"
    if low.startswith("not photometric"):
        return ("Thin cloud" if "thin cloud" in low else "Cloudy") + ", zero point not used"
    if low.startswith("marginal"):
        return "Zero point drifted, kept in reserve"
    if low.startswith("zero point scale"):
        return ("Used. " if clear else "Zero point not used. ") + "Zero point may be too faint"
    m = re.match(r"looks like dew from (\S+ ut)", low)
    if m:
        return f"Dew from {m.group(1).upper()}" + ("" if clear else ", zero point not used")
    return t


def nights_from(rec) -> str:
    if (rec or {}).get("source") != "measured":
        return FROM.get((rec or {}).get("source"), "")
    return plural(int(rec["n"]), "night") if rec.get("n") else ""


def best_filter(st) -> str:
    """The filter whose zero point rests on the most nights."""
    bands = (st.system_doc or {}).get("bands") or {}
    return max(st.filters, key=lambda b: ((bands[b].get("zero_point") or {}).get("n") or 0), default="")


def _key_time(run_key) -> str:
    """When a run was made, from its key ("onsky-20261027-101530-3f2a"), as text that sorts by time; '' = not known."""
    m = re.search(r"-(\d{8}-\d{6})-", str(run_key or ""))
    return m.group(1) if m else ""


class SystemsPage:
    title = "Systems"

    def __init__(self, app, parent):
        self.app = app
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.pick = {}                                # what is open: {"id", "key", "filter"}
        self.buttons: dict = {}                       # system id → its Open button
        self.list_frame = ttk.Frame(self.frame, style="Card.TFrame")
        self.view = ttk.Frame(self.frame, style="Card.TFrame")
        for f in (self.list_frame, self.view):
            f.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._build_list()
        self._build_view()
        self.list_frame.tkraise()
        self.opened = False

    @property
    def systems(self) -> list:
        return [s for s in self.app.add_page.systems if s.saved]

    # ---- the list
    def _build_list(self):
        app, f = self.app, self.list_frame
        self.list_msg = tk.StringVar()
        self.list_msg_label = ttk.Label(f, textvariable=self.list_msg, style="Card.TLabel", justify=tk.LEFT)
        self.list_msg_label.pack(anchor="w", fill=tk.X)
        f.bind("<Configure>", lambda e: self.list_msg_label.configure(wraplength=max(200, e.width - px(app, 10))), add="+")
        self.list = RowList(app, f)
        self.list.pack(fill=tk.BOTH, expand=True, pady=(px(app, 6), 0))

    def fill_list(self):
        app, li, body = self.app, self.list, self.list.body
        s = lambda n: px(app, n)
        add = app.add_page
        from flux_app import set_msg
        names = systems.registry_trouble()
        set_msg(self.list_msg, self.list_msg_label, add.error or (f"⚠ {names[:1].upper()}{names[1:]}." if names else ""))
        li.clear()
        self.buttons = {}
        if not self.systems:
            if not add.error:
                li.label(body, "Looking at your systems…" if add._loading else
                         "Nothing is saved yet. Your first system shows up here when you add its nights on Add data.",
                         0.9).grid(row=0, column=0, sticky="w", pady=s(16))
            li.done()
            return
        body.columnconfigure(0, weight=1)
        li.head(0, ["System", "Saved nights", "Last night", ""])
        for i, x in enumerate(self.systems):
            n, last = x.nights()
            row = 1 + 2 * i
            li.label(body, x.name, 0.5, style="Section.TLabel").grid(row=row, column=0, sticky="w", padx=s(12), pady=s(12))
            for c, t in enumerate((str(n) if n else "None yet", display.day(last) if last else ""), 1):
                li.label(body, t).grid(row=row, column=c, sticky="w", padx=(s(12), s(40)))
            b = ttk.Button(body, text="Open", command=lambda x=x: self.open(x))
            b.grid(row=row, column=3, sticky="e", padx=s(16))
            self.buttons[x.id] = b
            li.rule(row + 1, 4)
        li.done()

    # ---- one system
    def _build_view(self):
        app, f = self.app, self.view
        top = ttk.Frame(f, style="Card.TFrame")
        top.pack(fill=tk.X)
        self.back_btn = ttk.Button(top, text="‹ All systems", command=self.show_list)
        self.back_btn.pack(side=tk.LEFT)
        self.report_btn = ttk.Button(top, text="System report…", command=self.report)
        self.report_btn.pack(side=tk.RIGHT)
        picks = ttk.LabelFrame(f, text="What to look at", style="Group.TLabelframe", padding=px(app, 8))
        picks.pack(fill=tk.X, pady=(px(app, 8), 0))
        self.vars, self.boxes, self.choices = {}, {}, {}
        for i, (key, w) in enumerate(zip(PICKS, (38, 10, 10, 8, 20))):
            cell = ttk.Frame(picks, style="Card.TFrame")
            cell.pack(side=tk.LEFT, padx=(0, px(app, 14)))
            ttk.Label(cell, text=key, style="Card.TLabel").pack(anchor="w")
            v = tk.StringVar()
            box = ttk.Combobox(cell, textvariable=v, state="disabled", width=w)
            box.pack(anchor="w")
            box.bind("<<ComboboxSelected>>", lambda _e, k=key: self.picked(k))
            self.vars[key], self.boxes[key] = v, box
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(f, textvariable=self.msg_var, style="Card.TLabel", justify=tk.LEFT)
        self.msg.pack(anchor="w", fill=tk.X, pady=(px(app, 4), 0))
        acts = ttk.Frame(f, style="Card.TFrame")
        acts.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 8), 0))
        self.actions = {}
        for words, cmd in (("Set a value…", self.set_value), ("Roll back…", self.roll_back), ("Rename…", self.rename), ("Telescope…", self.telescope),
                           ("Merge with another…", self.merge), ("Undo a merge…", self.separate),
                           ("Copy for AstroImageJ / EXOTIC / HOPS…", self.copy_for_tools)):
            b = ttk.Button(acts, text=words, command=cmd)
            self.actions[words] = b
        self._flowed = None
        acts.bind("<Configure>", lambda e: self._flow(acts, e.width))
        self._flow(acts, 10 ** 6)
        nb = ttk.Notebook(f)
        nb.pack(fill=tk.BOTH, expand=True, pady=(px(app, 6), 0))
        self.nb = nb
        self.tabs = {}
        for t in TABS:
            tab = ttk.Frame(nb, style="Card.TFrame", padding=px(app, 6))
            nb.add(tab, text=t)
            self.tabs[t] = tab
        self._build_overview(self.tabs["Overview"])
        self._build_nights(self.tabs["Nights"])
        self._build_bench(self.tabs["Camera bench"])
        import history_page
        self.trends = history_page.HistoryPage(app, self.tabs["Trends"])
        self.trends.frame.pack(fill=tk.BOTH, expand=True)
        from flux_app import ProfilesPage
        self.values = ProfilesPage(app, self.tabs["All values"])
        self.values.frame.pack(fill=tk.BOTH, expand=True)
        self.values.on_saved = self._value_saved
        nb.bind("<<NotebookTabChanged>>", lambda _e: self.show_tab())
        f.bind("<Configure>", lambda e: self.msg.configure(wraplength=max(200, e.width - px(app, 10))), add="+")

    def _flow(self, bar, width: int):
        """The buttons along the bottom, on a second line when the window is narrow."""
        gap, x, row, col, at = px(self.app, 8), 0, 0, 0, []
        for b in self.actions.values():
            w = b.winfo_reqwidth() + gap
            if x and x + w > width:
                x, row, col = 0, row + 1, 0
            at.append((row, col))
            x, col = x + w, col + 1
        if at == self._flowed:
            return
        self._flowed = at
        lines: dict = {}
        for w in bar.winfo_children():
            if isinstance(w, ttk.Frame):
                w.destroy()
        for b, (r, _c) in zip(self.actions.values(), at):
            if r not in lines:
                lines[r] = ttk.Frame(bar, style="Card.TFrame")
                lines[r].pack(fill=tk.X, pady=(0 if r == 0 else px(self.app, 4), 0))
            b.pack(in_=lines[r], side=tk.LEFT, padx=(0, gap))
            b.lift()

    def _table(self, parent, cols, height=7):
        t = ttk.Treeview(parent, columns=[c for c, _w, _n in cols[1:]], show="tree headings", height=height,
                         selectmode="none")
        t.heading("#0", text=cols[0][1])
        t.column("#0", width=px(self.app, cols[0][2]))
        for c, words, w in cols[1:]:
            t.heading(c, text=words)
            t.column(c, width=px(self.app, w))
        return t

    def _build_overview(self, tab):
        app = self.app
        self.note_var = tk.StringVar()
        self.note = ttk.Label(tab, textvariable=self.note_var, style="Card.TLabel", justify=tk.LEFT)
        tab.bind("<Configure>", lambda e: self.note.configure(wraplength=max(200, e.width - px(app, 20))), add="+")
        upper = self.upper = ttk.Frame(tab, style="Card.TFrame")
        upper.pack(side=tk.TOP, fill=tk.X)
        left, right = ttk.Frame(upper, style="Card.TFrame"), ttk.Frame(upper, style="Card.TFrame")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, px(app, 16)))
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ttk.Label(left, text="Telescope and sky", style="Section.TLabel").pack(anchor="w")
        self.sky_table = self._table(left, (("#0", "", 170), ("v", "Saved value", 130), ("n", "From", 90)), 8)
        self.sky_table.pack(fill=tk.X)
        ttk.Label(right, text="Camera", style="Section.TLabel").pack(anchor="w")
        self.cam_table = self._table(right, (("#0", "", 150), ("v", "Saved value", 140), ("d", "From", 160)), 8)
        self.cam_table.pack(fill=tk.X)
        self.pic = ttk.Frame(tab, style="Card.TFrame")
        self.pic.pack(fill=tk.BOTH, expand=True, pady=(px(app, 8), 0))
        self.fig = self.canvas = None

    def _build_nights(self, tab):
        app = self.app
        bar = ttk.Frame(tab, style="Card.TFrame")
        bar.pack(fill=tk.X, pady=(0, px(app, 4)))
        self.out_btn = ttk.Button(bar, text="Take out of the profile…", command=self.take_out, state="disabled")
        self.out_btn.pack(side=tk.RIGHT)
        self.look_btn = ttk.Button(bar, text="Look at this night…", command=self.look, state="disabled")
        self.look_btn.pack(side=tk.RIGHT, padx=px(app, 8))
        self.night_words = tk.StringVar()
        ttk.Label(bar, textvariable=self.night_words, style="Hint.TLabel").pack(side=tk.LEFT)
        wrap = ttk.Frame(tab, style="Card.TFrame")
        wrap.pack(fill=tk.BOTH, expand=True)
        cols = (("star", "Star", 190), ("frames", "Frames", 60), ("zp", "Zero point", 80), ("k", "Extinction", 80),
                ("see", "Seeing ″", 70), ("status", "What FLUX says", 300))
        t = ttk.Treeview(wrap, columns=[c for c, _w, _n in cols], show="tree headings", selectmode="browse")
        t.heading("#0", text="Night")
        t.column("#0", width=px(app, 130), stretch=False)
        for c, words, w in cols:
            t.heading(c, text=words)
            t.column(c, width=px(app, w), stretch=c == "status")
        t.tag_configure("off", foreground="#8a969c")
        vb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=t.yview)
        hb = ttk.Scrollbar(wrap, orient=tk.HORIZONTAL, command=t.xview)
        def across(a, b):                           # only there when something is cut off
            hb.set(a, b)
            if float(a) > 0 or float(b) < 1:
                hb.pack(side=tk.BOTTOM, fill=tk.X, before=vb)
            else:
                hb.pack_forget()
        vb.pack(side=tk.RIGHT, fill=tk.Y)
        t.configure(yscrollcommand=vb.set, xscrollcommand=across)
        t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        t.bind("<<TreeviewSelect>>", lambda _e: self._night_buttons())
        t.bind("<Double-1>", lambda _e: self.look())
        style.fit_headings(t)
        self.night_tips = style.HeadingTips(t, {}, cells=True)
        self.night_tree, self.night_rows = t, {}

    def _build_bench(self, tab):
        app = self.app
        bar = ttk.Frame(tab, style="Card.TFrame")
        bar.pack(fill=tk.X)
        self.bench_words_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.bench_words_var, style="Card.TLabel").pack(side=tk.LEFT)
        self.bench_table = self._table(tab, (("#0", "", 200), ("v", "Value", 170), ("src", "Where from", 120),
                                             ("d", "Date", 120), ("spec", "Maker's spec", 150)), 11)
        self.bench_table.pack(fill=tk.X, pady=(px(app, 6), 0))
        ttk.Label(tab, text="Every filter of this setting shares these numbers. To measure them again: Add data, Flats, bias and darks.",
                  style="Hint.TLabel").pack(anchor="w", pady=(px(app, 6), 0))

    # ---- picking
    def system(self):
        return next((s for s in self.systems if s.id == self.pick.get("id")), None)

    def setting(self):
        s = self.system()
        return s.setting(self.pick.get("key") or ()) if s else None

    def filter(self) -> str:
        return self.pick.get("filter") or ""

    def open(self, system, setting=None, band: str = ""):
        st = setting or system.main()
        self.pick = {"id": system.id, "key": st.pick, "filter": band if band in st.filters else best_filter(st)}
        self.opened = True
        self.say("")
        self.show_view()
        self.view.tkraise()

    def _title(self):
        """The page's heading: the system that is open, or Systems."""
        from flux_app import PAGES, SUBTITLES
        if self.app.page_index != 0 or self.app.on_credits:
            return
        s = self.system() if self.opened else None
        if s is None:
            self.app.title_var.set(PAGES[0])
            self.app.subtitle_var.set(SUBTITLES[PAGES[0]])
            return
        n, last = s.nights()
        self.app.title_var.set(s.name)
        self.app.subtitle_var.set((f"{plural(n, 'saved night')}, the last on {display.day(last)}. " if n else
                                   "No saved nights yet. ") + "SHOBS-P and SHOBS-SCHED use these numbers.")

    def open_batch(self, batch):
        """After Add data: the setting and filter just saved."""
        pid = batch.profile_id()
        s, st = next(((s, st) for s in self.systems for st in s.settings
                      if st.system_doc and st.system_doc.get("profile_id") == pid), (None, None))
        if s is None:
            return self.show_list()
        self.open(s, st, batch.ticked()[0].band if batch.ticked() else "")

    def show_list(self):
        self.opened = False
        self.fill_list()
        self.list_frame.tkraise()
        self._title()

    def picked(self, key: str):
        """A pulldown was used. What comes after it keeps its choice when that is still there, else takes the first."""
        s = self.system()
        i = self.boxes[key].current()
        if s is None or i < 0:
            return
        if key == "System":
            return self.open(self.choices["System"][i])
        if key == "Filter":
            self.pick["filter"] = self.choices["Filter"][i]
        else:
            at = PICKS.index(key) - 1
            want = list(self.pick["key"])
            want[at] = self.choices[key][i]
            fits = [st for st in s.settings if list(st.pick[:at + 1]) == want[:at + 1]]
            st = max(fits, key=lambda x: [a == b for a, b in zip(x.pick, want)])
            self.pick["key"] = st.pick
            if self.filter() not in st.filters:
                self.pick["filter"] = best_filter(st)
        self.say("")
        self.show_view()

    def _fill_picks(self):
        s, st = self.system(), self.setting()
        lists = {"System": self.systems}
        for at, key in enumerate(PICKS[1:4]):
            vals = []
            for x in s.settings:
                if x.pick[:at] == st.pick[:at] and x.pick[at] not in vals:
                    vals.append(x.pick[at])
            lists[key] = vals
        lists["Filter"] = st.filters
        now = {"System": s, "Gain": st.pick[0], "Offset": st.pick[1], "Binning": st.pick[2], "Filter": self.filter()}
        for key in PICKS:
            words = [x.name if key == "System" else systems.filter_words(x) if key == "Filter" else (x or NOT_GIVEN)
                     for x in lists[key]]
            self.choices[key] = lists[key]
            self.boxes[key].configure(values=words, state="readonly" if len(words) > 1 else "disabled")
            i = lists[key].index(now[key]) if now[key] in lists[key] else -1
            self.vars[key].set(words[i] if i >= 0 else ("none saved" if key == "Filter" else ""))

    # ---- showing
    def say(self, text: str):
        from flux_app import set_msg
        set_msg(self.msg_var, self.msg, text)

    def refresh(self):
        self.app.add_page.load(self._refreshed)
        self._title()
        if self.app.add_page._loading and not self.opened:
            self.fill_list()

    def _value_saved(self):
        """A value was typed or rolled back. Another camera gain moves every zero point: the nights are judged again."""
        self.refresh()
        self.trends.rejudge_older()

    def events_changed(self):
        if self.opened and self.tab() == "Overview":
            self.show_overview()

    def _refreshed(self):
        self.fill_list()
        if self.opened:
            if self.setting() is None:
                s = self.system()
                return self.open(s) if s else self.show_list()
            if self.filter() not in self.setting().filters:
                self.pick["filter"] = best_filter(self.setting())
            self.show_view()

    def redisplay(self):
        self.fill_list()
        if self.opened:
            self.show_view()

    def show_view(self):
        s, st = self.system(), self.setting()
        if s is None or st is None:
            return
        self._title()
        self._fill_picks()
        self.report_btn.configure(state="normal" if st.system_path else "disabled")
        self.actions["Merge with another…"].configure(state="normal" if len(self.systems) > 1 else "disabled")
        self.actions["Undo a merge…"].configure(state="normal" if s.merged else "disabled")
        self._lock()
        self.show_tab()

    def tab(self) -> str:
        return TABS[self.nb.index(self.nb.select())]

    def show_tab(self):
        if not self.opened or self.setting() is None:
            return
        {"Overview": self.show_overview, "Nights": self.show_nights, "Camera bench": self.show_bench,
         "Trends": self.show_trends, "All values": self.show_values}[self.tab()]()

    def show_overview(self):
        st, band = self.setting(), self.filter()
        recs = ((st.system_doc or {}).get("bands") or {}).get(band) or {}
        tr = self.sky_table
        tr.delete(*tr.get_children())
        tr.heading("#0", text=systems.filter_words(band) if band else "No filter saved")
        pts, counted = self._zero_points(st, band)
        short = bool(pts) and not counted and all(p.get("too_short") for p in pts)
        for key, words, unit, nd in SKY_ROWS:
            rec = recs.get(key)
            if key == "fwhm_defocus":
                for dk, r in sorted((rec or {}).items()):
                    tr.insert("", "end", text=words + ("" if dk == "defocused" else " " + dk.replace(" steps", "")),
                              values=(shown(r, unit, nd), nights_from(r)))
            elif sp.value_of(rec) is not None:
                if key == "sky_brightness" and str(rec.get("conditions") or "").startswith("Moon under"):
                    words = "Sky, dark Moon"
                sig = sp._finite(rec.get("sigma")) if key in ("zero_point", "extinction_k") else None
                tr.insert("", "end", text=words, values=(
                    shown(rec, "", nd) + f" ± {sig:.{nd}f}" if sig else shown(rec, unit, nd), nights_from(rec)))
            elif key in ("zero_point", "extinction_k", "fwhm_in_focus", "sky_brightness"):
                tr.insert("", "end", text=words, values=(
                    "Not measured", "Runs too short" if short and key in ("zero_point", "extinction_k") else ""))
        over = ((st.system_doc or {}).get("cadence") or {}).get("overhead_s")
        if sp.value_of(over) is not None:
            tr.insert("", "end", text="Time between frames", values=(shown(over, "s", 2), display.day(over["date"])
                                                                     if over.get("date") else ""))
        tr.configure(height=max(6, min(10, len(tr.get_children()))))
        tr = self.cam_table
        tr.delete(*tr.get_children())
        tr.heading("#0", text=f"At gain {st.key[0]}" if st.key[0] else "Camera")
        measured = False
        for key, words, unit, nd in CAMERA_ROWS:
            v, rec = sp.camera_value(st.camera_doc, key)
            measured = measured or (v is not None and rec.get("source") in ("measured", "user"))
            tr.insert("", "end", text=words, values=("Not measured", "") if v is None else (
                shown(rec, unit, nd), camera_from(key, rec)))
        tr.configure(height=self.sky_table.cget("height"))
        if st.now_under:
            words = (f"This is the telescope's earlier name. Its nights count under {st.now_under} now, and new ones go there; "
                     "the numbers here stay as they were.")
        elif not measured:
            words = ("The camera numbers of this setting come from the header and the maker's data sheet until you add flats: "
                     "Add data, Flats, bias and darks.")
        else:
            words = ""
        s = self.system()
        main = s.main()
        if st is not main and not st.now_under:              # never look empty while the numbers are one pulldown away
            n = len({x.key[0] for x in st.saved if not x.out})
            most = "Most of this system's" if len({x.key[0] for x in main.saved if not x.out}) > n else "Other"
            words = (f"This is {st.words[0].lower() + st.words[1:]}, with {plural(n, 'saved night')}. {most} nights are at "
                     f"{main.words[0].lower() + main.words[1:]}: pick it above. " + words).strip()
        if short:
            words = (f"{'These runs are' if len(pts) > 1 else 'This run is'} too short to judge the sky (30 minutes needed), so "
                     f"{'their zero points are' if len(pts) > 1 else 'its zero point is'} shown below but not counted. "
                     + words).strip()
        self.note_var.set(words)
        if words:
            self.note.pack(anchor="w", fill=tk.X, pady=(0, px(self.app, 8)), before=self.upper)
        else:
            self.note.pack_forget()
        self._plot(pts, counted, band, recs.get("zero_point"))

    def _zero_points(self, st, band) -> tuple:
        """(points, counted): the nights' zero points at airmass 1, or, when no night has one that counts, what each run
        read at its own airmass (an LCO visit of a few minutes), with counted False."""
        if not (st.system_doc and band):
            return [], False
        only = {n.run_key for n in st.saved}
        for key in ("bands.zero_point", "bands.zero_point_at_x"):
            pts = history.series_points("system", st.system_doc["profile_id"], key, band, only=only)
            if pts:
                return pts, key == "bands.zero_point"
        return [], False

    def _plot(self, pts, counted, band, now):
        if self.canvas is None:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            self.fig = Figure(figsize=(8, 3), dpi=100)
            self.canvas = FigureCanvasTkAgg(self.fig, master=self.pic)
            w = self.canvas.get_tk_widget()
            w.configure(width=px(self.app, 300), height=px(self.app, 120))
            w.pack(fill=tk.BOTH, expand=True)
        import trend_plots
        pts, unit, _note = history.unify_units(pts)
        trend_plots.draw_trend(self.fig, pts, "No zero point saved yet" if not pts else
                               ("Zero point, night by night: " if counted else "Zero point at each night's airmass, not "
                                "counted: ") + systems.filter_words(band), unit, now=now, events=systems.events(self.system()), bottom=0.2)
        for ax in self.fig.axes:                              # the title says it; a short plot has no room for a long label
            ax.set_ylabel("mag")
        self.fig.subplots_adjust(left=0.09, right=0.98, top=0.84)
        self.canvas.draw_idle()

    def runs(self) -> list:
        st = self.setting()
        if not st or not st.system_doc:
            return []
        mine = {n.run_key for n in st.saved}
        return [r for r in history.recent_runs(100000, "onsky", removed=True) if r["run_key"] in mine
                and str(history._summary(r).get("band") or "").upper() == self.filter()]

    def _set_aside(self, st) -> dict:
        """The nights whose zero point the setting's last save left out, and why (this filter)."""
        key = ((st.system_doc or {}).get("learning") or {}).get("last_onsky_run") if st else None
        rows = history._rows("SELECT summary FROM runs WHERE run_key = ?", (key,)) if key else []
        band = ((history._summary(rows[0]) if rows else {}).get("bands") or {}).get(self.filter()) or {}
        return {str(k): str(v) for k, v in (band.get("zp_out") or {}).items()}

    def show_nights(self):
        st = self.setting()
        tr = self.night_tree
        tr.delete(*tr.get_children())
        self.night_rows = {}
        rows = sorted(self.runs(), key=lambda r: str(history._summary(r).get("night")), reverse=True)
        seen = set()
        aside = self._set_aside(st)
        for r in rows:
            s = history._summary(r)
            off = bool(r.get("out"))
            key = (s.get("night"), onsky.name_key(s.get("target")))
            older = not off and key in seen
            if not off:
                seen.add(key)

            def num(k, nd):
                v = sp._finite(s.get(k))
                return "—" if v is None else f"{v:.{nd}f}"
            words = "Taken out of the profile" if off else "An older reduction of this night, not counted" if older \
                else night_words(r, aside) + (" (off the trends; it still counts in the profile)" if r.get("removed") else "")
            iid = tr.insert("", "end", text=display.day(s.get("night") or ""), tags=("off",) if off or older else (),
                            values=(s.get("target") or "", r.get("n_frames") or "", num("zp1", 3), num("k", 3),
                                    num("fwhm_arcsec", 2), words))
            self.night_rows[iid] = r
        n = len(seen)
        # an older FLUX saved a night under the telescope's earlier name after this profile was last saved
        pid = st.system_doc.get("profile_id") if st and st.system_doc else None
        late = sum(1 for r in rows if not r.get("out") and r.get("system_id") != pid
                   and _key_time(r["run_key"]) > _key_time((st.system_doc.get("learning") or {}).get("last_onsky_run"))
                   > "") if pid else 0
        self.night_words.set(f"{plural(n, 'saved night')} in {systems.filter_words(self.filter())}." + (
                             f" {late} of them count{'s' if late == 1 else ''} from your next save on." if late else "") if n else
                             f"The nights saved under this earlier name count under {st.now_under} now."
                             if st and st.now_under else "No saved nights here.")
        self._night_buttons()

    def _night(self):
        sel = self.night_tree.selection()
        return self.night_rows.get(sel[0]) if sel else None

    def _night_buttons(self):
        r = self._night()
        busy = getattr(self, "_working", False)
        self.look_btn.configure(state="normal" if r and not busy else "disabled")
        self.out_btn.configure(state="normal" if r and not busy else "disabled",
                               text="Put back into the profile…" if r and r.get("out") else
                               "Take out of the profile…")

    @staticmethod
    def bench_words(st) -> str:
        days = [r.get("date") for r in ((st.camera_doc or {}).get("values") or {}).values()
                if sp.is_record(r) and r.get("source") == "measured" and r.get("date")]
        return display.day(max(days)) if days else "not yet"

    def show_bench(self):
        st = self.setting()
        tr = self.bench_table
        tr.delete(*tr.get_children())
        doc = st.camera_doc
        if not doc:
            self.bench_words_var.set("No camera numbers saved for this setting yet.")
            return
        self.bench_words_var.set(f"{st.words}. Last measured: {self.bench_words(st)}.")
        import camera_page
        import history_page
        for key, rec in (doc.get("values") or {}).items():
            if not sp.is_record(rec):
                continue
            label, unit, nd = camera_page.SaveDialog.LABELS.get(key, (instrument.CAMERA_KEYS.get(key, (key, ""))[0],
                                                                      rec.get("unit") or "", 3))
            spec = history_page.spec_value({"kind": "camera", "path": st.camera_path}, key)
            tr.insert("", "end", text=label, values=(
                shown(rec, unit, nd), SOURCE.get(rec.get("source"), "not known"),
                display.day(rec["date"]) if rec.get("date") else "",
                shown(sp.record(spec, unit, "spec"), unit, nd) if spec is not None else ""))

    def _setups(self) -> list:
        s, st = self.system(), self.setting()
        out = []
        if st.system_doc:
            out.append({"kind": "system", "id": st.system_doc["profile_id"], "words": "Telescope and sky",
                        "only": {n.run_key for n in st.saved if n.key[2] == self.filter()},      # the filter picked above
                        "path": st.system_path, "title": f"{s.name}, {st.words}"})
        if st.camera_doc:
            out.append({"kind": "camera", "id": st.camera_doc["profile_id"], "words": "Camera", "path": st.camera_path,
                        "title": f"{s.name}, {st.words}"})
        return out

    def show_trends(self):
        self.trends.only = self._setups()
        self.trends.set_system(self.system())
        self.trends.refresh()

    def show_values(self):
        st = self.setting()
        self.values.only = ({"Telescope and sky": st.system_path} if st.system_path else {}) | (
            {"Camera": st.camera_path} if st.camera_path else {})
        self.values.band = self.filter()
        self.values.refresh()

    # ---- the buttons
    def report(self):
        import history_page
        st = self.setting()
        if st and st.system_path:
            self.report_dialog = history_page.ReportDialog(
                self.app, st.system_path, event=self.trends.event_var.get())

    def _values_tab(self):
        self.nb.select(self.tabs["All values"])
        self.show_values()

    def set_value(self):
        was = self.tab()
        if was != "All values":
            self._values_tab()
            self.say("Pick the value in the list (Show: telescope and sky, or camera), then Set a value… again.")
            return
        self.say("")
        self.values.set_value()

    def roll_back(self):
        if self.tab() != "All values":
            self._values_tab()
            self.say("Show says which numbers to roll back (telescope and sky, or camera). Then Roll back… again.")
            return
        self.say("")
        self.values.roll_back()

    def copy_for_tools(self):
        if self.tab() != "All values":
            self._values_tab()
        self.say("")
        self.values.copy_for_tools()

    def _keep(self, change, done: str) -> bool:
        try:
            change()
        except (systems.RegistryError, OSError) as exc:
            self.say(f"✖ Not kept: {exc}.")
            return False
        self.app.add_page.scan()
        self.say(done)
        return True

    def rename(self):
        s = self.system()
        name = simpledialog.askstring(settings.APP_NAME, "What do you want to call this system in SHOBS-FLUX?\n(The "
                                      "telescope name SHOBS-SCHED reads does not change.)", initialvalue=s.name,
                                      parent=self.app)
        if not name or not name.strip() or name.strip() == s.name:
            return
        if any(x is not s and x.name.casefold() == name.strip().casefold() for x in self.app.add_page.systems):
            self.say(f"⚠ Another system is already called {name.strip()}. Merge with another… joins two.")
            return
        if self._keep(lambda: systems.rename(s, name), f"✔ Renamed to {name.strip()}."):
            self.fill_list()
            self.show_view()

    def telescope(self):
        """The numbers a header does not carry: the aperture and the site's elevation, for the scintillation."""
        s = self.system()
        self.tel_dialog = TelescopeDialog(self, s, self.setting())

    def merge(self):
        s = self.system()
        dlg = MergeDialog(self.app, s, [x for x in self.systems if x is not s])
        other = dlg.ask()
        if other is None:
            return
        first = s.members[0]
        if self._keep(lambda: systems.merge(s, other), f"✔ {other.name} is part of {s.name} now. Undo a merge… takes "
                                                       "them apart again."):
            got = next(x for x in self.systems if x.has(first["camera"], first["focal"]))
            self.pick["id"] = got.id
            self.fill_list()
            self.show_view()

    def separate(self):
        s = self.system()
        if not self.app.testing and not messagebox.askyesno(
                settings.APP_NAME, f"Take {s.name} apart again? Each camera name in it becomes a system of its own:\n\n"
                + "\n".join(f"{m['camera']}" + (f", {m['focal']:.0f} mm" if m["focal"] else "") for m in s.members)
                + "\n\nNo saved number changes.", parent=self.app):
            return
        first = s.members[0]
        if self._keep(lambda: systems.separate(s), "✔ Taken apart."):
            got = next((x for x in self.systems if x.has(first["camera"], first["focal"])), None)
            if got is None:
                return self.show_list()
            words = self.msg_var.get()
            self.open(got)
            self.say(words)

    def look(self):
        """What FLUX found in a saved night, judged with the rest of its setting."""
        r = self._night()
        if r is None or getattr(self, "_working", False):
            return
        log = history._find_log(r)
        if log is None:
            self.say("⚠ This night's log is gone from the on-sky folder, so its pictures cannot be drawn. Its saved "
                     "numbers are in the list.")
            return
        s, st = self.system(), self.setting()
        paths = st.logs()
        self._work(True)

        def work(_step):
            b = learn.Batch(s, st.camera_id, [], st, old=st.system_doc)
            data, bad = onsky.read_logs(list(dict.fromkeys(paths + [log])), b._camera)
            me = next((d for d in data if learn._norm(d.path) == learn._norm(log)), None)
            if me is None:
                raise learn.LearnError(bad[0][1] if bad else "its log cannot be read")
            b.datasets = [d for d in data if d is me or d.key != me.key]     # shown as it is, also when reduced again since
            ap, el = b.telescope_numbers()
            summ = onsky.run_all(b.datasets, st.system_doc, ap, el)
            return summ, next(n for n in summ.nights if n.ds is me)

        def done(got, exc):
            self._work(False)
            if exc is not None:
                self.say(f"✖ This night could not be shown: {exc}.")
                return
            from add_page import NightWindow
            self.look_dialog = NightWindow(self.app, *got)
        self.app.jobs.run(work, done, "Reading the night")

    def _work(self, on: bool):
        self._working = on
        self._lock()
        self._night_buttons()

    def _lock(self):
        """While a night is taken out or read, nothing else may change this system."""
        on = getattr(self, "_working", False)
        s = self.system()
        for words, b in self.actions.items():
            ok = not on and s is not None and (len(self.systems) > 1 if words.startswith("Merge") else s.merged if
                                               words.startswith("Undo") else bool(self.setting() and self.setting().system_path) if words ==
                                               "Telescope…" else True)
            b.configure(state="normal" if ok else "disabled")
        self.back_btn.configure(state="disabled" if on else "normal")
        for key, box in self.boxes.items():
            many = len(self.choices.get(key) or []) > 1
            box.configure(state="readonly" if many and not on else "disabled")

    def take_out(self):
        r = self._night()
        if r is None or getattr(self, "_working", False):
            return
        back = bool(r.get("out"))
        st = self.setting()
        what = history._summary(r)
        name = f"{what.get('target')}, {display.day(what.get('night') or '')}"
        if not self.app.testing and not messagebox.askyesno(
                settings.APP_NAME, (f"Put {name} back into the profile?" if back else f"Take {name} out of the profile?")
                + "\n\nThe sky numbers of this setting are worked out again from the nights that count, and saved as a new "
                "revision. Nothing is deleted.", parent=self.app):
            return
        self._work(True)
        pid, rev = st.system_doc["profile_id"], st.system_doc.get("revision")

        def done(got, exc):
            self._work(False)
            if exc is not None:
                self.refresh()
                self.say(f"✖ Not done: {exc}.")
                return
            self.refresh()
            self.say(f"✔ {name} {'counts again' if back else 'is out of the profile'} (revision {got.get('revision')}).")
        self.app.jobs.run(lambda _step: learn.take_out(pid, r["run_key"], rev, not back), done,
                          "Working the numbers out again")


class TelescopeDialog(tk.Toplevel):
    """Telescope…: a system's aperture and site elevation."""

    def __init__(self, page, system, setting):
        app = page.app
        super().__init__(app)
        self.page, self.system, self.name = page, system, setting.telescope
        self.title("Telescope")
        self.configure(bg=style.CARD)
        self.transient(app)
        body = ttk.Frame(self, style="Card.TFrame", padding=px(app, 16))
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text=self.name or system.name, style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ap, el = learn.telescope_numbers(system, setting.camera_id, setting.focal, setting.system_doc)
        self.vars = []
        for i, (words, v) in enumerate((("Aperture (mm)", ap), ("Site elevation (m)", el)), 1):
            var = tk.StringVar(value="" if v is None else f"{v:g}")
            self.vars.append(var)
            ttk.Label(body, text=words, style="Card.TLabel").grid(row=i, column=0, sticky="w", pady=px(app, 4))
            ttk.Entry(body, textvariable=var, width=12).grid(row=i, column=1, sticky="w", padx=px(app, 8))
        ttk.Label(body, text="Both are for the scintillation, and count from the next nights you save. The aperture goes into "
                             "every gain, offset and binning of this telescope; the elevation stays in SHOBS-FLUX and is never stored in a "
                             "profile.", style="Hint.TLabel", wraplength=px(app, 440), justify=tk.LEFT).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=px(app, 6))
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(body, textvariable=self.msg_var, style="Card.TLabel", wraplength=px(app, 440))
        self.msg.grid(row=4, column=0, columnspan=2, sticky="w")
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(px(app, 10), 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side=tk.RIGHT)
        style.green_button(btns, "Save", self.ok).pack(side=tk.RIGHT, padx=px(app, 8))
        self.bind("<Escape>", lambda _e: self.destroy())
        if not app.testing:
            self.grab_set()

    def ok(self):
        from flux_app import set_msg
        app = self.page.app
        try:
            ap, el = number(self.vars[0].get(), "Aperture", 0), number(self.vars[1].get(), "Site elevation")
            rows = learn.set_telescope(self.system, self.name, ap, el)
        except ValueError as exc:
            set_msg(self.msg_var, self.msg, f"⚠ {exc}.")
            return
        except (sp.ProfileError, OSError) as exc:
            set_msg(self.msg_var, self.msg, f"✖ Not saved ({exc}).")
            return
        for row in rows:
            learn.keep_telescope(app.prefs, row)
        settings.save(app.prefs)
        self.destroy()
        self.page.refresh()
        self.page.say("✔ Saved. They count from the next nights you save.")


class MergeDialog(tk.Toplevel):
    """Which system is the same telescope and camera as this one? ask() returns it, or None."""

    def __init__(self, app, system, others: list):
        super().__init__(app)
        self.app, self.others, self.answer = app, others, None
        self.title("Merge with another")
        self.configure(bg=style.CARD)
        self.transient(app)
        body = ttk.Frame(self, style="Card.TFrame", padding=px(app, 16))
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text=f"{system.name} is the same as", style="Section.TLabel").pack(anchor="w")
        self.box = ttk.Combobox(body, state="readonly", width=46, values=[x.name for x in others])
        self.box.pack(anchor="w", pady=px(app, 6))
        self.box.current(0)
        ttk.Label(body, text=f"Both show as {system.name} from now on, and new nights of either go there. Use it when a "
                             "driver changed the camera's name. No saved number changes, and Undo a merge… takes them "
                             "apart again.", style="Hint.TLabel", wraplength=px(app, 480), justify=tk.LEFT).pack(anchor="w")
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.pack(fill=tk.X, pady=(px(app, 12), 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side=tk.RIGHT)
        style.green_button(btns, "Merge", self.ok).pack(side=tk.RIGHT, padx=px(app, 8))
        self.bind("<Escape>", lambda _e: self.destroy())

    def ask(self):
        if not self.app.testing:
            self.grab_set()
        self.app.wait_window(self)
        return self.answer

    def ok(self):
        self.answer = self.others[self.box.current()]
        self.destroy()
