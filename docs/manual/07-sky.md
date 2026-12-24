# 7. Sky

The Sky page learns what your **telescope, camera and sky** do from ordinary nights of photometry. For each band
(green, red or blue for a color camera; each filter for a mono camera) it measures:

| Value | What it is |
|---|---|
| **Zero point** | The magnitude of a star that gives 1 e⁻/s through your system at airmass 1. Bigger is better: it is your system's light grasp, and it falls as mirrors get dirty. |
| **Extinction (k)** | How much fainter stars get per unit of airmass, in magnitudes. Your sky's clarity. |
| **Seeing** | Star size (FWHM) in arcseconds, in focus, and separately for each defocus you use. |
| **Sky brightness** | In magnitudes per square arcsecond (bigger = darker), from the dark-Moon nights first. |
| **Scintillation (C_Y)** | Young's coefficient: how much the atmosphere's twinkle adds to your noise. |
| **Time between frames** | Seconds lost between frames: download, saving and any delay set in the capture program. |

These are the numbers SHOBS-SCHED needs for its S/N and its verdicts (chapter 1), and the ones the History page
follows over time.

The Sky page never needs a special night: every night you reduce adds to it.

![The Sky page after a run: the nights table, the night's pictures, and the Findings](img/07-sky-page.png)

## Where the nights come from

Pick the **Source** at the top left.

**SHOBS-P's on-sky logs (every night).** SHOBS-P 2.2.19.1 and later write an **on-sky log** in the data folder's
`onsky` folder after every reduction: for every frame, every cataloged star's light, its brightest pixel, the sky,
the airmass, the seeing and the focus. The line under the Source says how many logs there are. Nothing more is
needed: SHOBS-FLUX learns from all of them.

**A folder of lights.** For nights SHOBS-P has not reduced, or if you do not use SHOBS-P. Press **Folder of
lights…** and pick **one night's raw lights of one field** with cataloged stars (any field: a transit, a variable,
an open cluster). Then:

- **Color**: which color of a one-shot-color camera to measure (**Green (TG)**, **Red (TR)** or **Blue (TB)**). A
  mono camera uses each frame's **FILTER** instead.
- **These frames are**: **Photometry**, or **Imaging (astrophotography)** for guided long exposures focused for
  pictures. An imaging run's star size is kept apart as *Seeing, imaging focus*, never mixed with photometry seeing.
  Its zero point, extinction and sky count as usual.

SHOBS-FLUX measures the folder itself and, when you save, writes the same kind of on-sky log, so both sources are learned from in
exactly the same way. It uses the frames' plate solution (ASIAIR writes one); without one it matches the first frame
to the catalog by itself, from the RA and Dec, pixel size and focal length in the header. It asks VizieR for the
field's catalog magnitudes once (APASS DR9, and Gaia DR3 for the rest), so this needs the internet. Every light is
measured; only a folder of more than 600 lights is cut down, to runs of frames in a row spread through the night. A
frame whose stars cannot be found, or where fewer than 30 % of them show (clouds), is left out with a line saying so.

**Las Cumbres Observatory (LCO) frames** (from 1.4.0): pick a folder of LCO's raw lights as its archive delivers them
(`.fits.fz`, names ending in `e00`). FLUX reads LCO's own header names for the frame type, site, gain and plate scale,
leaves out the overscan strip, and fills the Telescope boxes with that telescope's name, aperture and site. The name
holds the site (*LCO ELP 0m4-15* is in Texas, TFN is Tenerife, OGG is Hawaii), and so does the camera's
(*sq41 ELP 0m4-15*), because LCO moves cameras between sites: each telescope gets its own setup and its own profile,
never mixed with yours or another site's. For SHOBS-P's logs of LCO nights, type the aperture (350 mm for the 0.4 m
telescopes with a QHY600) and the site once per telescope. A raw frame's sky coordinates only say
where the telescope was told to point, so FLUX places the stars by matching them to the catalog. That needs stars in
focus: on a strongly defocused night (HD 219134 at 0.25 mm, for example) the run stops and says there are too few
round stars. Reduce such a night in SHOBS-P and use its on-sky log. A raw frame of an LCO 1 m camera comes in several
pieces and is skipped with a line saying so. LCO's reduced frames (`e91`) can be used, but like any frames calibrated
by other software they give seeing and sky shape only, no zero point.

**If you use SHOBS-DATA** (from 1.2.0): the **Folder of lights…** picker opens in SHOBS-DATA's library when FLUX has no
folder of its own to start from. When SHOBS-DATA's **Quality check** has been run on that night, the line under the
folder adds its verdict as a plain note, for example *SHOBS-DATA's quality check (3 Dec 16:20) called this night
marginal: Cloud came and went… FLUX judges the night itself, by its photometric stretches.* It is shown only: no
frame is left out because of it, and the clear stretches below decide what FLUX learns from the night. Without
SHOBS-DATA nothing changes.

A run, of either source, is a look until you **Save** it: only saved nights go into the run history.

## The setup and the telescope

**Setup.** When the logs hold more than one telescope or camera setting, pick yours: each setup is a camera
setting with a focal length. A log belongs to a setup when its focal length is within 3 % (ASIAIR writes the
plate-solved focal length, which moves a few mm from night to night).

**Telescope.** Type:

- **Telescope name**, as you want to see it (for example *iOptron 14 RC*). It names the system profile;
- **Aperture (mm)** and **Site elevation (m)**, for the scintillation;
- **Site latitude (°)** and **Site longitude (°, east +)**, only needed when your frames do not carry the airmass.

The site is never stored in a profile: each SHOBS program keeps its own.

## Running it

Press the green **Run**. The busy bar runs while the logs (or the folder) are read and judged. The status strip
gives the headline, for example *On-sky run: 33 nights (29 photometric); zero point TG 20.589 ± 0.003, k 0.190,
seeing 4.4″.*

## How nights are judged

For every frame and every cataloged field star, SHOBS-FLUX works out a zero point: the star's catalog magnitude
plus 2.5 log₁₀ of its electrons per second. It uses every cataloged star in the field, whatever role the star had
in the reduction (comp, check or none), but never the target. Stars are **set aside**, each with the reason, when:

- they are **saturated** (their brightest pixel at or over the camera profile's linear limit) in more than a fifth of
  the frames;
- their **catalog magnitude disagrees** with the rest by more than 0.15 mag and 4 robust sigma (a wrong catalog value,
  or two stars blended);
- they **vary**: their own scatter is more than three times the rest's;
- they were measured in **too few frames**, or are **too faint to help**.

The frames' zero points are then moved to airmass 1 with the extinction: ZP(X) = ZP₁ − k (X − 1).

**Photometric stretches (1.1.0).** A night is not judged as one block. Its zero points are put in **10-minute
bins**, and SHOBS-FLUX looks for **clear stretches**: runs of bins whose lowest and highest are within 0.05 mag of
each other (and within 0.025 mag rms). Thin cloud, haze and dew move them; photon noise and scintillation average out
in the bins, so a noisy but clear night still passes. A stretch must be at least **30 minutes and three bins** long,
with at least ten frames. It never runs across a **meridian flip** (each pier side is judged on its own) or across a
gap of more than one empty bin.

So a five-hour run with an hour of cloud still gives its four clear hours. The Findings say how much of the run was
clear and when, for example *✔ Photometric for 4.1 of 5.0 h (22:10–00:20, 01:15–03:10 UT)*. A night with no clear
stretch is *not photometric*; one with fewer than three bins is *too short to judge*.

- **Each stretch has its own zero point.** The night's zero point is their weighted mean, so across nights each
  night still counts once.
- **Extinction** is measured only in a stretch that spans at least **0.25 in airmass** (and gives a sensible slope).
  The stretches are then judged again with that k. Without one, the night uses the profile's measured k, or a
  typical value for the band, and says which.
- **Thin cloud guard.** A stretch that is steady but whose zero point is more than **0.05 mag fainter** than your
  established zero point (the system profile's), or than the night's clearest stretch on the same pier side, is
  *probably thin cloud*. It is a plain note and does not count as clear.
- **The meridian flip.** When both pier sides have clear stretches, the difference between their zero points is
  reported as a *pier-side zero-point step*. It is not cloud: it says the flat does not match both sides exactly.
- **Marginal.** A stretch whose zero point climbed or fell steadily by 0.03 mag or more is **marginal**. A night
  with only marginal stretches is used for the zero point and extinction only when there is no clean photometric
  night.

**Dew or cloud?** The parts of the night outside the clear stretches are looked at too:

- **Dew:** the zero point fades **smoothly** for at least half an hour and does not come back later, while the
  **stars grow** (8 % or more) or the **sky's own light rises** (5 % or more; dew scatters light). That is something
  you can fix, so it gets a ⚠: *⚠ Looks like dew from 02:56 UT: … Check the dew heater.* The time dew started is kept
  with the night. A fade on its own, with steady stars and sky, could be dew or haze, so it is not called dew.
- **Clouds or haze:** anything else: a ragged fade, one that clears again, or a smooth fade with no sign of dew. A
  plain note: clouds are what they are.
- **Steady but too short:** a part that held steady but was cut short (by a gap or the meridian flip) before it
  reached 30 minutes. A plain note; it is not cloud.

**What each night counts for.**

- The **zero point** and the **extinction** come from the clear stretches only, each night once. A night that
  disagrees with the others (3-sigma, across nights) is **set aside**, not averaged in.
- **Seeing, sky, scintillation and the time between frames** count from every usable night, photometric or not.
- **Seeing** is kept apart for defocused nights. A night is **defocused** when its stars are much bigger than the
  same setup's in-focus nights (more than 2.2 times the night's best in-focus run, or matching a defocus already
  known; 7″ is the rule only when there is nothing to compare with); when the same night also has an in-focus run, the defocus is named
  by the focuser offset (*defocus +125*).
- **Sky brightness** comes from the darkest nights (Moon under 25 % lit) when there are any.
- **The time between frames** is the **lowest** run's: a delay set in the capture program only ever adds.

**Re-runs.** Only the newest log of each night, target and band counts. If you reduce a night again in SHOBS-P, the
new log replaces the old one, which is listed in gray as *older run of this night (not counted)*. A log that cannot
be read is listed with ✖ and why. A log written by a newer SHOBS-P than this SHOBS-FLUX can read says *update
SHOBS-FLUX; the file is fine*.

## The nights table

Each night's row:

| Column | What it is |
|---|---|
| **Night** | The evening's date (*imaging* for an imaging run). |
| **Target** | The field, as the log names it. |
| **Band** | TG, TR, TB (a color camera's green, red or blue pixels) or a mono camera's filter. |
| **Frames** | Frames used. |
| **From** | SHOBS-P (its on-sky log) or FLUX (a folder of lights). |
| **Zero point** | That night's zero point at airmass 1. |
| **k** | The night's own extinction, or the one used and where it came from. |
| **Photometric** | ✔ (clear all run), the clear share when only part was (*✔ 2.9/4.9 h*), *marginal*, or — (no clear stretch). |
| **Seeing ″** | Its FWHM in arcseconds, with *defocused*, *defocus +125* or *imaging* when so. |
| **Sky mag/″²** | Its sky brightness. |
| **C_Y** | Its scintillation coefficient. |
| **Between frames s** | Seconds lost between its frames. |
| **Status** | What the night was used for (*used*), its worst finding (*⚠ Looks like dew …*, *⚠ set aside: …*), or a plain *not photometric: clouds or haze*. |

Hold the pointer on a heading for what its column means. A cell too narrow for its words (a long Status or Seeing)
shows them whole when you hold the pointer on it.

## The pictures and the findings

**Pick a night** in the table for its pictures on the left:

- that night's **zero point against airmass**, with the fitted line (its slope is the extinction);
- its **timeline**: the zero point at airmass 1 through the night (hours UT), the **clear stretches shaded green**
  (their frames in blue, the rest gray), thin cloud gray, **dew** red-orange and **cloud or haze** blue-gray, each
  named in the legend, and the **meridian flip** as a dotted line;
- **every night's zero point**, the chosen night marked;
- **every night's seeing**.

![One night picked (16 Nov 2026, MP UMa): thin cloud, then dew; its timeline and the ⚠ in its findings](img/07-sky-night.png)

On the right, the **Findings** tab says what the run found: with no night picked, how many hours of the runs were
clear and which nights looked like dew; for the picked night, its clear stretches, dew or cloud, its stars set aside
and why, and its extinction. The **Values** tab lists every value the system
profile would get, **Now** and **Measured**.

## Saving to the system profile

Press **Save to system profile…**. The window lists each value, **Now** and **Measured**, per band. The note *The site
is never stored in a profile: each app keeps its own.* is a reminder. Tick **Keep the values you typed yourself
(don't replace them)** if you have typed some. Press **Save**; the status strip says *✔ System profile … saved.*

The system profile is named from the telescope name, focal length and camera. The same telescope name and camera
with a focal length within 3 % is the same profile: it keeps its name and its focal length. If another profile for
this camera at this focal length has a different telescope name, a ⚠ in the window says so.

Every night you save goes into the run history once, for the History page. A run you don't save is a look only: it is not in the history.

> **Tip:** Run the Sky page now and then, after a few new nights, and save. The zero point and extinction then
> follow your system through the seasons, and the History page shows it.

## When things go wrong

| You see | What it means |
|---|---|
| *No on-sky log files yet in …* | SHOBS-P has not written any: it needs 2.2.19.1 or later, and a reduction. Or use A folder of lights. |
| A night with — under Photometric | Cloud or haze all through: no 30-minute stretch held steady. It still counts for seeing, sky and C_Y. |
| *⚠ Looks like dew from … UT* | The zero point faded smoothly and did not come back, with the stars growing or the sky brightening. Check the dew heater; the clear part before it still counts. |
| *Probably thin cloud …* | A steady stretch, but more than 0.05 mag fainter than your usual zero point. If a whole field always does this, its catalog stars may be off rather than the sky. |
| *⚠ … nights held steady but all sat about … mag below your established zero point …* | Several steady nights agree with each other but sit below the profile's zero point, so none counts as clear. Clean the optics; if the system really changed, set the zero point on the Profiles page (Set a value…). |
| *Steady but too short to count …* | Clear, but cut short by a gap or the meridian flip before it reached 30 minutes. |
| *Pier-side zero-point step …* | The two sides of the meridian flip differ. Not cloud: the flat does not match both pier sides. |
| *⚠ set aside: …* | That night's zero point disagrees with the others (dew on the optics? the wrong flat?). |
| No zero point for a band | No photometric night in that band yet. |
| *⚠ On-sky run: the folder of lights gave no night to learn from.* | The folder's frames could not be matched to the catalog, or clouds hid the stars. The Findings say which. |
| A catalog failure | VizieR did not answer. Try again later (a mirror is asked when the main one is down). |

---

Previous: [6. Camera: the dark run](06-dark-run.md) · Next: [8. Profiles](08-profiles.md)
