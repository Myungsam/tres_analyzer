"""Solvent scatter (Rayleigh and Raman): a model, a global fit, its removal
from a TRES map, and a per-solvent database of the fitted bands.

What the model assumes (see ARCHITECTURE.md, section 4.5):

* Every scatter band is a Gaussian in wavelength - a centre and a FWHM below
  ``MAX_BAND_FWHM_NM`` (10 nm) - times a Gaussian in time. Scattered light
  has no lifetime of its own, so it follows the excitation pulse: the time
  profile's FWHM is held within ``WIDTH_TOL`` (+/- 10 %) of the IRF FWHM,
  its centre within ``t_shift_ps`` of the IRF peak.
* The rest of the map (the sample's own emission) is a sum of IRF-convolved
  exponentials with one spectrum (DAS) per component, as in the Global
  analysis window. Lifetimes, band centres, widths and time positions are
  shared by the whole map and fitted nonlinearly; the DAS and the band
  amplitudes are linear and solved at every step (variable projection), the
  amplitudes kept >= 0.
* A band's amplitude is its counts summed over time at the band centre, so
  the band map can be rebuilt on any time binning, crop or wavelength offset
  (``scatter_map``) - that is how TRESModel removes it.

The database keeps, per solvent and excitation wavelength, each band's
centre, its Raman shift (cm-1, so it moves with another excitation), its
FWHM, its time position relative to the IRF peak and its time width relative
to the IRF FWHM. Applied to a sample, the bands are rebuilt from those
numbers on the sample's own IRF and fitted again with tight limits; only the
amplitudes are free without limit (the sample scatters as much as it does).

Each band is labelled (``band_kind``) Rayleigh, Raman, or instrument - a
line on the laser's blue side or beyond any solvent vibration, such as a
ghost of the spectrograph; ``known_raman_lines`` and ``excitation_check``
confirm a label from the solvent's listed lines and from its entries at
other excitations. scatter_fft.py finds the bands without a lifetime model;
scatter_lfft.py measures their time shapes along the wavelength axis, and a
band may carry such a measured shape in place of the IRF's (band_profile).

Nothing here touches Tk. Time is in ps of record time (not shifted by t0),
wavelengths in nm as on the map's axis.
"""
import datetime
import json
import math
import os

import numpy as np

from .fitting import FitInputError, FitStopped, exp_irf_conv
from .paths import user_dir

MAX_BAND_FWHM_NM = 10.0      # a scatter band is narrower than this
MIN_BAND_FWHM_NM = 0.2       # ... and wider than this (the fit's lower limit)
DB_CENTER_TOL_NM = 3.0       # a stored line may move this far in a sample (repeat measurements differ)
MAX_SHAPE = 8.0              # the flattest line shape a free fit may take
WIDTH_TOL = 0.10             # time FWHM = IRF FWHM x (1 +/- WIDTH_TOL)
RAYLEIGH_TOL_NM = 5.0        # a band this close to the excitation is Rayleigh
RAMAN_MAX_CM1 = 4000.0       # Stokes Raman of a solvent lies below this shift (O-H ~3400)
KINDS = ("rayleigh", "raman", "instrument")
FWHM_TO_SIGMA = 1.0 / (2.0 * math.sqrt(2.0 * math.log(2.0)))

DB_FILE = "solvent_scatter_db.json"
DB_FORMAT = "tcspc_analysis solvent scatter database"
DB_VERSION = 1


class ScatterStopped(FitStopped):
    """The fit was asked to stop."""


# ==========================================================================
# the model
# ==========================================================================
def _phi(x):
    """Standard normal CDF (vectorised, no scipy needed)."""
    from math import erf
    return 0.5 * (1.0 + np.vectorize(erf, otypes=[float])(np.asarray(x, float) / math.sqrt(2.0)))


def band_spectrum(wls, center_nm, fwhm_nm, shape=2.0):
    """Peak-normalised line shape at the wavelengths ``wls``: a Gaussian
    for shape = 2; a larger exponent makes it flatter on top and steeper at
    the sides (a "super-Gaussian", closer to a monochromator's slit
    function), at the same FWHM."""
    x = np.abs(2.0 * (np.asarray(wls, float) - center_nm) / max(float(fwhm_nm), 1e-9))
    return np.exp(-math.log(2.0) * x ** float(shape))


class IRFProfile:
    """The measured IRF curve as the time profile of the scatter.

    The IRF of a TRES record is itself scattered excitation light, with the
    detector's own shape - a shoulder and a tail after the peak that a
    Gaussian does not have. A band then follows this curve, moved to its own
    time position and stretched so that its FWHM is ``width_ps`` (the fit
    keeps that within IRF FWHM x (1 +/- WIDTH_TOL)).

    counts  the IRF curve at the file's resolution, from the start of the
    record; res_ps its bin width; peak_ps, fwhm_ps as fwhm_of() measured them.
    The level before the pulse (median of the bins earlier than 5 FWHM before
    the peak) is taken off, what is left below 0 set to 0, and the curve cut
    5 FWHM before the peak and ``tail_ps`` after it.
    """

    def __init__(self, counts, res_ps, peak_ps, fwhm_ps, tail_ps=30000.0):
        y = np.asarray(counts, float)
        self.peak_ps, self.fwhm_ps = float(peak_ps), float(fwhm_ps)
        if not (self.fwhm_ps > 0 and y.size > 2 and np.nanmax(y) > 0):
            raise ValueError("The IRF curve has no measurable peak.")
        edges = np.arange(y.size + 1) * float(res_ps)
        centre = edges[:-1] + 0.5 * res_ps
        before = centre < self.peak_ps - 5 * self.fwhm_ps
        bg = float(np.median(y[before])) if before.sum() >= 8 else 0.0
        keep = (centre >= self.peak_ps - 5 * self.fwhm_ps) & (centre <= self.peak_ps + tail_ps)
        y = np.where(keep, np.clip(y - bg, 0.0, None), 0.0)
        cum = np.concatenate(([0.0], np.cumsum(y)))
        self.edges, self.cdf = edges, cum / cum[-1]
        self.res_ps = float(res_ps)
        self.pdf = y / cum[-1]
        self._decay = {}

    def decay(self, t_edges, tau):
        """An exponential decay (lifetime ``tau``, inf: a step) started by
        this IRF, as counts per bin between ``t_edges``: what the sample's
        emission looks like through the same instrument."""
        key = float(tau)
        if key not in self._decay:
            n = self.pdf.size
            k = np.arange(n) * self.res_ps
            kern = np.ones(n) if np.isinf(key) else np.exp(-k / key)
            size = 1 << int(np.ceil(np.log2(2 * n)))
            h = np.fft.irfft(np.fft.rfft(self.pdf, size) * np.fft.rfft(kern, size), size)[:n]
            self._decay = {key: np.concatenate(([0.0], np.cumsum(np.clip(h, 0, None))))}
        cum = self._decay[key]
        return np.diff(np.interp(np.asarray(t_edges, float), self.edges, cum))

    def share(self, t_edges, t_ps, width_ps):
        """Share of the pulse in each bin between consecutive ``t_edges``,
        for a pulse at ``t_ps`` (its peak) with FWHM ``width_ps``."""
        s = max(float(width_ps), 1e-9) / self.fwhm_ps
        u = self.peak_ps + (np.asarray(t_edges, float) - t_ps) / s
        return np.diff(np.interp(u, self.edges, self.cdf, left=0.0, right=1.0))


def irf_profile_of(model):
    """IRFProfile of a TRESModel's IRF curve, or None without one."""
    if getattr(model, "irf_idx", None) is None or not model.irf_fwhm_ps > 0:
        return None
    try:
        return IRFProfile(model.phu["counts"][model.irf_idx], model.phu["res_ps"],
                          model.irf_peak_ps, model.irf_fwhm_ps)
    except ValueError:
        return None


def band_time(t_edges, t_ps, width_ps, profile=None):
    """Share of a unit-area pulse (peak at ``t_ps``, FWHM ``width_ps``) that
    falls in each bin between consecutive ``t_edges``: the measured IRF's
    shape with an IRFProfile, a Gaussian without."""
    if profile is not None:
        return profile.share(t_edges, t_ps, width_ps)
    s = max(float(width_ps), 1e-9) * FWHM_TO_SIGMA
    c = _phi((np.asarray(t_edges, float) - t_ps) / s)
    return np.diff(c)


def band_profile(t_edges, band, profile=None):
    """The time profile of ``band`` (share of its counts in each bin between
    ``t_edges``): its measured time shape when it has one - ``time_dt`` (bin
    edges in ps from the band's t_ps) and ``time_w`` (each bin's share), see
    scatter_lfft - rebinned through its running sum, else band_time."""
    if band.get("time_w"):
        dt = np.asarray(band["time_dt"], float)
        cum = np.concatenate(([0.0], np.cumsum(np.asarray(band["time_w"], float))))
        c = np.interp(np.asarray(t_edges, float) - band["t_ps"], dt, cum,
                      left=0.0, right=cum[-1])
        return np.diff(c)
    return band_time(t_edges, band["t_ps"], band["width_ps"], profile)


def scatter_map(bands, wls, t_edges, profile=None):
    """The scatter of ``bands`` on a (len(wls) x len(t_edges)-1) grid.

    Each band: dict with center_nm, fwhm_nm, t_ps, width_ps and amp (counts
    over all time at the band centre). ``profile``: see band_time."""
    wls = np.asarray(wls, float)
    out = np.zeros((wls.size, len(t_edges) - 1))
    for b in bands:
        out += b["amp"] * np.outer(band_line(wls, b), band_profile(t_edges, b, profile))
    return out


def raman_shift_cm1(excitation_nm, center_nm):
    """Raman shift (cm-1) of a band at ``center_nm`` for that excitation."""
    return 1e7 / float(excitation_nm) - 1e7 / np.asarray(center_nm, float)


def center_from_shift(excitation_nm, shift_cm1):
    """Wavelength (nm) of a band with Raman shift ``shift_cm1`` (cm-1)."""
    return 1e7 / (1e7 / float(excitation_nm) - float(shift_cm1))


def band_kind(center_nm, excitation_nm):
    """What a band at ``center_nm`` is, from where it lies against the
    excitation: 'rayleigh' within RAYLEIGH_TOL_NM of it; 'raman' on its red
    side up to RAMAN_MAX_CM1; else 'instrument' - a line on the blue side
    (anti-Stokes Raman of a solvent's C-H lines is far too weak at room
    temperature to show) or beyond any solvent vibration, such as a ghost of
    the spectrograph. Without an excitation every band is 'raman'."""
    if not excitation_nm:
        return "raman"
    if abs(center_nm - excitation_nm) <= RAYLEIGH_TOL_NM:
        return "rayleigh"
    shift = raman_shift_cm1(excitation_nm, center_nm)
    return "raman" if 0 < shift <= RAMAN_MAX_CM1 else "instrument"


# Raman lines (cm-1) of common solvents, the strong ones only: a band of a
# TRES map is several nm wide (hundreds of cm-1), so it can only be told
# which group of lines it holds.
KNOWN_RAMAN_CM1 = {
    "dmso": [(2913, "C-H sym. stretch"), (2997, "C-H asym. stretch"), (1044, "S=O stretch"),
             (700, "C-S stretch"), (668, "C-S stretch")],
    "toluene": [(3057, "aromatic C-H stretch"), (2920, "CH3 stretch"), (1210, "ring"),
                (1030, "ring C-H bend"), (1003, "ring breathing"), (787, "ring")],
    "water": [(3400, "O-H stretch"), (1640, "H-O-H bend")],
    "methanol": [(2942, "CH3 stretch"), (2837, "CH3 stretch"), (1450, "CH3 bend"),
                 (1033, "C-O stretch")],
    "ethanol": [(2974, "CH3 stretch"), (2928, "CH2 stretch"), (1454, "CH bend"),
                (1052, "C-O stretch"), (882, "C-C-O stretch")],
    "acetonitrile": [(2942, "CH3 stretch"), (2253, "C#N stretch"), (918, "C-C stretch")],
    "cyclohexane": [(2938, "CH2 stretch"), (2853, "CH2 stretch"), (1444, "CH2 bend"),
                    (802, "ring breathing")],
    "chloroform": [(3019, "C-H stretch"), (667, "C-Cl stretch"), (366, "C-Cl bend")],
}


def _solvent_key(solvent):
    return "".join(ch for ch in str(solvent or "").lower() if ch.isalnum())


def known_raman_lines(solvent, shift_cm1, tol_cm1):
    """The listed Raman lines of ``solvent`` within ``tol_cm1`` of a band's
    shift: [(shift, name), ...], nearest first; [] for a solvent not listed."""
    lines = KNOWN_RAMAN_CM1.get(_solvent_key(solvent), [])
    hits = [(abs(s - shift_cm1), s, n) for s, n in lines if abs(s - shift_cm1) <= tol_cm1]
    return [(s, n) for _, s, n in sorted(hits)]


def band_width_cm1(center_nm, fwhm_nm):
    """A band's FWHM in cm-1 at its centre."""
    return 1e7 * float(fwhm_nm) / float(center_nm) ** 2


def _entry_ref(entry):
    return float(entry.get("shift_ref_nm", entry["excitation_nm"])) - float(entry.get("wl_offset", 0.0))


def excitation_check(entry, others):
    """Raman or instrument, from how a band moves between excitations.

    A Raman line keeps its shift (cm-1) when the laser moves; a line of the
    instrument (a ghost of the spectrograph) keeps, near enough, its distance
    in nm from the laser. For each non-Rayleigh band of ``entry``, and each
    of ``others`` (entries of the same solvent at another excitation, more
    than 2 x RAYLEIGH_TOL_NM away), the band is looked for where each rule
    puts it; the rule whose prediction lands nearer a band there (within
    max(8 nm, its FWHM)) and at least twice nearer than the other wins.
    -> list (one per band of ``entry``) of None (Rayleigh, or no other
    excitation to compare with) or a dict {kind, votes, of, details}, kind
    'raman', 'instrument' or None (the excitations disagree or nothing fits).
    Wavelengths are compared on the axis without the viewer's offset."""
    ref = _entry_ref(entry)
    usable = [o for o in others
              if abs(_entry_ref(o) - ref) > 2 * RAYLEIGH_TOL_NM and o.get("bands")]
    out = []
    for b in entry["bands"]:
        c = float(b["center_nm"]) - float(entry.get("wl_offset", 0.0))
        if b.get("kind") == "rayleigh" or abs(c - ref) <= RAYLEIGH_TOL_NM or not usable:
            out.append(None)
            continue
        shift = raman_shift_cm1(ref, c)
        votes = {"raman": 0, "instrument": 0}
        details = []
        for o in usable:
            ro = _entry_ref(o)
            cands = [float(x["center_nm"]) - float(o.get("wl_offset", 0.0)) for x in o["bands"]
                     if abs(float(x["center_nm"]) - float(o.get("wl_offset", 0.0)) - ro) > RAYLEIGH_TOL_NM]
            if not cands:
                continue
            by_shift = 1e7 / (1e7 / ro - shift) if 1e7 / ro - shift > 0 else np.inf
            by_nm = ro + (c - ref)
            d_shift = min(abs(x - by_shift) for x in cands)
            d_nm = min(abs(x - by_nm) for x in cands)
            reach = max(8.0, float(b.get("fwhm_nm", 8.0)))
            near, kind = (d_shift, "raman") if d_shift <= d_nm else (d_nm, "instrument")
            far = max(d_shift, d_nm)
            if near <= reach and far >= 2 * near:
                votes[kind] += 1
            details.append((round(ro, 1), round(d_shift, 1), round(d_nm, 1)))
        n = len(details)
        kind = None
        if n:
            for k in votes:
                if votes[k] == n:
                    kind = k
        out.append({"kind": kind, "votes": votes, "of": n, "details": details} if n else None)
    return out


# ==========================================================================
# starting values
# ==========================================================================
def detect_bands(D, wls, t_edges, irf_peak_ps, irf_fwhm_ps, n_max=3,
                 excitation_nm=None, max_fwhm_nm=MAX_BAND_FWHM_NM, min_rel=0.002):
    """Starting bands for a fit: the narrow, prompt peaks of the map.

    The prompt spectrum (bins within 1.5 IRF FWHM of the IRF peak) minus
    the spectrum just after the pulse (3-6 FWHM, scaled to the same number
    of bins) leaves what lives only as long as the pulse. Its peaks that
    stand out by at least ``min_rel`` of the highest one and are no wider
    than 2 x max_fwhm_nm at half their prominence are candidates; the
    ``n_max`` most prominent are kept. -> list of band dicts (no amplitude)
    """
    D = np.asarray(D, float)
    wls = np.asarray(wls, float)
    tc = 0.5 * (np.asarray(t_edges[:-1]) + np.asarray(t_edges[1:]))
    w = max(float(irf_fwhm_ps), 1e-9)
    prompt = np.abs(tc - irf_peak_ps) <= 1.5 * w
    if not prompt.any():
        prompt[np.argmin(np.abs(tc - irf_peak_ps))] = True
    late = (tc >= irf_peak_ps + 3 * w) & (tc <= irf_peak_ps + 6 * w)
    with np.errstate(invalid="ignore"):
        e = np.nansum(D[:, prompt], axis=1)
        if late.any():
            e = e - np.nanmean(D[:, late], axis=1) * prompt.sum()
    return spectrum_bands(e, wls, float(irf_peak_ps), float(irf_fwhm_ps), n_max=n_max,
                          excitation_nm=excitation_nm, max_fwhm_nm=max_fwhm_nm, min_rel=min_rel)


def spectrum_bands(e, wls, t_ps, width_ps, n_max=3, excitation_nm=None,
                   max_fwhm_nm=MAX_BAND_FWHM_NM, min_rel=0.002, err=None):
    """Bands from a spectrum ``e`` of the scatter alone (detect_bands' prompt
    spectrum, or scatter_fft.scatter_index's amplitude): its peaks that stand
    out by at least ``min_rel`` of the highest one and are no wider than
    2 x max_fwhm_nm at half their prominence, the ``n_max`` most prominent.
    ``err`` (per wavelength): a peak must also stand above it.
    -> list of band dicts (no amplitude), sorted by wavelength"""
    from scipy.signal import find_peaks, peak_widths

    wls = np.asarray(wls, float)
    e = np.asarray(e, float)
    e = np.where(np.isfinite(e), e, 0.0)
    if wls.size < 3 or e.max() <= 0:
        return []
    step = float(np.median(np.diff(wls)))
    # pad with zeros so a band on the first or last curve is still a peak
    ep = np.concatenate(([0.0], e, [0.0]))
    idx, props = find_peaks(ep, prominence=min_rel * e.max())
    if not idx.size:
        return []
    widths = peak_widths(ep, idx, rel_height=0.5, prominence_data=(
        props["prominences"], props["left_bases"], props["right_bases"]))[0] * step
    order = np.argsort(props["prominences"])[::-1]
    bands = []
    for j in order:
        if widths[j] > 2 * max_fwhm_nm:
            continue                    # a broad emission feature, not a scatter line
        i = int(idx[j]) - 1
        if err is not None and not (props["prominences"][j] > err[i]):
            continue                    # no higher than its noise
        c = float(wls[i])
        if 0 < i < wls.size - 1:
            y0, y1, y2 = e[i - 1], e[i], e[i + 1]
            den = y0 - 2 * y1 + y2
            if den < 0:
                c += float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5)) * step
        fw = float(np.clip(widths[j], 1.0, max_fwhm_nm * 0.9))
        bands.append({"kind": band_kind(c, excitation_nm), "center_nm": c, "fwhm_nm": fw,
                      "t_ps": float(t_ps), "width_ps": float(width_ps)})
        if len(bands) >= n_max:
            break
    bands.sort(key=lambda b: b["center_nm"])
    return bands


# ==========================================================================
# the fit
# ==========================================================================
def _emission_basis(t_edges, taus, has_inf, irf_peak_ps, irf_fwhm_ps, profile=None):
    """One column per lifetime (and the offset): exponentials through the
    measured IRF with a profile, through a Gaussian IRF without."""
    taus = list(taus) + ([np.inf] if has_inf else [])
    if profile is not None:
        cols = [profile.decay(t_edges, tau) for tau in taus]
    else:
        tc = 0.5 * (t_edges[:-1] + t_edges[1:])
        cols = [exp_irf_conv(tc, tau, irf_peak_ps, irf_fwhm_ps) for tau in taus]
    cols = [c / (np.abs(c).max() or 1.0) for c in cols]
    return np.column_stack(cols) if cols else np.zeros((t_edges.size - 1, 0))


def band_line(wls, band):
    """The line shape of ``band`` at ``wls``, peak 1: its measured shape
    (line_dx / line_y, nm from the centre) moved to its centre when it has
    one, else band_spectrum (a Gaussian)."""
    if band.get("line_y"):
        # a shape-keeping cubic through the measured points: moved by a part
        # of the curve spacing, a straight-line interpolation would flatten
        # the top of the line and widen its sides
        from scipy.interpolate import PchipInterpolator
        x = np.asarray(wls, float) - band["center_nm"]
        dx = np.asarray(band["line_dx"], float)
        y = PchipInterpolator(dx, band["line_y"], extrapolate=False)(x)
        return np.where(np.isfinite(y), np.clip(y, 0.0, None), 0.0)
    return band_spectrum(wls, band["center_nm"], band["fwhm_nm"], band.get("shape", 2.0))


def _measured_lines(wr, resid, g, G, amps, bands, max_fwhm_nm):
    """Each band's line shape as the map shows it: the fitted line plus what
    the fit left over with that band's time profile, within reach of the
    band (half way to the next one, at most 2 x max_fwhm_nm). In units of
    the fitted line's peak, never below 0, and 0 at both ends.
    -> list of (dx, y) or None"""
    centres = [b["center_nm"] for b in bands]
    step = float(np.median(np.abs(np.diff(wr)))) if wr.size > 1 else 1.0
    out = []
    for k, b in enumerate(bands):
        if amps[k] <= 0:
            out.append(None)
            continue
        reach = 2.0 * max_fwhm_nm
        others = [abs(c - centres[k]) for j, c in enumerate(centres) if j != k]
        if others:
            reach = min(reach, 0.5 * min(others))
        win = np.abs(wr - centres[k]) <= reach
        if win.sum() < 3:
            out.append(None)
            continue
        gk = g[k]
        extra = resid[win] @ gk / float(gk @ gk)
        y = np.clip(amps[k] * G[win, k] + extra, 0.0, None)
        if y.max() <= 0:
            out.append(None)
            continue
        dx = wr[win] - centres[k]
        order = np.argsort(dx)
        # in units of the fitted line's peak, so a band's amplitude means the
        # same with either shape
        dx, y = dx[order], y[order] / amps[k]
        dx = np.concatenate(([dx[0] - step], dx, [dx[-1] + step]))
        y = np.concatenate(([0.0], y, [0.0]))
        out.append((dx, y))
    return out


def removal_quality(D, S, F, wls, t_edges, bands, irf_fwhm_ps):
    """How well the scatter came out, band by band.

    Over each band's cells - within max(8 nm, 1.5 FWHM) of its centre and
    3 IRF FWHM of its time - the scatter left is |D - S - F| (D minus the
    fitted scatter and emission) against |D - F| (the scatter that was there):
    removed = 1 - sum|D - S - F| / sum|D - F|. Counting noise cannot be taken
    out: noise_floor is what Poisson noise alone leaves (sqrt(2/pi) x the
    standard deviation of each cell), so removed can at best reach
    1 - noise_floor. undershoot is how far the cleaned spectrum over the
    pulse dips below 0, against the peak of the scatter in that spectrum
    (a line taken out too wide or too strong). -> list of dicts, one per band
    """
    tc = 0.5 * (np.asarray(t_edges[:-1]) + np.asarray(t_edges[1:]))
    wls = np.asarray(wls, float)
    rows = np.isfinite(D).all(axis=1)
    out = []
    for b in bands:
        reach = max(8.0, 1.5 * b.get("fwhm_nm", 8.0))
        r = rows & (np.abs(wls - b["center_nm"]) <= reach)
        t = np.abs(tc - b["t_ps"]) <= 3.0 * irf_fwhm_ps
        if not r.any() or not t.any() or b.get("amp", 0) <= 0:
            out.append(None)
            continue
        Db, Sb, Fb = D[np.ix_(r, t)], S[np.ix_(r, t)], F[np.ix_(r, t)]
        there = float(np.abs(Db - Fb).sum())
        left = float(np.abs(Db - Sb - Fb).sum())
        noise = float((np.sqrt(np.clip(Db, 0, None) + 1.0) * math.sqrt(2.0 / math.pi)).sum())
        spec_s = Sb.sum(axis=1)
        spec_c = (Db - Sb - Fb).sum(axis=1)
        out.append({"removed": 1.0 - left / there if there > 0 else 0.0,
                    "noise_floor": min(noise / there, 1.0) if there > 0 else 1.0,
                    "undershoot": float(max(0.0, -spec_c.min()) / spec_s.max()) if spec_s.max() > 0 else 0.0})
    return out


def fit_scatter(D, wls, t_edges, irf_peak_ps, irf_fwhm_ps, bands, *,
                taus=(), taus_fixed=None, has_inf=False,
                fix_center=False, fix_fwhm=False, fix_t=False, fix_width=False,
                fix_shape=True, max_shape=MAX_SHAPE,
                center_tol_nm=None, max_fwhm_nm=MAX_BAND_FWHM_NM,
                width_tol=WIDTH_TOL, t_shift_ps=None, excitation_nm=None,
                tau_min_ps=None, profile=None, weighting=None, stop=None, max_nfev=200):
    """Global fit of scatter bands plus the sample's emission to a map.

    D        (n_w x n_t) counts, background already removed; NaN rows
             (masked curves) are left out
    wls      (n_w) nm;  t_edges (n_t + 1) bin edges, ps of record time
    bands    starting bands (detect_bands, or bands_from_entry). A band with
             a measured line shape (line_dx / line_y, see band_line) keeps
             that shape: only its centre, time and amplitude are fitted
    taus     starting lifetimes of the emission (ps); ``taus_fixed`` per tau
    fix_*    hold that band parameter (all bands) at its starting value.
             fix_shape (default) keeps every line a Gaussian (shape = 2, or
             the band's own "shape"); free, it may go up to max_shape
    center_tol_nm  how far a free centre may move (None: 2 x max_fwhm_nm)
    t_shift_ps     how far a free time position may move from its start
                   (None: one IRF FWHM)
    width_tol      the time FWHM stays within IRF FWHM x (1 +/- width_tol)
    tau_min_ps     shortest emission lifetime (None: one IRF FWHM). An
                   emission with a free spectrum and a lifetime much shorter
                   than the pulse looks just like scatter and would take it
    profile  IRFProfile: the bands follow the measured IRF (else a Gaussian)
    weighting None (default): all cells alike. "poisson": each cell weighs
             1 / sqrt(counts + 1), so that weak lines count as much as their
             noise allows next to a Rayleigh line of millions of counts. On the
             DMSO / toluene records it took out less (the line shape, not the
             noise, limits the fit there), hence not the default
    stop     threading.Event: raises ScatterStopped when set

    -> dict: bands (fitted, with amp and measured_dx / measured_y, the line
       as this map shows it), taus, das (n_w x m), S (scatter map), F
       (emission model), resid, rms, chi2 (weighted, per cell), quality
       (removal_quality), rows (used rows), warnings
    """
    from scipy.linalg import cho_factor, solve_triangular
    from scipy.optimize import least_squares, nnls       # fitting.py loads scipy lazily too

    D = np.asarray(D, float)
    wls = np.asarray(wls, float)
    t_edges = np.asarray(t_edges, float)
    if D.shape != (wls.size, t_edges.size - 1):
        raise FitInputError("The map, its wavelengths and its time bins do not match.")
    if not bands:
        raise FitInputError("There is no scatter band to fit: detect bands, or load a "
                            "solvent from the database.")
    if not (irf_fwhm_ps > 0 and np.isfinite(irf_fwhm_ps)):
        raise FitInputError("The scatter fit needs the IRF width (FWHM above 0 ps): "
                            "the time profile of the scatter is tied to it.")
    if not (0 <= width_tol < 1):
        raise FitInputError("The width tolerance must be between 0 and 1.")
    if weighting not in (None, "none", "poisson"):
        raise FitInputError(f"Unknown weighting {weighting!r}.")
    taus = [float(x) for x in taus]
    if any(not (x > 0) for x in taus):
        raise FitInputError("Every emission lifetime must be above 0 ps.")
    taus_fixed = list(taus_fixed) if taus_fixed is not None else [False] * len(taus)

    rows = np.isfinite(D).all(axis=1)
    if rows.sum() < 2:
        raise FitInputError("Fewer than two unmasked curves are left to fit.")
    Dr = D[rows]
    wr = wls[rows]
    span = float(t_edges[-1] - t_edges[0])
    w_lo, w_hi = irf_fwhm_ps * (1 - width_tol), irf_fwhm_ps * (1 + width_tol)
    c_tol = 2 * max_fwhm_nm if center_tol_nm is None else float(center_tol_nm)
    t_tol = irf_fwhm_ps if t_shift_ps is None else float(t_shift_ps)
    # Poisson weights from the data (background removed: a cell near 0
    # weighs as one of a single count)
    Wt = 1.0 / np.sqrt(np.clip(Dr, 0.0, None) + 1.0) if weighting == "poisson" else None

    # -- the free parameters: (band, key) or ("tau", j), start, lo, hi
    bands = [dict(b) for b in bands]
    free = []

    def add(ref, x0, lo, hi):
        if hi - lo <= 1e-12:
            return
        free.append((ref, float(np.clip(x0, lo + 1e-9 * (hi - lo), hi - 1e-9 * (hi - lo))),
                     float(lo), float(hi)))

    for k, b in enumerate(bands):
        measured = bool(b.get("line_y"))
        b["width_ps"] = float(np.clip(b.get("width_ps", irf_fwhm_ps), w_lo, w_hi))
        b["fwhm_nm"] = float(np.clip(b["fwhm_nm"], MIN_BAND_FWHM_NM, max_fwhm_nm))
        b["shape"] = float(np.clip(b.get("shape", 2.0), 2.0, max(max_shape, 2.0)))
        if not fix_center:
            add((k, "center_nm"), b["center_nm"], b["center_nm"] - c_tol, b["center_nm"] + c_tol)
        if not fix_fwhm and not measured:
            add((k, "fwhm_nm"), b["fwhm_nm"], MIN_BAND_FWHM_NM, max_fwhm_nm)
        if not fix_shape and not measured:
            add((k, "shape"), b["shape"], 2.0, max_shape)
        if not fix_t:
            add((k, "t_ps"), b["t_ps"], b["t_ps"] - t_tol, b["t_ps"] + t_tol)
        if not fix_width:
            add((k, "width_ps"), b["width_ps"], w_lo, w_hi)
    tau_lo = float(irf_fwhm_ps if tau_min_ps is None else max(tau_min_ps, 1e-3))
    tau_hi = max(1e3 * span, 10.0 * tau_lo)
    for j, tau in enumerate(taus):
        if not taus_fixed[j]:
            add(("tau", j), math.log10(np.clip(tau, tau_lo, tau_hi)),
                math.log10(tau_lo), math.log10(tau_hi))
    cur_taus = list(taus)

    def unpack(x):
        for (ref, *_), v in zip(free, x):
            if ref[0] == "tau":
                cur_taus[ref[1]] = 10.0 ** v
            else:
                bands[ref[0]][ref[1]] = float(v)

    def amplitudes(M, rhs):
        """Band amplitudes >= 0 from the K x K normal equations."""
        M = M + np.eye(len(bands)) * (1e-12 * np.trace(M) + 1e-300)
        L = np.tril(cho_factor(M, lower=True)[0])
        return nnls(L.T, solve_triangular(L, rhs, lower=True))[0]

    def solve(x):
        """The linear part for the nonlinear ``x``:
        (amps, das, S, F, plain residual, weighted projected residual, g, G)."""
        if stop is not None and stop.is_set():
            raise ScatterStopped()
        unpack(x)
        C = _emission_basis(t_edges, cur_taus, has_inf, irf_peak_ps, irf_fwhm_ps, profile)
        m = C.shape[1]
        G = np.column_stack([band_line(wr, b) for b in bands])
        g = np.vstack([band_profile(t_edges, b, profile) for b in bands])
        if Wt is None:
            # one projection for every curve: the emission basis is shared
            if m:
                Q, _ = np.linalg.qr(C)
                proj = lambda A: A - (A @ Q) @ Q.T           # noqa: E731 - rows of A
            else:
                proj = lambda A: A                            # noqa: E731
            Pg, PD = proj(g), proj(Dr)
            # band k's column is G[:, k] (x) Pg[k]: M = (G'G) * (Pg Pg')
            amps = amplitudes((G.T @ G) * (Pg @ Pg.T), np.einsum("ik,ik->k", G, PD @ Pg.T))
            S = (G * amps) @ g
            if m:
                das = np.linalg.lstsq(C, (Dr - S).T, rcond=None)[0].T
            else:
                das = np.zeros((Dr.shape[0], 0))
            wres = PD - (G * amps) @ Pg
        else:
            # each curve has its own weights, so its own projection
            y = Wt * Dr                                   # (n, t)
            Wg = Wt[:, None, :] * g[None]                 # (n, K, t)
            if m:
                Q, R = np.linalg.qr(Wt[:, :, None] * C[None])        # (n, t, m), (n, m, m)
                y = y - np.einsum("itm,im->it", Q, np.einsum("itm,it->im", Q, y))
                Wg = Wg - np.einsum("itm,ikm->ikt", Q, np.einsum("itm,ikt->ikm", Q, Wg))
            X = G[:, :, None] * Wg                        # (n, K, t)
            amps = amplitudes(np.einsum("ikt,ilt->kl", X, X), np.einsum("ikt,it->k", X, y))
            S = (G * amps) @ g
            if m:
                rhs = np.einsum("itm,it->im", Q, Wt * (Dr - S))
                das = np.linalg.solve(R, rhs[:, :, None])[:, :, 0]
            else:
                das = np.zeros((Dr.shape[0], 0))
            wres = y - np.einsum("k,ikt->it", amps, X)
        F = das @ C.T if m else np.zeros_like(Dr)
        return amps, das, S, F, (Dr - S - F), wres, g, G

    x0 = np.array([f[1] for f in free])
    if free:
        sol = least_squares(lambda x: solve(x)[5].ravel(), x0,
                            bounds=([f[2] for f in free], [f[3] for f in free]),
                            x_scale="jac", max_nfev=max_nfev)
        x = sol.x
        converged = bool(sol.success)
    else:
        x, converged = x0, True
    amps, das_r, S_r, F_r, R_r, W_r, g_fit, G_fit = solve(x)

    lines = _measured_lines(wr, R_r, g_fit, G_fit, amps, bands, max_fwhm_nm)
    for b, a, line in zip(bands, amps, lines):
        b["amp"] = float(a)
        b["kind"] = b.get("kind") or band_kind(b["center_nm"], excitation_nm)
        if line is not None:
            b["measured_dx"], b["measured_y"] = line[0].tolist(), line[1].tolist()
    # Raman shifts count from the fitted Rayleigh line when there is one
    ray = [b for b in bands if b["amp"] > 0 and band_kind(b["center_nm"], excitation_nm) == "rayleigh"]
    ref = max(ray, key=lambda b: b["amp"])["center_nm"] if ray else excitation_nm
    for b in bands:
        if ref:
            b["shift_cm1"] = raman_shift_cm1(ref, b["center_nm"])
        b["t_offset_ps"] = b["t_ps"] - irf_peak_ps
        b["width_ratio"] = b["width_ps"] / irf_fwhm_ps

    def full(A):
        out = np.full((wls.size,) + A.shape[1:], np.nan)
        out[rows] = A
        return out

    S_full, F_full = full(S_r), full(F_r)
    quality = removal_quality(D, S_full, F_full, wls, t_edges, bands, irf_fwhm_ps)

    warnings = []
    for (ref, _, lo, hi), v in zip(free, x):
        if min(v - lo, hi - v) <= 1e-3 * (hi - lo):
            name = (f"tau {ref[1] + 1}" if ref[0] == "tau"
                    else f"band {ref[0] + 1} {ref[1]}")
            warnings.append(f"{name} ended at its limit")
    step = float(np.median(np.diff(wls))) if wls.size > 1 else 0.0
    for k, b in enumerate(bands):
        if b["amp"] <= 0:
            warnings.append(f"band {k + 1} ({b['center_nm']:.1f} nm) has no amplitude: "
                            "it is not in this map")
        elif step and not b.get("line_y") and b["fwhm_nm"] < step:
            warnings.append(f"band {k + 1} is narrower ({b['fwhm_nm']:.1f} nm) than the "
                            f"curve spacing ({step:.1f} nm): its width is not resolved")
        q = quality[k]
        if q is not None and q["removed"] < min(0.9, 1.0 - q["noise_floor"] - 0.05):
            warnings.append(f"band {k + 1}: only {100 * q['removed']:.0f} % of it was taken out "
                            f"(noise allows {100 * (1 - q['noise_floor']):.0f} %)")
        if q is not None and q["undershoot"] > 0.02:
            warnings.append(f"band {k + 1}: the cleaned spectrum dips {100 * q['undershoot']:.1f} % "
                            "of the line below 0")
    if not converged:
        warnings.append("the fit stopped before it converged")

    return {"bands": bands, "taus": list(cur_taus), "has_inf": bool(has_inf),
            "das": full(das_r), "S": S_full, "F": F_full, "resid": full(R_r),
            "rms": float(np.sqrt(np.mean(R_r ** 2))),
            "chi2": float(np.mean(W_r ** 2)) if Wt is not None else None,
            "weighting": "poisson" if Wt is not None else "none",
            "quality": quality, "rows": rows,
            "irf_peak_ps": float(irf_peak_ps), "irf_fwhm_ps": float(irf_fwhm_ps),
            "excitation_nm": excitation_nm, "width_tol": width_tol,
            "time_shape": "irf" if profile is not None else "gaussian",
            "max_fwhm_nm": max_fwhm_nm, "converged": converged, "warnings": warnings}


# ==========================================================================
# the solvent database
# ==========================================================================
def default_db_path():
    """Where the database is kept: the file named by the environment variable
    TCSPC_SOLVENT_DB, else solvent_scatter_db.json in the program's own folder
    (the one that holds Data, see paths.user_dir)."""
    return os.environ.get("TCSPC_SOLVENT_DB") or os.path.join(user_dir(), DB_FILE)


def entry_from_fit(res, solvent, excitation_nm, source="", note="", wl_offset=0.0):
    """A database entry from a fit of a pure-solvent map (fit_scatter).

    Wavelengths are stored as the map showed them; ``wl_offset`` (the
    viewer's OFFSET at the time) is stored with them, so that a sample shown
    with another offset gets the lines where they fall on its own axis."""
    name = str(solvent).strip()
    if not name:
        raise ValueError("Give the solvent a name.")
    if not (excitation_nm and excitation_nm > 0):
        raise ValueError("The excitation wavelength is needed to store Raman shifts.")
    kept = [b for b in res["bands"] if b["amp"] > 0]
    if not kept:
        raise ValueError("The fit found no scatter band with an amplitude above 0.")
    top = max(b["amp"] for b in kept)
    # Raman shifts count from the Rayleigh line where the fit found one (the
    # excitation as this map's axis shows it), else from ``excitation_nm``
    ray = [b for b in kept if band_kind(b["center_nm"], excitation_nm) == "rayleigh"]
    ref = max(ray, key=lambda b: b["amp"])["center_nm"] if ray else float(excitation_nm)
    bands = []
    for b in sorted(kept, key=lambda b: b["center_nm"]):
        kind = b.get("kind") if b.get("kind") in KINDS else band_kind(b["center_nm"], excitation_nm)
        bands.append({
            "kind": kind,
            "center_nm": round(b["center_nm"], 3),
            "shift_cm1": round(raman_shift_cm1(ref, b["center_nm"]), 1),
            "fwhm_nm": round(b["fwhm_nm"], 3),
            "shape": round(b.get("shape", 2.0), 3),
            "t_offset_ps": round(b["t_ps"] - res["irf_peak_ps"], 2),
            "width_ps": round(b["width_ps"], 2),
            "width_ratio": round(b["width_ps"] / res["irf_fwhm_ps"], 4),
            "rel_amp": round(b["amp"] / top, 5)})
        if b.get("measured_y"):
            bands[-1]["line_dx"] = [round(v, 3) for v in b["measured_dx"]]
            bands[-1]["line_y"] = [round(v, 5) for v in b["measured_y"]]
    return {"solvent": name, "excitation_nm": float(excitation_nm), "shift_ref_nm": round(ref, 3),
            "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "source": os.path.basename(source or ""), "note": str(note),
            "wl_offset": float(wl_offset),
            "irf_fwhm_ps": round(res["irf_fwhm_ps"], 2), "rms": res["rms"],
            "time_shape": res.get("time_shape", "gaussian"),
            "bands": bands}


def bands_from_entry(entry, irf_peak_ps, irf_fwhm_ps, excitation_nm=None,
                     width_tol=WIDTH_TOL, wl_offset=None, measured_lines=True):
    """Starting bands for a sample from a database entry.

    Raman bands keep their shift: with another excitation wavelength they
    move to where that shift puts them (Rayleigh goes to the excitation, an
    instrument line keeps its distance in nm from it).
    The time width is the stored ratio times the sample's IRF FWHM, kept in
    the +/- width_tol range; the time position the stored offset from the
    sample's IRF peak. ``wl_offset``: the OFFSET the sample is shown with -
    the stored wavelengths move by its difference from the entry's own."""
    move = 0.0 if wl_offset is None else float(wl_offset) - float(entry.get("wl_offset", 0.0))
    entry = dict(entry, excitation_nm=entry["excitation_nm"] + move,
                 shift_ref_nm=entry.get("shift_ref_nm", entry["excitation_nm"]) + move,
                 bands=[dict(b, center_nm=b["center_nm"] + move) for b in entry["bands"]])
    exc0 = float(entry["excitation_nm"])
    exc = float(excitation_nm) if excitation_nm else exc0
    moved = abs(exc - exc0) > 1e-6
    # where the shifts count from: the stored Rayleigh line, moved as far as
    # the excitation moved
    ref = float(entry.get("shift_ref_nm", exc0)) + (exc - exc0)
    out = []
    for b in entry["bands"]:
        kind = b.get("kind") if b.get("kind") in KINDS else "raman"
        if kind == "raman" and band_kind(float(b["center_nm"]), exc0) == "instrument":
            kind = "instrument"         # stored before 'instrument' was a kind
        if not moved:
            c = float(b["center_nm"])
        elif kind in ("rayleigh", "instrument"):
            # Rayleigh sits on the laser; an instrument line keeps its
            # distance from it in nm, not a Raman shift (excitation_check)
            c = exc + (float(b["center_nm"]) - exc0)
        else:
            c = center_from_shift(ref, b["shift_cm1"])
        ratio = float(np.clip(b.get("width_ratio", 1.0), 1 - width_tol, 1 + width_tol))
        out.append({"kind": kind, "center_nm": c, "fwhm_nm": float(b["fwhm_nm"]),
                    "shape": float(b.get("shape", 2.0)),
                    "t_ps": float(irf_peak_ps) + float(b.get("t_offset_ps", 0.0)),
                    "width_ps": ratio * float(irf_fwhm_ps),
                    "amp": float(b.get("rel_amp", 1.0))})
        if measured_lines and b.get("line_y"):
            out[-1]["line_dx"], out[-1]["line_y"] = list(b["line_dx"]), list(b["line_y"])
    return out


class SolventDB:
    """The per-solvent scatter bands, kept in one JSON file.

    One entry per (solvent, excitation wavelength): adding an entry with the
    same solvent name (case ignored) and excitation within 0.5 nm replaces it.
    """

    def __init__(self, path=None, load=True):
        self.path = path or default_db_path()
        self.entries = []
        self.load_error = None       # set when the file could not be read
        if load:
            self.load()

    @classmethod
    def open_or_empty(cls, path=None):
        """The database, or an empty one that refuses to write when the file
        is there but cannot be read (so it is never overwritten by mistake)."""
        db = cls(path, load=False)
        try:
            db.load()
        except (OSError, ValueError) as exc:
            db.entries, db.load_error = [], str(exc)
        return db

    def load(self):
        if not os.path.exists(self.path):
            self.entries = []
            return self
        with open(self.path, encoding="utf-8") as fh:
            try:
                data = json.load(fh)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{self.path} is not valid JSON: {exc}") from None
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            raise ValueError(f"{self.path} is not a solvent scatter database.")
        self.entries = data["entries"]
        return self

    def save(self):
        if self.load_error:
            raise OSError(f"{self.path} could not be read ({self.load_error}); "
                          "it is left as it is.")
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"format": DB_FORMAT, "version": DB_VERSION,
                       "entries": self.entries}, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)          # a crash mid-write leaves the old file

    @staticmethod
    def _same(a, b):
        return (a["solvent"].strip().lower() == b["solvent"].strip().lower()
                and abs(a["excitation_nm"] - b["excitation_nm"]) < 0.5)

    def add(self, entry):
        """Add ``entry`` (or replace the one it matches) and save. -> replaced?"""
        for i, e in enumerate(self.entries):
            if self._same(e, entry):
                self.entries[i] = entry
                self.save()
                return True
        self.entries.append(entry)
        self.entries.sort(key=lambda e: (e["solvent"].lower(), e["excitation_nm"]))
        self.save()
        return False

    def remove(self, index):
        del self.entries[index]
        self.save()

    @staticmethod
    def label(entry):
        note = f' - {entry["note"]}' if entry.get("note") else ""
        return f'{entry["solvent"]} @ {entry["excitation_nm"]:g} nm ({len(entry["bands"])} bands){note}'

    def labels(self):
        return [self.label(e) for e in self.entries]

    def find(self, solvent, excitation_nm=None):
        """The entry of ``solvent`` whose excitation is nearest, or None."""
        hits = [e for e in self.entries
                if e["solvent"].strip().lower() == str(solvent).strip().lower()]
        if not hits:
            return None
        if excitation_nm is None:
            return hits[0]
        return min(hits, key=lambda e: abs(e["excitation_nm"] - excitation_nm))
