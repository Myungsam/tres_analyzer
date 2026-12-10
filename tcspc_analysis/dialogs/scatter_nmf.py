"""Part of the Scatter window: Method NMF.

The scatter found by a non-negative matrix factorisation of the map
(nmf.nmf_scatter) instead of the global fit of Gaussian bands: the
pre-trigger background off, the singular values to choose the number of
components, a Poisson (KL) NMF with the first time shape fixed to the IRF,
optional sparsity of the spectra, the components whose time shape is as
short as the IRF's and whose spectrum is sharp taken as scatter, and only
those subtracted from the data. Apply stores the components (spectrum and
time shape) in the model, which rebuilds them on any later grid.

Checked on the measurements (2026-12-09). Without "Sharp lines only" the
IRF-shaped components also take the emission at the pulse, which is as
fast as the IRF here (made-up maps of real toluene scatter + known
emission: 15-65 % of the emission over the pulse went with it). With it
(the default), only the sharp lines of the fast components are taken: on
those maps Rayleigh 87-94 %, Raman 42-55 %, the instrument line 49-83 %
recovered (the global fit: 91 %, 39-78 %, 77 %), no emission lost; on
naphophen the Rayleigh line 97 % removed (the global fit 95 %), the Raman
and instrument lines not found. The report says how
much each line lost and how far the starts agree."""
import threading

import numpy as np

import tkinter as tk
from tkinter import messagebox, ttk

from ..fitting import FitInputError
from ..nmf import LINE_FRAC, LINE_RISE, SCATTER_FWHM_X, SHARP_HALF_NM, SHARP_SHARE, nmf_scatter
from ..pca import tres_pca
from ..scatter import band_kind, band_time, irf_profile_of, raman_shift_cm1
from ..theme import ACCENT, BG, INK, INK_DIM, INK_FAINT, LINE, PIN, px
from ..ui import group, spin
from .common import _style_analysis_ax, ink_legend, read_number

METHODS = ("global fit (bands)", "NMF", "λ-FFT line fit (bands)")   # scatter_lfit.LFIT_METHOD
NMF_KS = ("auto",) + tuple(str(k) for k in range(1, 9))
COMP_COLOURS = (PIN, "tab:cyan", "tab:green", "tab:purple", "tab:olive", "tab:brown", "tab:pink", "tab:gray")


class _ScatterNMF:
    def nmf_method(self):
        return self.var_method.get() == METHODS[1]

    def _build_nmf_group(self, column):
        """The NMF settings (shown with Method: NMF in place of the bands)."""
        m = self.model
        g = self._g_nmf = group(column, "NMF", padding=6)

        def row(label, var, step, lo=0, unit="", width=8):
            fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
            ttk.Label(fr, text=label, width=26).pack(side="left")
            spin(fr, var, step, lo=lo, width=width).pack(side="left", padx=(4, 4))
            ttk.Label(fr, text=unit).pack(side="left")

        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="Components k:", width=26).pack(side="left")
        self.var_nmf_k = tk.StringVar(value=NMF_KS[0])
        ttk.Combobox(fr, textvariable=self.var_nmf_k, values=NMF_KS, width=6,
                     state="readonly").pack(side="left", padx=(4, 4))
        ttk.Label(fr, text="(auto: PCA count)", style="Val.TLabel",
                  foreground=INK_FAINT).pack(side="left")
        self.var_nmf_pre = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Take off the pre-trigger mean, negatives to 0",
                        variable=self.var_nmf_pre).pack(anchor="w")
        self.var_nmf_fix = tk.BooleanVar(value=m.irf is not None)
        ttk.Checkbutton(g, text="First time shape fixed to the measured IRF",
                        variable=self.var_nmf_fix).pack(anchor="w")
        self.var_nmf_aw = tk.StringVar(value="0")
        row("Sparsity alpha_W:", self.var_nmf_aw, 0.01)
        self.var_nmf_l1 = tk.StringVar(value="1")
        row("l1_ratio (1 = L1, 0 = L2):", self.var_nmf_l1, 0.1)
        self.var_nmf_fx = tk.StringVar(value=f"{SCATTER_FWHM_X:g}")
        row("Scatter: time FWHM ≤", self.var_nmf_fx, 0.1, unit="x IRF FWHM")
        self.var_nmf_share = tk.StringVar(value=f"{100 * SHARP_SHARE:g}")
        self.var_nmf_lines = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Sharp lines only (keep the emission's broad part)",
                        variable=self.var_nmf_lines).pack(anchor="w")
        row("without: spectrum within ±%g nm ≥" % SHARP_HALF_NM, self.var_nmf_share, 5, unit="%")
        self.var_nmf_lfrac = tk.StringVar(value=f"{100 * LINE_FRAC:g}")
        row("... a line is at least", self.var_nmf_lfrac, 0.1, unit="% of the peak")
        self.var_nmf_rise = tk.StringVar(value=f"{LINE_RISE:g}")
        row("... and its top above the broad level", self.var_nmf_rise, 0.5, unit="x that level")
        self.var_nmf_starts = tk.StringVar(value="3")
        row("Starts (seeds):", self.var_nmf_starts, 1, lo=1)
        ttk.Label(g, text="IRF peak / FWHM and the fit range are the boxes of the global fit's.",
                  style="Val.TLabel", foreground=INK_FAINT, wraplength=px(self.win, 380),
                  justify="left").pack(anchor="w")

    def _on_method(self):
        """Show the settings of the chosen method (the line fit: the global
        fit's and its own, scatter_lfit.py)."""
        nmf = self.nmf_method()
        for gr in self._g_global + [self._g_nmf, self._g_lfit]:
            gr.pack_forget()
        if nmf:
            self._g_nmf.pack(fill="x", pady=(4, 0), before=self._g_range)
        else:
            for gr in self._g_global + ([self._g_lfit] if self.lfit_method() else []):
                gr.pack(fill="x", pady=(4, 0), before=self._g_range)
        self.btn_save.configure(state="disabled")
        self.btn_apply.configure(state="disabled")
        self._last = None

    # -- run -------------------------------------------------------------
    def _nmf_k(self, D):
        v = self.var_nmf_k.get()
        if v != "auto":
            return int(v)
        try:
            n = tres_pca(D)["n_sig"]
        except FitInputError:
            n = 3
        return int(np.clip(n, 2, 6))

    def run_nmf(self):
        m = self.model
        try:
            exc = self._excitation()
            peak, fw = self._irf()
            i0, i1 = self._fit_window()
            aw = read_number(self.var_nmf_aw, "alpha_W")
            l1 = read_number(self.var_nmf_l1, "l1_ratio")
            fx = read_number(self.var_nmf_fx, "The time FWHM limit")
            share = read_number(self.var_nmf_share, "The spectrum share") / 100.0
            starts = int(read_number(self.var_nmf_starts, "The number of starts"))
            lfrac = read_number(self.var_nmf_lfrac, "The line threshold") / 100.0
            rise = read_number(self.var_nmf_rise, "The line rise")
            if aw < 0 or not 0 <= l1 <= 1:
                raise ValueError("alpha_W must be 0 or more and l1_ratio between 0 and 1.")
            if starts < 1:
                raise ValueError("At least one start.")
        except ValueError as exc_:
            messagebox.showwarning("Invalid input", str(exc_), parent=self.win)
            return
        fix = self.var_nmf_fix.get()
        profile = irf_profile_of(m)
        if fix and profile is None:
            messagebox.showwarning("No IRF curve", "Fixing a time shape to the IRF needs the IRF "
                                   "curve (First curve is IRF). Untick it.", parent=self.win)
            return
        D = self._data()[:, i0:i1].copy()
        edges = m.t_edges_record()[i0:i1 + 1].copy()
        k = self._nmf_k(D)
        irf_shape = band_time(edges, peak, fw, profile) if fix else None
        params = dict(fix_irf=fix, alpha_W=aw, l1_ratio=l1, fwhm_x=fx, sharp_min=share,
                      lines_only=self.var_nmf_lines.get(), line_frac=lfrac, line_rise=rise,
                      pre_trigger=self.var_nmf_pre.get(),
                      starts=starts)
        record = {"_rev": m.rev, "_t0": m.t0, "_wls": m.wls.copy(), "_wl_offset": m.wl_offset,
                  "_times": m.times[i0:i1].copy(), "_D": D, "_edges": edges,
                  "_shape": "irf" if profile is not None else "gaussian", "_method": "nmf",
                  "_source": m.phu.get("path", ""), "irf_peak_ps": peak, "irf_fwhm_ps": fw,
                  "excitation_nm": exc, "_params": dict(params, k=k)}
        self._stop.clear()
        threading.Thread(target=self._nmf_worker,
                         args=(D, m.wls.copy(), edges, peak, fw, irf_shape, k, params, record, self._job),
                         daemon=True).start()
        self._started()

    def _nmf_worker(self, D, wls, edges, peak, fw, irf_shape, k, params, record, job):
        try:
            res = nmf_scatter(D, wls, edges, peak, fw, irf_shape, k, stop=self._stop, **params)
            res.update(record)
            res["bands"] = self._nmf_bands(res)
            self._q.put(("done", (res, job)))
        except FitInputError as exc:
            if self._stop.is_set():
                self._q.put(("stopped", job))
            else:
                self._q.put(("error", exc))
        except Exception as exc:               # noqa: BLE001 - surfaced to UI
            self._q.put(("error", exc))

    @staticmethod
    def _nmf_bands(res):
        """The lines of the scatter components as bands, for the labels and
        the decay panel: centre, kind (from the excitation), counts."""
        wls, S = res["_wls"], np.nan_to_num(res["S"])
        out = []
        for j in res["scatter_idx"]:
            c = res["components"][j]
            for x in (c["lines"] or [c["peak_nm"]]):
                if any(abs(x - b["center_nm"]) <= 4.0 for b in out):
                    continue                # the same line in another component
                near = np.abs(wls - x) <= 3.0
                out.append({"center_nm": x, "amp": float(S[near].sum()), "component": j,
                            "kind": band_kind(x, res["excitation_nm"]) if res["excitation_nm"] else "",
                            "fwhm_nm": 0.0})
        return out

    # -- report ----------------------------------------------------------
    def _nmf_quality(self, res):
        """Per line: share of the counts over the pulse (± 1.5 IRF FWHM,
        ± 4 nm) removed; and the share of the counts over the pulse that
        lie 10 nm or more from every line that went with the scatter
        (emission taken away)."""
        D, S = np.nan_to_num(res["D_corr"]), np.nan_to_num(res["S"])
        wls, t = res["_wls"], 0.5 * (res["_edges"][:-1] + res["_edges"][1:])
        P = np.abs(t - res["irf_peak_ps"]) <= 1.5 * res["irf_fwhm_ps"]
        lines = []
        far = np.ones(len(wls), bool)
        for b in res["bands"]:
            near = np.abs(wls - b["center_nm"]) <= 4.0
            tot = D[np.ix_(near, P)].sum()
            lines.append(S[np.ix_(near, P)].sum() / tot if tot > 0 else np.nan)
            far &= np.abs(wls - b["center_nm"]) > 10.0
        tot = D[np.ix_(far, P)].sum()
        away = S[np.ix_(far, P)].sum() / tot if tot > 0 else 0.0
        return lines, away

    def _report_nmf(self, res):
        p = res["_params"]
        sv = res["sv"]
        lines = [f"NMF (Poisson / KL), k = {res['k']}"
                 + (", component 1's time shape = measured IRF" if res["fix_irf"] else "")
                 + f"; alpha_W {p['alpha_W']:g}, l1_ratio {p['l1_ratio']:g}",
                 "pre-trigger mean off: " + (f"{res['pre_n']} delays" if res["pre_n"] else
                                             "no (fewer than 5 delays before the pulse)"
                                             if p["pre_trigger"] else "no (off)"),
                 "singular values / first: " + ", ".join(f"{v / sv[0]:.2g}" for v in sv[:8]),
                 f"{'C':>2} {'time FWHM':>10} {'x IRF':>6} {'sharp':>6} {'peak nm':>8}  scatter",
                 ]
        fw = res["irf_fwhm_ps"]
        for j, c in enumerate(res["components"]):
            mark = "yes" if j in res["scatter_idx"] else "-"
            lines.append(f"{j + 1:>2} {c['fwhm_ps']:9.0f}  {c['fwhm_ps'] / fw:6.2f} {100 * c['sharp']:5.0f}%"
                         f" {c['peak_nm']:8.1f}  {mark}"
                         + ("  lines " + ", ".join(f"{x:.1f}" for x in c["lines"]) if c["lines"] else ""))
        q, away = self._nmf_quality(res)
        ref = self._shift_ref(res)
        lines.append("removed over the pulse (IRF peak ± 1.5 FWHM, line ± 4 nm):")
        for b, r in zip(res["bands"], q):
            shift = f" {raman_shift_cm1(ref, b['center_nm']):6.0f} cm-1" if ref and b["kind"] != "rayleigh" else ""
            lines.append(f"   {b['center_nm']:7.1f} nm {b['kind']:10}{shift}  {100 * r:5.0f} %")
        lines.append(f"taken away 10 nm or more from every line (emission): {100 * away:.1f} % of its "
                     "counts over the pulse")
        best = min(s["deviance"] for s in res["starts"])
        lines.append("starts (seed, deviance over the best, scatter counts, components):")
        for s in res["starts"]:
            lines.append(f"   {s['seed']}  {100 * (s['deviance'] / best - 1):6.2f} %  {s['counts']:10.4g}"
                         f"  {s['n_scatter']}" + ("  <- used" if s["seed"] == res["best_seed"] else ""))
        cnt = [s["counts"] for s in res["starts"]]
        if len(cnt) > 1 and max(cnt) > 0 and (max(cnt) - min(cnt)) > 0.2 * max(cnt):
            lines.append("! the starts disagree on the scatter by more than 20 %: NMF is not unique here")
        if not res["scatter_idx"]:
            lines.append("! no component passed as scatter: loosen the time FWHM or the sharpness limit")
        if not res["lines_only"]:
            lines.append("! Sharp lines only is off: an emission as fast as the IRF goes with the scatter")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", "\n".join(lines))

    # -- figure ------------------------------------------------------------
    def _draw_nmf(self, res):
        """Maps as for the global fit (data after the pre-trigger step), then
        the spectra W (scree inset), the time shapes H and the decay at the
        strongest scatter line."""
        res = dict(res)
        res["_D"] = res["D_corr"]
        self._draw(res, spectrum=False)
        wls, t = res["_wls"], res["_times"]
        for ax in (self.ax_w, self.ax_h):
            ax.set_visible(True)
            ax.clear(); _style_analysis_ax(ax)
        self.ax_spec.set_visible(False)
        for j, c in enumerate(res["components"]):
            col = COMP_COLOURS[j % len(COMP_COLOURS)]
            w = res["W"][:, j]
            top = np.nanmax(w) or 1.0
            is_s = j in res["scatter_idx"]
            self.ax_w.plot(wls, w / top, color=col, lw=1.4 if is_s else 1.0,
                           label=f"C{j + 1}" + (" scatter" if is_s else ""))
            if is_s and res["lines_only"]:
                self.ax_w.fill_between(wls, 0, c["w"] / top if len(c["w"]) == len(wls) else 0,
                                       color=col, alpha=0.25, lw=0)
            self.ax_h.plot(t, res["H"][j], color=col, lw=1.4 if is_s else 1.0)
        self.ax_w.set_title("spectra W (shaded: subtracted lines)", fontsize=9)
        self.ax_w.set_xlabel("Wavelength (nm)", fontsize=8)
        ink_legend(self.ax_w.legend(fontsize=7, facecolor=BG, edgecolor=LINE, loc="upper right"), INK)
        peak = res["irf_peak_ps"] - res["_t0"]
        fw = res["irf_fwhm_ps"]
        self.ax_h.set_xlim(peak - 3 * fw, peak + 12 * fw)
        self.ax_h.set_title("time shapes H", fontsize=9)
        self.ax_h.set_xlabel("Time (ps)", fontsize=8)
        ins = self.ax_h.inset_axes([0.6, 0.5, 0.37, 0.42])
        ins.set_facecolor(BG)
        for sp in ins.spines.values():
            sp.set_color(LINE)
        ins.tick_params(colors=INK_FAINT, labelsize=6, length=2)
        sv = res["sv"][:12]
        ins.semilogy(np.arange(1, len(sv) + 1), sv, "o-", ms=2.5, lw=0.8, color=INK)
        ins.axvline(res["k"], color=PIN, lw=0.8, ls=":")
        ins.set_title("singular values (k dotted)", fontsize=6.5, color=INK_DIM, pad=2)
        self.canvas.draw_idle()

    def _hide_nmf_axes(self):
        for ax in (self.ax_w, self.ax_h):
            ax.clear()
            ax.set_visible(False)
        self.ax_spec.set_visible(True)

    # -- apply -------------------------------------------------------------
    def _apply_nmf(self):
        res, m = self._last, self.model
        if res is None:
            return
        rows = res["rows"]
        wl_rec = res["_wls"][rows] - res["_wl_offset"]
        o = np.argsort(wl_rec)
        tc = 0.5 * (res["_edges"][:-1] + res["_edges"][1:])
        dt = float(np.median(np.diff(res["_edges"])))
        comps = []
        for j in res["scatter_idx"]:
            c = res["components"][j]
            lines = [b["center_nm"] for b in res["bands"] if b["component"] == j]
            comps.append({"kind": "nmf", "center_nm": lines[0] if lines else c["peak_nm"],
                          "lines_nm": lines, "nmf_wl": wl_rec[o], "nmf_w": np.asarray(c["w"])[o],
                          "nmf_t": tc, "nmf_h": np.asarray(res["H"][j]), "nmf_dt": dt,
                          "amp": float(np.asarray(c["w"]).sum() * res["H"][j].sum())})
        if not comps:
            messagebox.showinfo("Nothing to remove", "No component passed as scatter.", parent=self.win)
            return
        m.set_scatter(comps, res["_shape"])
        m.scatter_sub = True
        m.subtract_background()
        res["_rev"] = m.rev
        self.app.redraw(full=True)
        self.app._tell_dialogs()
        self._show_applied()
        self.var_status.set("NMF scatter removed from the map (switch it off under Solvent).")
