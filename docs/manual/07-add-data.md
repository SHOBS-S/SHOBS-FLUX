# 7. Add data

**Add data** is the one way in. It shows what is **waiting**; the Systems page shows what is **saved** (chapter 8). Saving
moves a night from one to the other, and nothing is saved before you have seen what it will change.

The page lists the nights **SHOBS-P** has finished. Two buttons at the bottom, after *Not from SHOBS-P?*, open the other
ways in:

- **A folder of lights…**: one night SHOBS-FLUX measures itself;
- **Flats, bias and darks…**: what the camera does (chapters 5 and 6).

**‹ Add data** brings you back to the list.

This chapter is about SHOBS-P's nights and a folder of lights. For each filter (green, red or blue for a color camera; each filter of a mono
camera) your nights give:

| Value | What it is |
|---|---|
| **Zero point** | The magnitude of a star that gives 1 e⁻/s through your system at airmass 1. Bigger is better: it is your system's light grasp, and it falls as mirrors get dirty. |
| **Extinction (k)** | How much fainter stars get per unit of airmass, in magnitudes. Your sky's clarity. |
| **Seeing** | Star size (FWHM) in arcseconds, in focus, and separately for each defocus you use. |
| **Sky brightness** | In magnitudes per square arcsecond (bigger = darker), from the dark-Moon nights first. |
| **Scintillation (C_Y)** | Young's coefficient: how much the atmosphere's twinkle adds to your noise. |
| **Time between frames** | Seconds lost between frames: download, saving and any delay set in the capture program. |

These are the numbers SHOBS-SCHED needs for its S/N and its verdicts (chapter 1). They never need a special night:
every night you reduce can add to them.

## SHOBS-P's nights

SHOBS-P 2.2.19.1 and later write an **on-sky log** in the data folder's `onsky` folder after every reduction: for every
frame, every cataloged star's light, its brightest pixel, the sky, the airmass, the seeing and the focus. The ones you
have not saved yet are listed as soon as you open the page: the **system** on the left, its **nights** beside it, one a
line, with the date, the star, the filter and the number of frames. The small words under a system say what is new about
it: *New system*, *New filter for this system*, or *New for this system: gain 120, offset 50, bin 1*.

- **Review and add** (green) reads that system's nights, with the ones already saved, and shows **What will change**.
  Nothing is saved yet. The busy bar runs meanwhile. Afterward you are back on this list for the next system, and **Open
  it** shows the one you just saved.
- **Not now** moves the nights listed there under **Older nights**. The next night of that telescope still shows up.
- **Re-runs:** only the newest log of each night, star and filter is listed.

When nothing new is left it says *You're all caught up.* The number beside **Add data** in the sidebar is how many systems
have new nights to review.

**Older nights** is folded; press it to open it. It holds the nights shot more than 30 days ago (unless SHOBS-P finished
them in the last week), the nights you put on **Not now** (**Put back** lists them again), and saved nights you only
**reduced again** (until your first save, only what you put on **Not now** is folded): add a night reduced again, and its new log takes the old one's place. Beside other nights, a night reduced again
starts unticked on the next screen.

Each older night has a small **Ignore** button, and a system with several has **Ignore all**: they leave the list for good.
Nothing is deleted, SHOBS-P keeps its files, and nights you have saved are not affected. **Ignored nights**, below the
older ones, lists what you ignored, with **Put back**. A night you reduce again in SHOBS-P shows up again.

A log that cannot be read is listed with ✖ and why. A log written by a newer SHOBS-P than this SHOBS-FLUX can read says
*update SHOBS-FLUX; the file is fine*.

## A folder of lights

For nights SHOBS-P has not reduced, or if you do not use SHOBS-P. Press **Folder of lights…** and pick **one night's raw
lights of one field** with cataloged stars (any field: a transit, a variable, an open cluster). Then:

- **These frames are**: **Photometry**, or **Imaging** for guided long exposures focused for pictures. An imaging run's
  star size is kept apart as *Seeing, imaging focus*, never mixed with photometry seeing. Its zero point, extinction and
  sky count as usual.
- **Color**: which color of a one-shot-color camera to measure (**Green (TG)**, **Red (TR)** or **Blue (TB)**). A mono
  camera uses each frame's **FILTER** instead, and the choice is grayed. A filter may be named with its system, in either
  order: *Johnson V*, *Bessell R*, *V (Bessell)*, *Cousins I*.

- **Site latitude, longitude and elevation**: where the frames were shot, for the airmass when they do not carry it. They
  start from SHOBS-P's settings; frames that carry their own site use that.

Press **Read the folder**. SHOBS-FLUX measures it itself and, when you save, writes the same kind of on-sky log, so both
sources are learned from in exactly the same way. It uses the frames' plate solution (ASIAIR writes one); without one it matches the first frame
to the catalog by itself, from the RA and Dec, pixel size and focal length in the header. It asks VizieR for the
field's catalog magnitudes once (APASS DR9, and Gaia DR3 for the rest), so this needs the internet. Every light is
measured; only a folder of more than 600 lights is cut down, to runs of frames in a row spread through the night. A
frame whose stars cannot be found, or where fewer than 30 % of them show (clouds), is left out with a line saying so.

**Las Cumbres Observatory (LCO) frames** (from 1.4.0): pick a folder of LCO's raw lights as its archive delivers them
(`.fits.fz`, names ending in `e00`). FLUX reads LCO's own header names for the frame type, site, gain and plate scale,
leaves out the overscan strip, and fills the New system window with that telescope's name, aperture and elevation. The name
holds the site (*LCO ELP 0m4-15* is in Texas, TFN is Tenerife, OGG is Hawaii), and so does the camera's
(*sq41 ELP 0m4-15*), because LCO moves cameras between sites: each telescope is a system of its own,
never mixed with yours or another site's. SHOBS-P's nights of LCO frames wait as *LCO Texas sq41* and so on; their aperture (350 mm for the 0.4 m telescopes
with a QHY600) and the site elevation, from LCO's own list of its sites, are filled in. A raw frame's sky coordinates only say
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

## A new system

When the nights come from a telescope SHOBS-FLUX does not know, the **New system** window opens, its boxes filled from
the headers. Your own telescope's name, aperture and elevation are filled in when the focal length fits it. This window
also opens for the first night of a camera you have only measured on the bench. Change any box:

- **Name in SHOBS-FLUX**: what you want to call it. Only SHOBS-FLUX uses it, and you can change it at any time.
  Two systems cannot have one name.
- **Telescope (as in SHOBS-SCHED)**: the telescope alone, for example *iOptron 14 RC*. SHOBS-SCHED finds the profile by
  this name, so for your own telescope it must read as it does in SHOBS-SCHED's Setup.
- **Aperture (mm)** and **Site elevation (m)**, for the scintillation. The site is never stored in a profile.
- **Focal length (mm)** and **Pixel size (µm)**.
- **Starting camera numbers**: the gain from the header, and the read noise and linear limit if you know them. Blanks are
  fine: a bench run measures them.

**Looks right, read its nights** goes on. **Cancel** goes back to the list, and the nights stay waiting. SHOBS-FLUX asks
only the first time: later nights go straight to that system.

**It is the same as one I have**: choose this when a capture program or driver changed the camera's name, so your own
telescope turns up as a stranger. Pick the system it really is. SHOBS-FLUX remembers both names, and nights of either go
to that system from now on. When the telescope and the make of camera match a system you have, the list says
*New camera name. Is it …?* and the window waits for you to say which it is.

## What will change

One system and setting is shown at a time, and each is saved on its own; the line at the top says which one this is and
what comes next.

The table has, for each filter, every number **Now**, **With these nights**, the **Change**, and the **Nights behind it**
(*28 → 30*). The new numbers are worked out from the nights you have saved for this setting plus the ones still ticked
here. A night that is still waiting is never in them.

Only the filters of the nights you are adding are listed, and only they change.

**The nights** lists what you are adding and what SHOBS-FLUX says of each: *used*, its worst finding, or why its zero
point is set aside.

- **Untick a night** to leave it out. The table works itself out again, and the night stays waiting.
- **Look at this night…** opens its findings and pictures:

- that night's **zero point against airmass**, with the fitted line (its slope is the extinction);
- its **timeline**: the zero point at airmass 1 through the night (hours UT), the **clear stretches shaded green**
  (their frames in blue, the rest gray), thin cloud gray, **dew** red-orange and **cloud or haze** blue-gray, each
  named in the legend, and the **meridian flip** as a dotted line;
- **every night's zero point**, the chosen night marked;
- **every night's seeing**.

Above the table, SHOBS-FLUX says what needs a look before you go on, for example that several steady nights all sit below
your established zero point, or that saved nights can no longer be read. **After you save** says what the other SHOBS programs will use. If you typed some of
these values yourself, **Keep the values you typed yourself (don't replace them)** appears; tick it to keep them.

- **Save to this system** keeps the numbers, and the old ones as an earlier revision (**Roll back…**, chapter 8).
- **Skip this one** goes on without saving it.
- **Back** returns to the list. What you have not saved is still waiting.

After the last one, the Systems page opens on what you saved.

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
  *probably thin cloud*. It is a plain note and does not count as clear. In **Clear (CV)** the first of these limits is
  **0.10 mag**: with no filter the zero point moves with the colors of the stars, so a field of bluer stars sits up to
  about 0.1 mag lower in a perfectly clear sky. The price: in Clear, steady thin cloud of 0.05 to 0.10 mag can pass.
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

## When things go wrong

| You see | What it means |
|---|---|
| *SHOBS-P's nights (none waiting)* | Everything is saved, or SHOBS-P has not written any log: it needs 2.2.19.1 or later, and a reduction. Or use A folder of lights. |
| *this system was saved again since these nights were read …* | Another SHOBS-FLUX window saved it meanwhile. Nothing was written over: press Back and read the nights again. |
| *⚠ … nights behind the numbers now cannot be found any more …* | Their logs were moved or deleted from the `onsky` folder, or are damaged, or an older SHOBS-FLUX used them without noting them in the run history. Saving now would rest the numbers on fewer nights than before, so SHOBS-FLUX asks first. Put the files back, or skip. |
| *✖ The folder with SHOBS-P's on-sky logs cannot be read …* | The message names the folder and the reason, for example a network drive that is off. Put that right and open the page again. |
| *✖ The run history cannot be read …* | SHOBS-FLUX cannot tell which nights are saved, so it reads and saves nothing. Close any other SHOBS-FLUX window and try again; if it stays, see chapter 12. |
| *not photometric: clouds or haze* | Cloud or haze all through: no 30-minute stretch held steady. It still counts for seeing, sky and C_Y. |
| *⚠ Looks like dew from … UT* | The zero point faded smoothly and did not come back, with the stars growing or the sky brightening. Check the dew heater; the clear part before it still counts. |
| *Probably thin cloud …* | A steady stretch, but more than 0.05 mag (0.10 in Clear) fainter than your usual zero point. If a whole field always does this, its catalog stars may be off rather than the sky. |
| *⚠ … nights held steady but all sat about … mag below your established zero point …* | Several steady nights agree with each other but sit below the profile's zero point, so none counts as clear. Clean the optics; if the system really changed, set the zero point on the Systems page (Set a value…). |
| *Steady but too short to count …* | Clear, but cut short by a gap or the meridian flip before it reached 30 minutes. |
| *Pier-side zero-point step …* | The two sides of the meridian flip differ. Not cloud: the flat does not match both pier sides. |
| *⚠ its zero point is set aside: disagrees with the other nights …* | That night's zero point disagrees with the others (dew on the optics? the wrong flat?). |
| No zero point for a band | No photometric night in that band yet. |
| *⚠ This folder gave no night to add: …* | The folder's frames could not be matched to the catalog, or clouds hid the stars. The message says which. |
| A catalog failure | VizieR did not answer. Try again later (a mirror is asked when the main one is down). |

---

Previous: [6. Camera: the dark run](06-dark-run.md) · Next: [8. Systems](08-systems.md)
