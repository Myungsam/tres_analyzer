"""The TRES tab's FFT view: the map's time axis Fourier-transformed.

Right of the TRES map: the FFT map, wavelength across (the map's own axis,
zoomed with it) and frequency (GHz) up, amplitude in colour. Below it: the
amplitude spectrum over wavelength at one frequency, as the Spectrum panel
under the TRES map is one delay. The frequency follows the mouse on the FFT
map; a click there holds it (and a second click lets it go).

What is transformed is the counts as measured - the curves, time window and
rebinning of the map, before solvent, scatter or background come off - and
each curve is transformed whole, as it is: no mean taken off, no window, no
padding (fft.raw_amplitude). Part of TRESViewer, like _MapFigure.

"Scatter index" adds what scatter_fft.scatter_index finds in the same counts
(between the IRF peak -3 ns and +10 ns, the Scatter window's fit range):
the frequency band it uses (dotted lines on the FFT map), the pulse-shaped
counts of each wavelength drawn on the section (scaled to it), and the bands
found there with their kind (Rayleigh, Raman, instrument; scatter.band_kind)
and Raman shift. "cm-1 axis" puts a Raman-shift scale (from the Rayleigh
line, or the IRF curve's wavelength) inside the foot of the section and the
shift in the read-out.
"""
import numpy as np
import tkinter as tk

import matplotlib
from matplotlib.colors import LogNorm, Normalize
from tkinter import ttk

from .fft import frequency_index, raw_amplitude
from .fitting import FitInputError
from .scatter import irf_profile_of, raman_shift_cm1, spectrum_bands
from .scatter_fft import scatter_index
from .theme import BG, INK, INK_DIM, INK_FAINT, LINE, PIN, READOUT_BG, READOUT_FG


INDEX_BEFORE_PS = 3000.0     # the scatter index looks at the IRF peak -3 ns ...
INDEX_AFTER_PS = 10000.0     # ... to +10 ns, as the Scatter window's fit range does


class _FFTPanel:
    fft_cursor = None        # (wi, fi) under the mouse / held on the FFT map
    fft_pinned = False
    _fft = None              # (freqs_ghz, A) of the model last drawn
    _fft_index = None        # (key, result) of the scatter index last worked out
    _fft_ref = None          # nm the Raman shift counts from, while the index or cm-1 axis is on

    KIND_LABEL = {"rayleigh": "Rayleigh", "raman": "Raman", "instrument": "instr."}

    # -- controls (a line of the Display group) -----------------------------
    def _build_fft_controls(self, f, label, p):
        self.var_fft = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="FFT view", variable=self.var_fft,
                        command=self._on_fft_toggle).pack(side="left")
        self.var_fft_log = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="FFT log", variable=self.var_fft_log,
                        command=self._on_fft_toggle).pack(side="left", padx=(p(6), 0))
        self.var_fft_idx = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Scatter index", variable=self.var_fft_idx,
                        command=self._on_fft_toggle).pack(side="left", padx=(p(6), 0))
        self.var_fft_cm = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="cm-1 axis", variable=self.var_fft_cm,
                        command=self._on_fft_toggle).pack(side="left", padx=(p(6), 0))

    def fft_shown(self):
        return bool(getattr(self, "var_fft", None) and self.var_fft.get() and self.model)

    def _on_fft_toggle(self):
        if self.model:
            self._over = None       # the panels are measured again
            self.redraw(full=True)

    # -- axes ---------------------------------------------------------------
    def _build_fft_axes(self):
        """The FFT map, its colour bar and the section below it. Placed by
        _place_panels; hidden while the FFT view is off."""
        fig = self.fig
        self.ax_fft = fig.add_axes([0.70, 0.40, 0.20, 0.50], sharex=self.ax_map)
        self.cax_fft = fig.add_axes([0.92, 0.40, 0.01, 0.50])
        self.ax_fsec = fig.add_axes([0.70, 0.08, 0.20, 0.25], sharex=self.ax_map)
        self.cax_fft.set_navigate(False)
        for ax in self.fft_axes():
            ax.set_visible(False)

    def fft_axes(self):
        return (self.ax_fft, self.cax_fft, self.ax_fsec)

    def _fft_norm(self, A):
        """Colour scale of the FFT map: the range of the non-zero frequencies
        (the zero-frequency row, the curve's sum, would take all of it)."""
        body = A[:, 1:] if A.shape[1] > 1 else A
        fin = body[np.isfinite(body)]
        log = self.var_fft_log.get()
        if log:
            pos = fin[fin > 0]
            hi = float(pos.max()) if len(pos) else 1.0
            lo = float(np.percentile(pos, 1)) if len(pos) else hi * 1e-3
            lo = max(min(lo, hi / 10.0), hi * 1e-6)
            return LogNorm(vmin=lo, vmax=hi), log
        hi = float(fin.max()) if len(fin) else 1.0
        return Normalize(vmin=0.0, vmax=max(hi, 1e-12)), log

    # -- the scatter index ----------------------------------------------------
    def fft_scatter_index(self):
        """scatter_index of the counts the FFT view shows, and the bands in
        it, worked out once per model state. -> dict (index, bands, ref) or
        dict (error) when it cannot be had."""
        m = self.model
        key = (id(m.phu), m.rev, m.wl_offset)
        if self._fft_index is not None and self._fft_index[0] == key:
            return self._fft_index[1]
        if m.irf_idx is None or not (m.irf_fwhm_ps and m.irf_fwhm_ps > 0):
            out = {"error": "needs the IRF curve (First curve is IRF)"}
        else:
            try:
                # the time range of the Scatter window's fit: IRF peak -3 to +10 ns
                edges = m.t_edges_record()
                sel = np.nonzero((edges[:-1] >= m.irf_peak_ps - INDEX_BEFORE_PS)
                                 & (edges[1:] <= m.irf_peak_ps + INDEX_AFTER_PS))[0]
                if sel.size < 8:
                    raise FitInputError("too few time bins around the IRF peak")
                i0, i1 = sel[0], sel[-1] + 1
                idx = scatter_index(m.E_counts[:, i0:i1], edges[i0:i1 + 1], m.irf_peak_ps,
                                    m.irf_fwhm_ps, irf_profile_of(m))
                exc = m.irf_wl
                bands = spectrum_bands(idx["amp"], m.wls, idx["t_ps"], idx["width_ps"], n_max=6,
                                       excitation_nm=exc, err=5.0 * idx["amp_err"])
                ray = [b for b in bands if b["kind"] == "rayleigh"]
                ref = ray[0]["center_nm"] if ray else exc
                out = {"index": idx, "bands": bands, "ref": ref}
            except FitInputError as exc_:
                out = {"error": str(exc_)}
        self._fft_index = (key, out)
        return out

    def _fft_shift_ref(self):
        """nm the Raman shift counts from: the Rayleigh line in the scatter
        index, else the IRF curve's wavelength."""
        m = self.model
        if self.var_fft_idx.get():
            got = self.fft_scatter_index()
            if got.get("ref"):
                return got["ref"]
        return m.irf_wl

    def _draw_fft_index(self, freqs, top, bot, log):
        """The scatter index on the FFT map and its section."""
        got = self.fft_scatter_index()
        if "error" in got:
            self.ax_fsec.text(0.015, 0.955, "Scatter index: " + got["error"],
                              transform=self.ax_fsec.transAxes, ha="left", va="top",
                              fontsize=8, color=INK_FAINT, wrap=True)
            return
        idx, bands = got["index"], got["bands"]
        for f in (idx["f_lo_ghz"], idx["f_hi_ghz"]):
            self.ax_fft.axhline(f, color="w", lw=0.8, ls=":", alpha=0.8)
        a = np.where(np.isfinite(idx["amp"]), idx["amp"], np.nan)
        peak = np.nanmax(a) if np.isfinite(a).any() else 0.0
        if peak > 0:
            scale = top / peak
            y = a * scale
            if log:
                y = np.where(y > bot, y, np.nan)
            self.ax_fsec.plot(self.model.wls, y, color=PIN, lw=1.1, ls="--",
                              label=f"scatter index ({idx['f_lo_ghz']:.2g}-{idx['f_hi_ghz']:.2g} GHz)")
        ref = got["ref"]
        f_top = self.ax_fft.get_ylim()[1]
        for b in bands:
            c = b["center_nm"]
            self.ax_fsec.axvline(c, color=LINE, lw=0.8, ls=":")
            text = self.KIND_LABEL.get(b["kind"], b["kind"])
            if ref and b["kind"] != "rayleigh":
                text += f"\n{float(raman_shift_cm1(ref, c)):.0f} cm-1"
            self.ax_fft.text(c, f_top * 0.985, text, ha="center", va="top", fontsize=7.5,
                             color="w", clip_on=True,
                             bbox=dict(boxstyle="round,pad=0.2", fc=READOUT_BG, ec="none", alpha=0.6))
        leg = self.ax_fsec.legend(fontsize=7.5, loc="upper left", facecolor=BG, edgecolor=LINE)
        for t in leg.get_texts():
            t.set_color(INK_DIM)

    def _draw_fft_cm_axis(self):
        """The Raman shift as a scale inside the foot of the section (the
        section shares its wavelength axis with the map, and the space above
        it is the FFT map's): ticks every round number of cm-1."""
        from matplotlib.ticker import MaxNLocator
        from matplotlib.transforms import blended_transform_factory
        self._fft_ref = None
        if not self.var_fft_cm.get():
            return
        ref = self._fft_shift_ref()
        if not ref:
            return
        self._fft_ref = ref
        lo, hi = sorted(self.model.wl_edges)
        s_lo, s_hi = (float(raman_shift_cm1(ref, w)) for w in (max(lo, 1e-3), hi))
        ax = self.ax_fsec
        tr = blended_transform_factory(ax.transData, ax.transAxes)
        for v in MaxNLocator(nbins=7, steps=[1, 2, 2.5, 5, 10]).tick_values(s_lo, s_hi):
            if not s_lo <= v <= s_hi or 1e7 / ref - v <= 0:
                continue
            x = 1e7 / (1e7 / ref - v)
            ax.plot([x, x], [0.0, 0.035], color=INK_DIM, lw=0.8, transform=tr, clip_on=True)
            ax.text(x, 0.045, f"{v:,.0f}", transform=tr, ha="center", va="bottom", fontsize=7,
                    color=INK_DIM, clip_on=True)
        ax.text(0.995, 0.11, f"cm-1 from {ref:.1f} nm", transform=ax.transAxes, ha="right",
                va="bottom", fontsize=7, color=INK_DIM)

    # -- drawing --------------------------------------------------------------
    def _draw_fft(self):
        """Called by redraw() after the axes were laid out: draw the FFT view
        or hide it."""
        if not self.fft_shown():
            for ax in self.fft_axes():
                ax.set_visible(False)
            self._fft = None
            return
        m = self.model
        for ax in self.fft_axes():
            ax.set_visible(True)
            ax.clear()
            ax.set_facecolor(BG)
            for s in ax.spines.values():
                s.set_color(LINE)
            ax.tick_params(colors=INK_FAINT, labelsize=8, length=3)

        freqs, A = raw_amplitude(m.E_counts, m.dt_ps)
        self._fft = (freqs, A)
        w_lo, w_hi = m.wl_edges
        if not len(freqs):
            self.ax_fft.text(0.5, 0.5, "Too few time bins for an FFT",
                             transform=self.ax_fft.transAxes, ha="center",
                             va="center", color=INK_FAINT, fontsize=9)
            self.fft_cursor = None
            return
        df = freqs[1] - freqs[0] if len(freqs) > 1 else 1.0
        f_top = freqs[-1] + df / 2
        norm, log = self._fft_norm(A)
        cmap = matplotlib.colormaps[self.var_cmap.get()].copy()
        cmap.set_bad(cmap(0.0))
        Z = m.on_grid(A).T                          # (frequency, wavelength column)
        Zs = np.ma.masked_invalid(Z)
        if log:
            Zs = np.ma.masked_less_equal(Zs, 0.0)
        self.im_fft = self.ax_fft.imshow(
            Zs, aspect="auto", origin="lower", cmap=cmap, norm=norm,
            extent=[w_lo, w_hi, -df / 2, f_top], interpolation="nearest")
        self.ax_fft.set_ylim(0.0, f_top)
        self.ax_fft.tick_params(labelbottom=False)
        self.ax_fft.set_ylabel("Frequency (GHz)", fontsize=9)
        self.ax_fft.set_title(
            f"FFT of time axis   (raw counts, {m.n_t} bins x {m.dt_ps:g} ps, "
            f"df {df:.3g} GHz)", fontsize=9, loc="left", pad=4)
        cb = self.fig.colorbar(self.im_fft, cax=self.cax_fft)
        cb.set_label("Amplitude" + (" (log)" if log else ""), color=INK_FAINT, fontsize=8)
        cb.ax.tick_params(colors=INK_FAINT, labelsize=7.5)
        cb.outline.set_color(LINE)

        # ---- the section at one frequency ----
        fin = A[np.isfinite(A)]
        top = float(fin.max()) if len(fin) else 1.0
        bot = norm.vmin if log else 0.0
        (self.ln_fsec,) = self.ax_fsec.plot([], [], lw=1.4, color=INK, marker="o",
                                            ms=2.6, animated=True)
        self.txt_fsec = self.ax_fsec.text(
            0.985, 0.955, "", transform=self.ax_fsec.transAxes, ha="right", va="top",
            fontsize=8.5, color=INK_DIM, animated=True)
        if log:
            self.ax_fsec.set_yscale("log")
        self.ax_fsec.set_ylim(bot, top * (1.6 if log else 1.08))
        self.ax_fsec.set_xlabel("Wavelength (nm)", fontsize=9)
        self.ax_fsec.set_ylabel("Amplitude", fontsize=9)
        self.ax_fsec.set_title("FFT section", fontsize=9, loc="left", pad=4)
        self.ax_fsec.grid(alpha=0.12, lw=0.5, color=INK_FAINT)
        if self.var_fft_idx.get():
            self._draw_fft_index(freqs, top, bot, log)
        self._draw_fft_cm_axis()

        # ---- crosshair + read-out on the FFT map ----
        self.hl_fft = self.ax_fft.axhline(np.nan, color="w", lw=0.9, ls="--",
                                          alpha=0.75, animated=True)
        self.vl_fft = self.ax_fft.axvline(np.nan, color="w", lw=0.9, ls="--",
                                          alpha=0.75, animated=True)
        self.txt_fft = self.ax_fft.text(
            0.985, 0.972, "", transform=self.ax_fft.transAxes, ha="right", va="top",
            family="monospace", fontsize=8.5, color=READOUT_FG, animated=True,
            bbox=dict(boxstyle="round,pad=0.45", fc=READOUT_BG, ec=LINE, alpha=0.88))
        for ax in (self.ax_fft, self.ax_fsec):
            ax.xaxis.label.set_color(INK_FAINT)
            ax.yaxis.label.set_color(INK_FAINT)
            for t in (ax.title, ax._left_title, ax._right_title):
                t.set_color(INK_DIM)

        # the frequency shown: the one held, else the first above zero
        n_f = len(freqs)
        wi = None if self.fft_cursor is None else self.fft_cursor[0]
        if (self.fft_cursor is None or self.fft_cursor[1] >= n_f
                or (wi is not None and wi >= m.n_w)):
            self.fft_cursor = (None, min(1, n_f - 1))
            self.fft_pinned = False

    def _fft_backgrounds(self):
        """Clean backgrounds for blitting (on_draw)."""
        if self._fft is None or not len(self._fft[0]):
            return {}
        return {"fft": self.canvas.copy_from_bbox(self.ax_fft.bbox),
                "fsec": self.canvas.copy_from_bbox(self.ax_fsec.bbox)}

    def update_fft_cursor(self):
        """Blit the section at the frequency in self.fft_cursor."""
        if self._fft is None or "fft" not in self._bg or self.fft_cursor is None:
            return
        m = self.model
        freqs, A = self._fft
        wi, fi = self.fft_cursor
        f = freqs[fi]
        self.ln_fsec.set_data(m.wls, A[:, fi])
        self.hl_fft.set_ydata([f, f])
        edge = PIN if self.fft_pinned else "w"
        self.hl_fft.set_color(edge)
        self.vl_fft.set_color(edge)
        period = f"{1000.0 / f:,.0f} ps" if f > 0 else "DC"
        self.txt_fsec.set_text(f"f = {f:.3g} GHz  ({period})"
                               + ("   held" if self.fft_pinned else ""))
        if wi is None:
            self.vl_fft.set_xdata([np.nan, np.nan])
            self.txt_fft.set_text("")
        else:
            wl = m.wls[wi]
            self.vl_fft.set_xdata([wl, wl])
            shift = (f"\nshift{float(raman_shift_cm1(self._fft_ref, wl)):>9,.0f} cm-1"
                     if self._fft_ref else "")
            self.txt_fft.set_text(
                f"λ    {wl:>9,.0f} nm\n"
                f"f    {f:>9.3g} GHz\n"
                f"amp  {A[wi, fi]:>9.3g}" + shift
                + ("\nHELD - click to release" if self.fft_pinned else ""))
            self.txt_fft.set_color(PIN if self.fft_pinned else READOUT_FG)

        self.canvas.restore_region(self._bg["fft"])
        for art in (self.hl_fft, self.vl_fft, self.txt_fft):
            self.ax_fft.draw_artist(art)
        self.canvas.blit(self.ax_fft.bbox)
        self.canvas.restore_region(self._bg["fsec"])
        self.ax_fsec.draw_artist(self.ln_fsec)
        self.ax_fsec.draw_artist(self.txt_fsec)
        self.canvas.blit(self.ax_fsec.bbox)

    # -- mouse ----------------------------------------------------------------
    def _fft_locate(self, event):
        """(wi, fi) under the mouse on the FFT map, or None."""
        if self._fft is None or event.xdata is None or event.ydata is None:
            return None
        m = self.model
        freqs = self._fft[0]
        lo, hi = m.wl_edges
        if not len(freqs) or not (lo <= event.xdata <= hi):
            return None
        wi = int(np.argmin(np.abs(m.wls - event.xdata)))
        return wi, frequency_index(freqs, event.ydata)

    def fft_motion(self, event):
        """True when the event was the FFT map's."""
        if self._fft is None or event.inaxes is not self.ax_fft:
            return False
        if not self.fft_pinned:
            hit = self._fft_locate(event)
            if hit and hit != self.fft_cursor:
                self.fft_cursor = hit
                self.update_fft_cursor()
        return True

    def fft_click(self, event):
        """A left click on the FFT map holds the frequency (or lets it go)."""
        if self._fft is None or event.inaxes is not self.ax_fft or event.button != 1:
            return False
        hit = self._fft_locate(event)
        if self.fft_pinned:
            self.fft_pinned = False
            if hit:
                self.fft_cursor = hit
        elif hit:
            self.fft_cursor = hit
            self.fft_pinned = True
        self.update_fft_cursor()
        return True

    def fft_leave(self, event):
        if (self._fft is not None and event.inaxes is self.ax_fft
                and not self.fft_pinned and self.fft_cursor is not None):
            self.fft_cursor = (None, self.fft_cursor[1])    # the section stays
            self.update_fft_cursor()
