"""lco_header.py: Las Cumbres Observatory (LCO) frame headers in the keywords the SHOBS apps read.

LCO's headers say what the apps need, under LCO's own names: OBSTYPE (EXPOSE, BIAS, DARK, SKYFLAT) for the frame
type, LATITUDE / LONGITUD / HEIGHT for the site, GAIN in electrons per ADU (elsewhere GAIN is the camera's gain
SETTING), CCDXPIXE in meters, no focal length and no aperture. translate() adds the usual keywords beside them. It
never replaces a usual keyword a frame already has, except TELESCOP and INSTRUME, which get the site:

    TELESCOP  0m4-15  ->  LCO ELP 0m4-15
    INSTRUME  sq41    ->  sq41 ELP 0m4-15

because LCO moves cameras from site to site (sq35 was in Chile and is now in Hawaii) and every app tells one setup
from another by these two names. A header that is not LCO's comes back unchanged. Translating twice changes nothing.

The same file in SHOBS-P and SHOBS-FLUX: change both copies together (a test in each compares its hash).
"""
from __future__ import annotations

import math
import re

VERSION = "1.0"

FRAME_TYPES = {"EXPOSE": "Light Frame", "STANDARD": "Light Frame", "EXPERIMENTAL": "Light Frame",
               "BIAS": "Bias Frame", "DARK": "Dark Frame", "SKYFLAT": "Flat Field", "LAMPFLAT": "Flat Field"}
# Pixel size (micrometers) where LCO's header rounds it: QHY600, 3.76 (header 3.8). LCO's instrument page.
PIXEL_UM = {"qhy600": 3.76}
# Telescope aperture (mm) by LCO's telescope class. The 0.4 m class now holds PlaneWave DeltaRho 350 tubes, always
# with a QHY600 camera (sq..); the older 0.4 m Meades (kb.. cameras) are left for the user to fill in.
APERTURE_MM = {"1m0": 1000.0, "2m0": 2000.0}
DELTARHO_MM = 350.0

_CAM_ID = re.compile(r"^[a-z]{2}\d{1,3}-[a-z]{3}-(\dm\d)-")


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _word(v) -> str:
    t = str(v if v is not None else "").strip()
    return "" if t.upper() in ("N/A", "UNKNOWN", "UNSPECIFIED") else t


def is_lco(header) -> bool:
    """True for a frame LCO's network took: ORIGIN 'LCOGT', with a site code."""
    h = header or {}
    return _word(h.get("ORIGIN")).upper() in ("LCOGT", "LCO") and bool(_word(h.get("SITEID")))


def translate(header: dict) -> dict:
    """The header with the usual keywords added (a new dict), or the header itself when it is not LCO's."""
    if not is_lco(header):
        return header
    h = dict(header)

    def put(key, value):
        if value is not None and h.get(key) in (None, ""):
            h[key] = value

    site = _word(h.get("SITEID")).upper()
    scope, cam = _word(h.get("TELESCOP")), _word(h.get("INSTRUME"))
    if scope and not scope.upper().startswith("LCO "):
        if cam:
            h["INSTRUME"] = f"{cam} {site} {scope}"
        h["TELESCOP"] = f"LCO {site} {scope}"
    put("IMAGETYP", FRAME_TYPES.get(_word(h.get("OBSTYPE")).upper()))
    put("SITELAT", _num(h.get("LATITUDE")))
    put("SITELONG", _num(h.get("LONGITUD")))     # LCO: degrees, east positive
    put("SITEELEV", _num(h.get("HEIGHT")))
    gain = _num(h.get("GAIN"))
    if gain is not None and gain > 0:
        put("EGAIN", gain)                       # LCO: electrons per ADU of the stored values
    put("CCD-TEMP", _num(h.get("CCDATEMP")))
    binning = re.match(r"\s*(\d+)", str(h.get("CCDSUM") or ""))
    b = int(binning.group(1)) if binning and int(binning.group(1)) > 0 else 1
    put("XBINNING", b)
    put("YBINNING", b)
    detector = _word(h.get("DETECTID")).lower()
    pixel = next((um for name, um in PIXEL_UM.items() if detector.startswith(name)), None)
    if pixel is None:
        meters = _num(h.get("CCDXPIXE"))
        pixel = round(meters * 1e6, 3) if meters and 1e-7 < meters < 1e-4 else None
    if pixel:
        put("XPIXSZ", pixel * b)                 # as capture programs write it: after binning
        put("YPIXSZ", pixel * b)
        scale = _num(h.get("PIXSCALE"))          # arcsec per stored pixel
        if scale and scale > 0:
            put("FOCALLEN", round(206.264806 * pixel * b / scale))
    kind = _word(h.get("TELID")).lower()[:3]
    if kind == "0m4" and (detector.startswith("qhy600") or cam.lower().startswith("sq")):
        put("APTDIA", DELTARHO_MM)
    else:
        put("APTDIA", APERTURE_MM.get(kind))
    return h


def good_area(header, shape):
    """(rows, columns) of the sky area of an LCO frame, in the pixels of an array of this shape, when the frame also
    carries an overscan strip above or to the right of it (TRIMSEC); None when there is nothing to leave out, when
    the header is not LCO's, or when the array is not the whole frame (a window of it). A binned array is allowed."""
    if not is_lco(header) or len(shape) != 2:
        return None
    m = re.fullmatch(r"\s*\[\s*1\s*:\s*(\d+)\s*,\s*1\s*:\s*(\d+)\s*\]\s*", str(header.get("TRIMSEC") or ""))
    full_w, full_h = _num(header.get("NAXIS1")), _num(header.get("NAXIS2"))
    if not m or not full_w or not full_h or not shape[0] or not shape[1]:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    b = int(full_w) // int(shape[1])
    if b < 1 or (int(full_h) // b, int(full_w) // b) != (int(shape[0]), int(shape[1])):
        return None
    if w > full_w or h > full_h or (w == full_w and h == full_h):
        return None
    return h // b, w // b


def pieces_problem(hdus) -> str:
    """Why an LCO file cannot be read as one image ('' when it can): the raw frames of the 1 m cameras come as one
    piece per amplifier. hdus: the open file's HDUs."""
    raw = [x for x in hdus if str(x.header.get("EXTNAME", "")).strip().upper() == "SCI"
           and int(x.header.get("NAXIS", 0) or 0) == 2]
    if len(raw) > 1 and any(is_lco(x.header) for x in list(hdus)[:2]):
        return (f"this LCO raw frame comes in {len(raw)} pieces (one per amplifier), so it is not one image: "
                "download LCO's reduced frame (its name ends in e91) instead")
    return ""


def telescope_of(header) -> dict:
    """{"name", "aperture_mm", "elevation_m", "lat", "lon"} of an LCO frame (translated or not); {} for others."""
    h = translate(header or {})
    if not is_lco(h):
        return {}
    out = {"name": _word(h.get("TELESCOP")), "aperture_mm": _num(h.get("APTDIA")),
           "elevation_m": _num(h.get("SITEELEV")), "lat": _num(h.get("SITELAT")), "lon": _num(h.get("SITELONG"))}
    return {k: v for k, v in out.items() if v not in (None, "")}


def is_lco_camera_id(cam_id) -> bool:
    """True for a camera id made from a translated LCO header ('sq41-elp-0m4-15__g0p78__ona__bin1')."""
    return bool(_CAM_ID.match(str(cam_id or "").lower()))
