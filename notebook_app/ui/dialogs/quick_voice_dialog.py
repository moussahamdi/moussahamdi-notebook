"""Accessible Voice-First Quick Recorder & Visual Voice Board Dialog.

Designed so anyone — including workers who cannot read or write — can record
and find their voice notes effortlessly via a huge one-tap microphone button
and automatically assigned, distinctive picture icons.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __version__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.core.voice_icons import fallback_voice_icon, pick_random_voice_icon
from notebook_app.services.audio_service import AudioController, format_duration_ms, probe_wav_duration_ms
from notebook_app.services.note_service import NoteService
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell


class QuickVoiceNoteDialog(QDialog):
    """One-tap visual voice recorder + picture-icon voice notes board."""

    note_opened = Signal(int)
    send_wireless_requested = Signal(int)

    def __init__(
        self,
        service: NoteService,
        audio: AudioController,
        i18n: I18n,
        *,
        section_id: int | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.service = service
        self.audio = audio
        self.i18n = i18n
        self.section_id = section_id
        self._theme = theme
        self.did_change = False
        self._recording_owned = False
        self._signals_disconnected = False

        recent_icons = [str(it.get("icon") or "") for it in self.service.get_audio_radio_feed(limit=12)]
        self._current_icon: str = pick_random_voice_icon(avoid=recent_icons)
        self._card_play_btns: dict[int, QPushButton] = {}

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(680, 580)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("voice_notes_title"), badge=__version__)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        body = QVBoxLayout()
        body.setContentsMargins(18, 14, 18, 16)
        body.setSpacing(12)

        hint = QLabel(i18n.t("voice_notes_banner_hint"))
        hint.setWordWrap(True)
        hint.setObjectName("SectionDesc")
        body.addWidget(hint)

        # Top recorder hero panel: [Huge Random Icon + 🎲] | [HUGE Record/Stop Button] | [📎 Attach]
        hero = QFrame()
        hero.setObjectName("NoteDetailCard")
        hlay = QHBoxLayout(hero)
        hlay.setContentsMargins(16, 14, 16, 14)
        hlay.setSpacing(14)

        icon_col = QVBoxLayout()
        icon_col.setSpacing(6)
        icon_col.setAlignment(Qt.AlignCenter)

        self.lbl_icon_preview = QLabel(self._current_icon)
        self.lbl_icon_preview.setAlignment(Qt.AlignCenter)
        self.lbl_icon_preview.setFixedSize(76, 76)
        self.lbl_icon_preview.setStyleSheet(
            "font-size: 46px; border-radius: 18px; border: 2px solid rgba(16, 185, 129, 0.45); "
            "background: rgba(16, 185, 129, 0.10);"
        )
        icon_col.addWidget(self.lbl_icon_preview, 0, Qt.AlignCenter)

        self.btn_shuffle_icon = QPushButton("🎲")
        self.btn_shuffle_icon.setObjectName("SecondaryBtn")
        self.btn_shuffle_icon.setToolTip(i18n.t("voice_shuffle_icon"))
        self.btn_shuffle_icon.setFixedHeight(30)
        self.btn_shuffle_icon.setCursor(Qt.PointingHandCursor)
        self.btn_shuffle_icon.clicked.connect(self._on_shuffle_icon)
        icon_col.addWidget(self.btn_shuffle_icon)
        hlay.addLayout(icon_col)

        rec_col = QVBoxLayout()
        rec_col.setSpacing(8)
        self.btn_record = QPushButton(i18n.t("voice_tap_to_record"))
        self.btn_record.setFixedHeight(64)
        self.btn_record.setCursor(Qt.PointingHandCursor)
        self.btn_record.setStyleSheet(
            "QPushButton { font-size: 16px; font-weight: 700; border-radius: 16px; padding: 8px 18px; "
            "background: #059669; color: white; border: none; }"
            "QPushButton:hover { background: #047857; }"
            "QPushButton[recording='true'] { background: #DC2626; color: white; }"
        )
        self.btn_record.setProperty("recording", "false")
        self.btn_record.clicked.connect(self._on_toggle_record)
        rec_col.addWidget(self.btn_record)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(8)
        self.btn_attach_file = QPushButton(i18n.t("btn_voice_import"))
        self.btn_attach_file.setObjectName("SecondaryBtn")
        self.btn_attach_file.setFixedHeight(34)
        self.btn_attach_file.setCursor(Qt.PointingHandCursor)
        self.btn_attach_file.clicked.connect(self._on_attach_audio_file)
        sub_row.addWidget(self.btn_attach_file)
        sub_row.addStretch(1)
        rec_col.addLayout(sub_row)
        hlay.addLayout(rec_col, 1)

        body.addWidget(hero)

        # Scrollable Visual Voice Notes Grid (huge icons for easy non-reader access)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self._grid_host = QWidget()
        self._grid_lay = QGridLayout(self._grid_host)
        self._grid_lay.setContentsMargins(2, 2, 2, 2)
        self._grid_lay.setSpacing(10)
        self.scroll.setWidget(self._grid_host)
        body.addWidget(self.scroll, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        b_close = QPushButton(i18n.t("btn_close"))
        b_close.setObjectName("SecondaryBtn")
        b_close.setFixedHeight(36)
        b_close.clicked.connect(self.accept)
        footer.addWidget(b_close)
        body.addLayout(footer)

        slay.addLayout(body, 1)
        root.addWidget(shell)

        self.audio.recording_state_changed.connect(self._on_recording_state)
        self.audio.recording_finished.connect(self._on_recording_done)
        self.audio.recording_error.connect(self._on_recording_err)
        self.audio.playback_changed.connect(self._sync_play_buttons)

        self._reload_grid()

    def _on_shuffle_icon(self) -> None:
        self._current_icon = pick_random_voice_icon(avoid=[self._current_icon])
        self.lbl_icon_preview.setText(self._current_icon)

    def _on_toggle_record(self) -> None:
        if self.audio.is_recording:
            self.audio.stop_recording()
            return
        self._recording_owned = True
        if not self.audio.start_recording(self.service.db.audio_dir):
            self._recording_owned = False

    def _on_recording_state(self, recording: bool, elapsed_ms: int) -> None:
        if not self._recording_owned and recording:
            return
        self.btn_record.setProperty("recording", "true" if recording else "false")
        self.btn_record.style().unpolish(self.btn_record)
        self.btn_record.style().polish(self.btn_record)
        if recording:
            self.btn_record.setText(f"⏹ {format_duration_ms(elapsed_ms)}  —  {self.i18n.t('voice_tap_to_stop')}")
        else:
            self.btn_record.setText(self.i18n.t("voice_tap_to_record"))

    def _on_recording_done(self, file_path: str, duration_ms: int) -> None:
        if not self._recording_owned:
            return
        self._recording_owned = False
        try:
            self.service.create_quick_voice_note(
                file_path,
                duration_ms=duration_ms,
                section_id=self.section_id,
                title=self.i18n.t("voice_note_default_title"),
                icon=self._current_icon,
            )
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        self.did_change = True
        # Pick a fresh distinct icon for the next recording automatically
        recent_icons = [str(it.get("icon") or "") for it in self.service.get_audio_radio_feed(limit=12)]
        self._current_icon = pick_random_voice_icon(avoid=recent_icons)
        self.lbl_icon_preview.setText(self._current_icon)
        self._reload_grid()

    def _on_recording_err(self, msg: str) -> None:
        if msg != "MIC_LEVEL_LOW":
            self._recording_owned = False
        keys = {"NO_AUDIO_INPUT": "err_no_microphone", "MIC_LEVEL_LOW": "err_mic_level_low"}
        text = self.i18n.t(keys[msg]) if msg in keys else msg
        QMessageBox.information(self, self.i18n.t("btn_quick_voice_note"), text)

    def _on_attach_audio_file(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self,
            self.i18n.t("btn_voice_import"),
            "",
            "Audio (*.wav *.mp3 *.m4a *.ogg *.flac)",
        )
        if not fp:
            return
        dur = probe_wav_duration_ms(fp)
        try:
            self.service.create_quick_voice_note(
                fp,
                duration_ms=dur,
                section_id=self.section_id,
                title=self.i18n.t("voice_note_default_title"),
                icon=self._current_icon,
            )
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        self.did_change = True
        recent_icons = [str(it.get("icon") or "") for it in self.service.get_audio_radio_feed(limit=12)]
        self._current_icon = pick_random_voice_icon(avoid=recent_icons)
        self.lbl_icon_preview.setText(self._current_icon)
        self._reload_grid()

    def _reload_grid(self) -> None:
        while self._grid_lay.count():
            item = self._grid_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._card_play_btns.clear()

        feed = self.service.get_audio_radio_feed(limit=120)
        if not feed:
            empty = QLabel(self.i18n.t("voice_board_empty"))
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setObjectName("SectionDesc")
            empty.setMinimumHeight(140)
            self._grid_lay.addWidget(empty, 0, 0, 1, 3)
            return

        cols = 3
        for idx, clip in enumerate(feed):
            card = self._build_voice_card(clip)
            self._grid_lay.addWidget(card, idx // cols, idx % cols)
        self._sync_play_buttons()

    def _build_voice_card(self, clip: dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setObjectName("NoteDetailCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(12, 12, 12, 10)
        v.setSpacing(6)

        icon = str(clip.get("icon") or "").strip() or fallback_voice_icon(clip.get("id"))
        aid = int(clip["id"])

        icon_btn = QPushButton(icon)
        icon_btn.setFixedHeight(68)
        icon_btn.setCursor(Qt.PointingHandCursor)
        fg = "#F8FAFC" if self._theme == "dark" else "#0F172A"
        icon_btn.setStyleSheet(
            f"QPushButton {{ font-size: 42px; color: {fg}; border: 1px solid rgba(16, 185, 129, 0.25); "
            "background: rgba(16, 185, 129, 0.08); border-radius: 14px; }"
            "QPushButton:hover { background: rgba(16, 185, 129, 0.18); border-color: rgba(16, 185, 129, 0.55); }"
        )
        icon_btn.setToolTip(self.i18n.t("tip_audio_play"))
        icon_btn.clicked.connect(lambda _=False, c=clip: self._on_play_clip(c))
        v.addWidget(icon_btn)

        dur = format_duration_ms(int(clip.get("duration_ms") or 0))
        meta = QLabel(f"⏱ {dur}")
        meta.setAlignment(Qt.AlignCenter)
        meta.setObjectName("MetaLine")
        v.addWidget(meta)

        row = QHBoxLayout()
        row.setSpacing(6)
        b_play = QPushButton("▶")
        b_play.setObjectName("AudioPlayBtn")
        b_play.setFixedHeight(32)
        b_play.setCursor(Qt.PointingHandCursor)
        b_play.clicked.connect(lambda _=False, c=clip: self._on_play_clip(c))
        self._card_play_btns[aid] = b_play
        row.addWidget(b_play, 1)

        b_roll = QPushButton("🎲")
        b_roll.setObjectName("IconBtn")
        b_roll.setFixedSize(32, 32)
        b_roll.setCursor(Qt.PointingHandCursor)
        b_roll.setToolTip(self.i18n.t("voice_shuffle_icon"))
        b_roll.clicked.connect(lambda _=False, clip_id=aid: self._on_reroll_clip_icon(clip_id))
        row.addWidget(b_roll)

        b_send = QPushButton("📡")
        b_send.setObjectName("IconBtn")
        b_send.setFixedSize(32, 32)
        b_send.setCursor(Qt.PointingHandCursor)
        b_send.setToolTip(self.i18n.t("btn_send_wireless"))
        b_send.clicked.connect(lambda _=False, nid=int(clip["note_id"]): self._send_note_wireless(nid))
        row.addWidget(b_send)

        b_open = QPushButton("📄")
        b_open.setObjectName("IconBtn")
        b_open.setFixedSize(32, 32)
        b_open.setCursor(Qt.PointingHandCursor)
        b_open.setToolTip(self.i18n.t("tip_radio_open_note"))
        b_open.clicked.connect(lambda _=False, nid=int(clip["note_id"]): self._open_note(nid))
        row.addWidget(b_open)
        v.addLayout(row)
        return card

    def _on_play_clip(self, clip: dict[str, Any]) -> None:
        cur = self.audio.current_item
        if cur is not None and cur.get("id") == clip.get("id"):
            self.audio.toggle_play_pause()
        else:
            self.audio.play_item(clip, radio=False)
        self._sync_play_buttons()

    def _on_reroll_clip_icon(self, audio_id: int) -> None:
        updated = self.service.update_audio_icon(audio_id)
        if updated:
            self.did_change = True
            self._reload_grid()

    def _open_note(self, note_id: int) -> None:
        self.note_opened.emit(note_id)
        self.accept()

    def _send_note_wireless(self, note_id: int) -> None:
        self.send_wireless_requested.emit(note_id)

    def _sync_play_buttons(self, *_args) -> None:
        cur = self.audio.current_item
        cur_id = int(cur["id"]) if (cur and cur.get("id") is not None) else None
        playing = self.audio.is_playing
        for aid, btn in list(self._card_play_btns.items()):
            try:
                btn.setText("⏸" if (playing and cur_id == aid) else "▶")
            except RuntimeError:
                pass

    def closeEvent(self, event) -> None:
        if not self._signals_disconnected:
            self._signals_disconnected = True
            for sig, slot in (
                (self.audio.recording_state_changed, self._on_recording_state),
                (self.audio.recording_finished, self._on_recording_done),
                (self.audio.recording_error, self._on_recording_err),
                (self.audio.playback_changed, self._sync_play_buttons),
            ):
                try:
                    sig.disconnect(slot)
                except Exception:
                    pass
        super().closeEvent(event)
