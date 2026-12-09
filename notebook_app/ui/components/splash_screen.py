"""Frameless start-up splash screen with eased progress bar."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from notebook_app import __release_tag__, __website_display__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.ui.components.title_bar import apply_brand_logo, load_app_icon, window_is_translucent
from notebook_app.ui.components.widgets import CoverBannerWidget

SPLASH_SIZE = (600, 372)
DEFAULT_MIN_VISIBLE_MS = 1500
DEFAULT_FADE_MS = 240


def _supports_window_opacity() -> bool:
    """True when the active Qt platform plugin supports QWindow::setOpacity()."""
    platform = QGuiApplication.platformName().lower()
    return window_is_translucent() and not platform.startswith("wayland")


class NotebookSplashScreen(QWidget):
    """Frameless, always-on-top start-up screen with a progress bar."""

    def __init__(
        self,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        cover_config: dict[str, str] | None = None,
    ):
        super().__init__(None)
        self.i18n = i18n
        self._target = 0.0
        self._shown = 0.0
        self._finishing = False
        self._min_visible_ms = DEFAULT_MIN_VISIBLE_MS
        self._fade_ms = DEFAULT_FADE_MS
        self._window_to_show: QWidget | None = None
        self._closed = False
        self._clock = QElapsedTimer()

        translucent = window_is_translucent()
        self.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_TranslucentBackground, translucent)
        self.setObjectName("NbSplash" if translucent else "NbSplashSolid")
        self.setWindowTitle(i18n.t("app_title"))
        icon = load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setFixedSize(*SPLASH_SIZE)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("SplashCard")
        card.setProperty("chrome", "round" if translucent else "solid")
        self.card = card
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 18, 18, 14)
        lay.setSpacing(14)

        self.hero = CoverBannerWidget()
        self.hero.setFixedHeight(128)
        if cover_config:
            self.hero.apply_config(cover_config)
        lay.addWidget(self.hero)

        brand = QHBoxLayout()
        brand.setSpacing(14)
        mark = QLabel()
        apply_brand_logo(mark, 60, "BrandMarkXL")
        brand.addWidget(mark)

        col = QVBoxLayout()
        col.setSpacing(1)
        self.title_lbl = QLabel(i18n.t("app_title"))
        self.title_lbl.setObjectName("SplashTitle")
        col.addWidget(self.title_lbl)
        self.tagline_lbl = QLabel(i18n.t("splash_tagline"))
        self.tagline_lbl.setObjectName("SplashTagline")
        col.addWidget(self.tagline_lbl)
        brand.addLayout(col, 1)

        self.badge_lbl = QLabel(__release_tag__)
        self.badge_lbl.setObjectName("TitleBarBadge")
        brand.addWidget(self.badge_lbl, 0, Qt.AlignTop)
        lay.addLayout(brand)

        lay.addStretch(1)

        self.progress = QProgressBar()
        self.progress.setObjectName("SplashProgress")
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        lay.addWidget(self.progress)

        foot = QHBoxLayout()
        self.status_lbl = QLabel(i18n.t("splash_step_start"))
        self.status_lbl.setObjectName("SplashStatus")
        foot.addWidget(self.status_lbl, 1)
        self.footer_lbl = QLabel(__website_display__)
        self.footer_lbl.setObjectName("SplashFooter")
        foot.addWidget(self.footer_lbl)
        lay.addLayout(foot)

        self._ease = QTimer(self)
        self._ease.setInterval(16)
        self._ease.timeout.connect(self._tick)

    # ------------------------------------------------------------------
    @property
    def displayed_progress(self) -> float:
        """Currently drawn progress, 0–100."""
        return self._shown

    @property
    def target_progress(self) -> float:
        return self._target

    @property
    def is_closed(self) -> bool:
        return self._closed

    def present(self) -> None:
        """Center on the screen, show and paint immediately (call before any heavy work)."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)
        self._clock.start()
        self.show()
        self._ease.start()
        self.repaint()
        QApplication.processEvents()

    def set_progress(self, percent: float, message_key: str | None = None) -> None:
        """Move the target forward (never backwards) and optionally change the status text."""
        self._target = max(self._target, min(100.0, float(percent)))
        if message_key:
            self.status_lbl.setText(self.i18n.t(message_key))
        QApplication.processEvents()

    def finish(
        self,
        window: QWidget | None = None,
        min_visible_ms: int = DEFAULT_MIN_VISIBLE_MS,
        fade_ms: int = DEFAULT_FADE_MS,
    ) -> None:
        """Fill the bar, wait out the minimum time, reveal `window` and fade the splash away."""
        self._window_to_show = window
        self._min_visible_ms = max(0, int(min_visible_ms))
        self._fade_ms = max(0, int(fade_ms))
        self._finishing = True
        self.status_lbl.setText(self.i18n.t("splash_step_ready"))
        self._target = 100.0
        if self._min_visible_ms == 0:
            self._shown = 100.0
            self.progress.setValue(1000)
            self._begin_close()
        elif not self._ease.isActive():
            self._ease.start()

    # ------------------------------------------------------------------
    def _tick(self) -> None:
        gap = self._target - self._shown
        if gap > 0.02:
            self._shown += max(gap * 0.14, 0.06)
            self._shown = min(self._shown, self._target)
            self.progress.setValue(int(self._shown * 10))
        if self._finishing and self._shown >= 99.9:
            waited = self._clock.elapsed() if self._clock.isValid() else self._min_visible_ms
            if waited >= self._min_visible_ms:
                self._ease.stop()
                self._begin_close()

    def _begin_close(self) -> None:
        if self._closed:
            return
        win = self._window_to_show
        if win is not None:
            win.show()
            win.raise_()
            win.activateWindow()
        if self._fade_ms <= 0 or not _supports_window_opacity():
            self._finalize()
            return
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(self._fade_ms)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self._finalize)
        self._anim.start()

    def _finalize(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._ease.stop()
        anim = getattr(self, "_anim", None)
        if anim is not None:
            anim.stop()
        self.hide()
        self.close()
        self.deleteLater()
