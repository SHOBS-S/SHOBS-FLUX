# SHOBS-FLUX User's Manual (version 1.4.0)

**Shiloh Hill Observatory Optical System Characterization (SHOBS-FLUX)**
*Measures your camera and telescope, and keeps their numbers for SHOBS-P and SHOBS-SCHED.*

> 1.4.0 edition, December 2026 (first edition: 1.0.0). Written for SHOBS-FLUX 1.4.0; the screenshots of windows that did not
> change are from 1.3.0 on Windows, with the Shiloh Hill Observatory's own camera, telescope and nights.
> Each chapter is its own file in this folder; this page is the table of contents.

## Part 1: Getting started

1. **[What SHOBS-FLUX is](01-what-it-is.md)**: what it measures and why, the two pages and two tools, camera and system profiles,
   the source tags (*measured*, *header*, *spec*, *estimate*, *typed*, *worked out*), how it works with SHOBS-P and
   SHOBS-SCHED.
2. **[Installing and starting](02-installing.md)**: Python, **Create shortcuts.bat**, the self-test, the Mac and
   Linux start files, the SHOBS data folder, the new-version check, updating.
3. **[Your first session, step by step](03-first-session.md)**: one frame on Check image, a bench run and **Save to
   camera profile…**, your first nights from SHOBS-P and **Save to this system**.

## Part 2: The pages

4. **[Check image](04-check-image.md)**: the sky in electrons, sky- or read-noise-limited, saturated stars and stars
   over the linear limit, each star's electrons, SNR and size, clicking a star, stacked and stretched frames,
   **Save as starting camera profile**.
5. **[Camera: the bench run](05-bench-run.md)**: the **Shooting plan**, the flats and bias folders, **Region**, the
   **Findings**, **Values** and **Pairs** tabs, gain and read noise, full well, the linear limit from the colors'
   ratio, a mono flat's center-to-edge ratio and the time ladder, unsteady light, shooting by hand in NINA, the exposure-timing offset, the gain in your FITS header (EGAIN),
   **Against the spec**, **Save to camera profile…**.
6. **[Camera: the dark run](06-dark-run.md)**: laying out a dark library, the dark current two ways, upper limits,
   hot pixels and edge glow, several temperatures and the doubling temperature, frames left out and why.
7. **[Add data](07-add-data.md)**: SHOBS-P's waiting nights, a folder of lights, a new system, **What will change**,
   leaving a night out, **Save to this system**, how nights are judged (photometric stretches, thin cloud, dew).
8. **[Systems](08-systems.md)**: what is saved: systems, settings and filters, the pulldowns, the five tabs, taking a
   night out, **Set a value…**, **Roll back…**, **Rename…**, **Merge with another…**, **Copy for AstroImageJ / EXOTIC /
   HOPS…**, **Spec curves**.
9. **[Trends and the system report](09-trends-and-report.md)**: a value over time, dates and an event date (before /
   after), **Export PNG…** and **Export CSV…**, the runs behind it, the **System report** (full or shared).

## Part 3: Reference

10. **[The busy bar and messages](10-busy-bar-and-messages.md)**: the busy bar in the status strip, the ✔ / ⚠ / ✖
    lines, common messages.
11. **[Credits and citing](11-credits-and-citing.md)**: the Credits and sources page, how to cite SHOBS-FLUX, the
    new-version check, the license.
12. **[Troubleshooting](12-troubleshooting.md)**: the self-test log, `flux.log`, frames that will not open, folders
    that give no pairs, catalog failures, starting afresh.
13. **[Glossary](13-glossary.md)**: ADU, bias, photon transfer curve, gain, read noise, full well, linear limit,
    zero point, extinction, scintillation, and the other words this manual uses.

---
*Screenshots taken from SHOBS-FLUX on Windows.*
