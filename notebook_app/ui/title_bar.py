"""
Standalone Smart Notebook — Classic Messenger RTL/LTR Custom Window Title Bar (`ui/title_bar.py`)
Supports:
  - True Arabic RTL (Title RIGHT -> Controls LEFT) and LTR mirroring (Title LEFT -> Controls RIGHT).
  - Always-on-Top (`📌`) toggle button for classic Messenger companion behavior.
  - Native Windows drag & Aero Snap via `windowHandle().startSystemMove()`, plus double-click maximize.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class MessengerTitleBar(QFrame):
    """Colored classic-Messenger header bar with RTL/LTR mirroring & Always-on-Top toggle."""

    ontop_toggled = Signal(bool)

    def __init__(
        self,
        host_window: QWidget,
        show_max_min: bool = True,
        show_ontop: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent or host_window)
        self._host = host_window
        self._drag_offset: QPoint | None = None
        self.setObjectName("WindowTitleBar")
        self.setFixedHeight(38)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(5)

        self.icon_lbl = QLabel("📝")
        self.icon_lbl.setObjectName("TitleBarIcon")
        lay.addWidget(self.icon_lbl)

        self.title_lbl = QLabel("")
        self.title_lbl.setObjectName("TitleBarText")
        lay.addWidget(self.title_lbl)

        self.badge_lbl = QLabel("")
        self.badge_lbl.setObjectName("TitleBarBadge")
        self.badge_lbl.setVisible(False)
        lay.addWidget(self.badge_lbl, 0, Qt.AlignVCenter)

        lay.addStretch(1)

        self.btn_ontop: QPushButton | None = None
        if show_ontop:
            self.btn_ontop = QPushButton("📌")
            self.btn_ontop.setObjectName("WinCtrlBtn")
            self.btn_ontop.setCheckable(True)
            self.btn_ontop.setFixedSize(28, 28)
            self.btn_ontop.setCursor(Qt.PointingHandCursor)
            self.btn_ontop.toggled.connect(self._on_ontop_changed)
            lay.addWidget(self.btn_ontop)

        self.btn_min: QPushButton | None = None
        self.btn_max: QPushButton | None = None
        if show_max_min:
            self.btn_min = QPushButton("─")
            self.btn_min.setObjectName("WinCtrlBtn")
            self.btn_min.setFixedSize(28, 28)
            self.btn_min.setCursor(Qt.PointingHandCursor)
            self.btn_min.clicked.connect(self._host.showMinimized)
            lay.addWidget(self.btn_min)

            self.btn_max = QPushButton("☐")
            self.btn_max.setObjectName("WinCtrlBtn")
            self.btn_max.setFixedSize(28, 28)
            self.btn_max.setCursor(Qt.PointingHandCursor)
            self.btn_max.clicked.connect(self.toggle_maximize)
            lay.addWidget(self.btn_max)

        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("WinCloseBtn")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self._host.close)
        lay.addWidget(self.btn_close)

    def _on_ontop_changed(self, checked: bool) -> None:
        if self.btn_ontop is not None:
            self.btn_ontop.setProperty("active", "true" if checked else "false")
            self.btn_ontop.style().unpolish(self.btn_ontop)
            self.btn_ontop.style().polish(self.btn_ontop)
        self.ontop_toggled.emit(checked)

    def set_ontop_checked(self, checked: bool) -> None:
        if self.btn_ontop is not None:
            self.btn_ontop.blockSignals(True)
            self.btn_ontop.setChecked(checked)
            self.btn_ontop.setProperty("active", "true" if checked else "false")
            self.btn_ontop.style().unpolish(self.btn_ontop)
            self.btn_ontop.style().polish(self.btn_ontop)
            self.btn_ontop.blockSignals(False)

    def set_title(self, text: str, badge: str = "") -> None:
        self.title_lbl.setText(text)
        self.badge_lbl.setText(badge)
        self.badge_lbl.setVisible(bool(badge))

    def apply_direction(
        self,
        is_rtl: bool,
        min_tip: str = "",
        max_tip: str = "",
        close_tip: str = "",
        ontop_tip: str = "",
    ) -> None:
        direction = Qt.RightToLeft if is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        self.title_lbl.setAlignment(
            (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignVCenter
        )
        if self.btn_ontop:
            self.btn_ontop.setToolTip(ontop_tip)
        if self.btn_min:
            self.btn_min.setToolTip(min_tip)
        if self.btn_max:
            self.btn_max.setToolTip(max_tip)
        self.btn_close.setToolTip(close_tip)

    def toggle_maximize(self) -> None:
        if self._host.isMaximized():
            self._host.showNormal()
            if self.btn_max:
                self.btn_max.setText("☐")
        else:
            self._host.showMaximized()
            if self.btn_max:
                self.btn_max.setText("❐")

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.btn_max is not None:
            self.toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            wh = self._host.windowHandle()
            if wh is not None and wh.startSystemMove():
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self._host.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            if self._host.isMaximized():
                self.toggle_maximize()
            self._host.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
