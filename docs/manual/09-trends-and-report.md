# 9. Trends and the system report

Each bench run, dark run and Check image, and each night you save, goes into SHOBS-FLUX's **run history**, with its
values, its date and what it read. The **Trends** tab of a system (chapter 8) draws any of them over time, and **System
report…** makes one PDF of a telescope and camera.

Use it to answer questions like: *Is my zero point falling?* (dirty mirrors, a dewed corrector, a failing coating)
*Did the collimation help the seeing?* *Has my camera's read noise changed?* *What is the sky like here in winter?*

## Picking what to see

- **Show:** **Telescope and sky** for the on-sky values of the setting you have open, or **Camera** for its bench and dark
  values.
- **Value:** anything it has a history for: zero point, extinction, seeing in focus and defocused, sky
  brightness, scintillation, the time between frames, gain, read noise, full well, linear limit, dark current…
  Each choice says how many points it has.
- **Dates:** **All dates**, **Last 30 days**, **Last 90 days**, **Last year**, or **These dates** with a **from** and
  **to** (type them as *2026-10-30*, *30 Oct 2026*, *30Oct26* or *10/30/2026*).
- **Before / after** (optional): pick one of the system's **events** (below), or type any date. The plot then shows the
  **mean before and after** it, so you can see whether it made a difference. A night counts as *after* from the evening of
  that date on. *(no split)* goes back to the plain plot.

## Events: what you did to the system

**Events…** keeps a list of what was done to this telescope and camera, and when: a collimation, a mirror cleaning, a
new filter, a dew shield on or off. Type the **Date** and **What was done** (or pick a suggestion) and press **Add**. To
correct one, pick it in the list, change it and press **Save the change**. **Remove** takes it off the list.

Every event is a thin purple line with a **number** on all of this system's trend plots, the one on the **Overview** tab
too. The list under the plot says what each number is. The system report marks them as well. An event older than the first
point on a plot is left out of that plot.

An event is a note for you: it changes no saved number, and SHOBS-FLUX does not judge the nights differently for it. The
list belongs to the system, so every gain and filter shows it. When you merge two systems their events come together, and
**Undo a merge…** takes them apart again.

> **Compare the same field.** With no filter (**Clear**), a star's color moves its zero point: the camera sees red light that
> the catalog's V magnitude leaves out. Two fields with different stars can sit 0.1 mag apart on the same clear night.
> When the fields before and after an event are not the same ones, SHOBS-FLUX says so (⚠) beside the numbers.

## The plot

Each night or run is a point with its error bar. On-sky points from **marginal** nights (the zero point drifted a
little) and **non-photometric** nights are marked differently from photometric ones, so a cloudy night does not pass
for a change in the system. A run **too short to judge the sky** (under 30 minutes) is a gray ring. The profile's value now is drawn as a line, with its uncertainty, and for a camera value
the **maker's spec** at your gain setting is drawn too.

**Export PNG…** saves the plot as a picture, stamped with the date-time group. **Export CSV…** saves its numbers
for a spreadsheet: date, value, uncertainty, unit, the band or color, the target, whether photometric, and the run
each came from.

## The runs of this setup

Below the plot, **Runs of this setup** lists every run: **Kind** (*bench*, *darks*, *night*, *saved* for the numbers a save wrote, *check*), **When**, **Status** (its
worst finding in a few words) and **What it read** (the folder, or the on-sky log and night). Pick a run to see it
in full under the list.

**Take off the trends…** takes a camera run off the plots: a test, a run with the wrong folder. Its values leave the trend
plots and the system report. **Nothing is deleted.** Tick **Show runs taken off** to see them (in gray) and **Put back** to
bring one back. No saved number changes.

A **night** is taken out on the **Nights** tab instead (chapter 8), because it counts in the profile. A night you
took off the page in 1.3.0 or earlier still counts in the profile, as it did then; **Put back** brings it back to the plots.

**After an update, or a new camera gain.** When a new SHOBS-FLUX judges nights differently (1.1.0 judges them in clear stretches,
chapter 7), it judges every saved run again the first time it starts, on the busy bar. Each run keeps the values it
had before inside it. Then each system profile is **learned again** from its saved nights and saved as a **new
revision**; the status strip names it.

The same happens when the **camera's gain** changes, because a bench run measured it or you typed one. A zero point counts
electrons, so 5 % more gain makes every zero point 0.06 mag brighter. SHOBS-FLUX works out all saved nights and the profile
again with the new gain, so the plot never mixes two. A night whose log is gone or damaged keeps its old value, with an
orange ring around it. To go back, use **Roll back…** on the Systems page (chapter 8).

## The system report

Open the system and press **System report…** for one PDF of a telescope and camera, to keep or to send to someone. Pick the **System**,
then:

- **For the photon budget:** the optics the report compares your measured throughput with. Type the ones you know:
  **Central obstruction** (diameter fraction), **Mirrors in the light path**, **Reflectivity of each mirror**,
  **Corrector / reducer transmission**, **Filter transmission in the band**, **Camera QE in the band**. A blank box is
  assumed (a typical value), and the report says so wherever an assumed value is used. What you type is kept in the
  system profile for next time. The camera QE in the band, if blank, is worked out from the maker's QE curve.
- **Before / after (optional):** one of the system's events or any date, as on the Trends tab.
- **Shared copy:** tick it for a copy to send. It leaves out the site (latitude, longitude, elevation) and every file
  location on your computer, and dates the PDF in UTC.

Press **Make report…** and choose where to save it.

The report's pages (seven for the Shiloh Hill system; the number depends on the data):

1. **System report** (the summary): the setup, the dates of the data, the key numbers.
2. **Camera** (two pages, the second per color): every camera value with its source, the other values it has had (SHOBS-FLUX's own measurement beside
   one you typed, say), and the maker's spec.
3. **On sky:** per band, the numbers and their nights plotted.
4. **Throughput:** your measured zero point against the **photon budget**: how many photons a star of a given
   magnitude delivers to your aperture, through the obstruction, mirrors, corrector, filter and the camera's QE (for
   a color camera, only its share of the pixels). The ratio says how much of the light your system really turns into
   counted electrons, against what the optics should allow.
5. **Over time:** the system's events, then the zero point and seeing with the events marked by number, and the before /
   after split if you picked one.
6. **Methods and caveats:** how each number was measured, and what it cannot tell you.

![A page of the system report: the on-sky numbers per band, with their nights](img/09-report-page.png)

> **Tip:** Make a report after each season, and keep them. Side by side they show your system's year.

---

Previous: [8. Systems](08-systems.md) · Next: [10. The busy bar and messages](10-busy-bar-and-messages.md)
