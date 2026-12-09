"""Keyboard-driven command palette (Ctrl+K)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.ui.components.title_bar import make_window_shell

@dataclass(frozen=True)
class PaletteCommand:
    icon: str
    title: str
    kind: str
    callback: Callable[[], None]


class _KeyRelay(QObject):
    """Lets Up/Down/PageUp/PageDown in the input drive the result list."""

    def __init__(self, dialog: "CommandPaletteDialog"):
        super().__init__(dialog)
        self._dlg = dialog

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.KeyPress and event.key() in (
            Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown,
        ):
            self._dlg.move_selection(event.key())
            return True
        return False


class CommandPaletteDialog(QDialog):
    """Filterable list of commands. After `exec()`, run `chosen()` if it is not None."""

    MAX_ROWS = 60

    def __init__(
        self,
        i18n: I18n,
        commands: list[PaletteCommand],
        on_search: Callable[[str], None] | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self._commands = commands
        self._on_search = on_search
        self._visible: list[PaletteCommand] = []
        self.chosen: Callable[[], None] | None = None

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(580, 440)
        self.setMinimumSize(420, 300)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))
        self.setWindowTitle(i18n.t("palette_title"))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        shell = make_window_shell(self, surface="dialog")
        lay = QVBoxLayout(shell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.input = QLineEdit()
        self.input.setObjectName("PaletteInput")
        self.input.setPlaceholderText(i18n.t("palette_ph"))
        self.input.textChanged.connect(self._refresh)
        self.input.returnPressed.connect(self._run_current)
        self._relay = _KeyRelay(self)
        self.input.installEventFilter(self._relay)
        lay.addWidget(self.input)

        self.list = QListWidget()
        self.list.setObjectName("PaletteList")
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.itemActivated.connect(lambda _item: self._run_current())
        self.list.itemClicked.connect(lambda _item: self._run_current())
        lay.addWidget(self.list, 1)

        self.hint = QLabel(i18n.t("palette_hint"))
        self.hint.setObjectName("PaletteHint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setContentsMargins(0, 8, 0, 10)
        lay.addWidget(self.hint)

        root.addWidget(shell)
        self._refresh()
        self.input.setFocus()

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None:
            top_left = parent.mapToGlobal(parent.rect().topLeft())
            x = top_left.x() + (parent.width() - self.width()) // 2
            y = top_left.y() + max(40, int(parent.height() * 0.14))
            self.move(x, y)

    def visible_commands(self) -> list[PaletteCommand]:
        return list(self._visible)

    def move_selection(self, key: int) -> None:
        count = self.list.count()
        if not count:
            return
        step = {Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_PageUp: -6, Qt.Key_PageDown: 6}.get(key, 0)
        row = max(0, min(count - 1, self.list.currentRow() + step))
        self.list.setCurrentRow(row)

    def _refresh(self) -> None:
        needle = self.input.text().strip().lower()
        self._visible = []
        self.list.clear()

        if needle and self._on_search is not None:
            query = self.input.text().strip()
            self._visible.append(
                PaletteCommand("🔍", self.i18n.t("palette_search_for", q=query), "", lambda q=query: self._on_search(q))
            )
        for cmd in self._commands:
            if not needle or needle in f"{cmd.title} {cmd.kind}".lower():
                self._visible.append(cmd)
            if len(self._visible) >= self.MAX_ROWS:
                break

        for cmd in self._visible:
            suffix = f"    ·  {cmd.kind}" if cmd.kind else ""
            self.list.addItem(QListWidgetItem(f"{cmd.icon}   {cmd.title}{suffix}"))
        if self._visible:
            self.list.setCurrentRow(0)
        else:
            empty = QListWidgetItem(self.i18n.t("palette_no_match"))
            empty.setFlags(Qt.NoItemFlags)
            self.list.addItem(empty)

    def _run_current(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._visible):
            self.chosen = self._visible[row].callback
            self.accept()
