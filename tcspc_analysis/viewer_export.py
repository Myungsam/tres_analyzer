"""The TRES tab's exports: picture and CSV; each CSV is also staged for the
Origin project that "Export OPJU..." writes (opju_export.py)."""
import os

import numpy as np

from matplotlib.figure import Figure
from matplotlib.ticker import LogFormatterSciNotation, LogLocator

from tkinter import filedialog, messagebox

from .paths import user_dir
from .map_style import draw_map
from .opju_export import OpjuDatasetDialog, stage as stage_opju
from .pins import decay_table
from .model import wavelength_grid
from .theme import BG, INK, INK_FAINT, LINE, PANEL, shade_wl_masks


# Numbers in the map and steady-state CSV: eight digits, like the fit exports.
# (Six lost up to 4 ps in the time column of a long record and 4e-6 of a count.)
CSV_NUMBER = "%.8g"


def _name_fonts():
    """Font families for a file name drawn into a picture: matplotlib's own
    font, then one with Hangul where this computer has one (the default font
    draws empty boxes for it)."""
    from matplotlib import font_manager
    out = ["DejaVu Sans"]
    for name in ("Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "AppleGothic"):
        try:
            font_manager.findfont(name, fallback_to_default=False)
        except Exception:
            continue
        out.append(name)
        break
    return out


class _Export:
    """Everything the TRES tab writes: the map picture, the CSVs of the map,
    the pinned decays (each staged for the Origin project), the path the fit
    windows' exports take (the EADS too), and the window that writes the .opju.
    Part of TRESViewer (viewer.py).
    """

    # -- export -----------------------------------------------------------
    def save_map_image(self):
        """Write the TRES map alone as a picture - not the surrounding panels.

        Carries the colormap and contrast on screen and covers exactly the
        region the map is showing, so a zoom crops the picture as well. For the
        numbers behind it, use "Export data".
        """
        if self._busy_reading():
            return
        if not self.model:
            messagebox.showinfo("No file loaded", "Load a .phu file first.", parent=self.win)
            return

        base = os.path.splitext(os.path.basename(self.model.phu["path"]))[0]
        path = filedialog.asksaveasfilename(
            title="Save TRES map image", defaultextension=".png",
            initialfile=f"{base}_TRESmap.png",
            filetypes=[("PNG image", "*.png"), ("PDF document", "*.pdf"),
                       ("SVG image", "*.svg")],
        )
        if not path:
            return

        wls, times, Z = self._export_region()
        try:
            self._write_map_image(path, wls, times, Z)
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.win)
            return

        messagebox.showinfo(
            "Map image saved",
            f"{Z.shape[1]} wavelengths x {Z.shape[0]} time bins "
            f"({wls[0]:.0f}-{wls[-1]:.0f} nm, {times[0]:,.0f}-{times[-1]:,.0f} ps)"
            + ("  [current zoom]" if self.view else "") + "\n\n"
            f"image  {path}", parent=self.win)

    def _export_region(self):
        """The map as (wavelengths, times, Z[time, wavelength]), zoom applied."""
        m = self.model
        if self.view:
            x0, x1, y0, y1 = self.view
        else:
            (x0, x1), y0, y1 = m.wl_edges, m.t_lo, m.t_hi

        wi = np.nonzero((m.wls >= x0) & (m.wls <= x1))[0]
        ti = np.nonzero((m.times >= y0) & (m.times <= y1))[0]
        # a rectangle dragged narrower than one bin still has to export something
        if not len(wi):
            wi = np.array([int(np.argmin(np.abs(m.wls - (x0 + x1) / 2)))])
        if not len(ti):
            ti = np.array([int(np.argmin(np.abs(m.times - (y0 + y1) / 2)))])

        return m.wls[wi], m.times[ti], m.E[np.ix_(wi, ti)].T

    def _export_note(self):
        """One line of provenance, shared by the image and the data file."""
        m = self.model
        bits = [f"bin {m.dt_ps:g} ps"]
        if m.irf is not None:
            bits.append(f"IRF {m.irf_wl:.0f} nm - FWHM {m.irf_fwhm_ps:.0f} ps")
        if m.t0_align:
            bits.append("t0 at IRF peak")
        if m.bg_spec is not None:
            bits.append(f"bg subtracted {m.bg_window_ps[0]:,.0f}-{m.bg_window_ps[1]:,.0f} ps")
        else:
            bits.append("bg not subtracted")
        if m.wl_offset:
            bits.append(f"offset {m.wl_offset:+g} nm")
        if m.crop_wl is not None:
            bits.append(f"crop {min(m.crop_wl):g}-{max(m.crop_wl):g} nm")
        if m.t_min_ps > 0:
            bits.append(f"t from {m.t_min_ps:g} ps")
        if m.masks:
            bits.append("masked " +
                        ", ".join(f"{min(a, b):g}-{max(a, b):g}" for a, b in m.masks)
                        + " nm")
        if m.solvent_active:
            moved = (f" moved {m.solvent_dwl_nm:+g} nm {m.solvent_dt_ps:+g} ps"
                     if m.solvent_moved else "")
            if m.solvent.get("regridded"):
                moved += " resampled to the sample grid"
            bits.append(f"solvent subtracted x{m.solvent_scale:g}{moved} "
                        f'({os.path.basename(m.solvent["path"])})')
        if m.scatter_active:
            bits.append("scatter removed at " + ", ".join(
                f'{b["center_nm"]:.1f}' for b in m.scatter_bands_shown()) + " nm")
        return "  |  ".join(bits)

    def _extent_of(self, wls, times):
        """Pixel edges of the exported block, in data coordinates."""
        m = self.model
        # one curve alone: as wide as a column of the map (not as the map)
        dw = wavelength_grid(wls)[2] if len(wls) > 1 else m.wl_step
        return [wls[0] - dw / 2, wls[-1] + dw / 2,
                times[0] - m.dt_ps / 2, times[-1] + m.dt_ps / 2]

    def _write_map_image(self, path, wls, times, Z):
        """Render the map on its own figure - no decay, spectrum or ribbon."""
        norm, cmap, lo, log = self._color_scale()

        fig = Figure(figsize=(10.0, 6.4), dpi=100, facecolor=PANEL)
        ax = fig.add_axes([0.085, 0.095, 0.795, 0.800])
        cax = fig.add_axes([0.900, 0.095, 0.022, 0.800])
        for a in (ax, cax):
            a.set_facecolor(BG)
            for s in a.spines.values():
                s.set_color(LINE)
            a.tick_params(colors=INK_FAINT, labelsize=8, length=3)
            a.xaxis.label.set_color(INK_FAINT)
            a.yaxis.label.set_color(INK_FAINT)

        col, n_cols, _ = wavelength_grid(wls)
        if n_cols != len(wls):              # unevenly spaced: empty columns between
            wide = np.full((Z.shape[0], n_cols), np.nan)
            wide[:, col] = Z
            Z = wide
        im = draw_map(ax, Z, self._extent_of(wls, times), cmap, norm, log,
                      *self._map_style())       # the window's Style and Levels
        ext = self._extent_of(wls, times)
        shade_wl_masks(ax, self.model.masks, ext[0], ext[1])
        ax.set_xlabel("Wavelength (nm)", fontsize=9.5)
        ax.set_ylabel("Time (ps)", fontsize=9.5)
        # two figure-level lines rather than a title, so the second one cannot
        # be pushed into the first by a long file name
        fig.text(0.085, 0.950, os.path.basename(self.model.phu["path"]),
                 color=INK, fontsize=10.5, ha="left", va="bottom",
                 fontfamily=_name_fonts())  # a file name may be in Hangul
        fig.text(0.085, 0.912, self._export_note(), color=INK_FAINT,
                 fontsize=8, ha="left", va="bottom")

        cb = fig.colorbar(im, cax=cax)
        if log and self._map_style()[0] != "Heatmap":     # label decades, not level edges
            cb.ax.yaxis.set_major_locator(LogLocator(base=10))
            cb.ax.yaxis.set_major_formatter(LogFormatterSciNotation())
        cb.set_label("Counts" + (" (log)" if log else ""),
                     color=INK_FAINT, fontsize=8.5)
        cb.ax.tick_params(colors=INK_FAINT, labelsize=7.5)
        cb.outline.set_color(LINE)

        fig.savefig(path, dpi=200, facecolor=PANEL)

    def _write_map_csv(self, path, wls, times, Z, zoomed=False):
        """The same block as a matrix: one row per delay, one column per line.

        The commented preamble records how the numbers were produced; readers
        that cannot skip it (`pandas.read_csv(..., comment="#")` can) will find
        the table starting at the first line that does not begin with "#".
        """
        m = self.model
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("# TRES map\n")
            fh.write(f'# source: {m.phu["path"]}\n')
            fh.write(f"# {self._export_note()}\n")
            fh.write(f'# instrument: {m.phu["hw_type"]} SN {m.phu["serial"]}'
                     f' - {m.phu["res_ps"]:g} ps native resolution\n')
            if zoomed:
                fh.write("# region: current zoom\n")
            fh.write("# values: counts per time bin"
                     + (", background subtracted\n" if m.bg_spec is not None else "\n"))
            fh.write("# rows: delay in ps (first column) | "
                     "columns: wavelength in nm (first row)\n")
            fh.write("time_ps\\wavelength_nm," + ",".join(f"{w:g}" for w in wls) + "\n")
            np.savetxt(fh, np.column_stack([times, Z]), delimiter=",", fmt=CSV_NUMBER)

    # -- CSV exports, each staged for the Origin project -------------------
    def _default_data_dir(self):
        """The default home for exported data: the project's Data\\exports\\
        folder, or Documents\\TCSPC_analysis\\Data\\exports for a frozen
        build (see user_dir)."""
        return os.path.join(user_dir(), "Data", "exports")

    def _save_dir(self):
        """Where the save dialogs open: the folder of the file opened with
        Open file, else _default_data_dir()."""
        m = getattr(self, "model", None)
        path = (m.phu or {}).get("path", "") if m is not None else ""
        folder = os.path.dirname(os.path.abspath(path)) if path else ""
        return folder if folder and os.path.isdir(folder) else self._default_data_dir()

    def _map_arrays_full(self):
        """The whole map as (wavelengths, times, Z[time, wavelength]); no zoom.

        The data export archives the complete record, so unlike the image it
        ignores the current zoom.
        """
        m = self.model
        return m.wls.copy(), m.times.copy(), m.E.T.copy()

    def _steady_arrays(self):
        """Steady-state spectrum as (wavelengths, summed counts, normalised)."""
        m = self.model
        ss = m.spec_total.copy()   # NaN at masked wavelengths (a gap, kept)
        peak = float(np.nanmax(np.abs(ss))) if np.isfinite(ss).any() else 0.0
        norm = ss / peak if peak > 0 else np.zeros_like(ss)
        return m.wls.copy(), ss, norm

    def _phu_stem(self):
        return os.path.splitext(os.path.basename(self.model.phu["path"]))[0]

    def _ask_csv_stem(self, title, default_stem, suffixes, owner=None):
        """Ask for a base name; -> (folder, stem) or None. A name picked that
        already ends in one of the ``suffixes`` (a file written before) loses
        it, so every file of the export shares the stem."""
        folder = self._save_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception:
            folder = ""
        chosen = filedialog.asksaveasfilename(
            title=title, defaultextension=".csv", initialdir=folder or None,
            initialfile=f"{default_stem}_{suffixes[0]}.csv", parent=owner or self.win,
            filetypes=[("CSV data", "*.csv"), ("All files", "*.*")],
            confirmoverwrite=False,     # asked below, for every file that is written
        )
        if not chosen:
            return None
        stem = os.path.splitext(os.path.basename(chosen))[0]
        for suf in suffixes:
            if stem.lower().endswith("_" + suf.lower()):
                stem = stem[: -len(suf) - 1]
                break
        return os.path.dirname(chosen) or folder or ".", stem or default_stem

    def _no_file(self):
        if self._busy_reading():
            return True
        if not self.model:
            messagebox.showinfo("No file loaded", "Load a .phu file first.", parent=self.win)
            return True
        return False

    def _report_written(self, files, staged, owner=None):
        text = "CSV\n    " + "\n    ".join(files)
        if staged:
            text += ("\n\nStaged for the Origin project: " + ", ".join(staged)
                     + "\n(Export OPJU... writes the .opju)")
        messagebox.showinfo("Export complete", text, parent=owner or self.win)
        win = getattr(self, "_opju_win", None)
        if win is not None and win.alive:
            win.refresh()

    def export_tres_csv(self):
        """The TRES map and its steady-state spectrum, in full (the whole
        processed record, not the zoom): {stem}_TRESmap.csv and
        {stem}_steadystate.csv, both staged for the .opju."""
        if self._no_file():
            return
        got = self._ask_csv_stem("Export TRES data as CSV", self._phu_stem(),
                                 ["TRESmap", "steadystate"])
        if not got:
            return
        folder, stem = got
        tres_csv = os.path.join(folder, f"{stem}_TRESmap.csv")
        steady_csv = os.path.join(folder, f"{stem}_steadystate.csv")
        if not self._confirm_replace([tres_csv, steady_csv], self.win):
            return
        on_disk = []
        try:
            wls, times, Z = self._map_arrays_full()
            self._write_map_csv(tres_csv, wls, times, Z, zoomed=False)
            on_disk.append(tres_csv)
            self._write_steady_state_csv(steady_csv)
            on_disk.append(steady_csv)
        except Exception as exc:
            messagebox.showerror("Export failed", self._failure_text(exc, on_disk), parent=self.win)
            return
        staged = []
        if stage_opju(self, "TRES_map", tres_csv, f"{len(wls)} wavelengths x {len(times)} delays"):
            staged.append("TRES_map")
        if stage_opju(self, "steady_state", steady_csv, f"{len(wls)} wavelengths"):
            staged.append("Steady_state")
        self._report_written(on_disk, staged)

    def export_pins_csv(self):
        """The pinned decays (and the solvent's, and the IRF) as one table:
        {stem}_pinned_decays.csv, staged for the .opju."""
        if self._no_file():
            return
        m = self.model
        band = self._pin_band()
        times, cols = decay_table(m, self.pins, *(band or (None, None)))
        if not self.pins:
            messagebox.showinfo("No pins", "Pin one or more decays first (Pin, under the map).",
                                parent=self.win)
            return
        got = self._ask_csv_stem("Export pinned decays as CSV", self._phu_stem(),
                                 ["pinned_decays"])
        if not got:
            return
        folder, stem = got
        path = os.path.join(folder, f"{stem}_pinned_decays.csv")
        if not self._confirm_replace([path], self.win):
            return
        try:
            self._write_decays_csv(path, times, cols)
        except Exception as exc:
            messagebox.showerror("Export failed", self._failure_text(exc, []), parent=self.win)
            return
        n = sum(c["kind"] == "pin" for c in cols)
        staged = (["Decays"] if stage_opju(
            self, "pinned_decays", path,
            f"{n} pinned" + (" + solvent" if any(c["kind"] == "solvent" for c in cols) else ""))
            else [])
        self._report_written([path], staged)

    def _write_decays_csv(self, path, times, cols):
        m = self.model
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("# pinned decays\n")
            fh.write(f'# source: {m.phu["path"]}\n')
            fh.write(f"# {self._export_note()}\n")
            fh.write(f'# instrument: {m.phu["hw_type"]} SN {m.phu["serial"]}'
                     f' - {m.phu["res_ps"]:g} ps native resolution\n')
            fh.write("# values: counts per time bin, the mean of the curves inside each band"
                     + (" (background subtracted)" if m.bg_spec is not None else "") + "\n")
            fh.write("# band: curves within centre +/- width/2 on the measured grid "
                     "(the nearest curve when none is inside)\n")
            for c in cols:
                what = {"pin": "sample", "solvent":
                        f"solvent x{m.solvent_scale:g} as subtracted (at the band in the boxes)",
                        "irf": "IRF curve, raw counts"}[c["kind"]]
                fh.write(f'# {c["name"]}: {what}, {c["band"]}, {c["n"]} curve(s)\n')
            fh.write("time_ps," + ",".join(c["name"] for c in cols) + "\n")
            np.savetxt(fh, np.column_stack([times] + [c["values"] for c in cols]),
                       delimiter=",", fmt=CSV_NUMBER)

    def export_analysis(self, default_base, parts, owner=None):
        """CSV export for an analysis window (Global analysis > Export results
        writes the EADS and DADS this way, staged for the .opju).

        `parts` is a list of dicts, one per table:
            {"suffix": str,          # names the file: {stem}_{suffix}.csv
             "csv":   fn(path),      # writes that CSV
             "stage": key}           # optional: staged for the .opju under this key
        `owner` is the window that asked (its dialogs sit on it).
        """
        if self._busy_reading():
            return
        got = self._ask_csv_stem("Export results as CSV - choose a base name", default_base,
                                 [p["suffix"] for p in parts], owner)
        if not got:
            return
        folder, stem = got
        files = [os.path.join(folder, f"{stem}_{p['suffix']}.csv") for p in parts]
        if not self._confirm_replace(files, owner or self.win):
            return
        on_disk = []
        try:
            for p, fp in zip(parts, files):
                p["csv"](fp)
                on_disk.append(fp)
        except Exception as exc:
            messagebox.showerror("Export failed", self._failure_text(exc, on_disk),
                                 parent=(owner or self.win))
            return
        staged = []
        for p, fp in zip(parts, files):
            key = p.get("stage")
            if key and stage_opju(self, key, fp, p.get("note", "")):
                staged.append(p["suffix"])
        self._report_written(files, staged, owner)

    def open_opju_window(self):
        """Export OPJU...: the opju dataset info window (what is staged, Save)."""
        if self._busy_reading():
            return
        win = self._opju_win
        if win is not None and win.alive:
            win.lift_and_refresh()
            return
        self._opju_win = OpjuDatasetDialog(self)

    @staticmethod
    def _confirm_replace(paths, parent=None):
        """Ask before writing over files that exist. The file dialog can only
        ask about the base name typed into it, which is not one of the files
        that get written ({base}_TRESmap.csv, {base}_kinetics.csv, ...)."""
        have = [p for p in paths if os.path.exists(p)]
        if not have:
            return True
        return messagebox.askyesno(
            "Replace existing files?",
            "These files already exist:\n\n" + "\n".join(have)
            + "\n\nReplace them?", parent=parent)

    @staticmethod
    def _failure_text(exc, on_disk):
        """The error box of an export: what went wrong, and - an export is
        several files - which of them were written before that."""
        text = str(exc)
        if on_disk:
            text += ("\n\nWritten before the failure:\n"
                     + "\n".join(f"    {p}" for p in on_disk))
        return text

    def _write_steady_state_csv(self, path):
        """One row per wavelength: summed counts, and the same normalised to 1.

        Same commented preamble as the map file, so both carry the settings
        the numbers were produced under and both are readable with
        `pandas.read_csv(..., comment="#")`.
        """
        m = self.model
        ss = m.spec_total
        peak = float(np.nanmax(np.abs(ss))) if np.isfinite(ss).any() else 0.0
        norm = ss / peak if peak > 0 else np.zeros_like(ss)

        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("# steady-state fluorescence spectrum\n")
            fh.write(f'# source: {m.phu["path"]}\n')
            fh.write(f"# {self._export_note()}\n")
            fh.write(f'# instrument: {m.phu["hw_type"]} SN {m.phu["serial"]}'
                     f' - {m.phu["res_ps"]:g} ps native resolution\n')
            # t_lo is -t0, which is -0.0 when t0 is off and would print as "-0"
            fh.write(f"# values: counts summed over all {m.n_t} time bins of the "
                     f"displayed record ({m.t_lo + 0.0:,.0f} to {m.t_hi:,.0f} ps)"
                     + (", background subtracted\n" if m.bg_spec is not None else "\n"))
            fh.write("# counts_norm: counts_sum divided by its peak\n")
            fh.write("wavelength_nm,counts_sum,counts_norm\n")
            np.savetxt(fh, np.column_stack([m.wls, ss, norm]),
                       delimiter=",", fmt=("%g", CSV_NUMBER, CSV_NUMBER))
