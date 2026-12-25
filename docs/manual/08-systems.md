# 8. Systems

SHOBS-FLUX opens on **Systems**: what is **saved**, and only that. What is still waiting is on **Add data** (chapter 7).

A **system** is a telescope with a camera. Inside it, a **setting** (gain, offset and binning) holds the camera's numbers,
and each **filter** inside a setting holds the sky's numbers. So:

- a new filter needs no new bench run: every filter of a setting shares the camera's numbers;
- a new gain does need one: it is another setting;
- another camera on the same telescope is another system.

## The list

One line per system: its name, how many **nights** are saved and the **last** of them. Press **Open** to see its numbers.
It opens on the gain, offset and binning most of its nights are saved in; the others are in the pulldowns.

Waiting nights are not on this page. The number beside **Add data** in the sidebar says how many systems have some.

## One system

**What to look at** has five pulldowns: **System**, **Gain**, **Offset**, **Binning** and **Filter**. They list saved data
only. A grayed one has a single choice, so there is nothing to choose. When
two profiles share one gain, offset and binning (a telescope saved under two names, say), both are listed under **Gain**,
each with what sets it apart, for example *100 (iOptron 14 RC)* and *100 (no focal length)*.

If you renamed your telescope in SHOBS-P and saved nights under both names in an earlier SHOBS-FLUX, SHOBS-FLUX recognizes
that: all the nights count under the newer name, and new ones go there. The profile with the earlier name stays, with the
numbers it had, and says so. If your camera has only V nights saved, V is the
only filter.

The heading gives the system's name, its saved nights and the last of them. **System report…** makes the PDF (chapter 9).
**‹ All systems**, or **Systems** in the sidebar, goes back to the list.

Every tab follows the filter you pick, except **Camera bench** and the camera's own numbers: every filter shares those.

| Tab | What it shows |
|---|---|
| **Overview** | The telescope and sky numbers SHOBS-SCHED uses, the camera's numbers SHOBS-P and SHOBS-SCHED use, each with where it came from (*30 nights*, *Flats, 9 Nov 2026*, *Header*, *Data sheet*), and the zero point night by night. When every run was too short to judge the sky (under 30 minutes, as an LCO visit often is), it shows each run's zero point at its own airmass, *not counted*. |
| **Nights** | Every saved night of this filter, newest first, and what SHOBS-FLUX says of it in a few words: *Used*, *Cloudy, zero point not used*, *Zero point drifted, kept in reserve* (used only when there is no clean night). |
| **Camera bench** | The camera's numbers with where each came from, its date and the maker's spec. To measure them again: **Add data**, **Flats, bias and darks…** (chapters 5 and 6). |
| **Trends** | Any value over time, and the runs behind it (chapter 9). |
| **All values** | Every value of the profile with its source, date and note. |

### Taking a night out

On the **Nights** tab, pick a night. **Look at this night…** opens its findings and pictures. **Take out of the profile…**
leaves it out: the sky numbers are worked out again from the nights that stay, and saved as a new revision. A number that
no remaining night gives goes too; numbers you typed stay. The night stays in the list, in gray, and **Put back into the
profile…** undoes it. If you reduced the night more than once, every reduction goes out. Nothing is deleted.

A night cannot come back when its on-sky log is gone, and no night can be taken out while another one's log is missing:
the numbers could not be worked out again without losing what that night gave.

## All values

**Show** picks the telescope and sky, or the camera. The line under it gives the profile's format, its **revision**, when
it was updated and by what, how many earlier revisions are kept, and its file's place on disk.

| Column | What it is |
|---|---|
| **Name** | The value, grouped: the camera as a whole, then each color; for a system profile, the telescope, the plate scale, each band and the cadence. |
| **Value** | The number (or the text, for a telescope name). |
| **Unit** | e⁻/ADU, e⁻, ADU, mag for 1 e⁻/s, mag/airmass, arcsec… |
| **Source** | *measured*, *header*, *spec*, *estimate*, *typed* or *worked out* (chapter 1). |
| **Date** | When it was measured or typed. |
| **Note** | How it was measured, and from what: *photon transfer curve, flat pairs*; *color ratio (light-free), one curve for the sensor …*; *10 nights (2026-09-25 to 2026-11-08)*. |

**Open the data folder** opens the `.shobs` folder in Explorer.

## The buttons along the bottom

**Set a value…** and **Roll back…** work on the **All values** tab, and take you there first.

### Set a value…

Sometimes you know better than any run: a linear limit you have checked yourself, a gain from a lab test. Pick the value's
row on the **All values** tab (a row with a unit), press **Set a value…** and type the number. It is saved with the source
*typed* and today's date, and wins over header, spec and estimates until a run measures it. Values worked out from the one
you changed are worked out again (the full well from the gain, say), and the message names them.

A value you typed is kept when you save later nights or a later run, if you tick **Keep the values you typed yourself
(don't replace them)** before you save.

### Roll back…

Every save, whether a bench run, a dark run, nights you add or a typed value, keeps the revision before it in the data
folder's `history` folder. Nothing is ever lost.

Choose the numbers under **Show** on the **All values** tab and press **Roll back…** to see them. The **Roll back** window lists the earlier revisions: **Revision**, **Replaced on**,
**Written by** and **Differs from now**. Pick one, and the lower table shows each value **in that revision → in the
revision in use now**. Press **Put it back** to use it again.

A roll-back is saved as a **new** revision (the one in use now is kept too), so it can itself be undone, and the
revision number only ever goes up. The status strip says *✔ … rolled back to revision ….* SHOBS-P and SHOBS-SCHED
always read the newest revision.

![The Roll back window: the earlier revisions, and how one differs from the profile now](img/08-roll-back.png)

### Rename…

Changes what SHOBS-FLUX calls the system. The telescope's name in the profile, which SHOBS-SCHED looks for, does not
change.

### Telescope…

The telescope's **aperture** and your **site elevation**, for the scintillation. The aperture goes into every gain, offset and
binning of that telescope; the elevation stays in SHOBS-FLUX and is never stored in a profile. They count from the next nights you save.

### Merge with another… and Undo a merge…

When a capture program or driver changes the camera's name, one telescope and camera turns into two systems. **Merge with
another…** joins them: both show under this name, and new nights of either go there. No saved number changes. **Undo a
merge…** takes them apart again.

SHOBS-P and SHOBS-SCHED do not know about merges: they look for a profile by the camera name in the header or in Setup. If
your capture program now writes the new name, SHOBS-P finds no camera profile under it until you save a bench run made with
that name.

### Copy for AstroImageJ / EXOTIC / HOPS…

If you also reduce with another program, it wants some of these numbers too. Choose the telescope and sky, or the camera,
under **Show** on the **All values** tab and press **Copy for AstroImageJ / EXOTIC / HOPS…**. The window gives one block per program, in that program's **own
field names and order**, ready to type or paste:

- **AstroImageJ**, its *Aperture Photometry Settings*: *CCD gain*, *CCD readout noise*, *CCD dark current per sec*,
  the saturation and linearity warning levels, and the pixel scale.
- **EXOTIC**, its initialization file: *Image Scale (Ex: 5.21 arcsecs/pixel)*, the camera type, binning, and the
  demosaic format and color for a color camera. (EXOTIC asks for no gain, read noise or dark current.)
- **HOPS**: *Camera gain in e/ADU*, the saturation limit as a share of HOPS's own 65,535 limit, the star FWHM,
  HOPS's own binning (2 for a color camera) and the telescope and camera names.

Every value says where it came from (*measured*, *from the FITS header*, *manufacturer's spec*, *typed by you*,
*worked out*, *estimate*). A value the profile does not have says *not measured yet*, never a made-up number. The
dark current is read at the profile's sensor temperature; the plate scale is that of the camera's (binned) pixel. A
camera profile alone has no telescope, so it has no plate scale (unless exactly one system profile uses that
camera).

As soon as the window opens, it is all on the clipboard (*✔ Copied to the clipboard.*), so whatever was on the
clipboard before is replaced. **Copy to the clipboard** copies it again; **Save as .txt…** keeps a copy.

> **Tip:** This is where the measured gain goes into AstroImageJ. It reads EGAIN from the header otherwise, and the
> header's figure is the driver's, not your camera's (chapter 5).

![The Values for AstroImageJ, EXOTIC and HOPS window](img/08-copy-for-tools.png)

## Spec curves

The makers' curves: gain, read noise, full well and dynamic range against the gain setting, and dark current against
the sensor temperature, as their charts show them. SHOBS-FLUX uses them for values nothing has measured yet (the
*spec* tag), and draws them under your measured points (**Against the spec** on a bench run).

Press **Spec curves** under TOOLS in the sidebar. The window lists your spec files and the ones SHOBS-FLUX comes with (ZWO ASI2600MC and
ASI2600MM Pro, LCO's QHY600 cameras, and the Andor iKon-L 936 BV). Pick a **Spec**, and everything it holds shows at once:
gain, read noise, full well, dynamic range, dark current and quantum efficiency (QE), with what you have measured on it.
A camera that runs at one setting (LCO's, the Andor) has one number where the others have a curve.

- **Edit points…** opens the numbers behind the curves: pick a curve, then **Add**, **Change** or **Delete** a point by hand
  (from the maker's chart). Press **Save** in the Spec curves window to keep them. A built-in spec you change is
  saved as **your own copy**, which SHOBS-FLUX then uses in its place.
  A copy that says the same as the built-in one is not listed twice.
- **New…** starts a spec for a camera SHOBS-FLUX does not know. When a spec arrives after a camera's profile was made,
  its numbers replace what was only a guess (*estimate*); measured, typed and header values stay.
- Two of them are found without the camera's own name. Every **LCO 0.4 m** camera (*sq31*, *sq41* and so on) uses the QHY600
  spec. An **Andor** frame names only its driver, so the iKon-L spec is used when the camera profile's sensor says
  *DZ936N-BV*; a new gain or binning of that camera takes the sensor over. If yours does not say it, pick the iKon-L spec,
  add the driver's name (INSTRUME in the frames' header) to **Cameras it fits**, and press **Save**.
- **Import…** takes a spec file someone has shared (it is checked first); **Export…** writes the one on screen to a
  file to share.
- Two points at the same gain setting make a **jump**: a camera switching to its high-conversion-gain mode (the
  second applies from that setting up).

![The Spec curves window: all the curves of the ASI2600MC, with the measured points on them](img/08-spec-curves.png)

## What is in a profile

Behind each setting are two small files: a **camera profile** and a **system profile**.

A camera profile holds, for the camera as a whole and for each color: gain, read noise, bias level, full well,
saturation, linear limit, dark current (with its temperature curve), hot pixels, edge glow, the exposure-timing
offset and the peak QE.

A system profile holds the telescope (name, aperture, focal length, central obstruction, mirrors and their
reflectivity, corrector and filter transmission, the camera's QE in the band: most of these are only for the system
report, chapter 9), the plate scale, and per band the zero point, extinction, seeing in focus and per defocus, the
imaging seeing, sky brightness and scintillation, and the cadence.

The profiles are small JSON files in a shared format (version 1), defined in `shobs_profile.py`, one file copied
unchanged into each SHOBS program, so SHOBS-P and SHOBS-SCHED read the profiles exactly as SHOBS-FLUX writes them. You do not need to open them; if you do, never edit them by hand while a
SHOBS program is running.

The names and merges you give systems, the nights you put on **Not now** or **Ignore**, and a renamed telescope SHOBS-FLUX
recognized, are kept apart from the profiles, in `flux_systems.json` in the data folder.

---

Previous: [7. Add data](07-add-data.md) · Next: [9. Trends and the system report](09-trends-and-report.md)
