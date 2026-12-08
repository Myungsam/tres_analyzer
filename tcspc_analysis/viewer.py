"""The PHU / TRES tab: its controls, the file it shows and the windows it opens.

The figure and what the mouse does on it are in viewer_figure.py, everything
that is written to disk in viewer_export.py, the pinned decays in
viewer_pins.py; TRESViewer inherits all three.
"""
import math
import os
import threading

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .phu import read_phu
from .util import short_name
from .model import TRESModel, BG_WINDOW_PS
from .ui import button, group, spin
from .theme import FIXED_FONT, INK_FAINT, PIN, px
from .viewer_figure import _MapFigure
from .viewer_export import _Export
from .viewer_pins import _Pins
from .opju_export import OpjuStaging
from .dialogs.crop import CropDialog
from .dialogs.mask import MaskDialog
from .dialogs.kinetics import KineticsDialog
from .dialogs.global_analysis import GlobalAnalysisDialog
from .dialogs.scatter import ScatterDialog

CMAPS = ["turbo", "viridis", "inferno", "magma", "plasma", "cividis", "gray"]
BIN_FACTORS = (1, 2, 4, 8, 16, 32, 64)      # time bins of the file summed into one


def bin_choices(res_ps):
    """The BIN choices for a file with ``res_ps`` per time bin: (label, factor)."""
    return [(f"{res_ps * k:g} ps", k) for k in BIN_FACTORS]


BIN_CHOICES = bin_choices(4.0)              # before a file is loaded (PicoHarp default)


class TRESViewer(_MapFigure, _Export, _Pins):
    def __init__(self, parent, initial_path=None):
        self.parent = parent                  # the tab frame widgets pack into
        self.win = parent.winfo_toplevel()    # the window, for title/cursor
        self.model = None
        self.cursor = None       # (wi, ti)
        self.pinned = False
        self.view = None         # (w_lo, w_hi, t_lo, t_hi) zoom, None = full
        self.clim = None         # (vmin, vmax) contrast, None = auto
        self._drag = None        # in-flight rubber-band drag
        self._bg = {}            # blitting backgrounds

        self._build_filebar()
        self._build_controls()
        self._build_figure()

        if initial_path:
            self.load(initial_path)
        else:
            self._show_placeholder()

    # -- chrome -----------------------------------------------------------
    def _build_filebar(self):
        """The row of action buttons along the top: open / prepare the file,
        the analysis windows, and what writes files."""
        p = lambda n: px(self.parent, n)   # pixels at the display scaling
        bar = ttk.Frame(self.parent, padding=(p(10), p(6), p(10), p(4)))
        bar.pack(fill="x")
        self._bar2 = bar                      # (1.6: the row of the pop-up buttons)

        def sep():
            ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=p(6))

        self._loading = False                 # a file is being read (load_async)
        self.btn_open = button(bar, "Open file...", self.open_dialog)
        self.btn_open.pack(side="left", padx=(0, p(4)))

        # -- preprocessing: crop + wavelength masks, each its own pop-up --
        button(bar, "Crop...", self.open_crop).pack(side="left", padx=(0, p(4)))
        button(bar, "Mask λ...", self.open_mask).pack(side="left", padx=(0, p(4)))
        button(bar, "Scatter...", self.open_scatter).pack(side="left")
        self._crop_win = None
        self._mask_win = None
        self._scatter_win = None

        # -- analysis tools, each in its own pop-up window --
        sep()
        button(bar, "Kinetics...", self.open_kinetics,
                  role="Analysis").pack(side="left", padx=(0, p(4)))
        button(bar, "Global analysis...", self.open_global_analysis,
                  role="Analysis").pack(side="left")
        # one live window of each kind, so a second click just raises it
        self._kinetics_win = None
        self._global_win = None

        # -- what writes files: a CSV export per dataset, each staged for the
        #    .opju that "Export OPJU..." builds (opju_export.py)
        sep()
        button(bar, "Save map image...", self.save_map_image,
                  role="Export").pack(side="left", padx=(0, p(4)))
        self._exporting = False               # (load_async asks; no export blocks it now)
        for attr, text, cmd, role in (
                ("btn_export_tres", "Export TRES CSV", self.export_tres_csv, "Export"),
                ("btn_export_pins", "Export pins CSV", self.export_pins_csv, "Export"),
                ("btn_export_eads", "Export EADS CSV", self.export_eads_csv, "Export"),
                ("btn_export_opju", "Export OPJU...", self.open_opju_window, "Opju")):
            setattr(self, attr, button(bar, text, cmd, role=role))
            getattr(self, attr).pack(side="left", padx=(0, p(4)))
        # staged CSVs; the last Global-analysis result (kept when its window closes)
        self.opju_stage, self._opju_win, self._ga_export = OpjuStaging(), None, None

    def _open(self, attr, make):
        """Open the window kept in ``attr`` - or raise it when it is open."""
        if not self.model:
            messagebox.showinfo("No file loaded", "Load a .phu file first.", parent=self.win)
            return
        win = getattr(self, attr)
        if win is not None and win.alive:
            win.lift_and_refresh()
            return
        setattr(self, attr, make(self))

    def open_kinetics(self):
        """Open (or raise) the single-wavelength kinetics-fit window."""
        self._open("_kinetics_win", KineticsDialog)

    def open_global_analysis(self):
        """Open (or raise) the global-analysis window."""
        self._open("_global_win", GlobalAnalysisDialog)

    def open_crop(self):
        """Open (or raise) the crop window (wavelength + time window)."""
        self._open("_crop_win", CropDialog)

    def open_mask(self):
        """Open (or raise) the wavelength-mask window."""
        self._open("_mask_win", MaskDialog)

    def open_scatter(self):
        """Open (or raise) the solvent-scatter (Rayleigh / Raman) window."""
        self._open("_scatter_win", ScatterDialog)

    def _close_dialogs(self):
        """Drop every open Crop / Mask / Kinetics / Global-analysis window.

        Each is tied to the file that was loaded when it opened: the previews
        are that file's map, and a fit window keeps that file's time range, t0
        and result. Closing a Global-analysis window also stops its fit.
        """
        for w in (self._crop_win, self._mask_win, self._kinetics_win, self._global_win,
                  self._scatter_win):
            if w is not None and w.alive:
                w._on_close()
        self._crop_win = self._mask_win = self._scatter_win = None
        self._kinetics_win = self._global_win = None

    def _tell_dialogs(self):
        """Let the open pop-up windows follow a change made in this window."""
        for w in (self._crop_win, self._mask_win, self._kinetics_win, self._global_win,
                  self._scatter_win):
            if w is not None and w.alive:
                w.model_changed()

    def _build_controls(self):
        """The groups under the button row - Data, Background, Solvent,
        Display - and the status bar at the bottom of the tab."""
        p = lambda n: px(self.parent, n)   # pixels at the display scaling
        row = ttk.Frame(self.parent, padding=(p(6), 0, p(6), p(4)))
        row.pack(fill="x")
        groups = []

        def line(parent):
            f = ttk.Frame(parent)
            f.pack(fill="x", anchor="w", pady=(0, p(2)))
            return f

        def label(parent, text, gap=0):
            ttk.Label(parent, text=text).pack(side="left", padx=(gap, p(3)))

        # -- Data: what the map is built from --
        g = group(row, "Data")
        groups.append(g)
        a, b, c = line(g), line(g), line(g)

        label(a, "Time end:")
        self.var_tmax = tk.StringVar(value="")   # filled from the file on open
        e = spin(a, self.var_tmax, 1000, lo=1, on_change=self.apply_params)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self.apply_params())
        e.bind("<FocusOut>", lambda ev: self.apply_params())
        label(a, "ps", gap=p(3))

        label(a, "Bin:", gap=p(7))
        self.var_bin = tk.StringVar(value="16 ps")
        self._bins = dict(BIN_CHOICES)          # label -> rebin factor, for the loaded file
        # locked until a file is loaded: the choices are that file's bin widths
        cb2 = ttk.Combobox(a, textvariable=self.var_bin,
                           values=list(self._bins), width=7, state="disabled")
        cb2.pack(side="left")
        cb2.bind("<<ComboboxSelected>>", lambda e: self.apply_params())
        self.cb_bin = cb2

        # A .phu header carries no IRF flag and an IRF cannot be told apart from
        # the wavelength grid (it often sits on it), so whether curve 0 is an
        # IRF-only measurement is a manual choice - this checkbox. When on,
        # curve 0 is kept out of the map and only used to put t0 on its peak.
        self.var_irf = tk.BooleanVar(value=True)
        ttk.Checkbutton(b, text="First curve is IRF", variable=self.var_irf,
                        command=self.apply_params).pack(side="left", padx=(0, p(8)))

        self.var_t0 = tk.BooleanVar(value=False)
        ttk.Checkbutton(b, text="t0 at IRF peak", variable=self.var_t0,
                        command=self.apply_params).pack(side="left")

        label(c, "Offset:")
        self.var_offset = tk.StringVar(value="-50")   # default spectrograph calibration
        ent = spin(c, self.var_offset, 1, width=7, on_change=self.apply_offset)
        ent.pack(side="left")
        ent.bind("<Return>", lambda ev: self.apply_offset())
        label(c, "nm", gap=p(3))
        button(c, "Apply offset", self.apply_offset).pack(side="left", padx=(p(3), 0))

        # -- Background: the pre-pulse level taken off every curve --
        g = group(row, "Background")
        groups.append(g)
        a, b = line(g), line(g)

        self.var_bgsub = tk.BooleanVar(value=True)
        ttk.Checkbutton(a, text="Subtract background", variable=self.var_bgsub,
                        command=self.apply_params).pack(side="left")

        label(b, "BG window:")
        self.var_bg_lo = tk.StringVar(value=f"{BG_WINDOW_PS[0]:g}")
        self.var_bg_hi = tk.StringVar(value=f"{BG_WINDOW_PS[1]:g}")
        for var in (self.var_bg_lo, self.var_bg_hi):
            ent = spin(b, var, 100, on_change=self.apply_params)
            ent.pack(side="left")
            ent.bind("<Return>", lambda ev: self.apply_params())
            ent.bind("<FocusOut>", lambda ev: self.apply_params())
            if var is self.var_bg_lo:
                ttk.Label(b, text="-").pack(side="left", padx=p(3))
        label(b, "ps", gap=p(3))

        self.var_bginfo = tk.StringVar(value="")
        # the default window the file was opened with, in record time, and what
        # the info label says about it while it is unchanged: (window, kind)
        self._bg_auto = None
        # wraps instead of widening the row: a long note grows the group downwards
        self.lbl_bginfo = ttk.Label(g, textvariable=self.var_bginfo, style="Val.TLabel",
                                    foreground=PIN, wraplength=p(220), justify="left")
        self.lbl_bginfo.pack(anchor="w")

        # -- Solvent: on / off. The solvent itself is loaded and scaled in
        #    the Crop window; this only switches it, so the data can be
        #    compared with and without.
        g = group(row, "Solvent")
        groups.append(g)
        self.var_solv = tk.BooleanVar(value=False)
        self.chk_solv = ttk.Checkbutton(g, text="Subtract solvent",
                                        variable=self.var_solv,
                                        command=self.apply_params, state="disabled")
        self.chk_solv.pack(anchor="w", pady=(0, p(2)))
        self.var_solvinfo = tk.StringVar(value=self.NO_SOLVENT)
        ttk.Label(g, textvariable=self.var_solvinfo, style="Val.TLabel",
                  foreground=PIN, wraplength=p(160), justify="left").pack(anchor="w")
        # the solvent's Rayleigh / Raman bands, fitted in the Scatter window
        self.var_scat = tk.BooleanVar(value=False)
        self.chk_scat = ttk.Checkbutton(g, text="Remove scatter", variable=self.var_scat,
                                        command=self.apply_params, state="disabled")
        self.chk_scat.pack(anchor="w", pady=(p(2), 0))

        # -- Display: how the map is shown --
        g = group(row, "Display")
        groups.append(g)
        a, b, c = line(g), line(g), line(g)

        label(a, "Colormap:")
        self.var_cmap = tk.StringVar(value="turbo")
        cb = ttk.Combobox(a, textvariable=self.var_cmap, values=CMAPS,
                          width=9, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_colormap())

        self.var_log = tk.BooleanVar(value=True)
        ttk.Checkbutton(b, text="Log color", variable=self.var_log,
                        command=self._on_log_color).pack(side="left")

        button(c, "Reset zoom", self.reset_view).pack(side="left", padx=(0, p(4)))
        button(c, "Auto contrast", self.reset_contrast).pack(side="left")

        for i, g in enumerate(groups):
            g.pack(side="left", fill="y", padx=(0, p(4) if i < len(groups) - 1 else 0))

        # -- status bar: the file, its numbers and what the mouse does. Packed
        #    to the bottom before the figure, so the figure takes what is left.
        #    Two lines: the file and its numbers (in full at the smallest
        #    window), then the mouse legend.
        bar = ttk.Frame(self.parent, style="Status.TFrame", padding=(p(6), p(2), p(6), p(3)))
        bar.pack(side="bottom", fill="x")
        ttk.Separator(self.parent, orient="horizontal").pack(side="bottom", fill="x")
        line1 = ttk.Frame(bar, style="Status.TFrame")
        line1.pack(fill="x")
        self.var_path = tk.StringVar(value="No file loaded")
        ttk.Entry(line1, textvariable=self.var_path, state="readonly", width=40,
                  font=FIXED_FONT).pack(side="left", padx=(0, p(8)))
        self.var_meta = tk.StringVar(value="")
        ttk.Label(line1, textvariable=self.var_meta, style="Status.TLabel",
                  foreground=INK_FAINT).pack(side="left")
        ttk.Label(bar, style="Status.TLabel",
                  text="map: drag = zoom | click = pin | right-click = reset      "
                       "colorbar: drag = contrast | right-click = auto").pack(anchor="w", pady=(p(1), 0))

        self._build_pin_row()       # (viewer_pins.py)

    NO_SOLVENT = "no solvent - load one in Crop..."

    def _sync_solvent_ui(self):
        """Mirror the model's solvent state into the checkbox and its label
        (and its scatter removal into that checkbox)."""
        m = self.model
        if m and m.scatter:
            self.chk_scat.configure(state="normal")
            self.var_scat.set(m.scatter_sub)
        else:
            self.var_scat.set(False)
            self.chk_scat.configure(state="disabled")
        if not m or m.solvent is None:
            self.var_solv.set(False)
            self.chk_solv.configure(state="disabled")
            self.var_solvinfo.set(self.NO_SOLVENT)
            return
        self.chk_solv.configure(state="normal")
        self.var_solv.set(m.solvent_sub)
        info = f'x{m.solvent_scale:g}  {short_name(m.solvent["path"])}'
        if m.solvent_active:
            info += f"  ({m.neg_frac:.0%} of bins below 0)"
        self.var_solvinfo.set(info)

    # -- loading ----------------------------------------------------------
    def open_dialog(self):
        path = filedialog.askopenfilename(
            title="Open PicoQuant histogram file",
            filetypes=[("PicoQuant histogram", "*.phu"), ("All files", "*.*")],
        )
        if path:
            self.load_async(path)

    def load_async(self, path):
        """Open ``path`` without holding up the window: what the Open button does.

        The file is read on a worker thread - one that Windows first has to
        fetch (an online-only OneDrive file) can take a while - and the window
        says so meanwhile. Everything after the read happens back here on the
        main thread, exactly as in load().
        """
        if self._loading or self._exporting:
            return
        got = {}

        def read():
            try:
                got["phu"] = read_phu(path)
            except Exception as exc:        # noqa: BLE001 - shown in the box below
                got["error"] = exc

        worker = threading.Thread(target=read, daemon=True)
        worker.start()
        self._loading = True
        info = self.var_meta.get()
        self.btn_open.configure(state="disabled")
        self.win.config(cursor="watch")
        self.var_meta.set(f"Reading {os.path.basename(path)} ...")

        def poll():
            try:
                still_here = bool(self.win.winfo_exists())
            except tk.TclError:
                still_here = False
            if not still_here:              # the program was closed meanwhile
                return
            if worker.is_alive():
                self.win.after(50, poll)
                return
            self._loading = False
            self.btn_open.configure(state="normal")
            self.win.config(cursor="")
            self.var_meta.set(info)
            if "error" in got:
                messagebox.showerror("Could not read file", str(got["error"]), parent=self.win)
            else:
                self._show_loaded(got["phu"], path)

        poll()

    def load(self, path):
        """Open ``path`` and return when it is on screen."""
        try:
            phu = read_phu(path)
        except Exception as exc:
            messagebox.showerror("Could not read file", str(exc), parent=self.win)
            return
        self._show_loaded(phu, path)

    def _show_loaded(self, phu, path):
        # The new model is built completely before anything of the old file is
        # given up: a file that cannot be shown leaves the window as it was.
        old, old_tmax = self.model, self.var_tmax.get()
        old_bg = (self.var_bg_lo.get(), self.var_bg_hi.get())
        old_bins = (self._bins, self.var_bin.get(), str(self.cb_bin.cget("state")))
        try:
            model = TRESModel(phu, build=False)     # built once, below, with the settings
            # A .phu header has no IRF flag, so whether curve 0 is an IRF-only
            # measurement is the user's call via the "First curve is IRF" checkbox.
            model.first_is_irf = self.var_irf.get()
            model.t0_align = self.var_t0.get()
            # the choices are this file's bin widths; keep the width that was
            # selected (16 ps stays 16 ps on an 8 ps file), or the nearest one
            bins = dict(bin_choices(phu["res_ps"]))
            try:
                wanted = float(self.var_bin.get().split()[0])
            except (ValueError, IndexError):
                wanted = 4.0 * phu["res_ps"]
            bin_label = min(bins, key=lambda k: abs(bins[k] * phu["res_ps"] - wanted))
            model.rebin = bins[bin_label]
            model.bg_sub = self.var_bgsub.get()
            # the offset calibrates the spectrograph, not the file, so it carries over
            model.wl_offset = self._float_var(self.var_offset, 0.0)
            # open on everything that was actually recorded, empty tail trimmed
            model.t_max_ps = model.t_data_ps
            model.rebuild()
            self.model = model
            self._bins = bins
            self.cb_bin.configure(values=list(bins), state="readonly")
            self.var_bin.set(bin_label)
            self.var_tmax.set(f"{model.t_max_ps:.0f}")
            # the default window is in record time: on screen it moves with t0
            window = model.default_bg_window()
            self._set_bg_window(window[0] - model.t0, window[1] - model.t0)
            self._bg_auto = (window, "short" if model.bg_short(window)
                             else "clipped" if window[1] < BG_WINDOW_PS[1] else None)
        except Exception as exc:        # noqa: BLE001 - whatever the file trips over
            self.model = old
            self.var_tmax.set(old_tmax)
            self.var_bg_lo.set(old_bg[0]); self.var_bg_hi.set(old_bg[1])
            self._bins = old_bins[0]
            self.cb_bin.configure(values=list(self._bins), state=old_bins[2])
            self.var_bin.set(old_bins[1])
            messagebox.showerror(
                "Could not read file",
                f"{os.path.basename(path)} was read but cannot be shown:\n"
                f"{type(exc).__name__}: {exc}", parent=self.win)
            return
        # the pop-up windows, the pins and the staged CSVs belong to the old file's data
        self._close_dialogs(); self._forget_pins_and_staging()
        # (a solvent belongs to the sample it was matched against, so the new
        # model starts without one and redraw() disables the checkbox again)

        self.cursor = None
        self.pinned = False
        self.view = None
        self.clim = None
        self.var_path.set(path)

        acq = f'{phu["acq_ms"] / 1000:g} s' if phu["acq_ms"] else "-"
        sync = f' | sync {phu["sync_rate"] / 1e6:.2f} MHz' if phu["sync_rate"] else ""
        self.var_meta.set(
            f'{phu["hw_type"]} SN {phu["serial"]} | {phu["ncurves"]} curves | '
            f'{phu["wls"][0]:.0f}-{phu["wls"][-1]:.0f} {phu["param_unit"]} | '
            f'{phu["nbins"]:,} bins @ {phu["res_ps"]:g} ps | acq {acq}/curve{sync}'
        )
        self.redraw(full=True)

    def _bg_note(self):
        """What the background info label adds while the window is still the
        one the file opened with: (text, is a warning). A window typed in the
        boxes is the user's and gets no note."""
        m, auto = self.model, self._bg_auto
        if not m or not auto or auto[1] is None or not m.bg_sub:
            return "", False
        (lo, hi), kind = auto
        # the boxes are rounded to 0.1 ps at every t0 change, which adds up:
        # "unchanged" means within half a time bin
        tol = 0.5 * m.dt_ps
        if abs(m.bg_lo_ps + m.t0 - lo) > tol or abs(m.bg_hi_ps + m.t0 - hi) > tol:
            return "", False
        if kind == "short":
            return "  ** no pre-pulse region - set BG window by hand", True
        return "  (ends before IRF peak)", False

    @staticmethod
    def _float_var(var, default):
        """Read a Tk entry as a finite float, rewriting it when it is not one."""
        try:
            value = float(var.get())
            if not math.isfinite(value):
                raise ValueError
            return value
        except ValueError:
            var.set(f"{default:g}")
            return default

    def _set_bg_window(self, lo_ps, hi_ps):
        """Move the background window and mirror it into the entry boxes."""
        m = self.model
        # t0 carries float noise far below one picosecond, which a round trip
        # through the entry box would otherwise accumulate; -0.0 prints as "-0"
        lo_ps, hi_ps = round(lo_ps, 1) + 0.0, round(hi_ps, 1) + 0.0
        m.bg_lo_ps, m.bg_hi_ps = lo_ps, hi_ps
        self.var_bg_lo.set(f"{lo_ps:g}")
        self.var_bg_hi.set(f"{hi_ps:g}")
        m.subtract_background()

    def _shown_settings(self):
        """The controls as apply_params() reads them."""
        m = self.model
        return (self.var_tmax.get().strip(), self.var_bin.get(),
                bool(self.var_irf.get()), bool(self.var_t0.get()),
                bool(self.var_bgsub.get()), self.var_bg_lo.get().strip(),
                self.var_bg_hi.get().strip(),
                bool(self.var_solv.get()) and m.solvent is not None,
                bool(self.var_scat.get()) and bool(m.scatter))

    def _model_settings(self):
        """The same settings as the model holds them, written the way the
        controls show them - so a box that was not touched compares equal."""
        m = self.model
        label = next((k for k, v in self._bins.items() if v == m.rebin), None)
        return (f"{m.t_max_ps:.0f}", label, bool(m.first_is_irf),
                bool(m.t0_align), bool(m.bg_sub), f"{m.bg_lo_ps:g}",
                f"{m.bg_hi_ps:g}", bool(m.solvent_sub), bool(m.scatter_sub))

    def apply_params(self):
        if not self.model:
            return
        m = self.model
        # <FocusOut> lands here whenever the window loses the focus with the
        # caret in one of the boxes; with nothing changed there is nothing to
        # recompute, and no reason to throw a hand-picked contrast away
        before = self._model_settings()
        if self._shown_settings() == before:
            return
        try:
            tmax = float(self.var_tmax.get())
            if not tmax > 0:            # also catches nan
                raise ValueError
        except ValueError:
            tmax = m.t_data_ps          # unreadable entry falls back to the default
            self.var_tmax.set(f"{tmax:.0f}")

        t0_before = m.t0
        default = m.default_bg_window()     # for an unreadable window box
        # where the cursor is, in wavelength and in delay from the start of
        # the record - its indices mean something else after the rebuild
        at = None
        if self.cursor:
            wi, ti = self.cursor
            at = (float(m.wls[wi]), float(m.times[ti] + m.t0))
        m.t_max_ps = min(tmax, m.t_full_ps)
        if tmax > m.t_max_ps:           # asked for more delay than was measured
            self.var_tmax.set(f"{m.t_max_ps:.0f}")
        m.rebin = self._bins[self.var_bin.get()]
        m.first_is_irf = self.var_irf.get()
        m.t0_align = self.var_t0.get()
        m.bg_sub = self.var_bgsub.get()
        m.bg_lo_ps = self._float_var(self.var_bg_lo, default[0] - t0_before)
        m.bg_hi_ps = self._float_var(self.var_bg_hi, default[1] - t0_before)
        m.solvent_sub = self.var_solv.get() and m.solvent is not None
        m.scatter_sub = bool(self.var_scat.get()) and bool(m.scatter)
        m.rebuild()

        # The window is quoted in display time, so moving t0 - by aligning to the
        # IRF peak, or by dropping the IRF curve - would slide it onto a different
        # part of the record: a pre-pulse baseline would land on the emission peak
        # and the subtraction would take the whole map negative. Shift the numbers
        # by the same amount so the window keeps covering the same real delays.
        shift = t0_before - m.t0
        if shift:
            self._set_bg_window(m.bg_lo_ps + shift, m.bg_hi_ps + shift)

        # counts per bin change with the rebin factor, the background, the
        # solvent and the IRF curve leaving the map, so a contrast picked for
        # the old scale is meaningless; a new time span or t0 leaves it valid
        after = self._model_settings()
        if before[1:3] + before[4:] != after[1:3] + after[4:]:
            self.clim = None
        self._clamp_view()

        if at:
            self.cursor = self._cell_near(at[0], at[1] - m.t0)
        self.redraw(full=True)
        self._tell_dialogs()

    def apply_offset(self):
        """Shift every wavelength by the number of nm in the OFFSET box.

        The offset is absolute - it is always measured from the wavelengths
        stored in the file - so pressing the button twice does not shift twice.
        """
        if not self.model:
            return
        m = self.model
        new = self._float_var(self.var_offset, m.wl_offset)
        delta = new - m.wl_offset
        if delta == 0.0:
            return
        at = None
        if self.cursor:
            wi, ti = self.cursor
            at = (float(m.wls[wi]) + delta, float(m.times[ti]))
        # The crop range and the masks are quoted in the nm on show. They go
        # along with the axis, so that they keep the curves they were put on:
        # a mask on a scatter line stays on that line.
        if m.crop_wl is not None:
            m.crop_wl = (m.crop_wl[0] + delta, m.crop_wl[1] + delta)
        m.masks = [(a + delta, b + delta) for a, b in m.masks]
        self._shift_pins(delta)         # the pins and the λ box likewise
        m.wl_offset = new
        m.rebuild()          # the wavelengths come straight off the file each time
        # the cursor follows its curve
        if at:
            self.cursor = self._cell_near(*at)

        # carry a zoom rectangle along, otherwise it would frame different lines
        if self.view:
            x0, x1, y0, y1 = self.view
            self.view = (x0 + delta, x1 + delta, y0, y1)
            self._clamp_view()
        self.redraw(full=True)
        self._tell_dialogs()

    def _busy_reading(self):
        """True (with a note to the user) while Open is reading a file: what
        is on screen is about to be replaced, and a save dialog opened now
        would still be up when it is - the old name over the new data."""
        if self._loading:
            messagebox.showinfo(
                "Reading a file",
                "A file is being opened. Try again when it is on screen.", parent=self.win)
        return self._loading
