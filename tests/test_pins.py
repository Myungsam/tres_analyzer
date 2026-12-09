"""1.8: pinned decays under the map, the CSV exports that replace "Export data...", and the
Origin project they are staged for (tcspc_analysis/pins.py, opju_export.py, opju_builder.py).
Needs no measurement: the record is a synthetic .phu written here. Origin is not needed either:
the .opju build runs against a stand-in for Origin's COM object that records what it is told.

    python test_pins.py            every section
    python test_pins.py PIN-3      one section

PIN-1  the band: 10 nm at 550 nm on a 2 nm grid of even wavelengths -> 546-554 nm, at 425 nm -> 420-430 nm;
       narrower than a step -> the nearest curve; masked curves are left out
PIN-2  the decays: a pin is the mean of its curves; the solvent's is scale x the record minus its own
       background, at the band of the boxes; the table holds solvent, pins, IRF in that order
PIN-3  the window (needs Tk and a display): a map click fills the λ box, Pin adds a labelled curve, the band
       and the boxes' solvent stay after "All of pin removed", OFFSET moves pins and box, a new file drops them
PIN-4  the CSV exports: TRES map + steady state, pinned decays, EADS (from the Global-analysis result after its
       window closed), each staged for the .opju; a new file clears the staging
PIN-5  the .opju build against a stand-in Origin: sheets, values, column labels, graphs, missing values
PIN-6  the "opju dataset info" window: lists what is staged, Save builds on a worker thread and closes
"""
import os
import re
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
TMP = tempfile.mkdtemp(prefix="tcspc_pins_")

from tcspc_analysis import opju_builder, pins            # noqa: E402
from tcspc_analysis.model import TRESModel                # noqa: E402
from tcspc_analysis.phu import read_phu                   # noqa: E402

ONLY = [a for a in sys.argv[1:] if not a.startswith("-")]
fails = []
_cur = [""]


def check(name, ok, detail=""):
    name = f"{_cur[0]}: {name}"
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if not ok and str(detail) else ""))
    if not ok:
        fails.append(name)


def section(item):
    go = not ONLY or item in ONLY
    _cur[0] = item
    return go


RES = 16.0
NBINS = 1500
WLS = np.arange(400.0, 700.1, 2.0)          # even nm, as the spectrograph's grid after the offset
PEAK = 4000.0


def write_phu(path, counts, wls):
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
    rng = np.random.default_rng(3)
    t = (np.arange(NBINS) + 0.5) * RES
    pulse = np.exp(-0.5 * ((t - PEAK) / 80.0) ** 2)
    pulse /= pulse.sum()
    decay = np.convolve(pulse, np.exp(-np.arange(NBINS) * RES / 2000.0))[:NBINS]
    em = 3e5 * np.exp(-0.5 * ((WLS - 550.0) / 40.0) ** 2)[:, None] * decay[None, :]
    irf = rng.poisson(2e5 * pulse + 2)
    sample = rng.poisson(em + 2)
    solvent = rng.poisson(5e4 * np.exp(-0.5 * ((WLS - 480.0) / 6.0) ** 2)[:, None] * pulse[None, :] + 2)
    wls = np.concatenate(([405.0], WLS))
    p1 = write_phu(os.path.join(TMP, "sample.phu"), np.vstack([irf, sample]), wls)
    p2 = write_phu(os.path.join(TMP, "solvent.phu"), np.vstack([irf, solvent]), wls)
    p3 = write_phu(os.path.join(TMP, "other.phu"), np.vstack([irf, sample]), wls)
    return p1, p2, p3


SAMPLE, SOLVENT, OTHER = records()


# --------------------------------------------------------------------------
if section("PIN-1"):
    idx = pins.band_indices(WLS, 550.0, 10.0)
    check("550 nm, 10 nm wide -> 546-554", pins.band_label(WLS, idx) == "546-554 nm" and len(idx) == 5,
          pins.band_label(WLS, idx))
    idx = pins.band_indices(WLS, 425.0, 10.0)
    check("425 nm, 10 nm wide -> 420-430", pins.band_label(WLS, idx) == "420-430 nm" and len(idx) == 6,
          pins.band_label(WLS, idx))
    idx = pins.band_indices(WLS, 551.3, 0.5)
    check("narrower than a step -> the nearest curve", pins.band_label(WLS, idx) == "552 nm")
    check("width 0 on a curve -> that curve", pins.band_label(WLS, pins.band_indices(WLS, 550.0, 0.0)) == "550 nm")
    mask = (WLS >= 548) & (WLS <= 550)
    idx = pins.band_indices(WLS, 550.0, 10.0, mask)
    check("masked curves are left out", list(WLS[idx]) == [546.0, 552.0, 554.0], WLS[idx])
    check("all masked -> nothing", len(pins.band_indices(WLS, 550.0, 10.0, np.ones(WLS.size, bool))) == 0)
    check("outside the sweep -> the end curve", pins.band_label(WLS, pins.band_indices(WLS, 900.0, 10.0)) == "700 nm")

if section("PIN-2"):
    m = TRESModel(read_phu(SAMPLE))
    y, idx = pins.sample_decay(m, 550.0, 10.0)
    check("a pin is the mean of its curves", np.allclose(y, m.E[idx].mean(axis=0)))
    solv = read_phu(SOLVENT)
    m.solvent, m.solvent_scale = solv, 0.5
    m.rebuild()
    ys, idx = pins.solvent_decay(m, 480.0, 6.0)
    S = 0.5 * m.S_raw
    i0, i1 = m.bg_slice()
    want = (S - S[:, i0:i1].mean(axis=1)[:, None])[idx].mean(axis=0)
    check("the solvent: scale x record, its own background off", np.allclose(ys, want))
    check("its peak is the scatter line", ys.max() > 100 * max(abs(np.median(ys)), 1.0))
    times, cols = pins.decay_table(m, [(550.0, 10.0), (600.0, 4.0)], 480.0, 6.0)
    check("table: solvent, pins, IRF", [c["kind"] for c in cols] == ["solvent", "pin", "pin", "irf"],
          [c["kind"] for c in cols])
    check("table names", cols[1]["name"] == "550 nm (BW 10)" and cols[0]["name"].startswith("solvent 480 nm"))
    check("table times are the display times", np.array_equal(times, m.times))
    _, cols = pins.decay_table(TRESModel(read_phu(SAMPLE)), [(550.0, 10.0)], 480.0, 6.0)
    check("no solvent loaded -> no solvent column", [c["kind"] for c in cols] == ["pin", "irf"])


# --------------------------------------------------------------------------
class FakeColumn:
    def __init__(self):
        self.Comments = self.LongName = self.Units = ""


class FakeOrigin:
    """Origin.Application as far as opju_builder uses it."""
    instances = []

    def __init__(self):
        self.scripts, self.sheets, self.cols, self.saved = [], {}, {}, None
        self.LTStr = {}
        self.IsModified = True
        self.exited = False
        FakeOrigin.instances.append(self)

    class _Pages:
        def __init__(self, outer):
            self.outer = outer

        @property
        def Count(self):
            return sum(s.startswith(("plotxy", "plotvm")) for s in self.outer.scripts)

    @property
    def GraphPages(self):
        return FakeOrigin._Pages(self)

    def NewProject(self):
        self.scripts.append("<new project>")

    style_pages = ("Graph1", "Graph2")  # the graphs the style project has

    def Load(self, path):
        self.scripts.append(f"<load {path}>")
        return os.path.isfile(path)

    def Execute(self, script):
        self.scripts.append(script)
        if script.startswith("template_saveas"):
            if re.search(r"pg:=\[([^\]]+)\]", script).group(1) not in self.style_pages:
                return False
            name = re.search(r'template:="([^"]+)"', script).group(1)
            folder = re.search(r'filepath:="([^"]+)"', script).group(1)
            with open(os.path.join(folder, name + ".otpu"), "wb") as fh:
                fh.write(b"fake otpu")
        return True

    def PutWorksheet(self, name, arr, r, c):
        self.sheets[name] = np.array(arr, float)
        return True

    def GetWorksheet(self, name, *a):
        return self.sheets[name].copy()

    def FindWorksheet(self, name):
        cols = self.cols.setdefault(name, {})

        class WS:
            @staticmethod
            def Columns(i):
                return cols.setdefault(i, FakeColumn())
        return WS

    def Save(self, path):
        self.saved = path
        with open(path, "wb") as fh:
            fh.write(b"fake opju")
        return True

    def Exit(self):
        self.exited = True


def fake_origin_init(self):
    self.app = FakeOrigin()


STYLE = {"path": None}
opju_builder.style_project = lambda: STYLE["path"]


opju_builder.Origin.__init__ = fake_origin_init
opju_builder.running_origin = lambda: []


class FakeComtypes:
    @staticmethod
    def CoInitialize():
        pass

    @staticmethod
    def CoUninitialize():
        pass


opju_builder.load_comtypes = lambda: FakeComtypes

root = None
if any(section(s) for s in ("PIN-3", "PIN-4", "PIN-5", "PIN-6", "PIN-7")):
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception as exc:                # noqa: BLE001 - no Tk / no display here
        print(f"SKIP PIN-3..6: no Tk display ({exc})")

if root is not None:
    from tcspc_analysis import theme, viewer_export, opju_export
    opju_export.load_comtypes = opju_builder.load_comtypes      # the stand-ins of above
    opju_export.running_origin = opju_builder.running_origin
    from tcspc_analysis.viewer import TRESViewer
    from tcspc_analysis.dialogs import crop_solvent  # noqa: F401 - loads the module
    boxes, cb_errors = [], []
    import tkinter.messagebox as mb
    import tkinter.filedialog as fd
    for kind in ("showerror", "showwarning", "showinfo"):
        setattr(mb, kind, lambda t="", msg="", _k=kind, **kw: boxes.append((_k, t, str(msg))))
    mb.askyesno = lambda *a, **k: True
    save_as = {"path": None, "dirs": []}
    fd.asksaveasfilename = lambda **kw: (save_as["dirs"].append(kw.get("initialdir")), save_as["path"])[1]
    root.report_callback_exception = lambda *a: cb_errors.append("".join(traceback.format_exception(*a)))
    theme.apply_theme(root)
    EXPORTS = os.path.join(TMP, "exports")
    viewer_export._Export._default_data_dir = lambda self: EXPORTS
    os.makedirs(EXPORTS, exist_ok=True)

    def pump(sec=0.0):
        end = time.time() + sec
        root.update()
        while time.time() < end:
            root.update(); time.sleep(0.01)

    def wait(cond, limit=60.0):
        end = time.time() + limit
        while not cond() and time.time() < end:
            pump(0.05)
        return cond()

    class Ev:
        def __init__(self, ax, x, y):
            self.inaxes, self.xdata, self.ydata = ax, x, y
            self.x, self.y = ax.transData.transform((x, y))
            self.button = 1

    top = tk.Toplevel(root); top.geometry("1440x920+0+0")
    tab = ttk.Frame(top); tab.pack(fill="both", expand=True)
    app = TRESViewer(tab, SAMPLE)
    pump(0.4)

    def labels():
        leg = app.ax_hist.get_legend()
        return [t.get_text() for t in leg.get_texts()] if leg else []

    if section("PIN-3"):
        check("the row is there", app.btn_pin.winfo_ismapped() and app.btn_unpin.winfo_ismapped())
        check("band width defaults to 10", app.var_pin_bw.get() == "10")
        # a click on the map: press + release at 551 nm
        ev = Ev(app.ax_map, 551.0, 2000.0)
        app.on_press(ev); app.on_release(ev); pump(0.1)
        check("the click fills the λ box", app.var_pin_wl.get() == "550" or app.var_pin_wl.get() == "552",
              app.var_pin_wl.get())
        app.var_pin_wl.set("550"); app._pin_box_changed(); pump(0.1)
        check("the label says which curves", "546-554 nm (5 curves)" in app.var_pin_info.get(),
              app.var_pin_info.get())
        app.pin_decay(); pump(0.1)
        check("Pin adds a labelled curve", "550 nm (BW 10)" in labels(), labels())
        app.var_pin_wl.set("425"); app._pin_box_changed()
        app.pin_decay(); app.pin_decay(); pump(0.1)
        check("a second pin; the same one twice is kept once", app.pins == [(550.0, 10.0), (425.0, 10.0)], app.pins)
        check("both in the legend, with the IRF", labels() == ["IRF", "550 nm (BW 10)", "425 nm (BW 10)"], labels())
        app.var_bin.set("64 ps"); app.apply_params(); pump(0.2)
        check("a new BIN keeps the pins (drawn anew)", len(app.pins) == 2 and "425 nm (BW 10)" in labels())
        # the solvent: loaded as the Crop window does, then always shown
        app.model.solvent = read_phu(SOLVENT); app.model.solvent_scale = 1.0
        app.model.rebuild(); app.redraw(full=True); pump(0.1)
        check("the solvent is shown at the boxes' band", any(t.startswith("solvent 425 nm") for t in labels()), labels())
        app.clear_pins(); pump(0.1)
        check("All of pin removed: pins go, solvent stays",
              app.pins == [] and labels() == ["IRF", "solvent 425 nm (BW 10)"], labels())
        app.pin_decay()
        off0 = app.model.wl_offset
        app.var_offset.set(f"{off0 - 10:g}"); app.apply_offset(); pump(0.1)
        check("OFFSET moves the pin and the box", app.pins == [(415.0, 10.0)] and app.var_pin_wl.get() == "415",
              (app.pins, app.var_pin_wl.get()))
        app.var_offset.set(f"{off0:g}"); app.apply_offset(); pump(0.1)
        app.var_pin_wl.set("abc"); app._pin_box_changed()
        n = len(boxes); app.pin_decay()
        check("Pin with no wavelength says so", len(boxes) == n + 1 and boxes[-1][1] == "No wavelength")
        del boxes[n:]
        app.var_pin_wl.set("425"); app._pin_box_changed()

    if section("PIN-4"):
        here = os.path.dirname(os.path.abspath(SAMPLE))
        check("save dialogs open in the opened file's folder", app._save_dir() == here, app._save_dir())
        check("no Export EADS CSV in the main window", not hasattr(app, "btn_export_eads")
              and not hasattr(app, "export_eads_csv"))
        app.pins = [(550.0, 10.0), (425.0, 10.0)]
        app._draw_pins()
        save_as["path"] = os.path.join(EXPORTS, "run.csv")
        app.export_tres_csv(); pump(0.05)
        check("the CSV dialog starts there", save_as["dirs"][-1] == here, save_as["dirs"][-1:])
        tres = os.path.join(EXPORTS, "run_TRESmap.csv")
        check("TRES: map + steady state written", os.path.exists(tres)
              and os.path.exists(os.path.join(EXPORTS, "run_steadystate.csv")))
        check("TRES: staged", set(app.opju_stage.entries) >= {"TRES_map", "steady_state"})
        app.export_pins_csv(); pump(0.05)
        pin_csv = os.path.join(EXPORTS, "run_pinned_decays.csv")
        hdr, arr = opju_builder.read_csv(pin_csv)
        want = ["time_ps"] + ([f"solvent 425 nm (BW 10)"] if app.model.S_raw is not None else []) + \
            ["550 nm (BW 10)", "425 nm (BW 10)", f"IRF {app.model.irf_wl:g} nm"]
        check("pins: columns", hdr == want, hdr)
        y, _ = pins.sample_decay(app.model, 550.0, 10.0)
        check("pins: values", np.allclose(arr[:, hdr.index("550 nm (BW 10)")], y, rtol=1e-7))
        check("pins: staged", "pinned_decays" in app.opju_stage.entries)
        # EADS: Global analysis > Export results writes the CSV and stages it
        n = len(boxes)
        app.open_global_analysis(); pump(0.5)
        g = app._global_win
        g.run_fit()
        check("global fit finishes", wait(lambda: not g._running) and g._last is not None, g.var_status.get())
        g.export_results(); pump(0.05)
        check("Export results: EADS + DADS written and staged",
              os.path.exists(os.path.join(EXPORTS, "run_EADS.csv"))
              and {"EADS", "DADS"} <= set(app.opju_stage.entries), boxes[n:])
        g._on_close(); pump(0.1)
        check("staged EADS stay after the window closed", {"EADS", "DADS"} <= set(app.opju_stage.entries))
        del boxes[n:]
        hdr, arr = opju_builder.read_csv(os.path.join(EXPORTS, "run_EADS.csv"))
        check("EADS columns", hdr[0] == "wavelength_nm" and all(h.startswith("EADS_") for h in hdr[1:]), hdr)

    if section("PIN-5"):
        # the graphs take the style of data_format.opju's Graph1 / Graph2
        STYLE["path"] = os.path.join(TMP, "data_format.opju")
        with open(STYLE["path"], "wb") as fh:
            fh.write(b"fake")
        snap, files = app.opju_stage.snapshot()
        _, log = opju_builder.build(os.path.join(TMP, "styled.opju"), files)
        org = FakeOrigin.instances[-1]
        sv = [s for s in org.scripts if s.startswith("template_saveas")]
        check("style: Graph1 and Graph2 saved as templates",
              len(sv) == 2 and "pg:=[Graph1]" in sv[0] and "pg:=[Graph2]" in sv[1], sv)
        load_i = org.scripts.index(f"<load {STYLE['path']}>")
        check("style: opened before the new project", load_i < org.scripts.index("<new project>"))
        vm = [s for s in org.scripts if s.startswith("plotvm")]
        check("style: the map is drawn from Graph1's style", len(vm) == 1 and "TRES_map_style.otpu" in vm[0], vm)
        i = org.scripts.index(vm[0])
        check("style: the map's ranges and colour levels fitted to the data",
              org.scripts[i + 1:i + 3] == ["layer -a;", "layer.cmap.updateScale();"], org.scripts[i + 1:i + 3])
        check("style: our axis titles on the map", 'xb.text$ = tres_text$;' in org.scripts[i:i + 6])
        check("style: the colour scale says Counts",
              "Spectrum1.title=1; Spectrum1.title$=tres_text$;" in org.scripts)
        xy = [s for s in org.scripts if s.startswith("plotxy")]
        dec = [s for s in xy if "Decays!" in s]
        check("style: decays drawn from Graph2's style",
              len(dec) == 1 and "TRES_decay_eads_style.otpu" in dec[0], dec)
        eads = [s for s in xy if "EADS!" in s]
        check("style: the EADS go into layer 2 of that graph (no graph of their own)",
              len(eads) == 1 and "ogl:=[%(tres_g$)]2!" in eads[0], eads)
        dads = [s for s in xy if "DADS!" in s]
        check("style: the DADS get a graph of their own", len(dads) == 1 and "<new template:=line>" in dads[0], dads)
        check("style: 4 graphs (map, decays+EADS, steady state, DADS)", len(vm) + len(xy) - 1 == 4, len(xy))
        check("style: logged", any("graph style" in ln and "decay_eads" in ln and "map" in ln for ln in log), log[:2])
        FakeOrigin.style_pages = ("Graph1",)
        _, log = opju_builder.build(os.path.join(TMP, "halfstyle.opju"), files)
        org = FakeOrigin.instances[-1]
        xy = [s for s in org.scripts if s.startswith("plotxy")]
        check("style: no Graph2 -> built anyway, said so, EADS on their own",
              os.path.exists(os.path.join(TMP, "halfstyle.opju")) and any("[!!] graph style  Graph2" in ln for ln in log)
              and sum("EADS!" in s and "<new template:=line>" in s for s in xy) == 1, log[:3])
        FakeOrigin.style_pages = ("Graph1", "Graph2")
        STYLE["path"] = None
        stage = app.opju_stage
        snap, files = stage.snapshot()
        out = os.path.join(TMP, "built.opju")
        steps = []
        path, log = opju_builder.build(out, files, progress_cb=lambda s, t, msg: steps.append((s, t)))
        org = FakeOrigin.instances[-1]
        check("saved and Origin left", org.saved == out and org.exited and os.path.exists(out))
        check("progress reaches the end", steps and steps[-1][0] == steps[-1][1], steps[-3:])
        names = [k.split("]")[1] for k in org.sheets]
        check("sheets with data", set(names) == {"TRES_map", "Steady_state", "Decays", "EADS", "DADS"}, names)
        made = [s for s in org.scripts if s.startswith("newsheet") or s.startswith("win -a")]
        check("every slot gets a sheet (5)", len(made) == 5, made)
        _, arr = opju_builder.read_csv(files["TRES_map"])
        check("map values as in the CSV", np.allclose(org.sheets["[Book1]TRES_map"], arr, equal_nan=True))
        cols = org.cols["[Book1]TRES_map"]
        check("map: wavelengths in the Comments", cols[0].LongName == "Time" and cols[1].Comments == f"{app.model.wls[0]:g}", cols[1].Comments)
        dc = org.cols["[Book1]Decays"]
        check("decays: long names are the legends", dc[1].LongName.endswith("(BW 10)") or dc[1].LongName.startswith("solvent"))
        graphs = [s for s in org.scripts if s.startswith(("plotxy", "plotvm"))]
        check("one graph per sheet with data", len(graphs) == 5, graphs)
        check("map graph: contour, X across", any("plotvm" in s and "format:=xacross" in s and "template:=contour" in s
                                                  for s in graphs))
        check("steady state: the normalized column", any("Steady_state!(1,3:3)" in s for s in graphs))
        # a masked band becomes Origin's missing value
        app.model.masks = [(500.0, 510.0)]; app.model.rebuild()
        save_as["path"] = os.path.join(EXPORTS, "masked.csv")
        app.export_tres_csv()
        snap2, files2 = stage.snapshot()
        opju_builder.build(os.path.join(TMP, "masked.opju"), files2)
        org = FakeOrigin.instances[-1]
        check("NaN columns become 0/0", any("rr[ii]=0/0" in s for s in org.scripts))
        app.model.masks = []; app.model.rebuild(); app.redraw(full=True)
        try:
            opju_builder.build(os.path.join(TMP, "none.opju"), {k: None for k in files})
            check("nothing staged is refused", False)
        except FileNotFoundError:
            check("nothing staged is refused", True)

    if section("PIN-7"):
        from matplotlib.contour import ContourSet
        from matplotlib.image import AxesImage
        from tcspc_analysis import map_style
        check("map: a heatmap by default", isinstance(app.im, AxesImage) and app.var_style.get() == "Heatmap")
        check("map: colormaps as in TA_Analyzer (jet, hot, cool added)",
              {"turbo", "jet", "hot", "cool", "gray"} <= set(map_style.CMAPS))
        check("Z boxes show the colour range", float(app.var_zmin.get()) == app._color_scale()[0].vmin
              and float(app.var_zmax.get()) > 0, (app.var_zmin.get(), app.var_zmax.get()))
        app._on_z_box(); pump(0.05)
        check("Z boxes left as shown keep the contrast automatic", app.clim is None)
        app.var_zmin.set("5"); app.var_zmax.set("50"); app._on_z_box(); pump(0.05)
        check("typed Z min / max set the colour range", app.clim == (5.0, 50.0)
              and app.im.norm.vmin == 5.0 and app.im.norm.vmax == 50.0)
        app.var_style.set("Filled contour"); app.var_levels.set("12"); app._on_style(); pump(0.1)
        check("Filled contour: a contour with the levels asked", isinstance(app.im, ContourSet)
              and len(app.im.levels) == 13 and app.im.levels[0] == 5.0, getattr(app.im, "levels", None))
        app.var_cmap.set("jet"); app._on_colormap(); pump(0.05)
        check("contour: colormap change redraws it", isinstance(app.im, ContourSet) and app.im.cmap.name.startswith("jet"))
        app.var_log.set(False); app._on_log_color(); app.reset_contrast(); pump(0.05)
        check("contour, linear, auto contrast", isinstance(app.im, ContourSet) and app.clim is None
              and np.isclose(app.im.levels[0], 0.0), app.im.levels[:2])
        app.update_cursor(); pump(0.05)
        png = os.path.join(EXPORTS, "contour.png")
        save_as["path"] = png
        app.save_map_image(); pump(0.05)
        check("Save map image takes the style", os.path.exists(png) and os.path.getsize(png) > 1000)
        app.var_style.set("Heatmap"); app.var_log.set(True); app.var_cmap.set("turbo"); app._on_style(); pump(0.1)
        check("back to the heatmap", isinstance(app.im, AxesImage))

    if section("PIN-5"):
        # an Origin left running after Exit() is ended - only the build's own
        import types
        real_os, real_run = opju_builder.os, opju_builder.subprocess.run
        alive = {111: "ORIGIN~1.EXE", 222: "Origin95_64.exe"}
        killed = []

        def fake_run(cmd, **kw):
            if cmd[0] == "tasklist":
                out = "".join(f'"{n}","{p}","Console","1","100 K"\n' for p, n in alive.items())
                out += '"Origin.exe","333","Console","1","1 K"\n'          # the EA launcher
                return types.SimpleNamespace(stdout=out)
            killed.append(int(cmd[-1])); alive.pop(int(cmd[-1]), None)
            return types.SimpleNamespace(stdout="")
        try:
            opju_builder.os = types.SimpleNamespace(**{k: getattr(real_os, k) for k in dir(real_os)
                                                       if not k.startswith("__")})
            opju_builder.os.name = "nt"
            opju_builder.subprocess.run = fake_run
            check("origin_pids: OriginLab only", opju_builder.origin_pids() == {111: "ORIGIN~1.EXE", 222: "Origin95_64.exe"})
            o = opju_builder.Origin.__new__(opju_builder.Origin)
            o.app, o._pids = FakeOrigin(), {111}
            o.exit()
            check("exit: the build's own Origin left running is ended, the other kept",
                  killed == [111] and 222 in alive and o.app is None, killed)
        finally:
            opju_builder.os, opju_builder.subprocess.run = real_os, real_run

    if section("PIN-6"):
        app.open_opju_window(); pump(0.2)
        w = app._opju_win
        rows = [w.tbl.item(i, "values") for i in w.tbl.get_children()]
        check("the table lists every slot", [r[0] for r in rows][:5] ==
              ["TRES_map", "Steady_state", "Decays", "EADS", "DADS"], rows)
        check("staged rows say Saved", rows[0][1] == "Saved", rows[0])
        save_as["path"] = os.path.join(TMP, "dialog.opju")
        n = len(boxes)
        w.save()
        check("the build ends and the window closes", wait(lambda: not w.alive, 30))
        check("it said where", boxes[n:] and boxes[n][1] == "opju saved", boxes[n:])
        del boxes[n:]
        check("the project exists", os.path.exists(os.path.join(TMP, "dialog.opju")))
        app.load(OTHER); pump(0.2)
        check("a new file clears the staging and the pins",
              not app.opju_stage.entries and app.pins == [])

    top.destroy()
    root.destroy()
    left = [b for b in boxes if b[1] not in ("Export complete", "Map image saved")]
    check("no unexpected message box", not left, left)
    check("no Tk callback exception", not cb_errors, cb_errors[0][-1500:] if cb_errors else "")

print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
