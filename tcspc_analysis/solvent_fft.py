"""Subtracting a solvent record that sits a little off: moved along the
wavelength axis (d_nm), the time axis (d_ps) and scaled.

    solvent'(lambda, t) = scale * solvent(lambda - d_nm, t - d_ps)
    result              = sample - solvent'

Both shifts are applied in the Fourier domain - a phase e^(-i 2 pi f d) on
every frequency - so they can be any fraction of a bin or of the curve
spacing; the curve (or spectrum) is padded with its own end values first,
so nothing wraps round from the other end. (A wavelength grid with uneven
steps is interpolated in straight lines instead.)

The FFT of the result is the FFT of the sample minus the FFT of the moved,
scaled solvent: the transform is linear, so subtracting the complex FFTs and
transforming back gives the same map as subtracting in the time domain.
What the Subtract solvent window adds with the FFT is the view: how much of
the solvent's frequencies is left in the result while the three numbers are
turned. "Amplitude difference" shows |F(sample)| - scale |F(solvent)| as
well, which cannot be transformed back (it has no phase) and is for
looking only.

Pure numpy, no GUI.
"""
import numpy as np

PS_TO_GHZ = 1000.0


def shift_time(S, dt_ps, d_ps):
    """Every row of ``S`` delayed by ``d_ps`` (any real number; positive =
    later). NaN rows stay NaN."""
    S = np.asarray(S, float)
    if not d_ps or S.size == 0:
        return S.copy()
    n = S.shape[1]
    bad = ~np.isfinite(S).all(axis=1)
    X = np.where(np.isfinite(S), S, 0.0)
    # pad with the end values: a shift brings in what the edge held, not a
    # wrapped-round piece of the other end. The padding runs from the last
    # value back to the first in a straight line, so the periodic signal the
    # transform sees has no jump (which would ring through the whole curve).
    m = int(np.ceil(abs(d_ps) / dt_ps)) + 8
    n_fft = int(2 ** np.ceil(np.log2(n + 3 * m)))
    rest = n_fft - n - m
    ramp = np.linspace(0.0, 1.0, rest + 2)[1:-1]
    first, last = X[:, :1], X[:, -1:]
    Xp = np.concatenate([np.repeat(first, m, axis=1), X,
                         last + (first - last) * ramp[None, :]], axis=1)
    F = np.fft.rfft(Xp, axis=1)
    f = np.fft.rfftfreq(n_fft, d=dt_ps)            # cycles / ps
    F *= np.exp(-2j * np.pi * f * d_ps)[None, :]
    out = np.fft.irfft(F, n=n_fft, axis=1)[:, m:m + n]
    out[bad, :] = np.nan
    return out


def shift_wavelength(S, wls, d_nm):
    """Every column of ``S`` (one row per wavelength in ``wls``, ascending)
    moved by ``d_nm`` along the wavelength axis (positive = to the red):
    row w becomes S at wls[w] - d_nm. On an even grid this is the same
    Fourier shift as along time (a 6 nm line on a 2 nm grid moves without
    the dip a straight line between the points would cut into its top);
    on an uneven grid the points are joined by straight lines. The end rows
    are held beyond the range. NaN rows (masked curves) are filled from
    their neighbours first and stay NaN."""
    S = np.asarray(S, float)
    wls = np.asarray(wls, float)
    if not d_nm or S.shape[0] < 2:
        return S.copy()
    bad = ~np.isfinite(S).all(axis=1)
    X = S
    if bad.any() and (~bad).sum() >= 2:
        X = S.copy()
        good = np.flatnonzero(~bad)
        for j in range(S.shape[1]):
            X[bad, j] = np.interp(wls[bad], wls[good], S[good, j])
    X = np.where(np.isfinite(X), X, 0.0)
    steps = np.diff(wls)
    step = float(np.median(steps))
    if step > 0 and np.allclose(steps, step, rtol=0.0, atol=1e-6 * step):
        out = shift_time(X.T, step, d_nm).T
    else:
        pos = np.interp(wls - d_nm, wls, np.arange(len(wls), dtype=float))
        i0 = np.clip(np.floor(pos).astype(int), 0, len(wls) - 2)
        frac = (pos - i0)[:, None]
        out = X[i0] * (1.0 - frac) + X[i0 + 1] * frac
    out[bad, :] = np.nan
    return out


def moved_solvent(S, wls, dt_ps, d_nm=0.0, d_ps=0.0, scale=1.0):
    """scale * S moved by d_nm and d_ps (see the module doc)."""
    out = shift_wavelength(S, wls, d_nm)
    out = shift_time(out, dt_ps, d_ps)
    return scale * out


# -- the FFT views -------------------------------------------------------------
def time_spectrum(E, dt_ps):
    """Complex FFT of every row over all its bins, as they are (no mean
    taken off, no window, no padding: the FFT view's transform), with the
    one-sided amplitude scaling of fft.raw_amplitude. -> (freqs_ghz, F)."""
    E = np.asarray(E, float)
    n = E.shape[1]
    X = np.where(np.isfinite(E), E, 0.0)
    F = np.fft.rfft(X, axis=1) * (2.0 / n)
    F[:, 0] *= 0.5
    if n % 2 == 0:
        F[:, -1] *= 0.5
    F[~np.isfinite(E).all(axis=1), :] = np.nan
    return np.fft.rfftfreq(n, d=dt_ps) * PS_TO_GHZ, F


def wavelength_spectrum(E, wls):
    """Complex FFT of every column (spectrum) along the wavelength axis, NaN
    rows filled from their neighbours. -> (k_per_nm, F) with F (n_k, n_t)."""
    E = np.asarray(E, float)
    wls = np.asarray(wls, float)
    X = E
    bad = ~np.isfinite(E).all(axis=1)
    if bad.any() and (~bad).sum() >= 2:
        X = E.copy()
        good = np.flatnonzero(~bad)
        for j in range(E.shape[1]):
            X[bad, j] = np.interp(wls[bad], wls[good], E[good, j])
    X = np.where(np.isfinite(X), X, 0.0)
    step = float(np.median(np.diff(wls))) if len(wls) > 1 else 1.0
    n = X.shape[0]
    return np.fft.rfftfreq(n, d=abs(step) or 1.0), np.fft.rfft(X, axis=0) * (2.0 / n)


def residual_in_solvent(result, solvent, frac=0.1):
    """How much is left where the solvent is strong: the RMS of ``result``
    over the cells where ``solvent`` (moved and scaled) is above ``frac`` of
    its highest value, relative to the RMS of the solvent there. Lower is
    better; the sample's own emission there counts too, so it is a guide for
    turning the numbers, not a measure of the solvent left. None when the
    solvent has no such cells."""
    sv = np.asarray(solvent, float)
    fin = np.isfinite(sv) & np.isfinite(result)
    if not fin.any():
        return None
    top = float(np.nanmax(np.where(fin, sv, -np.inf)))
    if not top > 0:
        return None
    cells = fin & (sv >= frac * top)
    if not cells.any():
        return None
    return float(np.sqrt(np.mean(result[cells] ** 2)) / np.sqrt(np.mean(sv[cells] ** 2)))


def solvent_model(sample_model, phu):
    """A TRESModel of the solvent record ``phu`` with every setting of
    ``sample_model`` (binning, time window, crop, masks, offset), and no
    solvent or scatter of its own: what its FFT record is made from."""
    from .model import TRESModel
    sm = TRESModel(phu, build=False)
    sm.copy_settings_from(sample_model)
    sm.solvent, sm.solvent_sub = None, False
    sm.scatter, sm.scatter_sub = None, False
    sm.rebuild()
    return sm


def fit_move_scale(E, S, wls, dt_ps, x0=(0.0, 0.0, 1.0), fit=("dwl", "dt", "scale"),
                   frac=0.1, before_ps=2000.0, after_ps=6000.0):
    """A starting point for the three numbers: least squares of
    E - scale * S(lambda - d_nm, t - d_ps) over where the solvent is strong -
    the curves whose peak is above ``frac`` of the highest (and one either
    side), from ``before_ps`` before to ``after_ps`` after the peak. E and S
    are taken with their own background (the mean of each curve's first
    tenth) off. ``fit`` names the numbers that are fitted; the others stay
    at ``x0``. The sample's own emission in those cells pulls on it too, so
    it is a place to start turning from. -> dict(dwl, dt, scale, cost)."""
    from scipy.optimize import least_squares
    E = np.asarray(E, float)
    S = np.asarray(S, float)
    good = np.isfinite(S).all(axis=1) & np.isfinite(E).all(axis=1)
    if good.sum() < 2:
        raise ValueError("No curve to fit on.")
    n_t = S.shape[1]
    head = max(1, n_t // 10)

    def debg(X):
        return X - np.nanmean(X[:, :head], axis=1)[:, None]
    Eb, Sb = debg(E), debg(S)
    peak = np.where(good, np.nanmax(np.where(np.isfinite(Sb), Sb, -np.inf), axis=1), -np.inf)
    top = float(peak.max())
    if not top > 0:
        raise ValueError("The solvent has no signal above its background.")
    rows = np.flatnonzero(peak >= frac * top)
    rows = np.unique(np.clip(np.concatenate([rows - 1, rows, rows + 1]), 0, len(wls) - 1))
    rows = rows[good[rows]]
    tpk = int(np.argmax(Sb[rows].max(axis=0)))
    c0 = max(0, tpk - int(before_ps / dt_ps))
    c1 = min(n_t, tpk + int(after_ps / dt_ps) + 1)
    names = ("dwl", "dt", "scale")
    x0 = dict(zip(names, x0))
    free = [k for k in names if k in fit]
    lo = {"dwl": -20.0, "dt": -2000.0, "scale": 0.0}
    hi = {"dwl": 20.0, "dt": 2000.0, "scale": 100.0}

    def model(p):
        v = dict(x0, **dict(zip(free, p)))
        return v, moved_solvent(Sb, wls, dt_ps, v["dwl"], v["dt"], v["scale"])

    def resid(p):
        _, M = model(p)
        return (Eb[rows, c0:c1] - M[rows, c0:c1]).ravel()

    if "scale" in free and x0["scale"] <= 0:
        x0["scale"] = 1.0
    start = [x0[k] for k in free]
    start = [min(max(v, lo[k] + 1e-9), hi[k] - 1e-9) for v, k in zip(start, free)]
    res = least_squares(resid, start, bounds=([lo[k] for k in free], [hi[k] for k in free]),
                        x_scale=[{"dwl": 0.5, "dt": 10.0, "scale": 0.1}[k] for k in free])
    v, _ = model(res.x)
    v["cost"] = float(res.cost)
    return v
