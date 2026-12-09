"""Non-negative matrix factorisation of a TRES map, for looking at it.

The map (wavelength x time, negatives set to 0) is written as W @ H: k
spectra (columns of W) times k time shapes (rows of H), all >= 0. The
fit minimises the Poisson deviance (generalised Kullback-Leibler), the
right measure for counts, by Lee-Seung multiplicative updates.

The answer is not unique. Decays and spectra that overlap leave room to
mix the components and still fit as well: on a made-up map of three
separate Gaussian spectra, a start away from the truth ended on other
spectra with the same deviance (45,275 against the truth's 45,277,
2026-12-09). So tres_nmf runs several starts (fixed seeds), keeps the
best, and matches each other start's components to it: how far they
agree is part of the result, and the view draws them all.

NMF does not separate scatter from emission in these measurements: the
emission is as fast as the IRF and an IRF-shaped component takes the
pulse of both (98-101 % of the 470-700 nm counts at the pulse in
naphophen and Salophen). The Scatter window's global fit does that.
"""
import numpy as np

from .fitting import FitInputError


N_STARTS = 4            # starts, seeds 0 .. N_STARTS-1
MAX_ITER = 800
TOL = 1e-6              # stop when the deviance falls by less than this share
MAX_DELAYS = 1000       # delays summed in groups down to at most this many (speed)


def nmf_kl(D, k, seed=0, max_iter=MAX_ITER, tol=TOL):
    """Poisson (KL) NMF of D >= 0 (n_w x n_t): D ~ W @ H. -> (W, H,
    deviance, iterations). H's rows are scaled to a peak of 1 (W takes
    the scale)."""
    D = np.asarray(D, dtype=np.float64)
    rng = np.random.default_rng(seed)
    W = rng.random((D.shape[0], k)) + 0.1
    H = rng.random((k, D.shape[1])) + 0.1
    W *= D.mean() / max((W @ H).mean(), 1e-300)
    eps = 1e-12
    last = np.inf
    it = 0
    for it in range(1, max_iter + 1):
        R = D / (W @ H + eps)
        H *= (W.T @ R) / (W.sum(axis=0)[:, None] + eps)
        R = D / (W @ H + eps)
        W *= (R @ H.T) / (H.sum(axis=1)[None, :] + eps)
        m = H.max(axis=1)
        m[m <= 0] = 1.0
        H /= m[:, None]
        W *= m[None, :]
        if it % 20 == 0 or it == max_iter:
            dev = deviance(D, W @ H)
            if last - dev <= tol * abs(dev):
                last = dev
                break
            last = dev
    return W, H, float(deviance(D, W @ H)), it


def deviance(D, M):
    """Poisson deviance (generalised KL divergence) of the model M."""
    eps = 1e-12
    return float(np.sum(np.where(D > 0, D * np.log((D + eps) / (M + eps)), 0.0) - D + M))


def _corr(a, b):
    a = a - a.mean()
    b = b - b.mean()
    d = np.sqrt((a @ a) * (b @ b))
    return float(a @ b / d) if d > 0 else 0.0


def match(W_ref, W):
    """The column order of W that best matches W_ref's columns (spectrum
    correlation) and the correlation of each pair."""
    from scipy.optimize import linear_sum_assignment
    k = W_ref.shape[1]
    C = np.array([[_corr(W_ref[:, i], W[:, j]) for j in range(k)] for i in range(k)])
    rows, cols = linear_sum_assignment(-C)
    order = cols[np.argsort(rows)]
    return order, C[np.arange(k), order]


def tres_nmf(E, k, starts=N_STARTS, max_iter=MAX_ITER, max_delays=MAX_DELAYS):
    """NMF of a map E (wavelength x time) with k components from `starts`
    seeds. Rows with a NaN (masked wavelengths) and delays with a NaN are
    left out; negatives (noise left by a subtraction) are set to 0. The
    delays are summed in groups of `bin` neighbours down to at most
    max_delays (sums of counts are still counts; a whole map at 4 ps took
    20 s), the last part group dropped.

    -> dict: rows, cols (indices used), bin, t_index (each group's mean
    delay index, for its time), W (n_w x k, NaN on rows left out), H
    (k x groups; each row's peak 1), deviance,
    share (each component's share of the fitted counts), runs (every
    start, its components put in the best one's order: dict seed,
    deviance, W, H, corr - spectrum correlation with the best, per
    component), agree (the lowest correlation over the other starts, per
    component), spread (largest deviance over the best's, less 1)."""
    E = np.asarray(E, dtype=np.float64)
    if E.ndim != 2:
        raise FitInputError("NMF needs a 2-D map")
    n_w, n_t = E.shape
    if not 1 <= k <= min(n_w, n_t):
        raise FitInputError("number of components out of range")
    rows = np.nonzero(np.isfinite(E).any(axis=1))[0]
    sub = E[rows]
    cols = np.nonzero(np.isfinite(sub).all(axis=0))[0]
    rows = rows[np.isfinite(sub[:, cols]).all(axis=1)] if cols.size else rows[:0]
    if rows.size < 2 or cols.size < 3:
        raise FitInputError("too few wavelengths or delays for NMF")
    b = max(1, -(-cols.size // max_delays))
    n_g = cols.size // b
    if n_g < 3:
        raise FitInputError("too few delays for NMF")
    cols = cols[:n_g * b]
    D = np.clip(E[np.ix_(rows, cols)], 0.0, None).reshape(rows.size, n_g, b).sum(axis=2)
    t_index = cols.reshape(n_g, b).mean(axis=1)
    if not D.any():
        raise FitInputError("no counts above 0")
    runs = []
    for seed in range(starts):
        W, H, dev, it = nmf_kl(D, k, seed=seed, max_iter=max_iter)
        runs.append({"seed": seed, "deviance": dev, "W": W, "H": H, "iter": it})
    best = min(runs, key=lambda r: r["deviance"])
    # the best one's components, brightest first
    tot = best["W"].sum(axis=0) * best["H"].sum(axis=1)
    o = np.argsort(-tot)
    best["W"], best["H"] = best["W"][:, o], best["H"][o]
    for r in runs:
        order, c = match(best["W"], r["W"])
        r["W"], r["H"], r["corr"] = r["W"][:, order], r["H"][order], c
    others = [r for r in runs if r is not best]
    agree = (np.min([r["corr"] for r in others], axis=0) if others else np.ones(k))
    spread = max(r["deviance"] for r in runs) / best["deviance"] - 1.0 if best["deviance"] > 0 else 0.0

    for r in runs:
        Wf = np.full((n_w, k), np.nan)
        Wf[rows] = r["W"]
        r["W"] = Wf
    tot = tot[o]
    return {"rows": rows, "cols": cols, "bin": b, "t_index": t_index, "W": best["W"], "H": best["H"], "deviance": best["deviance"],
            "share": tot / tot.sum() if tot.sum() > 0 else tot, "runs": runs, "best_seed": best["seed"],
            "agree": agree, "spread": float(spread), "k": k}


# -- NMF as a way to take the scatter out (the Scatter window's Method: NMF) --
SCATTER_FWHM_X = 1.5     # a scatter component's time shape is no wider than this x IRF FWHM
SHARP_HALF_NM = 10.0     # ... and this share of its spectrum lies within ± this of its peak
SHARP_SHARE = 0.5
LINE_FRAC = 0.005        # a sharp line is at least this share of the spectrum's peak
LINE_RISE = 3.0          # ... and its top this many times the broad level under it above it
PRE_GAP_FWHM = 3.0       # the pre-trigger window ends this many IRF FWHMs before the peak


def nmf_kl_fixed(D, k, seed=0, fixed=None, alpha_W=0.0, l1_ratio=1.0, max_iter=MAX_ITER, tol=TOL):
    """nmf_kl with two options: `fixed`, a time shape kept as component 0's
    H (the measured IRF: it stays as it is, only its spectrum is fitted),
    and an elastic-net penalty on W, alpha_W * (l1_ratio * |W|_1 +
    (1 - l1_ratio) / 2 * |W|^2), scaled by the number of delays as
    scikit-learn's NMF does (alpha_W 0: no penalty). -> (W, H, deviance)."""
    D = np.asarray(D, dtype=np.float64)
    rng = np.random.default_rng(seed)
    W = rng.random((D.shape[0], k)) + 0.1
    H = rng.random((k, D.shape[1])) + 0.1
    if fixed is not None:
        f = np.clip(np.asarray(fixed, float), 0, None)
        H[0] = f / (f.max() or 1.0)
    W *= D.mean() / max((W @ H).mean(), 1e-300)
    a1 = alpha_W * l1_ratio * D.shape[1]
    a2 = alpha_W * (1.0 - l1_ratio) * D.shape[1]
    eps = 1e-12
    last = np.inf
    for it in range(1, max_iter + 1):
        R = D / (W @ H + eps)
        Hn = H * (W.T @ R) / (W.sum(axis=0)[:, None] + eps)
        if fixed is not None:
            Hn[0] = H[0]
        H = Hn
        R = D / (W @ H + eps)
        W = W * (R @ H.T) / (H.sum(axis=1)[None, :] + a1 + a2 * W + eps)
        m = H.max(axis=1)
        m[m <= 0] = 1.0
        if fixed is not None:
            m[0] = 1.0
        H /= m[:, None]
        W *= m[None, :]
        if it % 20 == 0 or it == max_iter:
            dev = deviance(D, W @ H)
            if last - dev <= tol * abs(dev):
                break
            last = dev
    return W, H, deviance(D, W @ H)


def time_fwhm(h, dt):
    """FWHM (in the units of dt) of a time shape: the span above half its peak."""
    h = np.nan_to_num(np.asarray(h, float))
    if h.max() <= 0:
        return np.inf
    above = np.nonzero(h >= 0.5 * h.max())[0]
    return (above[-1] - above[0] + 1) * dt


def sharp_share(w, wls, half_nm=SHARP_HALF_NM):
    """Share of a spectrum within ± half_nm of its peak."""
    w = np.clip(np.nan_to_num(np.asarray(w, float)), 0, None)
    if w.sum() <= 0:
        return 0.0
    i = int(np.argmax(w))
    return float(w[np.abs(wls - wls[i]) <= half_nm].sum() / w.sum())


def sharp_lines(w, wls, frac=LINE_FRAC, wide_nm=30.0, pad_nm=6.0, rise=None):
    """The sharp lines of a spectrum: what stands above its running median
    over wide_nm, kept where it is above frac of the spectrum's peak and
    its top stands `rise` (LINE_RISE) x the median under it above it (widened
    by pad_nm each side), 0 elsewhere. A broad emission is its own median
    and drops out."""
    from scipy.ndimage import binary_dilation, median_filter
    rise = LINE_RISE if rise is None else rise
    w = np.clip(np.nan_to_num(np.asarray(w, float)), 0, None)
    step = float(np.median(np.abs(np.diff(wls)))) if len(wls) > 1 else 1.0
    size = max(3, int(round(wide_nm / step)) | 1)
    resid = w - median_filter(w, size=size, mode="nearest")
    ex = np.clip(resid, 0, None)
    if ex.max() <= 0:
        return ex
    # a line's extent: where it stands above frac of the spectrum's peak;
    # it counts when its top also stands LINE_RISE x the broad level under
    # it (the running median) above that level: the bumps and the
    # curvature of a broad emission do not (on naphophen and Salophen, 0.3
    # and 1 let 4-7 bumps of the emission through as lines; 3 none, and
    # the made-up maps lost no more than 6 points of Raman). (A test against the ripple of the whole spectrum was
    # tried first: in a component that is mostly a fast emission it turned
    # down the scatter lines on it too - Rayleigh 35-60 % removed, not 77-94 %.)
    med = w - resid
    on = ex > frac * w.max()
    keep = np.zeros_like(on)
    k = 0
    while k < on.size:
        if on[k]:
            e = k
            while e < on.size and on[e]:
                e += 1
            top = k + int(np.argmax(ex[k:e]))
            if ex[top] >= rise * med[top]:
                keep[k:e] = True
            k = e
        else:
            k += 1
    if keep.any():
        keep = binary_dilation(keep, iterations=max(1, int(round(pad_nm / step))))
    return np.where(keep, ex, 0.0)


def line_peaks(w, wls, frac=0.02):
    """Centres (nm) of the separate lines in a spectrum of sharp lines (0 between)."""
    on = np.asarray(w) > frac * (np.max(w) if np.size(w) else 0)
    out = []
    i = 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]:
                j += 1
            seg = slice(i, j)
            out.append(float(wls[seg][np.argmax(w[seg])]))
            i = j
        else:
            i += 1
    return out


def pre_trigger_background(D, t_centres, peak_ps, fwhm_ps, gap=PRE_GAP_FWHM):
    """The mean of each wavelength before the pulse (delays more than gap x
    FWHM before the IRF peak) taken off, negatives set to 0. -> (D_corr,
    number of delays averaged; 0 when fewer than 5 were there and nothing
    was taken off - negatives are still set to 0)."""
    pre = np.asarray(t_centres) < peak_ps - gap * fwhm_ps
    if pre.sum() >= 5:
        bg = np.nanmean(D[:, pre], axis=1, keepdims=True)
        return np.clip(D - np.nan_to_num(bg), 0, None), int(pre.sum())
    return np.clip(D, 0, None), 0


def nmf_scatter(D, wls, t_edges, peak_ps, fwhm_ps, irf_shape, k, fix_irf=True, alpha_W=0.0,
                l1_ratio=1.0, fwhm_x=SCATTER_FWHM_X, sharp_min=SHARP_SHARE, half_nm=SHARP_HALF_NM,
                lines_only=True, line_frac=LINE_FRAC, line_rise=LINE_RISE, pre_trigger=True, starts=3, max_iter=MAX_ITER,
                stop=None):
    """Find the scatter in a map by NMF and give it as a map to subtract.

    1. pre-trigger background off, negatives to 0 (pre_trigger);
    2. singular values of the result (the scree, to choose k);
    3. Poisson (KL) NMF with k components, `starts` seeds (best deviance
       kept), component 0's time shape fixed to the IRF (fix_irf),
       elastic-net sparsity on the spectra (alpha_W, l1_ratio);
    4. a component is scatter when its time shape's FWHM is at most
       fwhm_x x the IRF FWHM and at least sharp_min of its spectrum lies
       within ± half_nm of the peak; with lines_only, when it is that fast
       and has sharp lines (sharp_lines, at least line_frac of its peak),
       and only those lines are kept - without, a fast emission
       that shares the IRF-shaped component goes with it (on naphophen
       15-74 % of the counts at the pulse, 470-700 nm);
    5. the scatter S = sum W_s H_s; the caller subtracts it from the
       data, so the emission keeps its own noise.

    D: (wavelength, time) counts; NaN rows (masked) are left out and stay
    NaN in S. -> dict: S, F (the rest of the NMF model), D_corr, sv,
    components (per component: fwhm_ps, sharp, scatter, peak_nm,
    lines), scatter_idx, starts (deviance and the scatter's counts per
    start), deviance, W, H, pre_n, k, fix_irf."""
    D = np.asarray(D, float)
    wls = np.asarray(wls, float)
    t_edges = np.asarray(t_edges, float)
    tc = 0.5 * (t_edges[:-1] + t_edges[1:])
    dt = float(np.median(np.diff(t_edges)))
    rows = np.nonzero(np.isfinite(D).all(axis=1))[0]
    if rows.size < 2 or D.shape[1] < 8:
        raise FitInputError("too few wavelengths or delays for NMF")
    if not 1 <= k <= min(rows.size, D.shape[1]):
        raise FitInputError("number of components out of range")
    Dc, pre_n = (pre_trigger_background(D[rows], tc, peak_ps, fwhm_ps) if pre_trigger
                 else (np.clip(D[rows], 0, None), 0))
    if not Dc.any():
        raise FitInputError("no counts above 0")
    sv = np.linalg.svd(Dc, compute_uv=False)
    fixed = irf_shape if fix_irf else None
    runs = []
    for seed in range(starts):
        if stop is not None and stop.is_set():
            raise FitInputError("stopped")
        W, H, dev = nmf_kl_fixed(Dc, k, seed=seed, fixed=fixed, alpha_W=alpha_W, l1_ratio=l1_ratio,
                                 max_iter=max_iter)
        comps, S, idx = _scatter_of(W, H, wls[rows], dt, fwhm_ps, fwhm_x, sharp_min, half_nm,
                                    lines_only, line_frac, line_rise)
        runs.append({"seed": seed, "deviance": dev, "W": W, "H": H, "comps": comps, "S": S,
                     "idx": idx, "counts": float(S.sum())})
    best = min(runs, key=lambda r: r["deviance"])
    n_w = D.shape[0]
    S = np.full(D.shape, np.nan)
    S[rows] = best["S"]
    F = np.full(D.shape, np.nan)
    F[rows] = best["W"] @ best["H"] - best["S"]
    Dfull = np.full(D.shape, np.nan)
    Dfull[rows] = Dc
    Wf = np.full((n_w, k), np.nan)
    Wf[rows] = best["W"]
    return {"S": S, "F": F, "D_corr": Dfull, "sv": sv, "components": best["comps"],
            "scatter_idx": best["idx"], "W": Wf, "H": best["H"], "deviance": best["deviance"],
            "starts": [{"seed": r["seed"], "deviance": r["deviance"], "counts": r["counts"],
                        "n_scatter": len(r["idx"])} for r in runs],
            "best_seed": best["seed"], "pre_n": pre_n, "k": k, "fix_irf": bool(fix_irf),
            "lines_only": bool(lines_only), "rows": rows}


def _scatter_of(W, H, wls, dt, fwhm_ps, fwhm_x, sharp_min, half_nm, lines_only, line_frac=LINE_FRAC,
                line_rise=LINE_RISE):
    comps, idx = [], []
    S = np.zeros((W.shape[0], H.shape[1]))
    for j in range(W.shape[1]):
        f = time_fwhm(H[j], dt)
        s = sharp_share(W[:, j], wls, half_nm)
        fast = bool(f <= fwhm_x * fwhm_ps)
        if lines_only:
            # the lines are taken out of the spectrum; a fast component is
            # scatter when it has any (its broad rest - an emission as fast
            # as the pulse - stays; the share test would turn the whole
            # component down for that rest)
            w = sharp_lines(W[:, j], wls, frac=line_frac, rise=line_rise) if fast else np.zeros(W.shape[0])
            is_s = fast and bool(w.any())
        else:
            is_s = fast and s >= sharp_min
            w = W[:, j]
        c = {"fwhm_ps": float(f), "sharp": s, "scatter": is_s,
             "peak_nm": float(wls[int(np.argmax(np.nan_to_num(W[:, j])))]),
             "lines": line_peaks(w, wls) if is_s and lines_only else [],
             "w": np.asarray(w, float)}
        if is_s and w.any():
            S += np.outer(w, H[j])
            idx.append(j)
        comps.append(c)
    return comps, S, idx


def component_map(comp, wls_rec, t_edges_rec):
    """One stored NMF scatter component on another grid: its spectrum
    (nmf_wl, nmf_w: counts per bin of nmf_dt at the time shape's peak) and
    time shape (nmf_t, record ps; nmf_h) read off at the new wavelengths
    and bin centres, scaled by the new bin width over nmf_dt; 0 outside."""
    w = np.interp(wls_rec, comp["nmf_wl"], comp["nmf_w"], left=0.0, right=0.0)
    tc = 0.5 * (np.asarray(t_edges_rec[:-1]) + np.asarray(t_edges_rec[1:]))
    h = np.interp(tc, comp["nmf_t"], comp["nmf_h"], left=0.0, right=0.0)
    scale = float(np.median(np.diff(t_edges_rec))) / comp["nmf_dt"]
    return np.outer(w, h) * scale
