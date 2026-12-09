"""The TRES tab's PCA view: "FFT view" with the axis set to PCA.

Where the FFT map is, the spectra of the principal components (loadings,
pca.tres_pca, Poisson scaled), wavelength across as on the TRES map and
each scaled to its largest value, labelled with its share of the variance;
an inset gives the singular values against the counting-noise edge (the
scree). Below, where the FFT section is, how much of each component each
delay holds (scores), over time.

What is analysed is the map as shown (m.E: after solvent, scatter and
background come off, in its time window); the counts as measured give the
Poisson variance. The number of components above the noise is offered to
Global analysis as a first guess for the number of lifetimes.

For looking: PCA does not separate scatter from emission here (pca.py).
"""
import numpy as np

from .fitting import FitInputError
from .pca import NOISE_MARGIN, tres_pca
from .theme import BG, INK, INK_DIM, INK_FAINT, LINE, PIN


PCA_SHOWN = 4            # components drawn at most
PC_COLOURS = (PIN, "tab:cyan", "tab:green", "tab:purple", "tab:olive")


class _PCAPanel:
    _pca = None          # (key, result) of the PCA last worked out
    _ax_scree = None     # the inset with the singular values

    def pca_result(self):
        """tres_pca of the map as shown, worked out once per model state;
        dict (error) when it cannot be had."""
        m = self.model
        key = (id(m.phu), m.rev, m.wl_offset, m.E.shape)
        if self._pca is not None and self._pca[0] == key:
            return self._pca[1]
        try:
            out = tres_pca(m.E, m.E_counts)
        except FitInputError as exc_:
            out = {"error": str(exc_)}
        self._pca = (key, out)
        return out

    def pca_hint(self):
        """One line for Global analysis: the components above the noise."""
        if not self.model:
            return ""
        got = self.pca_result()
        if "error" in got:
            return "PCA: " + got["error"]
        n = got["n_sig"]
        return (f"PCA suggests {n} component{'s' if n != 1 else ''} above the counting noise "
                "(scatter and IRF shifts count too)")

    def _pca_time_range(self, T):
        """The scores' time axis: the map's zoom when there is one, else the
        delays where the first two components stand more than 3 % of their
        peak off their usual (median) level - the later ones are noisier."""
        m = self.model
        if self.view:
            return tuple(sorted(self.view[2:]))
        X = np.nan_to_num(T[:, :2])
        a = np.abs(X - np.median(X, axis=0))
        top = a.max(axis=0)
        live = np.nonzero((a > 0.03 * np.where(top > 0, top, np.inf)).any(axis=1))[0]
        if live.size < 2:
            return m.t_lo, m.t_hi
        lo, hi = m.times[live[0]], m.times[live[-1]]
        pad = 0.1 * (hi - lo)
        return max(m.t_lo, lo - pad), min(m.t_hi, hi + pad)

    def _style_pca_axes(self, ax):
        ax.xaxis.label.set_color(INK_FAINT)
        ax.yaxis.label.set_color(INK_FAINT)
        for t in (ax.title, ax._left_title, ax._right_title):
            t.set_color(INK_DIM)

    def _draw_pca(self):
        """Loadings on the FFT map's place, scores below. Called by _draw_fft
        with every FFT axes visible and cleared."""
        m = self.model
        self.cax_fft.set_visible(False)
        self.ax_fsec.set_visible(False)
        ax, axs = self.ax_fft, self.ax_psc
        got = self.pca_result()
        if "error" in got:
            ax.text(0.5, 0.5, "PCA: " + got["error"], transform=ax.transAxes,
                    ha="center", va="center", color=INK_FAINT, fontsize=9, wrap=True)
            return
        n_sig, ev, sv = got["n_sig"], got["explained"], got["sv"]
        k = min(max(n_sig, 2), PCA_SHOWN, got["loadings"].shape[0])
        ax.axhline(0, color=LINE, lw=0.8)
        for j in range(k):
            L = got["loadings"][j]
            top = np.nanmax(np.abs(L)) or 1.0
            ls = "-" if j < n_sig else ":"
            ax.plot(m.wls, L / top, lw=1.3, ls=ls, color=PC_COLOURS[j % len(PC_COLOURS)],
                    label=f"PC{j + 1}  {100 * ev[j]:.3g} %" + ("" if j < n_sig else "  (noise)"))
        # the foot is kept clear (below -1) for the legend and the scree
        ax.set_ylim(-2.0, 1.15)
        ax.tick_params(labelbottom=False)
        ax.set_ylabel("Loading (scaled to its peak)", fontsize=9)
        ax.set_title(f"PCA of the map as shown   (Poisson scaled, {len(got['cols'])} delays x "
                     f"{len(got['rows'])} wavelengths)", fontsize=9, loc="left", pad=4)
        leg = ax.legend(fontsize=7.5, loc="lower left", ncol=2, facecolor=BG, edgecolor=LINE)
        for t in leg.get_texts():
            t.set_color(INK_DIM)

        # ---- the scree: singular values against the noise edge ----
        ins = self._ax_scree = ax.inset_axes([0.70, 0.05, 0.28, 0.22])
        ins.set_facecolor(BG)
        for sp in ins.spines.values():
            sp.set_color(LINE)
        ins.tick_params(colors=INK_FAINT, labelsize=6.5, length=2)
        n = min(len(sv), 12)
        idx = np.arange(1, n + 1)
        ins.semilogy(idx, sv[:n], "o-", ms=3, lw=0.9, color=INK)
        ins.semilogy(idx[:n_sig], sv[:n_sig], "o", ms=3.5, color=PIN)
        ins.axhline(NOISE_MARGIN * got["edge"], color=PIN, lw=0.8, ls=":")
        ins.text(n, NOISE_MARGIN * got["edge"] * 1.3, "noise", ha="right", va="bottom",
                 fontsize=6.5, color=INK_DIM)
        ins.set_xlabel("component", fontsize=6.5, color=INK_FAINT, labelpad=1)
        ins.set_title("singular values", fontsize=7, color=INK_DIM, pad=2)

        # ---- scores over time ----
        T = got["scores"][:, :k]
        axs.axhline(0, color=LINE, lw=0.8)
        for j in range(k):
            s = T[:, j]
            top = np.nanmax(np.abs(s)) or 1.0
            axs.plot(m.times, s / top, lw=1.1, ls="-" if j < n_sig else ":",
                     color=PC_COLOURS[j % len(PC_COLOURS)])
        axs.set_xlim(*self._pca_time_range(T))
        axs.set_ylim(-1.1, 1.1)
        axs.set_xlabel("Time (ps)", fontsize=9)
        axs.set_ylabel("Score (scaled)", fontsize=9)
        axs.set_title("How much of each component each delay holds", fontsize=9, loc="left", pad=4)
        axs.grid(alpha=0.12, lw=0.5, color=INK_FAINT)
        axs.text(0.985, 0.955, f"{n_sig} above the counting noise", transform=axs.transAxes,
                 ha="right", va="top", fontsize=8.5, color=INK_DIM)
        for a in (ax, axs):
            self._style_pca_axes(a)
