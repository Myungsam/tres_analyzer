# tres_analyzer

[한국어](README.md) | **English**

A Windows GUI program for post-processing PicoQuant PicoHarp 300 TCSPC measurements. It handles `.phu` files (TRES: time-resolved emission per wavelength) and `.ptu` files (FLIM) in two tabs of one window.

- View the TRES map (wavelength × time) and the steady-state spectrum, subtract the background, calibrate the wavelength axis
- Cut a wavelength / time range (Crop), subtract a solvent measurement, hide wavelength bands (Mask)
- Fit the decay at one wavelength (Kinetics) or the whole map at once (Global analysis, DADS / EADS)
- Export to CSV and to Origin `.opju`

![Main window](docs/images/00_overview.png)

The latest version is **1.7**. What changed in each version is in the [version table below](#versions) and in [CHANGELOG.md](CHANGELOG.md) (in Korean).

## Contents

- [Installation](#installation)
- [Walkthrough: a sample and a solvent measurement](#walkthrough-a-sample-and-a-solvent-measurement)
- [Mouse and keys](#mouse-and-keys)
- [FAQ](#faq)
- [Glossary](#glossary)
- [If the program hangs](#if-the-program-hangs)
- [PTU · FLIM tab](#ptu--flim-tab)
- [Versions](#versions)
- [License](#license)

## Installation

There are two ways. If you do not use Python, take the **executable**.

### Option 1. Executable (no Python needed)

1. Download `TCSPC_analysis_1.7.zip` of the latest version from the [Releases](https://github.com/Myungsam/tres_analyzer/releases) page.
2. Before extracting, right-click the zip → **Properties** → tick **Unblock** at the bottom → OK. Otherwise Windows marks every extracted file as downloaded from the internet and checks each one on the first start.
3. Right-click the zip and choose **Extract All**. Extract it to a **local folder that is not synced by OneDrive or similar** (e.g. `C:\Programs`). The zip holds a `TCSPC_analysis` folder, so this example gives `C:\Programs\TCSPC_analysis\TCSPC_analysis.exe`. In a synced folder the many files slow the sync down, and the program can start slowly while the files are fetched.
4. Run `TCSPC_analysis.exe` in that folder. The other files in that folder (the `_internal` folder etc.) are used by the exe; do not move or delete them. For a desktop icon, right-click the exe → **Send to** → **Desktop (create shortcut)**.
5. If a "Windows protected your PC" window appears on the first run, click **More info** and then **Run anyway** (the warning appears because the program is not signed).
6. The executable creates its default export folder (`Data`) and the freeze log under `Documents\TCSPC_analysis`.

To update, delete the old folder and extract the new zip the same way. The files in `Documents\TCSPC_analysis` stay.

### Option 2. Run from source (Python 3.9 or newer)

1. Install Python 3.9 or newer from [python.org](https://www.python.org/downloads/). On the first page of the installer tick **Add python.exe to PATH**.
2. Get this repository: **Code** → **Download ZIP** on the repository page and extract it, or `git clone https://github.com/Myungsam/tres_analyzer`.
3. Double-click `TCSPC_analysis.bat` in that folder. The first run needs an internet connection and does the following by itself (it takes a few minutes):
   - finds the installed Python
   - creates a virtual environment for this program in `%LOCALAPPDATA%\TCSPC_analysis\venv`
   - installs the tested package versions (`requirements-lock.txt`: numpy, scipy, matplotlib) and the packages for the `.opju` export
   - starts the program
4. Later runs start immediately. For a desktop icon, right-click `TCSPC_analysis.bat` → **Send to** → **Desktop (create shortcut)** (a shortcut copied from another PC points at that PC's folder).

From a command line, run `python -B run_tcspc_analysis.py [file.phu]` in this folder. `-B` keeps `__pycache__` out of the folder. Environment problems, the package lists and how to build the executable are in [SETUP.md](SETUP.md).

## Walkthrough: a sample and a solvent measurement

The pictures below were made with a measurement of a sample solution excited at 405 nm (`sample_ex405nm.phu`) and a measurement of the pure solvent under the same conditions (`solvent_ex405nm.phu`). Besides the sample's fluorescence, the sample measurement holds the solvent's laser scatter (around 400 nm) and Raman signal (around 455 nm); removing them with the solvent measurement is the core of this example.

> The values in the pictures (Bin 32 ps, the crop range, solvent scale 0.2, mask 392–410 nm, the number of components) are **examples to show how the program is used**. The right values differ from measurement to measurement; choose them from your own data.

The steps:

1. [Open a file and set up the main window](#1-open-a-file-and-set-up-the-main-window)
2. [Crop: cut the range](#2-crop-cut-the-range)
3. [Subtract solvent: take the solvent away](#3-subtract-solvent-take-the-solvent-away)
4. [Mask: hide the remaining scatter](#4-mask-hide-the-remaining-scatter)
5. [Kinetics: fit the decay at one wavelength](#5-kinetics-fit-the-decay-at-one-wavelength)
6. [Global analysis: fit the whole map](#6-global-analysis-fit-the-whole-map)
7. [Export](#7-export)

### 1. Open a file and set up the main window

![Main window](docs/images/01_main.png)

The buttons run along the top: Open file, Crop and Mask, then the analysis windows (purple), then what writes files (blue). Under them are the groups **Data**, **Background**, **Solvent** and **Display**. The status bar at the bottom has two lines: the path and the file's numbers, then a guide to the mouse.

1. Click **Open file...** and open the sample's `.phu`. The status bar shows the path and the file's numbers (instrument, number of curves, wavelengths of the first and the last curve, number and width of bins, time per curve). The first wavelength is that of the file's first curve, which is the IRF when there is one (455 nm in the example), so this need not be the span of the map. Both wavelengths are before **Offset:**.
2. **Bin:** how many time bins are summed into one. The list is greyed out until a file is opened; then it holds that file's resolution × 1, 2, 4 … 64 (4, 8, 16 ps … 256 ps for a 4 ps file), so a width below the resolution cannot be chosen. The example uses 32 ps to reduce the noise. **Time end:** is where the map stops, in ps from the start of the record, whatever **t0 at IRF peak** says. With that on, the map's time axis ends lower by t0 (100024 in the box, about 86500 on the axis in the example).
3. **First curve is IRF**: on (the default) when the first curve of the file is an IRF (instrument response) measurement. That curve then leaves the map and is only used for the IRF's peak position and width (FWHM). **t0 at IRF peak** moves time zero onto the IRF peak; the example has it on.
4. **Subtract background**: the mean of each curve over the **BG window:** (ps) is taken as its background and subtracted. The default window is 0–10,000 ps from the start of the record. It stops before the pulse: at three IRF widths (FWHM, at least one time bin) before the IRF peak, if that comes before 10,000 ps; the info line then says "(ends before IRF peak)". Without an IRF (a single curve, **First curve is IRF** off when the file is opened, or no measurable IRF peak) the window stays 0–10,000 ps and can lie on the pulse, so check it on such files. If almost no time is left before the pulse, the info line warns ("no pre-pulse region"); set the window by hand then. The program does not change the region of a window you type; opening another file starts from the default again. With **t0 at IRF peak** on, the boxes show the same region shifted (−13496 to −3496 in the example). The orange info line under the boxes shows the window actually used, in whole time bins (`bg -13,496--3,480 ps` in the example), and the mean. Pick a window before the laser pulse, where there is no signal. If more than 60 % of the map is below 0 while the sample's own background in the window (before any solvent is subtracted) is at least 1 count/bin, the same line warns that the window may lie on the signal; with the solvent on, it also names a solvent scale that is too high ("solvent scale too high, or window on signal?"). The mean shown in the line is after the solvent, so it can be lower than that.
5. **Offset:** how many nm to shift the wavelengths stored in the file (spectrograph calibration); press **Apply offset**. The default is −50 nm. The offset is always counted from the file's wavelengths (pressing twice does not shift twice).
6. The middle is the **TRES map** (wavelength across, time up, colour = counts). Hovering shows the decay at that point (Decay, left) and the spectrum (Spectrum, below); a click pins it (click again to release). The lower left is the steady-state spectrum, the sum over all delays. Dragging on the map zooms in, a right-click zooms back out.

**Colormap:** and **Log color** only change the colours. **Style:** picks **Heatmap** (one cell per point) or **Filled contour** (filled bands, their number in **Levels:**), and **Z min:** / **Z max:** take the colour range typed in (as in TA_Analyzer). **Save map image...** uses the chosen style too. Dragging up or down on the colour bar on the right sets the contrast; **Auto contrast** or a right-click on the colour bar resets it.

Every figure, here and in the other windows, has its own toolbar above it: **Home**, **Back**, **Forward**, **Pan**, **Zoom**, **Subplots** and **Save**. **Home** returns to the full view; **Reset zoom** does the same on all plots of the main window. While **Pan** or **Zoom** is on, the program's own mouse actions pause (on the main map the drag zoom, the click pin and the right-click reset, and the colour-bar drag), and the read-out under the mouse keeps working. Click the button again to turn it off. **Save** stores the whole figure; **Save map image...** only the map.

The arrows of a number box step its value (the Up and Down keys do the same); the mouse wheel does nothing there. Where a box takes effect at once, the change follows a moment after the last step. A typed value is applied as before.

### 2. Crop: cut the range

**Crop...** in the top row opens the Crop window. It shows the whole record; the range to keep is the blue box, the rest is dimmed.

![Crop window: range](docs/images/02_crop_box.png)

1. Type the range to keep into **λ:** … to … nm and **t:** … to … ps in the **Range** group. Time here is **ps from the start of the record** (independent of t0 at IRF peak). Clicking two opposite corners on the map sets the box as well; Esc after the first click cancels it. **Full λ** and **Full t** go back to the whole range.
2. The wheel zooms the map (Ctrl: time only, Shift: wavelength only), a right-button drag moves it. **Log color**, **Auto color**, **Log time** and **Fit view** in the **View** group only change how the map is drawn, not the result.

The example drops 300–380 nm, where there is no fluorescence, and everything after 50 ns, where the signal has ended, keeping 380–700 nm and 0–50,000 ps.

> **Cutting the start of the time range**: the default background window needs the first 10 ns of the record kept. If the kept range starts inside the window, only the part that is kept is used. If the window lies wholly outside the range, the program takes the edge bin of the kept range (the first bin when the window lies before it) as the background; if there is signal there (the tail of the previous pulse, for example), too much is subtracted. This example keeps the time from 0, so the whole default window stays in use. After Apply, check the window actually used in the orange info line of the main window.

The lower panel of this picture shows only the sample's steady state so far; the large peak at 400 nm is laser scatter.

### 3. Subtract solvent: take the solvent away

Subtract the measurement of the pure solvent from the sample. Solvent measurements live in the `data_base\solvent` folder of the program folder.

**Solvent database.** `data_base\solvent` holds the solvent measurements as `.phu` files, each with an `.npz` of the same name (the time-axis and wavelength-axis FFT of that measurement, real and imaginary parts). Name the files `solvent_exEXCITATIONnm` (for example `toluene_ex405nm.phu`). Open a solvent measurement and press **Save solvent** in the **Display** group: after asking for a name (the file name by default) the program keeps it in memory for this run, copies the `.phu` into the folder and writes the `.npz`. A `.phu` you put into the folder by hand is used too; its `.npz` is made the first time it is used. The `data_base` folder holds measurement data, so git leaves it out (`.gitignore`). The band database of the Scatter window, `solvent_scatter_db.json`, also goes in this folder.

**The Solvent group of the main window** has two parts, one above the other: **Subtract solvent** on top subtracts the solvent, and **Remove scatter** below subtracts the scatter fitted in the Scatter window.

1. When a sample is opened, the program looks in `data_base\solvent` for measurements with the same excitation wavelength in the file name and lists them. A solvent named in the sample's file name (for example `naphophen_toluene_ex405nm` → toluene) comes first, then those on the same grid as the sample (number of curves, wavelengths, number of bins, time resolution). One on another grid is marked `(DB, resampled)` and is converted to the sample's grid when it is used (see **A solvent on another grid** below). If there is at least one, the **Subtract solvent** check box can be ticked; it is left unticked. Ticking it subtracts the solvent picked in the list.
2. A solvent measurement kept somewhere else is opened with **Load file...** left of the check box. It goes into the list as `(file)` and is used in place of the database solvent, and the check box is unticked (tick it after fitting it in the window below). A different grid is converted to the sample's, and a message says what was converted; a different acquisition time gives a warning (the scale makes up for it).

**A solvent on another grid.** The subtraction is bin for bin, so a solvent with another time resolution (bin width), number of bins (record length), or wavelength step or range is put on the sample's grid first. In time, the running sum of the counts is read at the sample's bin edges (a monotone cubic) and differenced, so the counts in any stretch of time are kept: coarser sample bins add solvent bins up, finer ones split them. Where the sample's record is longer, the rest is filled with the solvent's background (its mean over the first 10 ns). In wavelength, the two neighbouring solvent curves are mixed on a straight line (each curve is the intensity at its wavelength). Sample curves outside the solvent's range are left at 0 (nothing subtracted), and when the first curve is the IRF, IRF goes to IRF. With no wavelength in common the solvent is refused. A converted solvent shows `(resampled)` in the Solvent group's status line, what was converted in the source box of the Subtract solvent window, and `resampled to the sample grid` in the export note. An offset of time zero or of the wavelength scale between the two measurements is not changed: use the shifts in the Subtract solvent window. A narrow Raman line measured with a coarse wavelength step can come out lower after the straight-line mixing.

**The Subtract solvent window.** **Subtract solvent...** in the top row (or the same button in the Crop window) opens a separate window. The solvent measurement may sit slightly off the sample in wavelength and time and differ in size, so this window lets you change three numbers and see the result at once.

![Subtract solvent window](docs/images/03_subtract_solvent.png)

1. The **Move and scale the solvent** group: **Wavelength shift (nm):** (how far to move the solvent to the red), **Time shift (ps):** (how far to delay it) and **Scale:** (the factor it is multiplied by). Changing the slider (wavelength ±10 nm, time ±300 ps, scale 0–2) or the box (other values allowed) redraws at once. The shift uses the Fourier phase, so fractions of a bin or of the curve spacing work.
2. **Fit all** fits the three numbers by least squares, **Fit scale** only the scale. It looks only at the curves where the solvent is strong, around the pulse (−2 ns to +6 ns), so the sample's emission there also pulls on it: use it as a starting point and correct it by eye. In the example Fit all gave −0.06 nm, −11.9 ps, 0.195. **Reset** goes back to 0, 0, 1 and **Back to applied** to the values applied in the main window.
3. The top row shows TRES maps of the **Sample**, the moved and scaled **Solvent**, and the **Result** (= sample − solvent). All three have the background-window mean subtracted, as in the main window, and share the colour range of the sample.
4. The middle row shows the FFT of the same three. With **FFT axis:** `time` it is the time-axis FFT of each curve (wavelength across, frequency in GHz up, to 20 GHz); with `wavelength` it is the wavelength-axis FFT at each delay (k across, time up). With **FFT result:** `Complex difference` the result's FFT is the magnitude of FFT(sample) − FFT(solvent) as complex numbers, which equals the FFT of the result subtracted in the time domain (the FFT is linear). `Amplitude difference` subtracts the magnitudes, abs(F(sample)) − abs(F(solvent)); it is a view only and cannot be turned back into data.
5. The bottom row shows the decay at the cursor wavelength, the spectrum at the cursor delay and the FFT section at the cursor frequency (or k), each with three lines: sample (black), solvent (orange), result (blue). Clicking a map moves the cursor. The cursor starts where the solvent is strongest.
6. Bottom left: the share of result bins below 0, and the RMS left where the solvent is strong (relative to the solvent's RMS; lower means better subtracted).
7. **Apply** applies the three numbers to the main window and turns the subtraction on. **Close** without Apply leaves the main window as it was.

The **Solvent** row of the Crop window shows the name, scale and shift of the solvent in use, and the Crop preview (the **sample**, **s x solvent** and **subtracted** lines and the bold lines at one delay) shows that solvent subtracted. Apply in the Crop window only changes the range and leaves the solvent alone.

The main window after Apply in the Subtract solvent window (the picture shows the 1.8 window; the Solvent group now has two parts):

![Main window with the solvent subtracted](docs/images/04_main_solvent.png)

1. **Subtract solvent** is now on, with the scale, the shift (if any), the solvent file name and the share of bins below 0 under it. Unticking it shows the data before the subtraction for comparison (the solvent is kept). The share is as high as 35 % because the noise of the signal-free time before the pulse scatters around zero.
2. Check that the background window lies inside the kept range: the window in the orange info line should be the one in the **BG window:** boxes (rounded out to whole time bins).
3. The Raman peak around 455 nm has nearly gone from the map and the steady-state spectrum. Around 400 nm a remnant of the scatter is left (the up-and-down spike in the steady state); the next step hides it.

### 4. Mask: hide the remaining scatter

**Mask λ...** in the top row opens the Mask window. Masked wavelengths drop out of the map, the summed spectra and the fits (they become empty) and stay on the axis as a gap.

![Mask window](docs/images/05_mask.png)

1. In the **Region** group, type the wavelengths (nm) to hide into **From:** and **To:** and press **Add region**. Clicking the start and then the end wavelength on the map fills the boxes as well.
2. The masked bands collect in the list of the **Masked regions** group. **Remove selected** removes the selected band, **Clear all** all of them.
3. Masked bands are hatched on the map.

The example masks 392–410 nm. The share of bins below 0 in the main window then reads 36 %.

### 5. Kinetics: fit the decay at one wavelength

**Kinetics...** in the top row opens a window that fits the decay at one wavelength with a sum of exponentials convolved with the IRF.

![Kinetics window](docs/images/06_kinetics.png)

The left column holds the **Fit setup** group, the **Export** group and the report.

1. **λ (nm):** the wavelength to fit. A **± half-width (nm):** above 0 averages the curves in that range. **Use cursor λ** takes the wavelength of the cursor pinned on the main map.
2. **Components:** the number of components (1–4). The table sets, per component, the starting τ (τ_init), whether it is fixed (fix), whether it is a stretched exponential (stretch) and its β. **Include τ = ∞ offset** adds a constant component.
3. **IRF (Gaussian)**: t₀ and FWHM of the IRF, taken as a Gaussian. The defaults are measured from the IRF curve and "fixed" is on; untick it to fit them too. **Stretched-IRF mode:** applies only to components with stretch on: numerical convolves them with the IRF numerically, skip does not convolve but leaves the delays under the IRF out of the fit.
4. **Fit range (ps)**: the time range to fit. **Full** is the whole range.
5. **Run fit** (green) starts the fit. It runs in the background, so the window stays usable, and **Stop** (red) ends it. **Reset** puts the settings back to the defaults. **Time scale:** is the time axis of the plots (Log / Linear).
6. **Export results** in the **Export** group (blue): writes the data, the fit and the residual as CSV and stages it for the `.opju` (see [7. Export](#7-export)).
7. The report: convergence, RMS, τ and amplitude (A) of each component. Anything to watch out for, such as a τ at the edge of its allowed range or amplitudes cancelling each other, is written here and in the status line.

The example fits 520 nm with three components: RMS 75.9, τ 35.29, 270.1 and 3335 ps.

### 6. Global analysis: fit the whole map

**Global analysis...** in the top row opens a window that fits all wavelengths at once with shared lifetimes.

![Global analysis window](docs/images/07_global.png)

As in the Kinetics window, the left column holds the **Fit setup** group, the **Export** group and the report; the **Results** group is in the centre.

1. **Components:** the number of components (1–5, default 3) and their starting τ; the table is the one of the Kinetics window. Below it, **Optimizer:** chooses between TRF (fast) and Nelder-Mead; **Stretched-IRF mode:**, IRF and Fit range are as in the Kinetics window. Under Fit range the number of delay points the fit will use is shown.
2. **Run fit** / **Stop** / **Reset**: as in the Kinetics window.
3. The report: RMS, iterations, τ of each component.
4. The **data**, **global fit** and **residual** maps: the data, the map rebuilt from the fit, and their difference. Masked bands stay as an empty strip.
5. **DADS** (the amplitude spectrum of each component) and **EADS** (the component spectra of a sequential model); on the right each one normalised (norm.).
6. **λ (nm):** and **Use cursor λ**: the wavelength of the decay plot below. A click on any of the three maps above picks that wavelength as well. **Time scale:** next to them is the time axis of that plot (Log / Linear).
7. The data and the fit at the chosen wavelength.

The example fits with three components: RMS 36.94, τ 37.42, 315.72 and 5890 ps.

**Export results** in the **Export** group writes the EADS and DADS as CSV. Those CSVs are also staged for the Origin project, so **Export OPJU...** in the main window adds them to the `.opju`, also after the window was closed.

### 7. Export

The export buttons are at the right of the top row. **Export TRES CSV**, **Export pins CSV** (blue) and the analysis windows' **Export results** each write CSV files and stage them for the Origin project; **Export OPJU...** (orange) builds a new `.opju` from what is staged. They replace **Export data...** and its CSV / .opju ticks of 1.7.

**Pin: pinned decays.** In the row under the figure, **λ:** is the centre wavelength of the decay and **Band width:** the width (nm) it is averaged over. A click on the map puts its wavelength into λ:; the map position is approximate, so correct it in the box. The curves exist only on the spectrograph's grid (e.g. even wavelengths 2 nm apart after the −50 nm offset), so what is averaged is the curves inside λ ± width/2: 10 nm at 550 nm takes the 5 curves 546–554 nm (545 and 555 nm are not measured), at 425 nm the 6 curves 420–430 nm. The orange text beside the boxes says which; the map shades that band and marks each pin with a triangle on its top edge. A band too narrow to hold a curve takes the nearest one; masked curves are left out. **Pin** adds the decay to the Decay panel with its label (`550 nm (BW 10)`); **All of pin removed** clears them. While a solvent is loaded (Solvent group) its decay over the same band (scaled, background subtracted, grey) is always shown and exported and is not removed.

| Button | Files | Content | opju sheet |
|---|---|---|---|
| Export TRES CSV | `name_TRESmap.csv`, `name_steadystate.csv` | the whole map (delay in the first column, wavelength in the first row) and `wavelength_nm, counts_sum, counts_norm` | TRES_map (contour graph), Steady_state |
| Export pins CSV | `name_pinned_decays.csv` | `time_ps`, the solvent (when loaded), one column per pin (`550 nm (BW 10)`), the IRF; the header lists each column's band and number of curves | Decays |
| Global analysis Export results | `name_EADS.csv`, `name_DADS.csv` | wavelength, then one spectrum per component (τ in the column name) | EADS, DADS |
| Kinetics Export results | `name_kinetics.csv` | `delay_ps, data, fit, residual` | Kinetics_fit (only when staged) |

The save dialogs open in the folder of the file opened with **Open file**. Every CSV starts with `#` header lines: the source file and the settings. **Save map image...** saves the map as it is on screen (zoom included) as PNG, PDF or SVG.

**Export OPJU...** works as in TA_Analyzer: the **opju dataset info** window lists what is staged per sheet; **Save** asks for a file name, starts the installed Origin hidden and writes a new project with the sheets in `Book1` and a graph for each sheet that holds data. **Cancel** closes the window and keeps the staging. Opening another `.phu` clears it. This needs **OriginLab Origin (2018 or later)** and the `comtypes` package, and Origin must not be running. Graph templates (`.otpu`) saved in Origin as `TRES_map.otpu`, `TRES_steady_state.otpu`, `TRES_decays.otpu`, `TRES_EADS.otpu`, `TRES_DADS.otpu`, `TRES_kinetics_fit.otpu` in `tcspc_analysis\origin_templates\` are used when present; otherwise Origin's own contour / line templates. When `Data\data_format.opju` (program folder) is there, the graphs follow its look while the sheets and data stay as they are: the TRES map is drawn in the style of its Graph1 (contour map), the pinned decays and the EADS go into one graph styled like its Graph2 (decays in the top layer, EADS in the bottom one), and the DADS get a graph of their own. Fonts, colours, palette, layer layout and log axes come from that file; axis ranges, colour levels and titles are set for the exported data (colour scale title: Counts). If a graph cannot be taken from it, the save message says why and the templates above are used.

## Mouse and keys

| Window | Action | Effect |
|---|---|---|
| Main map | hover | shows the decay and spectrum at that point |
| | click | pins / releases the cursor |
| | drag | zooms into that range |
| | right-click | zooms back out (same as Reset zoom) |
| Main colour bar | drag up / down | sets the contrast to that range |
| | right-click | automatic contrast (same as Auto contrast) |
| Main window boxes | Enter | applies **Time end:**, **BG window:**, **Offset:** (Time end: and BG window: also when clicking elsewhere) |
| Number boxes | arrows, Up / Down keys | step the value (the mouse wheel does nothing) |
| Crop map | two clicks | the two corners of the box to keep |
| | Esc | cancels the first corner |
| | double-click | pins / releases the single-delay spectrum in the lower panel |
| | wheel | zooms about the pointer (Ctrl: time only, Shift: wavelength only) |
| | right-button drag | moves the view |
| Mask map | click | first From, then To wavelength |
| Global-analysis maps | click | picks the wavelength of the decay plot |
| Every figure | toolbar above it | Home (full view), Back, Forward, Pan, Zoom, Subplots, Save (the whole figure). While Pan or Zoom is on, the window's own clicks, drags, wheel and right-click on that figure pause; the read-out under the mouse keeps working |

## FAQ

**The fit report warns that a τ is at its lower limit.**
Since 1.6 both fits allow τ from a tenth of a time bin to 100 times the fit range. A component at the lower limit is an IRF-shaped component much faster than the IRF (scatter and the like); only its amplitude × τ means something. If scatter is the cause, subtract the solvent or mask that wavelength and fit again.

**How do I choose the solvent scale?**
In the Subtract solvent window, get a starting point with **Fit scale** (or **Fit all**), then adjust **Scale** until the scatter (around the excitation wavelength) and the Raman peaks are flat in the Result map and the result lines of the bottom row. The value can be far from 1 (0.2 in this example): a different acquisition time or laser power changes it by that ratio, and a sample solution that absorbs light also weakens the solvent's scatter and Raman signal. Subtracting too much takes that wavelength below 0 and raises the share of bins below 0 at the bottom left of the window. That share also counts noise where there is no signal, so it need not reach 0.

**Loading the solvent gives "Solvent does not match the sample".**
A solvent on another grid is converted to the sample's (see **A solvent on another grid** in step 3); it is refused only when it has no wavelength in common with the sample, for example a sweep of another spectral range. Use a solvent measured over the sample's wavelengths.

**A file does not open, or takes long.**
A damaged `.phu`, or one whose curves differ in time resolution or number of bins, is refused with the reason. A OneDrive file that is "online only" has to be downloaded by Windows first; "Reading …" is shown meanwhile.

**Opening a new file closed the Crop, Mask, Kinetics and Global-analysis windows.**
Those windows belong to the data of the file that was open, so a new file closes them. Export fit results you want to keep before opening another file. A solvent opened with Load file... has to be loaded again for the new file (solvents in `data_base\solvent` that fit the new file are listed again).

**The same file gives other values than in 1.6.**
The default background window changed: 1.6 used the first 100 ps of the record, 1.7 uses 0–10,000 ps and stops before the pulse: at three IRF widths (FWHM, at least one time bin) before the IRF peak, if that comes before 10,000 ps. Without an IRF the window stays 0–10,000 ps, so check it on such files. The background, and so the map and the fit results, can differ. Typing the old window (0–100 ps of record time) into **BG window:** reproduces 1.6; with t0 at IRF peak on, subtract t0 from both numbers. See [CHANGELOG.md](CHANGELOG.md).

**Text is blurry or windows have an odd size.**
Since 1.6 the program handles the Windows display scale (125 %, 150 %) itself. If there is a problem, set the environment variable `TCSPC_DPI_AWARE=0` before starting; how is in the Troubleshooting section of [SETUP.md](SETUP.md).

**The `.opju` export fails.**
Origin (2018 or later) has to be installed, and it must not be running when you press Save. The log at the bottom of the opju dataset info window shows the step that failed. On a PC without Origin, export as CSV.

## Glossary

| Term | Meaning |
|---|---|
| TCSPC | time-correlated single photon counting: counting when each photon arrives after the laser pulse to build a decay curve |
| TRES | time-resolved emission spectra: the decays measured at each wavelength, put together into a wavelength × time map |
| bin | one step of the time axis. The PicoHarp 300's native resolution is 4 ps; **Bin:** sums several |
| IRF | instrument response function: the signal the setup gives for an infinitely short light pulse |
| FWHM | full width at half maximum; here, the width of the IRF |
| t₀ | the time origin. With t0 at IRF peak on, the IRF peak is at 0 |
| steady-state spectrum | the counts of all delays summed per wavelength |
| background | counts that arrive regardless of the laser pulse, measured as the mean over the **BG window:** |
| Offset | spectrograph calibration: nm added to the file's wavelengths |
| solvent subtraction | subtracting a scaled measurement of the pure solvent from the sample measurement, to remove scatter and Raman signal |
| Crop / Mask | the wavelength / time range to keep / wavelength bands left out of the analysis |
| DADS | decay-associated (difference) spectra: the amplitude of each component plotted against wavelength |
| EADS | evolution-associated (difference) spectra: the same result as the component spectra of a sequential model (1 → 2 → 3 …) |
| RMS | root mean square of the fit residual; smaller means the fit is closer to the data |

## If the program hangs

From 1.4 on, when the window does not respond for 5 s or an internal error occurs, the program writes where its code was at that moment to `TCSPC_analysis_freeze.log`. With the executable (1.6 and later) the file is in `Documents\TCSPC_analysis\`; run from source it is next to `run_tcspc_analysis.py` (with executables up to 1.4.2, next to the exe). It records no measured values, only the name of the open file. Please send it along when you report a problem. Slow but normal work (Origin starting during an `.opju` export, for example) is recorded the same way; such entries are not errors.

## PTU · FLIM tab

Builds an intensity image, a lifetime map and per-pixel decay histograms from a `.ptu` (PicoHarp 300 T3 record). Its calculations are carried over unchanged from 1.0 (1.7 changes only the look: groups, number boxes, a toolbar over the figure, a green **Process**). It assumes the following:

- Marker 1 in the record is read as the pixel clock and marker 2 as the line end. A scanner that sends other markers gives a wrong image.
- The default image size is X 99, Y 100 with 4,096 time bins. After changing the values press **Apply size** for the next Process to use them.
- Only the first frame (the first Y lines) is used.
- The intensity image is shown over 0–2 counts; the lifetime map is in bins.
- Moving the mouse over the image shows that pixel's decay histogram.
- The GPU is optional; without it the CPU is used (`SETUP.md`).

An overhaul of the FLIM tab is planned separately.

## Versions

Up to 1.4 each version is one source file. From 1.5 on, the one package `tcspc_analysis/` is changed in place and versions are told apart by git tags (`v1.5`, …). The files of the earlier versions are kept.

| Version | File | What was added |
|---|---|---|
| 1.0 | `TCSPC_analysis_1.0ver.py` | the base program: TRES map, Crop, Mask, Kinetics, Global analysis, FLIM, CSV / .opju export |
| 1.1 | `TCSPC_analysis_1.1ver.py` | solvent subtraction in the Crop window (load a solvent `.phu`, adjust the scale, live preview) |
| 1.2 | `TCSPC_analysis_1.2ver.py` | single-delay spectra in the Crop window (time bin under the mouse, double-click to pin) |
| 1.3 | `TCSPC_analysis_1.3ver.py` | zoom / pan in the Crop window (wheel, right-button drag), linear / log colour and time axis, Auto color |
| 1.4 | `TCSPC_analysis_1.4ver.py` | freeze log (`TCSPC_analysis_freeze.log`), Kinetics fit on its own thread, opening a new file closes the analysis windows |
| 1.4.2 | `TCSPC_analysis_1.4ver.py` (same file) | stopping rules of the Kinetics fit and of Global analysis (Nelder-Mead) scaled to the data, so fits no longer run to the iteration limit for seconds |
| 1.5 | `tcspc_analysis/` (package), `run_tcspc_analysis.py` | no change in function: the 1.4.2 code split into modules as it was |
| 1.6 | `tcspc_analysis/` (tag `v1.6`) | fixes from a code review and a tidier screen; some fit and export results differ from 1.5 ([CHANGELOG.md](CHANGELOG.md)) |
| 1.7 | `tcspc_analysis/` (tag `v1.7`) | new look: grouped controls, coloured buttons, number boxes, a toolbar on every figure; Bin: locked until a file is open; a new default background window, so maps and fit results can differ from 1.6 ([CHANGELOG.md](CHANGELOG.md)) |

`TCSPC_analysis.bat` and the documents (`SETUP.md`, `ARCHITECTURE.md`) describe the package. No executable was released for 1.5 (its results are those of 1.4.2). To run a version up to 1.4 directly, name the file, e.g. `python TCSPC_analysis_1.2ver.py [file.phu]`.

The program's structure is in [ARCHITECTURE.md](ARCHITECTURE.md); the regression tests and how to run them are in [tests/README.md](tests/README.md) (in Korean; measurement files are needed separately).

## License

This program is released under the [MIT License](LICENSE); the earlier versions (1.0–1.6) are under the same terms. Anyone may use, change and redistribute it freely as long as the copyright notice and the license text go along; it comes without any warranty.

The executable (zip) also contains software by others - Python, Tcl/Tk, numpy, scipy, matplotlib, pywin32, originpro and more - each under its own license. Their list and full license texts go into `THIRD-PARTY-NOTICES.txt` inside the zip from 1.7 on.
