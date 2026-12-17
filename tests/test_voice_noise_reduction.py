"""Voice-note noise reduction: noise must drop without damaging the voice."""

from __future__ import annotations

import array
import math
import random
import wave

import pytest

from notebook_app.services.audio_service import clean_recorded_wav, recorded_speech_level
from notebook_app.services.noise_reduction import reduce_noise


def _rms(seg) -> float:
    return math.sqrt(sum(v * v for v in seg) / float(max(1, len(seg))))


def _bursts(sr: int, seconds: float = 3.0) -> list[float]:
    """Speech-like signal: harmonic bursts (0.3 s on, 0.3 s off)."""
    out = []
    for i in range(int(sr * seconds)):
        t = i / sr
        on = int(t / 0.3) % 2 == 1
        out.append(sum(3000.0 / h * math.sin(2 * math.pi * 180 * h * t) for h in (1, 2, 3, 5)) if on else 0.0)
    return out


def test_noise_is_reduced_during_speech_and_pauses() -> None:
    for sr in (16000, 44100, 48000):
        clean = _bursts(sr)
        rng = random.Random(7)
        noisy = [v + rng.gauss(0.0, 400.0) for v in clean]
        out = reduce_noise(noisy, sr)
        assert len(out) == len(noisy)

        pause = slice(int(sr * 0.65), int(sr * 0.85))
        speech = slice(int(sr * 0.95), int(sr * 1.15))
        assert _rms(out[pause]) < 0.3 * _rms(noisy[pause])

        def error(sig):
            return _rms([a - b for a, b in zip(sig[speech], clean[speech])])

        assert error(out) < 0.6 * error(noisy)  # hiss under the voice is reduced too


def test_clean_speech_is_preserved() -> None:
    sr = 48000
    clean = _bursts(sr)
    out = reduce_noise(clean, sr)
    assert _rms([a - b for a, b in zip(out, clean)]) < 0.08 * _rms(clean)


def test_short_silent_and_odd_length_inputs() -> None:
    assert reduce_noise([1.0, -1.0] * 50, 48000) == [1.0, -1.0] * 50
    assert reduce_noise([0.0] * 48000, 48000) == [0.0] * 48000
    assert len(reduce_noise([100.0] * 12345, 8000)) == 12345


@pytest.mark.parametrize("voice, noise", [(0.06, 8.0), (0.2, 60.0), (1.0, 100.0), (2.5, 30.0)])
def test_recording_is_audible_whatever_the_mic_level(tmp_path, voice, noise) -> None:
    sr = 48000
    rng = random.Random(3)
    samples = [v * voice + rng.gauss(0.0, noise) for v in _bursts(sr)]
    samples[100] = 20000.0  # a mouse click must not keep the voice quiet
    path = tmp_path / "v.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(array.array("h", (max(-32767, min(32767, int(v))) for v in samples)).tobytes())
    assert clean_recorded_wav(path)
    assert recorded_speech_level(path) > 1500  # about -27 dBFS or louder
