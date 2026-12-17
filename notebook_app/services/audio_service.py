"""Voice recording, playback, auto-pause-on-typing, and sequential Radio audio controller."""

from __future__ import annotations

import array
import math
import os
import struct
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any

from PySide6.QtCore import QElapsedTimer, QEvent, QLoggingCategory, QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

from notebook_app.services.noise_reduction import reduce_noise

try:
    from PySide6.QtMultimedia import (
        QAudioFormat,
        QAudioInput,
        QAudioOutput,
        QAudioSource,
        QMediaCaptureSession,
        QMediaDevices,
        QMediaFormat,
        QMediaPlayer,
        QMediaRecorder,
    )
    _HAS_MULTIMEDIA = True
except Exception:  # pragma: no cover
    _HAS_MULTIMEDIA = False


_DEFAULT_QT_MULTIMEDIA_LOG_RULES = (
    "qt.multimedia.ffmpeg.info=false",
    "qt.multimedia.ffmpeg.debug=false",
    "qt.multimedia.ffmpeg.*.info=false",
    "qt.multimedia.ffmpeg.*.debug=false",
)
_LOGGING_CONFIGURED = False


def configure_qt_multimedia_logging(*, force: bool = False) -> None:
    """Silence Qt FFmpeg informational banner and stream dumps while keeping warnings/errors.

    Any rules already set by the user in ``QT_LOGGING_RULES`` are appended last so explicit
    user overrides continue to take precedence.
    """
    global _LOGGING_CONFIGURED
    if _LOGGING_CONFIGURED and not force:
        return
    rules = list(_DEFAULT_QT_MULTIMEDIA_LOG_RULES)
    existing = os.environ.get("QT_LOGGING_RULES", "").strip()
    if existing:
        rules.extend(part.strip() for part in existing.replace(";", "\n").splitlines() if part.strip())
    QLoggingCategory.setFilterRules("\n".join(rules))
    _LOGGING_CONFIGURED = True


def format_duration_ms(ms: int) -> str:
    total_sec = max(0, int(round((ms or 0) / 1000.0)))
    mins, secs = divmod(total_sec, 60)
    hrs, mins = divmod(mins, 60)
    if hrs:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def probe_wav_duration_ms(file_path: str | Path) -> int:
    """Fast local duration reader for WAV files without needing an audio backend."""
    p = Path(file_path)
    if p.suffix.lower() != ".wav" or not p.is_file():
        return 0
    try:
        with wave.open(str(p), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 1
            return int(round((frames / float(rate)) * 1000.0))
    except Exception:
        return 0


def _pcm_bytes_to_mono_int16(
    raw_bytes: bytes | bytearray,
    *,
    channels: int = 1,
    sample_format: str = "int16",
) -> array.array:
    """Convert raw PCM bytes (Int16 / Int32 / Float32, mono or multi-channel) to mono 16-bit PCM."""
    ch = max(1, int(channels or 1))
    if sample_format == "float32":
        usable = len(raw_bytes) - (len(raw_bytes) % (4 * ch))
        if usable <= 0:
            return array.array("h")
        floats = array.array("f")
        floats.frombytes(raw_bytes[:usable])
        if ch == 1:
            return array.array("h", (max(-32767, min(32767, int(round(v * 32767.0)))) for v in floats))
        out = array.array("h")
        for i in range(0, len(floats), ch):
            avg = sum(floats[i : i + ch]) / float(ch)
            out.append(max(-32767, min(32767, int(round(avg * 32767.0)))))
        return out
    if sample_format == "int32":
        usable = len(raw_bytes) - (len(raw_bytes) % (4 * ch))
        if usable <= 0:
            return array.array("h")
        ints = array.array("i")
        ints.frombytes(raw_bytes[:usable])
        if ch == 1:
            return array.array("h", (max(-32767, min(32767, v >> 16)) for v in ints))
        out = array.array("h")
        for i in range(0, len(ints), ch):
            avg = sum(ints[i : i + ch]) / float(ch)
            out.append(max(-32767, min(32767, int(round(avg / 65536.0)))))
        return out
    # Default: signed 16-bit little-endian PCM
    usable = len(raw_bytes) - (len(raw_bytes) % (2 * ch))
    if usable <= 0:
        return array.array("h")
    s16 = array.array("h")
    s16.frombytes(raw_bytes[:usable])
    if ch == 1:
        return s16
    out = array.array("h")
    for i in range(0, len(s16), ch):
        out.append(max(-32767, min(32767, int(round(sum(s16[i : i + ch]) / float(ch))))))
    return out


def clean_recorded_wav(file_path: str | Path) -> bool:
    """Apply lightweight voice cleanup to a recorded 16-bit PCM WAV file in-place.

    Pipeline (pure Python stdlib):
    1. Downmix to mono if multi-channel + remove DC offset (eliminates hum/clicks).
    2. 85 Hz 1st-order high-pass filter (removes 50/60 Hz mains hum & laptop fan rumble).
    3. Spectral noise reduction (see :mod:`notebook_app.services.noise_reduction`).
    4. Loudness normalization (up to +27 dB for weak microphones), soft limiting & 5 ms fades.
    """
    p = Path(file_path)
    if p.suffix.lower() != ".wav" or not p.is_file():
        return False
    try:
        with wave.open(str(p), "rb") as wf:
            nch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            nframes = wf.getnframes()
            if sw != 2 or sr <= 0 or nframes < 64:
                return False
            raw = wf.readframes(nframes)
    except Exception:
        return False

    mono = _pcm_bytes_to_mono_int16(raw, channels=nch, sample_format="int16")
    n = len(mono)
    if n < 64:
        return False

    # 1. DC offset removal + 2. 85 Hz 1st-order high-pass filter
    mean = sum(mono) / float(n)
    rc = 1.0 / (2.0 * math.pi * 85.0)
    dt = 1.0 / float(sr)
    alpha = rc / (rc + dt)
    hp: list[float] = [0.0] * n
    prev_x = 0.0
    prev_y = 0.0
    peak_raw = 0.0
    for i, s in enumerate(mono):
        x = s - mean
        y = alpha * (prev_y + x - prev_x)
        prev_x = x
        prev_y = y
        hp[i] = y
        ay = abs(y)
        if ay > peak_raw:
            peak_raw = ay

    if peak_raw < 1.0:
        return False

    # 3. Spectral noise reduction (works during speech too, not only in the pauses)
    hp = reduce_noise(hp, sr)

    # 4. Loudness: make the voice audible even when the microphone level is weak
    frame_len = max(64, int(sr * 0.02))
    frames = [hp[i : i + frame_len] for i in range(0, n - frame_len + 1, frame_len)] or [hp]
    rms = sorted(math.sqrt(sum(v * v for v in f) / float(len(f))) for f in frames)
    residual = rms[int(len(rms) * 0.10)]   # noise left in the pauses
    speech = rms[int(len(rms) * 0.95)]     # loud speech
    # 95th percentile of frame peaks, so one mouse click cannot keep the voice quiet
    peak_ref = sorted(max(map(abs, f)) for f in frames)[int(len(frames) * 0.95)]
    target_speech = 7000.0  # ~ -13 dBFS
    target_peak = 27850.0   # ~ -1.4 dBFS
    max_gain = 24.0         # +27.6 dB
    norm_gain = 1.0
    if speech > 8.0 and (speech > residual * 3.0 or residual < 30.0):
        wanted = max(1.0, min(max_gain, target_speech / speech))
        low_noise = 330.0 / residual if residual > 0.0 else max_gain  # keep leftover noise low...
        audible = min(wanted, max(1.0, 3500.0 / speech))              # ...but the voice comes first
        norm_gain = min(wanted, max(low_noise, audible))
    if peak_ref > 0.0:
        norm_gain = min(norm_gain, target_peak / peak_ref)

    # 5. Soft limiting + 5 ms fade-in / fade-out to prevent start/stop clicks
    fade_len = min(n // 4, max(16, int(sr * 0.005)))
    cleaned = array.array("h", [0]) * n
    limit_knee = 29490.0
    limit_headroom = 32767.0 - limit_knee
    for i, val in enumerate(hp):
        v = val * norm_gain
        if i < fade_len:
            v *= i / float(fade_len)
        elif i >= n - fade_len:
            v *= (n - 1 - i) / float(fade_len)
        av = abs(v)
        if av > limit_knee:
            excess = (av - limit_knee) / limit_headroom
            shaped = limit_knee + limit_headroom * math.tanh(excess)
            v = shaped if v >= 0.0 else -shaped
        cleaned[i] = max(-32767, min(32767, int(round(v))))

    tmp_path = p.with_name(f".{p.stem}.clean.tmp.wav")
    try:
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(cleaned.tobytes())
        for attempt in range(40):
            if not p.is_file():  # deleted while we were processing
                tmp_path.unlink(missing_ok=True)
                return False
            try:
                os.replace(tmp_path, p)
                return True
            except PermissionError:  # Windows: file is open in the player
                if attempt == 39:
                    raise
                time.sleep(0.5)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# A finished recording quieter than this has no usable voice (dead, muted or wrong microphone).
LOW_MIC_LEVEL = 600.0  # ~ -35 dBFS


def recorded_speech_level(file_path: str | Path) -> float:
    """RMS of the louder 20 ms frames of a 16-bit WAV (-1 if it cannot be read)."""
    try:
        with wave.open(str(file_path), "rb") as wf:
            if wf.getsampwidth() != 2:
                return -1.0
            sr, nch = wf.getframerate(), wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
    except Exception:
        return -1.0
    mono = _pcm_bytes_to_mono_int16(raw, channels=nch)
    frame_len = max(64, int(sr * 0.02))
    levels = []
    for i in range(0, len(mono) - frame_len + 1, frame_len):
        f = mono[i : i + frame_len]
        mean = sum(f) / float(frame_len)  # ignore any DC offset
        levels.append(math.sqrt(max(0.0, sum(v * v for v in f) / float(frame_len) - mean * mean)))
    if not levels:
        return -1.0
    levels.sort()
    return levels[int(len(levels) * 0.95)]


class AudioController(QObject):
    """Manages voice recording, playback, auto-pause-on-typing, and newest-to-oldest Radio queue."""

    playback_changed = Signal(bool, object)      # (is_playing, current_item_dict | None)
    position_changed = Signal(int, int)          # (position_ms, duration_ms)
    queue_changed = Signal(list, int)            # (queue_items, current_index)
    playback_error = Signal(str, object)         # (error_message, item_dict | None)
    volume_changed = Signal(float, bool)         # (volume_0_to_1, is_muted)
    duration_discovered = Signal(int, int)       # (audio_id, duration_ms)
    recording_state_changed = Signal(bool, int)  # (is_recording, elapsed_ms)
    recording_finished = Signal(str, int)        # (file_path, duration_ms)
    recording_error = Signal(str)
    auto_paused = Signal()

    def __init__(self, parent: QObject | None = None, *, pause_on_typing: bool = True, volume: float = 0.9):
        super().__init__(parent)
        self._pause_on_typing: bool = bool(pause_on_typing)
        self._is_playing: bool = False
        self._is_paused: bool = False
        self._finished_queue: bool = False
        self._is_recording: bool = False
        self._radio_mode: bool = False
        self._queue: list[dict[str, Any]] = []
        self._queue_index: int = -1
        self._current_item: dict[str, Any] | None = None
        self._position_ms: int = 0
        self._duration_ms: int = 0
        self._volume: float = max(0.0, min(1.0, float(volume)))
        self._muted: bool = False
        self._radio_error_streak: int = 0
        self._handled_invalid_current: bool = False

        self._record_target: Path | None = None
        self._pending_record_target: Path | None = None
        self._pending_record_elapsed: int = 0
        self._discard_pending_recording: bool = False
        self._switching_track: bool = False
        self._record_clock = QElapsedTimer()
        self._record_timer = QTimer(self)
        self._record_timer.setInterval(200)
        self._record_timer.timeout.connect(self._on_record_tick)

        self._next_timer = QTimer(self)
        self._next_timer.setSingleShot(True)
        self._next_timer.setInterval(120)
        self._next_timer.timeout.connect(self._on_next_timer)

        # Multimedia backend objects are created lazily on first playback/recording so
        # application start-up stays fast and avoids touching FFmpeg/PipeWire unnecessarily.
        self._player: Any = None
        self._audio_out: Any = None
        self._media_devices: Any = None
        self._capture: Any = None
        self._audio_in: Any = None
        self._recorder: Any = None
        self._audio_source: Any = None
        self._audio_io: Any = None
        self._pcm_buf: bytearray = bytearray()
        self._pcm_rate: int = 48000
        self._pcm_channels: int = 1
        self._pcm_sample_fmt: str = "int16"

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def _ensure_player(self) -> bool:
        """Lazily initialize QMediaPlayer & QAudioOutput on first audio playback."""
        if not _HAS_MULTIMEDIA:
            return False
        if self._player is not None:
            return True
        configure_qt_multimedia_logging()
        try:
            self._audio_out = QAudioOutput(self)
            self._audio_out.setVolume(self._volume)
            self._audio_out.setMuted(self._muted)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_out)
            self._player.playbackStateChanged.connect(self._on_player_state_changed)
            self._player.mediaStatusChanged.connect(self._on_media_status_changed)
            self._player.positionChanged.connect(self._on_position_changed)
            self._player.durationChanged.connect(self._on_duration_changed)
            if hasattr(self._player, "errorOccurred"):
                self._player.errorOccurred.connect(self._on_player_error)
            try:
                self._media_devices = QMediaDevices(self)
                if hasattr(self._media_devices, "audioOutputsChanged"):
                    self._media_devices.audioOutputsChanged.connect(self._on_audio_outputs_changed)
            except Exception:
                self._media_devices = None
            return True
        except Exception:
            self._player = None
            self._audio_out = None
            return False

    def _refresh_output_device(self) -> None:
        if not _HAS_MULTIMEDIA or self._audio_out is None:
            return
        try:
            default_dev = QMediaDevices.defaultAudioOutput()
            if default_dev is not None and not default_dev.isNull():
                cur_dev = self._audio_out.device() if hasattr(self._audio_out, "device") else None
                if cur_dev is None or cur_dev.isNull() or cur_dev.id() != default_dev.id():
                    self._audio_out.setDevice(default_dev)
        except Exception:
            pass

    def _on_audio_outputs_changed(self) -> None:
        """Follow OS default audio output changes (e.g. headphones / Bluetooth on PipeWire)."""
        self._refresh_output_device()

    # ------------------------------------------------------------------
    # Properties & settings
    # ------------------------------------------------------------------
    @property
    def pause_on_typing(self) -> bool:
        return self._pause_on_typing

    def set_pause_on_typing(self, enabled: bool) -> None:
        self._pause_on_typing = bool(enabled)

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    @property
    def finished_queue(self) -> bool:
        return self._finished_queue

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    @property
    def radio_mode(self) -> bool:
        return self._radio_mode

    @property
    def current_item(self) -> dict[str, Any] | None:
        return self._current_item

    @property
    def queue(self) -> list[dict[str, Any]]:
        return list(self._queue)

    @property
    def queue_index(self) -> int:
        return self._queue_index

    @property
    def position_ms(self) -> int:
        return self._position_ms

    @property
    def duration_ms(self) -> int:
        return self._duration_ms

    @property
    def volume(self) -> float:
        return self._volume

    @property
    def is_muted(self) -> bool:
        return self._muted

    def set_volume(self, volume: float) -> None:
        vol = max(0.0, min(1.0, float(volume)))
        self._volume = vol
        if vol > 0.0 and self._muted:
            self._muted = False
        if self._audio_out is not None:
            try:
                self._audio_out.setVolume(self._volume)
                self._audio_out.setMuted(self._muted)
            except Exception:
                pass
        self.volume_changed.emit(self._volume, self._muted)

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self._audio_out is not None:
            try:
                self._audio_out.setMuted(self._muted)
            except Exception:
                pass
        self.volume_changed.emit(self._volume, self._muted)

    def toggle_mute(self) -> None:
        self.set_muted(not self._muted)

    def seek(self, position_ms: int) -> None:
        if self._current_item is None:
            return
        dur = max(0, int(self._duration_ms))
        target = max(0, int(position_ms))
        if dur > 0:
            target = min(target, dur)
        self._position_ms = target
        if self._player is not None:
            try:
                self._player.setPosition(target)
            except Exception:
                pass
        self.position_changed.emit(self._position_ms, self._duration_ms)

    # ------------------------------------------------------------------
    # Auto-pause when typing in any text field
    # ------------------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            self._pause_on_typing
            and self._is_playing
            and event.type() == QEvent.KeyPress
            and isinstance(obj, (QLineEdit, QTextEdit, QPlainTextEdit))
        ):
            if hasattr(obj, "isReadOnly") and obj.isReadOnly():
                return False
            mods = event.modifiers() if hasattr(event, "modifiers") else Qt.NoModifier
            if mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
                return False
            key = event.key()
            txt = event.text() if hasattr(event, "text") else ""
            if (txt and txt.isprintable()) or key in (Qt.Key_Backspace, Qt.Key_Delete, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                self.notify_user_typing()
        return False

    def notify_user_typing(self) -> None:
        if self._pause_on_typing and self._is_playing:
            self.pause()
            self.auto_paused.emit()

    # ------------------------------------------------------------------
    # Playback & Radio queue (newest -> oldest)
    # ------------------------------------------------------------------
    def sync_queue(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep the Radio queue synced with the database without interrupting active playback."""
        fresh = [dict(x) for x in items if Path(str(x.get("path") or "")).is_file()]
        self._queue = fresh
        cur_id = self._current_item.get("id") if self._current_item else None
        if not fresh:
            self._queue_index = -1
        elif cur_id is not None:
            matched_idx = -1
            for i, it in enumerate(fresh):
                if it.get("id") == cur_id:
                    matched_idx = i
                    # Enrich current_item with rich feed metadata (note_icon, note_excerpt, etc.)
                    merged = dict(it)
                    if self._duration_ms > 0 and not merged.get("duration_ms"):
                        merged["duration_ms"] = self._duration_ms
                    self._current_item = merged
                    break
            self._queue_index = matched_idx
        else:
            self._queue_index = -1
        self.queue_changed.emit(list(self._queue), self._queue_index)
        return list(self._queue)

    def play_item(self, item: dict[str, Any], *, radio: bool = False, _reset_error_streak: bool = True) -> bool:
        path = Path(str(item.get("path") or ""))
        if not path.is_file():
            return False
        self._next_timer.stop()
        if _reset_error_streak:
            self._radio_error_streak = 0
        self._handled_invalid_current = False
        if not self._ensure_player():
            self.playback_error.emit("AUDIO_BACKEND_UNAVAILABLE", dict(item))
            return False
        self._switching_track = True
        try:
            if self._player is not None:
                try:
                    self._player.stop()
                except Exception:
                    pass
            self._radio_mode = bool(radio)
            self._is_paused = False
            self._finished_queue = False
            self._current_item = dict(item)
            self._position_ms = 0
            self._duration_ms = int(item.get("duration_ms") or probe_wav_duration_ms(path))
            if self._player is not None:
                try:
                    self._refresh_output_device()
                    target_url = QUrl.fromLocalFile(str(path))
                    if self._player.source() == target_url:
                        self._player.setSource(QUrl())
                    self._player.setSource(target_url)
                    self._player.setPosition(0)
                    self._player.play()
                except Exception as exc:
                    self._is_playing = False
                    self.playback_error.emit(str(exc), self._current_item)
                    return False
            self._is_playing = True
        finally:
            self._switching_track = False
        self.playback_changed.emit(True, self._current_item)
        self.position_changed.emit(0, self._duration_ms)
        return True

    def start_radio(self, items: list[dict[str, Any]], start_index: int = 0) -> bool:
        self._next_timer.stop()
        self._radio_error_streak = 0
        self._queue = [dict(x) for x in items if Path(str(x.get("path") or "")).is_file()]
        if not self._queue:
            self._queue_index = -1
            self._radio_mode = False
            self._finished_queue = False
            self.queue_changed.emit([], -1)
            return False
        idx = max(0, min(int(start_index), len(self._queue) - 1))
        self._queue_index = idx
        self._radio_mode = True
        self.queue_changed.emit(list(self._queue), idx)
        return self.play_item(self._queue[idx], radio=True)

    def _play_queue_from(self, start_idx: int, step: int, *, reset_error_streak: bool = True) -> bool:
        """Find and play the next/previous existing file in `_queue`, updating `_queue_index` first."""
        idx = int(start_idx)
        while 0 <= idx < len(self._queue):
            cand = self._queue[idx]
            if Path(str(cand.get("path") or "")).is_file():
                self._queue_index = idx
                self.queue_changed.emit(list(self._queue), idx)
                if self.play_item(cand, radio=True, _reset_error_streak=reset_error_streak):
                    return True
            idx += step
        self.stop()
        return False

    def play_next(self, *, _from_error: bool = False) -> bool:
        if not self._queue:
            self.stop()
            return False
        nxt = self._queue_index + 1 if self._queue_index >= 0 else 0
        if nxt >= len(self._queue):
            self._finish_radio_queue()
            return False
        return self._play_queue_from(nxt, +1, reset_error_streak=not _from_error)

    def play_prev(self) -> bool:
        if not self._queue:
            return False
        if self._queue_index < 0:
            prv = 0
        elif self._queue_index > 0:
            prv = self._queue_index - 1
        else:
            prv = 0
        return self._play_queue_from(prv, -1, reset_error_streak=True)

    def pause(self) -> None:
        self._next_timer.stop()
        self._switching_track = True
        try:
            if self._player is not None:
                try:
                    self._player.pause()
                except Exception:
                    pass
        finally:
            self._switching_track = False
        if self._is_playing:
            self._is_playing = False
            self._is_paused = True
            self.playback_changed.emit(False, self._current_item)

    def resume(self, *, restore_radio: bool = False) -> None:
        if self._current_item is None:
            return
        path = Path(str(self._current_item.get("path") or ""))
        if not path.is_file():
            self.clear_current()
            return
        self._ensure_player()
        if restore_radio and self._queue:
            self._radio_mode = True
        self._switching_track = True
        try:
            if self._player is not None:
                try:
                    self._refresh_output_device()
                    need_reload = self._player.source().isEmpty()
                    at_end = (
                        self._finished_queue
                        or self._player.mediaStatus() == QMediaPlayer.EndOfMedia
                        or (not self._is_paused and self._player.playbackState() == QMediaPlayer.StoppedState)
                    )
                    if need_reload:
                        self._player.setSource(QUrl.fromLocalFile(str(path)))
                    if at_end:
                        self._player.setPosition(0)
                        self._position_ms = 0
                    self._player.play()
                except Exception as exc:
                    self._is_playing = False
                    self.playback_error.emit(str(exc), self._current_item)
                    return
            self._is_playing = True
            self._is_paused = False
            self._finished_queue = False
        finally:
            self._switching_track = False
        self.playback_changed.emit(True, self._current_item)

    def toggle_play_pause(self) -> None:
        if self._is_playing:
            self.pause()
        elif self._current_item is not None:
            self.resume()

    def stop(self) -> None:
        self._next_timer.stop()
        self._switching_track = True
        try:
            if self._player is not None:
                try:
                    self._player.stop()
                except Exception:
                    pass
        finally:
            self._switching_track = False
        self._is_playing = False
        self._is_paused = False
        self._finished_queue = False
        self._radio_mode = False
        self._position_ms = 0
        self.playback_changed.emit(False, self._current_item)
        self.position_changed.emit(0, self._duration_ms)

    def clear_current(self) -> None:
        """Stop playback and clear the currently loaded item (e.g., after deletion)."""
        self._next_timer.stop()
        self._switching_track = True
        try:
            if self._player is not None:
                try:
                    self._player.stop()
                    self._player.setSource(QUrl())
                except Exception:
                    pass
        finally:
            self._switching_track = False
        self._is_playing = False
        self._is_paused = False
        self._finished_queue = False
        self._radio_mode = False
        self._current_item = None
        self._position_ms = 0
        self._duration_ms = 0
        self.playback_changed.emit(False, None)
        self.position_changed.emit(0, 0)

    def remove_matching_items(self, *, audio_id: int | None = None, note_id: int | None = None, comment_id: int | None = None) -> None:
        """Prune deleted clips from the queue and cleanly stop or advance if the current item matches."""
        def _matches(item: dict[str, Any] | None) -> bool:
            if not item:
                return False
            if audio_id is not None and item.get("id") == audio_id:
                return True
            if note_id is not None and item.get("note_id") == note_id:
                return True
            if comment_id is not None and item.get("comment_id") == comment_id:
                return True
            return False

        was_playing_radio = bool(self._is_playing and self._radio_mode)
        prev_idx = self._queue_index
        cur_matches = _matches(self._current_item)
        cur_id = self._current_item.get("id") if self._current_item else None

        if self._queue:
            self._queue = [it for it in self._queue if not _matches(it)]
            if not self._queue:
                self._queue_index = -1
            elif not cur_matches and cur_id is not None:
                self._queue_index = next((i for i, it in enumerate(self._queue) if it.get("id") == cur_id), -1)
            else:
                self._queue_index = min(max(0, prev_idx), len(self._queue) - 1)
            self.queue_changed.emit(list(self._queue), self._queue_index)

        if cur_matches:
            if was_playing_radio and self._queue and 0 <= self._queue_index < len(self._queue):
                self._play_queue_from(self._queue_index, +1, reset_error_streak=True)
            else:
                self.clear_current()

    def _finish_radio_queue(self) -> None:
        self._next_timer.stop()
        changed = self._is_playing or self._radio_mode or not self._finished_queue
        self._is_playing = False
        self._is_paused = False
        self._radio_mode = False
        self._finished_queue = True
        if changed:
            self.playback_changed.emit(False, self._current_item)

    def _on_next_timer(self) -> None:
        if self._radio_mode:
            self.play_next(_from_error=self._radio_error_streak > 0)

    def _handle_playback_failure(self, err_msg: str) -> None:
        self._next_timer.stop()
        self._handled_invalid_current = True
        failed_item = self._current_item
        self.playback_error.emit(err_msg or "PLAYBACK_ERROR", failed_item)
        if self._radio_mode and self._queue and self._queue_index + 1 < len(self._queue):
            self._radio_error_streak += 1
            if self._radio_error_streak < len(self._queue):
                self._next_timer.start()
                return
        self._is_playing = False
        self._is_paused = False
        self._radio_mode = False
        self.playback_changed.emit(False, failed_item)

    def _on_player_error(self, _err, err_str: str = "") -> None:
        if self._switching_track:
            return
        self._handle_playback_failure(str(err_str or "PLAYBACK_ERROR"))

    def _on_player_state_changed(self, state) -> None:
        if not _HAS_MULTIMEDIA or self._switching_track:
            return
        if state == QMediaPlayer.StoppedState:
            # Qt 6 FFmpeg emits StoppedState right before EndOfMedia; avoid flickering
            # playback_changed(False) while transitioning between consecutive Radio tracks.
            if self._radio_mode and self._queue and self._queue_index + 1 < len(self._queue):
                return
            if self._radio_mode:
                # Let _on_media_status_changed(EndOfMedia) finalize end-of-queue cleanly once.
                return
        playing = state == QMediaPlayer.PlayingState
        self._is_paused = state == QMediaPlayer.PausedState
        if playing != self._is_playing:
            self._is_playing = playing
            self.playback_changed.emit(playing, self._current_item)

    def _on_media_status_changed(self, status) -> None:
        if not _HAS_MULTIMEDIA or self._switching_track:
            return
        if status in (QMediaPlayer.BufferedMedia, QMediaPlayer.LoadedMedia):
            self._radio_error_streak = 0
            if (
                status == QMediaPlayer.LoadedMedia
                and self._is_playing
                and self._player is not None
                and self._player.playbackState() != QMediaPlayer.PlayingState
            ):
                try:
                    self._player.play()
                except Exception:
                    pass
        elif status == QMediaPlayer.InvalidMedia:
            if not self._handled_invalid_current:
                err_str = ""
                if self._player is not None and hasattr(self._player, "errorString"):
                    try:
                        err_str = str(self._player.errorString() or "")
                    except Exception:
                        err_str = ""
                self._handle_playback_failure(err_str or "INVALID_MEDIA")
        elif status == QMediaPlayer.EndOfMedia:
            if self._radio_mode and self._queue_index + 1 < len(self._queue):
                self._next_timer.start()
            elif self._radio_mode:
                self._finish_radio_queue()
            else:
                was_playing = self._is_playing
                self._is_playing = False
                self._is_paused = False
                if was_playing:
                    self.playback_changed.emit(False, self._current_item)

    def _on_position_changed(self, pos: int) -> None:
        self._position_ms = int(pos)
        if self._position_ms > 0:
            self._radio_error_streak = 0
        self.position_changed.emit(self._position_ms, self._duration_ms)

    def _on_duration_changed(self, dur: int) -> None:
        if dur > 0:
            self._duration_ms = int(dur)
            if self._current_item is not None and not int(self._current_item.get("duration_ms") or 0):
                self._current_item["duration_ms"] = self._duration_ms
                cur_id = self._current_item.get("id")
                if cur_id is not None:
                    for it in self._queue:
                        if it.get("id") == cur_id:
                            it["duration_ms"] = self._duration_ms
                    self.duration_discovered.emit(int(cur_id), self._duration_ms)
            self.position_changed.emit(self._position_ms, self._duration_ms)

    # ------------------------------------------------------------------
    # Microphone Recording
    # ------------------------------------------------------------------
    def has_audio_input(self) -> bool:
        if not _HAS_MULTIMEDIA:
            return False
        configure_qt_multimedia_logging()
        try:
            return len(QMediaDevices.audioInputs()) > 0
        except Exception:
            return False

    def _release_recorder(self) -> None:
        if self._audio_io is not None:
            try:
                self._audio_io.readyRead.disconnect()
            except Exception:
                pass
            self._audio_io = None
        if self._audio_source is not None:
            try:
                self._audio_source.stop()
                if hasattr(self._audio_source, "reset"):
                    self._audio_source.reset()
            except Exception:
                pass
            self._audio_source.deleteLater()
            self._audio_source = None
        self._pcm_buf.clear()
        if self._recorder is not None:
            for sig in ("recorderStateChanged", "errorOccurred"):
                try:
                    getattr(self._recorder, sig).disconnect()
                except Exception:
                    pass
        if self._capture is not None:
            try:
                self._capture.setAudioInput(None)
                self._capture.setRecorder(None)
            except Exception:
                pass
            self._capture.deleteLater()
            self._capture = None
        if self._audio_in is not None:
            self._audio_in.deleteLater()
            self._audio_in = None
        if self._recorder is not None:
            self._recorder.deleteLater()
            self._recorder = None

    def _on_audio_source_ready_read(self) -> None:
        if self._audio_io is None or not self._is_recording:
            return
        try:
            data = self._audio_io.readAll()
            if data and not data.isEmpty():
                self._pcm_buf.extend(data.data())
        except Exception:
            pass

    def _select_clean_input_format(self, device) -> tuple[Any, str]:
        """Choose a native-rate mono PCM QAudioFormat that avoids PipeWire/FFmpeg resampling static."""
        pref = device.preferredFormat()
        pref_sr = int(pref.sampleRate()) if pref.sampleRate() > 0 else 48000
        # Prefer device native sample rate first (zero resampling on PipeWire/PulseAudio/WASAPI)
        cand_rates = []
        for r in (pref_sr, 48000, 44100, 24000, 16000):
            if 8000 <= r <= 96000 and r not in cand_rates:
                cand_rates.append(r)
        cand_fmts = [
            (QAudioFormat.Int16, "int16"),
            (QAudioFormat.Float, "float32"),
            (QAudioFormat.Int32, "int32"),
        ]
        cand_channels = [1]
        pref_ch = int(pref.channelCount()) if pref.channelCount() > 0 else 1
        if pref_ch not in cand_channels:
            cand_channels.append(pref_ch)

        for sr in cand_rates:
            for ch in cand_channels:
                for qfmt, tag in cand_fmts:
                    fmt = QAudioFormat()
                    fmt.setSampleRate(sr)
                    fmt.setChannelCount(ch)
                    fmt.setSampleFormat(qfmt)
                    if device.isFormatSupported(fmt):
                        return fmt, tag
        tags = {QAudioFormat.Int16: "int16", QAudioFormat.Float: "float32", QAudioFormat.Int32: "int32"}
        tag = tags.get(pref.sampleFormat())
        if tag is None:  # caller falls back to QMediaRecorder
            raise ValueError("UNSUPPORTED_SAMPLE_FORMAT")
        return pref, tag

    def _write_pcm_buffer_to_wav(self, target: Path) -> bool:
        if not self._pcm_buf:
            return False
        mono = _pcm_bytes_to_mono_int16(
            self._pcm_buf,
            channels=self._pcm_channels,
            sample_format=self._pcm_sample_fmt,
        )
        if not mono:
            return False
        try:
            with wave.open(str(target), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(max(8000, int(self._pcm_rate or 48000)))
                wf.writeframes(mono.tobytes())
            return True
        except Exception:
            return False

    def _resolve_recorded_file(self, target: Path) -> Path | None:
        if self._recorder is not None and hasattr(self._recorder, "actualLocation"):
            try:
                loc = self._recorder.actualLocation().toLocalFile()
                if loc and Path(loc).is_file():
                    return Path(loc)
            except Exception:
                pass
        if target.is_file():
            return target
        matches = sorted(target.parent.glob(f"{target.stem}.*"))
        for m in matches:
            if m.is_file():
                return m
        return None

    def _finalize_pending_recording(self) -> tuple[str, int] | None:
        target = self._pending_record_target
        elapsed = self._pending_record_elapsed
        discard = self._discard_pending_recording
        self._pending_record_target = None
        self._pending_record_elapsed = 0
        self._discard_pending_recording = False
        actual = self._resolve_recorded_file(target) if target is not None else None
        self._release_recorder()
        if discard:
            if actual is not None:
                try:
                    actual.unlink(missing_ok=True)
                except OSError:
                    pass
            return None
        if actual is not None and actual.exists():
            dur = probe_wav_duration_ms(actual) or elapsed
            # Non-daemon on purpose: if the app is closed, Python waits for the file to be finished.
            threading.Thread(target=self._clean_and_check, args=(actual,), name="voice-cleanup").start()
            self.recording_finished.emit(str(actual), dur)
            return str(actual), dur
        return None

    def _clean_and_check(self, path: Path) -> None:
        """Worker thread: clean the file, then warn if there is no audible voice in it."""
        clean_recorded_wav(path)
        if 0.0 <= recorded_speech_level(path) < LOW_MIC_LEVEL:
            try:
                self.recording_error.emit("MIC_LEVEL_LOW")  # delivered on the UI thread
            except RuntimeError:  # window already closed
                pass

    def _on_recorder_state_changed(self, state) -> None:
        if not _HAS_MULTIMEDIA:
            return
        if state == QMediaRecorder.StoppedState and self._pending_record_target is not None:
            self._finalize_pending_recording()

    def _on_recorder_error(self, _err, err_str: str = "") -> None:
        self._record_timer.stop()
        was_recording = self._is_recording
        self._is_recording = False
        self._record_target = None
        self._pending_record_target = None
        self._discard_pending_recording = False
        self._release_recorder()
        if was_recording:
            self.recording_state_changed.emit(False, 0)
        self.recording_error.emit(err_str or "RECORDING_ERROR")

    def start_recording(self, target_dir: Path) -> bool:
        if self._is_recording:
            return False
        if not self.has_audio_input():
            self.recording_error.emit("NO_AUDIO_INPUT")
            return False
        self._release_recorder()
        target_dir.mkdir(parents=True, exist_ok=True)
        out_path = target_dir / f"voice_{uuid.uuid4().hex[:10]}.wav"
        try:
            self.pause()
            device = QMediaDevices.defaultAudioInput()
            # Primary path: direct native-rate PCM capture via QAudioSource with generous
            # 250ms buffer & safe input gain (eliminates PipeWire/FFmpeg crackling & static).
            started_direct = False
            try:
                fmt, sample_tag = self._select_clean_input_format(device)
                src = QAudioSource(device, fmt, self)
                buf_bytes = int(fmt.bytesForDuration(250_000))
                if buf_bytes > 0:
                    src.setBufferSize(buf_bytes)
                src.setVolume(1.0)
                self._pcm_buf = bytearray()
                self._pcm_rate = int(fmt.sampleRate()) or 48000
                self._pcm_channels = int(fmt.channelCount()) or 1
                self._pcm_sample_fmt = sample_tag
                io = src.start()
                if io is not None:
                    self._audio_source = src
                    self._audio_io = io
                    self._audio_io.readyRead.connect(self._on_audio_source_ready_read)
                    started_direct = True
                else:
                    src.deleteLater()
            except Exception:
                self._release_recorder()
                started_direct = False

            if not started_direct:
                # Fallback path: QMediaRecorder with explicit Wave codec, native sample rate & mono
                pref = device.preferredFormat()
                native_sr = int(pref.sampleRate()) if 16000 <= int(pref.sampleRate() or 0) <= 48000 else 48000
                self._capture = QMediaCaptureSession(self)
                self._audio_in = QAudioInput(device, self)
                self._audio_in.setVolume(1.0)
                self._recorder = QMediaRecorder(self)
                mfmt = QMediaFormat(QMediaFormat.Wave)
                mfmt.setAudioCodec(QMediaFormat.AudioCodec.Wave)
                self._recorder.setMediaFormat(mfmt)
                self._recorder.setEncodingMode(QMediaRecorder.ConstantQualityEncoding)
                self._recorder.setQuality(QMediaRecorder.HighQuality)
                self._recorder.setAudioChannelCount(1)
                self._recorder.setAudioSampleRate(native_sr)
                self._recorder.setOutputLocation(QUrl.fromLocalFile(str(out_path)))
                self._recorder.recorderStateChanged.connect(self._on_recorder_state_changed)
                if hasattr(self._recorder, "errorOccurred"):
                    self._recorder.errorOccurred.connect(self._on_recorder_error)
                self._capture.setAudioInput(self._audio_in)
                self._capture.setRecorder(self._recorder)
                self._recorder.record()

            self._record_target = out_path
            self._pending_record_target = None
            self._discard_pending_recording = False
            self._is_recording = True
            self._record_clock.start()
            self._record_timer.start()
            self.recording_state_changed.emit(True, 0)
            return True
        except Exception as exc:
            self._is_recording = False
            self._record_target = None
            self._release_recorder()
            self.recording_error.emit(str(exc))
            return False

    def stop_recording(self, *, discard: bool = False) -> tuple[str, int] | None:
        if not self._is_recording:
            return None
        elapsed = int(self._record_clock.elapsed()) if self._record_clock.isValid() else 0
        self._record_timer.stop()
        # Drain any last pending PCM bytes before clearing _is_recording
        if self._audio_io is not None:
            self._on_audio_source_ready_read()
        self._is_recording = False
        target = self._record_target
        self._record_target = None
        self._pending_record_target = target
        self._pending_record_elapsed = elapsed
        self._discard_pending_recording = bool(discard)
        if not discard:
            self.recording_state_changed.emit(False, elapsed)
        if self._audio_source is not None:
            try:
                self._audio_source.stop()
            except Exception:
                pass
            if not discard and target is not None:
                self._write_pcm_buffer_to_wav(target)
            return self._finalize_pending_recording()
        if self._recorder is not None:
            try:
                self._recorder.stop()
            except Exception:
                pass
        # If the backend transitioned synchronously to StoppedState, _on_recorder_state_changed
        # already finalized it; if still StoppedState or no recorder, finalize now; otherwise
        # wait for StoppedState callback so WAV headers are flushed before reading.
        if self._pending_record_target is not None:
            rec_stopped = (
                self._recorder is None
                or not _HAS_MULTIMEDIA
                or self._recorder.recorderState() == QMediaRecorder.StoppedState
            )
            if discard or rec_stopped:
                return self._finalize_pending_recording()
        return None

    def _on_record_tick(self) -> None:
        if self._is_recording:
            elapsed = int(self._record_clock.elapsed()) if self._record_clock.isValid() else 0
            self.recording_state_changed.emit(True, elapsed)

    def cleanup(self) -> None:
        self._next_timer.stop()
        app = QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass
        if self._is_recording:
            self.stop_recording(discard=True)
        else:
            self._release_recorder()
        self.stop()
