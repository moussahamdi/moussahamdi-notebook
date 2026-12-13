"""Frameless start-up splash screen with full-bleed emerald-and-gold hero artwork and eased progress bar."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from notebook_app import __release_tag__, __website_display__
from notebook_app.core.config import get_asset_path
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.ui.components.title_bar import apply_brand_logo, load_app_icon, window_is_translucent

SPLASH_SIZE = (640, 488)
SPLASH_HERO_HEIGHT = 348
DEFAULT_MIN_VISIBLE_MS = 1500
DEFAULT_FADE_MS = 240


def _supports_window_opacity() -> bool:
    """True when the active Qt platform plugin supports QWindow::setOpacity()."""
    platform = QGuiApplication.platformName().lower()
    return window_is_translucent() and not platform.startswith("wayland")


class SplashHeroWidget(QFrame):
    """Full-bleed 16:9 hero artwork canvas with rounded top corners and a seamless bottom vignette."""

    def __init__(
        self,
        artwork_path: Path | str | None = None,
        *,
        rounded_top: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("SplashHero")
        self.setFixedHeight(SPLASH_HERO_HEIGHT)
        self._rounded_top = rounded_top
        self._default_pm: QPixmap | None = None
        self._custom_pm: QPixmap | None = None
        if artwork_path:
            p = Path(artwork_path)
            if p.exists():
                pm = QPixmap(str(p))
                if not pm.isNull():
                    self._default_pm = pm

    def apply_config(self, cfg: dict[str, str] | None) -> None:
        self._custom_pm = None
        if cfg and cfg.get("mode") == "custom":
            cp = cfg.get("custom_path", "")
            if cp and Path(cp).exists():
                pm = QPixmap(cp)
                if not pm.isNull():
                    self._custom_pm = pm
        self.update()

    def _clip_path(self, r: QRectF) -> QPainterPath:
        path = QPainterPath()
        if not self._rounded_top:
            path.addRect(r)
            return path
        rad = 15.0
        d = rad * 2.0
        path.moveTo(r.left(), r.bottom())
        path.lineTo(r.left(), r.top() + rad)
        path.arcTo(r.left(), r.top(), d, d, 180.0, -90.0)
        path.lineTo(r.right() - rad, r.top())
        path.arcTo(r.right() - d, r.top(), d, d, 90.0, -90.0)
        path.lineTo(r.right(), r.bottom())
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        r = QRectF(self.rect())
        p.setClipPath(self._clip_path(r))

        pm = self._custom_pm if self._custom_pm is not None else self._default_pm
        if pm is not None and not pm.isNull():
            dpr = max(1.0, float(self.devicePixelRatioF()))
            tw = max(1, int(round(r.width() * dpr)))
            th = max(1, int(round(r.height() * dpr)))
            scaled = pm.scaled(tw, th, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            sx = (scaled.width() - tw) // 2
            sy = (scaled.height() - th) // 2
            cropped = scaled.copy(sx, sy, tw, th)
            cropped.setDevicePixelRatio(dpr)
            p.drawPixmap(0, 0, cropped)
        else:
            grad = QLinearGradient(0, 0, r.width(), r.height())
            grad.setColorAt(0.0, QColor("#117C5E"))
            grad.setColorAt(0.55, QColor("#084D3A"))
            grad.setColorAt(1.0, QColor("#04261D"))
            p.fillRect(r, grad)

        # Seamless bottom fade into the lower #04261D brand dock
        fade_h = 46.0
        fade = QLinearGradient(0, r.bottom() - fade_h, 0, r.bottom())
        fade.setColorAt(0.0, QColor(4, 38, 29, 0))
        fade.setColorAt(0.65, QColor(4, 38, 29, 145))
        fade.setColorAt(1.0, QColor(4, 38, 29, 255))
        p.fillRect(QRectF(r.left(), r.bottom() - fade_h, r.width(), fade_h), fade)
        p.end()


class NotebookSplashScreen(QWidget):
    """Frameless, always-on-top start-up screen with full-bleed artwork and eased progress bar."""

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
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)

        # Full-bleed 16:9 hero artwork with floating release badge
        self.hero = SplashHeroWidget(get_asset_path("splash_cover.png"), rounded_top=translucent)
        if cover_config:
            self.hero.apply_config(cover_config)
        hero_lay = QVBoxLayout(self.hero)
        hero_lay.setContentsMargins(14, 12, 14, 10)
        hero_lay.setSpacing(0)
        badge_row = QHBoxLayout()
        badge_row.addStretch(1)
        self.badge_lbl = QLabel(__release_tag__)
        self.badge_lbl.setObjectName("SplashBadge")
        badge_row.addWidget(self.badge_lbl)
        hero_lay.addLayout(badge_row)
        hero_lay.addStretch(1)
        lay.addWidget(self.hero)

        # Lower emerald-dark brand & progress dock
        dock = QFrame()
        dock.setObjectName("SplashDock")
        dl = QVBoxLayout(dock)
        dl.setContentsMargins(20, 8, 20, 14)
        dl.setSpacing(10)

        brand = QHBoxLayout()
        brand.setSpacing(12)
        mark = QLabel()
        apply_brand_logo(mark, 54, "BrandMarkXL")
        brand.addWidget(mark, 0, Qt.AlignVCenter)

        abs_align = (Qt.AlignRight | Qt.AlignAbsolute) if i18n.is_rtl else (Qt.AlignLeft | Qt.AlignAbsolute)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.title_lbl = QLabel(i18n.t("app_title"))
        self.title_lbl.setObjectName("SplashTitle")
        self.title_lbl.setAlignment(abs_align | Qt.AlignVCenter)
        col.addWidget(self.title_lbl)
        self.tagline_lbl = QLabel(i18n.t("splash_tagline"))
        self.tagline_lbl.setObjectName("SplashTagline")
        self.tagline_lbl.setAlignment(abs_align | Qt.AlignVCenter)
        col.addWidget(self.tagline_lbl)
        brand.addLayout(col, 1)
        dl.addLayout(brand)

        self.progress = QProgressBar()
        self.progress.setObjectName("SplashProgress")
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        dl.addWidget(self.progress)

        foot = QHBoxLayout()
        self.status_lbl = QLabel(i18n.t("splash_step_start"))
        self.status_lbl.setObjectName("SplashStatus")
        self.status_lbl.setAlignment(abs_align | Qt.AlignVCenter)
        foot.addWidget(self.status_lbl, 1)
        self.footer_lbl = QLabel(__website_display__)
        self.footer_lbl.setObjectName("SplashFooter")
        foot.addWidget(self.footer_lbl)
        dl.addLayout(foot)

        lay.addWidget(dock, 1)

        self._closing: bool = False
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
        if self._closed or self._closing:
            return
        self._closing = True
        self._ease.stop()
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
