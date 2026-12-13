"""Vector engineering sketchpad supporting mouse, pen, and multi-touch (HP AIO / Windows touchscreens)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTabletEvent,
    QTouchEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QFrame, QWidget

from notebook_app.services.validators import compute_engineering_metrics


class TouchSketchCanvas(QFrame):
    """Vector engineering sketchpad supporting mouse, pen (tablet), and multi-touch (HP AIO / Windows touchscreens)."""

    metrics_changed = Signal(dict)

    def __init__(self, interactive: bool = True, pixels_per_unit: float = 40.0, depth_or_height: float = 0.0, shape_3d: str = "prism", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SketchCanvas")
        self.interactive = interactive
        self.tool = "rect"
        self.stroke_color = "#0A7456"
        self.stroke_width = 2.4
        self.show_grid = True
        self.snap_to_grid = True
        self.grid_step = 20.0
        self.pixels_per_unit = max(1.0, float(pixels_per_unit))
        self.depth_or_height = max(0.0, float(depth_or_height))
        self.shape_3d = shape_3d or "prism"
        self.zoom = 1.0
        self.pan = QPointF(0.0, 0.0)
        self.shapes: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self._active_pts: list[list[float]] = []
        self._drawing = False
        self._last_pinch_dist: float | None = None
        self._last_pinch_center: QPointF | None = None
        self.setMinimumHeight(240 if interactive else 200)
        if interactive:
            self.setAttribute(Qt.WA_AcceptTouchEvents, True)
            self.setCursor(Qt.CrossCursor)
            self.setMouseTracking(True)

    def set_tool(self, tool: str) -> None:
        if self.tool == "polygon" and len(self._active_pts) >= 3:
            self._commit_shape("polygon", self._active_pts)
        self._active_pts, self._drawing, self.tool = [], False, tool
        self.update()

    def set_scale_params(self, pixels_per_unit: float, depth_or_height: float, shape_3d: str) -> None:
        self.pixels_per_unit = max(1.0, float(pixels_per_unit or 40.0))
        self.depth_or_height = max(0.0, float(depth_or_height or 0.0))
        self.shape_3d = shape_3d or "prism"
        self._emit_metrics()
        self.update()

    def set_sketch_dict(self, sketch: dict[str, Any] | None) -> None:
        self.shapes = [dict(s) for s in ((sketch or {}).get("shapes") or [])]
        self._redo_stack.clear()
        self._active_pts = []
        self._emit_metrics()
        self.update()

    def commit_active(self) -> None:
        """Finalize any in-progress polygon with 3+ vertices."""
        if self.tool == "polygon" and len(self._active_pts) >= 3:
            self._commit_shape("polygon", self._active_pts)
            self._active_pts = []
            self.update()

    def get_sketch_dict(self) -> dict[str, Any]:
        self.commit_active()
        return {"shapes": [dict(s) for s in self.shapes]}

    def undo(self) -> None:
        if self._active_pts:
            self._active_pts.clear(); self._drawing = False
        elif self.shapes:
            self._redo_stack.append(self.shapes.pop())
        self._emit_metrics(); self.update()

    def redo(self) -> None:
        if self._redo_stack:
            self.shapes.append(self._redo_stack.pop())
            self._emit_metrics(); self.update()

    def clear_shapes(self) -> None:
        self.shapes.clear(); self._redo_stack.clear(); self._active_pts.clear(); self._drawing = False
        self._emit_metrics(); self.update()

    def export_png(self, filepath: str | Path) -> bool:
        pm = QPixmap(self.size())
        pm.fill(QColor("#FFFFFF"))
        self.render(pm)
        return pm.save(str(filepath), "PNG")

    def current_metrics(self) -> dict[str, float]:
        return compute_engineering_metrics({"shapes": self.shapes}, pixels_per_unit=self.pixels_per_unit, depth_or_height=self.depth_or_height, shape_3d=self.shape_3d)

    def _emit_metrics(self) -> None:
        self.metrics_changed.emit(self.current_metrics())

    def _screen_to_world(self, pos: QPointF) -> tuple[float, float]:
        wx = (pos.x() - self.pan.x()) / max(0.1, self.zoom)
        wy = (pos.y() - self.pan.y()) / max(0.1, self.zoom)
        if self.snap_to_grid and self.tool != "freehand":
            wx = round(wx / self.grid_step) * self.grid_step
            wy = round(wy / self.grid_step) * self.grid_step
        return round(wx, 2), round(wy, 2)

    def _world_to_screen(self, wx: float, wy: float) -> QPointF:
        return QPointF(wx * self.zoom + self.pan.x(), wy * self.zoom + self.pan.y())

    def _commit_shape(self, kind: str, pts: list[list[float]]) -> None:
        self.shapes.append({"type": kind, "points": [list(p) for p in pts], "color": self.stroke_color, "width": self.stroke_width})
        self._redo_stack.clear()
        self._emit_metrics()

    def event(self, ev: QEvent) -> bool:
        if self.interactive and ev.type() in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            return self._handle_touch(ev)  # type: ignore[arg-type]
        return super().event(ev)

    def _handle_touch(self, ev: QTouchEvent) -> bool:
        if ev.type() == QEvent.TouchCancel:
            self._last_pinch_dist = self._last_pinch_center = None
            self._drawing = False
            if self.tool != "polygon":
                self._active_pts = []
            self.update()
            ev.accept()
            return True
        pts = ev.points()
        if len(pts) >= 2:
            p1, p2 = pts[0].position(), pts[1].position()
            dist = math.hypot(p2.x() - p1.x(), p2.y() - p1.y())
            center = QPointF((p1.x() + p2.x()) / 2.0, (p1.y() + p2.y()) / 2.0)
            if self._last_pinch_dist and self._last_pinch_dist > 5.0 and self._last_pinch_center is not None:
                self.zoom = max(0.3, min(4.0, self.zoom * (dist / self._last_pinch_dist)))
                self.pan += (center - self._last_pinch_center)
            self._last_pinch_dist, self._last_pinch_center, self._drawing = dist, center, False
            if self.tool != "polygon":
                self._active_pts = []
            self.update(); ev.accept()
            return True
        if ev.type() == QEvent.TouchEnd:
            self._last_pinch_dist = self._last_pinch_center = None
        if len(pts) == 1:
            pos = pts[0].position()
            if ev.type() == QEvent.TouchBegin:
                self._pointer_down(pos)
            elif ev.type() == QEvent.TouchUpdate:
                self._pointer_move(pos)
            elif ev.type() == QEvent.TouchEnd:
                self._pointer_up(pos)
            ev.accept()
            return True
        return False

    def tabletEvent(self, ev: QTabletEvent) -> None:
        if not self.interactive:
            return
        pos = ev.position()
        if ev.type() == QEvent.TabletPress:
            self._pointer_down(pos)
        elif ev.type() == QEvent.TabletMove:
            self._pointer_move(pos)
        elif ev.type() == QEvent.TabletRelease:
            self._pointer_up(pos)
        ev.accept()

    def mousePressEvent(self, ev: QMouseEvent) -> None:
        if not self.interactive:
            return
        if ev.button() == Qt.RightButton and self.tool == "polygon" and len(self._active_pts) >= 3:
            self._commit_shape("polygon", self._active_pts); self._active_pts = []; self.update(); return
        if ev.button() == Qt.LeftButton:
            self._pointer_down(ev.position()); ev.accept()

    def mouseMoveEvent(self, ev: QMouseEvent) -> None:
        if self.interactive and self._drawing:
            self._pointer_move(ev.position()); ev.accept()

    def mouseReleaseEvent(self, ev: QMouseEvent) -> None:
        if self.interactive and ev.button() == Qt.LeftButton:
            self._pointer_up(ev.position()); ev.accept()

    def mouseDoubleClickEvent(self, ev: QMouseEvent) -> None:
        if self.interactive and self.tool == "polygon" and len(self._active_pts) >= 3:
            self._commit_shape("polygon", self._active_pts); self._active_pts = []; self.update()

    def wheelEvent(self, ev: QWheelEvent) -> None:
        if not self.interactive:
            return
        self.zoom = max(0.3, min(4.0, self.zoom * (1.12 if ev.angleDelta().y() > 0 else 0.89)))
        self.update(); ev.accept()

    def _pointer_down(self, pos: QPointF) -> None:
        wx, wy = self._screen_to_world(pos)
        if self.tool == "polygon":
            self._active_pts.append([wx, wy]); self.update(); return
        self._drawing, self._active_pts = True, [[wx, wy], [wx, wy]]
        self.update()

    def _pointer_move(self, pos: QPointF) -> None:
        if not self._drawing:
            return
        wx, wy = self._screen_to_world(pos)
        if self.tool == "freehand":
            self._active_pts.append([wx, wy])
        elif len(self._active_pts) >= 2:
            self._active_pts[1] = [wx, wy]
        self.update()

    def _pointer_up(self, pos: QPointF) -> None:
        if not self._drawing:
            return
        self._pointer_move(pos)
        self._drawing = False
        if len(self._active_pts) >= 2:
            p0, p1 = self._active_pts[0], self._active_pts[-1]
            span = max(math.hypot(pt[0] - p0[0], pt[1] - p0[1]) for pt in self._active_pts[1:])
            if span > 1e-3 or (self.tool == "freehand" and math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 1e-3):
                self._commit_shape(self.tool, self._active_pts)
        self._active_pts = []; self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 11, 11)
        p.setClipPath(clip)
        if self.show_grid:
            step = self.grid_step * self.zoom
            if step >= 8:
                p.setPen(QPen(QColor(128, 128, 128, 42), 1))
                x = self.pan.x() % step
                while x < w:
                    p.drawLine(QPointF(x, 0), QPointF(x, h)); x += step
                y = self.pan.y() % step
                while y < h:
                    p.drawLine(QPointF(0, y), QPointF(w, y)); y += step
        for sh in self.shapes:
            self._draw_shape(p, sh)
        if self._active_pts:
            self._draw_shape(p, {"type": self.tool, "points": self._active_pts, "color": self.stroke_color, "width": self.stroke_width}, preview=True)
        p.end()

    def _draw_shape(self, p: QPainter, sh: dict[str, Any], preview: bool = False) -> None:
        kind, pts = str(sh.get("type") or "line"), sh.get("points") or []
        if not pts:
            return
        col = QColor(str(sh.get("color") or self.stroke_color))
        pen = QPen(col, float(sh.get("width") or 2.2))
        if preview:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        fill = QColor(col); fill.setAlpha(45)
        spts = [self._world_to_screen(float(pt[0]), float(pt[1])) for pt in pts]
        if kind in ("freehand", "line") and len(spts) >= 2:
            for i in range(len(spts) - 1):
                p.drawLine(spts[i], spts[i + 1])
        elif kind == "rect" and len(spts) >= 2:
            p.setBrush(QBrush(fill)); p.drawRect(QRectF(spts[0], spts[1]).normalized())
        elif kind == "circle" and len(spts) >= 2:
            r = math.hypot(spts[1].x() - spts[0].x(), spts[1].y() - spts[0].y())
            p.setBrush(QBrush(fill)); p.drawEllipse(spts[0], r, r)
        elif kind == "polygon":
            if len(spts) >= 3 and not preview:
                p.setBrush(QBrush(fill)); p.drawPolygon(QPolygonF(spts))
            else:
                for i in range(len(spts) - 1):
                    p.drawLine(spts[i], spts[i + 1])
                for sp in spts:
                    p.drawEllipse(sp, 3.5, 3.5)
