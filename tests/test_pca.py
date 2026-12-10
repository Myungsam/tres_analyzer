"""The PCA and NMF views' numbers (tcspc_analysis/pca.py, nmf.py), on
made-up maps with a known number of spectra and Poisson noise: no Tk
window, no measurement file. (The views themselves are checked in
test_scatter.py SC-7.)"""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
from tcspc_analysis.fitting import FitInputError  # noqa: E402
from tcspc_analysis.nmf import component_map, deviance, nmf_scatter, sharp_lines, tres_nmf  # noqa: E402
from tcspc_analysis.pca import tres_pca  # noqa: E402

fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


rng = np.random.default_rng(0)
wl = np.linspace(400, 700, 151)
t = np.arange(1000) * 16.0
spec = [np.exp(-0.5 * ((wl - 480) / 30) ** 2), np.exp(-0.5 * ((wl - 560) / 40) ** 2),
        np.exp(-0.5 * ((wl - 620) / 20) ** 2)]
dec = [500 * np.exp(-t / 1500), 300 * np.exp(-t / 6000), 200 * np.exp(-t / 400)]


def made(n):
    M = sum(np.outer(spec[j], dec[j]) for j in range(n)) + 2.0
    return rng.poisson(M).astype(float)


for n in (1, 2, 3):
    r = tres_pca(made(n))
    check(f"PCA-{n} {n} spectra + Poisson noise -> {n} above the noise", r["n_sig"] == n,
          (r["n_sig"], np.round(r["sv"][:5] / r["edge"], 2)))
r = tres_pca(made(2))
check("PCA-4 the first loading is the brighter spectrum (sign: peak positive)",
      abs(wl[np.nanargmax(r["loadings"][0])] - 480) < 15 and np.nanmax(r["loadings"][0]) > 0)
check("PCA-5 explained shares add up to 1", abs(r["explained"].sum() - 1) < 1e-9)
M = made(2)
r = tres_pca(M, k_max=200)
back = (r["scores"] @ r["loadings"]) * r["scale"] + r["mean"]
check("PCA-6 reconstruction from every component is exact", np.allclose(back.T, M), np.abs(back.T - M).max())
M2 = M.copy()
M2[10:15] = np.nan
M2[:, 3] = np.nan
r2 = tres_pca(M2)
check("PCA-7 masked wavelengths and a NaN delay are left out, NaN in the result",
      np.isnan(r2["loadings"][:, 10:15]).all() and np.isnan(r2["scores"][3]).all()
      and r2["n_sig"] == 2 and len(r2["rows"]) == 146)
check("PCA-8 the same map gives the same noise edge", tres_pca(M)["edge"] == tres_pca(M)["edge"])
check("PCA-9 'none' scaling: no edge, no count", tres_pca(M, scale="none")["n_sig"] is None)
try:
    tres_pca(np.ones((1, 10)))
    ok = False
except FitInputError:
    ok = True
check("PCA-10 one wavelength -> FitInputError", ok)
# counts given apart from the map (after a background is taken off)
r3 = tres_pca(M - 2.0, counts=M)
check("PCA-11 a map with its background off, counts given: same count", r3["n_sig"] == 2)


# -- NMF --------------------------------------------------------------------
M1 = rng.poisson(np.outer(500 * spec[0], np.exp(-t / 1500)) + 1.0).astype(float)
n1 = tres_nmf(M1, 1)
check("NMF-1 one spectrum: the component is that spectrum, all starts agree",
      np.corrcoef(n1["W"][:, 0], spec[0])[0, 1] > 0.99 and n1["agree"][0] > 0.99, n1["agree"])
M2 = made(2)
n2 = tres_nmf(M2, 2)
truth = np.outer(spec[0], dec[0]) + np.outer(spec[1], dec[1]) + 2.0
n2b = tres_nmf(M2, 3)                  # two spectra and the flat background: rank 3
check("NMF-2 two spectra + background, k = 3: fits as well as the truth (deviance within 1 %)",
      n2b["deviance"] <= 1.01 * deviance(M2, truth), (n2b["deviance"], deviance(M2, truth)))
check("NMF-3 every factor >= 0, time shapes peak at 1",
      (np.nan_to_num(n2["W"]) >= 0).all() and (n2["H"] >= 0).all() and np.allclose(n2["H"].max(axis=1), 1.0))
check("NMF-4 the delays are summed down to at most 1000 (1000 here: none)",
      n2["bin"] == 1 and len(n2["t_index"]) == 1000)
n3 = tres_nmf(np.hstack([M2, M2]), 2)
check("NMF-5 2000 delays are summed in pairs, the time index is each pair's mean",
      n3["bin"] == 2 and n3["H"].shape[1] == 1000 and n3["t_index"][0] == 0.5)
check("NMF-6 every start is kept and matched to the best (its own correlation 1)",
      len(n2["runs"]) == 4 and all(abs(c - 1) < 1e-9 for r in n2["runs"] if r["seed"] == n2["best_seed"]
                                    for c in r["corr"]))
n4 = tres_nmf(M2b := np.where(np.arange(151)[:, None] < 5, np.nan, M2), 2)
check("NMF-7 masked wavelengths are left out (NaN in the spectra)",
      np.isnan(n4["W"][:5]).all() and np.isfinite(n4["W"][5:]).all() and len(n4["rows"]) == 146)
check("NMF-8 shares of the counts add up to 1", abs(n2["share"].sum() - 1) < 1e-9)
try:
    tres_nmf(M2, 0)
    ok = False
except FitInputError:
    ok = True
check("NMF-9 k = 0 -> FitInputError", ok)

# -- NMF as a scatter removal (the Scatter window's Method: NMF) --------------
# two narrow lines with the pulse's time shape on a slow broad emission
edges = np.arange(1201) * 8.0                       # ps
tcs = 0.5 * (edges[:-1] + edges[1:])
pk, fw = 3000.0, 300.0
pulse = np.exp(-0.5 * ((tcs - pk) / (fw / 2.3548)) ** 2)
line = 4000 * np.exp(-0.5 * ((wl - 420) / 2.0) ** 2) + 800 * np.exp(-0.5 * ((wl - 470) / 2.5) ** 2)
emi = np.outer(300 * spec[1], np.where(tcs >= pk, np.exp(-(tcs - pk) / 2000.0), 0.0)
               * (1 - np.exp(-np.clip(tcs - pk + 300, 0, None) / 150.0)))
S_true = np.outer(line, pulse)
Dsc = rng.poisson(S_true + emi + 3.0).astype(float)
r = nmf_scatter(Dsc, wl, edges, pk, fw, pulse, 3, starts=2)
P = np.abs(tcs - pk) <= 1.5 * fw
L = np.abs(wl - 420) <= 4
far = (np.abs(wl - 420) > 10) & (np.abs(wl - 470) > 10)
rem = np.nansum(r["S"][np.ix_(L, P)]) / S_true[np.ix_(L, P)].sum()
loss = np.nansum(r["S"][np.ix_(far, P)]) / emi[np.ix_(far, P)].sum()
check("NMF-10 Method NMF: the 420 nm line found and 80-120 % of it removed", 0.8 <= rem <= 1.2
      and any(abs(x - 420) <= 2 for c in r["components"] for x in c["lines"]), (rem, [c["lines"] for c in r["components"]]))
check("NMF-11 ... and under 3 % of the broad emission over the pulse goes with it", loss < 0.03, loss)
check("NMF-12 the pre-trigger mean came off (delays before peak - 3 FWHM)", r["pre_n"] == int((tcs < pk - 900).sum()))
check("NMF-13 a broad spectrum has no sharp lines", not sharp_lines(300 * spec[1], wl).any())
comp = {"nmf_wl": wl, "nmf_w": np.ones_like(wl), "nmf_t": tcs, "nmf_h": pulse, "nmf_dt": 8.0}
same = component_map(comp, wl, edges)
twice = component_map(comp, wl, edges[::2])
check("NMF-14 a stored component rebuilt on its own grid, and on bins twice as wide (counts kept)",
      np.allclose(same, np.outer(np.ones_like(wl), pulse))
      and abs(twice.sum() / same.sum() - 1) < 0.01, twice.sum() / same.sum())

print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAIL'}")
sys.exit(1 if fails else 0)
