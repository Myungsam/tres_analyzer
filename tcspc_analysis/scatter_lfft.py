"""The scatter of a TRES map seen along its wavelength axis (lambda-FFT).

Why it works (ARCHITECTURE.md, section 4.7): at one delay a spectrum is the
sample's emission - broad, tens of nm wide - plus the scatter lines, a few
nm wide. Fourier-transformed along the wavelength axis (k in 1/nm), a line
of FWHM w reaches up to k ~ 1 / w, the emission only to k ~ 1 / its width:
above a cut-off k_c (K_CUT, 0.05 / nm by default; the curve spacing of 2 nm
allows k up to 0.25 / nm) what is left of a spectrum is the scatter, its
lines' edges, and noise. So, delay by delay and without any model of time:

* ``split_sharp`` cuts every spectrum of the map into a smooth part
  (k below k_c) and a sharp part (k above, the scatter seen alone);
* ``band_time_shapes`` fits the bands' line shapes (band_line) to the sharp
  part of each spectrum: each band's counts delay by delay, its time shape.
  Scattered light has to follow the pulse; that shape is compared with the
  one the global fit assumes (the IRF's), and a band that lasts longer than
  the pulse is no scatter;
* ``refit_with_shapes`` takes the scatter out with those measured time
  shapes in place of the IRF's - only for bands strong enough to have one
  (signal-to-noise MIN_SNR) - the amplitudes then solved with the sample's
  emission as fit_scatter does.

What it found on the measured solvents and a sample (2026-12-09): the
Rayleigh line's time shape matches the IRF's (correlation 0.998 - 0.999 at
375 and 405 nm); taken out with that shape it comes out as well as with the
global fit (within 1 %p); at 485 nm the shape is distorted (correlation
0.91 - 0.95) and removal drops 11 - 15 %p. The weak Raman and instrument
lines hold too little above k_c to give a time shape. The global fit stays
the default; this is the check, and the alternative where the scatter does
not follow the IRF.

Nothing here touches Tk. Times in ps of record time, k in 1/nm.
"""
import numpy as np

from .fitting import FitInputError
from .scatter import band_line, band_profile, fit_scatter

K_CUT = 0.05          # 1/nm: an emission band is broader than ~1 / K_CUT
MIN_SNR = 100.0       # a band's time shape is used from this signal-to-noise on
GATE_BEFORE = 3.0     # the time shape is looked for from t_ps - 3 IRF FWHM ...
GATE_AFTER = 4.0      # ... to t_ps + 4 IRF FWHM, or as far as the IRF reaches 1 % of its peak


def _step(wls):
    w = np.asarray(wls, float)
    if w.size < 8:
        raise FitInputError("The map holds fewer than 8 wavelengths.")
    d = np.diff(w)
    step = float(np.median(np.abs(d)))
    if not (step > 0 and np.allclose(np.abs(d), step, rtol=1e-3, atol=1e-6)):
        raise FitInputError("The wavelength FFT needs curves at one spacing.")
    return step


def _filled(D):
    """D with each masked (NaN) row filled in along the wavelength axis by
    straight lines between its unmasked neighbours, and the mask."""
    D = np.asarray(D, float)
    bad = ~np.isfinite(D).all(axis=1)
    if bad.sum() > D.shape[0] - 2:
        raise FitInputError("Fewer than two unmasked curves are left.")
    if not bad.any():
        return D, bad
    x = np.arange(D.shape[0])
    good = ~bad
    out = D.copy()
    for j in range(D.shape[1]):
        out[bad, j] = np.interp(x[bad], x[good], D[good, j])
    return out, bad


def _detrend(Y):
    """Each column minus the straight line between its first and last row:
    the transform treats a spectrum as periodic, and the jump between its
    ends would otherwise reach every k."""
    n = Y.shape[0]
    s = np.arange(n) / max(n - 1, 1)
    s = s.reshape((n,) + (1,) * (Y.ndim - 1))
    return Y - (Y[:1] + (Y[-1:] - Y[:1]) * s)


def k_axis(wls):
    """The k (1/nm) of each point of a wavelength FFT of ``wls``."""
    return np.fft.rfftfreq(np.asarray(wls).size, _step(wls))


def lambda_fft(D, wls):
    """FFT of every spectrum (column) of ``D`` along the wavelength axis,
    ends joined first (_detrend). -> (k (n_k,), |F| (n_k x n_t))."""
    Df, _ = _filled(D)
    return k_axis(wls), np.abs(np.fft.rfft(_detrend(Df), axis=0))


def _high_pass(k, k_cut):
    """1 - exp(-2 (k / k_cut)^2): 86 % passed at k_cut. Its complement is
    a Gaussian blur of the spectrum (sigma 1 / (pi k_cut), 6.4 nm at 0.05 /
    nm), so a strong line leaves only a dip either side of it, no ripple
    along the spectrum as a sharp edge in k would."""
    return 1.0 - np.exp(-2.0 * (np.asarray(k, float) / k_cut) ** 2)


def split_sharp(D, wls, k_cut=K_CUT):
    """(smooth, sharp): each spectrum of ``D`` cut at ``k_cut`` (1/nm,
    _high_pass). The two add up to D; masked rows stay NaN in both."""
    Df, bad = _filled(D)
    k = k_axis(wls)
    if not 0 < k_cut < k[-1]:
        raise FitInputError(f"The cut-off must lie between 0 and {k[-1]:.3g} / nm "
                            "(half the inverse curve spacing).")
    Y = _detrend(Df)
    sharp = np.fft.irfft(np.fft.rfft(Y, axis=0) * _high_pass(k, k_cut)[:, None],
                         n=Y.shape[0], axis=0)
    smooth = Df - sharp
    smooth[bad] = np.nan
    sharp[bad] = np.nan
    return smooth, sharp


def _fwhm(t, y):
    """FWHM of a sampled single peak (straight lines between samples)."""
    i = int(np.argmax(y))
    half = 0.5 * y[i]
    if not half > 0:
        return float("nan")
    lo = i
    while lo > 0 and y[lo] > half:
        lo -= 1
    hi = i
    while hi < y.size - 1 and y[hi] > half:
        hi += 1
    if y[lo] > half or y[hi] > half:
        return float("nan")
    tl = t[lo] + (half - y[lo]) * (t[lo + 1] - t[lo]) / (y[lo + 1] - y[lo])
    th = t[hi - 1] + (half - y[hi - 1]) * (t[hi] - t[hi - 1]) / (y[hi] - y[hi - 1])
    return float(th - tl)


def band_time_shapes(D, wls, t_edges, bands, irf_fwhm_ps, profile=None, *,
                     k_lo=K_CUT, k_hi=None):
    """Each band's counts, delay by delay, from the sharp part of the map.

    Per delay, the band line shapes (band_line at their fitted centres) are
    fitted to the spectrum's transform between ``k_lo`` and ``k_hi`` (None:
    the highest k) - real and imaginary parts, least squares, no model of
    time. -> dict with k_lo, k_hi, n_k and "bands", one dict per band:

    counts   (n_t) the band's counts in each bin (from its line's peak, as
             a band's amp is), err (n_t) their standard error
    snr      counts over the gate / their error. The gate: t_ps - 3 IRF
             FWHM to t_ps + 4 IRF FWHM, or on to where the band's fitted
             profile (band_profile, the IRF's shape) falls below 1 % of its
             peak, if that is later
    w        (n_t) its time shape: counts smoothed over ~0.06 IRF FWHM,
             cut to the gate, kept >= 0, summing to 1
    corr     correlation of w with the fitted profile
    width_ratio  FWHM of w / IRF FWHM;  peak_ps: where w peaks minus t_ps
    late     share of w after t_ps + 2 IRF FWHM, minus the fitted
             profile's (both over the gate)
    """
    from scipy.ndimage import gaussian_filter1d
    Df, _ = _filled(D)
    wls = np.asarray(wls, float)
    t_edges = np.asarray(t_edges, float)
    k = k_axis(wls)
    k_hi = k[-1] if k_hi is None else float(k_hi)
    sel = (k >= k_lo) & (k <= k_hi)
    if not bands:
        raise FitInputError("There is no band to look for.")
    if sel.sum() < 2 * len(bands) + 2:
        raise FitInputError(f"Too few k between {k_lo:g} and {k_hi:g} / nm for "
                            f"{len(bands)} band(s).")
    L = np.column_stack([band_line(wls, b) for b in bands])
    if not (L.max(axis=0) > 0).all():
        raise FitInputError("A band lies outside the map's wavelengths.")
    Lk = np.fft.rfft(_detrend(L), axis=0)[sel]
    Yk = np.fft.rfft(_detrend(Df), axis=0)[sel]
    X = np.vstack([Lk.real, Lk.imag])
    Y = np.vstack([Yk.real, Yk.imag])
    A, *_ = np.linalg.lstsq(X, Y, rcond=None)                   # (n_b, n_t)
    dof = max(X.shape[0] - X.shape[1], 1)
    s2 = ((Y - X @ A) ** 2).sum(axis=0) / dof
    cov = np.linalg.pinv(X.T @ X)
    err = np.sqrt(np.outer(np.clip(np.diag(cov), 0, None), s2))
    tc = 0.5 * (t_edges[:-1] + t_edges[1:])
    dt = float(np.median(np.diff(t_edges)))
    sigma = 0.06 * irf_fwhm_ps / dt
    out = []
    for j, b in enumerate(bands):
        g = band_profile(t_edges, b, profile)
        end = b["t_ps"] + GATE_AFTER * irf_fwhm_ps
        if g.max() > 0:
            end = max(end, float(tc[np.nonzero(g >= 0.01 * g.max())[0][-1]]))
        gate = (tc >= b["t_ps"] - GATE_BEFORE * irf_fwhm_ps) & (tc <= end)
        a = A[j]
        e2 = float((err[j][gate] ** 2).sum())
        snr = float(a[gate].sum() / np.sqrt(e2)) if e2 > 0 else 0.0
        w = gaussian_filter1d(a, sigma) if sigma >= 0.3 else a.copy()
        w = np.where(gate, np.clip(w, 0.0, None), 0.0)
        tot = w.sum()
        info = {"counts": a, "err": err[j], "snr": snr, "w": None, "corr": float("nan"),
                "width_ratio": float("nan"), "peak_ps": float("nan"), "late": float("nan")}
        if tot > 0:
            w = w / tot
            g = np.where(gate, g, 0.0)
            g = g / (g.sum() or 1.0)
            late = tc > b["t_ps"] + 2.0 * irf_fwhm_ps
            info.update(w=w, corr=float(np.corrcoef(w, g)[0, 1]) if w.std() > 0 else float("nan"),
                        width_ratio=_fwhm(tc, w) / irf_fwhm_ps,
                        peak_ps=float(tc[np.argmax(w)] - b["t_ps"]),
                        late=float(w[late].sum() - g[late].sum()))
        out.append(info)
    return {"k_lo": float(k_lo), "k_hi": float(k_hi), "n_k": int(sel.sum()), "bands": out}


def refit_with_shapes(D, wls, t_edges, res, shapes, profile=None, min_snr=MIN_SNR, stop=None):
    """fit_scatter's result ``res`` done again with the measured time shapes
    of ``shapes`` (band_time_shapes) for every band whose snr reaches
    ``min_snr``; the other bands keep the fitted (IRF) profile. Centres,
    widths, times and lifetimes stay as ``res`` found them; the amplitudes
    and the emission's spectra are solved again. A band with a measured
    shape carries it as time_dt / time_w (band_profile), so that it can be
    rebuilt on another binning. -> fit_scatter's dict, plus "lfft_used"
    (one bool per band)."""
    t_edges = np.asarray(t_edges, float)
    bands, used = [], []
    for b, s in zip(res["bands"], shapes["bands"]):
        b = {key: v for key, v in b.items() if not key.startswith("measured_")}
        ok = s["w"] is not None and s["snr"] >= min_snr
        if ok:
            b["time_dt"] = (t_edges - b["t_ps"]).tolist()
            b["time_w"] = s["w"].tolist()
        used.append(ok)
        bands.append(b)
    if not any(used):
        raise FitInputError(f"No band is strong enough (signal-to-noise {min_snr:g}) above "
                            f"k = {shapes['k_lo']:g} / nm to give a time shape.")
    out = fit_scatter(D, wls, t_edges, res["irf_peak_ps"], res["irf_fwhm_ps"], bands,
                      taus=res["taus"], taus_fixed=[True] * len(res["taus"]),
                      has_inf=res["has_inf"], fix_center=True, fix_fwhm=True, fix_t=True,
                      fix_width=True, max_fwhm_nm=res["max_fwhm_nm"], width_tol=res["width_tol"],
                      excitation_nm=res["excitation_nm"], profile=profile,
                      weighting=None if res.get("weighting") in (None, "none") else res["weighting"],
                      stop=stop)
    out["lfft_used"] = used
    return out
