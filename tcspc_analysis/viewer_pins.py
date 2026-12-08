"""The TRES tab's pinned decays: the row under the figure (Pin, All of pin
removed, the λ and band-width boxes) and the curves it adds to the Decay
panel. Part of TRESViewer (viewer.py); the decays themselves are computed by
pins.py, their CSV is written by viewer_export.py.
"""
import math

import numpy as np

import tkinter as tk
from tkinter import messagebox, ttk

from .pins import band_indices, band_label, pin_name, sample_decay, solvent_decay
from .theme import PIN, px
from .ui import button, spin


class _Pins:
    """Pinned decays of the TRES tab. Part of TRESViewer (viewer.py)."""

    def _build_pin_row(self):
        p = lambda n: px(self.parent, n)   # pixels at the display scaling

        def _label(parent, text, gap=0):
            ttk.Label(parent, text=text).pack(side="left", padx=(gap, p(3)))

        # -- pinned decays: a row under the figure, on the Decay panel's
        #    side. The wavelength box takes the map's cursor when the map is
        #    clicked (pinned) and can then be typed in; the band width says
        #    over how many nm of curves the decay is averaged (pins.py).
        #    Packed to the bottom after the status bar: it sits right above it.
        row = ttk.Frame(self.parent, padding=(p(6), p(3), p(6), p(3)))
        row.pack(side="bottom", fill="x")
        ttk.Separator(self.parent, orient="horizontal").pack(side="bottom", fill="x")
        self.pins = []                        # [(centre nm, band width nm)], in pin order
        self.btn_pin = button(row, "Pin", self.pin_decay, role="Analysis")
        self.btn_pin.pack(side="left")
        self.btn_unpin = button(row, "All of pin removed", self.clear_pins)
        self.btn_unpin.pack(side="left", padx=(p(4), p(10)))
        _label(row, "λ:")
        self.var_pin_wl = tk.StringVar(value="")
        e = spin(row, self.var_pin_wl, 1, lo=0, width=7, on_change=self._pin_box_changed)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self._pin_box_changed())
        e.bind("<FocusOut>", lambda ev: self._pin_box_changed())
        _label(row, "nm", gap=p(3))
        _label(row, "Band width:", gap=p(10))
        self.var_pin_bw = tk.StringVar(value="10")
        e = spin(row, self.var_pin_bw, 1, lo=0, width=5, on_change=self._pin_box_changed)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self._pin_box_changed())
        e.bind("<FocusOut>", lambda ev: self._pin_box_changed())
        _label(row, "nm", gap=p(3))
        self.var_pin_info = tk.StringVar(value="click the map to pick λ")
        ttk.Label(row, textvariable=self.var_pin_info, style="Val.TLabel",
                  foreground=PIN).pack(side="left", padx=(p(10), 0))

    # the pinned decays take these colours in turn (the live decay has the
    # colour of its wavelength, the IRF and the solvent are grey)
    PIN_COLORS = ("#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e",
                  "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f")
    SOLVENT_COLOR = "#4a4f57"

    def _draw_pins(self, draw=True):
        """The pinned decays and the solvent's decay in the Decay panel, with
        their legend, and the band of the λ boxes on the map.

        The curves are computed from the model as it is now, so a new BIN,
        background or mask changes them as it changes the map."""
        m = self.model
        for art in getattr(self, "_pin_artists", []):
            try:
                art.remove()
            except (ValueError, NotImplementedError):
                pass
        self._pin_artists = []
        handles = [self._irf_line] if getattr(self, "_irf_line", None) is not None else []
        band = self._pin_band()

        # the solvent - always there while one is loaded - at the boxes' band
        if band is not None and m.S_raw is not None:
            y, idx = solvent_decay(m, *band)
            if y is not None and len(idx):
                (ln,) = self.ax_hist.plot(np.maximum(y, 0.7), m.times, color=self.SOLVENT_COLOR,
                                          lw=1.0, alpha=0.8,
                                          label=f"solvent {pin_name(*band)}")
                self._pin_artists.append(ln)
                handles.append(ln)
        for k, (c, w) in enumerate(self.pins):
            y, idx = sample_decay(m, c, w)
            col = self.PIN_COLORS[k % len(self.PIN_COLORS)]
            (ln,) = self.ax_hist.plot(np.maximum(y, 0.7), m.times, color=col, lw=1.1,
                                      alpha=0.9, label=pin_name(c, w))
            self._pin_artists.append(ln)
            handles.append(ln)
            # where it was taken, on the map: a marker on the top edge (edged
            # in white, so a blue one shows on the dark part of the map too)
            tick = self.ax_map.plot([c], [0.985], marker="v", ms=7, color=col, mec="w",
                                    mew=0.8, ls="none",
                                    transform=self.ax_map.get_xaxis_transform())
            self._pin_artists += tick
        if handles:
            leg = self.ax_hist.legend(handles=handles, loc="upper right", fontsize=6.5,
                                      frameon=False, handlelength=1.4, borderaxespad=0.3)
            self._pin_artists.append(leg)
        # the band the next Pin averages, shaded on the map
        if band is not None:
            idx = band_indices(m.wls, band[0], band[1], m.mask_rows)
            if len(idx):
                half = m.wl_step / 2
                span = self.ax_map.axvspan(m.wls[idx].min() - half, m.wls[idx].max() + half,
                                           color=PIN, alpha=0.13, lw=0)
                edge = self.ax_map.axvline(band[0], color=PIN, lw=0.8, ls=":", alpha=0.9)
                self._pin_artists += [span, edge]
        self.var_pin_info.set(self._pin_info())
        if draw:
            self.canvas.draw()      # on_draw() takes the new backgrounds

    def _forget_pins_and_staging(self):
        """Another file was opened: the pins, the CSVs staged for the Origin
        project and the last Global-analysis result belonged to the old one
        (the boxes keep their numbers)."""
        self.pins = []
        self.opju_stage.clear()
        self._ga_export = None
        if self._opju_win is not None and self._opju_win.alive:
            self._opju_win.refresh()

    def _shift_pins(self, delta):
        """OFFSET moved every wavelength by ``delta`` nm: the pins and the λ
        box stay on their curves."""
        self.pins = [(c + delta, w) for c, w in self.pins]
        try:
            self.var_pin_wl.set(f"{float(self.var_pin_wl.get()) + delta:g}")
        except ValueError:
            pass

    # -- pinned decays ----------------------------------------------------
    def _pin_band(self):
        """The λ and band-width boxes as numbers: (centre, width), or None."""
        try:
            c = float(self.var_pin_wl.get())
            w = float(self.var_pin_bw.get())
        except ValueError:
            return None
        if not (math.isfinite(c) and math.isfinite(w)) or w < 0:
            return None
        return c, w

    def _pin_info(self):
        """What the boxes capture now, for the label beside them."""
        m, band = self.model, self._pin_band()
        if not m:
            return "open a file first"
        if band is None:
            return "click the map, or type a wavelength"
        idx = band_indices(m.wls, band[0], band[1], m.mask_rows)
        if not len(idx):
            return "every curve is masked"
        n = len(idx)
        text = f"averages {band_label(m.wls, idx)} ({n} curve{'s' if n != 1 else ''})"
        if m.S_raw is not None:
            text += " | solvent shown"
        return text

    def _pin_box_changed(self):
        """λ or band width typed: the label, the band on the map and the
        solvent decay follow."""
        self.var_pin_info.set(self._pin_info())
        if self.model and getattr(self, "im", None) is not None:
            self._draw_pins()

    def set_pin_wavelength(self, wl):
        """The map was clicked: its wavelength goes into the λ box."""
        self.var_pin_wl.set(f"{wl:g}")
        self._pin_box_changed()

    def pin_decay(self):
        """Pin: keep the decay at the λ box, averaged over the band width, in
        the Decay panel (with its label) and for "Export pins CSV"."""
        if not self.model:
            messagebox.showinfo("No file loaded", "Load a .phu file first.", parent=self.win)
            return
        band = self._pin_band()
        if band is None:
            messagebox.showinfo(
                "No wavelength",
                "Click the map to pick a wavelength (or type one), and give a band width "
                "of 0 nm or more.", parent=self.win)
            return
        if not len(band_indices(self.model.wls, band[0], band[1], self.model.mask_rows)):
            messagebox.showinfo("Nothing to pin", "Every curve is masked.", parent=self.win)
            return
        if not any(abs(c - band[0]) < 1e-9 and abs(w - band[1]) < 1e-9 for c, w in self.pins):
            self.pins.append(band)
        self._draw_pins()

    def clear_pins(self):
        """All of pin removed: every pin goes; the solvent stays."""
        self.pins = []
        if self.model:
            self._draw_pins()
