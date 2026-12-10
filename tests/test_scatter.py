"""1.8: solvent scatter (Rayleigh / Raman) removal and the solvent database (tcspc_analysis/scatter.py,
dialogs/scatter.py). Needs no measurement: the records are synthetic .phu files written here.

    python test_scatter.py            every section
    python test_scatter.py SC-5       one section

SC-1  the band map is the same counts on any binning (a band is counts in nm and ps of the record)
SC-2  a pure solvent: detect_bands finds the bands, fit_scatter puts them back where they were made, with the
      time width inside IRF FWHM +/- 10 % and the line FWHM below 10 nm, and takes > 98 % of them out
SC-3  the database: save, read back, replace the same solvent + excitation, an unreadable file is not overwritten
SC-4  bands_from_entry: same excitation -> same lines; another excitation -> Raman keeps its shift in cm-1
SC-5  a sample: the solvent's entry, fitted again with tight limits, takes the scatter out and leaves the emission
SC-6  TRESModel: removal on / off, across BIN, crop, OFFSET, t0 and copy_settings_from
SC-8  a sample whose lines moved (repeat measurement): the stored centres are refitted within +/-3 nm
SC-9  a line that is not a Gaussian: its measured shape goes into the database and takes out more; the
      removal figures; Poisson weighting
SC-10 Rayleigh / Raman / instrument labels, the listed solvent lines, the check across excitations
SC-12 the FFT views' numbers: the time-axis scatter index (the pulse-shaped part of each row without a
      lifetime model, bands found in it); the wavelength axis (the sharp part of each spectrum, the bands'
      time shapes without a time model, a line that lasts shows late counts)
SC-13 the lambda-FFT line fit (Method of the Scatter window): on 2 nm curves it takes the lines out, leaves a
      broad emission, finds centres put 1 nm off; on 5 nm curves it warns; bands outside the map are left out;
      the free line shape (line_free) on a line that is not a Gaussian; a stored map piece on another grid;
      a weak Raman line tied to the Rayleigh line's time shape (c, dt, gamma found; closer than untied)
SC-7  the window (needs Tk and a display): detect, fit, save, load, apply, switch off in the main window
"""
import os
import struct
import sys
import tempfile
import time
import traceback

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="tcspc_scatter_")
os.environ["TCSPC_SOLVENT_DB"] = os.path.join(TMP, "db.json")      # never the program folder's

from tcspc_analysis import scatter as sc            # noqa: E402
from tcspc_analysis import scatter_fft as sf        # noqa: E402
from tcspc_analysis import scatter_lfft as lf       # noqa: E402
from tcspc_analysis.model import TRESModel          # noqa: E402
from tcspc_analysis.phu import read_phu             # noqa: E402

ONLY = [a for a in sys.argv[1:] if not a.startswith("-")]
fails = []
_cur = [""]


def check(name, ok, detail=""):
    name = f"{_cur[0]}: {name}"
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def _raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    return False


def section(item):
    go = not ONLY or item in ONLY
    _cur[0] = item
    return go


# --------------------------------------------------------------------------
# synthetic records
# --------------------------------------------------------------------------
RES = 8.0                       # ps per bin
NBINS = 4000
EXC = 450.0                     # excitation, nm
WLS = np.arange(400.0, 700.1, 4.0)
PEAK = 8000.0                   # IRF peak, ps of record
SHIFT = 2900.0                  # the Raman line's shift, cm-1
RAMAN = sc.center_from_shift(EXC, SHIFT)


def irf_shape(t):
    """An IRF that is not a Gaussian: a peak, a shoulder 1 ns later and a tail, like the real detector."""
    g = np.exp(-0.5 * ((t - PEAK) / 60.0) ** 2)
    shoulder = 0.04 * np.exp(-0.5 * ((t - PEAK - 1000.0) / 150.0) ** 2)
    tail = 0.01 * np.where(t > PEAK, np.exp(-(t - PEAK) / 800.0), 0.0) * (1 - np.exp(-0.5 * ((t - PEAK) / 60.0) ** 2))
    return g + shoulder + tail


def write_phu(path, counts, wls):
    """A .phu with these counts (curves x bins) at these wavelengths (read_phu's tags only)."""
    ncurves, nbins = counts.shape
    tags = [("HistoResult_NumberOfCurves", -1, 0x10000008, ncurves)]
    for i in range(ncurves):
        tags += [("HistResDscr_HistogramBins", i, 0x10000008, nbins),
                 ("HistResDscr_DataOffset", i, 0x10000008, None),
                 ("HistResDscr_MDescResolution", i, 0x20000008, RES * 1e-12),
                 ("ParValue0", i, 0x20000008, float(wls[i]))]
    tags.append(("Header_End", -1, 0xFFFF0008, 0))
    size = 16 + 48 * len(tags)
    out = bytearray(b"PQHISTO\x00" + b"1.0\x00\x00\x00\x00\x00")
    for name, idx, typ, val in tags:
        if name == "HistResDscr_DataOffset":
            val = size + 4 * nbins * idx
        out += name.encode("ascii").ljust(32, b"\x00") + struct.pack("<i", idx) + struct.pack("<I", typ)
        out += struct.pack("<d", val) if isinstance(val, float) else struct.pack("<q", int(val))
    out += np.clip(np.rint(counts), 0, None).astype("<u4").tobytes()
    with open(path, "wb") as fh:
        fh.write(out)
    return path


def records():
    """(solvent path, sample path, emission map of the sample (without noise or background))."""
    rng = np.random.default_rng(7)
    t = (np.arange(NBINS) + 0.5) * RES
    irf = irf_shape(t)
    pulse = irf / irf.sum()
    lines = sc.band_spectrum(WLS, EXC + 0.4, 7.0)[:, None] * 2e6 + \
        sc.band_spectrum(WLS, RAMAN, 8.0)[:, None] * 1.2e5
    scatter = lines * pulse[None, :]
    # the sample's emission: one decay of 2.5 ns, a broad band at 560 nm, started by the same pulse
    decay = np.convolve(pulse, np.exp(-np.arange(NBINS) * RES / 2500.0))[:NBINS]
    emission = 4e5 * np.exp(-0.5 * ((WLS - 560.0) / 45.0) ** 2)[:, None] * decay[None, :]
    bg = 3.0
    irf_curve = rng.poisson(5e5 * pulse + bg)
    solv = rng.poisson(scatter + bg)
    samp = rng.poisson(0.5 * scatter + emission + bg)
    wls = np.concatenate(([EXC], WLS))
    p1 = write_phu(os.path.join(TMP, "solvent.phu"), np.vstack([irf_curve, solv]), wls)
    p2 = write_phu(os.path.join(TMP, "sample.phu"), np.vstack([irf_curve, samp]), wls)
    return p1, p2, emission


SOLV, SAMP, EMISSION = records()


def fit_window(m, before=2000.0, after=8000.0):
    edges = m.t_edges_record()
    sel = np.nonzero((edges[:-1] >= m.irf_peak_ps - before) & (edges[1:] <= m.irf_peak_ps + after))[0]
    return sel[0], sel[-1] + 1


def solvent_fit():
    m = TRESModel(read_phu(SOLV))
    i0, i1 = fit_window(m)
    edges = m.t_edges_record()[i0:i1 + 1]
    D = m.E[:, i0:i1]
    bands = sc.detect_bands(D, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, n_max=4, excitation_nm=EXC)
    res = sc.fit_scatter(D, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, bands, excitation_nm=EXC,
                         profile=sc.irf_profile_of(m))
    return m, D, bands, res


# --------------------------------------------------------------------------
if section("SC-1"):
    bands = [{"center_nm": 500.0, "fwhm_nm": 6.0, "t_ps": 1000.0, "width_ps": 80.0, "amp": 1e4}]
    wls = np.arange(480.0, 520.1, 2.0)
    fine = sc.scatter_map(bands, wls, np.arange(0.0, 4000.1, 4.0))
    coarse = sc.scatter_map(bands, wls, np.arange(0.0, 4000.1, 32.0))
    check("rebinning by 8 keeps every count", np.allclose(fine.reshape(wls.size, -1, 8).sum(2), coarse))
    check("the total over time at the centre is the amplitude", abs(fine[10].sum() - 1e4) < 1e-6 * 1e4)
    check("the line is a Gaussian of that FWHM", np.isclose(sc.band_spectrum(503.0, 500.0, 6.0), 0.5))
    m = TRESModel(read_phu(SOLV))
    prof = sc.irf_profile_of(m)
    share = prof.share(m.t_edges_record(), m.irf_peak_ps, m.irf_fwhm_ps)
    check("the measured-IRF profile has unit area", abs(share.sum() - 1) < 1e-3, share.sum())
    wide = prof.share(np.arange(0.0, NBINS * RES + 1, 1.0), m.irf_peak_ps, 1.1 * m.irf_fwhm_ps)
    above = np.nonzero(wide >= wide.max() / 2)[0]
    check("stretching the profile stretches its FWHM", abs((above[-1] - above[0] + 1) / (1.1 * m.irf_fwhm_ps) - 1) < 0.1,
          (above[-1] - above[0] + 1, 1.1 * m.irf_fwhm_ps))

if section("SC-2"):
    m, D, bands, res = solvent_fit()
    centres = sorted(b["center_nm"] for b in bands)
    check("detect_bands finds the two lines", len(bands) == 2 and abs(centres[0] - EXC) < 3
          and abs(centres[1] - RAMAN) < 3, centres)
    got = sorted(res["bands"], key=lambda b: b["center_nm"])
    check("Rayleigh centre", abs(got[0]["center_nm"] - (EXC + 0.4)) < 0.3, got[0]["center_nm"])
    check("Raman centre", abs(got[1]["center_nm"] - RAMAN) < 0.5, got[1]["center_nm"])
    check("kinds", [b["kind"] for b in got] == ["rayleigh", "raman"], [b["kind"] for b in got])
    check("Raman shift", abs(got[1]["shift_cm1"] - SHIFT) < 25, got[1]["shift_cm1"])
    check("line FWHM below 10 nm", all(b["fwhm_nm"] < 10 for b in got))
    check("time width within IRF +/- 10 %", all(0.9 - 1e-9 <= b["width_ratio"] <= 1.1 + 1e-9 for b in got))
    check("amplitude ratio", abs(got[1]["amp"] / got[0]["amp"] - 0.06) < 0.01, got[1]["amp"] / got[0]["amp"])
    near = np.abs(m.times + m.t0 - m.irf_peak_ps)[None, :] <= 3 * m.irf_fwhm_ps
    i0, i1 = fit_window(m)
    keep = near[:, i0:i1] & np.ones((m.n_w, 1), bool)
    removed = 1 - np.abs(D - res["S"])[keep].sum() / np.abs(D)[keep].sum()
    check("> 98 % of the scatter taken out", removed > 0.98, removed)
    bad = sc.fit_scatter(D, m.wls, m.t_edges_record()[i0:i1 + 1], m.irf_peak_ps, m.irf_fwhm_ps,
                         [dict(b, width_ps=3 * m.irf_fwhm_ps) for b in bands], excitation_nm=EXC)
    check("a start outside the width limits is pulled inside", all(abs(b["width_ratio"] - 1) <= 0.1 + 1e-9
                                                                  for b in bad["bands"]))
    for args, word in ((dict(bands=[]), "band"), (dict(irf_fwhm_ps=0.0), "IRF")):
        kw = dict(D=D, wls=m.wls, t_edges=m.t_edges_record()[i0:i1 + 1], irf_peak_ps=m.irf_peak_ps,
                  irf_fwhm_ps=m.irf_fwhm_ps, bands=bands)
        kw.update(args)
        try:
            sc.fit_scatter(**kw)
            check(f"refuses {list(args)}", False)
        except sc.FitInputError as exc:
            check(f"refuses {list(args)} with a sentence", word in str(exc), str(exc))

if section("SC-3"):
    _, _, _, res = solvent_fit()
    path = os.path.join(TMP, "db_sc3.json")
    db = sc.SolventDB(path)
    check("a database that is not there is empty", db.entries == [])
    e = sc.entry_from_fit(res, "DMSO", EXC, "solvent.phu")
    check("replaced? no", db.add(e) is False)
    db2 = sc.SolventDB(path)
    check("read back", db2.entries == db.entries and db2.entries[0]["solvent"] == "DMSO")
    e2 = dict(e, note="again")
    check("same solvent (case ignored) + excitation replaces", db2.add(dict(e2, solvent="dmso")) is True
          and len(db2.entries) == 1)
    db2.add(dict(e, excitation_nm=405.0))
    check("another excitation is another entry", len(sc.SolventDB(path).entries) == 2)
    check("find: nearest excitation", sc.SolventDB(path).find("DMSO", 410)["excitation_nm"] == 405.0)
    for bad_args in (("", EXC), ("DMSO", None)):
        try:
            sc.entry_from_fit(res, *bad_args)
            check(f"entry_from_fit refuses {bad_args}", False)
        except ValueError:
            check(f"entry_from_fit refuses {bad_args}", True)
    broken = os.path.join(TMP, "broken.json")
    with open(broken, "w") as fh:
        fh.write("{not json")
    db3 = sc.SolventDB.open_or_empty(broken)
    try:
        db3.add(e)
        check("an unreadable file is not overwritten", False)
    except OSError:
        check("an unreadable file is not overwritten", open(broken).read() == "{not json")

if section("SC-4"):
    entry = {"solvent": "X", "excitation_nm": 450.0, "bands": [
        {"kind": "rayleigh", "center_nm": 450.4, "shift_cm1": -19.7, "fwhm_nm": 7.0, "t_offset_ps": 5.0,
         "width_ratio": 1.2, "rel_amp": 1.0},
        {"kind": "raman", "center_nm": RAMAN, "shift_cm1": SHIFT, "fwhm_nm": 8.0, "t_offset_ps": -3.0,
         "width_ratio": 0.97, "rel_amp": 0.06}]}
    same = sc.bands_from_entry(entry, 10000.0, 100.0)
    check("same excitation: same centres", [b["center_nm"] for b in same] == [450.4, RAMAN])
    check("time position from the IRF peak", [b["t_ps"] for b in same] == [10005.0, 9997.0])
    check("time width ratio kept inside +/- 10 %", np.allclose([b["width_ps"] for b in same], [110.0, 97.0]))
    moved = sc.bands_from_entry(entry, 10000.0, 100.0, excitation_nm=405.0)
    check("another excitation: Rayleigh follows it", abs(moved[0]["center_nm"] - 405.4) < 1e-9)
    check("another excitation: Raman keeps its shift",
          abs(sc.raman_shift_cm1(405.0, moved[1]["center_nm"]) - SHIFT) < 1e-6, moved[1]["center_nm"])

if section("SC-5"):
    _, _, _, res = solvent_fit()
    entry = sc.entry_from_fit(res, "DMSO", EXC, "solvent.phu")
    m = TRESModel(read_phu(SAMP))
    i0, i1 = fit_window(m)
    edges = m.t_edges_record()[i0:i1 + 1]
    D = m.E[:, i0:i1]
    start = sc.bands_from_entry(entry, m.irf_peak_ps, m.irf_fwhm_ps)
    t = time.time()
    r = sc.fit_scatter(D, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, start, taus=[1000.0], fix_fwhm=True,
                       center_tol_nm=sc.DB_CENTER_TOL_NM, excitation_nm=EXC, profile=sc.irf_profile_of(m))
    print(f"      (sample fit {time.time() - t:.1f} s)")
    # (compared as scatter maps: the entry's measured line and the fitted Gaussian differ a little in shape)
    ratio = [float(np.nansum(r["S"][np.abs(m.wls - c) < 10]) / np.nansum(res["S"][np.abs(m.wls - c) < 10]))
             for c in (EXC, RAMAN)]
    check("the sample's scatter is half the solvent's", all(abs(x - 0.5) < 0.05 for x in ratio), ratio)
    check("the emission lifetime is found", abs(r["taus"][0] - 2500) < 150, r["taus"])
    em = EMISSION.reshape(EMISSION.shape[0], -1, m.rebin).sum(axis=2)[:, i0:i1]   # on the map's bins
    # under the Raman line, while the pulse lasts (that is where the scatter is)
    cells = (np.abs(m.wls - RAMAN) <= 8)[:, None] & (np.abs(m.times[i0:i1] + m.t0 - m.irf_peak_ps)
                                                     <= 2 * m.irf_fwhm_ps)[None, :]
    left_before = np.abs(D - em)[cells].sum() / em[cells].sum()
    left_after = np.abs(D - r["S"] - em)[cells].sum() / em[cells].sum()
    check("under the Raman line the map is the emission again", left_after < 0.15 and left_after < left_before / 3,
          (left_before, left_after))

if section("SC-8"):
    # a repeat measurement: the sample's lines sit 2.5 nm (and -2 nm) away from the stored ones
    _, _, _, res = solvent_fit()
    entry = sc.entry_from_fit(res, "DMSO", EXC, "solvent.phu")
    m = TRESModel(read_phu(SAMP))
    i0, i1 = fit_window(m)
    edges = m.t_edges_record()[i0:i1 + 1]
    prof = sc.irf_profile_of(m)
    true = sorted(res["bands"], key=lambda b: b["center_nm"])
    moved = [dict(true[0], center_nm=true[0]["center_nm"] + 2.5), dict(true[1], center_nm=true[1]["center_nm"] - 2.0)]
    rng = np.random.default_rng(3)
    D = rng.poisson(sc.scatter_map(moved, m.wls, edges, prof) + 3.0) - 3.0
    start = sc.bands_from_entry(entry, m.irf_peak_ps, m.irf_fwhm_ps)
    r = sc.fit_scatter(D, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, start, fix_fwhm=True,
                       center_tol_nm=sc.DB_CENTER_TOL_NM, excitation_nm=EXC, profile=prof)
    got = sorted(r["bands"], key=lambda b: b["center_nm"])
    err = [g["center_nm"] - t["center_nm"] for g, t in zip(got, moved)]
    check("the centres are found again within +/-3 nm of the stored ones", all(abs(e) < 0.3 for e in err), err)
    check("and never further than 3 nm", all(abs(g["center_nm"] - b["center_nm"]) <= 3 + 1e-9
                                              for g, b in zip(got, start)))

if section("SC-9"):
    m = TRESModel(read_phu(SOLV))
    i0, i1 = fit_window(m)
    edges = m.t_edges_record()[i0:i1 + 1]
    prof = sc.irf_profile_of(m)
    flat = [dict(center_nm=EXC + 0.4, fwhm_nm=8.0, shape=5.0, t_ps=m.irf_peak_ps, width_ps=m.irf_fwhm_ps, amp=2e6),
            dict(center_nm=RAMAN, fwhm_nm=8.0, shape=5.0, t_ps=m.irf_peak_ps, width_ps=m.irf_fwhm_ps, amp=1.2e5)]
    rng = np.random.default_rng(5)
    D = rng.poisson(sc.scatter_map(flat, m.wls, edges, prof) + 3.0) - 3.0
    start = sc.detect_bands(D, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, n_max=2, excitation_nm=EXC)
    gauss = sc.fit_scatter(D, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, start, excitation_nm=EXC, profile=prof)
    check("every band gets a measured line shape", all(b.get("measured_y") for b in gauss["bands"]))
    entry = sc.entry_from_fit(gauss, "flat", EXC, wl_offset=0.0)
    check("... and it is stored with the entry", all(b.get("line_y") for b in entry["bands"]))
    back = sc.bands_from_entry(entry, m.irf_peak_ps, m.irf_fwhm_ps)
    check("bands_from_entry hands it on (and not when asked for Gaussians)",
          all(b.get("line_y") for b in back) and not any(b.get("line_y") for b in sc.bands_from_entry(
              entry, m.irf_peak_ps, m.irf_fwhm_ps, measured_lines=False)))
    shifted = rng.poisson(sc.scatter_map([dict(b, center_nm=b["center_nm"] + 1.5) for b in flat],
                                         m.wls, edges, prof) + 3.0) - 3.0
    g2 = sc.fit_scatter(shifted, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps,
                        sc.bands_from_entry(entry, m.irf_peak_ps, m.irf_fwhm_ps, measured_lines=False),
                        fix_fwhm=True, center_tol_nm=3, excitation_nm=EXC, profile=prof)
    l2 = sc.fit_scatter(shifted, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, back,
                        center_tol_nm=3, excitation_nm=EXC, profile=prof)
    rg = [q["removed"] for q in g2["quality"]]
    rl = [q["removed"] for q in l2["quality"]]
    check("the measured shape takes out more than the Gaussian", all(a > b for a, b in zip(rl, rg)), (rg, rl))
    check("... close to what the noise allows", all(q["removed"] > 1 - q["noise_floor"] - 0.03 for q in l2["quality"]),
          [(q["removed"], 1 - q["noise_floor"]) for q in l2["quality"]])
    check("... and its centre still moves (+1.5 nm)", all(abs(b["center_nm"] - f["center_nm"] - 1.5) < 0.3
                                                          for b, f in zip(sorted(l2["bands"], key=lambda b: b["center_nm"]), flat)))
    check("the Gaussian fit's dip below 0 is reported", max(q["undershoot"] for q in g2["quality"]) > 0.005,
          [q["undershoot"] for q in g2["quality"]])
    exact = sc.removal_quality(shifted, sc.scatter_map([dict(b, center_nm=b["center_nm"] + 1.5) for b in flat],
                                                         m.wls, edges, prof), np.zeros_like(shifted),
                               m.wls, edges, [dict(b, center_nm=b["center_nm"] + 1.5) for b in flat], m.irf_fwhm_ps)
    check("the true scatter takes out what the noise allows", all(abs(q["removed"] - (1 - q["noise_floor"])) < 0.05
                                                                 for q in exact), exact)
    # Poisson weighting, on a line the model describes exactly: the same centre and amplitude, chi2 near 1
    one = [dict(center_nm=451.9, fwhm_nm=8.0, t_ps=m.irf_peak_ps, width_ps=m.irf_fwhm_ps, amp=2e6)]
    Dg = rng.poisson(sc.scatter_map(one, m.wls, edges, prof) + 3.0) - 3.0
    kw = dict(center_tol_nm=3, fix_fwhm=True, fix_t=True, fix_width=True, profile=prof)
    plain = sc.fit_scatter(Dg, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, [dict(one[0], center_nm=450.4)], **kw)
    w = sc.fit_scatter(Dg, m.wls, edges, m.irf_peak_ps, m.irf_fwhm_ps, [dict(one[0], center_nm=450.4)],
                       weighting="poisson", taus=[2000.0], **kw)
    check("Poisson weighting (with an emission term): centre and amplitude as without",
          abs(w["bands"][0]["center_nm"] - 451.9) < 0.02 and abs(w["bands"][0]["amp"] / 2e6 - 1) < 0.002
          and abs(plain["bands"][0]["center_nm"] - 451.9) < 0.02, (w["bands"][0], plain["bands"][0]))
    check("... and chi2 per cell near 1", w["weighting"] == "poisson" and 0.5 < w["chi2"] < 3 and plain["chi2"] is None,
          w["chi2"])

if section("SC-6"):
    m, _, _, res = solvent_fit()
    raw = m.E.copy()
    m.set_scatter(res["bands"], "irf")
    check("stored, not yet on", m.scatter and not m.scatter_active and np.array_equal(m.E, raw))
    m.scatter_sub = True
    m.rebuild()
    total = lambda A: float(np.nansum(np.abs(A)))      # noqa: E731
    check("on: most of the map is gone (what is left is noise)", total(m.E) < 0.1 * total(raw),
          total(m.E) / total(raw))
    # E = E_raw - scatter - background, and the background is now taken without the scatter
    check("S_scatter is what was taken out", np.allclose(raw - m.S_scatter, m.E, atol=1e-3 * np.abs(raw).max()))
    before = np.nansum(m.S_scatter)
    m.rebin = 16
    m.rebuild()
    check("BIN x4: the same counts are taken out", abs(np.nansum(m.S_scatter) / before - 1) < 1e-6)
    m.crop_wl = (430.0, 600.0)
    m.rebuild()
    check("crop: the rows follow", m.S_scatter.shape == m.E.shape)
    m.wl_offset = 2.0
    m.rebuild()
    shown = m.scatter_bands_shown()
    check("OFFSET moves the lines with the axis",
          abs(min(b["center_nm"] for b in shown) - (EXC + 0.4 + 2.0)) < 0.5)
    m.t0_align = True
    m.rebuild()
    check("t0 at IRF peak changes nothing taken out", abs(np.nansum(m.S_scatter) - np.nansum(
        sc.scatter_map(m.scatter, m.wls - m.wl_offset, m.t_edges_record(), sc.irf_profile_of(m)))) < 1e-6)
    other = TRESModel(m.phu, build=False)
    other.copy_settings_from(m)
    other.rebuild()
    check("copy_settings_from carries the removal", other.scatter_active and np.allclose(other.E, m.E, equal_nan=True))
    m.scatter_sub = False
    m.rebuild()
    check("off: S_scatter is None", m.S_scatter is None)
    m.set_scatter(None)
    check("cleared", m.scatter is None and not m.scatter_sub)

if section("SC-10"):
    # labels
    check("band_kind: Rayleigh, Raman, instrument on the blue side and beyond 4000 cm-1",
          [sc.band_kind(c, 405.0) for c in (403.0, 455.0, 328.5, 500.0)] == ["rayleigh", "raman", "instrument",
                                                                            "instrument"])
    check("listed lines: DMSO 2990 cm-1 is its C-H stretch",
          [x[0] for x in sc.known_raman_lines("DMSO", 2990, 100)] == [2997, 2913]
          and sc.known_raman_lines("unknown", 2990, 100) == [])

    def entry(exc, offset=0.0):
        bands = [{"kind": "raman", "center_nm": exc - 72.0 + offset, "fwhm_nm": 5.0, "shift_cm1": 0.0},
                 {"kind": "rayleigh", "center_nm": exc + offset, "fwhm_nm": 8.0, "shift_cm1": 0.0},
                 {"kind": "raman", "center_nm": sc.center_from_shift(exc, 2990.0) + offset, "fwhm_nm": 8.0,
                  "shift_cm1": 2990.0}]
        return {"solvent": "X", "excitation_nm": exc + offset, "shift_ref_nm": exc + offset, "wl_offset": offset,
                "bands": bands}
    es = [entry(375.0), entry(405.0, -50.0), entry(485.0)]
    got = sc.excitation_check(es[0], es[1:])
    check("across excitations: the band 72 nm below the laser is the instrument's, the other Raman",
          got[1] is None and got[0]["kind"] == "instrument" and got[2]["kind"] == "raman" and got[2]["of"] == 2,
          got)
    moved = sc.bands_from_entry(es[0], 9000.0, 100.0, excitation_nm=405.0)
    check("an old 'raman' label on the blue side is read as instrument, and keeps its nm from the laser",
          moved[0]["kind"] == "instrument" and abs(moved[0]["center_nm"] - 333.0) < 1e-6
          and abs(moved[2]["center_nm"] - sc.center_from_shift(405.0, 2990.0)) < 1e-6, moved)

if section("SC-12"):
    # the FFT views (for looking, in the main window): the time-axis scatter index
    m = TRESModel(read_phu(SOLV))
    i0, i1 = fit_window(m)
    edges = m.t_edges_record()[i0:i1 + 1]
    prof = sc.irf_profile_of(m)
    idx = sf.scatter_index(m.E[:, i0:i1], edges, m.irf_peak_ps, m.irf_fwhm_ps, prof)
    bands = sc.spectrum_bands(idx["amp"], m.wls, idx["t_ps"], idx["width_ps"], n_max=4, excitation_nm=EXC,
                              err=5.0 * idx["amp_err"])
    check("the index finds the two lines", [b["kind"] for b in bands] == ["rayleigh", "raman"]
          and abs(bands[0]["center_nm"] - EXC - 0.4) < 1.0 and abs(bands[1]["center_nm"] - RAMAN) < 1.5,
          [(b["kind"], round(b["center_nm"], 1)) for b in bands])
    ir, ia = int(np.argmin(np.abs(m.wls - EXC))), int(np.argmin(np.abs(m.wls - RAMAN)))
    truth = lambda c, a, f: a * sc.band_spectrum(m.wls, c, f)        # noqa: E731
    want_r, want_a = truth(EXC + 0.4, 2e6, 7.0)[ir], truth(RAMAN, 1.2e5, 8.0)[ia]
    check("its counts are the scatter's (Rayleigh, Raman within 5 %)",
          abs(idx["amp"][ir] / want_r - 1) < 0.05 and abs(idx["amp"][ia] / want_a - 1) < 0.05,
          (idx["amp"][ir] / want_r, idx["amp"][ia] / want_a))
    check("the band starts at 1 / (pi IRF FWHM)", abs(idx["f_lo_ghz"] - 1000 / (np.pi * m.irf_fwhm_ps)) < 0.2
          and idx["n_freq"] >= 4, (idx["f_lo_ghz"], idx["f_hi_ghz"], idx["n_freq"]))
    # the sample: the emission (2.5 ns) does not get into the index
    s_ = TRESModel(read_phu(SAMP))
    D = s_.E[:, i0:i1]
    si = sf.scatter_index(D, edges, s_.irf_peak_ps, s_.irf_fwhm_ps, prof)
    iem = int(np.argmin(np.abs(s_.wls - 600.0)))
    check("sample: half the solvent's Rayleigh line", abs(si["amp"][ir] / idx["amp"][ir] - 0.5) < 0.03,
          si["amp"][ir] / idx["amp"][ir])
    # an emission that starts a few ps off the pulse looks like a little of it (here the record's emission
    # is a convolution on 8 ps bins: half a bin early), so the index holds ~ shift / tau of the emission
    check("sample: where there is only emission the index is < 0.2 % of the row",
          abs(si["share"][iem]) < 0.002, si["share"][iem])
    check("no frequency left, or no pulse in the range: refused, not guessed",
          _raises(lambda: sf.scatter_index(D, edges, s_.irf_peak_ps, s_.irf_fwhm_ps, prof, f_lo_ghz=1e4),
                  sc.FitInputError)
          and _raises(lambda: sf.scatter_index(D[:, :40], edges[:41], s_.irf_peak_ps, s_.irf_fwhm_ps, prof),
                      sc.FitInputError))
    # ... and the wavelength axis
    m, D, bands, res = solvent_fit()
    s_ = TRESModel(read_phu(SAMP))
    Ds = s_.E[:, i0:i1]
    smooth, sharp = lf.split_sharp(Ds, s_.wls)
    check("smooth + sharp is the map", np.allclose(smooth + sharp, Ds))
    iem = int(np.argmin(np.abs(s_.wls - 600.0)))
    ir = int(np.argmin(np.abs(s_.wls - EXC)))
    tot = lambda A, i: float(np.abs(A[i]).sum())                     # noqa: E731
    tp = int(np.argmax(Ds[ir]))
    near = np.abs(s_.wls - EXC) <= 12.0
    share = float(np.abs(sharp[near, tp]).sum() / np.abs(Ds[near, tp]).sum())
    check("the broad emission stays out of the sharp part (< 2 %); at the pulse the Rayleigh line goes in"
          " (> 30 % within 12 nm)", tot(sharp, iem) < 0.02 * tot(Ds, iem) and share > 0.3,
          (tot(sharp, iem) / tot(Ds, iem), share))
    sh = lf.band_time_shapes(D, m.wls, edges, res["bands"], m.irf_fwhm_ps, prof)
    ray = [k for k, b in enumerate(res["bands"]) if b["kind"] == "rayleigh"][0]
    r = sh["bands"][ray]
    check("the Rayleigh line's time shape is the pulse's (corr > 0.99, width within 10 %, no late counts)",
          r["corr"] > 0.99 and abs(r["width_ratio"] - 1) < 0.1 and abs(r["late"]) < 0.01 and r["snr"] > 100,
          (r["corr"], r["width_ratio"], r["late"], r["snr"]))
    # a narrow line that lasts 2 ns (an emission under the line, not scatter)
    t = 0.5 * (edges[:-1] + edges[1:])
    late = np.where(t > PEAK, np.exp(-(t - PEAK) / 2000.0), 0.0)
    Dl = D + 1e6 * sc.band_spectrum(m.wls, EXC + 0.4, 7.0)[:, None] * (late / late.sum())[None, :]
    rl = lf.band_time_shapes(Dl, m.wls, edges, res["bands"], m.irf_fwhm_ps, prof)["bands"][ray]
    check("a line that lasts shows late counts (> 5 %)", rl["late"] > 0.05, rl["late"])
    check("uneven curve spacing, or a cut-off above the highest k: refused",
          _raises(lambda: lf.split_sharp(D[[0, 1, 3, 4, 5, 6, 7, 8, 9]], m.wls[[0, 1, 3, 4, 5, 6, 7, 8, 9]]),
                  sc.FitInputError)
          and _raises(lambda: lf.split_sharp(D, m.wls, k_cut=1.0), sc.FitInputError))


if section("SC-13"):
    rng = np.random.default_rng(3)
    edges = np.arange(PEAK - 2000.0, PEAK + 8000.1, 8.0)
    t = 0.5 * (edges[:-1] + edges[1:])

    def made(step):
        w = np.arange(400.0, 700.1, step)
        g = sc.band_time(edges, PEAK, 300.0)
        S = (1e6 * np.outer(sc.band_spectrum(w, EXC, 4.0), g)
             + 6e4 * np.outer(sc.band_spectrum(w, RAMAN, 5.0), g))
        em = np.where(t > PEAK, np.exp(-(t - PEAK) / 1500.0), 0.0)
        em = np.convolve(em, g / g.sum())[:t.size]
        F = 3e5 * np.outer(np.exp(-0.5 * ((w - 560.0) / 40.0) ** 2), em / em.sum())
        return w, S, F, rng.poisson(S + F).astype(float)

    w, S, F, D = made(2.0)
    bands = [{"center_nm": c, "fwhm_nm": f, "t_ps": PEAK, "width_ps": 300.0, "kind": k}
             for c, f, k in ((EXC, 4.0, "rayleigh"), (RAMAN, 5.0, "raman"))]
    r = lf.line_fit(D, w, edges, bands, 300.0, refine_nm=0)
    pulse = np.abs(t - PEAK) <= 450.0
    got = [1 - np.abs(r["S"] - S)[np.abs(w - c) <= 8][:, pulse].sum() / S[np.abs(w - c) <= 8][:, pulse].sum()
           for c in (EXC, RAMAN)]
    check("2 nm curves: Rayleigh and Raman recovered (> 95 %, > 80 %)", got[0] > 0.95 and got[1] > 0.8, got)
    em = (w >= 540.0) & (w <= 680.0)                                 # away from the lines
    check("the broad emission is left (< 0.5 % of it taken)",
          np.abs(r["S"][em]).sum() < 0.005 * F[em].sum(), np.abs(r["S"][em]).sum() / F[em].sum())
    check("the counts follow the pulse (corr > 0.99), no warning",
          min(r["corr"]) > 0.99 and not r["warnings"], (r["corr"], r["warnings"]))
    off = [dict(b, center_nm=b["center_nm"] + 1.0) for b in bands]
    r2 = lf.line_fit(D, w, edges, off, 300.0)
    check("centres put 1 nm off are found again (within 0.3 nm)",
          all(abs(d + 1.0) <= 0.3 for d in r2["shifts"]), r2["shifts"])
    left = lf.sharp_left(D, r["S"], w, edges, bands, 300.0)
    check("sharp_left: little of the lines' sharp part is left (< 20 %)", max(left) < 0.2, left)
    w5, S5, F5, D5 = made(5.0)
    r5 = lf.line_fit(D5, w5, edges, bands, 300.0, refine_nm=0)
    check("5 nm curves: a warning", any("5 nm apart" in x for x in r5["warnings"]), r5["warnings"])
    far = bands + [{"center_nm": 300.0, "fwhm_nm": 4.0, "t_ps": PEAK, "width_ps": 300.0, "kind": "instrument"}]
    r3 = lf.line_fit(D, w, edges, far, 300.0, refine_nm=0)
    win = (PEAK - 600.0, PEAK + 600.0)
    rw = lf.line_fit(D, w, edges, bands, 300.0, refine_nm=0, gate=win)
    fw_ = lf.line_free(D, w, edges, bands, 300.0, gate=win)
    out_ = (t < win[0]) | (t > win[1])
    check("a time range given in ps: nothing taken outside it, inside as without one",
          not rw["S"][:, out_].any() and not fw_["S"][:, out_].any()
          and np.allclose(rw["S"][:, ~out_], r["S"][:, ~out_]) and fw_["S"][:, ~out_].any())
    # a weak Raman line 60 ps later than the Rayleigh line, its pulse ~ the Rayleigh pulse^0.85 (the
    # Rayleigh peak flattened, as measured), under an emission 1000 x stronger: tied to the Rayleigh counts
    gR = sc.band_time(edges, PEAK, 300.0)
    gM = np.interp(t - 60.0, t, gR ** 0.85)
    gM /= gM.sum()
    St = 1e6 * np.outer(sc.band_spectrum(w, EXC, 4.0), gR) + 1e3 * np.outer(sc.band_spectrum(w, RAMAN, 5.0), gM)
    em_t = np.where(t > PEAK, np.exp(-(t - PEAK) / 1500.0), 0.0)
    em_t = np.convolve(em_t, gR / gR.sum())[:t.size]
    Fw = 1e6 * np.outer(np.exp(-0.5 * ((w - RAMAN - 15.0) / 40.0) ** 2), em_t / em_t.sum())
    errs = {}
    near_m = (np.abs(w - RAMAN) <= 8)[:, None] & pulse[None, :]
    Sm = 1e3 * np.outer(sc.band_spectrum(w, RAMAN, 5.0), gM)
    for k in range(3):
        Dw = rng.poisson(St + Fw).astype(float)
        for tie in ((), ("raman",)):
            rr_ = lf.line_fit(Dw, w, edges, bands, 300.0, refine_nm=0, gate=False, tie=tie)
            ff_ = lf.line_free(Dw, w, edges, bands, 300.0, gate=False,
                               tied={j: rr_["a"][j] for j in rr_["ties"]})
            Sr = rr_["S"] - rr_["lines"][:, :1] @ rr_["a"][:1]          # the Raman line's part
            for name, S_ in (("fitted", Sr), ("free", ff_["S"] * (np.abs(w - RAMAN) <= 12)[:, None])):
                errs.setdefault((name, bool(tie)), []).append(np.abs(S_ - Sm)[near_m].sum() / Sm[near_m].sum())
        tw = rr_["ties"].get(1, {})
    e = {k: float(np.mean(v)) for k, v in errs.items()}
    check("weak Raman line tied to the Rayleigh line: c > 0, dt within 40 ps of 60, gamma below 1",
          tw and tw["c"] > 0 and abs(tw["dt_ps"] - 60.0) < 40 and tw["gamma"] < 1.0, tw)
    check("... closer to the true line than untied, fitted and free (error x 0.7 or less)",
          e[("fitted", True)] < 0.7 * e[("fitted", False)] and e[("free", True)] < 0.7 * e[("free", False)], e)
    print("      (Raman error, untied / tied: fitted %.2f / %.2f, free %.2f / %.2f)" % (e[("fitted", False)], e[("fitted", True)], e[("free", False)], e[("free", True)]))
    check("a band outside the map is left out, the rest fitted as before",
          r3["inside"] == [True, True, False] and not r3["a"][2].any()
          and np.allclose(r3["S"], r["S"]), r3["warnings"])
    # a line that is not a Gaussian (flat top, a shoulder): the fitted shape is wrong, the free one is not
    def odd(w_):
        return (np.clip(1.2 - np.abs(w_ - EXC) / 4.0, 0, 1) + 0.3 * np.exp(-0.5 * ((w_ - EXC - 6.0) / 1.5) ** 2))
    g = sc.band_time(edges, PEAK, 300.0)
    So = 1e6 * np.outer(odd(w), g)
    Do = rng.poisson(So + F).astype(float)
    rb = lf.line_fit(Do, w, edges, bands[:1], 300.0, refine_nm=0)
    rf = lf.line_free(Do, w, edges, bands[:1], 300.0)
    cells_ = (np.abs(w - EXC) <= 12)[:, None] & pulse[None, :]
    rec = lambda S_: 1 - np.abs(S_ - So)[cells_].sum() / So[cells_].sum()     # noqa: E731
    check("free line shape: a non-Gaussian line recovered (> 95 %, better than the fitted shape)",
          rec(rf["S"]) > 0.95 and rec(rf["S"]) > rec(rb["S"]), (rec(rf["S"]), rec(rb["S"])))
    check("free line shape: never below 0, 0 outside its window and the pulse, the emission left",
          rf["S"].min() >= 0 and not rf["S"][~rf["support"]].any() and not rf["S"][:, ~rf["gate"]].any()
          and not rf["S"][em].any())
    piece = lf.map_piece(rf["S"], w, edges)
    check("a map piece is the same map on its own grid", np.allclose(lf.piece_map(piece, w, edges), rf["S"]))
    e2 = edges[::2]
    check("... and keeps the counts on bins twice as wide (within 2 %)",
          abs(lf.piece_map(piece, w, e2).sum() / rf["S"].sum() - 1) < 0.02,
          lf.piece_map(piece, w, e2).sum() / rf["S"].sum())

if section("SC-7"):
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception as exc:                # noqa: BLE001 - no Tk / no display here
        print(f"SKIP SC-7: no Tk display ({exc})")
        root = None
    if root is not None:
        from tcspc_analysis import theme
        from tcspc_analysis.dialogs import scatter as dlg_mod
        from tcspc_analysis.viewer import TRESViewer
        boxes, cb_errors = [], []
        for kind in ("showerror", "showwarning", "showinfo"):
            setattr(dlg_mod.messagebox, kind, lambda t="", msg="", _k=kind, **kw: boxes.append((_k, t, str(msg))))
        dlg_mod.messagebox.askyesno = lambda *a, **k: True
        root.report_callback_exception = lambda *a: cb_errors.append("".join(traceback.format_exception(*a)))
        theme.apply_theme(root)

        def pump(sec=0.0):
            end = time.time() + sec
            root.update()
            while time.time() < end:
                root.update(); time.sleep(0.01)

        def wait(cond, limit=120.0):
            end = time.time() + limit
            while not cond() and time.time() < end:
                pump(0.05)
            return cond()

        top = tk.Toplevel(root); top.geometry("1440x920+0+0")
        tab = ttk.Frame(top); tab.pack(fill="both", expand=True)
        app = TRESViewer(tab, SOLV)
        pump(0.3)
        check("Remove scatter is off and locked without a fit", str(app.chk_scat.cget("state")) == "disabled")
        app.open_scatter()
        pump(0.5)
        w = app._scatter_win
        check("the window opens", w is not None and w.alive)
        check("no FFT option in the Scatter window", not any(hasattr(w, n) for n in ("var_detect", "var_tshape", "var_klo")))
        w.var_taus.set("")
        w._detect()
        check("detect fills the table", len(w.table.rows) == 2, len(w.table.rows))
        w.run_fit()
        check("fit finishes", wait(lambda: not w._running) and w._last is not None, w.var_status.get())
        w.var_solvent.set("TestSolvent")
        w._report(w._last)
        report = w.txt.get("1.0", "end")
        check("the report labels the bands", "labels (shift from" in report and "FFT" not in report,
              report[-600:])
        w.var_axis.set(dlg_mod.AXES[1])
        w._redraw_spec()
        pump(0.2)
        check("the spectrum on the Raman-shift axis", "Raman shift" in w.ax_spec.get_xlabel(), w.ax_spec.get_xlabel())
        w.var_axis.set(dlg_mod.AXES[0])
        w._save_entry()
        db = sc.SolventDB()
        check("saved to the database", len(db.entries) == 1 and db.entries[0]["solvent"] == "TestSolvent")
        raw = app.model.E.copy()
        w._apply()
        pump(0.3)
        check("apply removes the scatter from the main map",
              np.nansum(np.abs(app.model.E)) < 0.1 * np.nansum(np.abs(raw)))
        check("Remove scatter is ticked", str(app.chk_scat.cget("state")) == "normal" and app.var_scat.get())
        if hasattr(app, "var_fft_idx"):          # the FFT view (from PR 3 on)
            app.var_fft.set(True); app.var_fft_idx.set(True); app.var_fft_cm.set(True)
            app._on_fft_toggle()
            pump(0.5)
            got = app.fft_scatter_index()
            check("FFT view: the scatter index finds Rayleigh and Raman in the raw counts",
                  [b["kind"] for b in got.get("bands", [])] == ["rayleigh", "raman"], got.get("error", got.get("bands")))
            check("FFT view: the shift counts from the Rayleigh line", app._fft_ref is not None
                  and abs(app._fft_ref - (EXC + 0.4 + app.model.wl_offset)) < 1.5, app._fft_ref)
            app.var_fft_idx.set(False); app.var_fft_cm.set(False)
            if hasattr(app, "var_fft_axis"):     # the wavelength FFT (PR 4 on)
                from tcspc_analysis.viewer_fft import FFT_AXES
                app.var_fft_axis.set(FFT_AXES[1])
                app._on_fft_axis()
                pump(0.5)
                lf_ = app._lfft
                ok = lf_ is not None and app.fft_cursor is not None
                if ok:
                    ti = app.fft_cursor[1]
                    ir = int(np.argmin(np.abs(app.model.wls - (EXC + 0.4 + app.model.wl_offset))))
                    iem = int(np.argmin(np.abs(app.model.wls - (600 + app.model.wl_offset))))
                    ok = (abs(lf_["sharp"][ir, ti]) > 10 * abs(lf_["sharp"][iem, ti])
                          and abs(app.model.times[ti] - (app.model.irf_peak_ps - app.model.t0)) < 100)
                check("FFT view, wavelength axis: the sharp map holds the Rayleigh line at the pulse",
                      ok, app.fft_cursor)
                app.var_fft_idx.set(True)
                app._on_fft_toggle()
                pump(0.5)
                got = app.fft_scatter_index()
                sh = got.get("shapes")
                check("... with Scatter index: the bands' time shapes along λ in an inset, Rayleigh's the IRF's",
                      app._ax_shape is not None and sh is not None
                      and [b["kind"] for b in got["bands"]][:1] == ["rayleigh"] and sh["bands"][0]["corr"] > 0.99,
                      None if sh is None else [round(x["corr"], 3) for x in sh["bands"]])
                app.var_fft_idx.set(False)
                app._on_fft_toggle()
                pump(0.3)
                ev = type("E", (), {"inaxes": app.ax_fft, "xdata": 500.0 + app.model.wl_offset,
                                    "ydata": float(app.model.times[5]), "button": 1})()
                app.fft_click(ev)
                pump(0.1)
                check("a click on the sharp map holds that delay", app.fft_pinned and app.fft_cursor[1] == 5,
                      app.fft_cursor)
                app.var_fft_axis.set(FFT_AXES[0])
                app._on_fft_axis()
                pump(0.3)
                check("back on the time axis", app._fft is not None and app._lfft is None)
                if len(FFT_AXES) > 2:            # the PCA view (PR 6 on)
                    app.var_fft_axis.set(FFT_AXES[2])
                    app._on_fft_axis()
                    pump(0.5)
                    got = app.pca_result()
                    check("PCA view: scores below in the section's place, loadings on the FFT map's",
                          app.ax_psc.get_visible() and not app.ax_fsec.get_visible()
                          and not app.cax_fft.get_visible() and len(app.ax_fft.get_lines()) >= 2
                          and app._fft is None and app._lfft is None,
                          [app.ax_psc.get_visible(), app.ax_fsec.get_visible()])
                    # the scatter is off the map here (Remove scatter): the one emission is left
                    check("PCA view: the map with its scatter removed holds one component above the noise",
                          got.get("n_sig", 0) == 1 and "above the counting noise" in app.pca_hint(),
                          got.get("error", got.get("n_sig")))
                    app.open_global_analysis()
                    pump(0.5)
                    gw = app._global_win
                    check("Global analysis shows the PCA guess",
                          gw is not None and gw.var_pca_hint.get() == app.pca_hint(),
                          None if gw is None else gw.var_pca_hint.get())
                    if gw is not None:
                        gw._on_close()
                    if len(FFT_AXES) > 3:        # the NMF view
                        app.var_fft_axis.set(FFT_AXES[3])
                        app.var_nmf_k.set("2")
                        app._on_fft_axis()
                        pump(0.5)
                        got = app.nmf_result()
                        check("NMF view: k from its box, spectra above, time shapes below, every start drawn",
                              got.get("k") == 2 and app.ax_psc.get_visible() and not app.ax_fsec.get_visible()
                              and len(app.ax_fft.get_lines()) == 2 * len(got["runs"])
                              and len(app.ax_psc.get_lines()) >= 2 * len(got["runs"]),
                              got.get("error", got.get("k")))
                        app.var_nmf_k.set("auto")
                        check("NMF k auto = the PCA count, at least 2", app.nmf_k() == max(2, app.pca_result()["n_sig"]))
                    app.var_fft_axis.set(FFT_AXES[0])
                    app._on_fft_axis()
                    pump(0.3)
                    check("off PCA again: the section is back", app.ax_fsec.get_visible()
                          and not app.ax_psc.get_visible())
            app.var_fft.set(False)
            app._on_fft_toggle()
            pump(0.2)
        check("the export note says so", "scatter removed" in app._export_note())
        app.var_scat.set(False)
        app.apply_params()
        pump(0.2)
        check("unticking puts it back", np.allclose(app.model.E, raw, equal_nan=True))
        # the sample, from the database
        app.load(SAMP)
        pump(0.3)
        app.open_scatter()
        pump(0.5)
        w = app._scatter_win
        check("the entry is offered", w.var_entry.get().startswith("TestSolvent"), w.var_entry.get())
        w._load_entry()
        check("load fills the table and tightens the limits",
              len(w.table.rows) == 2 and w.var_fix_fw.get() and w.var_ctol.get() == "3")
        w.var_taus.set("1000")
        w.run_fit()
        check("sample fit finishes", wait(lambda: not w._running) and w._last is not None, w.var_status.get())
        w._apply()
        pump(0.3)
        check("removal on the sample", app.model.scatter_active)
        if hasattr(w, "var_method"):                 # Method NMF (PR 6 on)
            from tcspc_analysis.dialogs.scatter_nmf import METHODS
            w._clear_removal()
            pump(0.2)
            before = app.model.E.copy()
            w.var_method.set(METHODS[1])
            w._on_method()
            pump(0.2)
            check("Method NMF: its settings in place of the bands", w._g_nmf.winfo_manager() == "pack"
                  and not w._g_bands.winfo_manager())
            w.var_nmf_starts.set("2")
            w.run_fit()
            ok = wait(lambda: not w._running) and w._last is not None and w._last.get("_method") == "nmf"
            check("NMF run finishes, finds a scatter component and reports the removal",
                  ok and bool(w._last["scatter_idx"]) and "removed over the pulse" in w.txt.get("1.0", "end"),
                  w.txt.get("1.0", "end")[:900])
            if ok and w._last["scatter_idx"]:
                w._apply()
                pump(0.3)
                m_ = app.model
                ir = int(np.argmin(np.abs(m_.wls - (EXC + 0.4 + m_.wl_offset))))
                check("NMF removal takes counts off at the Rayleigh line and is stored as components",
                      m_.scatter_active and all(c.get("kind") == "nmf" for c in m_.scatter)
                      and np.nansum(before[ir]) - np.nansum(m_.E[ir]) > 0.5 * np.nansum(m_.S_scatter[ir]) > 0)
            if len(METHODS) > 2:                         # Method λ-FFT line fit
                w._clear_removal()
                pump(0.2)
                before = app.model.E.copy()
                w.var_method.set(METHODS[2])
                w._on_method()
                pump(0.2)
                check("Method λ-FFT: the bands and its own settings", bool(w._g_bands.winfo_manager())
                      and w._g_lfit.winfo_manager() == "pack" and not w._g_nmf.winfo_manager())
                w._load_entry()
                w.var_taus.set("1000")
                w.run_fit()
                ok = wait(lambda: not w._running) and w._last is not None and w._last.get("_method") == "lfft"
                txt = w.txt.get("1.0", "end")
                check("λ-FFT run finishes and reports both methods' removal",
                      ok and "λ-FFT line fit" in txt and "sharp left" in txt, txt[-1200:])
                if ok:
                    w._apply()
                    pump(0.3)
                    m_ = app.model
                    ir = int(np.argmin(np.abs(m_.wls - (EXC + 0.4 + m_.wl_offset))))
                    check("λ-FFT removal takes counts off at the Rayleigh line, stored with its own time shape",
                          m_.scatter_active and all(c.get("source") == "lfft" for c in m_.scatter)
                          and np.nansum(before[ir]) - np.nansum(m_.E[ir]) > 0.5 * np.nansum(m_.S_scatter[ir]) > 0)
                if ok:                                   # line shape: free
                    from tcspc_analysis.dialogs.scatter_lfit import LINE_SHAPES
                    w._clear_removal()
                    pump(0.2)
                    before = app.model.E.copy()
                    w.var_lf_shape.set(LINE_SHAPES[1])
                    w.var_lf_gate.set(True)
                    t_pk = app.model.irf_peak_ps - app.model.t0
                    w.var_lf_g0.set(f"{t_pk - 500:.0f}"); w.var_lf_g1.set(f"{t_pk + 900:.0f}")
                    w.run_fit()
                    ok = wait(lambda: not w._running) and w._last is not None and "free" in w._last["lfit"]
                    txt = w.txt.get("1.0", "end")
                    check("λ-FFT, free line shape: runs and reports the three methods, the Raman line tied",
                          ok and "line shape free subtracted" in txt and "global" in txt
                          and "follows band" in txt, txt[-1200:])
                    if ok:
                        tt = w._last["_times"]
                        far_ = (tt < t_pk - 500) | (tt > t_pk + 900)
                        check("... the time range from its boxes: nothing taken outside it",
                              not np.nan_to_num(w._last["S"])[:, far_].any())
                    w.var_lf_gate.set(False)
                    if ok:
                        w._apply()
                        pump(0.3)
                        m_ = app.model
                        ir = int(np.argmin(np.abs(m_.wls - (EXC + 0.4 + m_.wl_offset))))
                        check("free removal is stored as map pieces and takes counts off at the Rayleigh line",
                              m_.scatter_active and all(c.get("source") == "lfft free" for c in m_.scatter)
                              and np.nansum(before[ir]) - np.nansum(m_.E[ir]) > 0.5 * np.nansum(m_.S_scatter[ir]) > 0)
                    w.var_lf_shape.set(LINE_SHAPES[0])
            w.var_method.set(METHODS[0])
            w._on_method()
            pump(0.2)
            check("back to the global fit: the bands are shown again", bool(w._g_bands.winfo_manager())
                  and not w._g_lfit.winfo_manager())
        w._on_close()
        top.destroy()
        root.destroy()
        check("no message box", not boxes, boxes)
        check("no Tk callback exception", not cb_errors, cb_errors[0][-900:] if cb_errors else "")

print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
