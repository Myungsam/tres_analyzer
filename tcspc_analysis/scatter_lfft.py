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
  IRF's, and a band that lasts longer than the pulse is no scatter.

band_time_shapes is for looking (the FFT view in the main window): on the
measured solvents and a sample (2026-12-09) the Rayleigh line's time shape
matched the IRF's (correlation 0.998 - 0.999 at 375 and 405 nm), but
removal with those smoothed shapes was no better than the global fit.

* ``line_fit`` takes the scatter out (Scatter window, Method "lambda-FFT
  line fit"): the bands' line shapes, high-passed the same way, fitted by
  least squares to the sharp part of every spectrum at once - each band's
  counts delay by delay, a(t), with no model of time - their centres moved
  together to the least sharp residual, and the full lines times a(t)
  subtracted. Checked 2026-12-09 on maps of real toluene scatter plus known
  emission: instrument line 89 %, Rayleigh 88 - 92 %, Raman 74 - 83 %
  recovered, no emission lost (global fit 77 / 91 / 38 - 81 %); on
  naphophen (2 nm curves) the Raman line was not over-subtracted (global
  fit 151 %). It fails on a 5 nm grid (Salophen: the lines are 2 - 3 curves
  wide, too little is left above k_c) and where the emission has
  structure of 12 nm or narrower next to a line; MAX_STEP_NM warns.
* ``line_free`` (Line shape "free") assumes no line shape: within +-2
  FWHM of each line a line x >= 0 is solved delay by delay (NNLS, a little
  curvature penalty) whose sharp part matches the map's - the peak and the
  dips either side of it. The dips outside the window fix x's area. Checked
  on the same maps: Rayleigh 98.6 % recovered (line_fit 90.7 %), Raman
  78 - 89 % (75 - 82 %); sharp part left on naphophen 2 / 1 / 34 %, on
  toluene 2 / 1 / 5 % (line_fit 13 / 8 / 27 and 8 / 10 / 12 %), the
  cleaned spectrum never below 0. It fails on 5 nm curves too.

Nothing here touches Tk. Times in ps of record time, k in 1/nm.
"""
import numpy as np

from .fitting import FitInputError
from .scatter import band_line, band_time

K_CUT = 0.05          # 1/nm: an emission band is broader than ~1 / K_CUT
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
             profile (band_time, the IRF's shape) falls below 1 % of its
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
        g = band_time(t_edges, b["t_ps"], b["width_ps"], profile)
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



TIE_KINDS = ("raman",)  # line_fit / line_free: these follow the Rayleigh line's time shape
TIE_DT = 0.5           # ... moved in time by up to this many IRF FWHM
TIE_GAMMA = tuple(np.round(np.arange(0.6, 1.001, 0.025), 3))   # ... and raised to one of these powers


MAX_STEP_NM = 3.0     # line_fit warns on a coarser curve spacing
REFINE_NM = 1.5       # line_fit moves each centre by up to this much ...
REFINE_STEP_NM = 0.1  # ... in steps of this, two passes over the bands


def _line_matrix(wls, bands, shifts):
    return np.column_stack([band_line(wls, dict(b, center_nm=b["center_nm"] + d))
                            for b, d in zip(bands, shifts)])


def line_fit(D, wls, t_edges, bands, irf_fwhm_ps, profile=None, *,
             k_cut=K_CUT, refine_nm=REFINE_NM, step_nm=REFINE_STEP_NM, gate=True, tie=TIE_KINDS,
             stop=None):
    """The scatter of ``bands`` measured from the sharp part of the map.

    D        (n_w x n_t) counts, background off; NaN rows (masked) left out
    bands    fitted bands (fit_scatter): center_nm, fwhm_nm, line shape,
             t_ps, width_ps
    The bands' lines (band_line, peak 1) and the map are high-passed alike
    (split_sharp at ``k_cut``); a = lstsq(lines_sharp, map_sharp) gives every
    band's counts at its line peak, delay by delay. With ``refine_nm`` > 0
    each centre is moved, one band at a time and twice over, to the shift
    (steps of ``step_nm``) that leaves the least sharp residual. With
    ``gate`` a(t) is 0 outside t_ps - 3 IRF FWHM ... the later of t_ps + 4
    IRF FWHM and where the band's fitted profile falls below 1 % of its peak
    (only noise is there); ``gate`` = (lo, hi), ps of record time: 0
    outside that range, for every band. With ``tie`` (band kinds, default
    Raman) a band of those kinds follows the strongest Rayleigh band of the
    same map: a(t) = c x a_Rayleigh(t - dt)^gamma, c, dt (within +-TIE_DT
    IRF FWHM) and gamma fitted to the sharp part of the whole map
    (_tie_to_rayleigh, _fit_c_dt).
    A weak line's own a(t) is mostly noise; the Rayleigh line's is measured
    with thousands of times the counts. -> dict:

    S (n_w x n_t) the scatter, NaN on masked rows;  a (n_b x n_t), 0 for a
    band outside the map (inside: per band);
    lines (n_w x n_b);  shifts (nm, per band);  centers (nm);
    corr (per band: a(t) against its fitted profile over the gate);
    ties {band index: {"to": Rayleigh band index, "c", "dt_ps", "gamma"}};
    step (curve spacing, nm);  k_cut;  warnings
    """
    D = np.asarray(D, float)
    wls = np.asarray(wls, float)
    t_edges = np.asarray(t_edges, float)
    if not bands:
        raise FitInputError("There is no band to fit.")
    step = _step(wls)
    _, Y = split_sharp(D, wls, k_cut)
    rows = np.isfinite(Y).all(axis=1)
    Y = Y[rows]
    shifts = [0.0] * len(bands)

    inside = _line_matrix(wls, bands, shifts).max(axis=0) > 0
    if not inside.any():
        raise FitInputError("No band lies within the map's wavelengths.")
    use = [j for j in range(len(bands)) if inside[j]]

    def sharp_lines(sh):
        L = _line_matrix(wls, bands, sh)
        return L, _detrend_high(L[:, use], wls, k_cut)[rows]

    def residual(sh):
        _, A = sharp_lines(sh)
        a, *_ = np.linalg.lstsq(A, Y, rcond=None)
        return float(((Y - A @ a) ** 2).sum())

    if refine_nm > 0 and step_nm > 0:
        grid = np.arange(-refine_nm, refine_nm + 1e-9, step_nm)
        for _ in range(2):
            for j in use:
                if stop is not None and stop.is_set():
                    raise FitInputError("Stopped.")
                best = None
                for d in grid:
                    sh = list(shifts); sh[j] = float(d)
                    r = residual(sh)
                    if best is None or r < best[0]:
                        best = (r, float(d))
                shifts[j] = best[1]
    L, A = sharp_lines(shifts)
    a = np.zeros((len(bands), D.shape[1]))
    a[use] = np.linalg.lstsq(A, Y, rcond=None)[0]                   # (n_b, n_t)
    tc = 0.5 * (t_edges[:-1] + t_edges[1:])
    ties = {}
    if tie:
        a, ties = _tie_to_rayleigh(a, A, Y, use, bands, tc, irf_fwhm_ps, tie)
    corr = []
    for j, b in enumerate(bands):
        g = band_time(t_edges, b["t_ps"], b["width_ps"], profile)
        end = b["t_ps"] + GATE_AFTER * irf_fwhm_ps
        if g.max() > 0:
            end = max(end, float(tc[np.nonzero(g >= 0.01 * g.max())[0][-1]]))
        on = (tc >= b["t_ps"] - GATE_BEFORE * irf_fwhm_ps) & (tc <= end)
        if isinstance(gate, (tuple, list)):
            a[j, ~((tc >= gate[0]) & (tc <= gate[1]))] = 0.0
        elif gate:
            a[j, ~on] = 0.0
        if not inside[j]:
            corr.append(float("nan"))
            continue
        x, y = a[j, on], g[on]
        corr.append(float(np.corrcoef(x, y)[0, 1]) if on.sum() > 2 and x.std() > 0 and y.std() > 0
                    else float("nan"))
    S = L @ a
    S[~np.isfinite(D).all(axis=1)] = np.nan
    warnings = []
    if step > MAX_STEP_NM:
        warnings.append(f"the curves are {step:g} nm apart: a scatter line is only a few curves wide "
                        f"and too little of it is left above k_c; above {MAX_STEP_NM:g} nm this method "
                        "was found to fail - use the global fit")
    for j, b in enumerate(bands):
        if not inside[j]:
            warnings.append(f"band {j + 1} ({b['center_nm']:.1f} nm) lies outside the map: left out")
            continue
        if refine_nm > 0 and abs(shifts[j]) >= refine_nm - 1e-9:
            warnings.append(f"band {j + 1} ({b['center_nm']:.1f} nm): the centre moved to its limit "
                            f"({shifts[j]:+.1f} nm)")
        if not corr[j] >= 0.9:
            warnings.append(f"band {j + 1} ({b['center_nm']:.1f} nm): its counts a(t) do not follow the "
                            f"pulse (correlation {corr[j]:.2f}) - not a scatter line, or too weak")
    shifts = [round(d, 2) for d in shifts]
    return {"S": S, "a": a, "lines": L, "shifts": shifts, "inside": [bool(x) for x in inside], "ties": ties,
            "centers": [b["center_nm"] + d for b, d in zip(bands, shifts)],
            "corr": corr, "step": step, "k_cut": float(k_cut), "warnings": warnings}


def _delayed(x, tc, dt):
    """x(t - dt) on the bin centres tc (straight lines between bins, 0 outside)."""
    return np.interp(tc - dt, tc, x, left=0.0, right=0.0)


def _rayleigh_of(bands, a_or_use, kinds):
    """(index of the strongest Rayleigh band among ``a_or_use``, indices of
    the bands of ``kinds``) or (None, [])."""
    ray = [j for j in a_or_use if bands[j].get("kind") == "rayleigh"]
    if not ray:
        return None, []
    r = max(ray, key=lambda j: bands[j].get("amp", 0.0))
    return r, [j for j in a_or_use if j != r and bands[j].get("kind") in kinds]


def _shaped(ref, tc, gamma, dt):
    """max(ref, 0) ** gamma, moved by dt."""
    return _delayed(np.clip(ref, 0.0, None) ** gamma, tc, dt)


def _fit_c_dt(resid, col, ref, tc, irf_fwhm_ps):
    """c, dt, gamma minimising |resid - c col (x) ref(t - dt)^gamma|^2 (col: a
    line's sharp part, resid: the sharp map less every other line). gamma
    (TIE_GAMMA) because the Rayleigh line's own pulse is flattened at its
    peak: on the toluene 405 nm solvent the Raman counts over the Rayleigh
    counts were 0.009 at the Rayleigh peak and 0.014 - 0.027 on its sides,
    and ref^0.85 followed the Raman line 3 x closer than ref (left 0.33 %
    of its counts squared, against 0.94 %; a Gaussian blur of ref: 0.60 %).
    dt on a grid of 1/50 IRF FWHM (at least one bin) within +-TIE_DT IRF
    FWHM."""
    proj = col @ resid / float(col @ col)          # the line's own counts per delay
    step = max(float(np.median(np.diff(tc))), irf_fwhm_ps / 50.0)
    best = (0.0, 0.0, 1.0, -1.0)
    for gamma in TIE_GAMMA:
        for dt in np.arange(-TIE_DT * irf_fwhm_ps, TIE_DT * irf_fwhm_ps + 1e-9, step):
            x = _shaped(ref, tc, gamma, dt)
            xx = float(x @ x)
            if xx <= 0:
                continue
            c = float(proj @ x) / xx
            gain = c * c * xx                       # what the fit takes out of |resid|^2 / |col|^2
            if gain > best[3]:
                best = (c, float(dt), float(gamma), gain)
    return best[:3]


def _tie_to_rayleigh(a, A, Y, use, bands, tc, irf_fwhm_ps, kinds):
    """line_fit: the bands of ``kinds`` re-fitted as c x a_Rayleigh(t - dt),
    then the other bands again with those fixed (twice round)."""
    r, tied = _rayleigh_of(bands, use, kinds)
    if r is None or not tied:
        return a, {}
    col = {j: A[:, use.index(j)] for j in use}
    free = [j for j in use if j not in tied]
    Af = np.column_stack([col[j] for j in free])
    ties = {}
    for _ in range(2):
        for j in tied:
            others = sum(np.outer(col[k], a[k]) for k in use if k != j)
            c, dt, gamma = _fit_c_dt(Y - others, col[j], a[r], tc, irf_fwhm_ps)
            ties[j] = {"to": r, "c": c, "dt_ps": dt, "gamma": gamma}
            a[j] = c * _shaped(a[r], tc, gamma, dt)
        rest = Y - sum(np.outer(col[j], a[j]) for j in tied)
        a[free] = np.linalg.lstsq(Af, rest, rcond=None)[0]
    for j in tied:                                  # follow the final Rayleigh counts
        a[j] = ties[j]["c"] * _shaped(a[r], tc, ties[j]["gamma"], ties[j]["dt_ps"])
    bad = [j for j in tied if not ties[j]["c"] > 0]
    if bad:                                         # no such line here: its own a(t) again
        for j in bad:
            del ties[j]
        a[use] = np.linalg.lstsq(A, Y, rcond=None)[0]
        for j in ties:
            a[j] = ties[j]["c"] * _shaped(a[r], tc, ties[j]["gamma"], ties[j]["dt_ps"])
    return a, ties


def _detrend_high(L, wls, k_cut):
    """The sharp part of line shapes (split_sharp without the NaN handling)."""
    k = k_axis(wls)
    Y = _detrend(np.asarray(L, float))
    return np.fft.irfft(np.fft.rfft(Y, axis=0) * _high_pass(k, k_cut)[:, None], n=Y.shape[0], axis=0)


def sharp_left(D, S, wls, t_edges, bands, irf_fwhm_ps, k_cut=K_CUT):
    """Per band, how much of the map's sharp part (split_sharp) is still
    there after S is taken away: sqrt(sum sharp(D - S)^2 / sum sharp(D)^2)
    over the band's cells - within max(4 nm, its FWHM) of the centre and
    1.5 IRF FWHM of its time. Needs no model of the emission (an emission
    broader than ~1 / k_cut has no sharp part): 0 is a line fully taken
    out, ~ noise its floor, and above 1 a line taken out too strongly.
    None for a band with no cells."""
    _, s0 = split_sharp(D, wls, k_cut)
    _, s1 = split_sharp(np.asarray(D, float) - np.nan_to_num(S), wls, k_cut)
    wls = np.asarray(wls, float)
    tc = 0.5 * (np.asarray(t_edges[:-1]) + np.asarray(t_edges[1:]))
    out = []
    for b in bands:
        r = np.isfinite(s0).all(axis=1) & (np.abs(wls - b["center_nm"]) <= max(4.0, b.get("fwhm_nm", 4.0)))
        t = np.abs(tc - b["t_ps"]) <= 1.5 * irf_fwhm_ps
        den = float((s0[np.ix_(r, t)] ** 2).sum()) if r.any() and t.any() else 0.0
        out.append(float(np.sqrt((s1[np.ix_(r, t)] ** 2).sum() / den)) if den > 0 else None)
    return out


FREE_HALF = 2.0       # line_free: the window is +- this many FWHM ...
FREE_MIN_HALF = 4.0   # ... and at least +- this many nm
FREE_MU = 1e-2        # curvature penalty, against the largest singular value of the high-pass


def _gate_of(t_edges, band, irf_fwhm_ps, profile):
    tc = 0.5 * (t_edges[:-1] + t_edges[1:])
    g = band_time(t_edges, band["t_ps"], band["width_ps"], profile)
    end = band["t_ps"] + GATE_AFTER * irf_fwhm_ps
    if g.max() > 0:
        end = max(end, float(tc[np.nonzero(g >= 0.01 * g.max())[0][-1]]))
    return (tc >= band["t_ps"] - GATE_BEFORE * irf_fwhm_ps) & (tc <= end)


def line_free(D, wls, t_edges, bands, irf_fwhm_ps, profile=None, centers=None, *,
              k_cut=K_CUT, half=FREE_HALF, min_half=FREE_MIN_HALF, mu=FREE_MU, gate=True, tied=None,
              stop=None):
    """The scatter with no line shape assumed.

    Within max(``min_half`` nm, ``half`` x FWHM) of each band's centre
    (``centers``, e.g. line_fit's, else the bands'), and with ``gate`` only
    around the pulse (the gate of line_fit, any band's; (lo, hi) in ps of
    record time: that range; else every delay), each delay's scatter x >= 0 is the
    non-negative least-squares fit of sharp(x) to the map's sharp part
    (split_sharp at ``k_cut``) plus mu x |high-pass| x the second
    differences of x (zero outside the windows). ``tied``: {band index: its
    time shape h(t)} (line_fit's a(t) of a band tied to the Rayleigh line):
    that band's window is one spectrum s >= 0 times h(t), s fitted to all
    delays at once (NNLS of the sharp map, less the other windows, projected
    on h), then the other windows again per delay with it taken away. -> dict:

    S (n_w x n_t), 0 outside the windows and the gate, NaN on masked rows;
    support (n_w, bool); windows [(lo, hi) nm]; gate (n_t, bool); warnings
    """
    from scipy.optimize import nnls
    D = np.asarray(D, float)
    wls = np.asarray(wls, float)
    t_edges = np.asarray(t_edges, float)
    if not bands:
        raise FitInputError("There is no band to fit.")
    step = _step(wls)
    _, Y = split_sharp(D, wls, k_cut)
    rows = np.isfinite(Y).all(axis=1)
    n = wls.size
    centers = [b["center_nm"] for b in bands] if centers is None else list(centers)
    sup = np.zeros(n, bool)
    windows, own = [], []
    for b, c in zip(bands, centers):
        h = max(min_half, half * b.get("fwhm_nm", min_half))
        own.append((np.abs(wls - c) <= h) & rows)
        sup |= own[-1]
        windows.append((c - h, c + h))
    sup &= rows
    idx = np.nonzero(sup)[0]
    if idx.size == 0:
        raise FitInputError("No band lies within the map's wavelengths.")
    H = _detrend_high(np.eye(n), wls, k_cut)[np.ix_(rows, idx)]
    pos = {i: k for k, i in enumerate(idx)}
    R = []
    for i in range(n):
        if not any(j in pos for j in (i - 1, i, i + 1)):
            continue
        r = np.zeros(idx.size)
        for d, w in ((-1, 1.0), (0, -2.0), (1, 1.0)):
            if i + d in pos:
                r[pos[i + d]] += w
        R.append(r)
    R = np.array(R)
    M = np.vstack([H, np.sqrt(mu) * np.linalg.norm(H, 2) * R])
    on = np.zeros(D.shape[1], bool)
    for b in bands:
        on |= _gate_of(t_edges, b, irf_fwhm_ps, profile)
    if isinstance(gate, (tuple, list)):
        tc = 0.5 * (t_edges[:-1] + t_edges[1:])
        on = (tc >= gate[0]) & (tc <= gate[1])
    elif not gate:
        on[:] = True
    gate = on
    S = np.zeros_like(D)
    z = np.zeros(R.shape[0])
    T = np.nonzero(gate)[0]

    def per_delay(cols, Yt):
        Mc = M[:, cols]
        for t in T:
            if stop is not None and stop.is_set():
                raise FitInputError("Stopped.")
            S[idx[cols], t] = nnls(Mc, np.concatenate([Yt[:, t], z]), maxiter=50 * len(cols))[0]

    Yr = Y[rows]
    per_delay(np.arange(idx.size), Yr)
    tied = {j: np.asarray(h, float) for j, h in (tied or {}).items() if own[j].any()}
    if tied:
        free_rows = np.zeros(n, bool)
        for j in range(len(bands)):
            if j not in tied:
                free_rows |= own[j]
        Ht = np.zeros_like(Yr)
        for j, h in tied.items():
            cols = np.nonzero(own[j][idx] & ~free_rows[idx])[0]
            if cols.size == 0:
                continue
            others = np.setdiff1d(np.arange(idx.size), cols)
            hg = np.where(gate, h, 0.0)
            hh = float(hg @ hg)
            if hh <= 0:
                continue
            rest = Yr - H[:, others] @ S[idx[others]]
            sj = nnls(M[:, cols], np.concatenate([rest @ hg / hh, z]), maxiter=50 * cols.size)[0]
            S[idx[cols]] = np.outer(sj, hg)
            Ht += H[:, cols] @ S[idx[cols]]
        fc = np.nonzero(free_rows[idx])[0]
        S[idx[fc]] = 0.0
        if fc.size:
            per_delay(fc, Yr - Ht)
    S[~np.isfinite(D).all(axis=1)] = np.nan
    warnings = []
    if step > MAX_STEP_NM:
        warnings.append(f"the curves are {step:g} nm apart: too little of a line is left above k_c "
                        f"(above {MAX_STEP_NM:g} nm this was found to fail) - use the global fit")
    return {"S": S, "support": sup, "windows": windows, "gate": gate, "warnings": warnings}


def map_piece(S, wls_rec, t_edges_rec, rows=None):
    """A part of a scatter map to keep in the model: its wavelength rows
    (record nm), the bin centres (record ps), counts per bin of width dt."""
    S = np.nan_to_num(np.asarray(S, float))
    keep = np.any(S != 0, axis=1) if rows is None else np.asarray(rows, bool)
    tc = 0.5 * (np.asarray(t_edges_rec[:-1]) + np.asarray(t_edges_rec[1:]))
    w = np.asarray(wls_rec, float)[keep]
    o = np.argsort(w)
    return {"map_wl": w[o], "map_t": tc, "map_S": S[keep][o],
            "map_dt": float(np.median(np.diff(t_edges_rec)))}


def piece_map(piece, wls_rec, t_edges_rec):
    """A stored map_piece on another grid: read off at the new wavelengths
    (only between neighbouring stored rows: no line is spread over a gap)
    and bin centres, linear between stored points, scaled by the new bin
    width over the stored one; 0 outside."""
    from scipy.interpolate import RegularGridInterpolator
    wl, t, S = piece["map_wl"], piece["map_t"], np.asarray(piece["map_S"], float)
    wls_rec = np.asarray(wls_rec, float)
    tc = 0.5 * (np.asarray(t_edges_rec[:-1]) + np.asarray(t_edges_rec[1:]))
    out = np.zeros((wls_rec.size, tc.size))
    if wl.size == 0:
        return out
    if wl.size == 1:
        near = np.abs(wls_rec - wl[0]) < 1e-6
        out[near] = np.interp(tc, t, S[0], left=0.0, right=0.0)
    else:
        f = RegularGridInterpolator((wl, t), S, bounds_error=False, fill_value=0.0)
        W, T = np.meshgrid(wls_rec, tc, indexing="ij")
        out = f(np.stack([W.ravel(), T.ravel()], 1)).reshape(W.shape)
        gap = 1.5 * float(np.median(np.diff(wl)))
        j = np.searchsorted(wl, wls_rec)
        lo, hi = wl[np.clip(j - 1, 0, wl.size - 1)], wl[np.clip(j, 0, wl.size - 1)]
        out[(hi - lo) > gap] = 0.0
    return out * float(np.median(np.diff(t_edges_rec))) / piece["map_dt"]
