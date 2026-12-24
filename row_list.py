"""A list whose lines carry real buttons (Systems and Add data, 1.4.0): a scrolled frame, a header bar, thin rules between
the lines. A Treeview cannot hold a button, and these two pages are "read the line, press its button"."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import style
from style import px

HEAD_BG, RULE = "#e7eef2", "#dbe5ea"


class RowList(ttk.Frame):
    """body: the frame the page fills (grid). The wheel scrolls it while the mouse is over it."""

    def __init__(self, app, parent):
        super().__init__(parent, style="Card.TFrame")
        self.app = app
        self.canvas = tk.Canvas(self, bg=style.CARD, highlightthickness=0, borderwidth=0)
        self.bar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._moved)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.body = ttk.Frame(self.canvas, style="Card.TFrame")
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self._size())
        self.canvas.bind("<Configure>", self._wide)
        self.wraps: list = []                        # (label, part of the width) wrapped as the list grows
        for w in (self.canvas, self.body):
            self._wheel(w)

    def clear(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.wraps = []

    def done(self):
        """After filling: the wheel works over every line, and Tab brings a button that is out of sight into view."""
        todo = [self.body]
        while todo:
            w = todo.pop()
            todo += w.winfo_children()
            self._wheel(w)
            if isinstance(w, ttk.Button):
                w.bind("<FocusIn>", self._show, add="+")
        self._wrap(self.canvas.winfo_width())
        self.body.update_idletasks()
        self._size()

    def _wheel(self, w):
        w.bind("<MouseWheel>", lambda e: self._scroll(-1 if e.delta > 0 else 1))
        w.bind("<Button-4>", lambda _e: self._scroll(-1))
        w.bind("<Button-5>", lambda _e: self._scroll(1))

    def _scroll(self, way):
        if self.bar.winfo_ismapped():
            self.canvas.yview_scroll(3 * way, "units")
        return "break"

    def _show(self, e):
        top, high = e.widget.winfo_rooty() - self.body.winfo_rooty(), e.widget.winfo_height()
        total, seen = max(1, self.body.winfo_height()), self.canvas.winfo_height()
        at = self.canvas.canvasy(0)
        if top < at or top + high > at + seen:
            self.canvas.yview_moveto(max(0, top - seen // 3) / total)

    def _wide(self, e):
        self.canvas.itemconfigure(self._win, width=e.width)
        self._wrap(e.width)

    def _wrap(self, width):
        for w, part in self.wraps:
            w.configure(wraplength=max(px(self.app, 90), int(width * part)))

    def _size(self):
        self.canvas.configure(scrollregion=(0, 0, self.body.winfo_reqwidth(), self.body.winfo_reqheight()),
                              yscrollincrement=px(self.app, 12))

    def _moved(self, a, b):
        self.bar.set(a, b)
        need = float(a) > 0 or float(b) < 1
        if need and not self.bar.winfo_ismapped():
            self.bar.pack(side=tk.RIGHT, fill=tk.Y, before=self.canvas)
        elif not need and self.bar.winfo_ismapped():
            self.bar.pack_forget()

    # ---- the pieces of a line
    def head(self, row: int, words: list):
        """The header bar over grid columns 0…; '' leaves a column blank."""
        s = lambda n: px(self.app, n)
        for c, t in enumerate(words):
            tk.Label(self.body, text=t, bg=HEAD_BG, fg=style.TEXT, font=style.font(9, "bold"), anchor="w", padx=s(12),
                     pady=s(6)).grid(row=row, column=c, sticky="nsew")

    def rule(self, row: int, columns: int):
        tk.Frame(self.body, bg=RULE, height=1).grid(row=row, column=0, columnspan=columns, sticky="ew")

    def label(self, parent, text: str, part: float = 0, **kw):
        w = ttk.Label(parent, text=text, style=kw.pop("style", "Card.TLabel"), justify=tk.LEFT, **kw)
        if part:
            self.wraps.append((w, part))
        return w
