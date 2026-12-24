"""FLUX 0.5.3: one system profile per telescope, whatever FOCALLEN the plate solve wrote that night.

ASIAIR writes the plate-solved focal length into FOCALLEN, so John's 14" RC reads 2898-2906 mm from night to night.
0.5.2 named the profile from the run's median focal length: a run whose median came out 2902 offered to make
ioptron-14-rc-2902mm__... beside the existing ioptron-14-rc-2903mm__... ("There is no profile ... a new one is
made", Now column all "—"), and told John to retype a name that was already right. 0.5.3 keeps the existing id when
the telescope name and camera match and the focal length is within 3 %."""
from __future__ import annotations

import copy
import os
import unittest

from tests.base import TempData

import onsky
import shobs_profile as sp
import synth_sky

CAM = synth_sky.ZWO["camera_id"]


def old_profile(name="iOptron 14 RC", focal=2903.0, zp=20.158):
    """A saved system profile like John's 1 Nov one (format-1 zero point)."""
    pid = sp.system_id(name, focal, CAM)
    doc = onsky.new_system_profile(pid, CAM, {"name": name, "aperture_mm": 356.0, "focal_mm": focal,
                                              "focal_header": focal}, "SHOBS-FLUX 0.5.0", dict(synth_sky.ZWO))
    doc["profile_id"] = pid
    doc.setdefault("bands", {})["TG"] = {"zero_point": sp.record(zp, "mag for 1 e-/s", "measured", sigma=0.01, n=1)}
    sp.save_profile(doc, "SHOBS-FLUX 0.5.0")
    return pid


if __name__ == "__main__":
    unittest.main()
