"""The Scatter window: fit the solvent's Rayleigh / Raman bands, take them out
of the map, and keep them per solvent in the database. Bands are labelled
Rayleigh, Raman or instrument (scatter.band_kind), checked against the
listed lines of the solvent and against its database entries at other
excitations (scatter.excitation_check); the FFT scatter index
(scatter_fft.scatter_index) can find them and is drawn with the fit. Each fit
also measures the bands' time shapes along the wavelength axis
(scatter_lfft): reported against the IRF's, and offered as the time shape
of the removal in place of the fitted one."""
import queue
import threading

import numpy as np

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec

import tkinter as tk
from tkinter import messagebox, ttk

from ..fitting import FitInputError
from ..scatter import (DB_CENTER_TOL_NM, KINDS, MAX_BAND_FWHM_NM, WIDTH_TOL, ScatterStopped, SolventDB,
                       band_kind, band_line, band_time, band_width_cm1, bands_from_entry, detect_bands, entry_from_fit,
                       excitation_check, fit_scatter, irf_profile_of, known_raman_lines,
                       raman_shift_cm1)
from ..scatter_fft import detect_bands_fft, scatter_index
from ..scatter_lfft import K_CUT, MIN_SNR, band_time_shapes, refit_with_shapes
from ..theme import ACCENT, BG, FIXED_FONT, INK, INK_DIM, INK_FAINT, LINE, PANEL, PIN, px
from ..ui import attach_toolbar, button, group, spin
from .common import _FitDialog, _style_analysis_ax, fmt_ps, in_range, ink_legend, read_number

MAX_BANDS = 6
PROFILES = ("measured IRF", "Gaussian")
LINES = ("Gaussian", "measured (from database)")
WEIGHTS = ("none", "Poisson (1/sqrt(counts))")
DETECT = ("prompt spectrum", "FFT scatter index")
AXES = ("Wavelength (nm)", "Raman shift (cm-1)")
TIME_SHAPES = ("fitted (IRF)", "λ-FFT measured")


class BandTable(ttk.Frame):
    """Editable rows of starting bands: use, kind, centre (nm), FWHM (nm)."""

    HEADERS = ["#", "use", "kind", "λ centre (nm)", "FWHM (nm)"]

    def __init__(self, master):
        super().__init__(master)
        for c, h in enumerate(self.HEADERS):
            ttk.Label(self, text=h).grid(row=0, column=c, padx=2, pady=(0, 3), sticky="w")
        self.rows = []
        self.extra = []         # what a row carries besides the boxes (time, shape)

    def set_bands(self, bands):
        for r in self.rows:
            for w in r["widgets"]:
                w.destroy()
        self.rows, self.extra = [], []
        for b in bands[:MAX_BANDS]:
            self.add(b)

    def add(self, b=None):
        if len(self.rows) >= MAX_BANDS:
            return
        b = b or {"kind": "raman", "center_nm": float("nan"), "fwhm_nm": 5.0}
        i = len(self.rows)
        use = tk.BooleanVar(value=True)
        kind = tk.StringVar(value=b.get("kind", "raman"))
        cen = tk.StringVar(value="" if not np.isfinite(b["center_nm"]) else f'{b["center_nm"]:.2f}')
        fw = tk.StringVar(value=f'{b["fwhm_nm"]:.2f}')
        ws = [ttk.Label(self, text=str(i + 1)),
              ttk.Checkbutton(self, variable=use),
              ttk.Combobox(self, textvariable=kind, values=list(KINDS), width=10,
                           state="readonly"),
              ttk.Entry(self, textvariable=cen, width=10, font=FIXED_FONT),
              ttk.Entry(self, textvariable=fw, width=8, font=FIXED_FONT)]
        for c, w in enumerate(ws):
            w.grid(row=i + 1, column=c, padx=2, pady=1, sticky="w")
        self.rows.append({"use": use, "kind": kind, "cen": cen, "fw": fw, "widgets": ws})
        self.extra.append({k: v for k, v in b.items()
                           if k not in ("kind", "center_nm", "fwhm_nm")})

    def read(self):
        """The bands ticked "use", with numbers checked. -> list of dicts"""
        out = []
        for i, (r, ex) in enumerate(zip(self.rows, self.extra)):
            if not r["use"].get():
                continue
            c = read_number(r["cen"], f"The centre of band {i + 1}")
            fw = read_number(r["fw"], f"The FWHM of band {i + 1}")
            if fw <= 0:
                raise ValueError(f"The FWHM of band {i + 1} must be above 0 nm.")
            out.append(dict(ex, kind=r["kind"].get(), center_nm=c, fwhm_nm=fw))
        return out


class ScatterDialog(_FitDialog):
    """Fit and remove the solvent's Rayleigh / Raman scatter; the solvent DB."""

    def __init__(self, app):
        super().__init__(app, "Scatter removal - Rayleigh / Raman", "1500x960", (1100, 720))
        self._last = None
        self._stop = threading.Event()
        self._q = queue.Queue()
        self._running = False
        self._job = 0
        self._seen_t0 = self.model.t0
        self.db = SolventDB.open_or_empty()
        self._build()
        self.win.after(100, self._poll_queue)
        if self.db.load_error:
            self.var_status.set(f"Database not read: {self.db.load_error}")

    def _on_close(self):
        self._stop.set()
        super()._on_close()

    # -- layout ----------------------------------------------------------
    def _build(self):
        m = self.model
        outer = ttk.Frame(self.win, padding=8)
        outer.pack(fill="both", expand=True)
        column = ttk.Frame(outer)
        column.pack(side="left", fill="y")
        column.configure(width=px(self.win, 420))
        column.pack_propagate(False)

        # -- bands: where they come from, and the table
        g = group(column, "Bands", padding=6)
        g.pack(fill="x")
        r = ttk.Frame(g); r.pack(fill="x", pady=1)
        ttk.Label(r, text="Excitation (nm):").pack(side="left")
        self.var_exc = tk.StringVar(value=f"{m.irf_wl:g}" if m.irf_wl is not None else "")
        spin(r, self.var_exc, 1, lo=0, width=8).pack(side="left", padx=(4, 6))
        ttk.Label(r, text="(on this map's axis)", style="Val.TLabel",
                  foreground=INK_FAINT).pack(side="left")
        r = ttk.Frame(g); r.pack(fill="x", pady=1)
        button(r, "Detect in this map", self._detect).pack(side="left")
        ttk.Label(r, text="up to").pack(side="left", padx=(6, 2))
        self.var_ndet = tk.StringVar(value="4")
        ttk.Combobox(r, textvariable=self.var_ndet, values=[str(k) for k in range(1, MAX_BANDS + 1)],
                     width=3, state="readonly").pack(side="left")
        ttk.Label(r, text="bands").pack(side="left", padx=(2, 0))
        r = ttk.Frame(g); r.pack(fill="x", pady=1)
        ttk.Label(r, text="Detect from:").pack(side="left")
        self.var_detect = tk.StringVar(value=DETECT[0])
        ttk.Combobox(r, textvariable=self.var_detect, values=DETECT, width=18,
                     state="readonly").pack(side="left", padx=(4, 0))
        r = ttk.Frame(g); r.pack(fill="x", pady=1)
        ttk.Label(r, text="Database:").pack(side="left")
        self.var_entry = tk.StringVar(value="")
        self.cb_entry = ttk.Combobox(r, textvariable=self.var_entry, width=28, state="readonly")
        self.cb_entry.pack(side="left", padx=(4, 4))
        button(r, "Load", self._load_entry).pack(side="left")
        self.table = BandTable(g)
        self.table.pack(fill="x", pady=(4, 2))
        button(g, "Add band", lambda: self.table.add()).pack(anchor="w")

        # -- constraints
        g = group(column, "Constraints", padding=6)
        g.pack(fill="x", pady=(4, 0))

        def row(label, var, step, lo=0, unit=""):
            fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
            ttk.Label(fr, text=label, width=24).pack(side="left")
            spin(fr, var, step, lo=lo, width=8).pack(side="left", padx=(4, 4))
            ttk.Label(fr, text=unit).pack(side="left")
            return fr

        self.var_maxfw = tk.StringVar(value=f"{MAX_BAND_FWHM_NM:g}")
        row("Band FWHM below:", self.var_maxfw, 0.5, unit="nm")
        self.var_ctol = tk.StringVar(value="5")
        row("Centre may move by ±", self.var_ctol, 0.5, unit="nm")
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        self.var_fix_fw = tk.BooleanVar(value=False)
        ttk.Checkbutton(fr, text="Fix band FWHM", variable=self.var_fix_fw).pack(side="left")
        self.var_free_shape = tk.BooleanVar(value=False)
        ttk.Checkbutton(fr, text="Flat-top shape (not Gaussian)",
                        variable=self.var_free_shape).pack(side="left", padx=(10, 0))
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="Line shape:", width=24).pack(side="left")
        self.var_line = tk.StringVar(value=LINES[0])
        ttk.Combobox(fr, textvariable=self.var_line, values=LINES, width=22,
                     state="readonly").pack(side="left", padx=(4, 0))
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="Weighting:", width=24).pack(side="left")
        self.var_weight = tk.StringVar(value=WEIGHTS[0])
        ttk.Combobox(fr, textvariable=self.var_weight, values=WEIGHTS, width=22,
                     state="readonly").pack(side="left", padx=(4, 0))
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="Time profile:", width=24).pack(side="left")
        self.var_prof = tk.StringVar(value=PROFILES[0] if m.irf is not None else PROFILES[1])
        ttk.Combobox(fr, textvariable=self.var_prof, values=PROFILES, width=14,
                     state="readonly").pack(side="left", padx=(4, 0))
        t0d, fwd = self._irf_defaults()
        self.var_irf_t = tk.StringVar(value=fmt_ps(t0d))
        row("IRF peak:", self.var_irf_t, 1, lo=None, unit="ps")
        self.var_irf_fw = tk.StringVar(value=f"{fwd:.4g}")
        row("IRF FWHM:", self.var_irf_fw, 1, unit="ps")
        self.var_wtol = tk.StringVar(value=f"{100 * WIDTH_TOL:g}")
        row("Time width = IRF FWHM ±", self.var_wtol, 1, unit="%")
        self.var_tshift = tk.StringVar(value=f"{0.5 * fwd:.0f}")
        row("Time position = IRF peak ±", self.var_tshift, 1, unit="ps")

        # -- the sample's own emission under the bands
        g = group(column, "Emission under the bands", padding=6)
        g.pack(fill="x", pady=(4, 0))
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="τ start (ps):").pack(side="left")
        self.var_taus = tk.StringVar(value="1000, 5000")
        ttk.Entry(fr, textvariable=self.var_taus, width=16, font=FIXED_FONT).pack(side="left", padx=4)
        self.var_inf = tk.BooleanVar(value=False)
        ttk.Checkbutton(fr, text="τ = ∞", variable=self.var_inf).pack(side="left")
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="Shortest τ (ps):").pack(side="left")
        self.var_taumin = tk.StringVar(value=f"{fwd:.4g}")
        spin(fr, self.var_taumin, 10, lo=0, width=8).pack(side="left", padx=4)
        ttk.Label(fr, text="(empty τ list: no emission)", style="Val.TLabel",
                  foreground=INK_FAINT).pack(side="left")

        g = group(column, "Fit range (ps)", padding=6)
        g.pack(fill="x", pady=(4, 0))
        fr = ttk.Frame(g); fr.pack(fill="x")
        self._range_entries(fr)
        self.var_tmin.set(fmt_ps(max(m.times[0], t0d - 3000.0)))
        self.var_tmax.set(fmt_ps(min(m.times[-1], t0d + 10000.0)))

        fr = ttk.Frame(column); fr.pack(fill="x", pady=(6, 2))
        self._run_buttons(fr)

        # -- remove / database
        g = group(column, "Remove from the map", padding=6)
        g.pack(fill="x", pady=(4, 0))
        fr = ttk.Frame(g); fr.pack(fill="x")
        self.btn_apply = button(fr, "Apply removal", self._apply, role="Analysis", state="disabled")
        self.btn_apply.pack(side="left")
        button(fr, "Clear", self._clear_removal).pack(side="left", padx=(6, 0))
        fr = ttk.Frame(g); fr.pack(fill="x", pady=(4, 0))
        ttk.Label(fr, text="Time shape:").pack(side="left")
        self.var_tshape = tk.StringVar(value=TIME_SHAPES[0])
        cb = ttk.Combobox(fr, textvariable=self.var_tshape, values=TIME_SHAPES, width=15,
                          state="readonly")
        cb.pack(side="left", padx=(4, 8))
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_tshape())
        ttk.Label(fr, text="λ-FFT k ≥").pack(side="left")
        self.var_klo = tk.StringVar(value=f"{K_CUT:g}")
        spin(fr, self.var_klo, 0.01, lo=0, width=6).pack(side="left", padx=4)
        ttk.Label(fr, text="/nm").pack(side="left")
        self.var_applied = tk.StringVar(value="")
        ttk.Label(g, textvariable=self.var_applied, style="Val.TLabel", foreground=PIN,
                  wraplength=px(self.win, 380), justify="left").pack(anchor="w", pady=(2, 0))

        g = group(column, "Solvent database", padding=6)
        g.pack(fill="x", pady=(4, 0))
        fr = ttk.Frame(g); fr.pack(fill="x")
        ttk.Label(fr, text="Solvent:").pack(side="left")
        self.var_solvent = tk.StringVar(value="")
        ttk.Entry(fr, textvariable=self.var_solvent, width=14).pack(side="left", padx=4)
        self.btn_save = button(fr, "Save fit", self._save_entry, state="disabled")
        self.btn_save.pack(side="left")
        button(fr, "Delete entry", self._delete_entry).pack(side="left", padx=(6, 0))
        ttk.Label(g, text=f"file: {self.db.path}", style="Val.TLabel", foreground=INK_FAINT,
                  wraplength=px(self.win, 380), justify="left").pack(anchor="w", pady=(2, 0))
        self._refresh_entries()

        self._report_box(column, height=10, width=48,
                         hint="1. Detect the bands (pure solvent) or load a solvent\n"
                              "   from the database (sample).\n"
                              "2. Run fit.  3. Apply removal, or save the fit\n"
                              "   of a pure solvent to the database.")

        right = group(outer, "Results", padding=6)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        fr = ttk.Frame(right); fr.pack(fill="x")
        ttk.Label(fr, text="Spectrum axis:").pack(side="left")
        self.var_axis = tk.StringVar(value=AXES[0])
        cb = ttk.Combobox(fr, textvariable=self.var_axis, values=AXES, width=18, state="readonly")
        cb.pack(side="left", padx=(4, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._redraw_spec())
        self.fig = Figure(figsize=(11, 8), dpi=100, facecolor=PANEL)
        gs = GridSpec(2, 3, figure=self.fig, left=0.07, right=0.97, top=0.95, bottom=0.07,
                      hspace=0.35, wspace=0.28)
        self.ax_data = self.fig.add_subplot(gs[0, 0])
        self.ax_scat = self.fig.add_subplot(gs[0, 1])
        self.ax_clean = self.fig.add_subplot(gs[0, 2])
        self.ax_spec = self.fig.add_subplot(gs[1, 0:2])
        self.ax_kin = self.fig.add_subplot(gs[1, 2])
        self._axes = [self.ax_data, self.ax_scat, self.ax_clean, self.ax_spec, self.ax_kin]
        for ax in self._axes:
            _style_analysis_ax(ax)
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.toolbar = attach_toolbar(self.canvas, right, before=self.canvas.get_tk_widget())
        self.toolbar.push_current()
        self._draw_when_sized(self.canvas)
        self._show_applied()

    # -- helpers ---------------------------------------------------------
    def _data(self):
        """The map as the fit sees it: E with any scatter already removed put back."""
        m = self.model
        return m.E if m.S_scatter is None else m.E + m.S_scatter

    def _excitation(self, need=False):
        text = self.var_exc.get().strip()
        if not text:
            if need:
                raise ValueError("Enter the excitation wavelength.")
            return None
        v = read_number(self.var_exc, "The excitation wavelength")
        if v <= 0:
            raise ValueError("The excitation wavelength must be above 0 nm.")
        return v

    def _irf(self):
        """(peak in record ps, FWHM ps) from the boxes."""
        t = read_number(self.var_irf_t, "The IRF peak")
        fw = read_number(self.var_irf_fw, "The IRF FWHM")
        if fw <= 0:
            raise ValueError("The IRF FWHM must be above 0 ps.")
        return t + self.model.t0, fw

    def _fit_window(self):
        m = self.model
        lo = read_number(self.var_tmin, "The start of the fit range")
        hi = read_number(self.var_tmax, "The end of the fit range")
        lo, hi = min(lo, hi), max(lo, hi)
        sel = np.nonzero(in_range(m.times, lo, hi))[0]
        if sel.size < 8:
            raise ValueError("The fit range holds fewer than 8 time points: widen it.")
        return sel[0], sel[-1] + 1

    def _refresh_entries(self):
        labels = self.db.labels()
        self.cb_entry.configure(values=labels)
        if labels and self.var_entry.get() not in labels:
            self.var_entry.set(labels[0])
        elif not labels:
            self.var_entry.set("")

    def _show_applied(self):
        m = self.model
        if not m.scatter:
            self.var_applied.set("No scatter removal on the map.")
            return
        bands = ", ".join(f'{b["center_nm"]:.1f}' for b in m.scatter_bands_shown())
        how = " (λ-FFT time shape)" if any(b.get("time_w") for b in m.scatter) else ""
        self.var_applied.set(("Removed" if m.scatter_active else "Stored (off)")
                             + f" from the map: bands at {bands} nm{how}.")

    def model_changed(self):
        self._follow_t0_scatter()
        self._show_applied()

    def _follow_t0_scatter(self):
        t0 = self.model.t0
        shift = getattr(self, "_seen_t0", t0) - t0
        self._seen_t0 = t0
        if shift:
            for var in (self.var_irf_t, self.var_tmin, self.var_tmax):
                try:
                    var.set(fmt_ps(float(var.get()) + shift))
                except ValueError:
                    pass

    # -- bands -----------------------------------------------------------
    def _detect(self):
        m = self.model
        try:
            exc = self._excitation()
            peak, fw = self._irf()
            i0, i1 = self._fit_window()
            maxfw = read_number(self.var_maxfw, "The largest band FWHM")
        except ValueError as exc_:
            messagebox.showwarning("Invalid input", str(exc_), parent=self.win)
            return
        edges = m.t_edges_record()[i0:i1 + 1]
        D = self._data()[:, i0:i1]
        how = ""
        if self.var_detect.get() == DETECT[1]:
            profile = irf_profile_of(m) if self.var_prof.get() == PROFILES[0] else None
            try:
                bands, idx = detect_bands_fft(D, m.wls, edges, peak, fw, profile,
                                              n_max=int(self.var_ndet.get()), excitation_nm=exc,
                                              max_fwhm_nm=maxfw)
            except FitInputError as exc_:
                messagebox.showwarning("FFT scatter index", str(exc_), parent=self.win)
                return
            how = f" from the FFT scatter index ({idx['f_lo_ghz']:.2g}-{idx['f_hi_ghz']:.2g} GHz)"
        else:
            bands = detect_bands(D, m.wls, edges, peak, fw, n_max=int(self.var_ndet.get()),
                                 excitation_nm=exc, max_fwhm_nm=maxfw)
        if not bands:
            messagebox.showinfo("No bands", "No narrow band that lasts only as long as the "
                                "pulse was found in the fit range.", parent=self.win)
            return
        self.table.set_bands(bands)
        self.var_ctol.set("5")
        self.var_fix_fw.set(False)
        self.var_line.set(LINES[0])
        self.var_status.set(f"{len(bands)} band(s) detected{how} - check them, then Run fit.")

    def _load_entry(self):
        labels = self.db.labels()
        if self.var_entry.get() not in labels:
            return
        entry = self.db.entries[labels.index(self.var_entry.get())]
        try:
            peak, fw = self._irf()
            exc = self._excitation()
            wtol = read_number(self.var_wtol, "The width tolerance") / 100.0
        except ValueError as exc_:
            messagebox.showwarning("Invalid input", str(exc_), parent=self.win)
            return
        has_lines = any(b.get("line_y") for b in entry["bands"])
        self.var_line.set(LINES[1] if has_lines else LINES[0])
        bands = bands_from_entry(entry, peak, fw, exc, wtol, wl_offset=self.model.wl_offset)
        self.table.set_bands(bands)
        # a stored solvent: its lines are known, but a repeat measurement can
        # put them a little elsewhere - the fit moves each centre within this
        self.var_ctol.set(f"{DB_CENTER_TOL_NM:g}")
        self.var_fix_fw.set(True)
        self.var_free_shape.set(any(b.get("shape", 2.0) != 2.0 for b in bands))
        if entry.get("time_shape") == "gaussian" or self.model.irf is None:
            self.var_prof.set(PROFILES[1])
        else:
            self.var_prof.set(PROFILES[0])
        if exc is None:
            self.var_exc.set(f'{entry["excitation_nm"] + self.model.wl_offset - entry.get("wl_offset", 0.0):g}')
        self.var_solvent.set(entry["solvent"])
        self.var_status.set(f"Loaded {SolventDB.label(entry)} - Run fit to scale it to this map.")

    # -- run (threaded) --------------------------------------------------
    def reset(self):
        self._job += 1
        self._stop.set()
        self._last = None
        self.btn_apply.configure(state="disabled")
        self.btn_save.configure(state="disabled")
        self.var_status.set("Reset.")
        self.txt.delete("1.0", "end")
        for ax in self._axes:
            ax.clear(); _style_analysis_ax(ax)
        self.toolbar.forget_history()
        self.canvas.draw_idle()

    def run_fit(self):
        if self._running:
            return
        m = self.model
        try:
            bands = self.table.read()
            if not bands:
                raise ValueError("Tick at least one band (Detect, or Load from the database).")
            exc = self._excitation()
            peak, fw = self._irf()
            i0, i1 = self._fit_window()
            maxfw = read_number(self.var_maxfw, "The largest band FWHM")
            ctol = read_number(self.var_ctol, "How far a centre may move")
            wtol = read_number(self.var_wtol, "The width tolerance") / 100.0
            tshift = read_number(self.var_tshift, "How far the time position may move")
            taumin = read_number(self.var_taumin, "The shortest τ")
            k_lo = read_number(self.var_klo, "The λ-FFT cut-off")
            text = self.var_taus.get().replace(";", ",").strip()
            taus = [float(x) for x in text.split(",") if x.strip()] if text else []
            if any(not (t > 0) for t in taus):
                raise ValueError("Every τ must be a number above 0 ps.")
            if not 0 <= wtol < 1:
                raise ValueError("The width tolerance must be between 0 and 100 %.")
        except ValueError as exc_:
            messagebox.showwarning("Invalid input", str(exc_), parent=self.win)
            return
        profile = None
        if self.var_prof.get() == PROFILES[0]:
            profile = irf_profile_of(m)
            if profile is None:
                messagebox.showwarning("No IRF curve", "The measured-IRF time profile needs the "
                                       "IRF curve (First curve is IRF). Use Gaussian.",
                                       parent=self.win)
                return
        if self.var_line.get() == LINES[0]:
            for b in bands:
                b.pop("line_dx", None); b.pop("line_y", None)
        elif not any(b.get("line_y") for b in bands):
            messagebox.showwarning("No measured line shape", "These bands have no measured line "
                                   "shape: load a solvent from the database (saved with this "
                                   "version), or choose Gaussian.", parent=self.win)
            return
        for b in bands:
            b.setdefault("t_ps", peak)
            b.setdefault("width_ps", fw)
            b["kind"] = b.get("kind") or band_kind(b["center_nm"], exc)
        D = self._data()[:, i0:i1].copy()
        edges = m.t_edges_record()[i0:i1 + 1].copy()
        params = dict(taus=taus, has_inf=self.var_inf.get(), fix_fwhm=self.var_fix_fw.get(),
                      fix_shape=not self.var_free_shape.get(), center_tol_nm=ctol,
                      max_fwhm_nm=maxfw, width_tol=wtol, t_shift_ps=tshift,
                      excitation_nm=exc, tau_min_ps=taumin, profile=profile,
                      weighting="poisson" if self.var_weight.get() == WEIGHTS[1] else None)
        params["_k_lo"] = k_lo
        record = {"_rev": m.rev, "_t0": m.t0, "_wls": m.wls.copy(), "_wl_offset": m.wl_offset,
                  "_times": m.times[i0:i1].copy(), "_D": D,
                  "_shape": "irf" if profile is not None else "gaussian",
                  "_source": m.phu.get("path", "")}
        self._stop.clear()
        threading.Thread(target=self._worker,
                         args=(D, m.wls.copy(), edges, peak, fw, bands, params, record, self._job),
                         daemon=True).start()
        self._started()

    def _worker(self, D, wls, edges, peak, fw, bands, params, record, job):
        try:
            params = dict(params)
            k_lo = params.pop("_k_lo")
            res = fit_scatter(D, wls, edges, peak, fw, bands, stop=self._stop, **params)
            res.update(record)
            try:            # drawn and reported with the fit; a fit without it is still a fit
                idx = scatter_index(D, edges, peak, fw, params["profile"],
                                    tau_min_ps=params["tau_min_ps"], stop=self._stop)
                tc = 0.5 * (edges[:-1] + edges[1:])
                pr = np.abs(tc - peak) <= 1.5 * fw
                idx["_pulse_share"] = float(band_time(edges, idx["t_ps"], idx["width_ps"],
                                                      params["profile"])[pr].sum())
                res["_index"] = idx
            except FitInputError as exc_:
                res["_index"] = None
                res["_index_note"] = str(exc_)
            res["_lfft"] = self._lfft(D, wls, edges, res, params["profile"], k_lo, record)
            self._q.put(("done", (res, job)))
        except ScatterStopped:
            self._q.put(("stopped", job))
        except Exception as exc:               # noqa: BLE001 - surfaced to UI
            self._q.put(("error", exc))

    def _lfft(self, D, wls, edges, res, profile, k_lo, record):
        """The bands' time shapes along the wavelength axis, and the fit done
        again with them (scatter_lfft): {"shapes", "res"} or {"note"}."""
        try:
            shapes = band_time_shapes(D, wls, edges, res["bands"], res["irf_fwhm_ps"], profile,
                                      k_lo=k_lo)
        except FitInputError as exc_:
            return {"shapes": None, "res": None, "note": str(exc_)}
        try:
            again = refit_with_shapes(D, wls, edges, res, shapes, profile, stop=self._stop)
            again.update(record)
            again["_index"] = res.get("_index")
            again["_lfft"] = None
            return {"shapes": shapes, "res": again, "note": ""}
        except FitInputError as exc_:
            return {"shapes": shapes, "res": None, "note": str(exc_)}

    def _shown(self):
        """The result the plots show and Apply takes: the fit, or the fit
        with the λ-FFT time shapes when those are chosen and were had."""
        res = self._last
        if res is None or self.var_tshape.get() != TIME_SHAPES[1]:
            return res
        return (res.get("_lfft") or {}).get("res") or res

    def _on_tshape(self):
        res = self._last
        if res is None:
            return
        if self.var_tshape.get() == TIME_SHAPES[1] and self._shown() is res:
            self.var_status.set("No λ-FFT time shape for this fit - see the report.")
        self._draw(self._shown())

    def _handle(self, kind, payload):
        if kind == "done":
            res, job = payload
            if job != self._job:
                self._finish_run("Fit dropped - reset while it ran.")
                return
            self._last = res
            self._report(res)
            self._finish_run(f"Fit done - RMS = {res['rms']:.4g}"
                             + (f"  ({len(res['warnings'])} warning(s), see the report)"
                                if res["warnings"] else ""))
            self.btn_apply.configure(state="normal")
            self.btn_save.configure(state="normal")
            self._draw(self._shown())
        elif kind == "stopped":
            self._finish_run("Stopped by user.")
        elif kind == "error":
            self._finish_run("Fit failed.")
            messagebox.showerror("Fit error", self._worker_failed(payload), parent=self.win)

    def _report(self, res):
        lines = [f"IRF peak {res['irf_peak_ps'] - res['_t0']:.1f} ps, FWHM {res['irf_fwhm_ps']:.1f} ps;"
                 f" time profile: {res['time_shape']}",
                 f"{'#':>2} {'kind':8} {'λ (nm)':>8} {'FWHM':>6} {'shape':>5} {'Δt (ps)':>8}"
                 f" {'w/IRF':>6} {'amp':>10} {'shift cm-1':>10}"]
        for i, b in enumerate(res["bands"]):
            shift = b.get("shift_cm1")
            lines.append(f"{i + 1:>2} {b['kind']:8} {b['center_nm']:8.2f} {b['fwhm_nm']:6.2f}"
                         f" {b['shape']:5.2f} {b['t_offset_ps']:8.1f} {b['width_ratio']:6.3f}"
                         f" {b['amp']:10.4g} {'' if shift is None else f'{shift:10.0f}'}")
        if res["taus"] or res["has_inf"]:
            lines.append("emission τ (ps): " + ", ".join(f"{t:.4g}" for t in res["taus"])
                         + (" + ∞" if res["has_inf"] else ""))
        lines.append(f"RMS residual: {res['rms']:.4g} counts"
                     + (f"; weighted chi2 per cell {res['chi2']:.3g}" if res.get("chi2") is not None else ""))
        lines.append("removal (band ±max(8 nm, 1.5 FWHM), IRF peak ±3 FWHM):")
        lines.append(f"{'#':>2} {'removed':>8} {'noise allows':>12} {'dip below 0':>11}")
        for i, q in enumerate(res["quality"]):
            if q is None:
                lines.append(f"{i + 1:>2} {'-':>8}")
            else:
                lines.append(f"{i + 1:>2} {100 * q['removed']:7.1f}% {100 * (1 - q['noise_floor']):11.0f}%"
                             f" {100 * q['undershoot']:10.1f}%")
        lines.append(f"line shape: {'measured' if any(b.get('line_y') for b in res['bands']) else 'Gaussian'}"
                     f"; weighting: {res['weighting']}")
        lines += self._classification(res)
        lines += self._lfft_report(res)
        for w in res["warnings"]:
            lines.append("! " + w)
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", "\n".join(lines))

    def _lfft_report(self, res):
        """The bands' time shapes seen along the wavelength axis, against
        the fitted (IRF) profile, and the removal done with them."""
        got = res.get("_lfft") or {}
        sh = got.get("shapes")
        if sh is None:
            return ["λ-FFT time shapes: " + got.get("note", "not worked out")]
        lines = [f"λ-FFT time shapes (k {sh['k_lo']:.3g}-{sh['k_hi']:.3g} /nm, {sh['n_k']} points)"
                 " against the fitted profile:",
                 f"{'#':>2} {'kind':8} {'S/N':>6} {'corr':>6} {'w/IRF':>6} {'peak ps':>8} {'late':>6}"]
        for i, (b, s) in enumerate(zip(res["bands"], sh["bands"])):
            if s["w"] is None or s["snr"] < 10:
                lines.append(f"{i + 1:>2} {b['kind']:8} {s['snr']:6.0f}   too weak above k_c")
                continue
            lines.append(f"{i + 1:>2} {b['kind']:8} {s['snr']:6.0f} {s['corr']:6.3f}"
                         f" {s['width_ratio']:6.2f} {s['peak_ps']:8.0f} {100 * s['late']:5.1f}%")
        for i, (b, s) in enumerate(zip(res["bands"], sh["bands"])):
            if s["w"] is not None and s["snr"] >= MIN_SNR and (s["late"] > 0.05 or s["corr"] < 0.95):
                lines.append(f"! band {i + 1}: its time shape is not the pulse's"
                             f" (corr {s['corr']:.3f}, {100 * s['late']:.0f} % more late counts):"
                             " emission under the line, or no scatter")
        again = got.get("res")
        if again is None:
            lines.append("λ-FFT removal: " + got.get("note", ""))
            return lines
        lines.append(f"removal with the λ-FFT time shape (S/N ≥ {MIN_SNR:g}), against the fitted:")
        for i, (q0, q1, u) in enumerate(zip(res["quality"], again["quality"], again["lfft_used"])):
            if q0 is None or q1 is None:
                continue
            lines.append(f"{i + 1:>2} {100 * q1['removed']:7.1f}%  (fitted {100 * q0['removed']:.1f}%)"
                         + ("" if u else "  fitted profile kept"))
        return lines

    def _draw(self, res):
        D, S, F = res["_D"], res["S"], res["F"]
        wls, t = res["_wls"], res["_times"]
        C = D - S
        finite = np.isfinite(D)
        vmax = float(np.nanmax(np.abs(D[finite]))) if finite.any() else 1.0
        ext = [wls[0], wls[-1], t[0], t[-1]]
        from matplotlib.colors import SymLogNorm
        norm = SymLogNorm(linthresh=max(vmax * 1e-3, 1.0), vmin=-vmax, vmax=vmax)
        for ax, Z, title in ((self.ax_data, D, "data"), (self.ax_scat, S, "fitted scatter"),
                             (self.ax_clean, C, "data - scatter")):
            ax.clear(); _style_analysis_ax(ax)
            ax.imshow(Z.T, aspect="auto", origin="lower", extent=ext, cmap="RdBu_r",
                      norm=norm, interpolation="nearest")
            ax.set_title(title, fontsize=9)
            ax.set_xlabel("Wavelength (nm)", fontsize=8)
        self.ax_data.set_ylabel("Time (ps)", fontsize=8)
        self._draw_spec(res, vmax)
        # the decay at the strongest band
        ax = self.ax_kin
        ax.clear(); _style_analysis_ax(ax)
        if res["bands"]:
            b = max(res["bands"], key=lambda b: b["amp"])
            i = int(np.argmin(np.abs(wls - b["center_nm"])))
            ax.plot(t, D[i], color=INK_FAINT, lw=1, label="data")
            ax.plot(t, S[i], color=PIN, lw=1, label="scatter")
            ax.plot(t, F[i], color=INK_DIM, lw=1, ls="--", label="emission fit")
            ax.plot(t, C[i], color=ACCENT, lw=1, label="data - scatter")
            sh = ((self._last or {}).get("_lfft") or {}).get("shapes")
            k = res["bands"].index(b)
            if sh is not None and sh["bands"][k]["w"] is not None:
                # the band's counts seen along the wavelength axis, at the
                # same wavelength
                line = band_line(wls[i:i + 1], b)[0]
                ax.plot(t, sh["bands"][k]["counts"] * line, color=INK, lw=0.9, ls=":",
                        label="λ-FFT scatter")
            ax.set_yscale("symlog", linthresh=max(1.0, float(np.nanmax(np.abs(D[i]))) * 1e-3))
            ax.set_title(f"decay at {wls[i]:.1f} nm", fontsize=9)
            ink_legend(ax.legend(fontsize=7, facecolor=BG, edgecolor=LINE), INK)
        ax.set_xlabel("Time (ps)", fontsize=8)
        self.toolbar.forget_history()
        self.canvas.draw_idle()

    # -- labels ------------------------------------------------------------
    def _shift_ref(self, res):
        """Where Raman shifts count from: the strongest fitted Rayleigh band,
        else the excitation."""
        ray = [b for b in res["bands"] if b.get("kind") == "rayleigh" and b["amp"] > 0]
        if ray:
            return max(ray, key=lambda b: b["amp"])["center_nm"]
        return res.get("excitation_nm")

    def _classification(self, res):
        """Report lines: each band's kind, Raman shift, the solvent's listed
        lines it covers, and what the database's other excitations say."""
        ref = self._shift_ref(res)
        out = []
        idx = res.get("_index")
        if idx is not None:
            out.append(f"FFT scatter index: {idx['f_lo_ghz']:.2g}-{idx['f_hi_ghz']:.2g} GHz"
                       f" ({idx['n_freq']} frequencies), pulse Δt {idx['t_ps'] - res['irf_peak_ps']:+.0f} ps,"
                       f" width x{idx['width_ps'] / res['irf_fwhm_ps']:.2f}")
        elif res.get("_index_note"):
            out.append("FFT scatter index: none - " + res["_index_note"])
        if not ref:
            out.append("labels: enter the excitation to name the bands by their shift.")
            return out
        solvent = self.var_solvent.get().strip()
        offset = res.get("_wl_offset", 0.0)
        entry = {"excitation_nm": ref, "shift_ref_nm": ref, "wl_offset": offset,
                 "bands": [dict(b) for b in res["bands"] if b["amp"] > 0]}
        others = [e for e in self.db.entries
                  if solvent and e["solvent"].strip().lower() == solvent.lower()]
        checks = dict(zip((id(b) for b in entry["bands"]), excitation_check(entry, others)))
        out.append(f"labels (shift from {ref:.1f} nm"
                   + (f"; checked against {len(others)} database entr{'y' if len(others) == 1 else 'ies'}"
                      f" of {solvent}" if others else "") + "):")
        for i, b in enumerate(entry["bands"]):
            shift = raman_shift_cm1(ref, b["center_nm"])
            text = f"{i + 1:>2} {b['center_nm']:7.1f} nm  {b.get('kind', ''):10} {shift:7.0f} cm-1"
            if b.get("kind") == "raman" and solvent:
                tol = 0.5 * band_width_cm1(b["center_nm"], b["fwhm_nm"]) + 50.0
                hits = known_raman_lines(solvent, shift, tol)
                if hits:
                    text += "  covers " + ", ".join(f"{s:g} ({n})" for s, n in hits)
            c = checks.get(id(b))
            if c is not None:
                if c["kind"] is None:
                    text += f"  excitations disagree ({c['votes']['raman']} Raman / " \
                            f"{c['votes']['instrument']} instrument of {c['of']})"
                else:
                    word = "same shift" if c["kind"] == "raman" else "same distance from the laser"
                    text += f"  {word} at {c['of']} other excitation(s) -> {c['kind']}"
                    if c["kind"] != b.get("kind"):
                        text += "  (! labelled otherwise)"
            out.append(text)
        return out

    def _redraw_spec(self):
        res = self._shown()
        if res is None:
            return
        D = res["_D"]
        finite = np.isfinite(D)
        vmax = float(np.nanmax(np.abs(D[finite]))) if finite.any() else 1.0
        self._draw_spec(res, vmax)
        self.canvas.draw_idle()

    def _draw_spec(self, res, vmax):
        """The spectrum over the pulse, on wavelength or Raman shift, with
        the FFT scatter index and each band's label."""
        D, S = res["_D"], res["S"]
        C = D - S
        wls, t = res["_wls"], res["_times"]
        peak = res["irf_peak_ps"] - res["_t0"]
        fw = res["irf_fwhm_ps"]
        pr = np.abs(t - peak) <= 1.5 * fw
        if not pr.any():
            pr[np.argmin(np.abs(t - peak))] = True
        ref = self._shift_ref(res)
        shift_axis = self.var_axis.get() == AXES[1] and bool(ref)
        x = raman_shift_cm1(ref, wls) if shift_axis else wls
        ax = self.ax_spec
        ax.clear(); _style_analysis_ax(ax)
        ax.plot(x, np.nansum(D[:, pr], 1), color=INK_FAINT, lw=1.2, label="data")
        ax.plot(x, np.nansum(S[:, pr], 1), color=PIN, lw=1.2, label="scatter")
        ax.plot(x, np.nansum(C[:, pr], 1), color=ACCENT, lw=1.2, label="data - scatter")
        idx = res.get("_index")
        if idx is not None:
            # the index is counts over all time: drawn as the part of them
            # that falls in the same window over the pulse
            ax.plot(x, idx["amp"] * idx["_pulse_share"], color=INK_DIM, lw=1.0, ls="--",
                    label=f"FFT scatter index ({idx['f_lo_ghz']:.2g}-{idx['f_hi_ghz']:.2g} GHz)")
        ax.axhline(0, color=LINE, lw=0.8)
        ax.set_yscale("symlog", linthresh=max(1.0, vmax * 1e-3))
        top = ax.get_ylim()[1]
        names = {"rayleigh": "Rayleigh", "raman": "Raman", "instrument": "instrument"}
        for b in res["bands"]:
            if b["amp"] <= 0:
                continue
            xb = raman_shift_cm1(ref, b["center_nm"]) if shift_axis else b["center_nm"]
            ax.axvline(xb, color=LINE, lw=0.8, ls=":")
            label = names.get(b.get("kind"), b.get("kind", ""))
            if ref and b.get("kind") != "rayleigh":
                label += f"\n{raman_shift_cm1(ref, b['center_nm']):.0f} cm-1"
            ax.text(xb, top, label, fontsize=7.5, color=INK_DIM, ha="center", va="top")
        ax.set_title(f"spectrum over the pulse (IRF peak ± {1.5 * fw:.0f} ps)", fontsize=9)
        ax.set_xlabel(f"Raman shift from {ref:.1f} nm (cm-1)" if shift_axis else "Wavelength (nm)",
                      fontsize=8)
        ink_legend(ax.legend(fontsize=8, facecolor=BG, edgecolor=LINE, loc="lower left"), INK)

    # -- remove / database ------------------------------------------------
    def _apply(self):
        res, m = self._shown(), self.model
        if res is None:
            return
        # the bands are kept in nm and ps of the record, not in bins: a later
        # BIN, crop, offset or background change rebuilds them on the new grid
        m.set_scatter([{k: v for k, v in b.items() if not k.startswith("measured_")}
                       for b in res["bands"] if b["amp"] > 0], res["_shape"])
        m.scatter_sub = bool(m.scatter)
        m.subtract_background()
        res["_rev"] = m.rev                  # the removal is of this result: not stale
        self._last["_rev"] = m.rev
        self.app.redraw(full=True)
        self.app._tell_dialogs()
        self._show_applied()
        self.var_status.set("Scatter removed from the map (switch it off under Solvent).")

    def _clear_removal(self):
        m = self.model
        if not m.scatter:
            return
        m.set_scatter(None)
        m.subtract_background()
        self.app.redraw(full=True)
        self.app._tell_dialogs()
        self._show_applied()

    def _save_entry(self):
        res = self._last
        if res is None:
            return
        try:
            exc = self._excitation(need=True)
            entry = entry_from_fit(res, self.var_solvent.get(), exc, source=res["_source"],
                                   wl_offset=res["_wl_offset"])
        except ValueError as exc_:
            messagebox.showwarning("Cannot save", str(exc_), parent=self.win)
            return
        try:
            replaced = self.db.add(entry)
        except OSError as exc_:
            messagebox.showerror("Cannot save", f"The database could not be written:\n{exc_}",
                                 parent=self.win)
            return
        self._refresh_entries()
        self.var_entry.set(SolventDB.label(entry))
        self.var_status.set(("Replaced " if replaced else "Saved ") + SolventDB.label(entry))

    def _delete_entry(self):
        labels = self.db.labels()
        if self.var_entry.get() not in labels:
            return
        name = self.var_entry.get()
        if not messagebox.askyesno("Delete entry", f"Delete {name} from the database?",
                                   parent=self.win):
            return
        try:
            self.db.remove(labels.index(name))
        except OSError as exc_:
            messagebox.showerror("Cannot delete", str(exc_), parent=self.win)
            return
        self._refresh_entries()
        self.var_status.set(f"Deleted {name}.")
