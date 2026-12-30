# SHOBS-FLUX

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24115980.svg)](https://doi.org/10.5281/zenodo.24115980)

**Shiloh Hill Observatory Optical System Characterization.** SHOBS-FLUX measures your camera and telescope (gain,
read noise, full well, linearity, dark current, zero point, extinction, seeing) and keeps a dated history of them.
It writes the shared instrument profiles that [SHOBS-P](https://github.com/SHOBS-S/SHOBS-P) and
[SHOBS-SCHED](https://github.com/SHOBS-S/SHOBS-SCHED) read, so their noise models and exposure choices use your
own system's numbers instead of guesses.

> **Version 1.4.0**: a new layout, Systems (what is saved) and Add data (what is waiting), and Las Cumbres Observatory
> (LCO) frames. 1.3.0 (December 2026): dates and temperatures as settings,
> 12- and 14-bit cameras' gain, the shared files of all SHOBS apps. 1.2.0 read SHOBS-DATA's library and quality check. 1.1.0 judged on-sky nights in clear stretches. 1.0.0 was the first release
> (9 November 2026). Built in milestones 0.1 to 0.6.1; every milestone's notes are kept below. The user's manual
> comes with the release.

## What it does

- **Check image.** Open any FITS or XISF frame. FLUX reports the sky in electrons per pixel (and per second) for each
  color, whether the exposure is sky- or read-noise-limited, saturated pixels, stars over the linear limit or
  saturated, each star's light in electrons, SNR and FWHM (or the size of a defocused "donut"), and the exposure at
  which the brightest star would reach the linear limit. Click a star for its numbers. Every number says where it
  came from: **measured**, **header**, **spec**, **estimate**, **user** (typed by you) or **worked out**. Stacked or
  stretched (processed) images are recognized and judged on their stars only.
- **Camera: gain and linearity (bench run).** Point FLUX at a folder of flat pairs (two flats at each of 10–20
  exposures, very short to past saturation) and bias pairs (here or in a folder of their own). In a central region,
  per color for one-shot-color cameras, it measures the **gain** (photon transfer curve), **read noise** and **bias
  level**, **full well** and **saturation**, the **linearity curve** and the **safe linear limit**, and the camera's
  **exposure-timing offset**; it checks that the panel stayed steady and that the bias frames saw no light.
  **Shooting plan** prints a ladder for your panel from one test flat or from a finished run.
- **Camera: dark current (dark run).** Point FLUX at your dark library: darks at one or more exposures, all in one
  folder or each in a subfolder of its own (processed copies such as "Debayered" or "masters" folders are skipped),
  with or without bias frames. It measures the **dark current** two independent ways, from the darks' level and from
  their noise (the noise way is not fooled by the bias level drifting between sessions, so it sees a fraction of an
  electron), the **hot pixels** and any **edge glow**, per color and per sensor temperature (with the **doubling
  temperature** when there are several). A dark current too small to measure is given as an upper limit, never as a
  number it is not. Frames cut short in copying, master darks and darks shot before the cooler settled are left out,
  and the run says so.
- **Against the spec.** The manufacturer's curves (gain, read noise and full well against the gain setting; dark
  current against the temperature) with every measured point on them: saved profiles, earlier runs and the run on
  screen. **Spec curves** (under TOOLS) shows, types, imports and exports a camera's spec file; a built-in spec you
  change is saved as your own copy.
- **Save to camera profile** writes a run's measured values (showing what changes first; values you typed can be
  kept). The Check image page reads a measured dark current at the frame's own temperature.
- **Systems and Add data.** A **system** is a telescope and camera; inside it each gain, offset and binning is a setting
  with the camera's numbers, and each filter holds the sky's numbers. **Systems** shows what is saved, **Add data** what is
  waiting, and saving moves a night from one to the other. You see every number now and with the new nights before
  anything is saved, and you can leave a night out.
- **Your nights.** FLUX learns what your telescope, camera and sky do from ordinary nights. Two sources:
  **SHOBS-P's nights** (SHOBS-P 2.2.19.1 and later writes an on-sky log after every reduction) or **a folder of lights**
  (one night's lights of a field with cataloged stars: FLUX measures them itself and writes the same kind of log). The
  site is never stored in a profile. For each band it measures the **zero point** at airmass 1 (against APASS DR9 and
  Gaia DR3 magnitudes of every cataloged field star; saturated stars, stars whose catalog value disagrees with the
  rest and stars that vary are left out, each with the reason), the **extinction**, the **seeing** in focus and per
  defocus, the **sky brightness** (dark-Moon nights first), **scintillation** (Young's C_Y) and the **time between
  frames**.
- **How nights are judged.** A night is **photometric** when its zero point holds steady in 10-minute bins (thin
  cloud or haze moves it); only photometric nights set the zero point and the extinction, each night once, and a night
  that disagrees with the others is set aside, not averaged in. Seeing, sky, scintillation and cadence count from
  every usable night. A night reduced again in SHOBS-P waits like a new one, and takes the earlier one's place when you save it; a
  log that cannot be read is listed with ✖ and why. **Look at this night…** shows its findings and pictures: its zero point
  against airmass and through the night, and every night's zero point and seeing.
- **Save to this system** writes the nights' values into the profile SHOBS-SCHED reads (values you typed can be kept). A
  profile rests on its saved nights only; **Take out of the profile…** leaves one out again.
- **All values.** The profiles behind a system, value by value with its source. Save a
  starting camera profile from a frame, type your own values (a linear limit, say); every save keeps the previous
  revision, and **Roll back…** puts an earlier one back (shown against the profile now, value by value). A roll-back
  is saved as a new revision, so it can be undone too. **Copy for AstroImageJ / EXOTIC / HOPS…** copies the
  profile's gain, read noise, dark current, linear limit, saturation and plate scale in each program's own field
  names (and saves them as a .txt).
- **Trends.** Any value of a system over time: zero point,
  extinction, seeing in focus and defocused, sky brightness, scintillation, cadence, gain, read noise, dark current…
  Each night or run is a point with its error bar (marginal and non-photometric nights marked), with the profile's
  value now and, for the camera, the maker's spec at your gain. Keep a list of **events** (a mirror
  cleaning, a collimation): each is marked on the plots, and one can be picked to compare the mean before and after. **Export PNG** (stamped with the date-time group)
  and **Export CSV**. Below the plot, the runs behind it, each with its worst finding in a few words.
- **System report.** One PDF of a telescope + camera to keep or send: the setup and the dates of the data, the key
  numbers, every camera value with its source and the other values it has had (FLUX's own measurement beside an
  operator's figure, say) and the maker's spec, the on-sky numbers per band with their nights plotted, the
  **throughput measured against a photon budget** (aperture, obstruction, mirrors, corrector, filter and QE; type the
  ones you know, the rest are assumed and the report says so), the zero point and seeing over time with a
  before / after split, and the methods and caveats. A **shared copy** leaves out the site (latitude, longitude,
  elevation) and the file locations on your computer.

## New in 1.4.0

Highlights:
- A new layout: Systems shows what is saved, Add data shows what is waiting and what each save will change
- Every gain, offset, binning and filter of a telescope and camera is kept inside one system
- Las Cumbres Observatory (LCO) frames are read as they come
- A list of events (a collimation, a cleaning) for each system, marked on its trend plots

- **Las Cumbres Observatory (LCO) frames** (#10): compressed `.fits.fz` files, LCO's own names for the frame type,
  site, gain and plate scale, and one setup and profile per site, telescope and camera (LCO moves cameras between
  sites). The New system window fills itself from the frames.
- **The bench ladder as a NINA sequence.** **Save as NINA sequence…** in the **Shooting plan** window writes the flat pairs,
  the three sets of reference flats and the 30-minute warm-up as a file NINA's Advanced Sequencer runs. It never moves the
  mount. A saturated test flat is now refused, instead of giving a wrong plan.
- **A mono camera's linear limit in unsteady light.** A mono camera has no colors to compare, so a flickering panel used to
  give a false, low limit. FLUX now compares each flat's edge with its center, which see the same light: the
  **center-to-edge ratio**.
- **A ladder shot by hand** in NINA's Imaging panel (labeled LIGHT) is taken as it is, and a pair shot with the panel off is
  left out. When a folder holds no flats, the message says what its frames are labeled.
- **Fixed: no gain for a camera whose pixels fill well below the top of its files** (#14), such as a 12- or 14-bit camera that
  writes its own ADU. FLUX took 65,535 ADU as the top and found no straight part in the curve. It now sees where the pixels
  fill from the noise, which collapses there.
- **Fixed: filter names with their system.** *Bessell R*, *Bessel B*, *Johnson-V* or *V (Bessell)* in a frame's FILTER is that
  filter; FLUX took them for Clear (CV). *Bessell V* and *Johnson V* were read right before. Nights saved under one of
  those names are still kept as Clear: add them again to have them under their own
  filter, then **Take out of the profile…** (Nights tab) the Clear one.
- **Events of a system.** **Events…** on the Trends tab keeps what you did to the telescope or camera and when (a collimation, a
  mirror cleaning). Every trend plot and the system report mark them, and one can be picked for before / after.
- **Fixed: zero points on two camera gains.** A bench run that changed the gain left the saved nights and the system profile
  on the old one, so a trend could show a step that was not there (0.06 mag for 5 %), and the thin cloud guard compared the
  two. FLUX now works them out again whenever the gain changes, and once at the first start.
- **Thin cloud in Clear (CV):** a steady night may now sit 0.10 mag below your established zero point (0.05 before, still the
  limit in every other filter). With no filter, a field of bluer stars reads that much lower in a clear sky. Saved Clear
  nights are judged again once.
- **What else changed with the layout:** FLUX opens on Systems. A profile is learned from the nights you saved and the
  ones you add, no longer from every log in the folder. Two camera names for one camera can be merged. The profile files
  keep their format and names, so SHOBS-P and SHOBS-SCHED read them as before.
- **Fixed.** A stray copy of a profile in `~/.shobs` (*… - Copy.json*) could be learned at start and saved over the real one
  (#11): files not named after their own profile are left out now, and `flux.log` names them. In the system report, a
  table's heading and header row stay with its first rows (#8).

## New in 1.3.0

Highlights:
- **Dates and temperatures as settings**, as in SHOBS-SCHED: on the Credits and sources page, **Dates** (Wed 04 Nov,
  Wed Nov 04 or Wed 2026-11-04) and **Temperatures** (°C or °F). Every date and temperature FLUX shows follows them;
  what FLUX saves stays ISO dates and °C, so the other SHOBS apps read it unchanged.
- **12- and 14-bit cameras with no bench run**: the header's EGAIN (and a maker's chart) is per the camera's own
  ADU, so FLUX now divides it by the file's step (16 or 4). Electrons, the sky, SNR and the worked-out bias were
  16× (or 4×) out before. A starting profile saved by an older FLUX is saved again per file ADU the first time
  Check image confirms the division against the sky noise (so SHOBS-P and SHOBS-SCHED read it right too), a new one records the step, and Check image
  says the division in a line (and, once the bias is measured, checks it against the sky noise). The maker's gain beside a measured one (Spec curves, History, the report) is on the same scale.
- **The night's date** of a FLUX folder run follows the site's longitude: one local night is one date anywhere
  (it was a day early, and could split in two, east of about UTC+8; in the western Americas a session that starts
  in the small hours, after 12:00 UTC, was dated the next day and is now dated the evening it belongs to).
- **Linear limit**: when both answers are "at least" levels, the higher is used, so a dim color whose own ladder
  stopped early no longer gets a low limit that SHOBS-P and SHOBS-SCHED then cut exposures by.
- **Full well** from a ladder whose brightest pair only grazes the ADC's top now reads the top, not 1–2 % low.
- **Read-noise-limited** is a plain note, not a ⚠: it is normal for bright stars on short exposures.
- **Buttons** darken while pressed (and all but the flat sidebar buttons look pushed in), and look grayed when
  disabled, as in the other SHOBS apps.
- Check image's Star box says what it measures: **Star's light (all of it)** and its **95 %-light radius**.
- Clearer bench-run words (a mono camera's linear limit, a tiny exposure-timing offset); "color" spelled one way;
  the gain's count is the pairs used in its fit; a camera that writes only SENSOR-TEMP gets its temperature recorded.
- US spelling throughout (cataloged, gray, center, neighbor), also in notes saved by an older FLUX; a date that is
  part of a file or folder name is never respelled.
- The self-test ends with `RESULT: ALL PASSED` (or `RESULT: N FAILED: …`), checks the shared files, and finds a
  moved Windows Downloads folder; the Mac gets **Create shortcut.command** (an app for the Dock); the installers and
  start files are the ones all SHOBS apps share (shared files at kit 1.0.5: `shobs_data_link.py` 1.2.1, whose
  folder-name matching FLUX does not use). SHOBS-DATA is credited.

## New in 1.2.0

Highlights:
- Folder and file pickers open in SHOBS-DATA's library when you use SHOBS-DATA
- The Sky page shows SHOBS-DATA's quality-check verdict for a folder of lights, as a plain note

- **SHOBS-DATA link.** FLUX reads two things from SHOBS-DATA, a convenience only (FLUX works the same without it):
  the library folder, where pickers with nowhere better to start now open, and a night's quality-check result
  (`night_quality.json`), whose verdict the Sky page shows under the folder of lights. FLUX's own photometric
  stretches still judge the night; no frame is left out because of SHOBS-DATA. `shobs_data_link.py` is one of the
  shared files every SHOBS app carries byte for byte (link format 1).
- **Citation.** The Credits page's line now ends *…, Zenodo, doi:10.5281/zenodo.24115980 (all versions)*, the same
  form as SHOBS-P's and SHOBS-DATA's.

## New in 1.1.0

Highlights:
- Sky page judges each night in clear stretches: a long run with an hour of cloud keeps its clear hours
- Tells dew (⚠, check the dew heater) from cloud (a plain note), with each night's timeline plotted
- Your saved nights are judged again and each system profile is learned again as a new revision (Roll back is there)

- **Photometric stretches** (GitHub #5). A night's zero points in 10-minute bins are split into clear stretches (at
  least 30 minutes and three bins, never across a meridian flip). Each stretch has its own zero point; the night's is
  their weighted mean, so each night still counts once. Extinction only from a stretch spanning 0.25 in airmass. A
  steady stretch more than 0.05 mag fainter than your established zero point, or than the night's clearest
  stretch, is *probably thin cloud* and does not count. The two pier sides' zero points are compared: a
  *pier-side zero-point step* is evidence about the flat, not cloud. On the observatory's 66 runs (25 Sep–30 Nov
  2026) the photometric nights went from 26 to 46.
- **Dew or cloud.** Outside the clear stretches: a smooth fade that does not clear, with the stars growing or the sky
  brightening (its own light, 5 % or more), is dew (⚠ *Looks like dew from 02:56 UT … Check the dew heater*, its start time kept with the night for
  SHOBS-SCHED); anything else is clouds or haze, a plain note. A cloudy night no longer carries a ⚠.
- **The night's timeline:** the Sky page's top-right plot shades the clear stretches, thin cloud, dew and cloud, and
  marks the meridian flip.
- **Judged again:** every saved run once by the new rules at the first start, and each system profile learned again
  from all its nights as a new revision (Profiles → Roll back… puts the one before back).
- **Small things:** the Sky table's Target, k, Seeing and Status columns are wider, and a cut-off cell shows its whole
  text on hover; the status line gives the zero point to three places (*20.593 ± 0.004*); the status words go back to
  the left once the busy bar is gone.

## New in 1.0.1

- **What's new, at a glance** (GitHub #2). When a newer release is out, the status-strip note gives its first
  highlight ("SHOBS-FLUX 1.0.2 is available: … — click for details"); a click opens a small **New version** window
  with the release's highlights and an **Open release page** button. It still never downloads or installs anything.
  The check is now the same shared code as in SHOBS-P and SHOBS-SCHED.
- **Citing:** SHOBS-FLUX has its Zenodo concept DOI, [10.5281/zenodo.24115980](https://doi.org/10.5281/zenodo.24115980)
  (all versions). The Credits page's *How to cite* line and `CITATION.cff` carry it.
- **History page:** the hint now says it right: a telescope + camera's history holds the Sky nights you *save*, not
  every Sky run.

## New in 1.0.0

- **Linearity from the colors' ratio (one-shot-color cameras).** In every frame the three colors see the same
  light, so the ratio of a dimmer color to a brighter one does not care how bright the panel was, nor how it drifted
  or stepped during the ladder. One sensor and one ADC read every color, so FLUX chains those ratios into one
  response curve for the sensor and takes the linear limit from it. On 9 Nov 2026 a panel that drifted 6.9 % and
  stepped at several rungs put the old time ladder's limit at 2,175 ADU; the color ratio found the camera straight
  (within ±0.5 %) to at least 60,931 ADU. It needs one color clearly dimmer than another (a warm panel, or paper over
  it); when the colors are too alike, or on a mono camera, the time ladder is used as before.
- **The time ladder takes out the light's drift** from a repeated (reference) exposure, and a pair off the line by
  the same amount in every color is named as the light at that exposure ("repeat it"), not the end of the linear
  range (the 1 s pair of the 27 Oct ladder).
- **Unsteady light is said plainly:** repeated exposures that disagree, a pair whose two frames disagree, pairs off
  the line alike in every color. With steady light the lower of the two answers is used; with unsteady light the
  color ratio alone, and the exposure-timing offset is not saved from that run. The **Shooting plan** now asks for a
  reference exposure at the start, the middle and the end, a 30-minute warm-up, and the camera off the panel.
- **Read noise in folder runs** counts every raw pixel in a measured pixel (both greens of a TG pixel; GitHub #1). It
  only moves the noise terms of faint stars on dark skies.
- **New version check** (GitHub #2). At start, in the background, FLUX asks GitHub (at most once a day) whether a newer
  release is out and, if so, says so on the status strip with a link to the release notes. Nothing about you is sent,
  nothing is downloaded, and it is silent when there is no internet. Switch it off on the Credits and sources page.
  Want an email for each release instead? On GitHub: **Watch → Custom → Releases**; or follow the feed
  `https://github.com/SHOBS-S/SHOBS-FLUX/releases.atom`.
- **History:** the Status column fits its text, and the run you pick is shown in full below the list.
- A bench re-run that cannot find a color's linear limit clears that color's old measured limit (a value you typed
  stays).

## New in 0.6.1

- **Bench linear limit: the last flat pair within ±0.5 % of the straight line** (GitHub #3). Before 0.6.1 FLUX used
  ±1 % and placed the limit where the curve was worked out to leave that band, past the last pair it had actually
  measured. Now the limit is a level FLUX has measured as linear, and the first pair outside the band ends the range
  (no stray pair is skipped; if brighter pairs come back in, the Bench page says so and suggests repeating that
  exposure). The profile's Linearity line ("within X % up to Y % of full scale") now runs to the linear limit, not
  to the top of the whole curve.
- **A profile saved before 0.6.1 keeps its old linear limit until the bench is run again.** Run Bench on the same
  ladder folder and Save: the new values come in as a new profile revision (Roll back can put the old one back).
  SHOBS-SCHED reads the new limit from then on.

## New in 0.6.0

- **Copy for AstroImageJ / EXOTIC / HOPS…** (Profiles page). For the camera or system profile you pick, the values
  those programs ask for, one block per program in its own field names and order: AstroImageJ's Aperture Photometry
  Settings ("CCD gain", "CCD readout noise", "CCD dark current per sec", the saturation and linearity warning
  levels), EXOTIC's initialization file ("Image Scale (Ex: 5.21 arcsecs/pixel)", camera type, binning, Bayer
  pattern and demosaic color: EXOTIC asks for no gain, read noise or dark current) and HOPS ("Camera gain in e/ADU",
  the saturation limit as a share of HOPS's 65,535 limit for 16-bit files, the star FWHM, HOPS's own binning (2 for a
  color camera), telescope and camera names). The plate scale is that of the camera's (binned) pixel. The dark current is read at the
  profile's sensor temperature. Every value says where it came from (measured, header, spec, typed by you, worked
  out, estimate); a value the profile does not have says "not measured yet". It goes to the clipboard, and **Save as
  .txt…** keeps a copy.
- Sky page: the nights table's headings are never cut off (at 100 %, 125 % or 150 % Windows scaling), and each
  heading says what its column means when you hold the pointer on it.
- A system profile's "Focal length in the header" (and TELESCOP) now follows the newest night saved into it (the
  Save window lists the change); before, it kept the first run's for ever. A folder of lights takes the median FOCALLEN of its lights, not the first one's.
- History: a saved Sky run names the on-sky log and night it saved ("…\onsky\2026-10-22__hd-219134__….json and 3
  more logs · 4 nights, 2026-10-19 to 2026-10-22"), not only the onsky folder. Runs saved by 0.5 name the nights
  recorded with them.
- Checkboxes tick with a check mark, not an ×.
- Folder of lights: the frame's sky is the clipped mean of the rings around the stars (the same 3-sigma clipping as
  the rest of the Sky page). A sky less than 5 ADU per camera pixel above the bias is too close to it to tell: the
  frame's sky is "not measurable" (the Findings say so), never a number it is not.
- The noise terms (which stars are only too faint to help, and scintillation) use the sky around each star (a
  folder run's own ring) and SHOBS-P's electrons per unit at that star, not the frame's median (the master flat
  moves it ±8 % across a field). A frame with no sky known is left out of them. The zero point is not changed.
- Folder of lights: every frame is measured (0.5 measured at most 150, every Nth). Only a folder of more than 600
  lights is cut down, to runs of consecutive frames spread through the night, so scintillation (C_Y) still compares
  each frame with its true neighbor; C_Y never compares across a gap in the frames (a flip, clouds, or between two
  runs). The Findings say when a folder was cut down.
- Star names match whatever the spacing or case: "HD219134" and "HD 219134" are one star (a hyphen or space
  between two digits still counts: TYC 123-4567-1 is not TYC 1234-567-1) (a re-run of a night
  spelled the other way replaces the first; the target is never used as a field star).
- Credits: SHOBS-P is cited by its concept DOI, 10.5281/zenodo.23417063 (every version).

## New in 0.5.3

- Save to system profile updates your existing profile even when this run's focal length came out a few mm
  different. ASIAIR writes the plate-solved focal length into FOCALLEN, so it moves from night to night (2898–2906 mm
  on a 14" RC); 0.5.2 named the profile from each run's focal length and offered to make a second one
  (ioptron-14-rc-2902mm beside ioptron-14-rc-2903mm). Now the same telescope name and camera within 3 % is the same
  profile: it keeps its name and focal length, and the Save dialog shows its current values.
- The "There is already a system profile…" warning only appears when the other profile's telescope name is
  different.

## New in 0.5.2

- Reads SHOBS-P 2.3.0's on-sky logs (log format 2). 0.5.1 refused them as "cannot be read". FLUX now uses the
  electrons per image unit that SHOBS-P writes at each star (gain, binning and the master flat's factor in it;
  rescaled to the camera profile's gain when there is one), so the zero point no longer comes out ~0.4 mag too faint
  on a color camera.
- Older SHOBS-P logs (format 1) are still read. Their scale leaves out the flat, so the Sky page says so and leaves
  their zero point out whenever a 2.3.0 night is there (their extinction, seeing, sky and C_Y still count). In the
  run history their zero point is a trend of its own, "Zero point, older logs". Older saved nights are judged again
  once by the 0.5.2 rules.
- A log written by a newer SHOBS-P than this FLUX can read is named that way ("update SHOBS-FLUX; the file is fine"),
  never "move or delete them".
- shobs_profile.py 1.2.0: on-sky logs have a format version of their own (ONSKY_FORMAT_VERSION 2). Copy it into
  SHOBS-P and SHOBS-SCHED at their next builds.

## New in 0.5.1

- Sky page: after Run the plots follow the new run; the folder line names the plate solution ("11 of 12
  plate-solved (TAN-SIP)"); a folder run can be marked **Imaging (astrophotography)**, and its star size is kept
  apart as "Seeing, imaging focus" (never mixed with photometry seeing); several runs of the same night count as one
  night; a folder run is recorded in the history only when you **Save** it (Run is a look). A one-time clean-up takes
  folder runs that 0.5.0 recorded but were never saved off the History page (nothing is deleted).
- History: older runs are judged again by today's rules and today's camera profiles (a +125-step defocused
  night is no longer "seeing in focus"; the old values are kept with the run); dark runs record read noise; old check runs say why; axis labels name the value and unit; nights with no
  focal length in their headers join their camera's setup.
- System report: camera QE in the band worked out from the maker's QE curve when the box is left blank; big numbers
  with separators (15,800); "(assumed)" shown wherever an assumed value is used; 0 mirrors explained; shared copies
  scrub whole file paths (spaces too) and date the PDF in UTC.
- Profiles: Roll back uses plain names and says which revision is in use; worked-out values (full well) are worked
  out again when their inputs change.
- The busy bar is green on the navy status strip, as in SHOBS-P and SHOBS-SCHED.

## New in 0.5

- The History page: trend plots of any value per setup and date range, with an event date for before / after; PNG
  and CSV export; runs can be taken off the page and put back. The run history database moves to version 2 (one new
  column; nothing is lost, and the upgrade is automatic).
- Profile roll-back on the Profiles page.
- The system report (History page → System report…), full or shared.

## Coming

| When | What |
| --- | --- |
| SHOBS-P 2.4.0 | SHOBS-P reads the profiles (its linear limit from FLUX, GitHub SHOBS-P #58) |
| Later | Multi-field Sky folders (mosaic panels) |

## Install (Windows)

Python 3.11 or newer with Tkinter (from [python.org](https://www.python.org/downloads/)). Unzip the folder (for
example to `C:\Astro\shobs_flux`), then double-click **Create shortcuts.bat** once: it gives SHOBS-FLUX its own
Python environment, installs NumPy, SciPy, Astropy and Matplotlib there, and puts a SHOBS-FLUX icon on the Desktop
and in the Start menu. **Run self-test.bat** checks the copy (it changes no data). Linux: `./run_linux.sh`
(`--desktop` adds a menu icon). Mac: double-click **Start SHOBS-FLUX.command**.

## Where the data lives

`~/.shobs/` (on Windows `C:\Users\<you>\.shobs\`), shared by the SHOBS apps:

| Folder / file | What |
| --- | --- |
| `cameras/` | Camera profiles: one per camera, gain, offset and binning |
| `systems/` | System profiles: one per telescope and camera, with values per band |
| `specs/` | Manufacturer's camera curves (gain, read noise, full well against the gain setting; dark current against temperature) |
| `history/` | Every earlier revision of a profile |
| `onsky/` | SHOBS-P's on-sky log: one file per reduction |
| `flux_runs.sqlite` | FLUX's run history |

The profile format (version 1) is defined in `shobs_profile.py`, one file copied unchanged into every SHOBS app
(SHOBS-P, SHOBS-SCHED, SHOBS-FLUX, SHOBS-DATA). The shared files are maintained centrally, never edited here:
`shared_manifest.json` lists them with their hashes, and the tests and the self-test check every copy against it.

## How to cite

Use SHOBS-FLUX's Zenodo DOI, [10.5281/zenodo.24115980](https://doi.org/10.5281/zenodo.24115980) (all versions; it
resolves to the newest). See CITATION.cff (GitHub shows it as "Cite this repository"). The Credits and sources page
gives the same line.

## License

GNU General Public License, version 3 or later. © 2026 Shiloh Hill Observatory.
