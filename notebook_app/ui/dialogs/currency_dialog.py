"""Exchange Rates & Reference Currency management dialog."""

from __future__ import annotations

import math

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __version__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.note_service import NoteService
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import bidi_text, install_form_keyboard_nav


class _RateFetchBus(QObject):
    done = Signal(bool, str)


class _RateFetchTask(QRunnable):
    def __init__(self, service: NoteService, bus: _RateFetchBus):
        super().__init__()
        self.service, self.bus = service, bus

    def _emit_done(self, ok: bool, msg: str) -> None:
        try:
            self.bus.done.emit(ok, msg)
        except RuntimeError:
            pass

    def run(self) -> None:
        try:
            res = self.service.refresh_rates_online()
            self._emit_done(True, str(res.get("updated_at", "")))
        except Exception as exc:
            self._emit_done(False, str(exc))


class CurrencyRatesDialog(QDialog):
    """Manage today's exchange rates, Reference Currency (default USD), and manual rates."""

    def __init__(self, service: NoteService, i18n: I18n, theme: str = "light", scheme: str = "emerald", parent=None):
        super().__init__(parent)
        self.service, self.i18n = service, i18n
        self._closed = False
        self._bus = _RateFetchBus(self); self._bus.done.connect(self._on_fetch_done)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint); self.setModal(True); self.resize(520, 560)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        shell = make_window_shell(self); slay = QVBoxLayout(shell); slay.setContentsMargins(0, 0, 0, 0)
        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("currency_dlg_title"), badge=__version__)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout(); lay.setContentsMargins(16, 10, 16, 14); lay.setSpacing(10)
        ref_row = QHBoxLayout()
        lbl_ref = QLabel(i18n.t("lbl_ref_currency")); lbl_ref.setObjectName("FieldLabel"); ref_row.addWidget(lbl_ref)
        self.ref_cb = QComboBox(); self.ref_cb.setFixedHeight(34)
        for cur in service.list_supported_currencies():
            self.ref_cb.addItem(cur, cur)
        self.ref_cb.setCurrentIndex(max(0, self.ref_cb.findData(service.get_reference_currency())))
        self.ref_cb.currentIndexChanged.connect(self._on_ref_changed)
        ref_row.addWidget(self.ref_cb)
        self.btn_refresh = QPushButton(i18n.t("btn_refresh_rates")); self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.clicked.connect(self._on_refresh_online); ref_row.addWidget(self.btn_refresh)
        lay.addLayout(ref_row)

        man_row = QHBoxLayout()
        lbl_m = QLabel(i18n.t("lbl_manual_rate")); lbl_m.setObjectName("FieldLabel"); man_row.addWidget(lbl_m)
        self.man_code = QLineEdit("EGP"); self.man_code.setFixedSize(64, 34)
        self.man_val = QLineEdit("49.50"); self.man_val.setFixedSize(90, 34)
        b_apply = QPushButton(i18n.t("btn_apply_rate")); b_apply.setObjectName("SecondaryBtn"); b_apply.setFixedHeight(34)
        b_apply.clicked.connect(self._on_apply_manual)
        man_row.addWidget(self.man_code); man_row.addWidget(self.man_val); man_row.addWidget(b_apply)
        lay.addLayout(man_row)

        self.status_lbl = QLabel(""); self.status_lbl.setObjectName("StatusText"); lay.addWidget(self.status_lbl)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.NoFrame)
        self._host = QWidget(); self._list_lay = QVBoxLayout(self._host); self._list_lay.setContentsMargins(2, 2, 2, 2); self._list_lay.setSpacing(4)
        scroll.setWidget(self._host); lay.addWidget(scroll, 1)

        b_close = QPushButton(i18n.t("btn_close")); b_close.setObjectName("SecondaryBtn"); b_close.clicked.connect(self.accept)
        lay.addWidget(b_close, 0, Qt.AlignRight)
        slay.addLayout(lay, 1); root.addWidget(shell)
        self._reload_table()
        install_form_keyboard_nav(self)

    def _on_ref_changed(self) -> None:
        self.service.set_reference_currency(str(self.ref_cb.currentData() or "USD"))
        self._reload_table()

    def _on_refresh_online(self) -> None:
        self.btn_refresh.setEnabled(False)
        QThreadPool.globalInstance().start(_RateFetchTask(self.service, self._bus))

    def done(self, result: int) -> None:
        self._closed = True
        super().done(result)

    def closeEvent(self, event) -> None:
        self._closed = True
        super().closeEvent(event)

    def _on_fetch_done(self, ok: bool, _msg: str) -> None:
        if self._closed:
            return
        try:
            self.btn_refresh.setEnabled(True)
            self.status_lbl.setText(self.i18n.t("rates_updated_ok" if ok else "rates_updated_fail"))
            self._reload_table()
        except RuntimeError:
            pass

    def _on_apply_manual(self) -> None:
        try:
            val = float(self.man_val.text().strip())
            if not math.isfinite(val) or val <= 0:
                raise ValueError("INVALID_CURRENCY_RATE")
            self.service.set_manual_rate(self.man_code.text().strip().upper(), val)
            self._reload_table()
        except Exception:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("lbl_manual_rate"))

    def _reload_table(self) -> None:
        while self._list_lay.count():
            it = self._list_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        ref = self.service.get_reference_currency()
        currencies = self.service.list_supported_currencies()
        self.ref_cb.blockSignals(True)
        self.ref_cb.clear()
        for cur in currencies:
            self.ref_cb.addItem(cur, cur)
        self.ref_cb.setCurrentIndex(max(0, self.ref_cb.findData(ref)))
        self.ref_cb.blockSignals(False)
        for code in currencies:
            info = self.service.get_rate_relative_to_reference(code)
            row = QFrame(); row.setObjectName("SubRowCard")
            hl = QHBoxLayout(row); hl.setContentsMargins(10, 6, 10, 6)
            lbl = QLabel(bidi_text(f"1 {ref} = {info['rate_per_ref']} {code}   ·   1 {code} = {info['ref_per_unit']} {ref}"))
            lbl.setObjectName("MetaLineStrong" if code == ref else "MetaLine")
            hl.addWidget(lbl, 1)
            if info.get("updated_at"):
                t = QLabel(info["updated_at"]); t.setObjectName("StickyTime"); hl.addWidget(t)
            self._list_lay.addWidget(row)
        self._list_lay.addStretch(1)
