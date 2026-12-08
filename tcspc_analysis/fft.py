"""Fourier transform of the TRES map along its time axis.

Pure numpy, no GUI: the viewer draws what these return. E is the model's
map, one row per wavelength and one column per time bin (``TRESModel.E``),
with whole rows of NaN where a wavelength is masked.

Frequencies are returned in GHz (times are in ps, and 1 / ps = 1000 GHz).
"""
import numpy as np

WINDOWS = ("Hann", "Hamming", "Blackman", "None")
QUANTITIES = ("Amplitude", "Power", "Phase")

PS_TO_GHZ = 1000.0       # 1 / (1 ps) = 1 THz = 1000 GHz


def _window(name, n):
    if name == "Hann":
        return np.hanning(n)
    if name == "Hamming":
        return np.hamming(n)
    if name == "Blackman":
        return np.blackman(n)
    return np.ones(n)


def _quantity(F, quantity, norm):
    if quantity == "Phase":
        return np.angle(F)
    A = np.abs(F) * norm
    return A * A if quantity == "Power" else A


def time_fft(E, dt_ps, times=None, t_range=None, window="Hann",
             remove_mean=True, pad=2, quantity="Amplitude"):
    """FFT of every row of ``E`` over the time bins inside ``t_range``.

    E        (n_w, n_t) counts; NaN rows (masked wavelengths) stay NaN.
    dt_ps    bin width in ps.
    times    bin centres in ps (needed with t_range).
    t_range  (lo, hi) in ps, or None for every bin.
    window   one of WINDOWS, applied after the mean is removed.
    remove_mean  subtract each row's mean first, so the zero-frequency bin
             does not dwarf everything else.
    pad      zero-padding factor: the transform length is the next power of
             two at or above pad * n. It interpolates the spectrum; it does
             not add resolution. None: no padding, the length is n.
    quantity one of QUANTITIES. Amplitude is scaled by 2 / sum(window), so a
             sine of amplitude a that fits the range shows as a peak of ~a.

    Returns (freqs_ghz, F): freqs_ghz (n_f,), F (n_w, n_f), non-negative
    frequencies only. Fewer than 4 bins in range returns empty arrays.
    """
    E = np.asarray(E, dtype=np.float64)
    if t_range is not None and times is not None:
        lo, hi = sorted(t_range)
        sel = (times >= lo) & (times <= hi)
        E = E[:, sel]
    n = E.shape[1]
    if n < 4:
        return np.zeros(0), np.zeros((E.shape[0], 0))
    rows_nan = ~np.isfinite(E).all(axis=1)
    X = np.where(np.isfinite(E), E, 0.0)
    if remove_mean:
        X = X - X.mean(axis=1, keepdims=True)
    w = _window(window, n)
    X = X * w
    n_fft = (n if pad is None else
             int(2 ** np.ceil(np.log2(max(n, int(round(max(pad, 1) * n)))))))
    F = np.fft.rfft(X, n=n_fft, axis=1)
    freqs = np.fft.rfftfreq(n_fft, d=dt_ps) * PS_TO_GHZ
    if quantity != "Phase":
        # one-sided: every bin holds its negative-frequency twin, except zero
        # (and Nyquist), so those count once - zero frequency is then the mean
        F[:, 0] *= 0.5
        if n_fft % 2 == 0:
            F[:, -1] *= 0.5
    out = _quantity(F, quantity, 2.0 / w.sum())
    out[rows_nan, :] = np.nan
    return freqs, out


def stft_at(E, dt_ps, times, t_center, width_ps, **kw):
    """The FFT of the time window ``t_center +- width_ps / 2`` only: what
    the map holds at frequency f around one delay (a short-time FFT)."""
    half = width_ps / 2.0
    return time_fft(E, dt_ps, times=times,
                    t_range=(t_center - half, t_center + half), **kw)


def raw_amplitude(E, dt_ps):
    """The FFT view's transform: every bin of every row as it is - no mean
    taken off, no window, no padding - as amplitude. -> (freqs_ghz, A)."""
    return time_fft(E, dt_ps, window="None", remove_mean=False, pad=None,
                    quantity="Amplitude")


def frequency_index(freqs, f_ghz):
    """Index of the frequency bin nearest ``f_ghz``."""
    if not len(freqs):
        return None
    return int(np.clip(np.argmin(np.abs(freqs - f_ghz)), 0, len(freqs) - 1))
