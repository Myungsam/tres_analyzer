"""1.9: the solvent database (data_base/solvent, Save solvent), the Solvent group's two parts and the
Subtract solvent window (move the solvent along the wavelength and time axes, scale it, watch the result as
a TRES map and as its FFT). Needs no measurement: the records are synthetic .phu files written here.

    python test_solvent.py            every section
    python test_solvent.py SV-3       one section

SV-1  solvent_fft: a time shift of any fraction of a bin, a wavelength shift, the FFT of the result is the
      FFT of the sample minus that of the moved solvent, the fit finds a known shift and scale
SV-2  solvent_db: names (solvent, excitation), which records fit a sample and in what order, Save solvent
      (the .phu copied, its FFTs in an .npz, kept in memory), the Scatter database in data_base
SV-3  TRESModel: the moved solvent is what is subtracted; the export note says so
SV-4  the main window (needs Tk and a display): the records that fit are offered with the checkbox off;
      ticking takes the first; another can be picked; Load file... takes one from elsewhere and switches the
      subtraction off; the Solvent group is two boxes, Subtract solvent over Remove scatter; Save solvent
SV-6  solvent_grid: a solvent on another time resolution, record length or wavelength sweep is put on the
      sample's grid (counts per time span kept, curves mixed by wavelength, IRF to IRF, background past its
      end, 0 outside its sweep); no wavelength in common is refused
SV-5  the Subtract solvent window: the numbers redraw the result, Fit all finds the shift and scale it was
      made with, Apply hands them to the main window, Close leaves it; FFT axis and result views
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
TMP = tempfile.mkdtemp(prefix="tcspc_solvent_")
DB = os.path.join(TMP, "data_base")
os.environ["TCSPC_DATA_BASE"] = DB                                  # never the program folder's
os.environ["TCSPC_SOLVENT_DB"] = os.path.join(TMP, "scatter_db.json")

from tcspc_analysis import solvent_db as sdb        # noqa: E402
from tcspc_analysis import solvent_fft as sf        # noqa: E402
from tcspc_analysis.model import TRESModel          # noqa: E402
from tcspc_analysis.phu import read_phu             # noqa: E402

ONLY = [a for a in sys.argv[1:] if not a.startswith("-")]
fails, ran = [], []
_current = [""]


def check(name, ok, detail=""):
    name = f"{_current[0]}: {name}" if _current[0] else name
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def section(item):
    go = not ONLY or item in ONLY
    _current[0] = item if go else ""
    if go:
        ran.append(item)
    return go


RES = 4.0                                   # ps per bin
NBINS = 2048
WLS = np.arange(380.0, 560.0, 2.0)          # 90 curves
EXC = 405.0


def write_phu(path, counts, wls, acq_ms=None):
    """A .phu with these counts (curves x bins) at these wavelengths (read_phu's tags only)."""
    ncurves, nbins = counts.shape
    tags = [("HistoResult_NumberOfCurves", -1, 0x10000008, ncurves)]
    for i in range(ncurves):
        tags += [("HistResDscr_HistogramBins", i, 0x10000008, nbins),
                 ("HistResDscr_DataOffset", i, 0x10000008, None),
                 ("HistResDscr_MDescResolution", i, 0x20000008, RES * 1e-12),
                 ("ParValue0", i, 0x20000008, float(wls[i]))]
    if acq_ms:
        tags.append(("MeasDesc_AcquisitionTime", -1, 0x10000008, int(acq_ms)))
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


def pulse_at(t_ps, fwhm=250.0):
    t = (np.arange(NBINS) + 0.5) * RES
    return np.exp(-4 * np.log(2) * ((t - t_ps) / fwhm) ** 2)


def scatter_map(center=EXC, t_ps=3000.0, height=4e4):
    line = np.exp(-4 * np.log(2) * ((WLS - center) / 6.0) ** 2)
    return height * line[:, None] * pulse_at(t_ps)[None, :]


def records(folder, d_nm=0.8, d_ps=20.0, scale=0.3):
    """(sample path, solvent path, other solvent path, misfit path): a solvent whose scatter the sample has
    at ``scale``, moved by ``d_nm`` and ``d_ps``, over an emission band of its own."""
    os.makedirs(folder, exist_ok=True)
    wls = np.concatenate(([EXC], WLS))
    irf = 1e4 * pulse_at(3000.0)
    t = (np.arange(NBINS) + 0.5) * RES
    decay = np.where(t > 3000, np.exp(-(t - 3000) / 1500.0), 0.0)
    emission = 3e3 * np.exp(-0.5 * ((WLS - 500.0) / 25.0) ** 2)[:, None] * decay[None, :]
    solv = scatter_map() + 5.0
    samp = scatter_map(EXC + d_nm, 3000.0 + d_ps, 4e4 * scale) + emission + 5.0
    p_s = write_phu(os.path.join(folder, "dye_toluene_ex405nm.phu"), np.vstack([irf, samp]), wls)
    p_v = write_phu(os.path.join(folder, "toluene_ex405nm.phu"), np.vstack([irf, solv]), wls)
    p_o = write_phu(os.path.join(folder, "DMSO_ex405nm.phu"), np.vstack([irf, 0.5 * solv]), wls)
    p_x = write_phu(os.path.join(folder, "toluene_ex375nm.phu"), np.vstack([irf, solv]), wls)
    return p_s, p_v, p_o, p_x


def model_of(path, solvent=None):
    m = TRESModel(read_phu(path), build=False)
    m.rebin = 1
    m.t_max_ps = m.t_data_ps
    m.rebuild()
    if solvent is not None:
        m.set_solvent(read_phu(solvent), "file")
        m.rebuild()
    return m


SRC = os.path.join(TMP, "src")
P_SAMPLE, P_SOLV, P_OTHER, P_X = records(SRC)


# =============================================================================================
if section("SV-1"):
    t = (np.arange(NBINS) + 0.5) * RES
    S = np.vstack([pulse_at(3000.0) * 100 + 7.0] * 3)
    for d in (4.0, 2.5, -13.7):
        got = sf.shift_time(S, RES, d)
        want = pulse_at(3000.0 + d) * 100 + 7.0
        check(f"time shift by {d:g} ps (sub-bin): the pulse moves, the baseline stays",
              np.allclose(got[1], want, atol=2e-3), f"{np.abs(got[1] - want).max():.3g}")
    Sn = S.copy(); Sn[1] = np.nan
    check("a NaN (masked) curve stays NaN", np.isnan(sf.shift_time(Sn, RES, 5.0)[1]).all())
    sc = scatter_map()
    got = sf.shift_wavelength(sc, WLS, 1.3)
    check("wavelength shift by 1.3 nm (a fraction of the 2 nm spacing): the line moves whole",
          np.allclose(got, scatter_map(EXC + 1.3), atol=1e-3 * sc.max()),
          f"{np.abs(got - scatter_map(EXC + 1.3)).max():.3g}")
    uneven = np.concatenate([WLS[:10], WLS[11:]])
    ramp = np.outer(uneven, np.ones(5))
    sh = sf.shift_wavelength(ramp, uneven, 1.0)
    check("an uneven grid: straight lines between the curves",
          np.allclose(sh[1:, 0], uneven[1:] - 1.0) and sh[0, 0] == uneven[0])
    sc = scatter_map()
    check("wavelength shift moves a line by that much",
          abs(WLS[np.argmax(sf.shift_wavelength(sc, WLS, 4.0)[:, 750])] - (EXC + 4.0)) <= 1.0)
    m = model_of(P_SAMPLE, P_SOLV)
    Sv = sf.moved_solvent(m.S_block, m.wls, m.dt_ps, 0.8, 20.0, 0.3)
    R = m.E_counts - Sv
    _, Fe = sf.time_spectrum(m.E_counts, m.dt_ps)
    _, Fv = sf.time_spectrum(Sv, m.dt_ps)
    _, Fr = sf.time_spectrum(R, m.dt_ps)
    check("time axis: FFT(result) == FFT(sample) - FFT(moved solvent) (complex)",
          np.allclose(Fr, Fe - Fv, atol=1e-8 * np.abs(Fe).max()))
    _, Le = sf.wavelength_spectrum(m.E_counts, m.wls)
    _, Lv = sf.wavelength_spectrum(Sv, m.wls)
    _, Lr = sf.wavelength_spectrum(R, m.wls)
    check("wavelength axis: the same", np.allclose(Lr, Le - Lv, atol=1e-8 * np.abs(Le).max()))
    fit = sf.fit_move_scale(m.E_counts, m.S_block, m.wls, m.dt_ps)
    check("Fit all finds the shift and scale the sample was made with (0.8 nm, 20 ps, 0.3)",
          abs(fit["dwl"] - 0.8) < 0.15 and abs(fit["dt"] - 20.0) < 3.0 and abs(fit["scale"] - 0.3) < 0.02,
          str(fit))
    fit = sf.fit_move_scale(m.E_counts, m.S_block, m.wls, m.dt_ps, x0=(0.8, 20.0, 1.0), fit=("scale",))
    check("Fit scale alone, with the shifts given", abs(fit["scale"] - 0.3) < 0.02
          and fit["dwl"] == 0.8 and fit["dt"] == 20.0, str(fit))
    left = sf.residual_in_solvent(m.E_counts - sf.moved_solvent(m.S_block, m.wls, m.dt_ps, 0.8, 20.0, 0.3),
                                  sf.moved_solvent(m.S_block, m.wls, m.dt_ps, 0.8, 20.0, 0.3))
    left0 = sf.residual_in_solvent(m.E_counts - m.S_block, m.S_block)
    check("the RMS left where the solvent is strong drops with the right numbers", left < 0.1 * left0,
          f"{left:.3g} vs {left0:.3g}")

# =============================================================================================
if section("SV-2"):
    check("names: solvent and excitation",
          sdb.excitation_of("DMSO_ex375nm.phu") == 375.0 and sdb.solvent_of("DMSO_ex375nm.phu") == "DMSO"
          and sdb.excitation_of("naphophen_toluene_ex405nm") == 405.0 and sdb.excitation_of("blank") is None
          and sdb.solvent_of("blank.phu") == "blank")
    check("data_base\\solvent is under TCSPC_DATA_BASE", sdb.solvent_dir() == os.path.join(DB, "solvent"))
    folder = sdb.solvent_dir()
    os.makedirs(folder, exist_ok=True)
    import shutil
    for p in (P_SOLV, P_OTHER, P_X):
        shutil.copy(p, folder)
    other_grid = write_phu(os.path.join(folder, "water_ex405nm.phu"),
                           np.ones((10, 64)), np.arange(10) * 5.0 + 400)
    far_grid = write_phu(os.path.join(folder, "far_ex405nm.phu"),
                         np.ones((10, 64)), np.arange(10) * 5.0 + 900)
    entries = sdb.scan()
    check("scan: every .phu in the folder", sorted(e.name for e in entries)
          == ["DMSO_ex405nm", "far_ex405nm", "toluene_ex375nm", "toluene_ex405nm", "water_ex405nm"])
    sample = read_phu(P_SAMPLE)
    hits = sdb.candidates(sample, P_SAMPLE, entries)
    check("candidates: same excitation; the solvent named in the sample's file first, then the same grid, "
          "then one on another grid (resampled); none without a wavelength in common",
          [e.name for e in hits] == ["toluene_ex405nm", "DMSO_ex405nm", "water_ex405nm"], str(hits))
    check("... the one on another grid is labelled resampled",
          [e.label for e in hits][-1] == "water_ex405nm  (DB, resampled)" and not hits[0].regrid,
          str([e.label for e in hits]))
    check("candidates of a sample without an excitation in its name: any it can use",
          sorted(e.name for e in sdb.candidates(sample, "blank.phu", entries))
          == ["DMSO_ex405nm", "toluene_ex375nm", "toluene_ex405nm", "water_ex405nm"])
    os.remove(far_grid)
    m = model_of(P_SOLV)
    m.wl_offset = -50.0
    m.rebuild()
    entry, err = sdb.save_solvent(m, P_SOLV, "toluene_b_ex405nm")
    check("Save solvent: the .phu copied and the .npz written, kept in memory",
          err is None and os.path.exists(os.path.join(folder, "toluene_b_ex405nm.phu"))
          and os.path.exists(os.path.join(folder, "toluene_b_ex405nm.npz"))
          and "toluene_b_ex405nm" in sdb.SESSION and entry.load() is m.phu, str(err))
    r = sdb.read_fft(entry.fft_path)
    check("the .npz holds the complex FFT along both axes and how it was made",
          r["time_fft"].shape == (m.n_w, m.n_t // 2 + 1) and np.iscomplexobj(r["time_fft"])
          and r["wavelength_fft"].shape == (m.n_w // 2 + 1, m.n_t)
          and r["settings"]["wl_offset"] == -50.0 and r["settings"]["rebin"] == 1
          and np.allclose(r["wls_nm"], m.wls) and int(r["grid_ncurves"]) == m.phu["ncurves"])
    back = np.fft.irfft(r["time_fft"].astype(complex), n=m.n_t, axis=1)
    E0 = np.where(np.isfinite(m.E_counts), m.E_counts, 0.0)
    check("... and transforms back to the counts", np.allclose(back, E0, atol=1e-3 * E0.max()))
    e2 = [e for e in sdb.scan() if e.name == "toluene_b_ex405nm"][0]
    check("a record saved this session is labelled DB + memory, its grid read from the .npz",
          e2.label.endswith("(DB + memory)") and sdb.grid_matches(e2.grid(), sdb.grid_of(sample)))
    entry, err = sdb.save_solvent(m, P_SOLV, "only_mem_ex405nm", folder=os.path.join(P_SOLV, "sub"))   # a file where the folder would be
    check("a folder that cannot be written: kept in memory, the reason given",
          err is not None and "only_mem_ex405nm" in sdb.SESSION and entry.phu_path is None)
    check("... and offered as (memory)", any(e.name == "only_mem_ex405nm" and e.origin == "memory"
                                              for e in sdb.scan()))
    del sdb.SESSION["only_mem_ex405nm"]
    try:
        sdb.save_solvent(m, P_SOLV, "bad/name")
        check("a name that is no file name is refused", False)
    except ValueError:
        check("a name that is no file name is refused", True)
    check("unique_name", sdb.unique_name("toluene_ex405nm") == "toluene_ex405nm_2")
    from tcspc_analysis import scatter as sc
    saved = os.environ.pop("TCSPC_SOLVENT_DB")
    try:
        check("the Scatter database lives in data_base", sc.default_db_path()
              == os.path.join(DB, "solvent_scatter_db.json"))
        import tcspc_analysis.scatter as scm
        real = scm.user_dir
        scm.user_dir = lambda: os.path.join(TMP, "prog")
        os.makedirs(os.path.join(TMP, "prog"), exist_ok=True)
        open(os.path.join(TMP, "prog", "solvent_scatter_db.json"), "w").write("{}")
        check("... one still in the program folder is read there while data_base has none",
              sc.default_db_path() == os.path.join(TMP, "prog", "solvent_scatter_db.json"))
        open(os.path.join(DB, "solvent_scatter_db.json"), "w").write("{}")
        check("... and data_base's once it is there", sc.default_db_path()
              == os.path.join(DB, "solvent_scatter_db.json"))
        os.remove(os.path.join(DB, "solvent_scatter_db.json"))
        scm.user_dir = real
    finally:
        os.environ["TCSPC_SOLVENT_DB"] = saved
    os.remove(other_grid)

# =============================================================================================
if section("SV-3"):
    m = model_of(P_SAMPLE, P_SOLV)
    m.solvent_dwl_nm, m.solvent_dt_ps, m.solvent_scale, m.solvent_sub = 0.8, 20.0, 0.3, True
    m.rebuild()
    want = sf.moved_solvent(m.S_block, m.wls, m.dt_ps, 0.8, 20.0, 1.0)
    check("S_raw is the solvent moved; S_block as measured", np.allclose(m.S_raw, want)
          and not np.allclose(m.S_block, want))
    check("E_raw = counts - scale x moved solvent", np.allclose(m.E_raw, m.E_counts - 0.3 * want))
    i = int(np.argmin(np.abs(m.wls - EXC)))
    check("with the numbers the sample was made with, the scatter is gone from the map",
          np.abs(m.E[i - 3:i + 4]).max() < 0.01 * m.S_block.max(), f"{np.abs(m.E[i - 3:i + 4]).max():.3g}")
    check("the three numbers are settings (copy_settings_from)",
          {"solvent_dwl_nm", "solvent_dt_ps", "solvent_origin"} <= set(TRESModel.SETTINGS))
    m2 = TRESModel(m.phu, build=False); m2.copy_settings_from(m); m2.rebuild()
    check("... a copy subtracts the same", np.allclose(m2.E, m.E, equal_nan=True))
    m.rebin = 4; m.rebuild()
    check("on another BIN the shift is the same in ps",
          np.allclose(m.S_raw, sf.moved_solvent(m.S_block, m.wls, m.dt_ps, 0.8, 20.0, 1.0)))
    m.masks = [(400.0, 410.0)]; m.rebuild()
    check("a masked curve is NaN in both", np.isnan(m.S_raw[m.mask_rows]).all()
          and np.isnan(m.S_block[m.mask_rows]).all())
    m.set_solvent(None)
    check("set_solvent(None) clears the numbers", m.solvent is None and m.solvent_scale == 1.0
          and not m.solvent_moved and not m.solvent_sub and m.solvent_origin is None)


# =============================================================================================
if section("SV-6"):
    from tcspc_analysis import solvent_grid as sg
    # a smooth solvent measured on two grids: the coarse one put on the fine one is the fine one
    def measured(res, nbins, wls, t0=3000.0):
        t = (np.arange(nbins) + 0.5) * res
        line = np.exp(-4 * np.log(2) * ((wls - 420.0) / 12.0) ** 2)
        pulse = np.exp(-4 * np.log(2) * ((t - t0) / 400.0) ** 2) + 0.002
        return (1e4 * line[:, None] * pulse[None, :]) * res / 4.0          # counts grow with the bin width
    def rec(res, nbins, wls, irf=True):
        c = measured(res, nbins, wls)
        if irf:
            t = (np.arange(nbins) + 0.5) * res
            c = np.vstack([5e3 * np.exp(-4 * np.log(2) * ((t - 3000.0) / 300.0) ** 2) * res / 4.0, c])
            wls = np.concatenate(([405.0], wls))
        return {"path": "x.phu", "ncurves": len(wls), "nbins": nbins, "res_ps": float(res),
                "counts": c, "wls": np.asarray(wls, float), "acq_ms": 1000}
    fine = rec(4.0, 4096, np.arange(380.0, 470.0, 2.0))
    same, notes = sg.regrid_solvent(fine, fine)
    check("the same grid: the record itself, nothing to say", same is fine and notes == [])
    coarse = rec(16.0, 1024, np.arange(380.0, 470.0, 4.0))
    out, notes = sg.regrid_solvent(coarse, fine)
    want = fine["counts"]
    rel = np.abs(out["counts"][1:] - want[1:]).max() / want[1:].max()
    shared = np.abs(out["counts"][1::2] - want[1::2]).max() / want[1:].max()
    check("16 ps / 4 nm steps on a 4 ps / 2 nm grid: at the wavelengths both have, the record measured "
          "there (within 2 %); between them the straight line (within 10 % of the peak on a 12 nm line)",
          out["counts"].shape == want.shape and shared < 0.02 and rel < 0.10, f"{shared:.4f} {rel:.4f}")
    check("... the grid is the sample's, the notes say what changed",
          out["nbins"] == 4096 and out["res_ps"] == 4.0 and np.allclose(out["wls"], fine["wls"])
          and any("16 -> 4 ps" in n for n in notes) and any("curves 24 -> 46" in n for n in notes)
          and not any(n.startswith("record") for n in notes), str(notes))
    check("... counts over the record are kept (time resampling)",
          np.isclose(out["counts"][0].sum(), coarse["counts"][0].sum(), rtol=1e-9))
    check("... the IRF curve goes to the IRF curve",
          abs(int(np.argmax(out["counts"][0])) * 4.0 - 3000.0) < 20.0)
    # coarser sample bins, a shorter solvent record, a sweep that covers only part of the sample's
    short = rec(4.0, 1024, np.arange(400.0, 440.0, 2.0))
    wide = rec(8.0, 1024, np.arange(380.0, 470.0, 2.0))
    out, notes = sg.regrid_solvent(short, wide)
    t_end = 1024 * 4.0
    k = int(t_end // 8.0)
    rows = out["counts"][1:]
    inside = (wide["wls"][1:] >= 400.0) & (wide["wls"][1:] <= 438.0)
    check("8 ps sample bins from 4 ps solvent bins: two bins summed",
          np.allclose(out["counts"][21, :k], short["counts"][11].reshape(-1, 2).sum(axis=1)[:k])
          and wide["wls"][21] == short["wls"][11] == 420.0)
    check("past the solvent's record: its background rate", np.allclose(rows[inside, k + 1:], rows[inside, k + 1:k + 2]))
    check("outside the solvent's sweep: 0, and said",
          not rows[~inside].any() and any("left at 0" in n for n in notes)
          and any("filled with its background" in n for n in notes), str(notes))
    far = rec(4.0, 4096, np.arange(700.0, 720.0, 2.0))
    try:
        sg.regrid_solvent(far, fine)
        check("no wavelength in common: refused", False)
    except ValueError as exc:
        check("no wavelength in common: refused", "no wavelength in common" in str(exc), str(exc))
    # through the model: the resampled solvent subtracts like one measured on the grid
    root_dir = os.path.join(TMP, "sv6")
    os.makedirs(root_dir, exist_ok=True)
    m = TRESModel(read_phu(P_SAMPLE))
    solv = read_phu(P_SOLV)
    c2 = solv["counts"].astype(float)
    half = {"path": P_SOLV, "ncurves": solv["ncurves"], "nbins": NBINS // 2, "res_ps": 2 * RES,
            "counts": c2.reshape(solv["ncurves"], NBINS // 2, 2).sum(axis=2), "wls": solv["wls"],
            "acq_ms": None}
    on, notes = sg.regrid_solvent(half, m.phu)
    m.set_solvent(on, "file"); m.solvent_sub = True; m.rebuild()
    a = m.E_raw.copy()
    m.set_solvent(solv, "file"); m.solvent_sub = True; m.rebuild()
    peak = np.nanmax(np.abs(m.S_raw))
    check("TRESModel: a solvent in 8 ps bins, resampled, subtracts like the 4 ps one (within 5 % of its peak)",
          np.nanmax(np.abs(a - m.E_raw)) < 0.05 * peak, f"{np.nanmax(np.abs(a - m.E_raw)) / peak:.3f}")

if section("SV-4") or section("SV-5"):
    import tkinter as tk
    from tkinter import ttk
    import tcspc_analysis.viewer_solvent as VS
    from tcspc_analysis.theme import apply_theme
    from tcspc_analysis.viewer import TRESViewer
    boxes, cb_errors = [], []
    for kind in ("showerror", "showwarning", "showinfo"):
        setattr(VS.messagebox, kind,
                lambda title="", msg="", _k=kind, **kw: boxes.append((_k, title, str(msg))))
    VS.messagebox.askyesno = lambda *a, **k: True
    next_open = {"path": ""}
    VS.filedialog.askopenfilename = lambda **kw: next_open["path"]
    next_name = {"name": None}
    VS.simpledialog.askstring = lambda *a, **kw: next_name["name"]
    root = tk.Tk()
    root.geometry("300x80+0+0")
    apply_theme(root)
    root.report_callback_exception = lambda *a: cb_errors.append("".join(traceback.format_exception(*a)))

    def pump(seconds=0.0):
        end = time.time() + seconds
        root.update()
        while time.time() < end:
            root.update()
            time.sleep(0.01)

    # the database: the records of SV-2, made again here when that section did not run
    folder = sdb.solvent_dir()
    os.makedirs(folder, exist_ok=True)
    import shutil
    for p in (P_SOLV, P_OTHER):
        if not os.path.exists(os.path.join(folder, os.path.basename(p))):
            shutil.copy(p, folder)
    top = tk.Toplevel(root)
    top.geometry("1500x950+0+0")
    tab = ttk.Frame(top)
    tab.pack(fill="both", expand=True)
    app = TRESViewer(tab, P_SAMPLE)
    pump(0.4)
    app.var_bin.set("4 ps"); app.apply_params(); pump(0.1)
    m = app.model

if section("SV-4"):
    def boxes_of(w, cls):
        out = []
        for c in w.winfo_children():
            if c.winfo_class() == cls:
                out.append(c)
            out += boxes_of(c, cls)
        return out
    titles = [str(b.cget("text")) for b in boxes_of(tab, "TLabelframe")]
    sg = [b for b in boxes_of(tab, "TLabelframe") if str(b.cget("text")) == "Solvent"][0]
    inner = [str(b.cget("text")) for b in boxes_of(sg, "TLabelframe")]
    check("the Solvent group: Subtract solvent over Remove scatter", inner == ["Subtract solvent", "Remove scatter"],
          str(inner))
    up = [b for b in boxes_of(sg, "TLabelframe")]
    check("... one over the other", up[0].winfo_y() < up[1].winfo_y() and up[0].winfo_x() == up[1].winfo_x())
    btns = [w for w in boxes_of(up[0], "TButton")]
    chk = app.chk_solv
    check("Load file... left of the Subtract solvent checkbox",
          btns and str(btns[0].cget("text")) == "Load file..." and btns[0].winfo_rootx() < chk.winfo_rootx()
          and abs(btns[0].winfo_rooty() - chk.winfo_rooty()) < 15)
    check("Save solvent in the Display group", str(app.btn_save_solvent.cget("text")) == "Save solvent"
          and any(str(b.cget("text")) == "Display" and str(app.btn_save_solvent) .startswith(str(b))
                  for b in boxes_of(tab, "TLabelframe")))
    check("records that fit are offered, the checkbox enabled and off, nothing subtracted",
          list(app.cb_solv.cget("values"))[:2] == ["toluene_ex405nm  (DB)", "DMSO_ex405nm  (DB)"]
          and str(chk.cget("state")) == "normal" and not app.var_solv.get() and m.solvent is None
          and app.var_solv_pick.get() == "toluene_ex405nm  (DB)", str(app.cb_solv.cget("values")))
    E0 = m.E.copy()
    app.var_solv.set(True); app._on_solvent_check(); pump(0.2)
    check("ticking takes the first record and subtracts it",
          m.solvent is not None and m.solvent_sub and m.solvent["path"].endswith("toluene_ex405nm.phu")
          and m.solvent_origin == "db" and not np.allclose(m.E, E0, equal_nan=True))
    check("... and its FFTs are written beside it (put in by hand without them)",
          os.path.exists(os.path.join(folder, "toluene_ex405nm.npz")))
    app.var_solv_pick.set("DMSO_ex405nm  (DB)"); app._on_solvent_pick(); pump(0.2)
    check("picking another record: used at scale 1, still subtracted",
          m.solvent["path"].endswith("DMSO_ex405nm.phu") and m.solvent_sub and m.solvent_scale == 1.0)
    boxes.clear()
    next_open["path"] = P_X
    app.load_solvent_file(); pump(0.2)
    check("Load file...: a record from elsewhere is used, the subtraction switched off",
          m.solvent["path"] == P_X and m.solvent_origin == "file" and not m.solvent_sub
          and not app.var_solv.get() and str(chk.cget("state")) == "normal"
          and app.var_solv_pick.get() == "toluene_ex375nm  (file)" and not boxes, str(boxes))
    check("... listed with the database records", list(app.cb_solv.cget("values"))[-1] == "toluene_ex375nm  (file)")
    next_open["path"] = write_phu(os.path.join(TMP, "far.phu"), np.ones((5, 64)), np.arange(5.0) + 900)
    app.load_solvent_file(); pump(0.1)
    check("a record with no wavelength in common is refused, the one in use kept",
          boxes and boxes[-1][0] == "showerror" and m.solvent["path"] == P_X)
    boxes.clear()
    small = write_phu(os.path.join(TMP, "small.phu"), np.ones((5, 64)) * 2.0, np.arange(5.0) + 400)
    next_open["path"] = small
    app.load_solvent_file(); pump(0.1)
    check("a record on another grid is resampled to the sample's, with a note saying what was converted",
          m.solvent["path"] == small and m.solvent["counts"].shape == read_phu(P_SAMPLE)["counts"].shape
          and m.solvent.get("regridded") and boxes and boxes[-1][0] == "showinfo"
          and "resampled" in app.var_solvinfo.get(), str(boxes[-1:]) + app.var_solvinfo.get())
    boxes.clear()
    next_open["path"] = P_X
    app.load_solvent_file(); pump(0.1)
    # Save solvent: the file on show into the database
    next_name["name"] = "dye_as_solvent_ex405nm"
    boxes.clear()
    app.save_solvent(); pump(0.2)
    check("Save solvent: written and kept in memory, then offered",
          os.path.exists(os.path.join(folder, "dye_as_solvent_ex405nm.phu"))
          and os.path.exists(os.path.join(folder, "dye_as_solvent_ex405nm.npz"))
          and "dye_as_solvent_ex405nm" in sdb.SESSION
          and "dye_as_solvent_ex405nm  (DB + memory)" in app.cb_solv.cget("values")
          and boxes and boxes[-1][0] == "showinfo", str(boxes))
    next_name["name"] = None
    n = len(os.listdir(folder))
    app.save_solvent(); pump(0.1)
    check("Save solvent cancelled: nothing written", len(os.listdir(folder)) == n)
    # a sample on another grid: nothing fits
    other = write_phu(os.path.join(TMP, "other_ex405nm.phu"), np.ones((5, 512)) * 3, np.arange(5.0) * 5 + 900)
    app.load(other); pump(0.3)
    check("a sample that no record fits: checkbox disabled, says so",
          app.model.solvent is None and str(chk.cget("state")) == "disabled"
          and app.var_solvinfo.get() == app.NO_SOLVENT and str(app.cb_solv.cget("state")) == "disabled")
    app.load(P_SAMPLE); pump(0.3)
    app.var_bin.set("4 ps"); app.apply_params(); pump(0.1)
    m = app.model
    check("back on the sample: offered again, off", str(chk.cget("state")) == "normal"
          and not app.var_solv.get() and m.solvent is None)

if section("SV-5"):
    boxes.clear()
    m = app.model
    app.open_solvent(); pump(0.5)
    w = app._solvent_win
    check("Subtract solvent opens with the first record taken (the checkbox still off)",
          w is not None and w.alive and m.solvent is not None and not m.solvent_sub
          and m.solvent["path"].endswith("toluene_ex405nm.phu"))
    check("... showing sample, moved solvent and result, as maps and FFTs",
          len(w._ims) == 6 and all(k in w._ims for k in (("map", "result"), ("fft", "result"))))
    r0 = np.array(w._maps["result"]).copy()
    w._sliders["dt"].set(20.0); pump(0.25)
    check("a slider redraws the result (after a short wait)", w._vals["dt"] == 20.0
          and not np.allclose(w._maps["result"], r0, equal_nan=True))
    w._vars["dwl"].set("0.8"); w._on_entry("dwl"); pump(0.25)
    w._vars["scale"].set("0.3"); w._on_entry("scale"); pump(0.25)
    want = sf.moved_solvent(m.S_block, m.wls, m.dt_ps, 0.8, 20.0, 0.3)
    check("the window's solvent is the record moved and scaled by the three numbers",
          np.allclose(w._raw["solvent"], want, equal_nan=True))
    _, Fe = sf.time_spectrum(m.E_counts, m.dt_ps)
    _, Fv = sf.time_spectrum(want, m.dt_ps)
    check("the result's FFT is |FFT(sample) - FFT(solvent)|", np.allclose(w._ffts["result"], np.abs(Fe - Fv),
                                                                       equal_nan=True))
    check("the live model is untouched before Apply", not m.solvent_sub and m.solvent_scale == 1.0
          and "not applied yet" in w.var_info.get())
    w._reset(); pump(0.1)
    w._fit(("dwl", "dt", "scale")); pump(0.2)
    check("Fit all finds 0.8 nm, 20 ps, x0.3", abs(w._vals["dwl"] - 0.8) < 0.15
          and abs(w._vals["dt"] - 20.0) < 3 and abs(w._vals["scale"] - 0.3) < 0.02, str(w._vals))
    want = np.array(w._maps["result"]).copy()
    w.apply(); pump(0.3)
    check("Apply: the numbers in the model, the subtraction on, the main map is the window's result",
          m.solvent_sub and app.var_solv.get() and m.solvent_dwl_nm == w._vals["dwl"]
          and m.solvent_dt_ps == w._vals["dt"] and m.solvent_scale == w._vals["scale"]
          and np.allclose(m.E, want, equal_nan=True) and "applied in the main window" in w.var_info.get())
    check("the main label and the export note name the move",
          f'{w._vals["dwl"]:+g} nm' in app.var_solvinfo.get()
          and f'moved {w._vals["dwl"]:+g} nm {w._vals["dt"]:+g} ps' in app._export_note(),
          app.var_solvinfo.get() + " | " + app._export_note())
    for axis in ("wavelength", "time"):
        for mode in ("Amplitude difference", "Complex difference"):
            w.var_axis.set(axis); w.var_mode.set(mode); w._on_view(new_axis=True); pump(0.1)
    check("FFT axis and result views switch without an error", not cb_errors, cb_errors[0][-400:] if cb_errors else "")
    w.var_axis.set("wavelength"); w._on_view(new_axis=True)
    w.var_mode.set("Amplitude difference"); w._on_view()
    _, Le = sf.wavelength_spectrum(m.E_counts, m.wls)
    _, Lv = sf.wavelength_spectrum(w._raw["solvent"], m.wls)
    check("amplitude difference on the wavelength axis is |F(sample)| - |F(solvent)|",
          np.allclose(w._ffts["result"], np.abs(Le) - np.abs(Lv), equal_nan=True))
    # click a map: the cursor follows
    ax = w.ax_map[0]
    class Ev:
        inaxes, xdata, ydata = ax, float(m.wls[10]), float(m.times[100])
    w._on_click(Ev); pump(0.05)
    check("a click on a map moves the cursor", w._cursor == (10, 100))
    w._vals["scale"] = 0.9; w._show_val("scale"); w._update()
    w._on_close(); pump(0.1)
    check("Close without Apply leaves the main window as it was", m.solvent_scale != 0.9 and m.solvent_sub)
    # the Crop window shows the solvent in use and previews with the move
    app.open_crop(); pump(0.4)
    c = app._crop_win
    check("the Crop window names the solvent and its move",
          c.var_solv_name.get().startswith("toluene_ex405nm.phu") and "moved" in c.var_solv_name.get(),
          c.var_solv_name.get())
    c._apply(); pump(0.2)
    check("Crop Apply leaves the solvent and its numbers", m.solvent_sub and m.solvent_moved)
    c._on_close()
    # a new file closes the window and drops the solvent
    app.open_solvent(); pump(0.3)
    w = app._solvent_win
    app.load(P_SAMPLE); pump(0.3)
    check("a new file closes the window and starts without a solvent",
          not w.alive and app.model.solvent is None)

if ran and ("SV-4" in ran or "SV-5" in ran):
    _current[0] = ""
    check("no Tk callback exception", not cb_errors, cb_errors[0][-900:] if cb_errors else "")
    errs = [b for b in boxes if b[0] == "showerror"]
    root.destroy()

_current[0] = ""
if ONLY and sorted(set(ONLY)) != sorted(set(ran)):
    check("every requested section exists", False, str(sorted(set(ONLY) - set(ran))))
print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
