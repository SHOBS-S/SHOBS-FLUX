"""An LCO raw frame's header (ELP 0m4-15 + QHY600 sq41, 21 Dec 2026, public), cut to what the apps read, and small
synthetic LCO files. The same facts in SHOBS-P's tests."""
from __future__ import annotations

import numpy as np

HEADER = {"ORIGIN": "LCOGT", "SITEID": "elp", "SITE": "LCOGT node at McDonald Observatory", "ENCID": "aqwb",
          "TELID": "0m4a", "TELESCOP": "0m4-15", "LATITUDE": 30.679967, "LONGITUD": -104.015036, "HEIGHT": 2042.08,
          "OBSTYPE": "EXPOSE", "DATE-OBS": "2026-12-21T01:30:17.397", "EXPTIME": 2.2, "FILTER": "V",
          "INSTRUME": "sq41", "DETECTID": "qhy600m", "GAIN": 0.78, "RDNOISE": 3.15, "SATURATE": 60000.0,
          "CCDSUM": "1 1", "CCDXPIXE": 3.8e-06, "CCDYPIXE": 3.8e-06, "PIXSCALE": 0.74, "CCDATEMP": 5.0,
          "CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CRPIX1": 100.0, "CRPIX2": 60.0, "CRVAL1": 348.35, "CRVAL2": 57.17,
          "CD1_1": -0.0002055, "CD1_2": 0.0, "CD2_1": 0.0, "CD2_2": 0.0002055,
          "RA": "23:13:23.852", "DEC": "+57:10:13.85", "OBJECT": "TOI-1469", "AIRMASS": 1.153}


def header(**kw) -> dict:
    return dict(HEADER, **kw)


def write(path: str, shape=(120, 200), strip=(8, 10), level=500.0, fz=True, pieces=1, **kw) -> str:
    """A raw LCO file: an empty primary and the image in the SCI extension, with an overscan strip of strip = (rows
    above, columns to the right). fz: fpack compression."""
    from astropy.io import fits
    rng = np.random.default_rng(3)
    h, w = shape
    data = rng.normal(level, 5.0, shape)
    data[h - strip[0]:] = rng.normal(100.0, 2.0, (strip[0], w))
    data[:, w - strip[1]:] = rng.normal(100.0, 2.0, (h, strip[1]))
    hdr = fits.Header()
    for k, v in header(TRIMSEC=f"[1:{w - strip[1]},1:{h - strip[0]}]", **kw).items():
        hdr[k] = v
    kind = fits.CompImageHDU if fz else fits.ImageHDU
    if kw.get("RLEVEL"):                      # LCO's reduced frame: no strip, electrons
        data = data[:h - strip[0], :w - strip[1]].astype(np.float32) + 0.25
    else:
        data = data.astype(np.uint16)
    hdus = [fits.PrimaryHDU()] + [kind(data, hdr, name="SCI") for _ in range(pieces)]
    fits.HDUList(hdus).writeto(path, overwrite=True)
    return path
