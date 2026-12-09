"""Principal component analysis of a TRES map, for looking at it.

The delays are the observations and the wavelengths the variables: the
map less its mean spectrum, each wavelength divided by the square root of
its mean count (Poisson scaling - a count's variance is its mean, so the
counting noise comes out about 1 everywhere), then an SVD. Each component
is a spectrum (loading) and how much of it each delay holds (score).

How many components rise above the counting noise answers how many
independent spectra the map holds - a first guess for the number of
lifetimes in Global analysis. The noise edge is the largest singular value
of counting noise alone: Gaussian noise with each cell's variance its
count, scaled and centred as the map is (NOISE_REPS draws, a fixed seed,
the largest kept). The textbook edge sqrt(n_t) + sqrt(n_w) assumes the
same variance everywhere; along a decay it is not (the cells at the pulse
are far noisier than the mean), and on the measured maps it came out half
the real one, so that every component looked significant. A component
counts when its singular value is above NOISE_MARGIN times the edge.

PCA does not separate scatter from emission in these measurements: the
emission is as fast as the IRF, and the first component takes the pulse
of both (checked on naphophen and Salophen, 2026-12-09). The Scatter
window's global fit does that; this is for looking.
"""
import numpy as np

from .fitting import FitInputError


NOISE_MARGIN = 1.1      # a component counts above this x the noise edge
K_MAX = 8               # components kept
NOISE_REPS = 2          # noise draws for the edge


def tres_pca(E, counts=None, k_max=K_MAX, scale="poisson"):
    """PCA of a map E (wavelength x time).

    counts: the counts as measured, same shape (the Poisson variance of
    each wavelength is their mean over time); E itself when None. Rows
    with a NaN (masked wavelengths) and delays with a NaN are left out.
    scale: "poisson" (above) or "none" (only the mean taken off).

    -> dict: rows (indices of the wavelengths used), mean (n_w), scale
    (n_w), loadings (k x n_w, NaN on rows left out; each normalised to
    unit length, sign so that its largest value is positive), scores
    (n_t x k; NaN on delays left out), sv (singular values, all of them),
    explained (share of the variance, all of them), edge (the noise
    edge, noise_edge; Poisson scaling only, else None), n_sig (components above
    NOISE_MARGIN x edge; None without an edge)."""
    E = np.asarray(E, dtype=np.float64)
    if E.ndim != 2:
        raise FitInputError("PCA needs a 2-D map")
    C = E if counts is None else np.asarray(counts, dtype=np.float64)
    if C.shape != E.shape:
        raise FitInputError("counts and map differ in shape")
    n_w, n_t = E.shape
    rows = np.nonzero(np.isfinite(E).any(axis=1) & np.isfinite(C).any(axis=1))[0]
    sub = E[rows]
    cols = np.nonzero(np.isfinite(sub).all(axis=0))[0]
    rows = rows[np.isfinite(sub[:, cols]).all(axis=1)] if cols.size else rows[:0]
    if rows.size < 2 or cols.size < 3:
        raise FitInputError("too few wavelengths or delays for PCA")
    X = E[np.ix_(rows, cols)].T                         # (delay, wavelength)
    mu = X.mean(axis=0)
    if scale == "poisson":
        lam = np.nanmean(C[np.ix_(rows, cols)], axis=1)
        sc = np.sqrt(np.clip(lam, 1.0, None))
    elif scale == "none":
        sc = np.ones(rows.size)
    else:
        raise FitInputError(f"unknown scale {scale!r}")
    Xc = (X - mu) / sc
    U, s, Vt = np.linalg.svd(Xc, full_matrices=False)
    k = min(k_max, s.size)
    L = Vt[:k].copy()
    T = U[:, :k] * s[:k]
    for j in range(k):                 # sign: the largest |loading| positive
        if L[j, np.argmax(np.abs(L[j]))] < 0:
            L[j] *= -1.0
            T[:, j] *= -1.0
    var = s ** 2
    tot = var.sum()
    explained = var / tot if tot > 0 else np.zeros_like(var)
    if scale == "poisson":
        edge = noise_edge(C[np.ix_(rows, cols)].T, sc)
        n_sig = int(np.sum(s > NOISE_MARGIN * edge))
    else:
        edge = n_sig = None
    loadings = np.full((k, n_w), np.nan)
    loadings[:, rows] = L
    scores = np.full((n_t, k), np.nan)
    scores[cols] = T
    mean = np.full(n_w, np.nan)
    mean[rows] = mu
    scale_out = np.full(n_w, np.nan)
    scale_out[rows] = sc
    return {"rows": rows, "cols": cols, "mean": mean, "scale": scale_out,
            "loadings": loadings, "scores": scores, "sv": s, "explained": explained,
            "edge": edge, "n_sig": n_sig}


def noise_edge(counts, sc, reps=NOISE_REPS, seed=0):
    """Largest singular value of counting noise alone: counts (delay x
    wavelength) give each cell's variance (at least 1), sc the scale of
    each wavelength; the noise is centred as the map is. The largest of
    `reps` draws (fixed seed: the same map gives the same edge)."""
    sd = np.sqrt(np.clip(np.nan_to_num(counts), 1.0, None)) / sc
    rng = np.random.default_rng(seed)
    top = 0.0
    for _ in range(reps):
        N = rng.standard_normal(sd.shape) * sd
        N -= N.mean(axis=0)
        top = max(top, float(np.linalg.svd(N, compute_uv=False)[0]))
    return top
