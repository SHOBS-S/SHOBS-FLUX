"""The Systems page (1.4.0, John's layout of 24 Dec 2026): what is saved, and only that.

The list: one entry per telescope + camera, its gain / offset / binning settings under it. Open shows one system: the
pulldowns (System, Gain, Offset, Binning, Filter) list saved data only and are grayed when there is nothing to choose,
and five tabs show the setting picked: Overview, Nights, Camera bench, Trends, All values."""
from __future__ import annotations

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
from add_page import plural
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


def best_filter(st) -> str:
    """The filter whose zero point rests on the most nights."""
    bands = (st.system_doc or {}).get("bands") or {}
    return max(st.filters, key=lambda b: ((bands[b].get("zero_point") or {}).get("n") or 0), default="")


class SystemsPage:
    title = "Systems"

    def __init__(self, app, parent):
        self.app = app
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.pick = {}                                # what is open: {"id", "key", "filter"}
        self.rows: dict = {}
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
        top = ttk.Frame(f, style="Card.TFrame")
        top.pack(fill=tk.X)
        self.add_btn = style.green_button(top, "Add data", lambda: self.add_data(None))
        self.add_btn.pack(side=tk.RIGHT)
        self.open_btn = ttk.Button(top, text="Open", command=self.open_selected, state="disabled")
        self.open_btn.pack(side=tk.LEFT)
        ttk.Label(top, text="Pick a system and Open it, or double-click it.", style="Hint.TLabel").pack(
            side=tk.LEFT, padx=px(app, 10))
        self.list_msg = tk.StringVar()
        self.list_msg_label = ttk.Label(f, textvariable=self.list_msg, style="Card.TLabel", justify=tk.LEFT)
        self.list_msg_label.pack(anchor="w", fill=tk.X, pady=(px(app, 4), 0))
        foot = ttk.Frame(f, style="Card.TFrame")
        foot.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 8), 0))
        self.more_var = tk.StringVar()
        ttk.Label(foot, textvariable=self.more_var, style="Card.TLabel").pack(side=tk.LEFT)
        self.more_btn = ttk.Button(foot, text="See them in Add data", command=lambda: self.add_data(None))
        wrap = ttk.Frame(f, style="Card.TFrame")
        wrap.pack(fill=tk.BOTH, expand=True, pady=(px(app, 6), 0))
        cols = (("zp", "Zero point", 250), ("limit", "Linear limit", 210), ("bench", "Bench", 130),
                ("wait", "Nights waiting", 160))
        self.tree = ttk.Treeview(wrap, columns=[c for c, _w, _n in cols], show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="System and its settings")
        self.tree.column("#0", width=px(app, 360), minwidth=px(app, 220))
        for c, words, w in cols:
            self.tree.heading(c, text=words)
            self.tree.column(c, width=px(app, w), minwidth=px(app, 80))
        self.tree.tag_configure("system", background="#e7eef2", font=style.font(11, "bold"))
        vb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vb.set)
        vb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.open_btn.configure(
            state="normal" if self.tree.selection() else "disabled"))
        style.fit_headings(self.tree)
        self.tips = style.HeadingTips(self.tree, {}, cells=True)
        self.tree.bind("<Double-1>", self._double)
        self.tree.bind("<Return>", lambda _e: self.open_selected())

    def _double(self, e):
        if self.tree.identify_row(e.y):
            self.open_selected()
            return "break"

    def fill_list(self):
        tr = self.tree
        tr.delete(*tr.get_children())
        self.rows = {}
        for s in self.systems:
            top = tr.insert("", "end", text=s.name, open=True, tags=("system",),
                            values=("", "", "", len(s.waiting) or ""))
            self.rows[top] = (s, None)
            for st in s.settings:
                here = [n for n in s.waiting if n.setting == st.key]
                iid = tr.insert(top, "end", text=st.words, values=(self.zp_words(st), self.limit_words(st),
                                                                   self.bench_words(st), len(here) or ""))
                self.rows[iid] = (s, st)
            keys = {st.key for st in s.settings}
            other = [n for n in s.waiting if n.setting not in keys]
            if other:
                iid = tr.insert(top, "end", text="Settings not saved yet", values=("", "", "", len(other)))
                self.rows[iid] = (s, None)
        add = self.app.add_page
        n, new = add.waiting(), [s for s in add.systems if not s.saved and s.waiting and not s.not_now]
        self.add_btn.configure(text=f"Add data ({plural(n, 'new night')})" if n else "Add data")
        if new:
            self.more_var.set(f"{plural(len(new), 'more system')} {'has' if len(new) == 1 else 'have'} nights waiting. "
                              "A system joins this list when you save its first data.")
            self.more_btn.pack(side=tk.LEFT, padx=px(self.app, 14))
        else:
            self.more_var.set("" if self.systems else "Nothing is saved yet. Add data starts here: SHOBS-P's nights, a "
                              "folder of lights, or flats, bias and darks.")
            self.more_btn.pack_forget()
        self.open_btn.configure(state="disabled")

    @staticmethod
    def zp_words(st) -> str:
        b = best_filter(st)
        rec = (((st.system_doc or {}).get("bands") or {}).get(b) or {}).get("zero_point") if b else None
        if sp.value_of(rec) is None:
            return "None yet"
        return f"{b} {learn.value_words(rec, 3)}" + (f", {plural(rec['n'], 'night')}" if rec.get("n") else "")

    @staticmethod
    def limit_words(st) -> str:
        v, rec = sp.camera_value(st.camera_doc, "linear_limit_adu")
        return "None yet" if v is None else f"{v:,.0f} ADU, {SOURCE.get(rec.get('source'), rec.get('source'))}"

    @staticmethod
    def bench_words(st) -> str:
        days = [r.get("date") for r in ((st.camera_doc or {}).get("values") or {}).values()
                if sp.is_record(r) and r.get("source") == "measured" and r.get("date")]
        return display.day(max(days)) if days else "None yet"

    # ---- one system
    def _build_view(self):
        app, f = self.app, self.view
        top = ttk.Frame(f, style="Card.TFrame")
        top.pack(fill=tk.X)
        self.back_btn = ttk.Button(top, text="‹ All systems", command=self.show_list)
        self.back_btn.pack(side=tk.LEFT)
        self.name_var = tk.StringVar()
        ttk.Label(top, textvariable=self.name_var, style="Title.TLabel").pack(side=tk.LEFT, padx=px(app, 14))
        self.sys_add_btn = style.green_button(top, "Add data", lambda: self.add_data(self.system()))
        self.sys_add_btn.pack(side=tk.RIGHT)
        self.report_btn = ttk.Button(top, text="System report…", command=self.report)
        self.report_btn.pack(side=tk.RIGHT, padx=px(app, 10))
        picks = ttk.LabelFrame(f, text="What to look at (saved data only)", style="Group.TLabelframe", padding=px(app, 8))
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
        for words, cmd in (("Set a value…", self.set_value), ("Roll back…", self.roll_back), ("Rename…", self.rename),
                           ("Merge with another…", self.merge), ("Undo a merge…", self.separate),
                           ("Copy for AstroImageJ / EXOTIC / HOPS…", self.copy_for_tools)):
            b = ttk.Button(acts, text=words, command=cmd)
            b.pack(side=tk.LEFT, padx=(0, px(app, 8)))
            self.actions[words] = b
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
        self.values.on_saved = self.refresh
        nb.bind("<<NotebookTabChanged>>", lambda _e: self.show_tab())
        f.bind("<Configure>", lambda e: self.msg.configure(wraplength=max(200, e.width - px(app, 10))), add="+")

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
        lower = ttk.Frame(tab, style="Card.TFrame")
        lower.pack(side=tk.BOTTOM, fill=tk.X)
        self.missing_var = tk.StringVar()
        ttk.Label(lower, textvariable=self.missing_var, style="Card.TLabel").pack(side=tk.BOTTOM, anchor="w",
                                                                                 pady=(px(app, 6), 0))
        left, right = ttk.Frame(lower, style="Card.TFrame"), ttk.Frame(lower, style="Card.TFrame")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, px(app, 16)))
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ttk.Label(left, text="Telescope and sky, for SHOBS-SCHED", style="Section.TLabel").pack(anchor="w")
        self.sky_table = self._table(left, (("#0", "", 220), ("v", "Value", 170), ("n", "Nights", 80)), 8)
        self.sky_table.pack(fill=tk.X)
        ttk.Label(right, text="Camera, for SHOBS-P and SHOBS-SCHED", style="Section.TLabel").pack(anchor="w")
        self.cam_table = self._table(right, (("#0", "", 170), ("v", "Value", 160), ("d", "Where from", 190)), 8)
        self.cam_table.pack(fill=tk.X)
        self.pic = ttk.Frame(tab, style="Card.TFrame")
        self.pic.pack(fill=tk.BOTH, expand=True, pady=(0, px(app, 6)))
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
        cols = (("night", "Night", 130), ("band", "Filter", 60), ("frames", "Frames", 70), ("zp", "Zero point", 90),
                ("k", "Extinction", 90), ("see", "Seeing ″", 90), ("status", "What FLUX says of it", 380))
        t = ttk.Treeview(wrap, columns=[c for c, _w, _n in cols], show="tree headings", selectmode="browse")
        t.heading("#0", text="Target")
        t.column("#0", width=px(app, 230))
        for c, words, w in cols:
            t.heading(c, text=words)
            t.column(c, width=px(app, w), stretch=c == "status")
        t.tag_configure("off", foreground="#8a969c")
        vb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=t.yview)
        t.configure(yscrollcommand=vb.set)
        vb.pack(side=tk.RIGHT, fill=tk.Y)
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
        ttk.Button(bar, text="Measure it…", command=self.measure).pack(side=tk.RIGHT)
        self.bench_words_var = tk.StringVar()
        ttk.Label(bar, textvariable=self.bench_words_var, style="Card.TLabel").pack(side=tk.LEFT)
        self.bench_table = self._table(tab, (("#0", "", 200), ("v", "Value", 170), ("src", "Where from", 120),
                                             ("d", "Date", 120), ("spec", "Maker's spec", 150)), 11)
        self.bench_table.pack(fill=tk.X, pady=(px(app, 6), 0))
        ttk.Label(tab, text="Every filter of this setting shares these numbers. Trends plots them over time.",
                  style="Hint.TLabel").pack(anchor="w", pady=(px(app, 6), 0))

    # ---- picking
    def system(self):
        return next((s for s in self.systems if s.id == self.pick.get("id")), None)

    def setting(self):
        s = self.system()
        return s.setting(self.pick.get("key") or ()) if s else None

    def filter(self) -> str:
        return self.pick.get("filter") or ""

    def open_selected(self):
        sel = self.tree.selection()
        got = self.rows.get(sel[0]) if sel else None
        if got:
            self.open(*got)

    def open(self, system, setting=None, band: str = ""):
        st = setting or max(system.settings, key=lambda x: (bool(x.system_path), (x.system_doc or {}).get("updated")
                                                            or ""))
        self.pick = {"id": system.id, "key": st.key, "filter": band if band in st.filters else best_filter(st)}
        self.opened = True
        self.say("")
        self.show_view()
        self.view.tkraise()

    def open_batch(self, batch):
        """After Add data: the setting and filter just saved."""
        key = systems.split_camera_id(batch.camera_id)[1:]
        member = batch.system.members[0]
        s = next((x for x in self.systems if x.has(member["camera"], member["focal"])), None)
        if s is None and batch.box is not None:              # its focal length was typed over the header's
            s = next((x for x in self.systems if x.name == batch.box.name), None)
        if s is None or s.setting(key) is None:
            return self.show_list()
        self.open(s, s.setting(key), batch.ticked()[0].band if batch.ticked() else "")

    def show_list(self):
        self.opened = False
        self.fill_list()
        self.list_frame.tkraise()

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
            fits = [st for st in s.settings if list(st.key[:at + 1]) == want[:at + 1]]
            st = max(fits, key=lambda x: [a == b for a, b in zip(x.key, want)])
            self.pick["key"] = st.key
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
                if x.key[:at] == st.key[:at] and x.key[at] not in vals:
                    vals.append(x.key[at])
            lists[key] = vals
        lists["Filter"] = st.filters
        now = {"System": s, "Gain": st.key[0], "Offset": st.key[1], "Binning": st.key[2], "Filter": self.filter()}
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
        self.app.add_page.scan()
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
        self.name_var.set(s.name)
        n = len(s.waiting)
        self.sys_add_btn.configure(text=f"Add data ({n} waiting)" if n else "Add data")
        self._fill_picks()
        self.report_btn.configure(state="normal" if st.system_path else "disabled")
        self.actions["Merge with another…"].configure(state="normal" if len(self.systems) > 1 else "disabled")
        self.actions["Undo a merge…"].configure(state="normal" if len(s.members) > 1 else "disabled")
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
        missing = []
        for key, words, unit, nd in SKY_ROWS:
            rec = recs.get(key)
            if key == "fwhm_defocus":
                for dk, r in sorted((rec or {}).items()):
                    tr.insert("", "end", text=words + ("" if dk == "defocused" else " " + dk.replace(" steps", "")),
                              values=(shown(r, unit, nd), r.get("n") or ""))
            elif sp.value_of(rec) is not None:
                tr.insert("", "end", text=words, values=(shown(rec, unit, nd), rec.get("n") or ""))
            elif key in ("zero_point", "extinction_k", "scintillation_cy"):
                missing.append(words.split(" (")[0].lower())
        over = ((st.system_doc or {}).get("cadence") or {}).get("overhead_s")
        if sp.value_of(over) is not None:
            tr.insert("", "end", text="Time between frames", values=(shown(over, "s", 2), ""))
        tr = self.cam_table
        tr.delete(*tr.get_children())
        tr.heading("#0", text=st.words)
        for key, words, unit, nd in CAMERA_ROWS:
            v, rec = sp.camera_value(st.camera_doc, key)
            if v is None:
                continue
            src = SOURCE.get(rec.get("source"), rec.get("source"))
            tr.insert("", "end", text=words, values=(shown(rec, unit, nd), src + (
                f", {display.day(rec['date'])}" if rec.get("date") else "")))
        if self.bench_words(st) == "None yet":
            missing.append("a bench run")
        self.missing_var.set("Not measured yet: " + ", ".join(missing) + "." if missing else "Nothing missing here.")
        self._plot(st, band, recs.get("zero_point"))

    def _plot(self, st, band, now):
        if self.canvas is None:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            self.fig = Figure(figsize=(8, 3), dpi=100)
            self.canvas = FigureCanvasTkAgg(self.fig, master=self.pic)
            w = self.canvas.get_tk_widget()
            w.configure(width=px(self.app, 300), height=px(self.app, 120))
            w.pack(fill=tk.BOTH, expand=True)
        import trend_plots
        pts = history.series_points("system", st.system_doc["profile_id"], "bands.zero_point", band) \
            if st.system_doc and band else []
        pts, unit, _note = history.unify_units(pts)
        trend_plots.draw_trend(self.fig, pts, f"Zero point, night by night ({systems.filter_words(band)})" if pts else
                               "No zero point saved yet", unit, now=now)
        self.canvas.draw_idle()

    def runs(self) -> list:
        st = self.setting()
        if not st or not st.system_doc:
            return []
        import history_page
        rows = history_page.runs_for({"kind": "system", "id": st.system_doc["profile_id"]}, removed=True)
        return [r for r in rows if r["kind"] == "onsky" and str(history._summary(r).get("band") or "").upper()
                == self.filter()]

    def show_nights(self):
        tr = self.night_tree
        tr.delete(*tr.get_children())
        self.night_rows = {}
        rows = sorted(self.runs(), key=lambda r: str(history._summary(r).get("night")), reverse=True)
        seen = set()
        for r in rows:
            s = history._summary(r)
            off = bool(r.get("removed"))
            key = (s.get("night"), onsky.name_key(s.get("target")))
            older = not off and key in seen
            if not off:
                seen.add(key)

            def num(k, nd):
                v = sp._finite(s.get(k))
                return "—" if v is None else f"{v:.{nd}f}"
            words = "taken out of the profile" if off else "an older reduction of this night (not counted)" if older \
                else display.text(history.status_text(r)) or "used"
            iid = tr.insert("", "end", text=s.get("target") or "", tags=("off",) if off or older else (), values=(
                display.day(s.get("night") or ""), s.get("band") or "", r.get("n_frames") or "", num("zp1", 3),
                num("k", 3), num("fwhm_arcsec", 2), words))
            self.night_rows[iid] = r
        n = len(seen)
        self.night_words.set(f"{plural(n, 'saved night')} in {systems.filter_words(self.filter())}." if n else
                             "No saved nights here.")
        self._night_buttons()

    def _night(self):
        sel = self.night_tree.selection()
        return self.night_rows.get(sel[0]) if sel else None

    def _night_buttons(self):
        r = self._night()
        busy = getattr(self, "_working", False)
        self.look_btn.configure(state="normal" if r and not busy else "disabled")
        self.out_btn.configure(state="normal" if r and not busy else "disabled",
                               text="Put back into the profile…" if r and r.get("removed") else
                               "Take out of the profile…")

    def show_bench(self):
        st = self.setting()
        tr = self.bench_table
        tr.delete(*tr.get_children())
        doc = st.camera_doc
        if not doc:
            self.bench_words_var.set("No camera numbers saved for this setting yet.")
            return
        self.bench_words_var.set(f"{st.words}. Last measured: {self.bench_words(st).replace('None yet', 'not yet')}.")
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
                        "path": st.system_path, "title": f"{s.name}, {st.words}"})
        if st.camera_doc:
            out.append({"kind": "camera", "id": st.camera_doc["profile_id"], "words": "Camera", "path": st.camera_path,
                        "title": f"{s.name}, {st.words}"})
        return out

    def show_trends(self):
        self.trends.only = self._setups()
        self.trends.refresh()

    def show_values(self):
        st = self.setting()
        self.values.only = ({"Telescope and sky": st.system_path} if st.system_path else {}) | (
            {"Camera": st.camera_path} if st.camera_path else {})
        self.values.refresh()

    # ---- the buttons
    def add_data(self, system):
        self.app.show_page(1)
        self.app.add_page.show_system(system.id if system is not None and system.waiting else None)

    def measure(self):
        self.app.show_page(1)
        self.app.add_page.show_bench()

    def report(self):
        import history_page
        st = self.setting()
        if st and st.system_path:
            self.report_dialog = history_page.ReportDialog(self.app, st.system_path)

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
        paths = systems.saved_logs(s, st.camera_id, self.app.add_page.infos)
        self._work(True)

        def work(_step):
            b = learn.Batch(s, st.camera_id, [], [], old=st.system_doc)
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
        self._night_buttons()

    def take_out(self):
        r = self._night()
        if r is None or getattr(self, "_working", False):
            return
        back = bool(r.get("removed"))
        s, st = self.system(), self.setting()
        what = history._summary(r)
        name = f"{what.get('target')}, {display.day(what.get('night') or '')}"
        if not self.app.testing and not messagebox.askyesno(
                settings.APP_NAME, (f"Put {name} back into the profile?" if back else f"Take {name} out of the profile?")
                + "\n\nThe sky numbers of this setting are worked out again from the nights that count, and saved as a new "
                "revision. Nothing is deleted.", parent=self.app):
            return
        self._work(True)
        infos = self.app.add_page.infos

        def done(got, exc):
            self._work(False)
            if exc is not None:
                self.say(f"✖ Not done: {exc}.")
                return
            self.refresh()
            self.say(f"✔ {name} {'counts again' if back else 'is out of the profile'} (revision {got.get('revision')}).")
        self.app.jobs.run(lambda _step: learn.take_out(s, st.camera_id, r["run_key"], infos, not back), done,
                          "Working the numbers out again")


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
        self.var = tk.StringVar(value=others[0].name)
        ttk.Combobox(body, textvariable=self.var, state="readonly", width=46, values=[x.name for x in others]).pack(
            anchor="w", pady=px(app, 6))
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
        self.answer = next((x for x in self.others if x.name == self.var.get()), None)
        self.destroy()
