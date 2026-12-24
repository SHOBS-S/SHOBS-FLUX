"""The Add data page (1.4.0, John's layout of 24 Dec 2026): the one way in. It shows what is waiting; the Systems page
shows what is saved, and saving moves a night from one to the other.

  SHOBS-P's nights               the on-sky logs not saved yet, grouped by system, the newest log of each night
  A folder of lights             one night FLUX measures itself (sky_folder.py), for nights SHOBS-P has not reduced
  Flats, bias and darks (bench)  the camera page: gain, read noise, linear limit, dark current

Reading the ticked nights asks about a system FLUX has nothing for (NewSystemDialog), then shows What will change, one
system and setting at a time (ReviewView). Nothing is saved before Save to this system."""
from __future__ import annotations

import math
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import display
import lco_header
import learn
import onsky
import settings
import shobs_data_link as data_link
import shobs_profile as sp
import sky_words
import style
import systems
from style import px

SOURCES = (("logs", "SHOBS-P's nights"), ("lights", "A folder of lights"), ("bench", "Flats, bias and darks (bench)"))
ALL, NEW, HIDDEN = "All systems", "New systems only", "Not now"
COLORS = (("Green (TG)", "G"), ("Red (TR)", "R"), ("Blue (TB)", "B"))


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def tick_images(app) -> dict:
    """{(ticked, grayed): picture} of the house check box, for a list's rows."""
    size = px(app, 15)
    return {(on, off): style.check_image(app, size, on, off) for on in (False, True) for off in (False, True)}


def number(text: str, what: str, low: float | None = None):
    """A typed number, None when blank; ValueError says which box is wrong."""
    t = str(text or "").strip().replace(",", "")
    if not t:
        return None
    try:
        v = float(t)
        if not math.isfinite(v):
            raise ValueError
    except ValueError:
        raise ValueError(f"{what}: “{str(text).strip()}” is not a number") from None
    if low is not None and v <= low:
        raise ValueError(f"{what} must be more than {low:g}")
    return v


class AddPage:
    title = "Add data"

    def __init__(self, app, parent):
        self.app = app
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.index = systems.LogIndex()
        self.infos: list = []
        self.systems: list = []
        self.bad: list = []
        self.ticks: dict = {}                       # log path → ticked (what you chose; new logs get their default)
        self.rows: dict = {}                        # tree row → Night or System
        self.batches: list = []
        self.busy = False
        self.error = ""                             # why nothing can be read (the run history)
        self._then: list = []
        self._loading = False
        self.chooser = ttk.Frame(self.frame, style="Card.TFrame")
        self.chooser.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.review = ReviewView(self)
        self.review.frame.place(relx=0, rely=0, relwidth=1, relheight=1)

        group = ttk.LabelFrame(self.chooser, text="Where the data comes from", style="Group.TLabelframe",
                               padding=px(app, 8))
        group.pack(fill=tk.X)
        self.source_var = tk.StringVar(value="logs")
        self.radios = {}
        for key, words in SOURCES:
            b = ttk.Radiobutton(group, text=words, value=key, variable=self.source_var, style="Card.TRadiobutton",
                                command=self.source_changed)
            b.pack(side=tk.LEFT, padx=(0, px(app, 28)))
            self.radios[key] = b
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(self.chooser, textvariable=self.msg_var, style="Card.TLabel", justify=tk.LEFT)
        self.msg.pack(fill=tk.X, pady=(px(app, 6), 0))
        self.chooser.bind("<Configure>", lambda e: self.msg.configure(wraplength=max(200, e.width - px(app, 10))),
                          add="+")
        holder = ttk.Frame(self.chooser, style="Card.TFrame")
        holder.pack(fill=tk.BOTH, expand=True, pady=(px(app, 6), 0))
        self.panels = {"logs": self._logs_panel(holder), "lights": self._lights_panel(holder)}
        import camera_page
        self.camera = camera_page.CameraPage(app, holder)
        self.panels["bench"] = self.camera.frame
        for p in self.panels.values():
            p.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.source_changed()
        self.chooser.tkraise()

    # ---- SHOBS-P's nights
    def _logs_panel(self, parent):
        app = self.app
        f = ttk.Frame(parent, style="Card.TFrame")
        top = ttk.Frame(f, style="Card.TFrame")
        top.pack(fill=tk.X)
        ttk.Label(top, text="Show", style="Card.TLabel").pack(side=tk.LEFT)
        self.show_var = tk.StringVar(value=ALL)
        self.show_box = ttk.Combobox(top, textvariable=self.show_var, state="readonly", width=40, values=[ALL])
        self.show_box.pack(side=tk.LEFT, padx=(px(app, 6), px(app, 12)))
        self.show_box.bind("<<ComboboxSelected>>", lambda _e: self.fill())
        self.not_now_btn = ttk.Button(top, text="Not now", command=self.not_now, state="disabled")
        self.not_now_btn.pack(side=tk.LEFT)
        self.read_btn = style.green_button(top, "Read the ticked nights", self.read_ticked)
        self.read_btn.pack(side=tk.RIGHT)
        ttk.Label(f, text="What is waiting. New systems, and nights you only reduced again, start unticked. Click a box "
                          "to tick or untick it; a system's own box does all its nights.", style="Hint.TLabel").pack(
            anchor="w", pady=(px(app, 4), px(app, 4)))
        wrap = ttk.Frame(f, style="Card.TFrame")
        wrap.pack(fill=tk.BOTH, expand=True)
        cols = ("night", "band", "note")
        self.tree = ttk.Treeview(wrap, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="System and target")
        self.tree.column("#0", width=px(app, 380), minwidth=px(app, 200))
        for c, words, w in zip(cols, ("Night", "Filter", "What it is"), (130, 110, 360)):
            self.tree.heading(c, text=words)
            self.tree.column(c, width=px(app, w), minwidth=px(app, 40), stretch=c == "note")
        self.tree.tag_configure("system", background="#e7eef2", font=style.font(10, "bold"))
        self.tree.tag_configure("bad", foreground=style.BAD)
        vb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.tree.yview)
        hb = ttk.Scrollbar(wrap, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vb.set, xscrollcommand=hb.set)
        hb.pack(side=tk.BOTTOM, fill=tk.X)
        vb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.boxes = tick_images(app)
        style.fit_headings(self.tree)
        self.tips = style.HeadingTips(self.tree, {}, cells=True)
        self.tree.bind("<Button-1>", self._click, add="+")
        self.tree.bind("<space>", lambda _e: self._toggle(self.tree.focus()) or "break")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._buttons())
        return f

    # ---- a folder of lights
    def _lights_panel(self, parent):
        app = self.app
        f = ttk.Frame(parent, style="Card.TFrame")
        ttk.Label(f, text="One night's raw lights of one field with cataloged stars. For nights SHOBS-P has not reduced.",
                  style="Card.TLabel").pack(anchor="w")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill=tk.X, pady=(px(app, 12), 0))
        self.folder_btn = ttk.Button(row, text="Folder of lights…", command=self.pick_folder)
        self.folder_btn.pack(side=tk.LEFT)
        self.folder_var = tk.StringVar()
        self.folder_words = tk.StringVar(value="No folder chosen")
        ttk.Label(row, textvariable=self.folder_words, style="Card.TLabel").pack(side=tk.LEFT, padx=px(app, 10))
        self.scan_var = tk.StringVar()
        self.scan_info = None
        scan = ttk.Label(f, textvariable=self.scan_var, style="Hint.TLabel", justify=tk.LEFT)
        scan.pack(anchor="w", fill=tk.X, pady=(px(app, 4), 0))
        f.bind("<Configure>", lambda e: scan.configure(wraplength=max(200, e.width - px(app, 10))), add="+")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill=tk.X, pady=(px(app, 12), 0))
        ttk.Label(row, text="These frames are", style="Card.TLabel").pack(side=tk.LEFT)
        self.kind_var = tk.StringVar(value="photometry")
        for key, words in (("photometry", "Photometry"), ("imaging", "Imaging")):
            ttk.Radiobutton(row, text=words, value=key, variable=self.kind_var, style="Card.TRadiobutton").pack(
                side=tk.LEFT, padx=(px(app, 14), 0))
        what = ttk.Label(f, text=sky_words.FRAMES_HINT, style="Hint.TLabel", justify=tk.LEFT)
        what.pack(anchor="w", fill=tk.X)
        f.bind("<Configure>", lambda e: what.configure(wraplength=max(200, e.width - px(app, 10))), add="+")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill=tk.X, pady=(px(app, 10), 0))
        own = sky_words.shobs_p_telescope()
        self.site = {}
        for key, words in (("lat", "Site latitude (°)"), ("lon", "Site longitude (°, east +)"),
                           ("elevation_m", "Site elevation (m)")):
            v = app.prefs.get({"lat": "sky_lat", "lon": "sky_lon"}.get(key, "sky_elevation_m"))
            v = own.get(key) if v in (None, "") else v
            self.site[key] = tk.StringVar(value="" if v is None else f"{v:g}" if isinstance(v, (int, float)) else str(v))
            ttk.Label(row, text=words, style="Card.TLabel").pack(side=tk.LEFT)
            ttk.Entry(row, textvariable=self.site[key], width=10).pack(side=tk.LEFT, padx=(px(app, 6), px(app, 16)))
        ttk.Label(f, text="Where they were shot, for the airmass when the frames don't say. Frames that carry their own "
                          "site use it. Never stored in a profile.", style="Hint.TLabel").pack(anchor="w")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill=tk.X, pady=(px(app, 10), 0))
        ttk.Label(row, text="Color", style="Card.TLabel").pack(side=tk.LEFT)
        self.color_var = tk.StringVar(value=COLORS[0][0])
        self.color_box = ttk.Combobox(row, textvariable=self.color_var, state="disabled", width=14,
                                      values=[w for w, _k in COLORS])
        self.color_box.pack(side=tk.LEFT, padx=px(app, 8))
        self.color_hint = tk.StringVar(value="for one-shot-color cameras; a mono camera uses its filter")
        ttk.Label(row, textvariable=self.color_hint, style="Hint.TLabel").pack(side=tk.LEFT)
        self.folder_read_btn = style.green_button(f, "Read the folder", self.read_folder)
        self.folder_read_btn.configure(state="disabled")
        self.folder_read_btn.pack(anchor="w", pady=(px(app, 16), 0))
        return f

    # ---- what is shown
    def say(self, text: str):
        from flux_app import set_msg
        set_msg(self.msg_var, self.msg, text)

    def refresh(self):
        self.load(self.fill)

    def load(self, then):
        """Look at the on-sky logs, then go on. The first look reads every file, so it runs on the busy bar; after that
        only files that changed are read."""
        if self.app.testing or self.index.warm:
            self.scan()
            then()
            return
        self._then.append(then)
        if self._loading:
            return
        self._loading = True
        self._buttons()
        self.radios["logs"].configure(text="SHOBS-P's nights (looking…)")
        skip = self.app.prefs.get(sky_words.SCRATCH_PREF)

        def done(_got, _exc):
            self._loading = False
            self.scan()
            self.fill()
            self._folder_buttons()
            todo, self._then = self._then, []
            for fn in todo:
                fn()
        self.app.jobs.run(lambda _step: self.index.read(skip), done, "Looking at your nights")

    def redisplay(self):
        self.fill()
        self.review.show()
        self.camera.redisplay()

    def scan(self) -> list:
        """Look at the on-sky logs again (only files that changed are read)."""
        skip = self.app.prefs.get(sky_words.SCRATCH_PREF) or []
        try:
            self.infos, self.bad = self.index.read(skip)
            self.systems = systems.build(self.infos, sky_words.shobs_p_telescope(), skip)
            self.error = ""
        except systems.HistoryError as exc:
            self.systems, self.error = [], f"✖ {str(exc)[:1].upper()}{str(exc)[1:]}."
        except OSError as exc:
            self.infos, self.bad = [], []
            self.systems, self.error = [], (f"✖ The folder with SHOBS-P's on-sky logs cannot be read "
                                            f"({sp.onsky_dir(make=False)}: {exc.strerror or exc}).")
        return self.systems

    def waiting(self, hidden: bool = False) -> int:
        return sum(len(s.waiting) for s in self.systems if s.not_now == hidden)

    def show_system(self, sid: str | None = None):
        """From a system's own Add data button: that system only. None: all of them."""
        self.source_var.set("logs")
        self.source_changed()
        self.chooser.tkraise()
        s = next((x for x in self.systems if x.id == sid), None)
        self.show_var.set(s.name if s else ALL)
        self.fill()

    def show_bench(self):
        self.source_var.set("bench")
        self.source_changed()
        self.chooser.tkraise()

    def source_changed(self):
        self.say("")
        self.panels[self.source_var.get()].tkraise()
        if self.source_var.get() == "bench":
            self.app.after_idle(self.camera._balance)          # its two halves in proportion before the first run too

    def shown(self) -> list:
        pick = self.show_var.get()
        have = [s for s in self.systems if s.waiting]
        if pick == HIDDEN:
            return [s for s in have if s.not_now]
        have = [s for s in have if not s.not_now]
        if pick == NEW:
            return [s for s in have if not s.known]
        return have if pick == ALL else [s for s in have if s.name == pick]

    def ticked(self, night) -> bool:
        return self.ticks.get(night.path, self.default_tick(night))

    def default_tick(self, night) -> bool:
        s = next((x for x in self.systems if night in x.waiting), None)
        return bool(s and s.known and not night.again and not s.not_now)

    def fill(self):
        have = [s for s in self.systems if s.waiting]
        hidden = any(s.not_now for s in have)
        names = [ALL] + [s.name for s in have if not s.not_now] + ([NEW] if any(not s.known for s in have) else []) + \
            ([HIDDEN] if hidden else [])
        self.show_box.configure(values=names)
        if self.show_var.get() not in names:
            self.show_var.set(ALL)
        n = self.waiting()
        if self.error:
            self.say(self.error)
        self.radios["logs"].configure(text="SHOBS-P's nights (looking…)" if self._loading else
                                      f"SHOBS-P's nights ({n} waiting)" if n else "SHOBS-P's nights (none waiting)")
        tr = self.tree
        closed = {self.rows[i].id for i in tr.get_children() if i in self.rows and not tr.item(i, "open")}
        was = {self.rows[i].id for i in tr.get_children() if i in self.rows}
        tr.delete(*tr.get_children())
        self.rows = {}
        for s in self.shown():
            open_ = s.id not in closed if s.id in was else (s.known or len(self.shown()) <= 3)
            top = tr.insert("", "end", text=f" {s.name}   {plural(len(s.waiting), 'night')}", open=open_,
                            image=self._mark(s), values=("", "", self._head(s)), tags=("system",))
            self.rows[top] = s
            for n in s.waiting:
                iid = tr.insert(top, "end", text=" " + n.target, image=self.boxes[self.ticked(n), self.busy],
                                values=(display.day(n.night), n.band, self.note(s, n)))
                self.rows[iid] = n
        for path, why in self.bad:
            newer = why.startswith(onsky.NEWER_WORDS)
            tr.insert("", "end", text=os.path.basename(path), values=("", "", ("⚠ " if newer else "✖ ") + why),
                      tags=() if newer else ("bad",))
        self._buttons()

    def note(self, s, n) -> str:
        bits = [plural(n.frames, "frame")]
        if n.again:
            bits.append("reduced again")
        st = s.setting_for(n.camera_id, n.focal)
        if s.known and (st is None or not st.system_path):
            words = systems.setting_words(n.camera_id)
            bits.append("new setting: " + words[0].lower() + words[1:])
        elif st is not None and st.system_path and n.band not in st.filters:
            bits.append("new filter")
        return ", ".join(bits)

    def _mark(self, s):
        return self.boxes[all(self.ticked(n) for n in s.waiting), self.busy]

    def _head(self, s) -> str:
        """The system row's own words: new, and how many of its nights are ticked when only some are."""
        n = sum(self.ticked(x) for x in s.waiting)
        return ", ".join(([] if s.known else ["New system"]) + ([f"{n} of {len(s.waiting)} ticked"]
                                                               if 0 < n < len(s.waiting) else []))

    def _click(self, e):
        if "image" in str(self.tree.identify_element(e.x, e.y)):
            self._toggle(self.tree.identify_row(e.y))

    def _toggle(self, iid):
        it = self.rows.get(iid)
        if it is None or self.busy:
            return
        nights = it.waiting if isinstance(it, systems.System) else [it]
        on = not all(self.ticked(n) for n in nights)
        for n in nights:
            self.ticks[n.path] = on
        self._draw_ticks()
        self._buttons()

    def _draw_ticks(self):
        for i, x in self.rows.items():
            if isinstance(x, systems.System):
                self.tree.item(i, image=self._mark(x))
                self.tree.set(i, "note", self._head(x))
            else:
                self.tree.item(i, image=self.boxes[self.ticked(x), self.busy])

    def picked(self) -> list:
        return [n for s in self.shown() for n in s.waiting if self.ticked(n)]

    def _selected_system(self):
        sel = self.tree.selection()
        if not sel:
            return None
        it = self.rows.get(sel[0])
        return it if isinstance(it, systems.System) else self.rows.get(self.tree.parent(sel[0]))

    def _buttons(self):
        n = len(self.picked())
        self.read_btn.configure(state="normal" if n and not self.busy and not self._loading else "disabled",
                                text=f"Read the ticked nights ({n})" if n else "Read the ticked nights")
        s = self._selected_system()
        self.not_now_btn.configure(state="normal" if s is not None and not self.busy else "disabled",
                                   text="Show it again" if s is not None and s.not_now else "Not now")

    def not_now(self):
        s = self._selected_system()
        if s is None:
            return
        hide = not s.not_now
        try:
            systems.set_not_now(s, hide)
        except (systems.RegistryError, OSError) as exc:
            self.say(f"✖ Not kept: {exc}.")
            return
        if hide:
            for n in s.waiting:
                self.ticks.pop(n.path, None)
        self.refresh()
        self.say(f"{s.name} is put aside: Show → Not now brings it back." if hide else f"✔ {s.name} is listed again.")

    # ---- reading SHOBS-P's nights
    def read_ticked(self):
        if self._loading:
            return
        want = {n.path for n in self.picked()}
        self.scan()                                    # what is on disk now, not when the page opened
        nights = [n for s in self.systems for n in s.waiting if n.path in want]
        if self.error:
            self.fill()
            return
        if not nights:
            self.fill()
            self.say("⚠ Those nights are not waiting any more (saved, or their logs were moved).")
            return
        got = self._ask_new(nights)
        if got is None:
            self.fill()
            return
        nights, boxes = got
        if not nights:
            self.fill()
            self.say("No night left to read.")
            return
        self._read(learn.batches(self.systems, nights, boxes))

    def _ask_new(self, nights: list):
        """Ask about each system whose telescope FLUX does not know. (nights, {system id: NewSystem}), or None on Cancel."""
        boxes: dict = {}
        want = {n.path for n in nights}
        asked: set = set()
        while True:
            s = next((x for x in self.systems if not x.known and x.id not in asked
                      and any(n.path in want for n in x.waiting)), None)
            if s is None:
                break
            asked.add(s.id)
            dlg = NewSystemDialog(self.app, s, [n for n in s.waiting if n.path in want], self.systems)
            what, value = dlg.ask()
            if what == "cancel":
                return None
            if what == "out":
                want -= {n.path for n in s.waiting}
            elif what == "same":
                try:
                    systems.merge(value, s)
                except (systems.RegistryError, OSError) as exc:
                    self.say(f"✖ Not kept: {exc}.")
                    return None
                self.scan()
            else:
                boxes[s.id] = value
        return [n for x in self.systems for n in x.waiting if n.path in want], boxes

    def _read(self, batches: list):
        self._set_busy(True)

        def work(step):
            good, failed = [], []
            for b in batches:
                try:
                    b.read(step)
                    b.learn(step)
                    good.append(b)
                except (learn.LearnError, onsky.OnSkyError) as exc:
                    failed.append((b, str(exc)))
            return good, failed

        def done(got, exc):
            self._set_busy(False)
            if exc is not None:
                self.say(f"✖ The nights could not be read: {exc}. Details are in {settings.log_path()}.")
                return
            good, failed = got
            words = "; ".join(f"{b.words}: {why}" for b, why in failed)
            if not good:
                self.say(f"⚠ Nothing to add: {words}.")
                self.app.set_status("⚠ No night could be read.")
                return
            self.batches = good
            self.review.open(good, f"⚠ Left out: {words}." if failed else "")
        self.app.jobs.run(work, done, "Reading the ticked nights")

    def _set_busy(self, on: bool):
        self.busy = on
        for b in self.radios.values():
            b.configure(state="disabled" if on else "normal")
        self.folder_btn.configure(state="disabled" if on else "normal")
        self._folder_buttons()
        self._draw_ticks()
        self._buttons()

    # ---- reading a folder of lights
    def pick_folder(self):
        start = next((d for d in (self.folder_var.get(), self.app.prefs.get("sky_folder"),
                                  self.app.prefs.get("last_folder")) if d and os.path.isdir(d)),
                     None) or data_link.library() or None
        d = filedialog.askdirectory(parent=self.app, title="One night's lights (a field with cataloged stars)",
                                    initialdir=start)
        if d:
            self.set_folder(os.path.normpath(d))

    def set_folder(self, folder: str):
        self.folder_var.set(folder)
        self.folder_words.set(folder)
        self.app.prefs["sky_folder"] = folder
        settings.save(self.app.prefs)
        self.scan_info = None
        self.scan_var.set("")
        self.say("")
        self._folder_buttons()
        try:
            site = self._site()
        except ValueError:
            site = None                                   # said when the folder is read

        def work(step):
            step(f"Looking at {os.path.basename(folder)}")
            import sky_folder
            info = sky_folder.scan(folder, site=site)
            try:
                words = sky_words.quality_words(data_link.find_quality(folder))
            except Exception:                              # noqa: BLE001 - a plain note, never in the way
                words = ""
            return info, words

        def done(got, exc):
            if folder != self.folder_var.get():
                return
            if exc is not None:
                self.scan_var.set(f"⚠ The folder could not be looked at: {sky_words.why_words(exc)}.")
                return
            self.scan_info, words = got
            self.scan_var.set(display.live(sky_words.scan_line(self.scan_info)) + (f"\n{words}" if words else ""))
            self._folder_buttons()
        self.app.jobs.run(work, done, "Looking at the folder of lights")

    def _site(self) -> dict | None:
        """The site typed (SHOBS-P's to start with), or None without a latitude and longitude. ValueError names a bad one."""
        got = {k: number(v.get(), words) for (k, v), words in zip(self.site.items(), ("Site latitude", "Site longitude",
                                                                                      "Site elevation"))}
        for key, limit in (("lat", 90), ("lon", 360)):
            if got[key] is not None and abs(got[key]) > limit:
                raise ValueError(f"the site {'latitude' if key == 'lat' else 'longitude'} is out of range")
        p = self.app.prefs
        p["sky_lat"], p["sky_lon"], p["sky_elevation_m"] = got["lat"], got["lon"], got["elevation_m"]
        settings.save(p)
        if got["lat"] is None or got["lon"] is None:
            return None
        return {"lat": got["lat"], "lon": got["lon"], "elevation": got["elevation_m"]}

    def _folder_buttons(self):
        ok = self.scan_info is not None and not self.busy and not self._loading
        self.folder_read_btn.configure(state="normal" if ok else "disabled")
        mono = self.scan_info is not None and self.scan_info.get("osc") is False
        self.color_box.configure(state="readonly" if ok and not mono else "disabled")
        self.color_hint.set("this mono camera uses its filter" if mono else
                            "for one-shot-color cameras; a mono camera uses its filter")

    def read_folder(self):
        folder, info = self.folder_var.get(), self.scan_info
        if info is None or not os.path.isdir(folder):
            self.say("⚠ Pick the folder of lights first.")
            return
        channel = dict(COLORS).get(self.color_var.get(), "G")
        kind = self.kind_var.get()
        known = dict(info.get("telescope") or {})
        try:
            site = self._site()
        except ValueError as exc:
            self.say(f"⚠ Not read: {exc}.")
            return
        if known.get("lat") is not None and known.get("lon") is not None:      # the frames say where they were shot
            site = {"lat": known["lat"], "lon": known["lon"], "elevation": known.get("elevation_m")}
        self._set_busy(True)
        self.say("")

        def work(step):
            import sky_folder
            fr = sky_folder.run_folder(folder, channel=channel, step=step,
                                       elevation_m=(site or {}).get("elevation"), site=site)
            return fr

        def done(fr, exc):
            self._set_busy(False)
            if exc is not None:
                self.say(f"✖ The folder could not be read: {sky_words.why_words(exc)}.")
                return
            doc = getattr(fr, "doc", None)
            lines = list(getattr(fr, "lines", None) or [])
            if not doc:
                worst = next((t for k, t in lines if k in ("bad", "warn")), "")
                self.say("⚠ This folder gave no night to add" + (f": {worst.lstrip('✖⚠ ')}" if worst else "."))
                return
            doc["frames_are"] = kind
            self._folder_read(doc, lines, known)
        self.app.jobs.run(work, done, f"Measuring {os.path.basename(folder)}")

    def _folder_read(self, doc: dict, lines: list, known: dict):
        """A measured folder as a night of its system: the same questions and the same What will change."""
        self.scan()
        if self.error:
            self.say(self.error)
            return
        path = sky_words.folder_log_path(doc)
        info = systems.LogIndex.info_of(doc, path)
        # the folder just measured is the one being added, whatever other log of that night there is
        infos = [i for i in self.infos if systems._night_key(i) != systems._night_key(info)] + [info]
        own = sky_words.shobs_p_telescope()

        def look():
            got = systems.build(infos, own)
            return got, next(x for x in got if any(n.path == path for n in x.waiting))
        try:
            all_, s = look()
        except systems.HistoryError as exc:
            self.say(f"✖ {str(exc)[:1].upper()}{str(exc)[1:]}.")
            return
        night = next(n for n in s.waiting if n.path == path)
        box = None
        if not s.known:
            what, value = NewSystemDialog(self.app, s, [night], all_, known).ask()
            if what == "same":
                try:
                    systems.merge(value, s)
                except (systems.RegistryError, OSError) as exc:
                    self.say(f"✖ Not kept: {exc}.")
                    return
                all_, s = look()
            elif what == "new":
                box = value
            else:
                self.say("Nothing was added.")
                return
        st = s.setting_for(night.camera_id, night.focal)
        self._read([learn.Batch(s, st.camera_id if st else night.camera_id, [], st, box, [(doc, path)], lines)])

    # ---- after What will change
    def back(self):
        self.chooser.tkraise()
        self.refresh()

    def finished(self, n: int, last):
        """Every system was gone through: to the system just saved, or back to the list."""
        self.refresh()
        self.chooser.tkraise()
        if last is not None:
            self.app.systems_page.open_batch(last)
            self.app.show_page(0)
            self.app.set_status(f"✔ {plural(n, 'night')} added.")


# ---- What will change ------------------------------------------------------------------------------------------------

class ReviewView:
    """One system and setting at a time: the numbers now beside the numbers with these nights, the nights with a tick
    box each, and Save to this system."""

    def __init__(self, page: AddPage):
        self.page, app = page, page.app
        self.app = app
        self.list: list = []
        self.at = 0
        self.n_saved = 0
        self.last = None
        self.night_rows: dict = {}
        self.working = False
        self.frame = f = ttk.Frame(page.frame, style="Card.TFrame")
        top = ttk.Frame(f, style="Card.TFrame")
        top.pack(fill=tk.X)
        self.save_btn = style.green_button(top, "Save to this system", self.save)
        self.save_btn.pack(side=tk.RIGHT)
        self.skip_btn = ttk.Button(top, text="Skip this one", command=self.skip)
        self.skip_btn.pack(side=tk.RIGHT, padx=px(app, 8))
        self.back_btn = ttk.Button(top, text="Back", command=page.back)
        self.back_btn.pack(side=tk.RIGHT)
        self.head_var, self.where_var, self.step_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(top, textvariable=self.head_var, style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, textvariable=self.where_var, style="Card.TLabel").pack(anchor="w")
        ttk.Label(f, textvariable=self.step_var, style="Hint.TLabel").pack(anchor="w", pady=(px(app, 4), 0))
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(f, textvariable=self.msg_var, style="Card.TLabel", justify=tk.LEFT)
        self.msg.pack(fill=tk.X, pady=(px(app, 4), 0))

        foot = ttk.Frame(f, style="Card.TFrame")
        foot.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 8), 0))
        self.keep_var = tk.BooleanVar(value=False)
        self.keep_box = ttk.Checkbutton(foot, text="Keep the values you typed yourself (don't replace them)",
                                        variable=self.keep_var, style="Card.TCheckbutton")
        self.find_var = tk.StringVar()
        self.find = ttk.Label(f, textvariable=self.find_var, style="Card.TLabel", justify=tk.LEFT)
        self.after_head = ttk.Label(foot, text="After you save", style="Section.TLabel")
        self.after_head.pack(anchor="w")
        self.after_var = tk.StringVar()
        after = ttk.Label(foot, textvariable=self.after_var, style="Card.TLabel", justify=tk.LEFT)
        after.pack(anchor="w", fill=tk.X)
        f.bind("<Configure>", lambda e: [w.configure(wraplength=max(200, e.width - px(app, 10)))
                                         for w in (after, self.msg, self.find)], add="+")

        self.pane = pane = ttk.PanedWindow(f, orient=tk.VERTICAL)
        pane.pack(fill=tk.BOTH, expand=True, pady=(px(app, 8), 0))
        a, b = ttk.Frame(pane, style="Card.TFrame"), ttk.Frame(pane, style="Card.TFrame")
        pane.add(a, weight=3)
        pane.add(b, weight=2)
        self.table = self._tree(a, (("now", "Now", 170), ("new", "With these nights", 170), ("change", "Change", 100),
                                    ("n", "Nights behind it", 130)), "Value", 300)
        self.table.tag_configure("band", background="#e7eef2", font=style.font(10, "bold"))
        bar = ttk.Frame(b, style="Card.TFrame")
        bar.pack(fill=tk.X, pady=(px(app, 6), px(app, 2)))
        ttk.Label(bar, text="The nights", style="Section.TLabel").pack(side=tk.LEFT)
        self.look_btn = ttk.Button(bar, text="Look at this night…", command=self.look, state="disabled")
        self.look_btn.pack(side=tk.RIGHT)
        ttk.Label(bar, text="Untick a night to leave it out: the table works itself out again, and the night stays "
                            "waiting.", style="Hint.TLabel").pack(side=tk.LEFT, padx=px(app, 10))
        self.nights = self._tree(b, (("night", "Night", 130), ("band", "Filter", 90),
                                     ("status", "What FLUX says", 420)), "Target", 260)
        self.nights.bind("<Button-1>", self._click, add="+")
        self.nights.bind("<space>", lambda _e: self._toggle(self.nights.focus()) or "break")
        self.nights.bind("<<TreeviewSelect>>", lambda _e: self._buttons())
        self.nights.bind("<Double-1>", lambda e: self.look() if "image" not in str(self.nights.identify_element(e.x, e.y)) else None)

    def _tree(self, parent, cols, first, w0):
        app = self.app
        wrap = ttk.Frame(parent, style="Card.TFrame")
        wrap.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True)
        t = ttk.Treeview(wrap, columns=[c for c, _w, _n in cols], show="tree headings", selectmode="browse", height=5)
        t.heading("#0", text=first)
        t.column("#0", width=px(app, w0), minwidth=px(app, 150))
        for c, words, w in cols:
            t.heading(c, text=words)
            t.column(c, width=px(app, w), minwidth=px(app, 40), anchor="w")
        vb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=t.yview)
        hb = ttk.Scrollbar(wrap, orient=tk.HORIZONTAL, command=t.xview)
        t.configure(yscrollcommand=vb.set, xscrollcommand=hb.set)
        hb.pack(side=tk.BOTTOM, fill=tk.X)
        vb.pack(side=tk.RIGHT, fill=tk.Y)
        t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        style.fit_headings(t)
        t.tips = style.HeadingTips(t, {}, cells=True)
        return t

    # ---- what is shown
    @property
    def batch(self):
        return self.list[self.at] if 0 <= self.at < len(self.list) else None

    def open(self, batches: list, message: str = ""):
        self.list, self.at, self.n_saved, self.last = list(batches), 0, 0, None
        self.keep_var.set(False)
        self.show()
        self.say(message)
        self.frame.tkraise()
        self.app.set_status(f"{plural(len(batches), 'setting')} to go through. Nothing is saved yet.")

    def say(self, text: str):
        from flux_app import set_msg
        set_msg(self.msg_var, self.msg, text)

    def show(self):
        b = self.batch
        if b is None:
            return
        self.head_var.set("What will change")
        self.where_var.set(f"{b.words}. Nothing is saved yet.")
        rest = self.list[self.at + 1:]
        self.step_var.set((f"{self.at + 1} of {len(self.list)}. " + (
            "Next: " + ", ".join(x.words for x in rest) + "." if rest else "This is the last one.")
            + " Each one is saved on its own.") if len(self.list) > 1 else "")
        tr = self.table
        tr.delete(*tr.get_children())
        groups: dict = {}
        for r in b.table():
            key = r["filter"]
            if key not in groups:
                groups[key] = tr.insert("", "end", text=systems.filter_words(key) if key else "Between frames",
                                        open=True, tags=("band",))
            unit = r["unit"].split(" (")[0]                  # "mag (1 e⁻/s)": the plain unit is enough here
            unit = f" ({unit})" if unit else ""
            typed = " (typed)" if r["now"] and r["now"].get("source") == "user" else ""
            tr.insert(groups[key], "end", text=r["label"] + unit,
                      values=(learn.value_words(r["now"], r["nd"]) + typed, learn.value_words(r["new"], r["nd"]),
                              learn.change_words(r), learn.nights_words(r)))
        sel = self.nights.selection()
        keep = self.night_rows.get(sel[0]) if sel else None
        self.nights.delete(*self.nights.get_children())
        self.night_rows = {}
        res = b.results()
        out = {learn._norm(p) for p in b.left_out}
        for d in sorted(b._new_sets(), key=lambda d: (d.night, d.target), reverse=True):
            p = learn._norm(d.path)
            r = res.get(p)
            words = "left out: stays waiting" if p in out else (
                display.text(b.night_words(r)) if r is not None else
                "an older log of a night that is there too")
            iid = self.nights.insert("", "end", text=" " + d.target, image=self.page.boxes[p not in out, self.working],
                                     values=(display.day(d.night), d.band, words))
            self.night_rows[iid] = d
            if d is keep:
                self.nights.selection_set(iid)
        if b.typed():
            self.keep_box.pack(anchor="w", pady=(0, px(self.app, 6)), before=self.after_head)
        else:
            self.keep_box.pack_forget()
        found = b.findings()
        short = b.short() if b.summary is not None else 0
        if short:
            found.insert(0, ("warn", f"⚠ {plural(short, 'night')} behind the numbers now cannot be found any more, so the "
                                     "new numbers would rest on fewer nights. If on-sky logs were moved, deleted or damaged, "
                                     f"put them back in {sp.onsky_dir(make=False)} first."))
        if found:
            self.find_var.set(display.text("\n".join(t for _k, t in found)))
            self.find.configure(style="Warn.TLabel" if any(k == "warn" for k, _t in found) else "Card.TLabel")
            self.find.pack(anchor="w", fill=tk.X, pady=(px(self.app, 6), 0), before=self.pane)
        else:
            self.find.pack_forget()
        self.after_var.set(self.after_words(b))
        self._buttons()

    def after_words(self, b) -> str:
        what = ("This new system joins the Systems page." if b.new_system else
                "These nights leave Add data and show under Systems.")
        lim, rec = sp.camera_value(b._camera(b.camera_id), "linear_limit_adu")
        cam = (f" The linear limit SHOBS-P uses stays {lim:,.0f} ADU: only a bench run or your own value changes it."
               if lim is not None and b.camera_doc is None else
               " The camera's starting numbers come from the headers until a bench run measures them."
               if b.camera_doc is not None else "")
        old = " The old numbers are kept, and Roll back brings them back." if b.old else ""
        return f"{what} SHOBS-SCHED uses the new sky numbers for exposures and S/N.{cam}{old}"

    def _buttons(self):
        b = self.batch
        ok = b is not None and b.summary is not None and bool(b.table()) and not b.saved and not self.working
        self.save_btn.configure(state="normal" if ok else "disabled")
        for w in (self.back_btn, self.skip_btn):
            w.configure(state="disabled" if self.working else "normal")
        sel = self.nights.selection()
        d = self.night_rows.get(sel[0]) if sel else None
        can = d is not None and b is not None and learn._norm(d.path) in b.results()
        self.look_btn.configure(state="normal" if can and not self.working else "disabled")

    def _click(self, e):
        if "image" in str(self.nights.identify_element(e.x, e.y)):
            self._toggle(self.nights.identify_row(e.y))

    def _toggle(self, iid):
        d, b = self.night_rows.get(iid), self.batch
        if d is None or b is None or self.working:
            return
        b.tick(d.path, learn._norm(d.path) in {learn._norm(p) for p in b.left_out})
        self.working = True
        self.show()

        def done(_got, exc):
            self.working = False
            if self.batch is not b:                    # another list was opened meanwhile
                self._buttons()
                return
            if exc is not None:
                b.summary = None
                self.say(f"✖ The numbers could not be worked out again: {exc}.")
            elif b.summary is None:
                self.say("No night is ticked, so there is nothing to save.")
            else:
                self.say("")
            self.show()
        self.app.jobs.run(lambda step: b.learn(step), done, "Working the numbers out again")

    def look(self):
        sel, b = self.nights.selection(), self.batch
        d = self.night_rows.get(sel[0]) if sel else None
        r = b.results().get(learn._norm(d.path)) if d is not None and b else None
        if r is not None:
            self.look_dialog = NightWindow(self.app, b.summary, r, b.lines if b.extra else [])

    # ---- saving and going on
    def save(self):
        b = self.batch
        if b is None or b.summary is None or self.working:
            return
        short = b.short()
        if short and not self.app.testing and not messagebox.askyesno(
                settings.APP_NAME, f"{plural(short, 'night')} behind the numbers now cannot be found any more.\n\nSave anyway, "
                "on fewer nights? The old numbers are kept as an earlier revision.", default="no", icon="warning",
                parent=self.app):
            return
        self.working = True
        self.show()
        keep = bool(self.keep_var.get()) and bool(b.typed())

        def done(got, exc):
            self.working = False
            if b.tel_row is not None:
                learn.keep_telescope(self.app.prefs, b.tel_row)
                settings.save(self.app.prefs)
            if self.batch is not b:                    # another list was opened meanwhile: it stays as it is
                self.app.set_status(f"✔ {b.words} saved." if exc is None else f"⚠ {b.words}: {exc}.")
                self._buttons()
                return
            if exc is not None:
                self.say(f"{'⚠' if b.saved else '✖'} {str(exc)[:1].upper()}{str(exc)[1:]}.")
                self.app.set_status("⚠ Saved, with a problem." if b.saved else "✖ Not saved.")
                self._buttons()
                if b.saved:
                    self.last = b
                return
            self.n_saved += got["nights"]
            self.last = b
            self.keep_var.set(False)
            self.next(f"✔ {b.words} saved.")
        self.app.jobs.run(lambda _step: b.save(keep), done, "Saving")

    def skip(self):
        self.next("")

    def next(self, message: str):
        self.at += 1
        if self.at >= len(self.list):
            self.page.finished(self.n_saved, self.last)
            return
        self.show()
        self.say(message)


# ---- the windows -----------------------------------------------------------------------------------------------------

class NewSystemDialog(tk.Toplevel):
    """A telescope + camera FLUX has nothing saved for: new (its boxes filled from the headers), or the same as one it
    has. ask() waits and returns ("new", learn.NewSystem), ("same", System), ("out", None) or ("cancel", None)."""

    def __init__(self, app, system, nights: list, all_systems: list, known: dict | None = None):
        super().__init__(app)
        self.app, self.system, self.all = app, system, all_systems
        self.saved = saved = [s for s in all_systems if s.known and s is not system]
        self.answer = ("cancel", None)
        self.title("New system")
        self.configure(bg=style.CARD)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        body = ttk.Frame(self, style="Card.TFrame", padding=px(app, 16))
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text=system.name, style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"FLUX does not know this telescope yet. The boxes are filled from the headers of the "
                             f"{plural(len(nights), 'night')} you ticked; change any of them.", style="Hint.TLabel",
                  wraplength=px(app, 620), justify=tk.LEFT).pack(anchor="w")
        self.what = tk.StringVar(value="new")
        ttk.Radiobutton(body, text="This is a new system", value="new", variable=self.what, style="Card.TRadiobutton",
                        command=self._show).pack(anchor="w", pady=(px(app, 10), 0))
        ttk.Radiobutton(body, text="It is the same as one I have", value="same", variable=self.what,
                        style="Card.TRadiobutton", command=self._show, state="normal" if saved else "disabled").pack(
            anchor="w", pady=(px(app, 4), px(app, 8)))
        self.new_box = ttk.Frame(body, style="Card.TFrame")
        self.same_box = ttk.Frame(body, style="Card.TFrame")
        self._new_boxes(nights, known)
        ttk.Label(self.same_box, text="Same as", style="Card.TLabel").pack(anchor="w")
        self.same = ttk.Combobox(self.same_box, state="readonly", width=46, values=[s.name for s in saved])
        self.same.pack(anchor="w")
        if saved:
            self.same.current(0)
        ttk.Label(self.same_box, text="Its nights go to that system from now on, under their own gain, offset and "
                                      "binning. Use this when a driver changed the camera's name: FLUX remembers both.",
                  style="Hint.TLabel", wraplength=px(app, 560), justify=tk.LEFT).pack(anchor="w", pady=px(app, 6))
        self.msg_var = tk.StringVar()
        self.msg = ttk.Label(body, textvariable=self.msg_var, style="Card.TLabel", wraplength=px(app, 620))
        self.msg.pack(side=tk.BOTTOM, anchor="w", fill=tk.X)
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 12), 0))
        self.ok_btn = style.green_button(btns, "Looks right, read its nights", self.ok)
        self.ok_btn.pack(side=tk.LEFT)
        ttk.Button(btns, text="Leave this one out", command=self.leave_out).pack(side=tk.LEFT, padx=px(app, 8))
        ttk.Button(btns, text="Cancel", command=self.cancel).pack(side=tk.LEFT)
        self.bind("<Escape>", lambda _e: self.cancel())
        self._show()

    def _new_boxes(self, nights, known):
        app, f = self.app, self.new_box
        n = nights[0]
        s = n.setup
        lco = lco_header.is_lco_camera_id(n.camera_id)
        own = sky_words.shobs_p_telescope()
        tel = systems.telescope_for(n, self.all, own)
        if tel.get("yours") and own.get("name") and sp.slug(own["name"]) == sp.slug(tel["name"]):
            tel = {**own, **{k: v for k, v in tel.items() if v is not None}}      # your site goes with your telescope
        kept = sky_words.tel_entry(app.prefs.get("sky_telescopes"), n.camera_id, n.focal) or {}
        known = known or {}

        def first(key, *more):
            return next((d[key] for d in (kept, known, *more, tel) if d.get(key) not in (None, "")), None)
        aperture = first("aperture_mm") or (lco_header.DELTARHO_MM if lco and n.camera.startswith("sq") else None)
        self.elevation = first("elevation_m")
        self.vars = {}
        scope = first("name") or (n.telescop if lco or systems.is_mobs(n.telescop) else "")
        head = {"name": self.system.name, "telescope": scope, "aperture": aperture, "focal": round(n.focal) if n.focal else None,
                "camera": n.instrume or n.camera, "pixel": s.get("pixel_um"), "elevation": self.elevation}
        for i, (key, words) in enumerate((("name", "Name in SHOBS-FLUX"),
                                          ("telescope", "Telescope (as in SHOBS-SCHED)"), ("aperture", "Aperture (mm)"), ("focal", "Focal length (mm)"),
                                          ("camera", "Camera"), ("pixel", "Pixel size (µm)"),
                                          ("elevation", "Site elevation (m)"))):
            v = tk.StringVar(value="" if head[key] is None else (str(head[key]) if isinstance(head[key], str)
                                                                 else f"{head[key]:g}"))
            self.vars[key] = v
            cell = ttk.Frame(f, style="Card.TFrame")
            cell.grid(row=i // 3, column=i % 3, sticky="w", padx=(0, px(app, 16)), pady=(0, px(app, 8)))
            ttk.Label(cell, text=words, style="Card.TLabel").pack(anchor="w")
            ttk.Entry(cell, textvariable=v, width=26, state="readonly" if key == "camera" else "normal").pack(anchor="w")
        settings_ = sorted({systems.setting_words(x.camera_id) for x in nights})
        ttk.Label(f, text="Starting camera numbers", style="Section.TLabel").grid(row=3, column=0, columnspan=3,
                                                                                  sticky="w")
        ttk.Label(f, text="; ".join(settings_), style="Hint.TLabel").grid(row=4, column=0, columnspan=3, sticky="w")
        gain = sp._finite(s.get("e_per_adu_header"))
        many = len(settings_) > 1                       # each gain setting has its own numbers: none is typed for all
        for i, (key, words, value, how) in enumerate((
                ("gain", "Gain (e⁻/ADU)", gain, "from the header" if gain else "type it, or measure it from flat pairs"),
                ("read_noise", "Read noise (e⁻)", None, "type it, or measure it from bias pairs"),
                ("limit", "Linear limit (ADU)", None, "type it, or measure it from flat pairs"))):
            v = tk.StringVar(value="" if value is None or many else f"{value:g}")
            self.vars[key] = v
            ttk.Label(f, text=words, style="Card.TLabel").grid(row=5 + i, column=0, sticky="w", pady=px(app, 2))
            ttk.Entry(f, textvariable=v, width=14, state="disabled" if many else "normal").grid(row=5 + i, column=1,
                                                                                                sticky="w")
            ttk.Label(f, text="each setting takes its header's" if many else how, style="Hint.TLabel").grid(
                row=5 + i, column=2, sticky="w")
        self.header_gain = gain
        ttk.Label(f, text="Blanks are fine. Nothing is kept until you save its nights on the next screen. The site "
                          "elevation is for scintillation; it is never stored in a profile.", style="Hint.TLabel",
                  wraplength=px(app, 620), justify=tk.LEFT).grid(row=8, column=0, columnspan=3, sticky="w",
                                                                 pady=(px(app, 6), 0))

    def _show(self):
        new = self.what.get() == "new"
        (self.same_box if new else self.new_box).pack_forget()
        (self.new_box if new else self.same_box).pack(anchor="w", fill=tk.X)
        self.ok_btn.configure(text="Looks right, read its nights" if new else "Use that system")

    def ask(self):
        if not self.app.testing:
            self.grab_set()
        self.app.wait_window(self)
        return self.answer

    def ok(self):
        if self.what.get() == "same":
            if self.same.current() < 0:
                return
            self.answer = ("same", self.saved[self.same.current()])
            return self.destroy()
        from flux_app import set_msg
        v = {k: x.get() for k, x in self.vars.items()}
        try:
            if not v["name"].strip():
                raise ValueError("the system needs a name")
            if any(x is not self.system and x.name.casefold() == v["name"].strip().casefold() for x in self.all):
                raise ValueError(f"another system is already called {v['name'].strip()}. Choose another name, or say it is "
                                 "the same as that one")
            if not v["telescope"].strip():
                raise ValueError("the telescope needs a name (the one in SHOBS-SCHED's Setup, when it is yours)")
            gain = number(v["gain"], "Gain", 0)
            box = learn.NewSystem(
                name=v["name"].strip(), telescope=v["telescope"].strip(), aperture_mm=number(v["aperture"], "Aperture", 0),
                focal_mm=number(v["focal"], "Focal length", 0), camera=v["camera"],
                pixel_um=number(v["pixel"], "Pixel size", 0), read_noise=number(v["read_noise"], "Read noise", 0),
                linear_limit=number(v["limit"], "Linear limit", 0), elevation_m=number(v["elevation"], "Site elevation"),
                gain=None if gain is None or (self.header_gain and f"{self.header_gain:g}" == f"{gain:g}") else gain)
        except ValueError as exc:
            set_msg(self.msg_var, self.msg, f"⚠ {exc}.")
            return
        self.answer = ("new", box)
        self.destroy()

    def leave_out(self):
        self.answer = ("out", None)
        self.destroy()

    def cancel(self):
        self.answer = ("cancel", None)
        self.destroy()


class NightWindow(tk.Toplevel):
    """Look at this night…: what FLUX found in one night, and its pictures."""

    def __init__(self, app, summary, result, folder_lines=()):
        super().__init__(app)
        self.app, self.result = app, result
        self.title(f"{settings.APP_NAME}: {result.ds.target}, {display.day(result.ds.night)}")
        self.configure(bg=style.CARD)
        self.transient(app)
        self.geometry(f"{int(app.winfo_width() * 0.85) or 1000}x{int(app.winfo_height() * 0.85) or 700}")
        body = ttk.Frame(self, style="Card.TFrame", padding=px(app, 12))
        body.pack(fill=tk.BOTH, expand=True)
        bar = ttk.Frame(body, style="Card.TFrame")
        bar.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 8), 0))
        ttk.Button(bar, text="Close", command=self.destroy).pack(side=tk.RIGHT)
        self.text = tk.Text(body, wrap="word", font=style.font(10), background="#ffffff", foreground=style.TEXT,
                            relief="flat", width=46, padx=px(app, 6), pady=px(app, 4), cursor="arrow")
        self.text.pack(side=tk.RIGHT, fill=tk.Y)
        for tag, color in (("bad", style.BAD), ("ok", style.OK), ("info", style.TEXT)):
            self.text.tag_configure(tag, foreground=color, spacing1=px(app, 4))
        self.text.tag_configure("warn", foreground=style.WARN_FG, background=style.WARN_BG, spacing1=px(app, 4))
        order = {"bad": 0, "warn": 1, "ok": 2, "info": 3}
        for kind, line in sorted(list(folder_lines) + list(result.lines), key=lambda kl: order.get(kl[0], 3)):
            self.text.insert("end", display.text(line) + "\n", (kind,))
        self.text.configure(state="disabled")
        pic = ttk.Frame(body, style="Card.TFrame")
        pic.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        import sky_plots
        self.fig = Figure(figsize=(7, 5), dpi=100)
        canvas = FigureCanvasTkAgg(self.fig, master=pic)
        w = canvas.get_tk_widget()
        w.configure(width=px(app, 300), height=px(app, 200))
        w.pack(fill=tk.BOTH, expand=True)
        sky_plots.draw(self.fig, summary, result)
        canvas.draw_idle()
        self.bind("<Escape>", lambda _e: self.destroy())
