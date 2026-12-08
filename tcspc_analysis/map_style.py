"""How the TRES map is drawn: the colormaps and styles the Display group
offers (after TA_Analyzer_rev5: a heat map or a filled contour with a number
of levels, a colormap, and Z min / Z max), shared by the window and the
saved map image."""
import numpy as np

CMAPS = ["turbo", "viridis", "inferno", "magma", "plasma", "cividis",
         "jet", "hot", "cool", "gray"]
STYLES = ["Heatmap", "Filled contour"]
DEFAULT_LEVELS = 20


def contour_levels(lo, hi, n, log):
    """n bands between lo and hi (n + 1 edges), even in log10 when ``log``."""
    n = max(2, int(n))
    if log:
        return np.geomspace(lo, hi, n + 1)
    return np.linspace(lo, hi, n + 1)


def draw_map(ax, Z, extent, cmap, norm, log, style="Heatmap", levels=DEFAULT_LEVELS):
    """Draw ``Z`` [time, wavelength] on ``ax`` over ``extent`` (x0, x1, y0,
    y1: the outer edges); -> the artist the colorbar follows.

    Heatmap: one cell per point. Filled contour: ``levels`` bands from the
    colour scale's vmin to vmax; values outside fill the end bands, and
    NaN (masked bands, gaps) stays empty."""
    lo = norm.vmin
    if style == "Filled contour":
        x0, x1, y0, y1 = extent
        ny, nx = Z.shape
        x = x0 + (np.arange(nx) + 0.5) * (x1 - x0) / max(nx, 1)
        y = y0 + (np.arange(ny) + 0.5) * (y1 - y0) / max(ny, 1)
        Zc = np.asarray(np.ma.filled(np.ma.asarray(Z, dtype=float), np.nan), dtype=float)
        if log:     # zero and below would leave holes in a log contour
            Zc = np.where(np.isfinite(Zc), np.maximum(Zc, lo), np.nan)
        return ax.contourf(x, y, np.ma.masked_invalid(Zc),
                           levels=contour_levels(lo, norm.vmax, levels, log),
                           cmap=cmap, norm=norm, extend="both")
    return ax.imshow(np.ma.masked_less(Z, lo) if log else Z,
                     aspect="auto", origin="lower", cmap=cmap, norm=norm,
                     extent=list(extent), interpolation="nearest")
