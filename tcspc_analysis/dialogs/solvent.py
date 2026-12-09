"""The Subtract solvent window: move and scale the solvent while watching
the result, in the TRES map and in its FFT.

    solvent'(lambda, t) = scale * solvent(lambda - d_nm, t - d_ps)
    result              = sample - solvent'

Top row: the sample, the moved and scaled solvent and the result, as TRES
maps (counts after the background, one colour scale for the three). Middle
row: the same three Fourier-transformed - along the time axis (wavelength
across, frequency up, as the FFT view of the main window) or along the
wavelength axis (k across, delay up). The result's FFT is the sample's FFT
minus the solvent's (complex), which is the FFT of the time-domain result:
the transform is linear (solvent_fft). "Amplitude difference" shows
|F(sample)| - |F(solvent')| instead, for looking only. Bottom row: the
decay at the cursor's wavelength, the spectrum at its delay and the FFT
section at its frequency (k), each for the three. A click on a map moves
the cursor.

The three numbers redraw everything as they are turned; Apply hands them
to the main window (and switches the subtraction on), Close leaves it as
it was.
"""
import numpy as np

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.colors import LogNorm, Normalize
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec

import matplotlib
import tkinter as tk
from tkinter import messagebox, ttk

from ..solvent_fft import (fit_move_scale, moved_solvent, residual_in_solvent,
                           time_spectrum, wavelength_spectrum)
from ..theme import ACCENT, FIXED_FONT, INK, INK_DIM, INK_FAINT, PANEL, PIN, px, style_plot_ax
from ..ui import attach_toolbar, button, group, spin
from .common import _AnalysisDialog

# the sliders' ranges; the boxes take any number
RANGES = {"dwl": (-10.0, 10.0), "dt": (-300.0, 300.0), "scale": (0.0, 2.0)}
STEPS = {"dwl": 0.1, "dt": 1.0, "scale": 0.01}
FFT_AXES = ("time", "wavelength")
FFT_MODES = ("Complex difference", "Amplitude difference")
COLORS = {"sample": INK, "solvent": PIN, "result": ACCENT}
DEBOUNCE_MS = 60
# what the maps draw: at most this many rows (time bins / frequencies, in
# blocks averaged together) - a 100 ns record at 16 ps is 6000 rows for a
# map 300 pixels high, and drawing them all took most of a second per turn
MAX_ROWS = 500
F_MAX_GHZ = 20.0          # the time-axis FFT maps go up to here (the sections: all)


def _blocks(Z, top):
    """The first ``top`` rows of ``Z`` in blocks of rows averaged together,
    at most MAX_ROWS of them. -> (Z', rows used): the extent of the map ends
    after ``rows used`` of the original rows."""
    top = max(1, min(int(top), Z.shape[0]))
    b = max(1, int(np.ceil(top / MAX_ROWS)))
    n = top // b
    if b == 1:
        return Z[:top], top
    with np.errstate(all="ignore"):
        return Z[:n * b].reshape(n, b, *Z.shape[1:]).mean(axis=1), n * b


class SolventDialog(_AnalysisDialog):
    """Move (wavelength, time) and scale the solvent before it is subtracted."""

    def __init__(self, app):
        super().__init__(app, "Subtract solvent", "1560x980", (1100, 720))
        self._solvent = None            # the record the numbers belong to
        self._vals = {}
        self._cursor = None             # (wi, ti) on the TRES maps
        self._fcur = None               # index on the FFT axis (frequency or k)
        self._pending = None            # a debounced redraw
        self._busy = False              # a slider set from code
        self._ims = {}
        self._build()
        self._take_model()
        self._draw_all()
        self._draw_when_sized(self.canvas)

    # -- layout ------------------------------------------------------------
    def _build(self):
        outer = ttk.Frame(self.win, padding=8)
        outer.pack(fill="both", expand=True)
        column = ttk.Frame(outer)
        column.pack(side="left", fill="y")
        column.configure(width=px(self.win, 340))
        column.pack_propagate(False)

        src = group(column, "Solvent", padding=8)
        src.pack(fill="x")
        a = ttk.Frame(src); a.pack(fill="x")
        button(a, "Load file...", self._load_file).pack(side="left")
        self.var_pick = tk.StringVar(value="")
        self.cb_pick = ttk.Combobox(src, textvariable=self.var_pick, values=[], state="readonly")
        self.cb_pick.pack(fill="x", pady=(4, 0))
        self.cb_pick.bind("<<ComboboxSelected>>", lambda e: self._pick())
        self.var_src = tk.StringVar(value="")
        ttk.Label(src, textvariable=self.var_src, style="Val.TLabel", wraplength=px(self.win, 310),
                  justify="left").pack(anchor="w", pady=(4, 0))

        cor = group(column, "Move and scale the solvent", padding=8)
        cor.pack(fill="x", pady=(8, 0))
        self._vars, self._sliders = {}, {}
        for key, text in (("dwl", "Wavelength shift (nm):"), ("dt", "Time shift (ps):"),
                          ("scale", "Scale:")):
            ttk.Label(cor, text=text).pack(anchor="w", pady=(4, 0))
            row = ttk.Frame(cor); row.pack(fill="x")
            lo, hi = RANGES[key]
            sl = ttk.Scale(row, from_=lo, to=hi, orient="horizontal",
                           command=lambda v, k=key: self._on_slider(k, v))
            sl.pack(side="left", fill="x", expand=True, padx=(0, 6))
            var = tk.StringVar(value="")
            sb = spin(row, var, STEPS[key], on_change=lambda k=key: self._on_entry(k), width=8)
            sb.pack(side="left")
            for ev in ("<Return>", "<FocusOut>"):
                sb.bind(ev, lambda e, k=key: self._on_entry(k))
            self._vars[key], self._sliders[key] = var, sl
        r = ttk.Frame(cor); r.pack(fill="x", pady=(8, 0))
        button(r, "Fit all", lambda: self._fit(("dwl", "dt", "scale"))).pack(side="left")
        button(r, "Fit scale", lambda: self._fit(("scale",))).pack(side="left", padx=(6, 0))
        r = ttk.Frame(cor); r.pack(fill="x", pady=(4, 0))
        button(r, "Reset", self._reset).pack(side="left")
        button(r, "Back to applied", self._take_applied).pack(side="left", padx=(6, 0))
        ttk.Label(cor, foreground=INK_FAINT, justify="left", wraplength=px(self.win, 310),
                  text="Fit: least squares where the solvent is strong (around its "
                       "pulse) - a place to start turning from; the sample's own "
                       "emission there pulls on it too.").pack(anchor="w", pady=(4, 0))

        view = group(column, "View", padding=8)
        view.pack(fill="x", pady=(8, 0))
        r = ttk.Frame(view); r.pack(fill="x")
        ttk.Label(r, text="FFT axis:").pack(side="left")
        self.var_axis = tk.StringVar(value=FFT_AXES[0])
        cb = ttk.Combobox(r, textvariable=self.var_axis, values=FFT_AXES, width=11, state="readonly")
        cb.pack(side="left", padx=(4, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_view(new_axis=True))
        r = ttk.Frame(view); r.pack(fill="x", pady=(4, 0))
        ttk.Label(r, text="FFT result:").pack(side="left")
        self.var_mode = tk.StringVar(value=FFT_MODES[0])
        cb = ttk.Combobox(r, textvariable=self.var_mode, values=FFT_MODES, width=20, state="readonly")
        cb.pack(side="left", padx=(4, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_view())
        r = ttk.Frame(view); r.pack(fill="x", pady=(4, 0))
        self.var_log = tk.BooleanVar(value=bool(self.app.var_log.get()))
        ttk.Checkbutton(r, text="Log color (TRES)", variable=self.var_log,
                        command=self._on_view).pack(side="left")
        self.var_flog = tk.BooleanVar(value=True)
        ttk.Checkbutton(r, text="Log color (FFT)", variable=self.var_flog,
                        command=self._on_view).pack(side="left", padx=(8, 0))

        self.var_info = tk.StringVar(value="")
        ttk.Label(column, textvariable=self.var_info, style="Val.TLabel", justify="left",
                  wraplength=px(self.win, 330)).pack(anchor="w", pady=(10, 0))

        bottom = ttk.Frame(column)
        bottom.pack(side="bottom", fill="x")
        button(bottom, "Close", self._on_close).pack(side="right")
        self.btn_apply = button(bottom, "Apply", self.apply, role="Run")
        self.btn_apply.pack(side="right", padx=(0, 6))
        ttk.Label(column, foreground=INK_FAINT, justify="left", wraplength=px(self.win, 330),
                  text="Apply: the numbers go to the main window and the subtraction "
                       "is switched on. Close without Apply leaves the main window as "
                       "it was. Click a map to move the cursor.").pack(side="bottom", anchor="w",
                                                                         pady=(0, 8))

        plot = ttk.Frame(outer)
        plot.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.fig = Figure(figsize=(12, 9), dpi=100, facecolor=PANEL)
        gs = GridSpec(3, 3, figure=self.fig, height_ratios=[1, 1, 0.8],
                      left=0.06, right=0.985, top=0.96, bottom=0.06, hspace=0.42, wspace=0.22)
        self.ax_map = [self.fig.add_subplot(gs[0, 0])]
        self.ax_map += [self.fig.add_subplot(gs[0, j], sharex=self.ax_map[0],
                                             sharey=self.ax_map[0]) for j in (1, 2)]
        self.ax_fft = [self.fig.add_subplot(gs[1, 0])]
        self.ax_fft += [self.fig.add_subplot(gs[1, j], sharex=self.ax_fft[0],
                                             sharey=self.ax_fft[0]) for j in (1, 2)]
        self.ax_dec = self.fig.add_subplot(gs[2, 0])
        self.ax_spec = self.fig.add_subplot(gs[2, 1])
        self.ax_fsec = self.fig.add_subplot(gs[2, 2])
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.toolbar = attach_toolbar(self.canvas, plot, before=self.canvas.get_tk_widget())
        self.canvas.mpl_connect("button_press_event", self._on_click)

    # -- the numbers -----------------------------------------------------------
    def _take_model(self):
        """The solvent of the main window and the numbers it was applied with."""
        m = self.model
        self._solvent = m.solvent
        self._set_vals(m.solvent_dwl_nm, m.solvent_dt_ps, m.solvent_scale)
        self._sync_source()

    def _set_vals(self, dwl, dt, scale):
        self._vals = {"dwl": float(dwl), "dt": float(dt), "scale": float(scale)}
        for k, v in self._vals.items():
            self._show_val(k)

    def _show_val(self, key):
        v = self._vals[key]
        self._vars[key].set(f"{v:g}")
        lo, hi = RANGES[key]
        self._busy = True
        try:
            self._sliders[key].set(min(max(v, lo), hi))
        finally:
            self._busy = False

    def _on_slider(self, key, value):
        if self._busy:
            return
        v = round(float(value) / STEPS[key]) * STEPS[key]
        v = round(v, 3) + 0.0
        if v != self._vals.get(key):
            self._vals[key] = v
            self._vars[key].set(f"{v:g}")
            self._schedule()

    def _on_entry(self, key):
        if not self.alive:
            return
        try:
            v = float(self._vars[key].get())
            if not np.isfinite(v) or (key == "scale" and v < 0):
                raise ValueError
        except ValueError:
            self._show_val(key)
            return
        if v != self._vals.get(key):
            self._vals[key] = v
            self._show_val(key)
            self._schedule()

    def _reset(self):
        self._set_vals(0.0, 0.0, 1.0)
        self._schedule()

    def _take_applied(self):
        m = self.model
        self._set_vals(m.solvent_dwl_nm, m.solvent_dt_ps, m.solvent_scale)
        self._schedule()

    def _fit(self, which):
        """Fit the numbers in ``which`` (solvent_fft.fit_move_scale), the
        others kept as they are."""
        m = self.model
        v = self._vals
        self.win.config(cursor="watch")
        self.win.update_idletasks()
        try:
            r = fit_move_scale(m.E_counts, m.S_block, m.wls, m.dt_ps,
                               x0=(v["dwl"], v["dt"], v["scale"]), fit=which)
        except Exception as exc:        # noqa: BLE001 - shown
            messagebox.showwarning("Fit all", f"The fit did not work: {exc}", parent=self.win)
            return
        finally:
            self.win.config(cursor="")
        self._set_vals(round(float(r["dwl"]), 2), round(float(r["dt"]), 1),
                       round(float(r["scale"]), 4))
        self._update()

    def _schedule(self):
        if self._pending is not None:
            try:
                self.win.after_cancel(self._pending)
            except tk.TclError:
                pass
        self._pending = self.win.after(DEBOUNCE_MS, self._fire)

    def _fire(self):
        self._pending = None
        if self.alive:
            self._update()

    # -- the solvent ------------------------------------------------------------
    def _sync_source(self):
        app, m = self.app, self.model
        labels = app._solvent_labels()
        self.cb_pick.configure(values=labels)
        self.var_pick.set(app._current_label())
        if m.solvent is None:
            self.var_src.set("no solvent")
            return
        where = {"db": "data_base\\solvent", "memory": "kept in memory (Save solvent)",
                 "file": "loaded from a file"}.get(m.solvent_origin, "")
        on = "on" if m.solvent_sub else "off"
        text = f'{m.solvent["path"]}\n{where}; subtraction in the main window: {on}'
        if m.solvent.get("regridded"):
            text += "\nresampled to the sample's grid: " + "; ".join(m.solvent["regridded"])
        self.var_src.set(text)

    def _pick(self):
        self.app.var_solv_pick.set(self.var_pick.get())
        self.app._on_solvent_pick()       # -> model_changed() here when it took

    def _load_file(self):
        self.app.load_solvent_file()

    def model_changed(self):
        """The main window changed the model: new data; new numbers only
        when the solvent itself changed."""
        if not self.alive:
            return
        m = self.model
        if m is None or m.solvent is None:
            self._on_close()
            return
        if m.solvent is not self._solvent:
            self._take_model()
        else:
            self._sync_source()
        self._cursor = None if self._cursor is None or self._cursor[0] >= m.n_w \
            or self._cursor[1] >= m.n_t else self._cursor
        self._draw_all()

    def apply(self):
        m = self.model
        m.solvent_dwl_nm = self._vals["dwl"]
        m.solvent_dt_ps = self._vals["dt"]
        m.solvent_scale = self._vals["scale"]
        m.solvent_sub = True
        m.rebuild()
        app = self.app
        app.clim = None
        app.redraw(full=True)
        app._tell_dialogs()
        self._sync_source()
        self._update_info()

    # -- the arrays -------------------------------------------------------------
    def _bg(self, X):
        """X minus its mean over the main window's background window, as
        the main map takes it (when Subtract background is on)."""
        m = self.model
        if not m.bg_sub:
            return X
        i0, i1 = m.bg_slice()
        with np.errstate(all="ignore"):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                return X - np.nanmean(X[:, i0:i1], axis=1)[:, None]

    def _compute(self):
        m = self.model
        if m.S_block is None:           # a solvent set on the model and not built yet
            m.rebuild()
        v = self._vals
        S = moved_solvent(m.S_block, m.wls, m.dt_ps, v["dwl"], v["dt"], v["scale"])
        E = m.E_counts
        R = E - S
        self._raw = {"sample": E, "solvent": S, "result": R}
        self._maps = {k: self._bg(X) for k, X in self._raw.items()}
        if self.var_axis.get() == FFT_AXES[1]:
            ax, Fs = wavelength_spectrum(E, m.wls)
            _, Fv = wavelength_spectrum(S, m.wls)
        else:
            ax, Fs = time_spectrum(E, m.dt_ps)
            _, Fv = time_spectrum(S, m.dt_ps)
        self._faxis = ax
        As, Av = np.abs(Fs), np.abs(Fv)
        if self.var_mode.get() == FFT_MODES[1]:
            Ar = As - Av
        else:
            Ar = np.abs(Fs - Fv)
        self._ffts = {"sample": As, "solvent": Av, "result": Ar}

    # -- drawing -----------------------------------------------------------------
    def _titles(self):
        v = self._vals
        return {"sample": "Sample",
                "solvent": f"Solvent x{v['scale']:g}  ({v['dwl']:+g} nm, {v['dt']:+g} ps)",
                "result": "Result = sample - solvent"}

    def _on_view(self, new_axis=False):
        if new_axis:
            self._fcur = None
        self._draw_all()

    def _tres_norm(self):
        S = self._maps["sample"]
        fin = S[np.isfinite(S)]
        hi = float(fin.max()) if fin.size else 1.0
        if self.var_log.get():
            return LogNorm(vmin=1.0, vmax=max(hi, 1.02))
        return Normalize(vmin=0.0, vmax=max(hi, 1e-9))

    def _fft_norm(self):
        A = self._ffts["sample"]
        body = A[:, 1:] if self.var_axis.get() == FFT_AXES[0] and A.shape[1] > 1 else A[1:]
        fin = body[np.isfinite(body)]
        hi = float(fin.max()) if fin.size else 1.0
        if self.var_flog.get():
            pos = fin[fin > 0]
            lo = float(np.percentile(pos, 1)) if pos.size else hi * 1e-3
            lo = max(min(lo, hi / 10.0), hi * 1e-6)
            return LogNorm(vmin=lo, vmax=max(hi, lo * 10))
        return Normalize(vmin=0.0, vmax=max(hi, 1e-12))

    def _cmap(self):
        cmap = matplotlib.colormaps[self.app.var_cmap.get()].copy()
        cmap.set_bad(cmap(0.0))
        return cmap

    def _default_cursor(self):
        """Where the solvent is strongest."""
        S = self._maps["solvent"]
        if not np.isfinite(S).any():
            return 0, 0
        wi, ti = np.unravel_index(np.nanargmax(np.where(np.isfinite(S), S, -np.inf)), S.shape)
        return int(wi), int(ti)

    def _draw_all(self):
        """Everything from scratch: the maps' images and axes."""
        if not self.alive or self.model is None or self.model.solvent is None:
            return
        m = self.model
        self._compute()
        if self._cursor is None:
            self._cursor = self._default_cursor()
        time_axis = self.var_axis.get() == FFT_AXES[0]
        n_f = len(self._faxis)
        if self._fcur is None or self._fcur >= n_f:
            if time_axis:
                # about 1 GHz: inside the band where the pulse-shaped solvent lives
                self._fcur = int(np.clip(np.argmin(np.abs(self._faxis - 1.0)), 0, n_f - 1))
            else:
                self._fcur = min(n_f - 1, max(1, n_f // 8))
        cmap = self._cmap()
        tnorm, fnorm = self._tres_norm(), self._fft_norm()
        titles = self._titles()
        w_lo, w_hi = m.wl_edges
        self._clines = []                   # the cursor lines (cleared with the axes)
        self._ims = {}
        for j, key in enumerate(("sample", "solvent", "result")):
            ax = self.ax_map[j]
            ax.clear()
            style_plot_ax(ax)
            Z = self._map_z(key)
            self._ims[("map", key)] = ax.imshow(
                Z, aspect="auto", origin="lower", cmap=cmap, norm=tnorm,
                extent=[w_lo, w_hi, m.t_lo, m.t_lo + self._map_rows * m.dt_ps],
                interpolation="nearest")
            ax.set_title(titles[key], fontsize=9, loc="left", color=COLORS[key])
            ax.set_xlabel("Wavelength (nm)", fontsize=8)
            if j == 0:
                ax.set_ylabel("Time (ps)", fontsize=8)
            ax = self.ax_fft[j]
            ax.clear()
            style_plot_ax(ax)
            Zf = self._fft_z(key)
            if time_axis:
                f = self._faxis
                df = f[1] - f[0] if len(f) > 1 else 1.0
                ext = [w_lo, w_hi, -df / 2, -df / 2 + self._fft_rows * df]
                ax.set_xlabel("Wavelength (nm)", fontsize=8)
                if j == 0:
                    ax.set_ylabel("Frequency (GHz)", fontsize=8)
            else:
                k = self._faxis
                dk = k[1] - k[0] if len(k) > 1 else 1.0
                ext = [-dk / 2, k[-1] + dk / 2, m.t_lo, m.t_lo + self._fft_rows * m.dt_ps]
                ax.set_xlabel("k (1/nm)", fontsize=8)
                if j == 0:
                    ax.set_ylabel("Time (ps)", fontsize=8)
            self._ims[("fft", key)] = ax.imshow(
                Zf, aspect="auto", origin="lower", cmap=cmap, norm=fnorm,
                extent=ext, interpolation="nearest")
            what = "|F(sample)| - |F(solvent)|" if (key == "result" and
                                                    self.var_mode.get() == FFT_MODES[1]) \
                else f"|FFT| {key}"
            ax.set_title(f"{what}  ({'time' if time_axis else 'wavelength'} axis)",
                         fontsize=9, loc="left", color=COLORS[key])
        if time_axis and len(self._faxis):
            self.ax_fft[0].set_ylim(0.0, min(self._faxis[-1], F_MAX_GHZ))
        self.toolbar.forget_history()
        self._draw_sections()
        self._update_info()
        self.canvas.draw_idle()

    def _map_z(self, key):
        """The TRES map of ``key`` as drawn: time up, in blocks (_blocks)."""
        Z, used = _blocks(self.model.on_grid(self._maps[key]).T, self.model.n_t)
        self._map_rows = used
        Z = np.ma.masked_invalid(Z)
        if self.var_log.get():
            Z = np.ma.masked_less(Z, 1.0)
        return Z

    def _fft_z(self, key):
        """The FFT map of ``key`` as drawn: frequency (up to F_MAX_GHZ) or
        time up, in blocks."""
        A = self._ffts[key]
        if self.var_axis.get() == FFT_AXES[0]:
            top = int(np.searchsorted(self._faxis, F_MAX_GHZ, side="right"))
            Z, used = _blocks(self.model.on_grid(A).T, top)     # (frequency, wavelength column)
        else:
            Z, used = _blocks(A.T, A.shape[1])                  # (time, k)
        self._fft_rows = used
        Z = np.ma.masked_invalid(Z)
        if self.var_flog.get():
            Z = np.ma.masked_less_equal(Z, 0.0)
        return Z

    def _update(self):
        """The numbers changed: new arrays into the images, sections again."""
        if not self.alive or self.model is None or self.model.solvent is None:
            return
        self._compute()
        titles = self._titles()
        for key in ("solvent", "result"):
            self._ims[("map", key)].set_data(self._map_z(key))
            self._ims[("fft", key)].set_data(self._fft_z(key))
        self.ax_map[1].set_title(titles["solvent"], fontsize=9, loc="left", color=COLORS["solvent"])
        self._draw_sections()
        self._update_info()
        self.canvas.draw_idle()

    def _draw_sections(self):
        m = self.model
        wi, ti = self._cursor
        time_axis = self.var_axis.get() == FFT_AXES[0]
        for ax in (self.ax_dec, self.ax_spec, self.ax_fsec):
            ax.clear()
            style_plot_ax(ax)
            ax.grid(alpha=0.12, lw=0.5, color=INK_FAINT)
        for key in ("sample", "solvent", "result"):
            X = self._maps[key]
            lw = 1.6 if key == "result" else 1.0
            self.ax_dec.plot(m.times, X[wi], color=COLORS[key], lw=lw, label=key)
            self.ax_spec.plot(m.wls, X[:, ti], color=COLORS[key], lw=lw, marker="o", ms=2,
                              label=key)
            A = self._ffts[key]
            if time_axis:
                self.ax_fsec.plot(m.wls, A[:, self._fcur], color=COLORS[key], lw=lw,
                                  marker="o", ms=2, label=key)
            else:
                self.ax_fsec.plot(m.times, A[self._fcur], color=COLORS[key], lw=lw, label=key)
        # the decay around the solvent's pulse at this wavelength (a toolbar
        # zoom or Home shows the rest)
        sv = self._maps["solvent"][wi]
        if np.isfinite(sv).any():
            tp = m.times[int(np.nanargmax(sv))]
            self.ax_dec.set_xlim(max(m.t_lo, tp - 3000.0), min(m.t_hi, tp + 12000.0))
        self.ax_dec.axhline(0, color=INK_FAINT, lw=0.6)
        self.ax_spec.axhline(0, color=INK_FAINT, lw=0.6)
        self.ax_dec.set_title(f"Decay at {m.wls[wi]:.1f} nm", fontsize=9, loc="left", color=INK_DIM)
        self.ax_dec.set_xlabel("Time (ps)", fontsize=8)
        self.ax_spec.set_title(f"Spectrum at {m.times[ti]:.0f} ps", fontsize=9, loc="left",
                               color=INK_DIM)
        self.ax_spec.set_xlabel("Wavelength (nm)", fontsize=8)
        if time_axis:
            f = self._faxis[self._fcur]
            self.ax_fsec.set_title(f"FFT section at {f:.3g} GHz", fontsize=9, loc="left",
                                   color=INK_DIM)
            self.ax_fsec.set_xlabel("Wavelength (nm)", fontsize=8)
        else:
            k = self._faxis[self._fcur]
            self.ax_fsec.set_title(f"FFT section at k = {k:.3g} /nm", fontsize=9, loc="left",
                                   color=INK_DIM)
            self.ax_fsec.set_xlabel("Time (ps)", fontsize=8)
        if self.var_flog.get():
            vals = np.concatenate([np.ravel(l.get_ydata()) for l in self.ax_fsec.get_lines()])
            pos = vals[np.isfinite(vals) & (vals > 0)]
            if pos.size:
                self.ax_fsec.set_yscale("log")
                self.ax_fsec.set_ylim(max(pos.min(), pos.max() * 1e-5), pos.max() * 1.6)
        self.ax_dec.legend(fontsize=7, loc="upper right", frameon=False)
        # the cursor on the maps
        for ln in getattr(self, "_clines", []):
            try:
                ln.remove()
            except (ValueError, AttributeError, NotImplementedError):
                pass
        self._clines = []
        for ax in self.ax_map:
            self._clines.append(ax.axvline(m.wls[wi], color="w", lw=0.8, ls="--", alpha=0.7))
            self._clines.append(ax.axhline(m.times[ti], color="w", lw=0.8, ls="--", alpha=0.7))
        for ax in self.ax_fft:
            if time_axis:
                self._clines.append(ax.axhline(self._faxis[self._fcur], color="w", lw=0.8,
                                               ls="--", alpha=0.7))
            else:
                self._clines.append(ax.axvline(self._faxis[self._fcur], color="w", lw=0.8,
                                               ls="--", alpha=0.7))

    def _update_info(self):
        m = self.model
        R, S = self._maps["result"], self._maps["solvent"]
        left = residual_in_solvent(R, S)
        fin = np.isfinite(R)
        neg = float((R[fin] < 0).mean()) if fin.any() else 0.0
        applied = (abs(m.solvent_dwl_nm - self._vals["dwl"]) < 1e-12
                   and abs(m.solvent_dt_ps - self._vals["dt"]) < 1e-12
                   and abs(m.solvent_scale - self._vals["scale"]) < 1e-12 and m.solvent_sub)
        lines = [f"bins below 0 in the result: {neg:.0%}"]
        if left is not None:
            lines.append(f"RMS left where the solvent is strong: {left:.3f} of the solvent's "
                         "(lower is better; the sample's own emission there counts too)")
        lines.append("applied in the main window" if applied else "not applied yet")
        if m.scatter_active:
            lines.append("(the main window also removes the fitted scatter; not shown here)")
        self.var_info.set("\n".join(lines))

    # -- the mouse ---------------------------------------------------------------
    def _on_click(self, event):
        if self.toolbar.locked() or event.xdata is None:
            return
        m = self.model
        if event.inaxes in self.ax_map:
            loc = m.locate(event.xdata, event.ydata)
            if loc is None:
                return
            self._cursor = loc
        elif event.inaxes in self.ax_fft:
            if self.var_axis.get() == FFT_AXES[0]:
                self._fcur = int(np.clip(np.argmin(np.abs(self._faxis - event.ydata)),
                                         0, len(self._faxis) - 1))
                loc = m.locate(event.xdata, m.times[self._cursor[1]])
                if loc is not None:
                    self._cursor = (loc[0], self._cursor[1])
            else:
                self._fcur = int(np.clip(np.argmin(np.abs(self._faxis - event.xdata)),
                                         0, len(self._faxis) - 1))
                loc = m.locate(m.wls[self._cursor[0]], event.ydata)
                if loc is not None:
                    self._cursor = (self._cursor[0], loc[1])
        else:
            return
        self._draw_sections()
        self.canvas.draw_idle()
