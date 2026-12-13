"""Reusable UI components."""

from notebook_app.ui.components.sketch_canvas import TouchSketchCanvas
from notebook_app.ui.components.splash_screen import DEFAULT_FADE_MS, DEFAULT_MIN_VISIBLE_MS, NotebookSplashScreen
from notebook_app.ui.components.title_bar import (
    MessengerTitleBar,
    apply_brand_logo,
    compute_fullscreen_margins,
    compute_fullscreen_rect,
    load_app_icon,
    load_app_logo_pixmap,
    make_window_shell,
    window_is_translucent,
)
from notebook_app.ui.components.widgets import (
    AudioClipWidget,
    ClickableFrame,
    CoverBannerWidget,
    ElidedLabel,
    FlowLayout,
    HorizontalChipStrip,
    PatternShellFrame,
    apply_app_layout_direction,
    bidi_text,
    copy_to_clipboard,
    forward_chevron,
    isolate_ltr,
    make_badge,
    make_chevron,
    make_empty_state,
    range_arrow,
    rounded_pixmap,
)

__all__ = [
    "TouchSketchCanvas",
    "DEFAULT_FADE_MS", "DEFAULT_MIN_VISIBLE_MS", "NotebookSplashScreen",
    "MessengerTitleBar", "apply_brand_logo", "compute_fullscreen_rect", "load_app_icon", "load_app_logo_pixmap", "make_window_shell", "window_is_translucent",
    "AudioClipWidget", "ClickableFrame", "CoverBannerWidget", "ElidedLabel", "FlowLayout", "HorizontalChipStrip", "PatternShellFrame",
    "copy_to_clipboard", "make_badge", "make_empty_state", "rounded_pixmap", "forward_chevron", "make_chevron", "range_arrow", "apply_app_layout_direction", "bidi_text", "isolate_ltr",
]
