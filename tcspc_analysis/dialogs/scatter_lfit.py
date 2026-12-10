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
removal side by side.

Line shape "free" (scatter_lfft.line_free) takes the line fit's centres
and then assumes no line shape: within +-2 FWHM of each line, the scatter
x >= 0 whose sharp part matches the map's, delay by delay. Apply keeps
it as pieces of a map, one per band (scatter_lfft.map_piece)."""
import numpy as np

import tkinter as tk
from tkinter import messagebox, ttk

from ..scatter import band_line, removal_quality
from ..scatter_lfft import (GATE_AFTER, GATE_BEFORE, K_CUT, MAX_STEP_NM, REFINE_NM, line_fit, line_free,
                            TIE_KINDS, map_piece, sharp_left)
from ..theme import PIN, px
from ..ui import group, spin
from .common import fmt_ps, read_number

LFIT_METHOD = "λ-FFT line fit (bands)"
LINE_SHAPES = ("fitted (band shapes)", "free (no shape assumed)")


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

        step = self._curve_step()
        coarse = step is not None and step > MAX_STEP_NM
        self.var_lf_kc = tk.StringVar(value=f"{K_CUT:g}")
        row("Cut-off k_c:", self.var_lf_kc, 0.01,
            unit="1/nm" + (f", step {step:g} nm" if step is not None and not coarse else ""))
        self.var_lf_ref = tk.StringVar(value=f"{REFINE_NM:g}")
        row("Centres may move by ±", self.var_lf_ref, 0.5, unit="nm (0: fixed)")
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        ttk.Label(fr, text="Line shape:", width=24).pack(side="left")
        self.var_lf_shape = tk.StringVar(value=LINE_SHAPES[0])
        ttk.Combobox(fr, textvariable=self.var_lf_shape, values=LINE_SHAPES, width=22,
                     state="readonly").pack(side="left", padx=(4, 0))
        self.var_lf_tie = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Raman lines follow this map's Rayleigh time shape",
                        variable=self.var_lf_tie).pack(anchor="w")
        # the time range the counts are kept in (0 elsewhere): the map's
        # time axis; by default IRF peak - 3 FWHM ... + 4 FWHM
        t0d, fwd = self._irf_defaults()
        fr = ttk.Frame(g); fr.pack(fill="x", pady=1)
        self.var_lf_gate = tk.BooleanVar(value=False)
        ttk.Checkbutton(fr, text="Only from", variable=self.var_lf_gate).pack(side="left")
        self.var_lf_g0 = tk.StringVar(value=fmt_ps(t0d - GATE_BEFORE * fwd))
        spin(fr, self.var_lf_g0, 10, lo=None, width=8).pack(side="left", padx=(4, 4))
        ttk.Label(fr, text="to").pack(side="left")
        self.var_lf_g1 = tk.StringVar(value=fmt_ps(t0d + GATE_AFTER * fwd))
        spin(fr, self.var_lf_g1, 10, lo=None, width=8).pack(side="left", padx=(4, 4))
        ttk.Label(fr, text="ps (0 elsewhere)").pack(side="left")
        if coarse:              # the bands come from the global fit above
            ttk.Label(g, text=f"Curves {step:g} nm apart: above {MAX_STEP_NM:g} nm this fails - "
                      "use the global fit.", style="Val.TLabel", foreground=PIN,
                      wraplength=px(self.win, 380), justify="left").pack(anchor="w")

    def _curve_step(self):
        w = np.asarray(self.model.wls, float)
        return round(float(np.median(np.abs(np.diff(w)))), 3) if w.size > 1 else None

    def _lfit_params(self):
        """(k_cut, refine_nm, gate, free, tie) from the boxes; gate is False (every
        delay) or (lo, hi) in ps of record time. Raises ValueError."""
        kc = read_number(self.var_lf_kc, "The cut-off k_c")
        ref = read_number(self.var_lf_ref, "How far a centre may move")
        if not kc > 0 or ref < 0:
            raise ValueError("k_c must be above 0 and the centre range 0 or more.")
        gate = False
        if self.var_lf_gate.get():
            lo = read_number(self.var_lf_g0, "The start of the counts' range")
            hi = read_number(self.var_lf_g1, "The end of the counts' range")
            if not hi > lo:
                raise ValueError("The end of the counts' range must be after its start.")
            gate = (lo + self.model.t0, hi + self.model.t0)
        return kc, ref, gate, self.var_lf_shape.get() == LINE_SHAPES[1], self.var_lf_tie.get()

    @staticmethod
    def _lfit_after(res, D, wls, edges, profile, lp):
        """In the worker, after the global fit: the line fit on its bands.
        res["S"] becomes the line fit's scatter; the global fit's stays in
        S_global, its removal in quality."""
        kc, ref, gate, free, tie = lp
        fw = res["irf_fwhm_ps"]
        bands = [b for b in res["bands"] if b["amp"] > 0]
        lf = line_fit(D, wls, edges, bands, fw, profile, k_cut=kc, refine_nm=ref, gate=gate,
                      tie=TIE_KINDS if tie else ())
        lf["bands"] = bands
        maps = {"global": res["S"], "fitted": lf["S"]}
        if free:
            inside = [j for j, x in enumerate(lf["inside"]) if x]
            fr = line_free(D, wls, edges, [bands[j] for j in inside], fw, profile,
                           [lf["centers"][j] for j in inside], k_cut=kc, gate=gate,
                           tied={inside.index(j): lf["a"][j] for j in lf["ties"]})
            lf["free"] = fr
            maps["free"] = fr["S"]
        lf["shape"] = "free" if free else "fitted"
        lf["scores"] = {k: (removal_quality(D, S, res["F"], wls, edges, bands, fw),
                            sharp_left(D, S, wls, edges, bands, fw, kc)) for k, S in maps.items()}
        res["S_global"] = res["S"]
        res["S"] = maps[lf["shape"]]
        res["resid"] = D - res["S"] - res["F"]
        res["lfit"] = lf
        res["_method"] = "lfft"

    def _report_lfit(self, res):
        """The global fit's report, then the line fit's, side by side."""
        self._report(res)
        lf = res["lfit"]

        def pc(x, f="{:5.0f}"):
            return f"{'-':>5}" if x is None else f.format(100 * x)

        keys = [k for k in ("fitted", "free", "global") if k in lf["scores"]]
        lines = ["", f"λ-FFT line fit (k_c {lf['k_cut']:g} / nm, curves {lf['step']:g} nm apart), "
                 f"line shape {lf['shape']} subtracted:",
                 f"{'#':>2} {'kind':10} {'λ (nm)':>8} {'moved':>6} {'r IRF':>6}  removed: "
                 + " ".join(f"{k:>6}" for k in keys) + "  sharp left: " + " ".join(f"{k:>6}" for k in keys)]
        for i, b in enumerate(lf["bands"]):
            rem = " ".join(f"{pc(q[i] and q[i]['removed']):>5}%" for q in (lf["scores"][k][0] for k in keys))
            left = " ".join(f"{pc(x[i]):>5}%" for x in (lf["scores"][k][1] for k in keys))
            lines.append(f"{i + 1:>2} {b.get('kind', ''):10} {lf['centers'][i]:8.2f} {lf['shifts'][i]:+6.1f}"
                         f" {lf['corr'][i]:6.3f}           {rem}              {left}")
        lines.append("removed: as above (against the emission fit); sharp left: what is still sharp "
                     "over the pulse (0 = line gone, above 100 % = taken out too strongly), "
                     "no emission model needed")
        for j, t in lf["ties"].items():
            lines.append(f"band {j + 1} follows band {t['to'] + 1} (Rayleigh): counts = {t['c']:.3g} x "
                         f"Rayleigh(t {-t['dt_ps']:+.0f} ps)^{t['gamma']:g} - its own counts' noise is not "
                         "taken out, so its sharp left is a little higher than untied")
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
        if lf["shape"] == "free":
            # one piece of the map per band: the rows of the free scatter
            # nearest to that band's centre
            S = np.nan_to_num(lf["free"]["S"])
            wls = res["_wls"]
            used = [j for j, x in enumerate(lf["inside"]) if x]
            near = np.argmin(np.abs(wls[:, None] - np.array([lf["centers"][j] for j in used])[None, :]), axis=1)
            for k, j in enumerate(used):
                rows = (near == k) & np.any(S != 0, axis=1)
                if not rows.any():
                    continue
                band = {kk: v for kk, v in lf["bands"][j].items() if not kk.startswith("measured_")}
                band["center_nm"] = lf["centers"][j]
                comps.append(dict(band, source="lfft free", amp=float(S[rows].sum()),
                                  **map_piece(S, wls - off, res["_edges"], rows)))
        for j, b in enumerate([] if lf["shape"] == "free" else lf["bands"]):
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
