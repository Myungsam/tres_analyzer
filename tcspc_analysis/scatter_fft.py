"""The scatter of a TRES map found through the Fourier transform of its
time axis: how much of each wavelength's counts arrives with the shape of the
excitation pulse, without a model of the sample's lifetimes.

Why it works (ARCHITECTURE.md, section 4.7): scattered light follows the
pulse, so its transform is the IRF's, I(f), which reaches far up in
frequency. The sample's emission is the IRF times an exponential, whose
transform A tau / (1 + i 2 pi f tau) falls as 1 / f once 2 pi f tau >> 1, for
every lifetime alike. Above a few GHz a row of the map is then

    D(f) ~ I(f) [a e^(-i 2 pi f dt) + b1 / (i 2 pi f) + b2 / (i 2 pi f)^2] + J(f)

with a the scatter (counts over all time), b1, b2 the emission's two terms
and J the jump between the row's last and first bin (the transform treats
the row as periodic). a, b1, b2 and J are linear, per wavelength; only the
pulse's time shift dt and its width (IRF FWHM x (1 +/- WIDTH_TOL)) are shared
and found on a grid. The fit stays in D, not D / I(f): Poisson noise is the
same at every frequency of a row (its total counts), so each row's residual
is weighted by 1 / its counts.

On the instruments measured so far (IRF FWHM 240 - 360 ps) the usable band
is only about 1 - 5 GHz, and a(lambda) found this way removes less scatter
than fit_scatter's global fit (the doc's validation, 2026-12-08): it is
meant for finding and labelling the bands, not for taking them out.

Nothing here touches Tk. Times in ps of record time, frequencies in GHz.
"""
import numpy as np

from .fitting import FitInputError
from .scatter import (MAX_BAND_FWHM_NM, WIDTH_TOL, ScatterStopped, band_time,
                      spectrum_bands)

PS_TO_GHZ = 1000.0


def _uniform_step(t_edges):
    d = np.diff(np.asarray(t_edges, float))
    if d.size < 8:
        raise FitInputError("The time range holds fewer than 8 bins: widen it.")
    step = float(np.median(d))
    if not np.allclose(d, step, rtol=1e-6, atol=1e-9):
        raise FitInputError("The FFT needs bins of one width.")
    return step


def _pulse_decays(edges, t_ps, width_ps, profile, taus):
    """Exponential decays (one column per tau, inf: a step) started by the
    pulse at ``t_ps`` with FWHM ``width_ps`` (band_time's shape), as counts
    per bin between ``edges``: the emission under that same pulse, so that it
    moves and stretches with it. Computed on bins 8 x finer, then summed."""
    dt = float(edges[1] - edges[0])
    res = dt / 8.0
    fine = edges[0] + np.arange(int(round((edges[-1] - edges[0]) / res)) + 1) * res
    pdf = band_time(fine, t_ps, width_ps, profile)
    n = pdf.size
    size = 1 << int(np.ceil(np.log2(2 * n)))
    Pf = np.fft.rfft(pdf, size)
    k = np.arange(n) * res
    cols = []
    for tau in taus:
        kern = np.ones(n) if np.isinf(tau) else np.exp(-k / tau)
        h = np.fft.irfft(Pf * np.fft.rfft(kern, size), size)[:n]
        cum = np.concatenate(([0.0], np.cumsum(h)))
        cols.append(np.diff(np.interp(edges, fine, cum)))
    return np.column_stack(cols)


def scatter_index(D, t_edges, irf_peak_ps, irf_fwhm_ps, profile=None, *,
                  tau_min_ps=None, f_lo_ghz=None, f_hi_rel=0.01, t_shift_ps=None,
                  width_tol=WIDTH_TOL, stop=None):
    """How much of each row of ``D`` has the time shape of the pulse.

    D          (n_w x n_t) counts on uniform bins ``t_edges`` (n_t + 1, ps);
               NaN rows (masked curves) come back NaN
    profile    scatter.IRFProfile (the measured IRF) or None (a Gaussian)
    tau_min_ps the shortest emission lifetime told apart from scatter
               (default: one IRF FWHM). The band starts at f_lo = 1 /
               (pi tau_min), where 2 pi f tau_min = 2.
    f_lo_ghz   that start, given directly
    f_hi_rel   the band ends where |I(f)| falls below this share of I(0)
    t_shift_ps the pulse may sit this far from irf_peak_ps (default 0.5 FWHM)

    -> dict: amp (n_w, counts over all time of the pulse-shaped part, the
    'scatter index' spectrum), amp_err (its 1-sigma counting noise), share (amp / the row's counts), t_ps and
    width_ps of the pulse that fits best, f_lo_ghz, f_hi_ghz, n_freq (the
    frequencies used), freqs_ghz (all of them), residual (n_w, the fit's
    weighted residual per row: about 1 when only noise is left).
    """
    D = np.asarray(D, float)
    edges = np.asarray(t_edges, float)
    dt = _uniform_step(edges)
    if D.ndim != 2 or D.shape[1] != edges.size - 1:
        raise FitInputError("The map and its time bins do not match.")
    fw = float(irf_fwhm_ps)
    if not fw > 0:
        raise FitInputError("The IRF FWHM must be above 0 ps.")
    tau_min = float(tau_min_ps) if tau_min_ps else fw
    shift = 0.5 * fw if t_shift_ps is None else abs(float(t_shift_ps))
    rows = np.isfinite(D).all(axis=1)
    X = np.where(rows[:, None], D, 0.0)
    n = X.shape[1]
    f = np.fft.rfftfreq(n, dt)                      # 1 / ps
    Dk = np.fft.rfft(X, axis=1)
    N = np.clip(X, 0, None).sum(axis=1) + 1.0       # Poisson variance of each row's bins
    G0 = np.fft.rfft(band_time(edges, irf_peak_ps, fw, profile))
    if not abs(G0[0]) >= 0.5:
        raise FitInputError("The pulse (IRF peak and FWHM) is not inside the time range: widen it.")
    f_lo = (f_lo_ghz / PS_TO_GHZ) if f_lo_ghz else 1.0 / (np.pi * tau_min)
    band = (f >= f_lo) & (np.abs(G0) >= f_hi_rel * abs(G0[0]))
    band[0] = False
    nf = int(band.sum())
    if nf < 4:
        raise FitInputError(
            f"Only {nf} frequencies lie between {f_lo * PS_TO_GHZ:.2g} GHz and where the IRF's "
            "spectrum ends: the IRF is too wide for this BIN, or the time range too short. "
            "Lower BIN or widen the range.")
    w = 2 * np.pi * f[band]
    J = 1.0 / (1.0 - np.exp(-1j * w * dt))          # the wrap-around jump
    Y = np.vstack([Dk[:, band].real.T, Dk[:, band].imag.T])[:, rows]
    Nr = N[rows]

    # the emission: a step and one slow decay, started by the same pulse;
    # every lifetime long against 1 / f is a mix of the two up there
    taus = (np.inf, 0.25 * (edges[-1] - edges[0]))

    def solve(t_ps, width):
        P = np.fft.rfft(band_time(edges, t_ps, width, profile))[band]
        Ef = np.fft.rfft(_pulse_decays(edges, t_ps, width, profile, taus), axis=0)[band]
        cols = [P, Ef[:, 0], Ef[:, 1], J]
        B = np.column_stack(cols)
        scale = np.abs(B).max(axis=0)
        scale[scale == 0] = 1.0
        B = B / scale
        Br = np.vstack([B.real, B.imag])
        c, *_ = np.linalg.lstsq(Br, Y, rcond=None)
        R = Y - Br @ c
        r2 = (R ** 2).sum(axis=0) / Nr
        # the noise of a: each real / imaginary part of a bin varies by N / 2
        c00 = float(np.linalg.pinv(Br.T @ Br)[0, 0])
        err = np.sqrt(c00 * Nr / 2.0) / scale[0]
        return float(r2.sum()), (c[0] / scale[0], err), r2

    lo_w, hi_w = 1.0 - width_tol, 1.0 + width_tol
    best = None

    def scan(ts, ws):
        nonlocal best
        for s in ws:
            for t in ts:
                if stop is not None and stop.is_set():
                    raise ScatterStopped()
                cost, a, r2 = solve(irf_peak_ps + t, fw * s)
                if best is None or cost < best[0]:
                    best = (cost, t, s, a, r2)

    step_t = max(fw / 20.0, dt / 4.0)
    step_w = max(width_tol / 5.0, 1e-3)
    scan(np.arange(-shift, shift + 0.5 * step_t, step_t) if shift > 0 else [0.0],
         np.arange(lo_w, hi_w + 0.5 * step_w, step_w) if width_tol > 0 else [1.0])
    t1, s1 = best[1], best[2]
    scan(np.clip(t1 + np.arange(-2, 2.5, 0.5) * step_t / 2, -shift, shift),
         np.clip(s1 + np.arange(-2, 2.5, 0.5) * step_w / 2, lo_w, hi_w))
    _, t_best, s_best, (a, a_err), r2 = best
    amp = np.full(D.shape[0], np.nan)
    amp[rows] = a
    amp_err = np.full(D.shape[0], np.nan)
    amp_err[rows] = a_err
    resid = np.full(D.shape[0], np.nan)
    resid[rows] = r2 / (2 * nf)
    total = np.full(D.shape[0], np.nan)
    total[rows] = X[rows].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        share = np.where(total > 0, amp / total, np.nan)
    fb = f[band]
    return {"amp": amp, "amp_err": amp_err, "share": share, "t_ps": float(irf_peak_ps + t_best),
            "width_ps": float(fw * s_best), "f_lo_ghz": float(fb.min() * PS_TO_GHZ),
            "f_hi_ghz": float(fb.max() * PS_TO_GHZ), "n_freq": nf,
            "freqs_ghz": f * PS_TO_GHZ, "residual": resid}


def detect_bands_fft(D, wls, t_edges, irf_peak_ps, irf_fwhm_ps, profile=None, n_max=3,
                     excitation_nm=None, max_fwhm_nm=MAX_BAND_FWHM_NM, min_rel=0.002,
                     min_sigma=5.0, **kw):
    """Starting bands from the scatter index (scatter_index's amp) instead of
    the prompt spectrum: its peaks at least ``min_sigma`` times their own
    counting noise high. -> (bands, the scatter_index result)"""
    idx = scatter_index(D, t_edges, irf_peak_ps, irf_fwhm_ps, profile, **kw)
    bands = spectrum_bands(idx["amp"], wls, idx["t_ps"], idx["width_ps"], n_max=n_max,
                           excitation_nm=excitation_nm, max_fwhm_nm=max_fwhm_nm,
                           min_rel=min_rel, err=min_sigma * idx["amp_err"])
    return bands, idx
