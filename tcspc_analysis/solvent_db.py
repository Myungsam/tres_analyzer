"""The solvent database: pure-solvent records kept for "Subtract solvent".

    data_base/                      (paths.user_dir(), or TCSPC_DATA_BASE)
        solvent/
            DMSO_ex405nm.phu        the record as measured (a copy)
            DMSO_ex405nm.npz        its FFTs (fft_record) and its grid
        solvent_scatter_db.json     the Scatter window's bands (scatter.py)

A record goes in with "Save solvent" (the Display group): the file on show
is copied here, its time-axis and wavelength-axis FFTs written next to it,
and it is also kept in memory for the rest of the session (SESSION), so it
can be used at once without being read again. A .phu put into the folder by
hand is found as well; its .npz is written the first time it is read.

Which records fit a sample (candidates): when both names carry one
("..._ex405nm"), the same excitation wavelength, and a grid that is the
sample's or can be converted to it - another time resolution, bin count or
wavelength sweep is resampled by solvent_grid before the bin by bin
subtraction; a record with no wavelength in common is not offered. A record whose solvent name appears in the sample's
file name comes first ("naphophen_toluene_ex405nm" -> toluene).

Pure numpy, no GUI.
"""
import datetime
import json
import os
import re
import shutil

import numpy as np

from .paths import user_dir
from .phu import read_phu

DATA_BASE = "data_base"
SOLVENT_DIR = "solvent"
FFT_FORMAT = "tcspc_analysis solvent fft"
FFT_VERSION = 1

_EX = re.compile(r"ex[_\-\s]?(\d+(?:\.\d+)?)\s*nm", re.IGNORECASE)

# records saved in this session, by name: the "kept in memory" half of
# Save solvent. {name: Entry}
SESSION = {}
# grids of records read once (path, mtime) -> grid dict; a record of 50 MB is
# not read again only to learn that it does not fit a sample
_GRIDS = {}


def data_base_dir():
    """The data_base folder: TCSPC_DATA_BASE, else data_base in the program's
    folder (paths.user_dir)."""
    return os.environ.get("TCSPC_DATA_BASE") or os.path.join(user_dir(), DATA_BASE)


def solvent_dir():
    return os.path.join(data_base_dir(), SOLVENT_DIR)


def excitation_of(name):
    """The excitation wavelength a file name carries ("..._ex405nm"), or None."""
    hit = _EX.search(os.path.basename(str(name)))
    return float(hit.group(1)) if hit else None


def solvent_of(name):
    """The solvent part of a record's name: what comes before "_ex405nm"
    ("DMSO_ex405nm" -> "DMSO"), else the whole stem."""
    stem = os.path.splitext(os.path.basename(str(name)))[0]
    hit = _EX.search(stem)
    if hit and hit.start() > 0:
        stem = stem[:hit.start()]
    return stem.strip(" _-") or stem


def grid_of(phu):
    """What a bin by bin subtraction needs to agree on."""
    return {"ncurves": int(phu["ncurves"]), "wls": np.asarray(phu["wls"], float),
            "nbins": int(phu["nbins"]), "res_ps": float(phu["res_ps"]),
            "acq_ms": phu.get("acq_ms")}


def grid_matches(a, b):
    """True when grids ``a`` and ``b`` (grid_of) allow a bin by bin subtraction."""
    return (a["ncurves"] == b["ncurves"] and a["nbins"] == b["nbins"]
            and np.isclose(a["res_ps"], b["res_ps"], rtol=1e-9, atol=0.0)
            and np.allclose(a["wls"], b["wls"], rtol=0.0, atol=1e-6))


class Entry:
    """One solvent record: in the database folder, in memory, or both.

    name      the file stem ("toluene_ex405nm")
    solvent   the solvent ("toluene"); ex_nm the excitation (or None)
    phu_path  the .phu in the database folder (None: only in memory)
    origin    "db" (found in the folder), "memory" (saved this session and
              not written), "file" (loaded from elsewhere with Load file)
    """

    def __init__(self, name, phu_path=None, phu=None, origin="db"):
        self.name = name
        self.solvent = solvent_of(name)
        self.ex_nm = excitation_of(name)
        self.phu_path = phu_path
        self._phu = phu
        self.origin = origin
        self.regrid = False     # set by candidates(): on another grid, converted when used

    def __repr__(self):
        return f"Entry({self.name!r}, {self.origin})"

    @property
    def fft_path(self):
        return None if not self.phu_path else os.path.splitext(self.phu_path)[0] + ".npz"

    @property
    def label(self):
        where = {"db": "DB", "memory": "memory", "file": "file"}[self.origin]
        if self.origin == "db" and self.name in SESSION:
            where = "DB + memory"
        if self.regrid:
            where += ", resampled"
        return f"{self.name}  ({where})"

    def grid(self):
        """The record's grid, from memory, the .npz, or (once) the .phu."""
        if self._phu is not None:
            return grid_of(self._phu)
        key = (self.phu_path, _mtime(self.phu_path))
        if key in _GRIDS:
            return _GRIDS[key]
        g = _grid_from_npz(self.fft_path)
        if g is None:
            g = grid_of(self.load())
        _GRIDS[key] = g
        return g

    def load(self):
        """The record (phu dict). A database record is read from disk each
        time it is asked for unless it was saved this session: 50 MB records
        are not all held in memory."""
        if self._phu is not None:
            return self._phu
        if self.name in SESSION and SESSION[self.name]._phu is not None:
            return SESSION[self.name]._phu
        return read_phu(self.phu_path)


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except (OSError, TypeError):
        return None


def _grid_from_npz(path):
    if not path or not os.path.exists(path):
        return None
    try:
        with np.load(path, allow_pickle=False) as z:
            return {"ncurves": int(z["grid_ncurves"]), "wls": np.asarray(z["grid_wls"], float),
                    "nbins": int(z["grid_nbins"]), "res_ps": float(z["grid_res_ps"]),
                    "acq_ms": None}
    except (OSError, KeyError, ValueError):
        return None


def scan(folder=None):
    """Every record: the .phu files of the database folder, then the ones
    saved this session that are not there. Sorted by solvent, excitation."""
    folder = folder or solvent_dir()
    out, seen = [], set()
    if os.path.isdir(folder):
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith(".phu"):
                name = os.path.splitext(fn)[0]
                out.append(Entry(name, os.path.join(folder, fn), origin="db"))
                seen.add(name)
    for name, e in SESSION.items():
        if name not in seen:
            out.append(e)
    out.sort(key=lambda e: (e.solvent.lower(), e.ex_nm or 0.0, e.name.lower()))
    return out


def candidates(sample_phu, sample_path="", entries=None, first_is_irf=True):
    """The records that can be subtracted from ``sample_phu``: the same
    excitation (within 1 nm) when both names carry one, and a grid that is
    the same or can be converted to it (solvent_grid: another time resolution,
    bin count or wavelength sweep that shares wavelengths with the sample;
    those get ``regrid`` set). Records whose solvent name is in the sample's
    file name come first, and within that the ones on the same grid."""
    from .solvent_grid import regrid_problems      # (it imports this module)
    entries = scan() if entries is None else entries
    g = grid_of(sample_phu)
    ex = excitation_of(sample_path)
    stem = os.path.basename(str(sample_path)).lower()
    hits = []
    for e in entries:
        try:
            ge = e.grid()
        except (OSError, ValueError):       # unreadable record: not offered
            continue
        e.regrid = not grid_matches(ge, g)
        if e.regrid and regrid_problems(g, ge, first_is_irf):
            continue
        if ex is not None and e.ex_nm is not None and abs(ex - e.ex_nm) > 1.0:
            continue
        hits.append(e)
    hits.sort(key=lambda e: (0 if e.solvent.lower() in stem else 1, e.regrid))
    return hits


# ==========================================================================
# the FFTs kept with a record
# ==========================================================================
def _filled_rows(E):
    """E with NaN rows (masked curves) as 0, for a transform."""
    return np.where(np.isfinite(E), E, 0.0)


def fft_record(model):
    """The FFTs of the counts ``model`` shows (TRESModel.E_counts: the map's
    curves, time window and binning, before solvent, scatter and background
    come off), complete - real and imaginary parts - so they can be taken
    apart and transformed back:

        time axis        F_t[w, f]  = rfft over the time bins of curve w
        wavelength axis  F_l[k, t]  = rfft over the wavelengths of bin t

    with the axes (freqs_ghz, k_per_nm) and the settings they were made
    with. complex64: half the size, far below the counting noise."""
    E = _filled_rows(model.E_counts)
    F_t = np.fft.rfft(E, axis=1).astype(np.complex64)
    F_l = np.fft.rfft(E, axis=0).astype(np.complex64)
    step = float(np.median(np.diff(model.wls))) if model.n_w > 1 else 1.0
    g = grid_of(model.phu)
    return {
        "format": np.array(FFT_FORMAT), "version": np.array(FFT_VERSION),
        "time_fft": F_t,
        "freqs_ghz": np.fft.rfftfreq(model.n_t, d=model.dt_ps) * 1000.0,
        "wavelength_fft": F_l,
        "k_per_nm": np.fft.rfftfreq(model.n_w, d=abs(step) or 1.0),
        "wls_nm": np.asarray(model.wls, float),
        "times_ps": np.asarray(model.times, float),
        "settings": np.array(json.dumps({
            "wl_offset": float(model.wl_offset), "rebin": int(model.rebin),
            "dt_ps": float(model.dt_ps), "t_min_ps": float(model.t_min_ps),
            "t_max_ps": float(model.t_max_ps), "t0_ps": float(model.t0),
            "first_is_irf": bool(model.first_is_irf),
            "crop_wl": list(model.crop_wl) if model.crop_wl else None,
            "masks": [list(m) for m in model.masks],
            "saved": datetime.datetime.now().isoformat(timespec="seconds")})),
        "grid_ncurves": np.array(g["ncurves"]), "grid_wls": g["wls"],
        "grid_nbins": np.array(g["nbins"]), "grid_res_ps": np.array(g["res_ps"]),
    }


def write_fft(model, path):
    """Write fft_record(model) to ``path`` (.npz, compressed), via a temporary
    file so a failed write leaves the old one."""
    tmp = path + ".tmp.npz"
    np.savez_compressed(tmp, **fft_record(model))
    os.replace(tmp, path)


def read_fft(path):
    """The arrays write_fft wrote, with ``settings`` as a dict."""
    with np.load(path, allow_pickle=False) as z:
        out = {k: z[k] for k in z.files}
    out["settings"] = json.loads(str(out["settings"]))
    return out


def save_solvent(model, src_path, name, folder=None, to_disk=True):
    """Save solvent: keep the record ``model`` shows in memory (SESSION) and,
    with ``to_disk``, copy its .phu into the database folder under ``name``
    and write its FFTs next to it. -> (Entry, error or None): a failed write
    leaves the record in memory and says why."""
    name = str(name).strip()
    if not name or any(c in name for c in '\\/:*?"<>|'):
        raise ValueError("Give the record a name that can be a file name.")
    folder = folder or solvent_dir()
    entry = Entry(name, os.path.join(folder, name + ".phu"), phu=model.phu, origin="memory")
    SESSION[name] = entry
    if not to_disk:
        return entry, None
    try:
        os.makedirs(folder, exist_ok=True)
        if not (src_path and os.path.exists(src_path)
                and os.path.exists(entry.phu_path)
                and os.path.samefile(src_path, entry.phu_path)):
            if src_path and os.path.exists(src_path):
                shutil.copy2(src_path, entry.phu_path)
            else:
                raise OSError(f"the record's file {src_path!r} is not there to copy")
        write_fft(model, entry.fft_path)
        entry.origin = "db"
        _GRIDS.pop((entry.phu_path, _mtime(entry.phu_path)), None)
        return entry, None
    except OSError as exc:
        entry.phu_path = None
        return entry, str(exc)


def ensure_fft(entry, model):
    """Write the FFTs of a database record that has none yet (a .phu put in
    the folder by hand), from ``model`` - that record shown with the sample's
    settings. Quietly does nothing for a record outside the folder or when
    the folder cannot be written."""
    if entry.origin != "db" or not entry.phu_path or os.path.exists(entry.fft_path):
        return False
    try:
        write_fft(model, entry.fft_path)
        return True
    except OSError:
        return False


def unique_name(name, folder=None):
    """``name``, or ``name`` with _2, _3 ... when the folder already has it."""
    folder = folder or solvent_dir()
    out, i = name, 2
    while os.path.exists(os.path.join(folder, out + ".phu")):
        out, i = f"{name}_{i}", i + 1
    return out
