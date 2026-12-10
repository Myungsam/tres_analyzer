"""The TRES tab's PCA and NMF views: "FFT / PCA view" with the axis set to
PCA or NMF.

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

With the axis on NMF: the map's non-negative factors (nmf.tres_nmf, k
from "NMF k", auto = the PCA count between 2 and 5): each component's
spectrum where the loadings are, its time shape below, the best of
N_STARTS starts drawn bold and the others thin in the same colour - where
they part, the factors are not fixed by the data (NMF is not unique).

For looking: neither separates scatter from emission here (pca.py, nmf.py).
"""
import numpy as np

from .fitting import FitInputError
from .nmf import N_STARTS, tres_nmf
from .pca import NOISE_MARGIN, tres_pca
from .theme import BG, INK, INK_DIM, INK_FAINT, LINE, PIN


PCA_SHOWN = 4            # components drawn at most
PC_COLOURS = (PIN, "tab:cyan", "tab:green", "tab:purple", "tab:olive")


class _PCAPanel:
    _pca = None          # (key, result) of the PCA last worked out
    _nmf = None          # (key, result) of the NMF last worked out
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

    def _pca_time_range(self, T, times=None, all_cols=False):
        """The scores' time axis: the map's zoom when there is one, else the
        delays where the first two components stand more than 3 % of their
        peak off their usual (median) level - the later ones are noisier."""
        m = self.model
        times = m.times if times is None else times
        if self.view:
            return tuple(sorted(self.view[2:]))
        X = np.nan_to_num(T if all_cols else T[:, :2])
        a = np.abs(X - np.median(X, axis=0))
        top = a.max(axis=0)
        live = np.nonzero((a > 0.03 * np.where(top > 0, top, np.inf)).any(axis=1))[0]
        if live.size < 2:
            return m.t_lo, m.t_hi
        lo, hi = times[live[0]], times[live[-1]]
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

    # -- NMF ----------------------------------------------------------------
    def nmf_k(self):
        """Components for NMF: the "NMF k" box, or auto = the PCA count
        between 2 and 5."""
        v = self.var_nmf_k.get() if getattr(self, "var_nmf_k", None) else "auto"
        if v != "auto":
            return int(v)
        got = self.pca_result()
        return int(np.clip(got.get("n_sig") or 2, 2, 5))

    def nmf_result(self):
        """tres_nmf of the map as shown, worked out once per model state
        and k; dict (error) when it cannot be had."""
        m = self.model
        k = self.nmf_k()
        key = (id(m.phu), m.rev, m.wl_offset, m.E.shape, k)
        if self._nmf is not None and self._nmf[0] == key:
            return self._nmf[1]
        try:
            out = tres_nmf(m.E, k)
        except FitInputError as exc_:
            out = {"error": str(exc_)}
        self._nmf = (key, out)
        return out

    def _draw_nmf(self):
        """Spectra on the FFT map's place, time shapes below; the best
        start bold, the others thin."""
        m = self.model
        self.cax_fft.set_visible(False)
        self.ax_fsec.set_visible(False)
        ax, axs = self.ax_fft, self.ax_psc
        got = self.nmf_result()
        if "error" in got:
            ax.text(0.5, 0.5, "NMF: " + got["error"], transform=ax.transAxes,
                    ha="center", va="center", color=INK_FAINT, fontsize=9, wrap=True)
            return
        k = got["k"]
        t = np.interp(got["t_index"], np.arange(m.n_t), m.times)
        best = got["best_seed"]
        for r in got["runs"]:
            if r["seed"] == best:
                continue
            for j in range(k):
                c = PC_COLOURS[j % len(PC_COLOURS)]
                ax.plot(m.wls, r["W"][:, j] / (np.nanmax(r["W"][:, j]) or 1.0), lw=0.7, color=c, alpha=0.45)
                axs.plot(t, r["H"][j], lw=0.7, color=c, alpha=0.45)
        for j in range(k):
            c = PC_COLOURS[j % len(PC_COLOURS)]
            ax.plot(m.wls, got["W"][:, j] / (np.nanmax(got["W"][:, j]) or 1.0), lw=1.5, color=c,
                    label=f"C{j + 1}  {100 * got['share'][j]:.3g} % of counts   starts agree r {got['agree'][j]:.2f}")
            axs.plot(t, got["H"][j], lw=1.3, color=c)
        ax.set_ylim(-0.03, 1.1 + 0.13 * k)       # room above for the legend
        ax.tick_params(labelbottom=False)
        ax.set_ylabel("Spectrum (scaled to its peak)", fontsize=9)
        binned = f", delays summed by {got['bin']}" if got["bin"] > 1 else ""
        ax.set_title(f"NMF of the map as shown   (Poisson, k = {k}, {N_STARTS} starts{binned})",
                     fontsize=9, loc="left", pad=4)
        leg = ax.legend(fontsize=7.5, loc="upper right", facecolor=BG, edgecolor=LINE)
        for tx in leg.get_texts():
            tx.set_color(INK_DIM)
        # the time range: where the components that decay are above 3 % of
        # their peak (a flat one - a background - says nothing about it)
        H = got["H"].T
        flat = np.nanmin(H, axis=0) > 0.2
        axs.set_xlim(*self._pca_time_range(H[:, ~flat] if (~flat).any() else H, t, all_cols=True))
        axs.set_ylim(-0.03, 1.1)
        axs.axhline(0, color=LINE, lw=0.8)
        axs.set_xlabel("Time (ps)", fontsize=9)
        axs.set_ylabel("Time shape (peak 1)", fontsize=9)
        axs.set_title("Time shape of each component", fontsize=9, loc="left", pad=4)
        axs.grid(alpha=0.12, lw=0.5, color=INK_FAINT)
        axs.text(0.985, 0.955, f"deviance of the starts within {100 * got['spread']:.2g} %",
                 transform=axs.transAxes, ha="right", va="top", fontsize=8.5, color=INK_DIM)
        if float(np.min(got["agree"])) < 0.95:
            axs.text(0.985, 0.80, "thin lines: other starts - where they part,\nthe data do not fix the "
                     "component (NMF is not unique)", transform=axs.transAxes, ha="right", va="top",
                     fontsize=7.5, color=PIN)
        for a in (ax, axs):
            self._style_pca_axes(a)
