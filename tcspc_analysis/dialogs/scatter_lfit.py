"""Part of the Scatter window: Method "lambda-FFT line fit".

The bands come from the global fit, as with Method "global fit"; then each
band's counts are measured delay by delay from the sharp part of the
spectra (scatter_lfft.line_fit: the lines and the map high-passed along the
wavelength axis, an emission broader than ~1 / k_c has no part there), the
centres moved to the least sharp residual, and the full lines times those
counts are what is taken out. No model of the scatter's time shape.

Checked 2026-12-09 (scatter_lfft): better than the global fit on curves
2 nm apart - made-up maps of real toluene scatter plus known emission,
naphophen's Raman line not over-subtracted - and wrong on curves 5 nm
apart; the window warns above MAX_STEP_NM. The report gives both methods'
removal side by side."""
import numpy as np

import tkinter as tk
from tkinter import messagebox, ttk

from ..scatter import band_line, removal_quality
from ..scatter_lfft import K_CUT, MAX_STEP_NM, REFINE_NM, line_fit, sharp_left
from ..theme import INK_FAINT, PIN, px
from ..ui import group, spin
from .common import read_number

LFIT_METHOD = "λ-FFT line fit (bands)"


class _ScatterLFit:
    def lfit_method(self):
        return self.var_method.get() == LFIT_METHOD

    def _build_lfit_group(self, column):
        """The settings of the line fit (shown below the global fit's)."""
        g = self._g_lfit = group(column, "λ-FFT line fit", padding=6)

        def row(label, var, step, unit=""):
            fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
            ttk.Label(fr, text=label, width=24).pack(side="left")
            spin(fr, var, step, lo=0, width=8).pack(side="left", padx=(4, 4))
            ttk.Label(fr, text=unit).pack(side="left")

        self.var_lf_kc = tk.StringVar(value=f"{K_CUT:g}")
        row("Cut-off k_c:", self.var_lf_kc, 0.01, unit="1/nm")
        self.var_lf_ref = tk.StringVar(value=f"{REFINE_NM:g}")
        row("Centres may move by ±", self.var_lf_ref, 0.5, unit="nm (0: fixed)")
        self.var_lf_gate = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Counts only around the pulse (0 elsewhere)",
                        variable=self.var_lf_gate).pack(anchor="w")
        step = self._curve_step()
        text = ("The bands come from the global fit above; their counts are then measured "
                "delay by delay from the sharp part of the spectra.")
        if step is not None:
            text += f" Curves here are {step:g} nm apart"
            text += (f": above {MAX_STEP_NM:g} nm this method fails - use the global fit."
                     if step > MAX_STEP_NM else ".")
        self.var_lf_hint = tk.StringVar(value=text)
        ttk.Label(g, textvariable=self.var_lf_hint, style="Val.TLabel",
                  foreground=PIN if step is not None and step > MAX_STEP_NM else INK_FAINT,
                  wraplength=px(self.win, 380), justify="left").pack(anchor="w")

    def _curve_step(self):
        w = np.asarray(self.model.wls, float)
        return round(float(np.median(np.abs(np.diff(w)))), 3) if w.size > 1 else None

    def _lfit_params(self):
        """(k_cut, refine_nm, gate) from the boxes; raises ValueError."""
        kc = read_number(self.var_lf_kc, "The cut-off k_c")
        ref = read_number(self.var_lf_ref, "How far a centre may move")
        if not kc > 0 or ref < 0:
            raise ValueError("k_c must be above 0 and the centre range 0 or more.")
        return kc, ref, self.var_lf_gate.get()

    @staticmethod
    def _lfit_after(res, D, wls, edges, profile, lp):
        """In the worker, after the global fit: the line fit on its bands.
        res["S"] becomes the line fit's scatter; the global fit's stays in
        S_global, its removal in quality."""
        kc, ref, gate = lp
        bands = [b for b in res["bands"] if b["amp"] > 0]
        lf = line_fit(D, wls, edges, bands, res["irf_fwhm_ps"], profile,
                      k_cut=kc, refine_nm=ref, gate=gate)
        S = lf["S"]
        res["S_global"] = res["S"]
        res["S"] = S
        res["resid"] = D - S - res["F"]
        lf["bands"] = bands
        lf["quality"] = removal_quality(D, S, res["F"], wls, edges, bands, res["irf_fwhm_ps"])
        lf["quality_global"] = removal_quality(D, res["S_global"], res["F"], wls, edges, bands,
                                               res["irf_fwhm_ps"])
        lf["left"] = sharp_left(D, S, wls, edges, bands, res["irf_fwhm_ps"], kc)
        lf["left_global"] = sharp_left(D, res["S_global"], wls, edges, bands, res["irf_fwhm_ps"], kc)
        res["lfit"] = lf
        res["_method"] = "lfft"

    def _report_lfit(self, res):
        """The global fit's report, then the line fit's, side by side."""
        self._report(res)
        lf = res["lfit"]

        def pc(x, f="{:5.0f}"):
            return f"{'-':>5}" if x is None else f.format(100 * x)

        lines = ["", f"λ-FFT line fit (k_c {lf['k_cut']:g} / nm, curves {lf['step']:g} nm apart):",
                 f"{'#':>2} {'kind':10} {'λ (nm)':>8} {'moved':>6} {'r IRF':>6}"
                 f" {'removed: λ-FFT':>14} {'global':>6} {'sharp left: λ-FFT':>17} {'global':>6}"]
        for i, b in enumerate(lf["bands"]):
            q, qg = lf["quality"][i], lf["quality_global"][i]
            lines.append(f"{i + 1:>2} {b.get('kind', ''):10} {lf['centers'][i]:8.2f} {lf['shifts'][i]:+6.1f}"
                         f" {lf['corr'][i]:6.3f} {pc(q and q['removed']):>13}% {pc(qg and qg['removed']):>5}%"
                         f" {pc(lf['left'][i]):>16}% {pc(lf['left_global'][i]):>5}%")
        lines.append("removed: as above (against the emission fit); sharp left: what is still sharp "
                     "over the pulse (0 = line gone, above 100 % = taken out too strongly), "
                     "no emission model needed")
        for w in lf["warnings"]:
            lines.append("! " + w)
        self.txt.insert("end", "\n" + "\n".join(lines))

    def _apply_lfit(self):
        res, m = self._last, self.model
        if res is None:
            return
        lf = res["lfit"]
        off = res["_wl_offset"]
        tc = 0.5 * (res["_edges"][:-1] + res["_edges"][1:])
        dt = float(np.median(np.diff(res["_edges"])))
        comps = []
        for j, b in enumerate(lf["bands"]):
            if not lf["inside"][j] or not np.any(lf["a"][j]):
                continue
            c = lf["centers"][j]
            reach = max(20.0, 4.0 * b.get("fwhm_nm", 5.0))
            x = np.arange(c - reach, c + reach + 1e-9, 0.2)          # map nm, fine
            band = {k: v for k, v in b.items() if not k.startswith("measured_")}
            band["center_nm"] = c
            comps.append(dict(band, source="lfft", nmf_wl=x - off, nmf_w=band_line(x, band),
                              nmf_t=tc, nmf_h=np.asarray(lf["a"][j], float), nmf_dt=dt,
                              amp=float(lf["a"][j].sum())))
        if not comps:
            messagebox.showinfo("Nothing to remove", "No band has counts.", parent=self.win)
            return
        m.set_scatter(comps, res["_shape"])
        m.scatter_sub = True
        m.subtract_background()
        res["_rev"] = m.rev
        self.app.redraw(full=True)
        self.app._tell_dialogs()
        self._show_applied()
        self.var_status.set("λ-FFT line fit scatter removed from the map (switch it off under Solvent).")
