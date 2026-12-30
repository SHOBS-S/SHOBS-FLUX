# 10. The busy bar and messages

SHOBS-FLUX tells you what it is doing in three ways: a **busy bar** while it works, **message lines** when it has
finished, and the **status strip** along the bottom of the window for the latest news.

Every button also shows that your click landed: it turns darker while you press it (and, except the flat page
buttons down the left side, looks pushed in), as in the other SHOBS programs. A grayed-out button cannot be pressed
yet (there is nothing for it to do).

## The busy bar

Whenever SHOBS-FLUX is working on something that takes more than a moment, a busy bar appears at the **lower left of
the window**, in the status strip. A small **green** bar moves back and forth on the navy strip, and the words beside
it say what the program is doing. It is the same busy bar as in the other SHOBS programs.

![The green busy bar at the lower left of the window, on the navy status strip, during a bench run](img/10-busy-bar.png)

You see it while SHOBS-FLUX is:

| Job | The words say, for example |
|---|---|
| Checking a frame (Check image) | *Checking Light_HD 219134_30.0s….fit…*, then *Reading the frame…*, *Measuring the sky…*, *Finding stars…*, *Measuring stars…* |
| A bench run | *Bench run on Ladder 9Nov26…*, then *Reading headers… 10 of 162…* and *Reading frames… 54 of 162…* |
| A dark run | *Dark run on Darks…* |
| Opening SHOBS-FLUX | *Looking at your nights…*: the first look reads every on-sky log |
| Reading SHOBS-P's nights | *Reading the nights…*, then *Reading night 2 of 5…* and *Night 3 of 34: …* |
| Reading a folder of lights | *Looking at the folder of lights…*, then *Measuring Lights…*: *Reading the folder…*, *Asking the star catalog…*, *Matching the stars to the catalog…* |
| Leaving a night out or taking one out | *Working the numbers out again…* |
| Saving | *Saving…* |
| Making the system report | *Making the system report…* |
| Judging saved runs again (after an update, or when the camera's gain changed) | *Judging saved runs again…*, then *Learning system profile … again by today's rules…* |

A job's words change step by step. The bar itself moves back and forth; it never fills up. You can keep looking at
other pages while it works. When the job is done, the bar disappears and the result appears.

## Messages: ✔, ⚠ and ✖

Every message, on a page or in the status strip, carries an **icon as well as a color**, so it reads the same to
everyone:

| Icon | Color | Meaning | Example |
|---|---|---|---|
| **✔** | blue | Done, or good news | *✔ Camera profile zwo-asi2600mc-air__g100__o50__bin1 saved.* |
| **⚠** | dark amber on pale yellow | Needs your attention: a result to doubt, a step to take | *⚠ Sky noise does not match the gain and read noise in use …* |
| **✖** | red | Something did not work, or a frame has a real problem | *✖ No stars found to measure (clouds, a calibration frame, or very out of focus?).* |
| (none) | black | A plain note | *3 field stars saturated …* |

⚠ and ✖ are kept for things that matter. Routine things are plain notes: a few saturated field stars, a night that
was cloudy, a pair the panel flickered on that SHOBS-FLUX corrected.

## The status strip

The status strip along the bottom has two lines. The first is the latest news:

- at start, *Data folder: C:\Users\…\.shobs* (or a ✖ if the shared profile code failed its own check);
- after a run, its headline (*Bench run: gain 0.2571 e⁻/ADU …*, *✔ 3 nights added.*);
- after a bench save, *✔ Camera profile … saved.*;
- when a newer release is out, *SHOBS-FLUX … is available*, with a link to its release notes (chapter 2).

The second line is the credits line: *© Shiloh Hill Observatory    Methods: photon transfer (Janesick), CCD
equation (Howell)    Full list: Credits and sources*.

## Common messages

| Message | What to do |
|---|---|
| *✖ Check image failed (…). Details are in …\flux.log.* | The frame could not be read. Chapter 12. |
| *✖ … failed (…). Details are in …\flux.log.* | A run stopped with an error. The log has the details; please report it (chapter 12). |
| *⚠ Pick a value in the list first (a row with a unit).* | On the All values tab, pick a row before Set a value…. |
| *⚠ A camera profile with this name already exists: see the Systems page.* | Save as starting camera profile does not overwrite: run the bench, or type values on the Systems page. |
| *⚠ The file with your system names is damaged …* (or *✖ Not kept: …*) | `flux_systems.json` cannot be read, so your names, merges and Not now are not in use, and it is not written over. Move it away; the names go back to the worked-out ones, and no number is touched. |
| *✖ "…" is not a number.* | Set a value… wants a plain number (commas are fine). |
| *✖ The run history could not be written (is another FLUX open?).* | Close the other SHOBS-FLUX window. |
| *⚠ This folder gave no night to add: …* | See chapter 7. |
| *✔ … nights judged again by today's rules and camera gain … ✔ System profile … (revision …) learned again …* | After an update, or when the camera's gain changed (chapter 9). Nothing to do; Roll back on the Systems page puts the revision before back. |
| *Your camera profile was saved by an older SHOBS-FLUX with the gain per the camera's own ADU (…); it now holds … e⁻ per file ADU* | Once, for a 12- or 14-bit camera's starting profile saved before 1.3.0. Nothing to do; Roll back on the Systems page puts the old one back (and it is then left as you chose). |
| *Your camera profile was saved by an older SHOBS-FLUX with the gain per the camera's own ADU (…): FLUX divides it by … as it reads it, but SHOBS-P, SHOBS-SCHED and Copy for tools read it as it is …* | A 12- or 14-bit camera's starting profile saved before 1.3.0, with no measured bias level yet. Run darks with bias frames (Add data), then check a light again; or a bench run. |
| *Your camera profile holds the gain per the camera's own ADU, as you put it back …* | You rolled the profile back past the 1.3.0 correction. FLUX still divides as it reads; nothing to do. |
| *This folder run was saved by a SHOBS-FLUX older than 1.3.0 and does not say the camera's bit depth …* | A night from a folder run saved before 1.3.0, with no camera profile. For a 12- or 14-bit camera, read the folder again in Add data. |
| *⚠ Looks like dew from … UT: … Check the dew heater.* | Chapter 7. |

---

Previous: [9. Trends and the system report](09-trends-and-report.md) · Next: [11. Credits and citing](11-credits-and-citing.md)
