"""Pinned decays: the decay at a wavelength, averaged over a band of curves.

A pin is (centre, band width) in the nm on show. The decay it captures is the
mean of the curves whose wavelength lies inside centre +/- width / 2. The
curves sit on the spectrograph's grid (every 2 or 5 nm), so the band that is
actually averaged is the part of the grid inside that window: 10 nm around
550 nm on a 2 nm grid at even wavelengths is 546-554 nm (545 and 555 are not
measured), around 425 nm it is 420-430 nm. With a window narrower than one
step no curve may lie inside it; the nearest curve is taken then.

Only numpy here - the viewer draws and exports what these functions return.
"""
import warnings

import numpy as np

# a curve on the edge of the window belongs to it: 425 +/- 5 takes 420 and 430
EDGE_NM = 1e-6


def band_indices(wls, center, width, mask_rows=None):
    """Indices of the curves averaged for a pin at ``center`` nm, ``width`` nm wide.

    Masked curves (``mask_rows`` True) are left out. When no unmasked curve
    lies inside the window the nearest unmasked one is taken; with every
    curve masked the result is empty.
    """
    wls = np.asarray(wls, float)
    usable = np.ones(wls.size, bool) if mask_rows is None else ~np.asarray(mask_rows, bool)
    if not usable.any():
        return np.array([], int)
    half = max(float(width), 0.0) / 2.0
    inside = np.nonzero(usable & (np.abs(wls - center) <= half + EDGE_NM))[0]
    if inside.size:
        return inside
    cand = np.nonzero(usable)[0]
    return np.array([cand[int(np.argmin(np.abs(wls[cand] - center)))]])


def band_label(wls, idx):
    """'546-554 nm' (or '550 nm' for one curve) for the curves ``idx``."""
    if not len(idx):
        return "-"
    lo, hi = float(wls[idx].min()), float(wls[idx].max())
    return f"{lo:g} nm" if lo == hi else f"{lo:g}-{hi:g} nm"


def _band_mean(A, idx):
    if not len(idx):
        return np.full(A.shape[1], np.nan)
    with warnings.catch_warnings():         # an all-NaN time bin stays NaN
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(A[idx, :], axis=0)


def sample_decay(model, center, width):
    """The map's decay averaged over the band: (counts per bin, curve indices)."""
    idx = band_indices(model.wls, center, width, model.mask_rows)
    return _band_mean(model.E, idx), idx


def solvent_matrix(model):
    """The loaded solvent as it would be taken off the sample: scale x the
    rebinned record, its own mean over the background window removed when
    the background is subtracted. None without a solvent."""
    if model.S_raw is None:
        return None
    S = model.solvent_scale * model.S_raw
    if model.bg_sub:
        i0, i1 = model.bg_slice()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            S = S - np.nanmean(S[:, i0:i1], axis=1)[:, None]
    return S


def solvent_decay(model, center, width):
    """The solvent's decay over the same band: (counts per bin, indices) or (None, idx)."""
    idx = band_indices(model.wls, center, width, model.mask_rows)
    S = solvent_matrix(model)
    if S is None:
        return None, idx
    return _band_mean(S, idx), idx


def pin_name(center, width):
    """The legend / column name of a pin: '550 nm (BW 10)'."""
    return f"{center:g} nm (BW {width:g})"


def decay_table(model, pins, center=None, width=None):
    """Everything the decay export writes, as columns over the display time.

    Returns (times, columns) with columns a list of dicts
    {"name", "kind", "center", "width", "band", "n", "values"}, kind one of
    "solvent", "pin", "irf". The solvent - always there while one is loaded,
    at the band in the boxes (``center``, ``width``) - comes first, then the
    pins in the order they were made, then the IRF curve (raw counts).
    """
    m = model
    cols = []
    if m.S_raw is not None and center is not None:
        y, idx = solvent_decay(m, center, width)
        cols.append(dict(name=f"solvent {pin_name(center, width)}", kind="solvent",
                         center=center, width=width, band=band_label(m.wls, idx),
                         n=len(idx), values=y))
    for c, w in pins:
        y, idx = sample_decay(m, c, w)
        cols.append(dict(name=pin_name(c, w), kind="pin", center=c, width=w,
                         band=band_label(m.wls, idx), n=len(idx), values=y))
    if m.irf is not None:
        cols.append(dict(name=f"IRF {m.irf_wl:g} nm", kind="irf", center=m.irf_wl,
                         width=0.0, band=f"{m.irf_wl:g} nm", n=1,
                         values=np.asarray(m.irf, float)))
    return np.asarray(m.times, float), cols
