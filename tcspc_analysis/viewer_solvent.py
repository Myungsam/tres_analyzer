"""The Solvent group of the TRES tab and "Save solvent".

The group has two parts, one over the other:

  Subtract solvent   [Load file...] [x] Subtract solvent
                     record: [toluene_ex405nm (DB)      v]
                     x1  toluene_ex405nm.phu ...
  Remove scatter     [x] Remove scatter

The records offered are the ones in data_base\\solvent (and those saved this
session) that fit the file on show (solvent_db.candidates): with one or more
the checkbox can be ticked - it starts off - and the first is the one used.
"Load file..." takes a solvent record from anywhere instead; it is put in
the list as "(file)" and the checkbox is switched off, so the subtraction is
only switched on once the solvent was looked at (Subtract solvent window).

"Save solvent" (Display group) keeps the record on show for the session and
copies it, with its FFTs, into data_base\\solvent (solvent_db.save_solvent).

Part of TRESViewer, like _MapFigure.
"""
import os

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .solvent_db import SESSION, candidates, ensure_fft, save_solvent, solvent_dir
from .model import solvent_mismatch
from .phu import read_phu
from .solvent_fft import solvent_model
from .solvent_grid import regrid_solvent
from .theme import PIN
from .ui import button, group
from .util import short_name


class _SolventPanel:
    NO_SOLVENT = "no solvent record fits - Load file..."
    _solv_choices = ()       # solvent_db.Entry offered for the file on show
    _solvent_path = None     # the path of the file on show

    # -- the group ------------------------------------------------------------
    def _build_solvent_panel(self, g, line, p):
        top = group(g, "Subtract solvent", padding=(p(4), 0, p(4), p(2)))
        top.pack(fill="x", anchor="w")
        a = line(top)
        self.btn_solv_load = button(a, "Load file...", self.load_solvent_file)
        self.btn_solv_load.pack(side="left", padx=(0, p(6)))
        self.var_solv = tk.BooleanVar(value=False)
        self.chk_solv = ttk.Checkbutton(a, text="Subtract solvent",
                                        variable=self.var_solv,
                                        command=self._on_solvent_check, state="disabled")
        self.chk_solv.pack(side="left")
        b = line(top)
        self.var_solv_pick = tk.StringVar(value="")
        self.cb_solv = ttk.Combobox(b, textvariable=self.var_solv_pick, values=[],
                                    width=26, state="disabled")
        self.cb_solv.pack(side="left")
        self.cb_solv.bind("<<ComboboxSelected>>", lambda e: self._on_solvent_pick())
        self.var_solvinfo = tk.StringVar(value=self.NO_SOLVENT)
        ttk.Label(top, textvariable=self.var_solvinfo, style="Val.TLabel",
                  foreground=PIN, wraplength=p(200), justify="left").pack(anchor="w")

        bot = group(g, "Remove scatter", padding=(p(4), 0, p(4), p(2)))
        bot.pack(fill="x", anchor="w", pady=(p(3), 0))
        self.var_scat = tk.BooleanVar(value=False)
        self.chk_scat = ttk.Checkbutton(bot, text="Remove scatter", variable=self.var_scat,
                                        command=self.apply_params, state="disabled")
        self.chk_scat.pack(anchor="w", pady=(0, p(2)))

    # -- what it offers ---------------------------------------------------------
    def _refresh_solvent_choices(self):
        """The data_base records that fit the file on show, into the list.
        A solvent loaded from a file stays in it while it is in use."""
        m = self.model
        self._solv_choices = []
        if m is not None:
            try:
                self._solv_choices = candidates(m.phu, self._solvent_path or "",
                                                first_is_irf=m.first_is_irf)
            except OSError:
                self._solv_choices = []
        self._sync_solvent_ui()

    def _solvent_labels(self):
        labels = [e.label for e in self._solv_choices]
        m = self.model
        if m is not None and m.solvent is not None and m.solvent_origin == "file":
            labels.append(self._file_label(m.solvent))
        return labels

    @staticmethod
    def _entry_is(entry, phu):
        """True when ``phu`` is the record of ``entry`` (without reading it)."""
        held = entry._phu or (SESSION.get(entry.name) or entry)._phu
        if held is not None and held is phu:
            return True
        if not entry.phu_path or not phu.get("path"):
            return False
        norm = lambda q: os.path.normcase(os.path.abspath(q))
        return norm(entry.phu_path) == norm(phu["path"])

    @staticmethod
    def _file_label(phu):
        return f'{os.path.splitext(os.path.basename(phu["path"]))[0]}  (file)'

    def _current_label(self):
        """The list's entry of the solvent the model holds (or would take)."""
        m = self.model
        if m is None:
            return ""
        if m.solvent is not None:
            if m.solvent_origin == "file":
                return self._file_label(m.solvent)
            for e in self._solv_choices:
                if self._entry_is(e, m.solvent):
                    return e.label
            return self._file_label(m.solvent)
        return self._solv_choices[0].label if self._solv_choices else ""

    def _sync_solvent_ui(self):
        """Mirror the model's solvent state into the checkbox, the list and
        its label (and its scatter removal into that checkbox)."""
        m = self.model
        if m and m.scatter:
            self.chk_scat.configure(state="normal")
            self.var_scat.set(m.scatter_sub)
        else:
            self.var_scat.set(False)
            self.chk_scat.configure(state="disabled")
        labels = self._solvent_labels() if m else []
        self.cb_solv.configure(values=labels, state="readonly" if labels else "disabled")
        self.var_solv_pick.set(self._current_label())
        if not m or (m.solvent is None and not self._solv_choices):
            self.var_solv.set(False)
            self.chk_solv.configure(state="disabled")
            self.var_solvinfo.set(self.NO_SOLVENT)
            return
        self.chk_solv.configure(state="normal")
        if m.solvent is None:
            self.var_solv.set(False)
            n = len(self._solv_choices)
            self.var_solvinfo.set(f"{n} record{'s' if n > 1 else ''} in data_base fit{'s' if n == 1 else ''}")
            return
        self.var_solv.set(m.solvent_sub)
        info = f'x{m.solvent_scale:g}'
        if m.solvent_moved:
            info += f'  {m.solvent_dwl_nm:+g} nm  {m.solvent_dt_ps:+g} ps'
        info += f'  {short_name(m.solvent["path"])}'
        if m.solvent.get("regridded"):
            info += "  (resampled)"
        if m.solvent_active:
            info += f"  ({m.neg_frac:.0%} of bins below 0)"
        self.var_solvinfo.set(info)

    # -- choosing a solvent -------------------------------------------------------
    def _use_solvent(self, phu, origin, sub=None):
        """``phu`` as the model's solvent (scale 1, not moved); the
        subtraction left as ``sub`` (None: as it was)."""
        m = self.model
        was = m.solvent_sub if sub is None else sub
        m.set_solvent(phu, origin)
        m.solvent_sub = bool(was) and phu is not None
        self._rebuild_for_solvent()

    def _rebuild_for_solvent(self):
        m = self.model
        m.rebuild()
        self.clim = None
        self.redraw(full=True)
        self._tell_dialogs()

    def _entry_phu(self, entry):
        """The record of ``entry``, checked against the file on show; None
        (with a message) when it cannot be used."""
        try:
            phu = entry.load()
        except Exception as exc:        # noqa: BLE001 - shown
            messagebox.showerror("Could not read the solvent record", str(exc), parent=self.win)
            return None
        on_grid, _ = self._on_sample_grid(phu)
        return on_grid

    def _on_sample_grid(self, phu):
        """``phu`` on the grid of the file on show (solvent_grid: another time
        resolution, bin count or wavelength sweep is resampled). -> (record,
        notes on what was converted); (None, None) with a message when it
        cannot be done."""
        m = self.model
        try:
            return regrid_solvent(phu, m.phu, first_is_irf=m.first_is_irf)
        except ValueError as exc:
            messagebox.showerror("Solvent does not match the sample",
                                 f"The solvent cannot be put on the sample's grid:\n\n- {exc}",
                                 parent=self.win)
            return None, None

    def _take_first_choice(self):
        """No solvent yet: take the first record offered. -> taken?"""
        if not self.model or not self._solv_choices:
            return False
        e = self._solv_choices[0]
        phu = self._entry_phu(e)
        if phu is None:
            return False
        self.model.set_solvent(phu, e.origin)
        self._fft_for(e)
        self._rebuild_for_solvent()
        return True

    def _fft_for(self, entry):
        """A data_base record without its .npz (put in by hand): write it now,
        made with the settings of the file on show."""
        try:
            if (entry.origin == "db" and entry.phu_path and not entry.regrid
                    and not os.path.exists(entry.fft_path)):
                ensure_fft(entry, solvent_model(self.model, entry.load()))
        except Exception:               # noqa: BLE001 - the .npz is a record, not needed here
            pass

    def _on_solvent_check(self):
        m = self.model
        if not m:
            return
        if m.solvent is None and self.var_solv.get():
            if not self._take_first_choice():
                self.var_solv.set(False)
                return
            self.var_solv.set(True)
        self.apply_params()

    def _on_solvent_pick(self):
        m = self.model
        if not m:
            return
        label = self.var_solv_pick.get()
        if label == self._current_label() and m.solvent is not None:
            return
        for e in self._solv_choices:
            if e.label == label:
                phu = self._entry_phu(e)
                if phu is not None:
                    self._fft_for(e)
                    self._use_solvent(phu, e.origin)
                    return
        self._sync_solvent_ui()

    def load_solvent_file(self):
        """Load file...: a solvent record from anywhere. It is used instead
        of the data_base record, with the subtraction switched off."""
        if not self.model:
            messagebox.showinfo("No file loaded", "Load a .phu file first.", parent=self.win)
            return
        path = filedialog.askopenfilename(
            parent=self.win, title="Open the solvent measurement",
            filetypes=[("PicoQuant histogram", "*.phu"), ("All files", "*.*")])
        if not path:
            return
        try:
            phu = read_phu(path)
        except Exception as exc:        # noqa: BLE001 - shown
            messagebox.showerror("Could not read file", str(exc), parent=self.win)
            return
        _, notes = solvent_mismatch(self.model.phu, phu)
        phu, changed = self._on_sample_grid(phu)
        if phu is None:
            return
        if changed:
            messagebox.showinfo(
                "Solvent resampled to the sample's grid",
                "The solvent was measured on another grid, so it was converted "
                "to the sample's before the bin by bin subtraction:\n\n"
                + "\n".join(f"- {n}" for n in changed)
                + "\n\nCounts per time span are kept; a curve between two solvent "
                  "curves is their straight-line mixture.", parent=self.win)
        notes = [n for n in notes if n.startswith("acquisition")]
        if notes:
            messagebox.showwarning(
                "Solvent measured differently",
                "\n".join(f"- {n}" for n in notes)
                + "\n\nIt is loaded with the scale at 1 - adjust the scale in the "
                  "Subtract solvent window to make up for the difference.", parent=self.win)
        self._use_solvent(phu, "file", sub=False)

    # -- Save solvent ---------------------------------------------------------------
    def save_solvent(self):
        """Keep the file on show as a solvent record: in memory for this
        session and, copied with its FFTs, in data_base\\solvent."""
        m = self.model
        if not m:
            messagebox.showinfo("No file loaded", "Open the solvent record first.", parent=self.win)
            return
        src = self._solvent_path or m.phu.get("path", "")
        folder = solvent_dir()
        stem = os.path.splitext(os.path.basename(src))[0] or "solvent"
        name = simpledialog.askstring(
            "Save solvent",
            "Keep the file on show as a solvent record - in memory, and with its\n"
            "time- and wavelength-axis FFTs in\n"
            f"{folder}\n\nName (solvent_exNNNnm):",
            initialvalue=stem, parent=self.win)
        if name is None:
            return
        name = name.strip()
        target = os.path.join(folder, name + ".phu")
        same = (src and os.path.exists(target) and os.path.exists(src)
                and os.path.samefile(src, target))
        if os.path.exists(target) and not same:
            if not messagebox.askyesno(
                    "Save solvent", f"{name}.phu is already in the database.\n\nReplace it?",
                    parent=self.win):
                return
        try:
            entry, error = save_solvent(m, src, name, folder)
        except ValueError as exc:
            messagebox.showerror("Save solvent", str(exc), parent=self.win)
            return
        self._refresh_solvent_choices()
        if error:
            messagebox.showwarning(
                "Save solvent",
                f"{name} is kept in memory for this session, but it could not be "
                f"written to {folder}:\n{error}", parent=self.win)
        else:
            messagebox.showinfo(
                "Save solvent",
                f"Saved {name}.phu and {name}.npz (time- and wavelength-axis FFT) in\n"
                f"{folder}\nand kept in memory.", parent=self.win)
