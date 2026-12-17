"""Interactive Satellite / Street / Topographic Map Coordinate Picker dialog."""

from __future__ import annotations

import math
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __version__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.validators import normalize_rectangle_points, parse_copied_coordinates
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import install_form_keyboard_nav
from notebook_app.ui.components.widgets import bidi_text

TILE_SIZE = 256
MIN_ZOOM = 2
MAX_ZOOM = 18
MAX_PIXMAP_CACHE = 400
MAX_TILE_RETRIES = 3
_RETRY_BACKOFF_MS = (600, 1400, 2600)

MAP_LAYERS: dict[str, str] = {
    "satellite": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "street": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "topo": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
}


def lat_lng_to_tile_xy(lat: float, lng: float, zoom: int) -> tuple[float, float]:
    lat_c = max(-85.05112878, min(85.05112878, float(lat)))
    n = 2.0 ** zoom
    x = (float(lng) + 180.0) / 360.0 * n
    lat_rad = math.radians(lat_c)
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def tile_xy_to_lat_lng(x: float, y: float, zoom: int) -> tuple[float, float]:
    n = 2.0 ** zoom
    lng = (x / n) * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y / n))))
    lat = math.degrees(lat_rad)
    return max(-85.05112878, min(85.05112878, lat)), max(-180.0, min(180.0, lng))


class _TileSignalBus(QObject):
    tile_ready = Signal(str, int, int, int, QImage)
    tile_failed = Signal(str, int, int, int, bool)


class _TileDownloadTask(QRunnable):
    def __init__(
        self,
        layer: str,
        z: int,
        x: int,
        y: int,
        cache_path: Path,
        bus: _TileSignalBus,
        should_abort=None,
    ):
        super().__init__()
        self.layer = layer
        self.z = z
        self.x = x
        self.y = y
        self.cache_path = cache_path
        self.bus = bus
        self._should_abort = should_abort

    def _emit_failed(self, permanent: bool) -> None:
        try:
            self.bus.tile_failed.emit(self.layer, self.z, self.x, self.y, permanent)
        except RuntimeError:
            pass

    def _emit_ready(self, img: QImage) -> None:
        try:
            self.bus.tile_ready.emit(self.layer, self.z, self.x, self.y, img)
        except RuntimeError:
            pass

    def run(self) -> None:
        if self._should_abort is not None and self._should_abort():
            self._emit_failed(False)
            return

        url_tpl = MAP_LAYERS.get(self.layer, MAP_LAYERS["satellite"])
        url = url_tpl.format(z=self.z, x=self.x, y=self.y)
        tmp_path: Path | None = None
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": f"MOUSSAHAMDI-Notebook/{__version__} (https://www.moussahamdi.com)",
                    "Accept": "image/png,image/jpeg,image/webp,image/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                status = getattr(resp, "status", 200)
                if status != 200:
                    self._emit_failed(status in (400, 404, 410))
                    return
                data = resp.read()

            if self._should_abort():
                return
            if not data:
                self._emit_failed(False)
                return

            img = QImage.fromData(data)
            if img.isNull() or img.width() <= 0 or img.height() <= 0:
                self._emit_failed(False)
                return

            # Atomic write so paintEvent never reads a partially written tile file;
            # disk-cache errors (e.g. Windows file locks) must not discard the valid in-memory image.
            try:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = self.cache_path.with_name(f".{self.cache_path.name}.{threading.get_ident()}.tmp")
                tmp_path.write_bytes(data)
                os.replace(tmp_path, self.cache_path)
                tmp_path = None
            except OSError:
                pass

            self._emit_ready(img)
        except urllib.error.HTTPError as exc:
            self._emit_failed(exc.code in (400, 404, 410))
        except Exception:
            self._emit_failed(False)
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass


_SHARED_TILE_POOL: QThreadPool | None = None


def _get_tile_pool() -> QThreadPool:
    global _SHARED_TILE_POOL
    if _SHARED_TILE_POOL is None:
        pool = QThreadPool()
        pool.setMaxThreadCount(6)
        _SHARED_TILE_POOL = pool
    return _SHARED_TILE_POOL


class SatelliteTileMapWidget(QFrame):
    """Interactive native tile map widget with Satellite/Street/Topo layers, pan, zoom & vertex picking."""

    points_changed = Signal(list)
    cursor_moved = Signal(float, float)

    def __init__(
        self,
        tiles_dir: Path,
        geometry_type: str = "point",
        initial_points: list[dict[str, Any]] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.tiles_dir = tiles_dir
        self.geometry_type = geometry_type
        self.layer: str = "satellite"
        self.points: list[dict[str, Any]] = [dict(p) for p in (initial_points or [])]

        if self.points:
            self.center_lat = sum(float(p["latitude"]) for p in self.points) / len(self.points)
            self.center_lng = sum(float(p["longitude"]) for p in self.points) / len(self.points)
            self.zoom = 15
        else:
            self.center_lat = 29.9602
            self.center_lng = 31.2569
            self.zoom = 13

        self._pixmap_cache: dict[tuple[str, int, int, int], QPixmap] = {}
        self._inflight: set[tuple[str, int, int, int]] = set()
        self._retry_counts: dict[tuple[str, int, int, int], int] = {}
        self._retry_pending: set[tuple[str, int, int, int]] = set()
        self._missing_tiles: set[tuple[str, int, int, int]] = set()
        self._closed = False
        self._view_epoch = 0

        self._pool = _get_tile_pool()
        self._bus = _TileSignalBus(self)
        self._bus.tile_ready.connect(self._on_tile_ready)
        self._bus.tile_failed.connect(self._on_tile_failed)

        self._dragging = False
        self._drag_moved = False
        self._last_pos = QPoint()

        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setMinimumHeight(340)
        self.setCursor(Qt.CrossCursor)

    def shutdown(self) -> None:
        """Cancel queued tile requests before the dialog closes."""
        self._closed = True
        self._view_epoch += 1
        self._pool.clear()
        self._inflight.clear()
        self._retry_pending.clear()

    def _reset_queue_for_view_change(self) -> None:
        """Drop unstarted tasks from previous zoom/layer so current center tiles load immediately."""
        self._view_epoch += 1
        self._pool.clear()
        self._inflight.clear()
        self._retry_pending.clear()
        self._retry_counts.clear()

    def set_layer(self, layer: str) -> None:
        if layer in MAP_LAYERS and layer != self.layer:
            self.layer = layer
            self._reset_queue_for_view_change()
            self.update()

    def set_zoom(self, new_zoom: int) -> None:
        clamped = max(MIN_ZOOM, min(MAX_ZOOM, int(new_zoom)))
        if clamped != self.zoom:
            self.zoom = clamped
            self._reset_queue_for_view_change()
            self.update()

    def center_on(self, lat: float, lng: float, zoom: int | None = None) -> None:
        self.center_lat = max(-85.05112878, min(85.05112878, float(lat)))
        self.center_lng = max(-180.0, min(180.0, float(lng)))
        if zoom is not None:
            clamped = max(MIN_ZOOM, min(MAX_ZOOM, int(zoom)))
            if clamped != self.zoom:
                self.zoom = clamped
                self._reset_queue_for_view_change()
        self.update()

    def set_points(self, pts: list[dict[str, Any]], recenter: bool = True) -> None:
        self.points = [dict(p) for p in pts]
        if self.geometry_type == "point" and len(self.points) > 1:
            self.points = self.points[:1]
        if recenter and self.points:
            clat = sum(float(p["latitude"]) for p in self.points) / len(self.points)
            clng = sum(float(p["longitude"]) for p in self.points) / len(self.points)
            self.center_on(clat, clng, zoom=max(self.zoom, 15))
        self.points_changed.emit(self.points)
        self.update()

    def undo_point(self) -> None:
        if self.points:
            self.points.pop()
            self.points_changed.emit(self.points)
            self.update()

    def clear_points(self) -> None:
        self.points.clear()
        self.points_changed.emit(self.points)
        self.update()

    def _screen_to_lat_lng(self, pos: QPointF) -> tuple[float, float]:
        cx, cy = lat_lng_to_tile_xy(self.center_lat, self.center_lng, self.zoom)
        dx_tiles = (pos.x() - self.width() / 2.0) / TILE_SIZE
        dy_tiles = (pos.y() - self.height() / 2.0) / TILE_SIZE
        return tile_xy_to_lat_lng(cx + dx_tiles, cy + dy_tiles, self.zoom)

    def _lat_lng_to_screen(self, lat: float, lng: float) -> QPointF:
        cx, cy = lat_lng_to_tile_xy(self.center_lat, self.center_lng, self.zoom)
        px, py = lat_lng_to_tile_xy(lat, lng, self.zoom)
        sx = self.width() / 2.0 + (px - cx) * TILE_SIZE
        sy = self.height() / 2.0 + (py - cy) * TILE_SIZE
        return QPointF(sx, sy)

    def _cache_put(self, key: tuple[str, int, int, int], pm: QPixmap) -> None:
        if key in self._pixmap_cache:
            del self._pixmap_cache[key]
        self._pixmap_cache[key] = pm
        while len(self._pixmap_cache) > MAX_PIXMAP_CACHE:
            oldest = next(iter(self._pixmap_cache))
            del self._pixmap_cache[oldest]

    def _tile_cache_file(self, layer: str, z: int, x_wrap: int, y: int) -> Path:
        return self.tiles_dir / layer / str(z) / str(x_wrap) / f"{y}.tile"

    def _load_cached_pixmap(self, layer: str, z: int, x_wrap: int, y: int) -> QPixmap | None:
        key = (layer, z, x_wrap, y)
        pm = self._pixmap_cache.get(key)
        if pm is not None:
            return pm

        cache_file = self._tile_cache_file(layer, z, x_wrap, y)
        if cache_file.exists():
            pm = QPixmap(str(cache_file))
            if not pm.isNull() and pm.width() > 0 and pm.height() > 0:
                self._cache_put(key, pm)
                return pm
            # Self-heal corrupt or truncated cached tile files from previous runs
            try:
                cache_file.unlink(missing_ok=True)
            except OSError:
                pass
        return None

    def _request_tile(self, layer: str, z: int, x_wrap: int, y: int) -> None:
        if self._closed:
            return
        key = (layer, z, x_wrap, y)
        if key in self._inflight or key in self._retry_pending or key in self._missing_tiles:
            return
        cache_file = self._tile_cache_file(layer, z, x_wrap, y)
        epoch = self._view_epoch
        self._inflight.add(key)
        task = _TileDownloadTask(
            layer,
            z,
            x_wrap,
            y,
            cache_file,
            self._bus,
            should_abort=lambda e=epoch: self._closed or self._view_epoch != e,
        )
        self._pool.start(task)

    def _find_parent_tile(self, z: int, x_wrap: int, y: int) -> tuple[QPixmap, QRectF] | None:
        """Find the nearest cached lower-zoom parent tile so missing/loading tiles never show black boxes."""
        max_steps = min(5, z - MIN_ZOOM)
        for dz in range(1, max_steps + 1):
            pz = z - dz
            scale = 1 << dz
            px = x_wrap >> dz
            py = y >> dz
            pm = self._load_cached_pixmap(self.layer, pz, px, py)
            if pm is not None:
                sub_w = pm.width() / scale
                sub_h = pm.height() / scale
                rx = (x_wrap - (px << dz)) * sub_w
                ry = (y - (py << dz)) * sub_h
                return pm, QRectF(rx, ry, sub_w, sub_h)
        return None

    def _get_tile_pixmap(self, z: int, x: int, y: int, schedule_download: bool = True) -> QPixmap | None:
        n = 1 << z
        if y < 0 or y >= n:
            return None
        x_wrap = x % n
        pm = self._load_cached_pixmap(self.layer, z, x_wrap, y)
        if pm is not None:
            return pm
        if schedule_download:
            self._request_tile(self.layer, z, x_wrap, y)
        return None

    def _on_tile_ready(self, layer: str, z: int, x: int, y: int, img: QImage) -> None:
        key = (layer, z, x, y)
        self._inflight.discard(key)
        self._retry_counts.pop(key, None)
        self._retry_pending.discard(key)
        if self._closed or img.isNull():
            return
        pm = QPixmap.fromImage(img)
        if not pm.isNull():
            self._cache_put(key, pm)
            self.update()

    def _on_tile_failed(self, layer: str, z: int, x: int, y: int, permanent: bool) -> None:
        key = (layer, z, x, y)
        self._inflight.discard(key)
        if self._closed:
            return
        if permanent:
            self._missing_tiles.add(key)
            # If high-zoom imagery doesn't exist for this tile, ensure its parent tile is fetched for overzoom
            if z > MIN_ZOOM and layer == self.layer:
                pz, px, py = z - 1, x >> 1, y >> 1
                if self._load_cached_pixmap(layer, pz, px, py) is None:
                    self._request_tile(layer, pz, px, py)
            self.update()
            return

        # Transient failure (timeout / throttling / connection reset): retry with short backoff
        if layer != self.layer or z != self.zoom:
            return
        attempts = self._retry_counts.get(key, 0)
        if attempts >= MAX_TILE_RETRIES:
            return
        self._retry_counts[key] = attempts + 1
        self._retry_pending.add(key)
        delay_ms = _RETRY_BACKOFF_MS[min(attempts, len(_RETRY_BACKOFF_MS) - 1)]

        def _retry(k=key) -> None:
            self._retry_pending.discard(k)
            if self._closed or k[0] != self.layer or k[1] != self.zoom:
                return
            self._request_tile(*k)

        QTimer.singleShot(delay_ms, self, _retry)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()

        rounded = QPainterPath()
        rounded.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 12, 12)
        painter.setClipPath(rounded)
        painter.fillRect(0, 0, w, h, QColor("#182520"))

        cx, cy = lat_lng_to_tile_xy(self.center_lat, self.center_lng, self.zoom)
        top_left_tx = cx - (w / 2.0) / TILE_SIZE
        top_left_ty = cy - (h / 2.0) / TILE_SIZE
        x0 = math.floor(top_left_tx)
        y0 = math.floor(top_left_ty)
        x1 = math.ceil(top_left_tx + w / TILE_SIZE)
        y1 = math.ceil(top_left_ty + h / TILE_SIZE)

        # Draw visible tiles seamlessly and schedule missing downloads center-first
        grid_pen = QPen(QColor(255, 255, 255, 26), 1)
        missing_visible: list[tuple[float, int, int]] = []
        n = 1 << self.zoom
        for tx in range(x0, x1 + 1):
            sx0 = int(math.floor((tx - top_left_tx) * TILE_SIZE))
            sx1 = int(math.floor((tx + 1 - top_left_tx) * TILE_SIZE))
            tile_w = sx1 - sx0
            for ty in range(y0, y1 + 1):
                if ty < 0 or ty >= n:
                    continue
                sy0 = int(math.floor((ty - top_left_ty) * TILE_SIZE))
                sy1 = int(math.floor((ty + 1 - top_left_ty) * TILE_SIZE))
                tile_h = sy1 - sy0
                dest = QRectF(sx0, sy0, tile_w, tile_h)
                x_wrap = tx % n
                pm = self._get_tile_pixmap(self.zoom, tx, ty, schedule_download=False)
                if pm is not None:
                    painter.drawPixmap(dest, pm, QRectF(0, 0, pm.width(), pm.height()))
                else:
                    parent_hit = self._find_parent_tile(self.zoom, x_wrap, ty)
                    if parent_hit is not None:
                        ppm, src_rect = parent_hit
                        painter.drawPixmap(dest, ppm, src_rect)
                    else:
                        painter.setPen(grid_pen)
                        painter.drawRect(sx0, sy0, tile_w, tile_h)
                    dist2 = (tx + 0.5 - cx) ** 2 + (ty + 0.5 - cy) ** 2
                    missing_visible.append((dist2, x_wrap, ty))

        missing_visible.sort(key=lambda item: item[0])
        for _, x_wrap, ty in missing_visible:
            self._request_tile(self.layer, self.zoom, x_wrap, ty)

        draw_pts = normalize_rectangle_points(self.points) if self.geometry_type == "rectangle" else self.points
        screen_pts = [self._lat_lng_to_screen(float(p["latitude"]), float(p["longitude"])) for p in draw_pts]

        if screen_pts:
            accent = QColor("#34D3A0")
            painter.setPen(QPen(accent, 2.6))
            if self.geometry_type in ("rectangle", "polygon") and len(screen_pts) >= 3:
                fill_c = QColor(52, 211, 160, 72)
                painter.setBrush(QBrush(fill_c))
                painter.drawPolygon(QPolygonF(screen_pts))
            elif self.geometry_type == "path" and len(screen_pts) >= 2:
                for i in range(len(screen_pts) - 1):
                    painter.drawLine(screen_pts[i], screen_pts[i + 1])

            raw_screen = [self._lat_lng_to_screen(float(p["latitude"]), float(p["longitude"])) for p in self.points]
            painter.setPen(QPen(QColor("#12231B"), 1.6))
            painter.setBrush(QBrush(QColor("#F5B63F")))
            for idx, sp in enumerate(raw_screen, start=1):
                painter.drawEllipse(sp, 6, 6)
                painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
                painter.drawText(int(sp.x() + 7), int(sp.y() - 4), f"#{idx}")
                painter.setPen(QPen(QColor("#12231B"), 1.6))

        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 46), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 12, 12)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._drag_moved = False
            self._last_pos = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        lat, lng = self._screen_to_lat_lng(event.position())
        self.cursor_moved.emit(lat, lng)
        if self._dragging and (event.buttons() & Qt.LeftButton):
            cur = event.position().toPoint()
            delta = cur - self._last_pos
            if abs(delta.x()) > 3 or abs(delta.y()) > 3:
                self._drag_moved = True
            if self._drag_moved:
                cx, cy = lat_lng_to_tile_xy(self.center_lat, self.center_lng, self.zoom)
                new_lat, new_lng = tile_xy_to_lat_lng(cx - delta.x() / TILE_SIZE, cy - delta.y() / TILE_SIZE, self.zoom)
                self.center_lat, self.center_lng = new_lat, new_lng
                self._last_pos = cur
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self._dragging:
            was_drag = self._drag_moved
            self._dragging = False
            self._drag_moved = False
            if not was_drag:
                lat, lng = self._screen_to_lat_lng(event.position())
                new_pt = {"latitude": round(lat, 6), "longitude": round(lng, 6), "label": ""}
                if self.geometry_type == "point":
                    self.points = [new_pt]
                else:
                    self.points.append(new_pt)
                self.points_changed.emit(self.points)
                self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta > 0:
            self.set_zoom(self.zoom + 1)
        elif delta < 0:
            self.set_zoom(self.zoom - 1)
        event.accept()


class SatelliteMapPickerDialog(QDialog):
    """Modal Satellite Map Picker dialog for choosing Point / Path / Rectangle / Polygon coordinates."""

    def __init__(
        self,
        i18n: I18n,
        tiles_dir: Path,
        geometry_type: str = "point",
        initial_points: list[dict[str, Any]] | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.geometry_type = geometry_type
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(720, 660)
        self.setMinimumSize(480, 520)

        direction = Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)
        slay.setSpacing(0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("map_picker_title"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(4)

        self.layer_combo = QComboBox()
        self.layer_combo.setFixedHeight(34)
        self.layer_combo.addItem(i18n.t("map_layer_satellite"), "satellite")
        self.layer_combo.addItem(i18n.t("map_layer_street"), "street")
        self.layer_combo.addItem(i18n.t("map_layer_topo"), "topo")
        self.layer_combo.currentIndexChanged.connect(self._on_layer_changed)
        top_bar.addWidget(self.layer_combo, 1)

        btn_zin = QPushButton("+")
        btn_zin.setObjectName("SecondaryBtn")
        btn_zin.setFixedSize(34, 34)
        btn_zin.setCursor(Qt.PointingHandCursor)
        btn_zin.clicked.connect(lambda: self.map_widget.set_zoom(self.map_widget.zoom + 1))
        top_bar.addWidget(btn_zin)

        btn_zout = QPushButton("−")
        btn_zout.setObjectName("SecondaryBtn")
        btn_zout.setFixedSize(34, 34)
        btn_zout.setCursor(Qt.PointingHandCursor)
        btn_zout.clicked.connect(lambda: self.map_widget.set_zoom(self.map_widget.zoom - 1))
        top_bar.addWidget(btn_zout)

        btn_paste = QPushButton(i18n.t("btn_paste_coords_short"))
        btn_paste.setObjectName("SecondaryBtn")
        btn_paste.setFixedHeight(34)
        btn_paste.setCursor(Qt.PointingHandCursor)
        btn_paste.clicked.connect(self._on_paste_clipboard)
        top_bar.addWidget(btn_paste)

        lay.addLayout(top_bar)

        hint = QLabel(i18n.t("map_picker_hint"))
        hint.setWordWrap(True)
        hint.setObjectName("FieldLabel")
        lay.addWidget(hint)

        self.map_widget = SatelliteTileMapWidget(
            tiles_dir=tiles_dir,
            geometry_type=geometry_type,
            initial_points=initial_points,
            parent=shell,
        )
        self.map_widget.cursor_moved.connect(self._on_cursor_moved)
        self.map_widget.points_changed.connect(self._on_points_changed)
        lay.addWidget(self.map_widget, 1)

        info_row = QHBoxLayout()
        info_row.setSpacing(6)
        self.cursor_lbl = QLabel("Lat: — , Lng: —")
        self.cursor_lbl.setObjectName("StatusText")
        info_row.addWidget(self.cursor_lbl, 1)

        self.pts_count_lbl = QLabel("")
        self.pts_count_lbl.setObjectName("StickyTagChip")
        info_row.addWidget(self.pts_count_lbl)
        lay.addLayout(info_row)

        btns = QHBoxLayout()
        btns.setSpacing(5)

        btn_undo = QPushButton(i18n.t("btn_map_undo"))
        btn_undo.setObjectName("SecondaryBtn")
        btn_undo.setCursor(Qt.PointingHandCursor)
        btn_undo.clicked.connect(self.map_widget.undo_point)
        btns.addWidget(btn_undo)

        btn_clear = QPushButton(i18n.t("btn_map_clear"))
        btn_clear.setObjectName("DangerBtn")
        btn_clear.setCursor(Qt.PointingHandCursor)
        btn_clear.clicked.connect(self.map_widget.clear_points)
        btns.addWidget(btn_clear)

        btns.addStretch(1)

        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btn_ok = QPushButton(i18n.t("btn_save"))
        btn_ok.setCursor(Qt.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)

        lay.addLayout(btns)
        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self._on_points_changed(self.map_widget.points)
        install_form_keyboard_nav(self)

    def _on_layer_changed(self, idx: int) -> None:
        layer = str(self.layer_combo.itemData(idx) or "satellite")
        self.map_widget.set_layer(layer)

    def _on_cursor_moved(self, lat: float, lng: float) -> None:
        self.cursor_lbl.setText(bidi_text(f"Lat: {lat:.6f}  •  Lng: {lng:.6f}  (Z{self.map_widget.zoom})"))

    def _on_points_changed(self, pts: list[dict[str, Any]]) -> None:
        self.pts_count_lbl.setText(self.i18n.t("map_points_selected", count=len(pts)))

    def _on_paste_clipboard(self) -> None:
        cb = QApplication.clipboard()
        raw = cb.text() if cb is not None else ""
        parsed = parse_copied_coordinates(raw)
        if not parsed:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_paste_no_coords"))
            return
        if self.geometry_type == "point":
            self.map_widget.set_points([parsed[0]], recenter=True)
        else:
            merged = list(self.map_widget.points) + parsed
            self.map_widget.set_points(merged, recenter=True)

    def get_points(self) -> list[dict[str, Any]]:
        return [dict(p) for p in self.map_widget.points]

    def done(self, result: int) -> None:
        self.map_widget.shutdown()
        super().done(result)

    def closeEvent(self, event) -> None:
        self.map_widget.shutdown()
        super().closeEvent(event)
