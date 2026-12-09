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
from tcspc_analysis.nmf import deviance, tres_nmf  # noqa: E402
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

print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAIL'}")
sys.exit(1 if fails else 0)
