"""The Crop window: the solvent line.

The solvent is chosen, moved and scaled in the Subtract solvent window
(dialogs/solvent.py) and switched on in the main window's Solvent group.
The Crop window only shows which one is in use and previews the crop with
it, as the main window will show it.
"""
from ..util import short_name


class _CropSolvent:
    """The solvent line of the Crop window. Part of CropDialog (crop.py)."""

    def _sync_solvent_controls(self):
        """Take the main window's solvent (it is set there, not here) and
        name it in the solvent line."""
        m = self.model
        self._solvent = m.solvent
        self._scale = float(m.solvent_scale)
        if m.solvent is None:
            self.var_solv_name.set("none - see the Solvent group of the main window")
            return
        moved = (f"  moved {m.solvent_dwl_nm:+g} nm, {m.solvent_dt_ps:+g} ps"
                 if m.solvent_moved else "")
        state = "subtracted" if m.solvent_sub else "off"
        self.var_solv_name.set(f'{short_name(m.solvent["path"])}  x{self._scale:g}{moved}  ({state})')
