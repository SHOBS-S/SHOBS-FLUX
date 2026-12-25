"""Spec curves…: look at, type, import and export a camera's manufacturer curves (the spec file).

A spec file (format v1, ~/.shobs/specs/<model>.json) holds what the maker's charts say against the gain setting
(gain in e⁻/ADU, read noise, full well, dynamic range) and the dark current against the sensor temperature. FLUX
uses it for values nothing has measured yet ('spec' in the source column) and draws it under the measured points.

The dialog lists your spec files and the ones FLUX ships with, and draws everything the picked one holds at once: the five
curves and the QE, with what you measured on them (1.4.0, John 24 Dec 2026). Edit points… opens the numbers behind one
curve to add, change or delete by hand; then Save. A built-in spec you change is saved as your own copy, which FLUX then
uses in its place. Import… takes a spec file someone shares (it is checked first); Export… writes the one on screen to a
file to share. Two points at the same gain setting make a jump (a camera switching to its high-conversion-gain mode): the
second one applies from that setting up."""
from __future__ import annotations

import copy
import math
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import settings
import shobs_profile as sp
import style
from style import px

CURVES = (("gain_e_per_adu", "Gain (e⁻ per camera ADU) by gain setting", "Gain setting", "e⁻ per camera ADU", True),
          ("read_noise_e", "Read noise (e⁻) by gain setting", "Gain setting", "e⁻", False),
          ("full_well_e", "Full well (e⁻) by gain setting", "Gain setting", "e⁻", True),
          ("dynamic_range_stops", "Dynamic range (stops) by gain setting", "Gain setting", "stops", False),
          ("dark", "Dark current (e⁻/px/s) by sensor temperature", "Sensor temperature (°C)", "e⁻/px/s", True))
CURVE_BY_WORD = {w: (k, xl, unit, pos) for k, w, xl, unit, pos in CURVES}


def builtin_dir() -> str:
    import instrument
    return instrument.BUILTIN_SPECS


def _same(a: dict, b: dict) -> bool:
    """Two spec files with the same content, whenever they were saved."""
    book = ("revision", "created", "updated", "written_by", "edited", "edited_by")
    return {k: v for k, v in a.items() if k not in book} == {k: v for k, v in b.items() if k not in book}


def list_specs() -> list[tuple[str, str, dict]]:
    """[(label, path, doc)]: your spec files first, then the built-in ones (a built-in one you have your own copy of
    says so). A copy that says just what the built-in one says is listed once, as built in."""
    out = []
    mine = {}
    for path in sp.list_profiles("specs"):
        try:
            doc = sp.load(path)
        except sp.ProfileError:
            continue
        if doc.get("format") != sp.SPEC_FORMAT:
            continue
        sid = doc.get("spec_id") or sp.slug(doc.get("model"))
        mine[sid] = (path, doc)
        out.append((f"{doc.get('model') or sid} (yours)", path, doc))
    d = builtin_dir()
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if not name.endswith(".json"):
                continue
            path = os.path.join(d, name)
            try:
                doc = sp.load(path)
            except sp.ProfileError:
                continue
            sid = doc.get("spec_id") or sp.slug(doc.get("model"))
            if sid in mine and _same(mine[sid][1], doc):
                at = next(i for i, x in enumerate(out) if x[1] == mine[sid][0])
                out[at] = (f"{doc.get('model') or sid} (built in)", *out[at][1:])
                continue
            word = "built in; your copy is used" if sid in mine else "built in"
            out.append((f"{doc.get('model') or sid} ({word})", path, doc))
    return out


def get_points(doc: dict, key: str) -> list:
    if key == "dark":
        return list(((doc.get("dark_current_curve") or {}).get("points")) or [])
    return list((doc.get("curves") or {}).get(key) or [])


def set_points(doc: dict, key: str, pts: list) -> None:
    pts = [[_num(x), _num(y)] for x, y in pts]
    if key == "dark":
        dc = doc.get("dark_current_curve") if isinstance(doc.get("dark_current_curve"), dict) else {}
        dc.setdefault("x", "sensor_temp_c")
        dc.setdefault("unit", "e-/px/s")
        dc["points"] = pts
        doc["dark_current_curve"] = dc
    else:
        cv = doc.get("curves") if isinstance(doc.get("curves"), dict) else {}
        cv.setdefault("x", "gain_setting")
        if pts:
            cv[key] = pts
        else:
            cv.pop(key, None)
        doc["curves"] = cv


def _num(v):
    f = float(v)
    return int(f) if f == int(f) and abs(f) < 1e6 else f


def new_spec(model: str, instrume: str | None = None) -> dict:
    return {"format": sp.SPEC_FORMAT, "format_version": sp.FORMAT_VERSION, "spec_id": sp.slug(model),
            "model": model, "matches_instrume": [m for m in dict.fromkeys([instrume or model, model]) if m],
            "source": "typed by hand from the maker's charts", "entered": sp.now_iso()[:10],
            "curves": {"x": "gain_setting"},
            "dark_current_curve": {"x": "sensor_temp_c", "unit": "e-/px/s", "points": []}}


def check_spec(doc: dict) -> list[str]:
    """Plain-words problems with a spec ([] = fine): format, curves of [x, y] numbers, positive values on the
    log-scale curves."""
    probs = list(sp.validate(doc))
    if doc.get("format") != sp.SPEC_FORMAT:
        return probs or ["it is not a camera spec file"]
    if not str(doc.get("model") or "").strip():
        probs.append("it has no model name")
    for key in ("matches_instrume", "matches_sensor"):
        if key in doc and not (isinstance(doc[key], list) and all(isinstance(m, str) for m in doc[key])):
            probs.append(f"{key} is not a list of names")
    for key, word, _xl, _u, positive in CURVES:
        for p in get_points(doc, key):
            if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(sp._finite(v) is not None for v in p)):
                probs.append(f"{word}: a point is not two numbers")
                break
            if positive and float(p[1]) <= 0:
                probs.append(f"{word}: values must be above zero")
                break
    return probs


class SpecDialog(tk.Toplevel):
    def __init__(self, app, select_instrume: str | None = None):
        super().__init__(app)
        self.app = app
        self.title("Spec curves")
        self.configure(bg=style.CARD)
        self.transient(app)
        self.doc = None              # the spec on screen (a copy, edited in memory until Save)
        self.path = None
        self.dirty = False
        self.on_screen = ""          # the pulldown's words for it
        body = ttk.Frame(self, style="Card.TFrame", padding=px(app, 14))
        body.pack(fill=tk.BOTH, expand=True)

        top = ttk.Frame(body, style="Card.TFrame")
        top.pack(fill=tk.X)
        ttk.Label(top, text="Spec", style="Card.TLabel").pack(side=tk.LEFT)
        self.pick_var = tk.StringVar()
        self.pick = ttk.Combobox(top, textvariable=self.pick_var, state="readonly", width=52)
        self.pick.pack(side=tk.LEFT, padx=px(app, 8))
        self.pick.bind("<<ComboboxSelected>>", lambda _e: self.choose())
        ttk.Button(top, text="Edit points…", command=self.edit_points).pack(side=tk.LEFT, padx=(0, px(app, 6)))
        ttk.Button(top, text="New…", command=self.new).pack(side=tk.LEFT)
        ttk.Button(top, text="Import…", command=self.import_file).pack(side=tk.LEFT, padx=(px(app, 6), 0))
        ttk.Button(top, text="Export…", command=self.export_file).pack(side=tk.LEFT, padx=(px(app, 6), 0))

        meta = ttk.Frame(body, style="Card.TFrame")
        meta.pack(fill=tk.X, pady=(px(app, 8), 0))
        meta.columnconfigure(1, weight=1)
        self.model_var, self.match_var, self.source_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for i, (label, var, hint) in enumerate((
                ("Model", self.model_var, ""),
                ("Cameras it fits", self.match_var, "INSTRUME names, separated by commas"),
                ("Where the numbers come from", self.source_var, ""))):
            ttk.Label(meta, text=label, style="Card.TLabel").grid(row=i, column=0, sticky="w", pady=px(app, 2))
            e = ttk.Entry(meta, textvariable=var)
            e.grid(row=i, column=1, sticky="we", padx=px(app, 8), pady=px(app, 2))
            var.trace_add("write", lambda *_a: self._meta_changed())
            if hint:
                ttk.Label(meta, text=hint, style="Hint.TLabel").grid(row=i, column=2, sticky="w")

        self.curve_var = tk.StringVar(value=CURVES[0][1])           # the curve Edit points… has open
        self.x_var, self.y_var = tk.StringVar(), tk.StringVar()
        self.editor = None
        self.msg_var = tk.StringVar()
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        self.fig = Figure(figsize=(11, 6), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=body)

        btns = ttk.Frame(body, style="Card.TFrame")
        btns.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(app, 10), 0))
        self.canvas.mpl_connect("resize_event", lambda _e: self._fit())
        w = self.canvas.get_tk_widget()
        w.configure(width=px(app, 500), height=px(app, 300))           # the window's own size decides
        w.pack(fill=tk.BOTH, expand=True, pady=(px(app, 8), 0))
        self.msg = ttk.Label(btns, textvariable=self.msg_var, style="Card.TLabel")
        self.msg.pack(side=tk.LEFT)
        ttk.Button(btns, text="Close", command=self.close).pack(side=tk.RIGHT)
        self.save_btn = style.green_button(btns, "Save", self.save)
        self.save_btn.pack(side=tk.RIGHT, padx=(0, px(app, 8)))
        self.protocol("WM_DELETE_WINDOW", self.close)
        wide = min(px(app, 1240), int(self.winfo_screenwidth() * 0.95))
        high = min(px(app, 820), int(self.winfo_screenheight() * 0.86))
        self.geometry(f"{wide}x{high}+{max(0, (self.winfo_screenwidth() - wide) // 2)}"
                      f"+{max(0, (self.winfo_screenheight() - high) // 3)}")
        self.update_idletasks()                                         # every button of the top row stays in the window
        self.minsize(min(wide, max(px(app, 860), top.winfo_reqwidth() + 2 * px(app, 14))), min(high, px(app, 560)))
        self.refresh(select_instrume=select_instrume)

    def _fit(self):
        import spec_plots
        if len(self.fig.axes) > 1:
            spec_plots.fit_all(self.fig)
            self.canvas.draw_idle()

    # ---- the list
    def refresh(self, select_path: str | None = None, select_instrume: str | None = None):
        self.items = list_specs()
        labels = [lab for lab, _p, _d in self.items]
        self.pick.configure(values=labels)
        pick = None
        if select_path:
            pick = next((lab for lab, p, _d in self.items if os.path.normcase(p) == os.path.normcase(select_path)),
                        None)
        if pick is None and select_instrume:
            want = sp.slug(select_instrume)
            import instrument
            found = (instrument.find_spec(select_instrume) or {}).get("spec_id")
            pick = next((lab for lab, _p, d in self.items if (found and d.get("spec_id") == found) or
                         any(sp.slug(m) == want for m in d.get("matches_instrume") or [])), None)
        if pick is None and labels:
            pick = self.pick_var.get() if self.pick_var.get() in labels else labels[0]
        self.pick_var.set(pick or "")
        self.choose(force=True)

    def _say(self, text):
        import display                                 # 1.3.0 (Fable F130-36): the Dates / Temperatures choice
        text = display.live(text) if text else text
        self.msg_var.set(text or "")
        ed = self.editor
        for label in (self.msg, ed.msg if ed is not None else None):
            try:
                if label is not None:
                    label.configure(style=style.status_style(style.kind_of(text)) if text else "Card.TLabel")
            except tk.TclError:
                pass

    def _ask_discard(self) -> bool:
        if not self.dirty or self.app.testing:
            return True
        return messagebox.askyesno("Spec curves", "Leave the changes on screen unsaved?", parent=self)

    def choose(self, force: bool = False):
        item = next(((p, d) for lab, p, d in self.items if lab == self.pick_var.get()), None)
        if not force and not self._ask_discard():
            self.pick_var.set(self.on_screen)                 # the pulldown names the spec that is still on screen
            return
        self.on_screen = self.pick_var.get()
        self.doc = copy.deepcopy(item[1]) if item else None
        self.path = item[0] if item else None
        self.dirty = False
        self._loading = True
        d = self.doc or {}
        self.model_var.set(d.get("model") or "")
        self.match_var.set(", ".join(d.get("matches_instrume") or []))
        self.source_var.set(d.get("source") or "")
        self._loading = False
        self.dirty = False
        self.show_curve()
        if self.doc is None:
            self._say("No spec files yet. New… types one from the maker's charts; Import… takes a shared one.")

    def _meta_changed(self):
        if getattr(self, "_loading", False) or self.doc is None:
            return
        self.doc["model"] = self.model_var.get().strip()
        self.doc["matches_instrume"] = [m.strip() for m in self.match_var.get().split(",") if m.strip()]
        self.doc["source"] = self.source_var.get().strip()
        self.dirty = True

    # ---- one curve
    @property
    def curve_key(self):
        return CURVE_BY_WORD.get(self.curve_var.get(), CURVE_BY_WORD[CURVES[0][1]])

    def show_curve(self):
        """The plots, and the numbers in Edit points… when it is open."""
        ed = self.editor
        if ed is not None and ed.winfo_exists():
            ed.fill()
        self.draw()

    def edit_points(self):
        """The window with one curve's numbers."""
        if self.doc is None:
            self._say("⚠ Pick or make a spec first (New…).")
            return
        if self.editor is not None and self.editor.winfo_exists():
            self.editor.lift()
        else:
            self.editor = PointsWindow(self)

    def draw(self):
        import spec_plots
        got = {}
        if self.doc is not None:
            try:
                got = spec_plots.gather(self.doc, (self.doc.get("matches_instrume") or [None])[0])
            except Exception:
                got = {}
        spec_plots.draw_all(self.fig, self.doc, got, [(k, w.split(" by ")[0], xl, pos) for k, w, xl, _u, pos in CURVES])
        self.canvas.draw_idle()

    def _points(self) -> list:
        key = self.curve_key[0]
        return get_points(self.doc, key) if self.doc is not None else []

    def _read_xy(self):
        try:
            x = float(self.x_var.get().replace(",", ""))
            y = float(self.y_var.get().replace(",", ""))
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError
        except ValueError:
            self._say("✖ Type two numbers: the setting (or temperature) and the value.")
            return None
        if self.curve_key[3] and y <= 0:
            self._say("✖ This curve's values must be above zero.")
            return None
        return x, y

    def _put(self, pts):
        pts = sorted(pts, key=lambda p: float(p[0]))       # stable: two points at one x keep their order
        set_points(self.doc, self.curve_key[0], pts)
        self.dirty = True
        self.show_curve()

    def _selected(self) -> tuple:
        ed = self.editor
        return ed.tree.selection() if ed is not None and ed.winfo_exists() else ()

    def _fill_entries(self):
        sel = self._selected()
        if sel:
            x, y = self._points()[int(sel[0])]
            self.x_var.set(f"{x:g}")
            self.y_var.set(f"{y:g}")

    def add_point(self, x=None, y=None):
        if self.doc is None:
            self._say("⚠ Pick or make a spec first (New…).")
            return
        if x is None:
            xy = self._read_xy()
            if xy is None:
                return
            x, y = xy
        self._put(self._points() + [[x, y]])
        self._say(f"Added {x:g}, {y:g}: not saved yet.")

    def change_point(self):
        sel = self._selected()
        if not sel or self.doc is None:
            self._say("⚠ Pick a point in the list first.")
            return
        xy = self._read_xy()
        if xy is None:
            return
        pts = self._points()
        pts[int(sel[0])] = list(xy)
        self._put(pts)
        self._say("Changed: not saved yet.")

    def delete_point(self):
        sel = self._selected()
        if not sel or self.doc is None:
            self._say("⚠ Pick a point in the list first.")
            return
        pts = self._points()
        del pts[int(sel[0])]
        self._put(pts)
        self._say("Deleted: not saved yet.")

    # ---- files
    def save(self):
        if self.doc is None:
            return
        doc = self.doc
        doc.setdefault("spec_id", sp.slug(doc.get("model")))
        probs = check_spec(doc)
        if probs:
            self._say("✖ Not saved: " + "; ".join(probs[:3]) + ".")
            return
        builtin = self.path and os.path.normcase(os.path.dirname(os.path.abspath(self.path))) == \
            os.path.normcase(os.path.abspath(builtin_dir()))
        target = sp.profile_path("specs", doc["spec_id"], make=False)
        mine = self.path and os.path.normcase(os.path.abspath(self.path)) == os.path.normcase(os.path.abspath(target))
        if os.path.exists(target) and not mine and not self.app.testing:
            if not messagebox.askyesno("Spec curves", f"You already have a spec file for “{doc.get('model')}” "
                                       f"({os.path.basename(target)}). Replace it? (The old one is kept in the "
                                       "history folder.)", parent=self):
                return
        before = next((d for _l, p, d in self.items if p == self.path), None) if builtin or mine else None
        if before is not None and _same(before, doc):
            self.dirty = False
            self._say("Nothing was changed, so there is nothing to save.")
            return
        kept = os.path.exists(target)
        doc["edited"] = sp.now_iso()[:10]
        doc["edited_by"] = settings.WRITTEN_BY
        try:
            path = sp.save_profile(doc, settings.WRITTEN_BY)
        except (sp.ProfileError, OSError) as exc:
            self._say(f"✖ Not saved ({exc}).")
            return
        settings.log(f"spec saved to {path}")
        import instrument
        for pid in instrument.refill_saved(settings.WRITTEN_BY):
            settings.log(f"camera profile {pid}: the maker's numbers put in place of guesses")
        self.dirty = False
        self.refresh(select_path=path)
        self._say("✔ Saved as your own copy: FLUX uses it in place of the built-in one." if builtin else
                  "✔ Saved; the previous version is in the history folder." if kept else "✔ Saved.")

    def new(self, model: str | None = None):
        if not self._ask_discard():
            return
        if model is None:
            model = simpledialog.askstring("Spec curves", "The camera model (as the maker names it, e.g. "
                                           "“ZWO ASI533MC Pro (IMX533)”):", parent=self)
        if not model or not model.strip():
            return
        inst = None
        for path in sp.list_profiles("cameras"):
            try:
                inst = (sp.load(path).get("camera") or {}).get("instrume") or inst
            except sp.ProfileError:
                continue
        self.doc = new_spec(model.strip(), None)
        self.path = None
        self.dirty = True
        self._loading = True
        self.model_var.set(self.doc["model"])
        self.match_var.set(", ".join(self.doc["matches_instrume"]))
        self.source_var.set(self.doc["source"])
        self._loading = False
        self.on_screen = ""
        self.pick_var.set("")
        self.show_curve()
        self.edit_points()
        self._say("New spec: add points curve by curve, check the cameras it fits"
                  + (f" (your camera says “{inst}”)" if inst else "") + ", then Save.")

    def import_file(self, path: str | None = None):
        if not self._ask_discard():
            return
        if path is None:
            path = filedialog.askopenfilename(parent=self, title="A SHOBS camera spec file",
                                              filetypes=[("SHOBS spec", "*.json")])
        if not path:
            return
        try:
            doc = sp.load(path)
        except sp.ProfileError as exc:
            self._say(f"✖ {os.path.basename(path)} cannot be used: {exc}.")
            return
        probs = check_spec(doc)
        if probs:
            self._say(f"✖ {os.path.basename(path)} cannot be used: " + "; ".join(probs[:3]) + ".")
            return
        doc.setdefault("spec_id", sp.slug(doc.get("model")))
        doc["imported"] = sp.now_iso()[:10]
        try:
            out = sp.save_profile(doc, settings.WRITTEN_BY)
        except (sp.ProfileError, OSError) as exc:
            self._say(f"✖ Not imported ({exc}).")
            return
        settings.log(f"spec imported from {path} to {out}")
        self.dirty = False
        self.refresh(select_path=out)
        self._say(f"✔ Imported {doc.get('model')}.")

    def export_file(self, path: str | None = None):
        if self.doc is None:
            return
        if path is None:
            path = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
                                                initialfile=f"{self.doc.get('spec_id') or sp.slug(self.doc.get('model'))}.json",
                                                filetypes=[("SHOBS spec", "*.json")])
        if not path:
            return
        probs = check_spec(self.doc)
        if probs:
            self._say("✖ Not exported: " + "; ".join(probs[:3]) + ".")
            return
        try:
            sp.write_json(path, self.doc)
        except OSError as exc:
            self._say(f"✖ Not exported ({exc.strerror or exc}).")
            return
        self._say(f"✔ Exported {os.path.basename(path)}.")

    def close(self):
        if self._ask_discard():
            self.destroy()


class PointsWindow(tk.Toplevel):
    """Edit points…: one curve's numbers in a list, to add, change or delete. The plots behind follow at once; the spec
    window's Save writes them."""

    def __init__(self, dlg: SpecDialog):
        super().__init__(dlg)
        self.dlg, app = dlg, dlg.app
        self.title("Edit points")
        self.configure(bg=style.CARD)
        self.transient(dlg)
        body = ttk.Frame(self, style="Card.TFrame", padding=px(app, 14))
        body.pack(fill=tk.BOTH, expand=True)
        box = ttk.Combobox(body, textvariable=dlg.curve_var, state="readonly", width=46, values=[w for _k, w, *_r in CURVES])
        box.pack(fill=tk.X)
        box.bind("<<ComboboxSelected>>", lambda _e: self.fill())
        tw = ttk.Frame(body, style="Card.TFrame")
        tw.pack(fill=tk.BOTH, expand=True, pady=(px(app, 8), 0))
        self.tree = ttk.Treeview(tw, columns=("x", "y"), show="headings", height=12, selectmode="browse")
        for c in ("x", "y"):
            self.tree.column(c, width=px(app, 160), anchor="e")
        sb = ttk.Scrollbar(tw, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: dlg._fill_entries())
        ed = ttk.Frame(body, style="Card.TFrame")
        ed.pack(fill=tk.X, pady=(px(app, 6), 0))
        self.x_label = ttk.Label(ed, style="Card.TLabel")
        self.x_label.grid(row=0, column=0, sticky="w")
        ttk.Entry(ed, textvariable=dlg.x_var, width=10).grid(row=0, column=1, padx=px(app, 4))
        self.y_label = ttk.Label(ed, style="Card.TLabel")
        self.y_label.grid(row=1, column=0, sticky="w")
        ttk.Entry(ed, textvariable=dlg.y_var, width=10).grid(row=1, column=1, padx=px(app, 4), pady=px(app, 2))
        ttk.Label(body, style="Hint.TLabel", wraplength=px(app, 330), justify=tk.LEFT,
                  text="Two points at the same gain setting make a jump (a camera switching to high conversion gain): the "
                       "second applies from there up. Save in the Spec curves window keeps your changes."
                  ).pack(anchor="w", pady=(px(app, 6), 0))
        self.msg = ttk.Label(body, textvariable=dlg.msg_var, style=str(dlg.msg.cget("style")) or "Card.TLabel",
                             wraplength=px(app, 330), justify=tk.LEFT)
        self.msg.pack(anchor="w", pady=(px(app, 6), 0))
        bb = ttk.Frame(body, style="Card.TFrame")
        bb.pack(fill=tk.X, pady=(px(app, 8), 0))
        ttk.Button(bb, text="Add", command=dlg.add_point).pack(side=tk.LEFT)
        ttk.Button(bb, text="Change", command=dlg.change_point).pack(side=tk.LEFT, padx=(px(app, 4), 0))
        ttk.Button(bb, text="Delete", command=dlg.delete_point).pack(side=tk.LEFT, padx=(px(app, 4), 0))
        ttk.Button(bb, text="Close", command=self.destroy).pack(side=tk.RIGHT, padx=(px(app, 24), 0))
        self.fill()

    def fill(self):
        dlg = self.dlg
        key, xl, unit, _pos = dlg.curve_key
        self.tree.heading("x", text="°C" if key == "dark" else xl)
        self.tree.heading("y", text=unit)
        self.x_label.configure(text=xl)
        self.y_label.configure(text=unit)
        self.tree.delete(*self.tree.get_children())
        for i, (x, y) in enumerate(dlg._points()):
            self.tree.insert("", "end", iid=str(i), values=(f"{x:g}", f"{y:g}"))
