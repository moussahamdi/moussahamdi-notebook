"""Spectral noise reduction for voice notes (pure Python stdlib, no NumPy).

Unlike a noise gate, which can only turn the volume down between words, this works per
frequency band, so steady hiss / fan / pump / mains noise is also reduced *while* the
person is speaking.

Method: STFT (sqrt-Hann, 50 % overlap) -> noise spectrum estimated from the quietest
frames -> decision-directed Wiener gain -> overlap-add. It assumes the noise is fairly
steady; sudden sounds (door, bird, other voices) are left untouched.
"""

from __future__ import annotations

import cmath
import math
from operator import add, mul, sub

_GAIN_FLOOR = 0.11        # about -19 dB maximum attenuation (never "dead" silence)
_OVER_SUBTRACTION = 1.4   # >1 removes a bit more than the average noise level
_DD_ALPHA = 0.95          # temporal smoothing; prevents "musical noise" warbling
_MIN_FRAMES = 12
_MAX_PROFILE_FRAMES = 600


def _frame_size(sample_rate: int) -> int:
    # ~32-46 ms frames: fine enough to separate mains/fan tones from the voice.
    if sample_rate >= 32000:
        return 2048
    if sample_rate >= 16000:
        return 1024
    return 512


def _twiddles(size: int) -> dict[int, list[complex]]:
    table: dict[int, list[complex]] = {}
    n = size
    while n > 4:
        table[n] = [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]
        n //= 2
    return table


def _fft(x: list[complex], tw: dict[int, list[complex]]) -> list[complex]:
    """Radix-2 FFT; ``len(x)`` must be a power of two >= 4."""
    n = len(x)
    if n == 4:
        a, b, c, d = x
        s0, s1, s2, s3 = a + c, a - c, b + d, (b - d) * -1j
        return [s0 + s2, s1 + s3, s0 - s2, s1 - s3]
    even = _fft(x[0::2], tw)
    odd = list(map(mul, tw[n], _fft(x[1::2], tw)))
    return list(map(add, even, odd)) + list(map(sub, even, odd))


def _noise_profile(padded: list[float], window: list[float], tw, size: int) -> list[float] | None:
    """Average noise power per frequency bin, or ``None`` if it cannot be estimated."""
    hop = size // 2
    half = size // 2 + 1
    total = (len(padded) - size) // hop + 1
    # Skip the zero-padded edge frames: they would look quieter than the real noise.
    starts = [i * hop for i in range(2, total - 2)]
    stride = max(1, len(starts) // _MAX_PROFILE_FRAMES)
    spectra: list[tuple[float, list[float]]] = []
    silent = 0
    for start in starts[::stride]:
        seg = list(map(mul, padded[start : start + size], window))
        energy = sum(map(mul, seg, seg))
        if energy < size * 0.5:  # digital silence
            # Leading zeros are just the device warming up; later ones mean the
            # microphone / OS already gates noise, and there is nothing to remove.
            silent += 1 if spectra else 0
            continue
        spec = _fft(seg, tw)
        spectra.append((energy, [z.real * z.real + z.imag * z.imag for z in spec[:half]]))
    if len(spectra) < _MIN_FRAMES // 2 or silent > 0.05 * len(spectra):
        return None

    spectra.sort(key=lambda item: item[0])
    reference = spectra[int(len(spectra) * 0.10)][0]
    quiet = [p for e, p in spectra if e <= reference * 2.0]
    from_quiet_frames = [sum(col) / len(quiet) for col in zip(*quiet)]

    # Per-bin upper bound: protects speech when the recording has no real pauses.
    q_index = int(len(spectra) * 0.15)
    bias = 1.0 / -math.log(1.0 - 0.15)
    upper = [sorted(col)[q_index] * bias for col in zip(*(p for _e, p in spectra))]
    noise = list(map(min, from_quiet_frames, upper))

    # Light smoothing across neighbouring bins.
    smoothed = noise[:]
    for k in range(1, half - 1):
        smoothed[k] = (noise[k - 1] + 2.0 * noise[k] + noise[k + 1]) / 4.0
    return smoothed


def reduce_noise(samples: list[float], sample_rate: int) -> list[float]:
    """Return a denoised copy of ``samples`` (same length).

    Very short clips are returned unchanged because there is not enough material
    to tell noise from speech.
    """
    n = len(samples)
    size = _frame_size(sample_rate)
    hop = size // 2
    half = size // 2 + 1
    if n < hop * _MIN_FRAMES:
        return list(samples)

    window = [math.sqrt(0.5 - 0.5 * math.cos(2.0 * math.pi * i / size)) for i in range(size)]
    tw = _twiddles(size)
    tail = hop + (-n % hop)
    padded = [0.0] * hop + list(samples) + [0.0] * tail
    noise = _noise_profile(padded, window, tw, size)
    if noise is None:
        return list(samples)

    inv_noise = [1.0 / (p * _OVER_SUBTRACTION + 1e-9) for p in noise]
    rumble_bins = int(70.0 * size / sample_rate) + 1
    out = [0.0] * len(padded)
    prev_clean = [1.0] * half  # previous frame's (gain^2 * posterior SNR)

    def gains(re_im: list[complex]) -> list[float]:
        g_list = [0.0] * half
        for k in range(half):
            z = re_im[k]
            post = (z.real * z.real + z.imag * z.imag) * inv_noise[k]
            prio = _DD_ALPHA * prev_clean[k] + (1.0 - _DD_ALPHA) * (post - 1.0 if post > 1.0 else 0.0)
            g = prio / (1.0 + prio)
            if g < _GAIN_FLOOR:
                g = _GAIN_FLOOR
            g_list[k] = g
            prev_clean[k] = g * g * post
        for k in range(min(rumble_bins, half)):
            g_list[k] = _GAIN_FLOOR
        # Fill narrow dips only; never lower a bin, so voice harmonics stay intact.
        inner = [max(b, (a + 2.0 * b + c) * 0.25) for a, b, c in zip(g_list, g_list[1:], g_list[2:])]
        return [g_list[0], *inner, g_list[-1]]

    total = (len(padded) - size) // hop + 1
    silent = [0.0] * size
    # Two real frames are packed into one complex FFT (halves the CPU time).
    for i in range(0, total, 2):
        s1 = i * hop
        s2 = s1 + hop
        has_second = i + 1 < total
        a = list(map(mul, padded[s1 : s1 + size], window))
        b = list(map(mul, padded[s2 : s2 + size], window)) if has_second else silent
        spec = _fft(list(map(complex, a, b)), tw)

        mirror = [spec[0]] + spec[:0:-1]
        mirror_conj = [z.conjugate() for z in mirror[:half]]
        spec_a = [(z + m) * 0.5 for z, m in zip(spec, mirror_conj)]
        spec_b = [(z - m) * -0.5j for z, m in zip(spec, mirror_conj)]

        clean_a = list(map(mul, spec_a, gains(spec_a)))
        clean_b = list(map(mul, spec_b, gains(spec_b))) if has_second else spec_b

        packed = [x + 1j * y for x, y in zip(clean_a, clean_b)]
        packed += [clean_a[k].conjugate() + 1j * clean_b[k].conjugate() for k in range(half - 2, 0, -1)]
        # Inverse FFT via conjugation.
        back = _fft([z.conjugate() for z in packed], tw)
        scale = 1.0 / size
        for j in range(size):
            z = back[j]
            w = window[j] * scale
            out[s1 + j] += z.real * w
            if has_second:
                out[s2 + j] -= z.imag * w

    return out[hop : hop + n]
