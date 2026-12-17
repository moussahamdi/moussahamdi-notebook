"""Quick-access Unit Converter dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __version__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.unit_service import UnitService
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import bidi_text, install_form_keyboard_nav


class UnitConverterDialog(QDialog):
    """Standalone & quick-access unit converter."""

    def __init__(self, i18n: I18n, theme: str = "light", scheme: str = "emerald", parent=None):
        super().__init__(parent)
        self.i18n = i18n
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(460, 460)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        shell = make_window_shell(self); slay = QVBoxLayout(shell); slay.setContentsMargins(0, 0, 0, 0)
        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("unit_converter_title"), badge=__version__)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout(); lay.setContentsMargins(16, 10, 16, 14); lay.setSpacing(10)
        self.cat_combo = QComboBox(); self.cat_combo.setFixedHeight(34)
        for cat in UnitService.list_categories():
            self.cat_combo.addItem(cat.title(), cat)
        self.cat_combo.currentIndexChanged.connect(self._on_category_changed)
        lay.addWidget(self.cat_combo)

        row = QHBoxLayout(); row.setSpacing(6)
        self.val_ed = QLineEdit("1"); self.val_ed.setFixedHeight(36); self.val_ed.textChanged.connect(self._recalc)
        self.from_cb = QComboBox(); self.from_cb.setFixedHeight(36); self.from_cb.currentIndexChanged.connect(self._recalc)
        b_swap = QPushButton("⇄"); b_swap.setObjectName("SecondaryBtn"); b_swap.setFixedSize(36, 36); b_swap.clicked.connect(self._swap)
        self.to_cb = QComboBox(); self.to_cb.setFixedHeight(36); self.to_cb.currentIndexChanged.connect(self._recalc)
        row.addWidget(self.val_ed, 1); row.addWidget(self.from_cb); row.addWidget(b_swap); row.addWidget(self.to_cb)
        lay.addLayout(row)

        self.result_lbl = QLabel(""); self.result_lbl.setObjectName("PageTitle"); self.result_lbl.setAlignment(Qt.AlignCenter)
        self.result_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.result_lbl)

        self.table_scroll = QScrollArea(); self.table_scroll.setWidgetResizable(True); self.table_scroll.setFrameShape(QScrollArea.NoFrame)
        self._list_host = QWidget(); self._list_lay = QVBoxLayout(self._list_host); self._list_lay.setContentsMargins(2, 2, 2, 2); self._list_lay.setSpacing(4)
        self.table_scroll.setWidget(self._list_host)
        lay.addWidget(self.table_scroll, 1)

        b_close = QPushButton(i18n.t("btn_close")); b_close.setObjectName("SecondaryBtn"); b_close.clicked.connect(self.accept)
        lay.addWidget(b_close, 0, Qt.AlignRight)
        slay.addLayout(lay, 1); root.addWidget(shell)
        self._on_category_changed()
        install_form_keyboard_nav(self)

    def _on_category_changed(self) -> None:
        units = UnitService.list_units(str(self.cat_combo.currentData() or "length"))
        self.from_cb.blockSignals(True); self.to_cb.blockSignals(True)
        self.from_cb.clear(); self.to_cb.clear()
        for u in units:
            self.from_cb.addItem(u, u); self.to_cb.addItem(u, u)
        if len(units) > 1:
            self.to_cb.setCurrentIndex(1)
        self.from_cb.blockSignals(False); self.to_cb.blockSignals(False)
        self._recalc()

    def _swap(self) -> None:
        fi, ti = self.from_cb.currentIndex(), self.to_cb.currentIndex()
        self.from_cb.setCurrentIndex(ti); self.to_cb.setCurrentIndex(fi)

    def _recalc(self) -> None:
        cat, fu, tu = str(self.cat_combo.currentData() or "length"), str(self.from_cb.currentData() or ""), str(self.to_cb.currentData() or "")
        try:
            v = float(self.val_ed.text().strip() or 0.0)
            self.result_lbl.setText(bidi_text(f"{v:g} {fu}  =  {UnitService.convert(v, fu, tu, category=cat):g} {tu}"))
        except Exception:
            self.result_lbl.setText("—"); v = None
        while self._list_lay.count():
            it = self._list_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if v is not None:
            for u in UnitService.list_units(cat):
                try:
                    lbl = QLabel(bidi_text(f"• {UnitService.convert(v, fu, u, category=cat):g} {u}"))
                    lbl.setObjectName("MetaLine"); self._list_lay.addWidget(lbl)
                except Exception:
                    pass
        self._list_lay.addStretch(1)
