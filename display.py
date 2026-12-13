"""How SHOBS-FLUX shows dates and temperatures (1.3.0, Fable FLUX-15, John 12 Dec 2026: "make it like the other apps").

Two display choices, as SHOBS-SCHED's Setup page has them (house rule 2):
  Dates          "dmy" Wed 04 Nov | "mdy" Wed Nov 04 | "iso" Wed 2026-11-04   (SCHED's sky.DATE_STYLES; default dmy)
  Temperatures   "C" | "F"                                                     (default C)

DISPLAY ONLY. Everything FLUX saves stays as before: dates ISO (2026-11-04), temperatures in °C (profiles, on-sky
logs, the run history, CSV files, the AIJ/EXOTIC/HOPS copy), so SHOBS-P, SHOBS-SCHED and SHOBS-DATA read them
unchanged. Month and day names are English whatever the computer's language. The DTG stamp on exported plots and the
report ("061530Z Dec 26") is the suite's fixed stamp, as SHOBS-P's, and does not follow the choice.

A temperature is a point on the scale (−10 °C = 14 °F: × 1.8 + 32); a temperature DIFFERENCE is not (a change of
3 °C = 5.4 °F: × 1.8 only). Use temp() for the first, tdiff() for the second, and temps_in() only on text that was
saved in °C (a profile value's conditions or note), which knows the difference by the words in front of it.

The choice is module state, set once at start and whenever the Credits page changes it (set_choice); the pages read
it when they draw. Pure functions otherwise; no Tk."""
from __future__ import annotations

import re
from datetime import date, datetime

DATE_STYLES = {"dmy": "Wed 04 Nov", "mdy": "Wed Nov 04", "iso": "Wed 2026-11-04"}   # as SHOBS-SCHED's sky.py
TEMP_UNITS = {"C": "°C", "F": "°F"}
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_choice = {"date_format": "dmy", "temp_unit": "C"}


def date_style(v=None) -> str:
    """The date style key ("dmy", "mdy", "iso"); anything else is the default "dmy"."""
    v = _choice["date_format"] if v is None else v
    v = str(v or "").strip().lower()
    return v if v in DATE_STYLES else "dmy"


def temp_unit(v=None) -> str:
    """"C" or "F"; anything else is "C"."""
    v = _choice["temp_unit"] if v is None else v
    v = str(v or "").strip().upper().lstrip("°")
    return v if v in TEMP_UNITS else "C"


def set_choice(prefs: dict | None) -> None:
    """Take the choices from FLUX's settings (flux_settings.json: date_format, temp_unit)."""
    prefs = prefs or {}
    _choice["date_format"] = date_style(prefs.get("date_format") or "")    # missing = the default, not "as now"
    _choice["temp_unit"] = temp_unit(prefs.get("temp_unit") or "")


# ---------------------------------------------------------------- dates
def _as_date(d):
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    s = str(d or "").strip()
    if len(s) >= 10:
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    return None


def day(d, year: bool = True, weekday: bool = False) -> str:
    """One date in the Dates choice: "04 Nov 2026" (dmy), "Nov 04, 2026" (mdy), "2026-11-04" (iso; it always has the
    year); weekday=True puts "Wed " in front; year=False leaves the year out (dmy, mdy). d is a date, a datetime or
    an ISO string ("2026-11-04", "2026-11-04T19:30:00"); anything else comes back as it was (never raises)."""
    dd = _as_date(d)
    if dd is None:
        return "" if d is None else str(d)
    st = date_style()
    mon = _MON[dd.month - 1]
    if st == "iso":
        out = f"{dd.year:04d}-{dd.month:02d}-{dd.day:02d}"
    elif st == "mdy":
        out = f"{mon} {dd.day:02d}" + (f", {dd.year}" if year else "")
    else:
        out = f"{dd.day:02d} {mon}" + (f" {dd.year}" if year else "")
    return (_DOW[dd.weekday()] + " " + out) if weekday else out


def axis_format(span_days: float) -> str:
    """A matplotlib DateFormatter pattern for a date axis in the Dates choice (English month names: matplotlib uses
    Python's own month names, which are English unless the program changes the locale; FLUX never does)."""
    st = date_style()
    if span_days >= 300:
        return "%Y-%m" if st == "iso" else "%b %Y"
    return {"iso": "%m-%d", "mdy": "%b %d"}.get(st, "%d %b")


# ---------------------------------------------------------------- temperatures
def _num(v: float, nd: int | None) -> str:
    s = f"{v:.{nd}f}" if nd is not None else f"{v:g}"
    return "0" if s in ("-0", "-0.0") else s


def unit_label() -> str:
    """"°C" or "°F"."""
    return TEMP_UNITS[temp_unit()]


def temp_value(c: float) -> float:
    """A temperature (a point on the scale) in the chosen unit, as a number."""
    return float(c) * 1.8 + 32.0 if temp_unit() == "F" else float(c)


def temp(c, nd: int | None = None) -> str:
    """'-10 °C' or '14 °F' (nd decimals; None = as short as it goes, °F to 1 decimal at most). '—' for None/NaN."""
    try:
        c = float(c)
    except (TypeError, ValueError):
        return "—"
    if c != c:
        return "—"
    if temp_unit() == "F":
        v = c * 1.8 + 32.0
        return f"{_num(round(v, 1) if nd is None else v, nd)} °F"
    return f"{_num(c, nd)} °C"


def tdiff(dc, nd: int | None = None) -> str:
    """A temperature DIFFERENCE: '3.1 °C' or '5.6 °F' (× 1.8, no +32)."""
    try:
        dc = float(dc)
    except (TypeError, ValueError):
        return "—"
    if temp_unit() == "F":
        v = dc * 1.8
        return f"{_num(round(v, 1) if nd is None else v, nd)} °F"
    return f"{_num(dc, nd)} °C"


_T = re.compile(r"(?P<pre>\b(?:every|by|within)\s+)?(?P<num>[-−+]?\d+(?:\.\d+)?)"
                r"(?:\s*±\s*(?P<sig>\d+(?:\.\d+)?))?\s?°C"
                r"(?=(?P<post>[ \t]+(?:warmer|colder|cooler|apart|hotter)\b)?)")


def _nd(numtext: str) -> int | None:
    """Decimals to show in °F for a number written with these decimals in °C (one more than it had, at most 1)."""
    return None if "." not in numtext else min(1, len(numtext.split(".")[1]))


def temps_in(text) -> str:
    """Text written in °C (FLUX's findings, a profile value's conditions or note, a history label) shown in the
    chosen unit. A number after 'every', 'by' or 'within', or before 'warmer', 'colder', 'cooler', 'hotter' or
    'apart', is a difference (× 1.8); any other is a temperature
    (× 1.8 + 32); the '± x' after a number is always a difference. Unchanged when the choice is °C."""
    s = "" if text is None else str(text)
    if temp_unit() != "F" or "°C" not in s:
        return s

    def sub(m):
        num = m.group("num")
        v = float(num.replace("−", "-"))
        pre = m.group("pre") or ""
        sig = m.group("sig")
        # 1.3.0 (Fable F130-12): "3 °C warmer" is a difference too, as "by 3 °C"
        main = (tdiff(v, _nd(num)) if pre or m.group("post") else temp(v, _nd(num)))
        if sig is None:
            return pre + main
        return pre + main[:-3] + " ± " + tdiff(float(sig), _nd(sig))
    return _T.sub(sub, s)


_D = re.compile(r"(?<![\w\\/.:-])(\d{4})-(\d{2})-(\d{2})(?![\w\\/-]|:(?!\s)|\.\w|T\d)")   # "2026-10-20: …" is a date


def dates_in(text) -> str:
    """ISO dates (2026-11-04) in FLUX's own words shown in the Dates choice. A date inside a file or folder name or
    a path (next to a letter, digit, slash, colon or dash, or before a dot and a letter: an extension; or with
    spaces round it in a stretch of text that holds a path or a file name, _in_a_name), or a date-time
    (2026-11-04T19:30), is left as it is.
    Unchanged when the choice is iso."""
    s = "" if text is None else str(text)
    if date_style() == "iso" or "-" not in s:
        return s

    def sub(m):
        if _in_a_name(s, m.start(), m.end()):
            return m.group(0)
        try:
            return day(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            return m.group(0)
    return _D.sub(sub, s)


# 1.3.0 (Fable F130-7): a date with spaces round it can still be part of a folder or file name ("M51 2026-11-04
# good\a.fit", "dark 2026-11-04 001.fit"). The stretch of text the date sits in, out to the nearest break that
# never occurs inside a name the way FLUX writes one (a comma, semicolon, bracket, quote, line end, ': ', ' — ',
# ' · ' or a sentence's '. '), is a name when it holds a path separator or a frame / data file extension.
_BREAK = re.compile(r'[,;()\[\]"\n]|: |\. | — | · |→')
_NAMEISH = re.compile(r"\\|\b[A-Za-z]:/|/[^/\s]*/|(?:^|\s)/\w|"
                      r"\.(?:fits?|fts|fz|xisf|json|csv|txt|png|jpe?g|tiff?|cr2|nef|arw|dng|log|zip)\b", re.I)


def _in_a_name(s: str, a: int, b: int) -> bool:
    left = max((m.end() for m in _BREAK.finditer(s, 0, a)), default=0)
    m = _BREAK.search(s, b)
    right = m.start() if m else len(s)
    return bool(_NAMEISH.search(s[left:a] + s[b:right]))


# 1.3.0 (Fable F130-4, F130-17): words an older FLUX wrote into saved notes and history rows, shown in US spelling
_US_MAP = {"colour": "color", "colours": "colors", "coloured": "colored", "catalogued": "cataloged", "catalogue": "catalog", "catalogues": "catalogs",
           "neighbour": "neighbor", "neighbours": "neighbors", "centre": "center", "centred": "centered",
           "labelled": "labeled", "unlabelled": "unlabeled", "recognised": "recognized", "grey": "gray",
           "greyed": "grayed", "aluminium": "aluminum", "metres": "meters", "favoured": "favored"}
# lower case, or capitalized at the start of a note or sentence (FLUX wrote these in running text; a capitalized
# "Grey" elsewhere can be a name, Fable F130-29 / F130-31)
_US = re.compile(r"\b(" + "|".join(sorted(list(_US_MAP) + [w.capitalize() for w in _US_MAP], key=len, reverse=True))
                 + r")\b")
# a sentence ends after a word of 3+ lower-case letters (not after an initial "J.", a title "Dr." or "NGC 1.")
_SENTENCE = re.compile(r"(?:^|(?<=[a-z]{3})\.\s+|[;:!?]\s+|\(\s*|\n\s*)$")


def us_words(s) -> str:
    """A note stored by an older FLUX in British spelling, shown in US spelling (the first letter's case kept)."""
    s = "" if s is None else str(s)

    def sub(m):
        w = m.group(0)
        if _in_a_name(s, m.start(), m.end()):
            return w                    # a folder or file name keeps its spelling (Fable F130-23)
        if w[0].isupper() and not _SENTENCE.search(s[:m.start()]):
            return w                    # a capitalized word inside a sentence: a name
        us = _US_MAP[w.lower()]
        return us.upper() if w.isupper() and len(w) > 1 else (us[0].upper() + us[1:] if w[0].isupper() else us)
    return _US.sub(sub, s)


def live(s) -> str:
    """A message or status line FLUX writes now: dates and temperatures in the chosen forms. Not the word map for
    older notes (a profile id keeps its name, Fable F130-35). An example the user is to TYPE
    is written with ISO_EXAMPLE, which is not converted."""
    return dates_in(temps_in(s))


# a typing example in ISO form, with non-breaking hyphens so dates_in leaves it as written (Fable F130-34)
ISO_EXAMPLE = "2026\u201110\u201130"


def text(s) -> str:
    """FLUX's own words (findings, notes, labels) with their dates and temperatures in the chosen forms."""
    return dates_in(temps_in(us_words(s)))
