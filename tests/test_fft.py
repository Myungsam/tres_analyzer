"""The FFT view's transform (tcspc_analysis/fft.py), on made-up curves: no
Tk window, no measurement file."""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
from tcspc_analysis.fft import frequency_index, raw_amplitude, stft_at, time_fft  # noqa: E402

fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


dt = 4.0                                    # ps
t = np.arange(1000) * dt
f0 = 5.0                                    # GHz = 5e-3 / ps
E = np.vstack([3.0 * np.sin(2 * np.pi * f0 * 1e-3 * t) + 10.0,
               100.0 * np.exp(-t / 500.0),
               np.full_like(t, np.nan)])

# raw: no mean off, no window, no padding
f, A = raw_amplitude(E, dt)
check("FFT-1 length n//2+1, no padding", len(f) == 501 and A.shape == (3, 501))
check("FFT-2 Nyquist = 1/(2 dt) in GHz", abs(f[-1] - 125.0) < 1e-9)
check("FFT-3 frequency step = 1/(n dt)", abs(f[1] - 0.25) < 1e-9)
check("FFT-4 sine peak at its frequency", abs(f[1 + np.argmax(A[0, 1:])] - f0) < 0.25)
check("FFT-5 sine amplitude read as amplitude", abs(A[0, 20] - 3.0) < 0.05, A[0, 20])
check("FFT-6 zero frequency is the mean", abs(A[0, 0] - 10.0) < 0.05, A[0, 0])
check("FFT-7 a masked (NaN) curve stays NaN", np.isnan(A[2]).all())
check("FFT-8 a decay falls off with frequency", A[1, 1] > A[1, 50] > A[1, 400])

# the options of time_fft
f2, A2 = time_fft(E, dt, remove_mean=True, window="Hann", pad=2)
check("FFT-9 pad 2 -> next power of two", len(f2) == 1024 + 1)
check("FFT-10 mean removed: no zero-frequency spike", A2[0, 0] < 0.5, A2[0, 0])
f3, A3 = stft_at(E, dt, t, 2000.0, 800.0, pad=None)
check("FFT-11 short-time window keeps its bins", len(f3) == 101 and abs(f3[np.argmax(A3[0, 1:]) + 1] - f0) < 1.3)
f4, A4 = time_fft(E[:, :3], dt)
check("FFT-12 too few bins -> empty", len(f4) == 0 and A4.shape == (3, 0))
check("FFT-13 nearest frequency bin", frequency_index(f, 5.1) == 20 and frequency_index(np.zeros(0), 1) is None)

print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAIL'}")
sys.exit(1 if fails else 0)
