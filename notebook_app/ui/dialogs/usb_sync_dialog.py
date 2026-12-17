"""Unified Wireless Exchange & Bidirectional USB Sync Dialog (Mobile ⇄ Mobile ⇄ Desktop)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __version__
from notebook_app.core.database import DatabaseManager
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.usb_sync_service import (
    SyncReport,
    list_adb_devices,
    sync_via_adb,
    sync_with_folder,
)
from notebook_app.services.wireless_share_service import (
    WIRELESS_HTTP_PORT,
    WirelessPeer,
    WirelessShareServer,
    discover_wireless_peers,
    get_local_ip_addresses,
    send_notes_wirelessly,
    sync_wirelessly,
)
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell


class UsbSyncDialog(QDialog):
    """Wireless Wi-Fi/Hotspot note exchange + 1-click two-way USB sync (ADB & Folder)."""

    _wireless_received_sig = Signal(dict)

    def __init__(
        self,
        db: DatabaseManager,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
        *,
        preselected_note_ids: list[int] | None = None,
        notes_preview: list[dict[str, Any]] | None = None,
        wireless_server: WirelessShareServer | None = None,
    ):
        super().__init__(parent)
        self.db = db
        self.i18n = i18n
        self.did_sync = False
        self._is_ar = i18n.lang == "ar"
        self._owns_server = wireless_server is None
        self._wireless_server = wireless_server
        self._discovered_peers: list[WirelessPeer] = []

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(680, 620)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("usb_sync_title"), badge=__version__)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(16, 10, 16, 14)
        lay.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(
            self._build_wireless_tab(preselected_note_ids or [], notes_preview or []),
            i18n.t("wireless_tab_title"),
        )
        self.tabs.addTab(self._build_usb_tab(), i18n.t("usb_tab_title"))
        lay.addWidget(self.tabs, 1)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(130)
        lay.addWidget(self.log_box)

        b_close = QPushButton(i18n.t("btn_close"))
        b_close.setObjectName("SecondaryBtn")
        b_close.clicked.connect(self.accept)
        lay.addWidget(b_close, 0, Qt.AlignRight)

        slay.addLayout(lay, 1)
        root.addWidget(shell)

        self._wireless_received_sig.connect(self._on_wireless_received_ui)
        self._refresh_devices()
        self._sync_wireless_server_ui()
        QTimer.singleShot(120, self._on_scan_wireless)

    # ------------------------------------------------------------------
    # Tab 1: Wireless Exchange & Sync (Wi-Fi / Hotspot, zero internet)
    # ------------------------------------------------------------------
    def _build_wireless_tab(
        self,
        preselected_ids: list[int],
        notes_preview: list[dict[str, Any]],
    ) -> QWidget:
        i18n = self.i18n
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 10, 8, 8)
        v.setSpacing(10)

        intro = QLabel(i18n.t("wireless_intro"))
        intro.setWordWrap(True)
        v.addWidget(intro)

        # 1. Receiver box (Accept incoming notes & sync from phones/tablets/PCs)
        recv_card = QFrame()
        recv_card.setObjectName("NoteDetailCard")
        rl = QVBoxLayout(recv_card)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(8)

        r_row = QHBoxLayout()
        r_row.setSpacing(8)
        self.btn_wireless_recv = QPushButton(i18n.t("wireless_start_recv"))
        self.btn_wireless_recv.setFixedHeight(38)
        self.btn_wireless_recv.setCursor(Qt.PointingHandCursor)
        self.btn_wireless_recv.clicked.connect(self._on_toggle_wireless_receiver)
        r_row.addWidget(self.btn_wireless_recv, 1)

        self.ed_recv_pin = QLineEdit()
        self.ed_recv_pin.setPlaceholderText(i18n.t("wireless_pin_ph"))
        self.ed_recv_pin.setFixedHeight(36)
        self.ed_recv_pin.setMaximumWidth(210)
        r_row.addWidget(self.ed_recv_pin)
        rl.addLayout(r_row)

        ips = ", ".join(f"{ip}:{WIRELESS_HTTP_PORT}" for ip in get_local_ip_addresses())
        self.lbl_local_ip = QLabel(f"📶 IP: {ips}")
        self.lbl_local_ip.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_local_ip.setObjectName("MetaLine")
        rl.addWidget(self.lbl_local_ip)
        v.addWidget(recv_card)

        # 2. Target Peer (Discovered nearby device OR manual IP)
        peer_row = QHBoxLayout()
        peer_row.setSpacing(8)
        self.peer_combo = QComboBox()
        self.peer_combo.setFixedHeight(36)
        self.peer_combo.currentIndexChanged.connect(self._on_peer_selected)
        peer_row.addWidget(self.peer_combo, 1)

        self.btn_scan_peers = QPushButton(i18n.t("wireless_scan_btn"))
        self.btn_scan_peers.setObjectName("SecondaryBtn")
        self.btn_scan_peers.setFixedHeight(36)
        self.btn_scan_peers.setCursor(Qt.PointingHandCursor)
        self.btn_scan_peers.clicked.connect(self._on_scan_wireless)
        peer_row.addWidget(self.btn_scan_peers)
        v.addLayout(peer_row)

        ip_row = QHBoxLayout()
        ip_row.setSpacing(8)
        self.ed_target_ip = QLineEdit()
        self.ed_target_ip.setPlaceholderText(i18n.t("wireless_ip_ph"))
        self.ed_target_ip.setFixedHeight(36)
        ip_row.addWidget(self.ed_target_ip, 1)

        self.ed_target_pin = QLineEdit()
        self.ed_target_pin.setPlaceholderText(i18n.t("wireless_pin_ph"))
        self.ed_target_pin.setFixedHeight(36)
        self.ed_target_pin.setMaximumWidth(190)
        ip_row.addWidget(self.ed_target_pin)
        v.addLayout(ip_row)

        # 3. Note selector for selective wireless sending
        lbl_sel = QLabel(i18n.t("wireless_select_notes_lbl"))
        lbl_sel.setObjectName("MetaLine")
        v.addWidget(lbl_sel)

        self.notes_list = QListWidget()
        self.notes_list.setMinimumHeight(110)
        pre_set = {int(x) for x in preselected_ids}
        if not notes_preview:
            notes_preview = self._load_recent_notes_preview()
        for n in notes_preview:
            nid = int(n["id"])
            ic = str(n.get("icon") or "📝")
            body = str(n.get("body") or "").replace("\n", " ").strip()
            if len(body) > 72:
                body = body[:71] + "…"
            aud_cnt = int(n.get("audio_count") or len(n.get("audio_attachments") or []))
            badge = f" 🎙️×{aud_cnt}" if aud_cnt > 0 else ""
            item = QListWidgetItem(f"{ic} {body}{badge}")
            item.setData(Qt.UserRole, nid)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if nid in pre_set else Qt.Unchecked)
            self.notes_list.addItem(item)
        v.addWidget(self.notes_list, 1)

        # 4. Action buttons: Send Selected Notes OR Full Wireless Two-Way Sync
        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        self.btn_wireless_send = QPushButton(i18n.t("wireless_send_selected"))
        self.btn_wireless_send.setFixedHeight(42)
        self.btn_wireless_send.setCursor(Qt.PointingHandCursor)
        self.btn_wireless_send.clicked.connect(self._on_wireless_send_selected)
        act_row.addWidget(self.btn_wireless_send, 1)

        self.btn_wireless_sync = QPushButton(i18n.t("wireless_sync_all"))
        self.btn_wireless_sync.setObjectName("SecondaryBtn")
        self.btn_wireless_sync.setFixedHeight(42)
        self.btn_wireless_sync.setCursor(Qt.PointingHandCursor)
        self.btn_wireless_sync.clicked.connect(self._on_wireless_sync_all)
        act_row.addWidget(self.btn_wireless_sync, 1)
        v.addLayout(act_row)
        return w

    def _load_recent_notes_preview(self) -> list[dict[str, Any]]:
        import sqlite3

        conn = sqlite3.connect(str(self.db.db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """SELECT n.id, n.icon, n.body,
                          (SELECT COUNT(*) FROM audio_attachments a WHERE a.note_id = n.id) AS audio_count
                   FROM notes n
                   ORDER BY n.updated_at DESC, n.id DESC
                   LIMIT 80"""
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception:
            return []
        finally:
            conn.close()

    def _sync_wireless_server_ui(self) -> None:
        running = self._wireless_server is not None and self._wireless_server.is_running
        self.btn_wireless_recv.setText(
            self.i18n.t("wireless_stop_recv") if running else self.i18n.t("wireless_start_recv")
        )
        port = self._wireless_server.port if (running and self._wireless_server) else WIRELESS_HTTP_PORT
        ips = ", ".join(f"{ip}:{port}" for ip in get_local_ip_addresses())
        status = "🟢" if running else "⚪"
        self.lbl_local_ip.setText(f"{status} IP: {ips}")

    def _on_toggle_wireless_receiver(self) -> None:
        if self._wireless_server is not None and self._wireless_server.is_running:
            self._wireless_server.stop()
            self._append_log("⏹ Wireless receiver stopped.")
            self._sync_wireless_server_ui()
            return
        try:
            pin = self.ed_recv_pin.text().strip()
            if self._wireless_server is None:
                self._wireless_server = WirelessShareServer(
                    self.db.db_path,
                    self.db.data_dir,
                    pin=pin,
                    on_received=lambda info: self._wireless_received_sig.emit(info),
                )
            else:
                self._wireless_server.set_pin(pin)
                self._wireless_server.on_received = lambda info: self._wireless_received_sig.emit(info)
            port = self._wireless_server.start()
            ips = ", ".join(f"{ip}:{port}" for ip in get_local_ip_addresses())
            self._append_log(f"📡 Receiver active on {ips}")
        except Exception as exc:
            self._append_log(f"❌ {exc}")
        self._sync_wireless_server_ui()

    def _on_wireless_received_ui(self, info: dict[str, Any]) -> None:
        self.db.data_version += 1
        self.did_sync = True
        peer = info.get("peer_name") or info.get("peer_id") or "Peer"
        self._append_log(
            f"📥 Received from {peer}: +{info.get('notes_added', 0)} notes, "
            f"~{info.get('notes_updated', 0)} updated, +{info.get('audio_added', 0)} voice, "
            f"+{info.get('images_added', 0)} images"
        )

    def _on_scan_wireless(self) -> None:
        self.peer_combo.clear()
        self_id = self._wireless_server.device_id if self._wireless_server else ""
        try:
            peers = discover_wireless_peers(timeout_s=1.2, self_device_id=self_id)
        except Exception as exc:
            self._append_log(f"⚠️ {exc}")
            peers = []
        self._discovered_peers = peers
        if not peers:
            self.peer_combo.addItem(
                "لم يتم العثور على أجهزة تلقائياً — أدخل IP أدناه"
                if self._is_ar
                else "No nearby receivers auto-detected — enter IP below",
                None,
            )
            return
        for p in peers:
            ic = "💻" if p.platform == "desktop" else "📱"
            lock = " 🔒" if p.pin_required else ""
            self.peer_combo.addItem(f"{ic} {p.device_name} ({p.host}:{p.port}){lock}", p)
        if not self.ed_target_ip.text().strip():
            self.ed_target_ip.setText(f"{peers[0].host}:{peers[0].port}")

    def _on_peer_selected(self, idx: int) -> None:
        peer = self.peer_combo.itemData(idx)
        if isinstance(peer, WirelessPeer):
            self.ed_target_ip.setText(f"{peer.host}:{peer.port}")

    def _selected_note_ids(self) -> list[int]:
        ids: list[int] = []
        for i in range(self.notes_list.count()):
            it = self.notes_list.item(i)
            if it is not None and it.checkState() == Qt.Checked:
                nid = it.data(Qt.UserRole)
                if nid is not None:
                    ids.append(int(nid))
        return ids

    def _on_wireless_send_selected(self) -> None:
        target = self.ed_target_ip.text().strip()
        if not target:
            self._append_log("⚠️ " + self.i18n.t("wireless_ip_ph"))
            return
        ids = self._selected_note_ids()
        if not ids:
            self._append_log(
                "⚠️ اختر ملاحظة واحدة على الأقل للإرسال." if self._is_ar else "⚠️ Check at least one note to send."
            )
            return
        pin = self.ed_target_pin.text().strip()
        self._append_log(f"📤 Sending {len(ids)} note(s) to {target}...")
        try:
            res = send_notes_wirelessly(self.db.db_path, self.db.data_dir, ids, target, pin=pin)
            self._append_log(
                f"✅ Sent {res.get('notes_sent', len(ids))} note(s), {res.get('media_sent', 0)} media file(s) "
                f"(+{res.get('notes_added', 0)} new, ~{res.get('notes_updated', 0)} updated)"
            )
        except Exception as exc:
            self._append_log(f"❌ {exc}")

    def _on_wireless_sync_all(self) -> None:
        target = self.ed_target_ip.text().strip()
        if not target:
            self._append_log("⚠️ " + self.i18n.t("wireless_ip_ph"))
            return
        pin = self.ed_target_pin.text().strip()
        self._append_log(f"🔄 Full wireless two-way sync with {target}...")
        try:
            rep = sync_wirelessly(self.db.db_path, self.db.data_dir, target, pin=pin)
            self.db.data_version += 1
            self.did_sync = True
            self._append_log(self._format_report(rep))
        except Exception as exc:
            self._append_log(f"❌ {exc}")

    # ------------------------------------------------------------------
    # Tab 2: USB Cable (ADB) & USB / MTP Folder Sync
    # ------------------------------------------------------------------
    def _build_usb_tab(self) -> QWidget:
        i18n = self.i18n
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 10, 8, 8)
        lay.setSpacing(10)

        intro = QLabel(i18n.t("usb_sync_intro"))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        dev_row = QHBoxLayout()
        dev_row.setSpacing(8)
        self.dev_combo = QComboBox()
        self.dev_combo.setFixedHeight(36)
        b_refresh = QPushButton(i18n.t("usb_sync_refresh"))
        b_refresh.setObjectName("SecondaryBtn")
        b_refresh.setFixedHeight(36)
        b_refresh.clicked.connect(self._refresh_devices)
        dev_row.addWidget(self.dev_combo, 1)
        dev_row.addWidget(b_refresh)
        lay.addLayout(dev_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.b_adb_sync = QPushButton(i18n.t("usb_sync_adb_btn"))
        self.b_adb_sync.setFixedHeight(42)
        self.b_adb_sync.clicked.connect(self._on_sync_adb)

        self.b_folder_sync = QPushButton(i18n.t("usb_sync_folder_btn"))
        self.b_folder_sync.setObjectName("SecondaryBtn")
        self.b_folder_sync.setFixedHeight(42)
        self.b_folder_sync.clicked.connect(self._on_sync_folder)

        btn_row.addWidget(self.b_adb_sync, 1)
        btn_row.addWidget(self.b_folder_sync, 1)
        lay.addLayout(btn_row)
        lay.addStretch(1)
        return w

    def _append_log(self, line: str) -> None:
        self.log_box.appendPlainText(line)

    def _refresh_devices(self) -> None:
        self.dev_combo.clear()
        try:
            devices = list_adb_devices()
        except Exception as exc:
            self.dev_combo.addItem(f"ADB unavailable: {exc}", None)
            self._append_log(f"⚠️ {exc}")
            return

        if not devices:
            self.dev_combo.addItem(self.i18n.t("usb_sync_no_device"), None)
            return

        for d in devices:
            label = f"{d['model']} ({d['serial']}) [{d['state']}]"
            self.dev_combo.addItem(label, d["serial"] if d["state"] == "device" else None)

    def _format_report(self, rep: SyncReport) -> str:
        if self._is_ar:
            return (
                f"✅ تمت المزامنة بنجاح مع: {rep.peer_name or rep.peer_id}\n"
                f"• أقسام جديدة/محدّثة: +{rep.sections_added} / ~{rep.sections_updated}\n"
                f"• ملاحظات جديدة/محدّثة/محذوفة: +{rep.notes_added} / ~{rep.notes_updated} / -{rep.notes_deleted}\n"
                f"• تعليقات/صور/صوتيات مضافة: +{rep.comments_added} / +{rep.images_added} / +{rep.audio_added}\n"
                f"• ملفات وسائط منقولة: ↓ {rep.media_pulled} مسحوبة | ↑ {rep.media_pushed} مرسلة\n"
                f"• النسخة الاحتياطية: {rep.backup_path or '—'}"
            )
        return (
            f"✅ Sync completed with: {rep.peer_name or rep.peer_id}\n"
            f"• Sections added/updated: +{rep.sections_added} / ~{rep.sections_updated}\n"
            f"• Notes added/updated/deleted: +{rep.notes_added} / ~{rep.notes_updated} / -{rep.notes_deleted}\n"
            f"• Comments/Images/Audio added: +{rep.comments_added} / +{rep.images_added} / +{rep.audio_added}\n"
            f"• Media transferred: ↓ {rep.media_pulled} pulled | ↑ {rep.media_pushed} pushed\n"
            f"• Pre-sync backup: {rep.backup_path or '—'}"
        )

    def _on_sync_adb(self) -> None:
        serial = self.dev_combo.currentData()
        self._append_log("🔄 جارٍ المزامنة عبر كابل USB..." if self._is_ar else "🔄 Starting USB ADB sync...")
        try:
            rep = sync_via_adb(self.db.db_path, self.db.data_dir, serial=serial)
            self.db.data_version += 1
            self.did_sync = True
            self._append_log(self._format_report(rep))
        except Exception as exc:
            self._append_log(f"❌ {exc}")

    def _on_sync_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "اختر مجلد مزامنة USB / MTP" if self._is_ar else "Select USB / MTP Sync Folder",
        )
        if not folder:
            return
        self._append_log(f"📁 {folder}")
        try:
            rep = sync_with_folder(self.db.db_path, self.db.data_dir, Path(folder))
            self.db.data_version += 1
            self.did_sync = True
            self._append_log(self._format_report(rep))
        except Exception as exc:
            self._append_log(f"❌ {exc}")

    def closeEvent(self, event) -> None:
        if self._owns_server and self._wireless_server is not None and self._wireless_server.is_running:
            self._wireless_server.stop()
        super().closeEvent(event)
