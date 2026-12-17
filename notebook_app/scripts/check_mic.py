"""Record 4 seconds from every microphone and report which ones actually hear you.

Run from the project folder, and keep talking while it works:
    python -m notebook_app.scripts.check_mic
The raw recordings (no processing at all) are saved in ./mic_check/.
"""

from __future__ import annotations

import math
import platform
import wave
from pathlib import Path

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtMultimedia import QAudioSource, QMediaDevices
from PySide6.QtWidgets import QApplication

from notebook_app.services.audio_service import (
    AudioController,
    _pcm_bytes_to_mono_int16,
    recorded_speech_level,
)

SECONDS = 4
WEAK_RAW_LEVEL = 250.0  # about -42 dBFS before any processing


def main() -> None:
    app = QApplication.instance() or QApplication([])
    out_dir = Path("mic_check")
    out_dir.mkdir(exist_ok=True)
    print(f"System: {platform.platform()} | PySide6 {pyside_version}")
    default = QMediaDevices.defaultAudioInput()
    devices = QMediaDevices.audioInputs()
    if not devices:
        print("No microphone found.")
        return
    controller = AudioController()
    for number, device in enumerate(devices, 1):
        mark = "  (DEFAULT - the one the app uses)" if device.id() == default.id() else ""
        print(f"\n[{number}] {device.description()}{mark}")
        try:
            fmt, tag = controller._select_clean_input_format(device)
        except ValueError as exc:
            print(f"    unsupported format: {exc}")
            continue
        source = QAudioSource(device, fmt)
        io = source.start()
        if io is None:
            print(f"    could not open: {source.error()}")
            continue
        data = bytearray()
        io.readyRead.connect(lambda: data.extend(io.readAll().data()))
        print(f"    speak now for {SECONDS} seconds ...")
        loop = QEventLoop()
        QTimer.singleShot(SECONDS * 1000, loop.quit)
        loop.exec()
        data.extend(io.readAll().data())
        source.stop()

        mono = _pcm_bytes_to_mono_int16(data, channels=fmt.channelCount(), sample_format=tag)
        path = out_dir / f"mic_{number}.wav"
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(fmt.sampleRate())
            wf.writeframes(mono.tobytes())
        peak = max(map(abs, mono), default=0)
        level = max(0.0, recorded_speech_level(path))
        db = 20 * math.log10(level / 32767.0) if level > 0 else float("-inf")
        verdict = "NO SIGNAL" if peak < 10 else "TOO WEAK" if level < WEAK_RAW_LEVEL else "OK"
        print(f"    {fmt.sampleRate()} Hz {tag} | samples={len(mono)} peak={peak} level={db:.0f} dBFS -> {verdict}")
        print(f"    saved: {path}")
    controller.cleanup()


if __name__ == "__main__":
    main()
