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
