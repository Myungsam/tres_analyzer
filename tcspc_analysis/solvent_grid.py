"""Put a solvent record on the sample's grid before it is subtracted.

The subtraction is bin for bin: the solvent has to have the sample's curves
(wavelengths) and time bins. A solvent measured with another time resolution,
another number of bins or another wavelength sweep is converted here first:

time        the counts are treated as counts per bin. The running sum over the
            solvent's bins is read at the edges of the sample's bins (a
            monotone cubic through it, so no bin goes negative) and
            differenced, so every sample bin gets the counts that fell in its
            time span - the total over any stretch of time is kept, whether
            the sample's bins are finer or coarser. Where the
            sample's record runs past the end of the solvent's, the solvent's
            own background rate (its mean over the first 10 ns, at most the
            first fifth of the record) fills the rest.
wavelength  each curve is the intensity at one monochromator setting (the
            band pass comes from the slit, not from the step), so a sample
            wavelength between two solvent curves gets the straight-line
            mixture of the two. A sample wavelength outside the solvent's
            sweep has no solvent: that curve is 0 (nothing is subtracted).
IRF curve   when the first curve of both records is the IRF it is matched to
            the solvent's first curve (time conversion only).

Both records start their time axis at the sync, so bin 0 is bin 0; any delay
between them is what the Subtract solvent window's time shift is for, and a
fixed wavelength offset is what its wavelength shift is for.
"""
import numpy as np
from scipy.interpolate import PchipInterpolator

from .solvent_db import grid_of, grid_matches

BG_PS = 10000.0          # the background is the mean over this much of the start
BG_FRACTION = 0.2        # ... but never more than this share of the record


def _rate(counts, res_ps):
    """Background counts per ps of each curve, from the start of the record."""
    nb = counts.shape[1]
    n = int(max(1, min(BG_PS / res_ps, BG_FRACTION * nb)))
    return counts[:, :n].mean(axis=1) / res_ps


def rebin_time(counts, res_ps, nbins, to_res_ps):
    """``counts`` (curves x bins of ``res_ps``) as ``nbins`` bins of ``to_res_ps``
    each, the counts per time span kept. -> (counts, ps filled with background)"""
    counts = np.asarray(counts, dtype=np.float64)
    n_c, nb = counts.shape
    if nb == nbins and np.isclose(res_ps, to_res_ps, rtol=1e-9, atol=0.0):
        return counts.copy(), 0.0
    t_end = nb * res_ps
    cum = np.zeros((n_c, nb + 1))
    np.cumsum(counts, axis=1, out=cum[:, 1:])
    edges = np.arange(nbins + 1) * to_res_ps
    inside = np.minimum(edges, t_end)
    if nb >= 3:
        # a monotone cubic through the running sum: never decreasing, so no
        # bin gets negative counts, and smoother than a straight line when the
        # sample's bins are finer than the solvent's
        at = PchipInterpolator(np.arange(nb + 1) * res_ps, cum, axis=1)(inside)
    else:
        at = np.stack([np.interp(inside, np.arange(nb + 1) * res_ps, c) for c in cum])
    past = np.maximum(edges - t_end, 0.0)
    if past[-1] > 0:
        at = at + _rate(counts, res_ps)[:, None] * past[None, :]
    return np.diff(at, axis=1), float(past[-1])


def interp_wavelength(rows, wls, to_wls):
    """``rows`` (curves at ``wls`` nm x bins) read at ``to_wls``: the straight
    line between the two neighbouring curves; 0 outside the sweep.
    -> (rows, mask of the wavelengths outside)"""
    rows = np.asarray(rows, dtype=np.float64)
    wls = np.asarray(wls, dtype=np.float64)
    to_wls = np.asarray(to_wls, dtype=np.float64)
    order = np.argsort(wls, kind="stable")
    rows, wls = rows[order], wls[order]
    out = np.zeros((len(to_wls), rows.shape[1]))
    tol = 1e-6
    outside = (to_wls < wls[0] - tol) | (to_wls > wls[-1] + tol)
    if len(wls) == 1:
        hit = ~outside
        out[hit] = rows[0]
        return out, outside
    for i, x in enumerate(to_wls):
        if outside[i]:
            continue
        j = int(np.clip(np.searchsorted(wls, x) - 1, 0, len(wls) - 2))
        span = wls[j + 1] - wls[j]
        w = 0.0 if span <= 0 else float(np.clip((x - wls[j]) / span, 0.0, 1.0))
        if abs(x - wls[j]) <= tol:
            w = 0.0
        elif abs(x - wls[j + 1]) <= tol:
            w = 1.0
        out[i] = rows[j] * (1.0 - w) + rows[j + 1] * w
    return out, outside


def _spectral(phu, first_is_irf):
    """Index of the IRF curve (or None) and of the spectral curves."""
    n = int(phu["ncurves"])
    irf = 0 if (first_is_irf and n > 1) else None
    return irf, np.arange(1 if irf is not None else 0, n)


def regrid_problems(sample, solvent, first_is_irf=True):
    """Why ``solvent`` cannot be put on the grid of ``sample`` (a list; empty
    when it can): no wavelength in common."""
    _, sp = _spectral(sample, first_is_irf)
    _, sv = _spectral(solvent, first_is_irf)
    if not len(sp) or not len(sv):
        return ["no spectral curves"]
    a, b = np.asarray(sample["wls"], float)[sp], np.asarray(solvent["wls"], float)[sv]
    if a.max() < b.min() - 1e-6 or a.min() > b.max() + 1e-6:
        return [f"no wavelength in common: {b.min():g}-{b.max():g} nm (solvent) vs "
                f"{a.min():g}-{a.max():g} nm (sample)"]
    return []


def describe(src, dst):
    """What differs between grids ``src`` (solvent) and ``dst`` (sample), in words."""
    out = []
    if not np.isclose(src["res_ps"], dst["res_ps"], rtol=1e-9, atol=0.0):
        out.append(f'time bins {src["res_ps"]:g} -> {dst["res_ps"]:g} ps')
    if not np.isclose(src["res_ps"] * src["nbins"], dst["res_ps"] * dst["nbins"]):
        out.append(f'record {src["res_ps"] * src["nbins"] / 1000:g} -> '
                   f'{dst["res_ps"] * dst["nbins"] / 1000:g} ns')
    sw, dw = np.asarray(src["wls"], float), np.asarray(dst["wls"], float)
    if len(sw) != len(dw) or not np.allclose(sw, dw, rtol=0.0, atol=1e-6):
        out.append(f"curves {len(sw)} -> {len(dw)} ({_sweep(sw)} -> {_sweep(dw)})")
    return out


def _sweep(wls):
    w = np.unique(np.round(np.asarray(wls, float), 6))
    if len(w) < 2:
        return f"{w[0]:g} nm" if len(w) else "-"
    step = np.median(np.diff(w))
    return f"{w[0]:g}-{w[-1]:g} nm, {step:g} nm"


def regrid_solvent(solvent, sample, first_is_irf=True):
    """``solvent`` (a read_phu record) on the grid of ``sample``.

    Returns (record, notes). The record is ``solvent`` itself when the grids
    already agree (notes empty); otherwise a copy with the sample's curves,
    wavelengths, bins and resolution, float counts, and two more keys:
    ``regridded`` (the notes) and ``grid_src`` (grid_of the original).
    Raises ValueError when regrid_problems() finds a reason it cannot be done.
    """
    g_v, g_s = grid_of(solvent), grid_of(sample)
    if grid_matches(g_v, g_s):
        return solvent, []
    problems = regrid_problems(sample, solvent, first_is_irf)
    if problems:
        raise ValueError("; ".join(problems))
    timed, filled = rebin_time(solvent["counts"], float(solvent["res_ps"]),
                               int(sample["nbins"]), float(sample["res_ps"]))
    irf_v, sv = _spectral(solvent, first_is_irf)
    irf_s, sp = _spectral(sample, first_is_irf)
    counts = np.zeros((int(sample["ncurves"]), int(sample["nbins"])))
    s_wls = np.asarray(sample["wls"], float)
    rows, outside = interp_wavelength(timed[sv], np.asarray(solvent["wls"], float)[sv], s_wls[sp])
    counts[sp] = rows
    if irf_s is not None:
        counts[irf_s] = timed[irf_v] if irf_v is not None else 0.0
    notes = describe(g_v, g_s)
    if filled > 0:
        notes.append(f"last {filled / 1000:g} ns past the solvent's record filled with its background")
    if outside.any():
        w = s_wls[sp][outside]
        notes.append(f"{int(outside.sum())} curves outside the solvent's sweep "
                     f"({w.min():g}-{w.max():g} nm) left at 0")
    out = dict(solvent)
    out.update(counts=counts, ncurves=int(sample["ncurves"]), nbins=int(sample["nbins"]),
               res_ps=float(sample["res_ps"]), wls=s_wls.copy(),
               regridded=list(notes), grid_src=g_v)
    return out, notes
