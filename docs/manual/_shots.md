# Screenshots (SHOBS-FLUX manual, 1.3.0 edition)

**1.3.0 (13 Dec 2026):** every shot retaken from 1.3.0 (`Retake 1.3.0 shots.bat` = Take FLUX shots.bat, all steps;
drive_shots.py with the History event typed as *20 Oct 2026*) on the same COPY of `.shobs`, Dates and Temperatures
at their defaults (Wed 04 Nov, °C): every sidebar says Version 1.3.0; the Credits page shows the Dates and
Temperatures rows; dates on every page are day-month; Check image's Star box says *Star's light (all of it)* and
*95 %-light radius*; Spec curves' gain axis is *e⁻ per camera ADU*. Scaling and crops as 1.2.0. Headlines: bench
unchanged (gain 0.2571 e⁻/ADU, read noise 1.12 e⁻, 31 flat pairs, 50 bias pairs); dark now 0.00045 ± 0.000024
e⁻/px/s at -10 °C (80 darks, 16 bias; the library grew to 493 darks on 6 days, was 463 on 5; ch 6 updated); on-sky unchanged (33 nights, 29 photometric, ZP TG 20.589 ±
0.003, k 0.190, seeing 4.4″). The 1.2.0 shots are kept in Downloads\flux_shots\img_120.

**1.2.0 (5 Dec 2026):** every shot retaken from 1.2.0 (`Take FLUX shots.bat` with no steps named = all, drive_shots.py)
on the same COPY of `.shobs` as 1.1.0, so every sidebar says Version 1.2.0 and the Credits page shows 1.2.0; the 3840 x 2088
window captures scaled to 2200 x 1196, `10-busy-bar.png` the lower-left 2400 x 208 of the bench-run capture,
`09-report-page.png` page 4 of the shared-copy report at 150 dpi, `01-window-parts.png` = `05-bench-page.png`. Headlines
unchanged: bench gain 0.2571 e⁻/ADU, read noise 1.12 e⁻ (31 flat pairs, 50 bias pairs); dark 0.00043 ± 0.000022
e⁻/px/s at -10 °C (80 darks, 16 bias); on-sky 33 nights (29 photometric), ZP TG 20.589 ± 0.003, k 0.190, seeing 4.4″.
`11-credits-page.png` retaken once more (`Retake credits 1.2.0.bat`) after the citation took the P/DATA form
(*…, version 1.2.0, Zenodo, doi:10.5281/zenodo.24115980 (all versions)*).

**1.1.0 (1 Dec 2026):** retaken from 1.1.0 (`Retake 1.1.0 shots.bat` = Take FLUX shots.bat bench sky history credits,
then `Retake sky 1.1.0.bat` and `Retake history 1.1.0.bat`) on a fresh COPY of `.shobs` (1 Dec), after FLUX's first
start had judged its runs again and learned its system profiles again: `01-window-parts.png` (the bench-page capture;
sidebar Version 1.1.0), `07-sky-page.png` (wider columns, the timeline of 30 Nov GSC 03308-00462 with clear stretches
and cloud, All nights findings), `07-sky-night.png` (16 Nov MP UMa: thin cloud, then the dew ⚠), `09-history-page.png`
(the re-judged zero point trend; the copy's folder path shown as `C:\Users\<you>\.shobs`) and `11-credits-page.png`
(1.1.0); `09-report-page.png` is page 4 of the new shared-copy report (150 dpi). The other shots' pages did not change (their sidebar still says 1.0.0).

**1.0.1 (13 Nov 2026):** retaken from 1.0.1 with the same driver and the same copy of `.shobs` (Take FLUX shots.bat
bench history credits): `01-window-parts.png` (= the new bench-page capture; sidebar Version 1.0.1),
`09-history-page.png` (new page subtitle) and `11-credits-page.png` (1.0.1, cite line with the concept DOI). The other
14 are the 1.0.0 shots (John's choice: only their sidebar version label differs). `05-bench-page.png` stays the 1.0.0
capture, so it is no longer byte-identical to `01-window-parts.png`.

All new for 1.0.0, taken on Windows from SHOBS-FLUX 1.0.0 running on a COPY of the Shiloh Hill Observatory's data
folder (`SHOBS_DATA_HOME`), so saves, roll-backs and "take off the page" in the shots never touch the real profiles.
Real camera (ZWO ASI2600MC Air, gain 100, offset 50), telescope (iOptron 14 RC) and nights. Rules for every shot:
the Sky page's **Site elevation / latitude / longitude** boxes empty; no other observatory's profile (the Moeller
CDK1000 / Andor profile) in a picker or list that shows; the main window maximized.

| File | Chapter | Set up before taking it |
|---|---|---|
| `img/01-window-parts.png` | 1 | Whole main window on the Camera page after the bench run (sidebar, page title, page, status strip). |
| `img/02-first-start.png` | 2 | Check image page, no frame open, status strip "Data folder: …". |
| `img/04-check-image.png` | 3, 4 | An HD 219134 or GSC 03308 light opened, a star clicked (Star box filled). |
| `img/05-shooting-plan.png` | 3, 5 | Shooting plan… → From one test flat… (a flat from Ladder 9Nov26). |
| `img/05-bench-page.png` | 3, 5 | Bench run on W:\FLUX\Ladder 9Nov26, bias W:\Bias, Central 25 %, Findings tab. |
| `img/05-save-camera.png` | 5 | Save to camera profile… window after that run. |
| `img/06-dark-page.png` | 6 | Dark run on the dark library (W:\Exoplanet\Darks or similar), Findings tab. |
| `img/07-sky-page.png` | 3, 7 | SHOBS-P's on-sky logs, the 14" RC setup, Run; the nights table and Findings. |
| `img/07-sky-night.png` | 7 | 1.1.0: 16 Nov 2026 MP UMa picked (thin cloud then dew): its four pictures and the dew ⚠. |
| `img/08-profiles-page.png` | 8 | The ASI2600MC camera profile. |
| `img/08-roll-back.png` | 8 | Roll back… on that profile, one earlier revision picked. |
| `img/08-spec-curves.png` | 8 | Spec curves, ZWO ASI2600MC, all plots (reshoot: new window in 1.4.0). |
| `img/08-copy-for-tools.png` | 8 | Copy for AstroImageJ / EXOTIC / HOPS… on the 14" RC system profile. |
| `img/09-history-page.png` | 9 | 14" RC system, Zero point at airmass 1 (green), All dates, an event date. |
| `img/09-report-page.png` | 9 | One page of a shared-copy system report (rendered from the PDF). |
| `img/10-busy-bar.png` | 10 | Crop of the lower left during a bench run. |
| `img/11-credits-page.png` | 11 | Credits and sources, How to cite and the catalogs. |

## Numbers in the text to check against the shots

- Ch 3, 10: bench headline *Bench run: gain 0.2571 e⁻/ADU, read noise 1.12 e⁻; 31 flat pairs, 50 bias pairs.*
- Ch 3, 7: Sky headline (nights, photometric count, ZP TG 20.60 ± 0.01, k 0.208, seeing 4.9″): fill in the "…".
- Ch 5: EGAIN line (+5.9 % or +5.8 %?), the per-color gains R 0.2583 G 0.2563 B 0.2578, "largest 0.36 %".
- Ch 6: dark headline (temperature, rate ± sigma, darks and bias counts).
- Ch 10: the busy-bar words for each job.

## 1.4.0 reshoot (NOT DONE: do it in one session before the release)

**On hold (John, 24 Dec 2026, 20:20):** more changes may come before 1.4.0 is published, so nothing is reshot until just
before the release, as with SHOBS-P 2.4.0. Add `08-spec-curves.png` (chapter 8: the new window) and
`05-shooting-plan.png` (chapters 3 and 5: the new NINA row; its link is still in both chapters) to the list below.

The layout is new, so every picture of the main window is out of date. Their links were taken out of the chapters; the old
files are still in `img/` until the new ones replace them. On a COPY of `.shobs`, maximized, elevation boxes empty, no other
observatory's names. Put each link back where the table says.

| File | Chapter | What to show |
|---|---|---|
| `01-window-parts.png` | 1, The window | Systems, the list. |
| `02-first-start.png` | 2 | Systems on an empty data folder. |
| `04-check-image.png` | 3 and 4 | As before, new sidebar. |
| `05-bench-page.png` | 3 and 5 | Add data, bench, after the ladder run. |
| `06-dark-page.png` | 6 | Add data, bench, after a dark run. |
| `07-add-data.png` (new) | 3 and 7 | Two or three systems with their nights, one of them new; Older nights folded. |
| `07-new-system.png` (new) | 7 | The New system window for LCO Texas sq31. |
| `07-what-will-change.png` (new) | 7 | iOptron 14 RC + ASI2600MC, two or more nights. |
| `07-sky-night.png` | 7 | Look at this night…, 16 Nov 2026 MP UMa (thin cloud, then dew). |
| `08-overview.png` (new) | 8 | iOptron 14 RC + ASI2600MC, Overview. |
| `08-all-values.png` (new) | 8 | All values, Camera. |
| `09-trends.png` (new) | 9 | Trends, the zero point, two events in the list, one picked under Before / after. |
| `09-events.png` (new) | 9, Events | The Events window with the same two events, one picked. |
| `09-report-page.png` | 9 | Retake: the plots now mark the events. |
| `10-busy-bar.png` | 10 | Crop during Reading the nights. |
| `11-credits-page.png` | 11 | New sidebar. |

Delete `07-sky-page.png`, `08-profiles-page.png` and `09-history-page.png` once these are in.
