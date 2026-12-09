"""Write a new Origin project (.opju) from the staged CSV files.

The same process as TA_Analyzer_rev5 (add_function/ta_opju_builder.py): the
project is made from nothing - no template project is read - by the Origin
that is installed on this PC, driven over COM (``Origin.Application``,
through ``comtypes``), so Origin itself writes the file and its own version
opens it. Every staged CSV becomes a worksheet of the workbook "Book1"; a
slot with no CSV becomes an empty sheet. Each sheet with data then gets its
graph.

Graph look: the graphs follow the style of ``Data\\data_format.opju``
(style_project) when it is there - the data are laid out as always, only
the look is taken. Origin opens that project first and saves two of its
graphs as graph templates (STYLE_GRAPHS): Graph1, the contour map, styles
the TRES map; Graph2 - decay on top, EADS below - styles one graph with the
pinned decays in its first layer and the EADS in its second. Fonts,
colours, palette, layer layout and log / linear scales come from those;
axis ranges, colour levels and titles are set for this data. The DADS get
a graph of their own. Otherwise - and for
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
# graphs of the style project saved as templates: (role, page, template name)
STYLE_GRAPHS = (("map", "Graph1", "TRES_map_style"),
                ("decay_eads", "Graph2", "TRES_decay_eads_style"))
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


def origin_pids():
    """{pid: image name} of the OriginLab processes running now ({} off Windows
    or when they cannot be listed)."""
    if os.name != "nt":
        return {}
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True,
                             text=True, errors="replace", check=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.CalledProcessError):
        return {}
    pids = {}
    for ln in out.splitlines():
        f = [x.strip('"') for x in ln.split('","')]
        if len(f) > 1 and ORIGINLAB_EXE.match(f[0]) and f[1].isdigit():
            pids[int(f[1])] = f[0]
    return pids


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
        before = set(origin_pids())
        try:
            self.app = comtypes.client.CreateObject("Origin.Application")
            # the Origin this build started - ended in exit() if Exit() leaves it
            self._pids = set(origin_pids()) - before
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
        self.app = None             # let COM release it, so the process can end
        self._end_own_process()

    def _end_own_process(self, wait_s=8.0):
        """Exit() can leave the hidden Origin (ORIGIN~1.EXE -Embedding) running,
        and a running Origin blocks the next export: wait for it, then end it.
        Only the process this build started is touched."""
        pids = set(getattr(self, "_pids", ()))
        if not pids or os.name != "nt":
            return
        import gc
        import time
        gc.collect()
        end = time.time() + wait_s
        while time.time() < end and pids & set(origin_pids()):
            time.sleep(0.25)
        for pid in pids & set(origin_pids()):
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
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

    def style_templates(self, project, out_dir):
        """Open ``project`` and save its STYLE_GRAPHS as templates in
        ``out_dir`` (a LabTalk-safe folder); -> ({role: path}, [problems]).
        The project is closed again by the next NewProject, unsaved."""
        if not self.app.Load(os.path.abspath(project)):
            raise RuntimeError(f"Origin could not open {project}")
        got, missing = {}, []
        for role, page, name in STYLE_GRAPHS:
            path = os.path.join(out_dir, name + ".otpu")
            try:
                if os.path.isfile(path):
                    os.remove(path)             # a template of an earlier build
                self.lt(f'template_saveas pg:=[{page}] template:="{name}" filepath:="{out_dir}" '
                        'emf:=0 bmp:=0;')
            except (OSError, RuntimeError):
                pass
            if os.path.isfile(path):
                got[role] = path
            else:
                missing.append(page)
        try:
            self.app.IsModified = False         # NewProject then closes it unasked
        except Exception:
            pass
        return got, missing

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


def _titles(org, sheet):
    """Our axis titles on the active layer (a style template's are another data's)."""
    x, y = AXIS_TITLES.get(sheet, (None, None))
    try:
        if x:
            org.set_text("xb", x)
        if y:
            org.set_text("yl", y)
    except RuntimeError:
        pass            # a graph without one of the titles


def _try(org, *cmds):
    for cmd in cmds:
        try:
            org.lt(cmd)
        except RuntimeError:
            pass


def make_graph(org, sheet, arr, templates, styles=None):
    """The graph of one sheet; returns a note for the log. ``styles``
    ({role: path}) are the style project's templates."""
    name, kind, builtin = GRAPHS[sheet]
    style = (styles or {}).get("map") if kind == "contour" else None
    tmpl = style or templates.get(name)
    ogl = f'[<new template:="{tmpl}">]' if tmpl else f"[<new template:={builtin}>]"
    rng = f"[{BOOK}]{sheet}!"
    ncols = arr.shape[1]
    y1 = y2 = 0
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
    if style:
        # the style keeps its look; ranges, colour levels and titles are this data's
        _try(org, "layer -a;", "layer.cmap.updateScale();")
        _titles(org, sheet)
    elif not tmpl:          # a template of one's own keeps its own axes and titles
        org.lt("layer -a;")
        _titles(org, sheet)
        if kind != "contour" and y2 > y1:
            org.lt("legend -r;")
    if kind == "contour":
        # the colour scale's title says what the colours are
        try:
            org.app.LTStr["tres_text$"] = COLOR_SCALE_TITLE
            org.lt("Spectrum1.title=1; Spectrum1.title$=tres_text$;")
        except Exception:       # noqa: BLE001 - a map without a colour scale
            pass
    how = ("style of data_format.opju" if style else
           f"template {name}.otpu" if tmpl else f"Origin's '{builtin}' template")
    return f"{note}, {how}"


def make_decay_eads_graph(org, decays, eads, tmpl):
    """One graph in the style of data_format.opju's Graph2: the pinned decays
    in layer 1, the EADS (when staged) in layer 2; -> note."""
    y1, y2 = graph_columns("Decays", decays.shape[1])
    org.lt(f'plotxy iy:=[{BOOK}]Decays!(1,{y1}:{y2}) plot:={PLOT_TYPE["line"]} '
           f'ogl:=[<new template:="{tmpl}">];')
    org.lt("tres_g$=%H; page.active=1;")
    _try(org, "layer -a;")
    _titles(org, "Decays")
    _try(org, "legend -r;")
    note = f"decays {y2 - y1 + 1} curve(s)"
    if eads is not None:
        e1, e2 = graph_columns("EADS", eads.shape[1])
        org.lt(f'plotxy iy:=[{BOOK}]EADS!(1,{e1}:{e2}) plot:={PLOT_TYPE["line"]} '
               'ogl:=[%(tres_g$)]2!;')
        org.lt("win -a %(tres_g$); page.active=2;")
        _try(org, "layer -a;")
        _titles(org, "EADS")
        _try(org, "legend -r;")
        note += f" + EADS {e2 - e1 + 1} curve(s) in layer 2"
    return note + ", style of data_format.opju"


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
        styles = {}
        style = style_project()
        if style:
            step(0, f"graph style from {os.path.basename(style)}")
            tdir = safe_temp_dir()
            try:
                if not tdir:
                    raise RuntimeError("no folder Origin can save a template to")
                styles, missing = org.style_templates(style, tdir)
                if styles:
                    log.append(f"[OK] graph style  {', '.join(sorted(styles))} from {os.path.basename(style)}")
                if missing:
                    log.append(f"[!!] graph style  {', '.join(missing)} of {os.path.basename(style)} "
                               "could not be saved as a template - Origin's own look used")
            except Exception as exc:        # noqa: BLE001 - the graphs then use the next look
                log.append(f"[!!] graph style  {os.path.basename(style)} not used: {exc}")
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
        combined = "decay_eads" in styles and "Decays" in data
        graphs = [s for s in with_data if not (combined and s == "EADS")]
        for k, sheet in enumerate(graphs, start=1):
            step(base + k, f"graph {k} ({sheet})")
            if combined and sheet == "Decays":
                note = make_decay_eads_graph(org, data["Decays"], data.get("EADS"), styles["decay_eads"])
                sheet = "Decays+EADS"
            else:
                note = make_graph(org, sheet, data[sheet], templates, styles)
            log.append(f"[OK] Graph{k} {sheet:<14} {note}")
        step(total - 1, f"saving {os.path.basename(out_path)}")
        org.save(out_path)
        step(total, f"done ({org.graph_count()} graphs)")
    finally:
        org.exit()
    return out_path, log
