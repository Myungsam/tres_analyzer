"""Write a new Origin project (.opju) from the staged CSV files.

The same process as TA_Analyzer_rev5 (add_function/ta_opju_builder.py): the
project is made from nothing - no template project is read - by the Origin
that is installed on this PC, driven over COM (``Origin.Application``,
through ``comtypes``), so Origin itself writes the file and its own version
opens it. Every staged CSV becomes a worksheet of the workbook "Book1"; a
slot with no CSV becomes an empty sheet. Each sheet with data then gets its
graph.

Graph look: the TRES map always takes the style of the contour graph in
``Data\\data_format.opju`` (style_project): Origin opens that project first,
saves its contour graph as a graph template, and the map is drawn from it
(axes and colour scale then fitted to the TRES data). Otherwise - and for
the other graphs - a graph template (``.otpu``) named after the graph in
``origin_templates/`` next to this file is used when there is one - make it
in Origin (graph window: File > Save Template As) to get your own axes,
colours and fonts. Without one, Origin's own templates are used ("contour"
for the map, "line" for the rest).

Origin must not be running: a running Origin would be the one COM talks to,
with the user's unsaved work in it. build() refuses then.

Only comtypes and numpy; importing this module does not start Origin.
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np

from .paths import user_dir

BOOK = "Book1"
OUTPUT_NAME = "TRES_filled.opju"

# (builder key, sheet) in sheet order. The keys are the staging keys of
# opju_export.SLOTS; OPTIONAL ones get a sheet only when they were staged.
SHEETS = [("TRES_map", "TRES_map"), ("steady_state", "Steady_state"),
          ("pinned_decays", "Decays"), ("EADS", "EADS"), ("DADS", "DADS")]
OPTIONAL_SHEETS = [("kinetics_fit", "Kinetics_fit")]

# sheet -> (graph template name, kind, Origin's own template used without it)
GRAPHS = {
    "TRES_map":     ("TRES_map", "contour", "contour"),
    "Steady_state": ("TRES_steady_state", "line", "line"),
    "Decays":       ("TRES_decays", "line", "line"),
    "EADS":         ("TRES_EADS", "line", "line"),
    "DADS":         ("TRES_DADS", "line", "line"),
    "Kinetics_fit": ("TRES_kinetics_fit", "line", "line"),
}
COLOR_SCALE_TITLE = "Counts"     # the TRES map's colour scale
PLOT_TYPE = {"line": 200, "scatter": 201, "contour": 226}
AXIS_TITLES = {         # sheet -> (x title, y title)
    "TRES_map": ("Wavelength (nm)", "Time (ps)"),
    "Steady_state": ("Wavelength (nm)", "Normalized intensity"),
    "Decays": ("Time (ps)", "Counts"),
    "EADS": ("Wavelength (nm)", "Amplitude"),
    "DADS": ("Wavelength (nm)", "Amplitude"),
    "Kinetics_fit": ("Time (ps)", "Counts"),
}
# the project whose contour graph styles the TRES map (Data folder, local)
STYLE_PROJECT_NAME = "data_format.opju"
# plot type ids of a contour / heat map (LabTalk layer.plotN.pid)
CONTOUR_PIDS = (226, 243, 105)
TEMPLATE_DIR = os.path.join(
    getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "origin_templates")


# ==========================================================================
#  Origin over COM
# ==========================================================================
# OriginLab's executables (Origin95_64.exe, Origin64.exe, ORIGIN~1.EXE); the
# numbers tell them from the EA games launcher "Origin.exe".
ORIGINLAB_EXE = re.compile(r"^(origin\d+(_64)?|origin~\d+)\.exe$", re.I)


def running_origin():
    """Image names of the OriginLab Origin processes running now. When that
    cannot be found out, Origin is taken to be running (the safe side)."""
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True,
                             text=True, errors="replace", check=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.CalledProcessError):
        return ["(could not list the processes)"]
    names = [ln.split('","')[0].strip('"') for ln in out.splitlines() if ln]
    return sorted({n for n in names if ORIGINLAB_EXE.match(n)})


def load_comtypes():
    """comtypes with numpy arrays passed as SAFEARRAYs, or a RuntimeError
    saying how to get it."""
    try:
        import comtypes
        import comtypes.client
        from comtypes import npsupport
    except ImportError as exc:
        raise RuntimeError(
            "Writing .opju needs the comtypes package (and OriginLab Origin on this PC).\n"
            f'Install it into this Python:\n  "{sys.executable}" -m pip install comtypes'
        ) from exc
    npsupport.enable()
    return comtypes


class Origin:
    """A hidden Origin, started for one build."""

    def __init__(self):
        comtypes = load_comtypes()
        try:
            self.app = comtypes.client.CreateObject("Origin.Application")
        except OSError as exc:
            raise RuntimeError(
                "Origin could not be started. The .opju export needs OriginLab Origin "
                f"(2018 or later) installed on this PC.\n({exc})") from exc

    def lt(self, script):
        if not self.app.Execute(script):
            raise RuntimeError(f"Origin command failed: {script}")

    def set_text(self, target, text):
        """Set the text of a graph object (xb, yl, ...). The text goes through
        an Origin string variable, so LabTalk does not read %, $( or Hangul."""
        self.app.LTStr["tres_text$"] = str(text)
        self.lt(f"{target}.text$ = tres_text$;")

    def exit(self):
        try:
            self.app.IsModified = False         # no save prompt after a failure
        except Exception:
            pass
        try:
            self.app.Exit()
        except Exception:
            pass

    def new_book(self, sheets):
        self.app.NewProject()
        self.lt(f"newbook name:={BOOK} sheet:=1 option:=lsname;")
        self.lt(f"win -a {BOOK}; page.active=1; wks.name$={sheets[0]};")
        for s in sheets[1:]:
            self.lt(f"newsheet book:={BOOK} name:={s};")

    def put(self, sheet, arr):
        arr = np.ascontiguousarray(np.asarray(arr, dtype=np.float64))
        if not self.app.PutWorksheet(f"[{BOOK}]{sheet}", arr, 0, 0):
            raise RuntimeError(f"Could not write the data of sheet {sheet}")
        self._mark_missing(sheet, arr)

    def _mark_missing(self, sheet, arr):
        """A NaN written by PutWorksheet is not Origin's missing value (--):
        the last curve of a layer is then drawn with a vertical line at the
        edge of a gap. Set each NaN run to LabTalk's 0/0 (missing)."""
        cmds = []
        for c in range(arr.shape[1]):
            nan = np.isnan(arr[:, c])
            if not nan.any():
                continue
            edges = np.flatnonzero(np.diff(np.r_[0, nan.astype(int), 0]))
            cmds.append(f"range rr=[{BOOK}]{sheet}!col({c + 1});")
            cmds += [f"for(ii={a + 1};ii<={b};ii++) rr[ii]=0/0;"
                     for a, b in zip(edges[::2], edges[1::2])]
        for i in range(0, len(cmds), 200):          # scripts of a bounded length
            chunk = cmds[i:i + 200]
            if not chunk[0].startswith("range"):    # a later chunk names its column again
                head = next(x for x in reversed(cmds[:i]) if x.startswith("range"))
                chunk = [head] + chunk
            self.lt(" ".join(chunk))

    def get(self, sheet, shape):
        """The sheet's values as an array of ``shape`` (Origin leaves off empty
        trailing rows and columns: those come back as NaN)."""
        back = np.asarray(self.app.GetWorksheet(f"[{BOOK}]{sheet}", 0, 0, -1, -1, 0),
                          dtype=np.float64)
        out = np.full(shape, np.nan)
        if back.ndim == 2:
            r, c = min(shape[0], back.shape[0]), min(shape[1], back.shape[1])
            out[:r, :c] = back[:r, :c]
        return out

    def label(self, sheet, labels):
        """[(column from 1, comment, long name, units), ...]; None leaves one as it is."""
        cols = self.app.FindWorksheet(f"[{BOOK}]{sheet}").Columns
        for col, comment, lname, units in labels:
            c = cols(col - 1)
            if comment is not None:
                c.Comments = comment
            if lname is not None:
                c.LongName = lname
            if units is not None:
                c.Units = units

    def contour_template(self, project, out_dir, name):
        """Open ``project``, save its first contour graph as ``name``.otpu in
        ``out_dir`` (a LabTalk-safe folder); -> (path, graph name). The
        project is closed again by the next NewProject, unsaved."""
        if not self.app.Load(os.path.abspath(project)):
            raise RuntimeError(f"Origin could not open {project}")
        self.app.LTStr["tres_src$"] = ""
        ids = " || ".join(f"tres_pid=={i}" for i in CONTOUR_PIDS)
        self.lt('int tres_pid; tres_src$=""; '
                'doc -e P { if (tres_src$=="") { loop(tres_li,1,page.nlayers) { page.active=tres_li; '
                'loop(tres_pi,1,layer.numplot) { tres_pid=layer.plot$(tres_pi).pid; '
                f'if (tres_src$=="" && ({ids})) tres_src$=%H; }} }} }} }}')
        graph = str(self.app.LTStr["tres_src$"] or "").strip()
        if not graph:
            raise RuntimeError(f"{os.path.basename(project)} has no contour graph")
        self.lt(f'template_saveas pg:=[{graph}] template:="{name}" filepath:="{out_dir}" '
                'emf:=0 bmp:=0;')
        path = os.path.join(out_dir, name + ".otpu")
        if not os.path.isfile(path):
            raise RuntimeError(f"Origin did not save the template of {graph}")
        try:
            self.app.IsModified = False         # NewProject then closes it unasked
        except Exception:
            pass
        return path, graph

    def graph_count(self):
        return self.app.GraphPages.Count

    def save(self, path):
        if not self.app.Save(os.path.abspath(path)):
            raise RuntimeError(f"Origin could not save the project: {path}")


# ==========================================================================
#  staged CSV -> sheet
#  each prep_* returns (array, [(column, comment, long name, units)], note)
# ==========================================================================
def _num(x):
    x = x.strip().lower()
    if x in ("", "nan", "-nan"):
        return np.nan
    if x in ("inf", "-inf"):
        return np.inf if x == "inf" else -np.inf
    try:
        return float(x)
    except ValueError:
        return np.nan


def read_csv(path):
    """(header, numeric array) of a CSV this program wrote: lines that start
    with '#' (the preamble) are skipped, the first other line is the header."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.reader(fh) if r and not r[0].lstrip().startswith("#")]
    if len(rows) < 2:
        raise ValueError(f"no data in {os.path.basename(path)}")
    header = [h.strip() for h in rows[0]]
    arr = np.array([[_num(v) for v in r] for r in rows[1:]], dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] < 2:
        raise ValueError(f"too few columns in {os.path.basename(path)}")
    return header, arr


def fmt_tau(h):
    """'EADS_1.234ps' -> '1.23 ps'; '..._inf' -> 'inf'."""
    if h.lower().endswith("inf"):
        return "inf"
    m = re.search(r"([-+]?\d[\d.]*(?:[eE][-+]?\d+)?)\s*ps", h)
    return f"{float(m.group(1)):.3g} ps" if m else h


def prep_map(path):
    """TRES map: rows = delay, col 1 = time, one column per wavelength (its
    value kept in the column's Comments, which the contour reads as X)."""
    header, arr = read_csv(path)
    labels = [(1, None, "Time", "ps")]
    labels += [(j + 1, header[j], None, None) for j in range(1, len(header))]
    return arr, labels, f"{arr.shape[0]} delays x {arr.shape[1] - 1} wavelengths"


def prep_steady(path):
    header, arr = read_csv(path)
    labels = [(1, None, "Wavelength", "nm"), (2, None, "Counts", "counts"),
              (3, None, "Normalized", "a. u.")][:arr.shape[1]]
    return arr, labels, f"{arr.shape[0]} wavelengths"


def prep_decays(path):
    header, arr = read_csv(path)
    labels = [(1, None, "Time", "ps")]
    labels += [(k + 1, header[k], header[k], "counts") for k in range(1, len(header))]
    return arr, labels, f"{arr.shape[1] - 1} decays x {arr.shape[0]} delays"


def prep_spectra(path):
    """EADS / DADS: wavelength, then one column per lifetime."""
    header, arr = read_csv(path)
    labels = [(1, None, "Wavelength", "nm")]
    labels += [(k + 1, fmt_tau(header[k]), header[k].split("_")[0], "a. u.")
               for k in range(1, len(header))]
    return arr, labels, f"{arr.shape[1] - 1} components"


def prep_kinetics(path):
    header, arr = read_csv(path)
    names = {"delay_ps": ("Time", "ps")}
    labels = [(k + 1, None, *names.get(h, (h.capitalize(), "counts")))
              for k, h in enumerate(header)]
    return arr, labels, f"{arr.shape[0]} delays"


PREP = {"TRES_map": prep_map, "Steady_state": prep_steady, "Decays": prep_decays,
        "EADS": prep_spectra, "DADS": prep_spectra, "Kinetics_fit": prep_kinetics}


def sheet_jobs(files):
    """[(sheet, CSV path or None, prep)] in sheet order; an optional sheet
    only when its CSV is given."""
    jobs = [(sheet, files.get(key), PREP[sheet]) for key, sheet in SHEETS]
    jobs += [(sheet, files[key], PREP[sheet]) for key, sheet in OPTIONAL_SHEETS
             if files.get(key)]
    return jobs


def _same(a, b):
    """Equal, NaN positions included (Origin gives empty cells back as NaN)."""
    if a.shape != b.shape:
        return False
    na, nb = np.isnan(a), np.isnan(b)
    return bool((na == nb).all() and np.allclose(a[~na], b[~nb], rtol=1e-12, atol=0.0))


# ==========================================================================
#  graphs
# ==========================================================================
def lt_safe_path(p):
    """Whether a path can be put into a LabTalk command as it is. Origin 2018
    cannot make a graph from a template whose path holds Hangul or [ ] %."""
    return p.isascii() and not any(ch in p for ch in '%$[]<>"\';')


def prepare_templates(tdir=TEMPLATE_DIR):
    """{template name: LabTalk-safe path} of the .otpu files there are.

    A folder whose path LabTalk cannot take (Hangul, OneDrive, ...) is
    copied to a plain temporary folder first."""
    names = sorted({g[0] for g in GRAPHS.values()})
    have = [n for n in names if os.path.isfile(os.path.join(tdir, n + ".otpu"))]
    if not have:
        return {}
    if lt_safe_path(tdir):
        return {n: os.path.join(tdir, n + ".otpu") for n in have}
    dst = safe_temp_dir()
    if dst:
        try:
            for n in have:
                shutil.copyfile(os.path.join(tdir, n + ".otpu"), os.path.join(dst, n + ".otpu"))
            return {n: os.path.join(dst, n + ".otpu") for n in have}
        except OSError:
            pass
    return {}           # Origin's own templates, then


def safe_temp_dir():
    """A folder LabTalk can name (no Hangul, OneDrive, ...), made; or None."""
    for base in (tempfile.gettempdir(), os.environ.get("PUBLIC"), os.environ.get("ProgramData")):
        if not base or not os.path.isdir(base):
            continue
        dst = os.path.join(base, "tres_opju_templates")
        if not lt_safe_path(dst):
            continue
        try:
            os.makedirs(dst, exist_ok=True)
            return dst
        except OSError:
            continue
    return None


def style_project():
    """Data\\data_format.opju (the program's Data folder), when it is there."""
    path = os.path.join(user_dir(), "Data", STYLE_PROJECT_NAME)
    return path if os.path.isfile(path) else None


def graph_columns(sheet, ncols):
    """The Y columns (from 1, first and last) a line graph of ``sheet`` draws."""
    if sheet == "Steady_state":
        return (3, 3) if ncols >= 3 else (2, 2)   # the normalized spectrum
    return 2, ncols


def make_graph(org, sheet, arr, templates):
    """The graph of one sheet; returns a note for the log."""
    name, kind, builtin = GRAPHS[sheet]
    tmpl = templates.get(name)
    ogl = f'[<new template:="{tmpl}">]' if tmpl else f"[<new template:={builtin}>]"
    rng = f"[{BOOK}]{sheet}!"
    ncols = arr.shape[1]
    if kind == "contour":
        # columns 2.. are the wavelengths (X, from their Comments), rows the
        # delays (Y, from column 1)
        org.lt(f"plotvm irng:={rng}(2:{ncols}) format:=xacross rowpos:=label label:=C "
               f"colpos:=xcol type:={PLOT_TYPE[kind]} ogl:={ogl};")
        note = f"contour, {ncols - 1} columns"
    else:
        y1, y2 = graph_columns(sheet, ncols)
        org.lt(f"plotxy iy:={rng}(1,{y1}:{y2}) plot:={PLOT_TYPE[kind]} rescale:=1 ogl:={ogl};")
        note = f"{y2 - y1 + 1} curve(s)"
    if tmpl and kind == "contour":
        # a template keeps the ranges and colour levels of the data it was
        # made with: fit both to the map
        for cmd in ("layer -a;", "layer.cmap.updateScale();"):
            try:
                org.lt(cmd)
            except RuntimeError:
                pass
    if kind == "contour":
        # the colour scale's title says what the colours are (a template
        # from another project may carry its own, e.g. "Absorbance")
        try:
            org.app.LTStr["tres_text$"] = COLOR_SCALE_TITLE
            org.lt("Spectrum1.title=1; Spectrum1.title$=tres_text$;")
        except Exception:       # noqa: BLE001 - a map without a colour scale
            pass
    if not tmpl:            # a template of one's own keeps its own axes and titles
        org.lt("layer -a;")
        x, y = AXIS_TITLES.get(sheet, (None, None))
        try:
            if x:
                org.set_text("xb", x)
            if y:
                org.set_text("yl", y)
        except RuntimeError:
            pass            # a graph without one of the titles
        if kind != "contour" and y2 > y1:
            org.lt("legend -r;")
    return note + (f", template {name}.otpu" if tmpl else f", Origin's '{builtin}' template")


# ==========================================================================
def build(out_path, files, progress_cb=None):
    """Write a new project from the staged CSVs ``files`` ({key: path or
    None}) to ``out_path``. Returns (out_path, log lines)."""
    if not any(files.values()):
        raise FileNotFoundError("Nothing is staged: export at least one CSV first.")
    busy = running_origin()
    if busy:
        raise RuntimeError(f"Origin is running ({', '.join(busy)}).\n"
                           "Save your work, close every Origin window and try again.")
    templates = prepare_templates()
    jobs = sheet_jobs(files)
    with_data = [s for s, p, _ in jobs if p]
    total = len(jobs) + len(with_data) + 2

    def step(i, msg):
        if progress_cb:
            progress_cb(i, total, msg)

    log, data = [], {}
    org = Origin()
    try:
        style = style_project()
        if style:
            step(0, f"map style from {os.path.basename(style)}")
            tdir = safe_temp_dir()
            try:
                if not tdir:
                    raise RuntimeError("no folder Origin can save a template to")
                tpath, graph = org.contour_template(style, tdir, "TRES_map_style")
                templates = dict(templates, TRES_map=tpath)
                log.append(f"[OK] map style    contour graph {graph} of {os.path.basename(style)}")
            except Exception as exc:        # noqa: BLE001 - the map then uses the next look
                log.append(f"[!!] map style    {os.path.basename(style)} not used: {exc}")
        step(0, "new project")
        org.new_book([s for s, _, _ in jobs])
        for i, (sheet, path, prep) in enumerate(jobs, start=1):
            if not path:
                step(i, f"{sheet}: no CSV, empty sheet")
                log.append(f"[--] {sheet:<14} no CSV staged - empty sheet")
                continue
            step(i, f"{sheet} <- {os.path.basename(path)}")
            arr, labels, note = prep(path)
            arr[np.isinf(arr)] = np.nan
            org.put(sheet, arr)
            org.label(sheet, labels)
            if not _same(org.get(sheet, arr.shape), arr):
                raise RuntimeError(f"Check failed: sheet {sheet} does not hold the CSV's values.")
            data[sheet] = arr
            log.append(f"[OK] {sheet:<14} {note} <- {os.path.basename(path)}")
        base = len(jobs)
        for k, sheet in enumerate(with_data, start=1):
            step(base + k, f"graph {k} ({sheet})")
            note = make_graph(org, sheet, data[sheet], templates)
            log.append(f"[OK] Graph{k} {sheet:<14} {note}")
        step(total - 1, f"saving {os.path.basename(out_path)}")
        org.save(out_path)
        step(total, f"done ({org.graph_count()} graphs)")
    finally:
        org.exit()
    return out_path, log
