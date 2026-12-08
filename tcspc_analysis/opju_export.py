"""Origin (.opju) export, as in TA_Analyzer_rev5 (ta_opju_export.py).

Every CSV export that feeds an Origin sheet also stages a copy of its CSV in
a private temporary folder (OpjuStaging; the latest export of each kind
wins). "Export OPJU..." in the main window opens the "opju dataset info"
window (OpjuDatasetDialog): it lists what is staged, and Save hands the
staged files to opju_builder.build, which has Origin write a new .opju.
Cancel closes the window and keeps the staging. Opening another .phu file
clears it.
"""
import atexit
import datetime
import os
import queue
import shutil
import tempfile
import threading
import traceback

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .opju_builder import build, load_comtypes, running_origin
from .theme import BG, FIXED_FONT, INK, INK_FAINT, px
from .ui import button

# (staging key, opju sheet, the export that stages it)
SLOTS = [
    ("TRES_map", "TRES_map", "Export TRES CSV"),
    ("steady_state", "Steady_state", "Export TRES CSV"),
    ("pinned_decays", "Decays", "Export pins CSV"),
    ("EADS", "EADS", "Global analysis > Export results"),
    ("DADS", "DADS", "Global analysis > Export results"),
]
SLOT_KEYS = [s[0] for s in SLOTS]
# sheets that exist only when staged: not counted in "n / n"
OPTIONAL_SLOTS = [("kinetics_fit", "Kinetics_fit", "Kinetics > Export results")]
OPTIONAL_KEYS = [s[0] for s in OPTIONAL_SLOTS]


class OpjuStaging:
    """The latest staged CSV per key, in a private temporary folder that
    clear() empties and the end of the program removes."""

    def __init__(self):
        self._dir = None
        self.entries = {}
        atexit.register(self._remove_dir)

    def _folder(self):
        if self._dir is None or not os.path.isdir(self._dir):
            self._dir = tempfile.mkdtemp(prefix="tres_opju_")
        return self._dir

    def stage_file(self, key, src, note=""):
        """Keep a copy of the CSV ``src`` as ``<key>.csv``."""
        if key not in SLOT_KEYS and key not in OPTIONAL_KEYS:
            raise KeyError(key)
        dst = os.path.join(self._folder(), f"{key}.csv")
        shutil.copyfile(src, dst)
        self.entries[key] = {"path": dst, "source": os.path.basename(src), "note": note,
                             "time": datetime.datetime.now().strftime("%H:%M:%S")}

    def snapshot(self):
        """Copy the staged CSVs into a folder of one build's own, so new data
        or a new export during the build cannot change its input.
        Returns (folder, {key: path or None})."""
        snap = tempfile.mkdtemp(prefix="tres_opju_build_")
        files = {}
        for k in SLOT_KEYS + [k for k in OPTIONAL_KEYS if k in self.entries]:
            e = self.entries.get(k)
            if e is None:
                files[k] = None
                continue
            files[k] = os.path.join(snap, f"{k}.csv")
            shutil.copyfile(e["path"], files[k])
        return snap, files

    def clear(self):
        self.entries.clear()
        self._remove_dir()

    def _remove_dir(self):
        if self._dir and os.path.isdir(self._dir):
            shutil.rmtree(self._dir, ignore_errors=True)
        if not (self._dir and os.path.isdir(self._dir)):
            self._dir = None


def stage(app, key, path, note=""):
    """Stage an export; a staging problem never breaks the export itself."""
    try:
        app.opju_stage.stage_file(key, path, note)
    except Exception:
        traceback.print_exc()
        return False
    win = getattr(app, "_opju_win", None)
    if win is not None and win.alive:
        win.refresh()
    return True


class OpjuDatasetDialog:
    """opju dataset info: what is staged, Save (build the .opju) / Cancel."""

    def __init__(self, app):
        self.app = app
        self.alive = True
        self._thread = None
        self._q = queue.Queue()
        self.win = tk.Toplevel(app.win)
        self.win.title("opju dataset info")
        self.win.geometry(f"{px(self.win, 900)}x{px(self.win, 480)}")
        self.win.protocol("WM_DELETE_WINDOW", self.cancel)
        self._build()
        self.refresh()

    def _build(self):
        p = lambda n: px(self.win, n)
        outer = ttk.Frame(self.win, padding=p(8))
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Data staged for the Origin project (the latest export of each "
                              "item). Opening another .phu file clears it.").pack(anchor="w")
        cols = ("sheet", "status", "file", "time", "details")
        self.tbl = ttk.Treeview(outer, columns=cols, show="headings", height=7)
        for c, w, text in zip(cols, (110, 70, 260, 70, 330),
                              ("opju sheet", "Status", "Exported file", "Time", "Source / details")):
            self.tbl.heading(c, text=text, anchor="w")
            self.tbl.column(c, width=p(w), anchor="w", stretch=(c == "details"))
        self.tbl.tag_configure("saved", foreground="#1b7a33")
        self.tbl.tag_configure("empty", foreground=INK_FAINT)
        self.tbl.pack(fill="both", expand=True, pady=(p(6), p(4)))
        self.var_summary = tk.StringVar()
        ttk.Label(outer, textvariable=self.var_summary).pack(anchor="w")
        self.prog = ttk.Progressbar(outer, mode="determinate", maximum=1)
        self.log = tk.Text(outer, height=6, bg=BG, fg=INK, relief="flat",
                           font=FIXED_FONT, wrap="none", state="disabled")
        row = ttk.Frame(outer)
        row.pack(side="bottom", fill="x", pady=(p(6), 0))
        self.btn_cancel = button(row, "Cancel", self.cancel)
        self.btn_cancel.pack(side="right")
        self.btn_save = button(row, "Save", self.save, role="Opju")
        self.btn_save.pack(side="right", padx=(0, p(6)))
        self._row = row

    def lift_and_refresh(self):
        self.refresh()
        self.win.deiconify()
        self.win.lift()

    def refresh(self):
        if not self.alive:
            return
        ent = self.app.opju_stage.entries
        rows = SLOTS + [s for s in OPTIONAL_SLOTS if s[0] in ent]
        self.tbl.delete(*self.tbl.get_children())
        for key, sheet, how in rows:
            e = ent.get(key)
            if e:
                self.tbl.insert("", "end", tags=("saved",),
                                values=(sheet, "Saved", e["source"], e["time"], e["note"] or how))
            else:
                self.tbl.insert("", "end", tags=("empty",),
                                values=(sheet, "-", "", "", f"not staged - {how}"))
        n = sum(k in ent for k in SLOT_KEYS)
        self.var_summary.set(f"{n} / {len(SLOTS)} sheets staged. A sheet without data is "
                             "created empty, without a graph.")
        self.btn_save.configure(state="normal" if ent and self._thread is None else "disabled")

    # -- Save ------------------------------------------------------------
    def is_building(self):
        return self._thread is not None

    def save(self):
        self.refresh()
        stage = self.app.opju_stage
        if not stage.entries:
            messagebox.showinfo("Nothing staged",
                                "No exported data is staged yet. Export CSVs first "
                                "(the table says which export feeds each sheet).", parent=self.win)
            return
        try:
            load_comtypes()
        except RuntimeError as exc:
            messagebox.showwarning("opju export unavailable", str(exc), parent=self.win)
            return
        busy = running_origin()
        if busy:
            messagebox.showwarning("Origin is running",
                                   f"Origin is running ({', '.join(busy)}).\n"
                                   "Save your work, close every Origin window and try again.",
                                   parent=self.win)
            return
        folder = self.app._save_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = ""
        phu = self.app.model.phu["path"] if self.app.model else ""
        stem = os.path.splitext(os.path.basename(phu))[0] if phu else "TRES"
        path = filedialog.asksaveasfilename(
            title="Save Origin project", parent=self.win, defaultextension=".opju",
            initialdir=folder or None, initialfile=f"{stem}.opju",
            filetypes=[("Origin project", "*.opju"), ("All files", "*.*")])
        if not path:
            return
        if not path.lower().endswith(".opju"):
            path += ".opju"
            if os.path.exists(path) and not messagebox.askyesno(
                    "File exists", f"{os.path.basename(path)} already exists.\nReplace it?",
                    parent=self.win):
                return
        try:
            snap, files = stage.snapshot()
        except OSError as exc:
            messagebox.showwarning("opju export failed",
                                   f"Could not prepare the staged data:\n{exc}", parent=self.win)
            return
        self._start(os.path.normpath(path), snap, files)

    def _start(self, path, snap, files):
        self.prog.configure(value=0, maximum=1)
        self.prog.pack(fill="x", before=self._row, pady=(px(self.win, 4), 0))
        self.log.pack(fill="x", before=self._row, pady=(px(self.win, 4), 0))
        self._set_log("")
        self.btn_save.configure(state="disabled")
        self.btn_cancel.configure(state="disabled")
        self.win.config(cursor="watch")
        q = self._q

        def work():
            com = None
            try:
                com = load_comtypes()
                com.CoInitialize()
                out, log = build(
                    path, files, progress_cb=lambda s, t, m: q.put(("progress", s, t, m)))
                q.put(("done", out, log))
            except Exception as exc:        # noqa: BLE001 - shown to the user
                q.put(("failed", f"{exc or type(exc).__name__}\n\n{traceback.format_exc()}"))
            finally:
                if com is not None:
                    try:
                        com.CoUninitialize()
                    except Exception:
                        pass
                shutil.rmtree(snap, ignore_errors=True)

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()
        self.win.after(80, self._poll)

    def _poll(self):
        try:
            while True:
                item = self._q.get_nowait()
                if item[0] == "progress":
                    _, s, t, m = item
                    self.prog.configure(maximum=max(t, 1), value=s)
                    self._append(f"[{s}/{t}] {m}")
                elif item[0] == "done":
                    self._finish()
                    _, out, log = item
                    self._append("\n".join(log))
                    notes = "".join("\n\n" + ln[4:].strip() for ln in log if ln.startswith("[!!]"))
                    messagebox.showinfo("opju saved", f"Saved Origin project:\n{out}{notes}",
                                        parent=self.win)
                    self._close()
                    return
                else:
                    self._finish()
                    msg = item[1]
                    self._append("\n[error] " + msg)
                    first = next((ln for ln in msg.splitlines() if ln.strip()), "unknown error")
                    messagebox.showwarning("opju export failed", first, parent=self.win)
                    return
        except queue.Empty:
            pass
        if self.alive:
            self.win.after(80, self._poll)

    def _finish(self):
        self._thread.join()
        self._thread = None
        self.btn_cancel.configure(state="normal")
        self.win.config(cursor="")
        self.refresh()

    def _set_log(self, text):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", text)
        self.log.configure(state="disabled")

    def _append(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def cancel(self):
        if self._thread is not None:         # never leave Origin half-built
            return
        self._close()

    _on_close = cancel

    def _close(self):
        self.alive = False
        try:
            self.win.destroy()
        except tk.TclError:
            pass

