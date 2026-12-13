# 11. Credits and citing

## The Credits and sources page

Press **Credits and sources** at the bottom of the sidebar. The page lists:

- the version and copyright (*SHOBS-FLUX 1.3.0   © 2026 Shiloh Hill Observatory*);
- **Check for new versions at start (asks GitHub once a day; never downloads anything)**, the switch for the
  new-version check (chapter 2);
- **Dates** and **Temperatures**, how SHOBS-FLUX shows them (below);
- the license line;
- **How to cite SHOBS-FLUX**;
- every **catalog**, **method**, piece of **design and code** and **library** SHOBS-FLUX uses, each with what it is used for, its
  citation or acknowledgement, and its web address.

**Save credits as text…** writes the whole page to a text file, for a paper's acknowledgements.

![The Credits and sources page: How to cite, and the catalogs and methods](img/11-credits-page.png)

### Dates and temperatures

Two choices, the same as on SHOBS-SCHED's Setup page:

| Choice | Options | Default |
|---|---|---|
| **Dates** | **Wed 04 Nov** (day, month), **Wed Nov 04** (month, day), **Wed 2026-11-04** (ISO) | day, month |
| **Temperatures** | **°C**, **°F** | °C |

Every date SHOBS-FLUX shows follows the choice: the History list and its plot, the Sky page's nights and plots, the
Profiles page, the findings, the dates in the system report, and the new-version window. Month names are English,
whatever your computer's language. The date boxes on the History page read any of the three forms (and 30Oct26 or
10/30/2026), whichever you choose.

Every temperature follows the Temperatures choice: the sensor temperature in Check image's findings, the dark run's
findings, values and Exposures table, a temperature value and the notes beside the dark current on the Profiles
page, the History list, and the spec curve's temperature axis. A temperature *difference* (*the dark current doubles every 5.0 °C*, *the sensor
temperature changed by 3 °C*) is converted as a difference: 5.0 °C is 9.0 °F, not 41 °F.

The page says *✔ Shown from now on as …* and every page shows what it holds again at once. Three things do not
change:

- **What SHOBS-FLUX saves.** Profiles, on-sky logs, the run history, CSV files and the copy for AstroImageJ, EXOTIC
  and HOPS keep ISO dates (2026-11-04) and °C, so SHOBS-P, SHOBS-SCHED and SHOBS-DATA read them unchanged.
- **The spec editor** (**Spec curves…** on the Profiles page) takes the dark-current curve's temperatures in °C, as
  the camera makers' charts give them.
- **The DTG stamp** on exported plots and the system report (*Created 121845Z Dec 26*): it is the fixed stamp all the
  SHOBS programs use.

There is no length choice: SHOBS-FLUX's lengths are focal lengths in millimetres and pixel sizes in micrometres.

### What SHOBS-FLUX stands on

**Catalogs:** APASS DR9 (the field-star magnitudes the zero point is measured against), Gaia DR3 (magnitudes where
APASS has none, and positions), VizieR (reading them), and AAVSO VSX (leaving known variables out).

**Methods:** photon transfer (Janesick 2007) for gain, read noise, full well, linearity and dark current; the CCD
equation (Howell 2006) for signal-to-noise; SHOBS-P's star finding and FWHM fit; the Gaia to Johnson–Cousins and
Sloan transformations (Riello et al. 2021; Gaia DR3 documentation); scintillation (Young 1967; Osborn et al. 2015);
photon zero points for the system report (Bessell, Castelli & Plez 1998; Oke & Gunn 1983; Fukugita et al. 1996);
airmass (Kasten & Young 1989); the Moon's phase (Astropy).

**Design and code:** SHOBS-SCHED's window frame, colors, busy bar and launchers; SHOBS-DATA's library and
quality check (read only); the camera makers' published charts for the spec curves.

**Libraries:** Python and Tk (with SQLite for the run history), NumPy, SciPy, Astropy and Matplotlib.

The full citations are on the page.

## How to cite SHOBS-FLUX

If SHOBS-FLUX's numbers go into your work (a paper, an AAVSO or ExoClock report, a talk), please cite it. The page
gives the line to use:

> Armbrust, J. W., and Shiloh Hill Observatory, SHOBS-FLUX: Shiloh Hill Observatory Optical System
> Characterization, version 1.3.0, Zenodo, doi:10.5281/zenodo.24115980 (all versions)

The DOI is SHOBS-FLUX's Zenodo concept DOI: it stands for every version and resolves to the newest. Once ASCL lists
SHOBS-FLUX, its ASCL entry is added to the line. The repository's `CITATION.cff` gives the same; GitHub shows it as
**Cite this repository**.

Please also cite the catalogs and methods your numbers rest on: for a zero point, APASS DR9 and Gaia DR3; for gain
and read noise, Janesick's *Photon Transfer*.

If you also use them, cite **SHOBS-P** by its concept DOI, `10.5281/zenodo.23417063`, **SHOBS-SCHED** by
`10.5281/zenodo.23674791` and **SHOBS-DATA** by `10.5281/zenodo.24841136` (each stands for every version).

## The license

SHOBS-FLUX is free software under the **GNU General Public License, version 3 or later**. It comes with **no
warranty**. You may use it, share it and change it; if you share a changed copy, it must carry the same license and
its source. The full text is in the `LICENSE` file.

© 2026 Shiloh Hill Observatory.

---

Previous: [10. The busy bar and messages](10-busy-bar-and-messages.md) · Next: [12. Troubleshooting](12-troubleshooting.md)
