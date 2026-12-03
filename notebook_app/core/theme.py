"""
MOUSSAHAMDI Notebook 1.1.0 Gold — Sharp Zero-Radius Multi-Scheme Theme Engine (`core/theme.py`)
12 WCAG-verified palettes (6 Color Schemes × Light/Dark) with strict `0px` corners.
"""

from __future__ import annotations

import struct
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ThemePalette:
    name: str
    scheme: str
    bg_canvas: str
    bg_surface: str
    bg_surface_alt: str
    bg_hover: str
    bg_input: str
    border: str
    border_subtle: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_fg: str
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    danger: str
    danger_soft: str
    info: str
    info_soft: str
    border_strong: str = ""


SUPPORTED_SCHEMES: tuple[str, ...] = ("emerald", "forest", "ocean", "harvest", "terracotta", "royal")

SCHEME_LABELS: dict[str, dict[str, str]] = {
    "emerald": {"ar": "الزمرد", "en": "Emerald", "fr": "Émeraude", "es": "Esmeralda", "de": "Smaragd", "it": "Smeraldo"},
    "forest": {"ar": "الزيتون", "en": "Olive", "fr": "Olive", "es": "Olivo", "de": "Olive", "it": "Olivo"},
    "ocean": {"ar": "الأزرق", "en": "Cobalt", "fr": "Cobalt", "es": "Cobalto", "de": "Kobalt", "it": "Cobalto"},
    "harvest": {"ar": "الذهبي", "en": "Harvest", "fr": "Doré", "es": "Dorado", "de": "Gold", "it": "Dorato"},
    "terracotta": {"ar": "الطمي", "en": "Terracotta", "fr": "Terre Cuite", "es": "Terracota", "de": "Terrakotta", "it": "Terra Cotta"},
    "royal": {"ar": "الملكي", "en": "Royal", "fr": "Royal", "es": "Real", "de": "Indigo", "it": "Indaco"},
}

COLOR_SCHEMES: dict[str, dict[str, ThemePalette]] = {
    "emerald": {
        "light": ThemePalette(
            name="light", scheme="emerald",
            bg_canvas="#F2F5F4", bg_surface="#FFFFFF", bg_surface_alt="#F8FAF9", bg_hover="#E5EDEA", bg_input="#FFFFFF",
            border="#C8D5CF", border_subtle="#E3EBE7", border_strong="#769386",
            text_primary="#12231B", text_secondary="#304B3E", text_muted="#516C5F",
            accent="#0A7456", accent_hover="#065A42", accent_soft="#D9F2E7", accent_fg="#FFFFFF",
            success="#166534", success_soft="#DDF5E4", warning="#8A4B08", warning_soft="#FDF0CF",
            danger="#B42318", danger_soft="#FDE4E1", info="#0B5C94", info_soft="#DCEEFB",
        ),
        "dark": ThemePalette(
            name="dark", scheme="emerald",
            bg_canvas="#0B130F", bg_surface="#111E18", bg_surface_alt="#16261F", bg_hover="#1F352B", bg_input="#0E1713",
            border="#2C4439", border_subtle="#1E2F27", border_strong="#628D79",
            text_primary="#ECF3F0", text_secondary="#C4D4CD", text_muted="#95ACA1",
            accent="#34D3A0", accent_hover="#66E3BC", accent_soft="#0E3B2D", accent_fg="#04170F",
            success="#5BE08A", success_soft="#103824", warning="#F7BE4B", warning_soft="#3A2A0A",
            danger="#FF8A80", danger_soft="#431A1C", info="#7CC8FA", info_soft="#0D3250",
        ),
    },
    "forest": {
        "light": ThemePalette(
            name="light", scheme="forest",
            bg_canvas="#F4F5F2", bg_surface="#FFFFFF", bg_surface_alt="#F9FAF8", bg_hover="#EAEDE5", bg_input="#FFFFFF",
            border="#D0D5C8", border_subtle="#E8EBE3", border_strong="#889376",
            text_primary="#1C2312", text_secondary="#404B30", text_muted="#616C51",
            accent="#476F0F", accent_hover="#365509", accent_soft="#E6F1CF", accent_fg="#FFFFFF",
            success="#166534", success_soft="#DDF5E4", warning="#8A4B08", warning_soft="#FDF0CF",
            danger="#B42318", danger_soft="#FDE4E1", info="#0B5C94", info_soft="#DCEEFB",
        ),
        "dark": ThemePalette(
            name="dark", scheme="forest",
            bg_canvas="#0F120C", bg_surface="#181D12", bg_surface_alt="#1F2517", bg_hover="#2C3321", bg_input="#13160E",
            border="#3A422E", border_subtle="#282D1F", border_strong="#7B8967",
            text_primary="#F0F3EC", text_secondary="#CED4C4", text_muted="#A3AC95",
            accent="#B3D95A", accent_hover="#CBEB7E", accent_soft="#2A3A0E", accent_fg="#141C03",
            success="#5BE08A", success_soft="#103824", warning="#F7BE4B", warning_soft="#3A2A0A",
            danger="#FF8A80", danger_soft="#431A1C", info="#7CC8FA", info_soft="#0D3250",
        ),
    },
    "ocean": {
        "light": ThemePalette(
            name="light", scheme="ocean",
            bg_canvas="#F1F3F6", bg_surface="#FFFFFF", bg_surface_alt="#F8F9FA", bg_hover="#E4E8EF", bg_input="#FFFFFF",
            border="#C5CDD8", border_subtle="#E1E6EC", border_strong="#6F809B",
            text_primary="#121923", text_secondary="#303B4B", text_muted="#515C6C",
            accent="#1B5FC4", accent_hover="#144A9C", accent_soft="#DAE8FC", accent_fg="#FFFFFF",
            success="#166534", success_soft="#DDF5E4", warning="#8A4B08", warning_soft="#FDF0CF",
            danger="#B42318", danger_soft="#FDE4E1", info="#0B5C94", info_soft="#DCEEFB",
        ),
        "dark": ThemePalette(
            name="dark", scheme="ocean",
            bg_canvas="#0A0E14", bg_surface="#0F161F", bg_surface_alt="#141C28", bg_hover="#1C2738", bg_input="#0C1119",
            border="#273549", border_subtle="#1B2432", border_strong="#597297",
            text_primary="#ECEFF3", text_secondary="#C4CAD4", text_muted="#959EAC",
            accent="#6AAEFF", accent_hover="#94C6FF", accent_soft="#123259", accent_fg="#041226",
            success="#5BE08A", success_soft="#103824", warning="#F7BE4B", warning_soft="#3A2A0A",
            danger="#FF8A80", danger_soft="#431A1C", info="#7CC8FA", info_soft="#0D3250",
        ),
    },
    "harvest": {
        "light": ThemePalette(
            name="light", scheme="harvest",
            bg_canvas="#F6F4F1", bg_surface="#FFFFFF", bg_surface_alt="#FAF9F8", bg_hover="#EFEBE4", bg_input="#FFFFFF",
            border="#D8D2C5", border_subtle="#ECE9E1", border_strong="#9B8C6F",
            text_primary="#231E12", text_secondary="#4B4230", text_muted="#6C6351",
            accent="#955807", accent_hover="#774505", accent_soft="#FBEBC6", accent_fg="#FFFFFF",
            success="#166534", success_soft="#DDF5E4", warning="#8A4B08", warning_soft="#FDF0CF",
            danger="#B42318", danger_soft="#FDE4E1", info="#0B5C94", info_soft="#DCEEFB",
        ),
        "dark": ThemePalette(
            name="dark", scheme="harvest",
            bg_canvas="#12100B", bg_surface="#1D1912", bg_surface_alt="#252017", bg_hover="#342D20", bg_input="#17140E",
            border="#433C2D", border_subtle="#2E291F", border_strong="#8B7E65",
            text_primary="#F3F1EC", text_secondary="#D4CFC4", text_muted="#ACA495",
            accent="#F5B63F", accent_hover="#FACB6E", accent_soft="#40300B", accent_fg="#241602",
            success="#5BE08A", success_soft="#103824", warning="#F7BE4B", warning_soft="#3A2A0A",
            danger="#FF8A80", danger_soft="#431A1C", info="#7CC8FA", info_soft="#0D3250",
        ),
    },
    "terracotta": {
        "light": ThemePalette(
            name="light", scheme="terracotta",
            bg_canvas="#F6F2F1", bg_surface="#FFFFFF", bg_surface_alt="#FAF8F8", bg_hover="#EFE7E4", bg_input="#FFFFFF",
            border="#D8CAC5", border_subtle="#ECE4E1", border_strong="#9B7A6F",
            text_primary="#231712", text_secondary="#4B3730", text_muted="#6C5851",
            accent="#B03E17", accent_hover="#8F3010", accent_soft="#FBE2D6", accent_fg="#FFFFFF",
            success="#166534", success_soft="#DDF5E4", warning="#8A4B08", warning_soft="#FDF0CF",
            danger="#B42318", danger_soft="#FDE4E1", info="#0B5C94", info_soft="#DCEEFB",
        ),
        "dark": ThemePalette(
            name="dark", scheme="terracotta",
            bg_canvas="#120D0B", bg_surface="#1D1512", bg_surface_alt="#251B17", bg_hover="#342520", bg_input="#17100E",
            border="#43332D", border_subtle="#2E231F", border_strong="#8B6F65",
            text_primary="#F3EEEC", text_secondary="#D4C8C4", text_muted="#AC9B95",
            accent="#F59868", accent_hover="#F9B391", accent_soft="#4A2314", accent_fg="#260D03",
            success="#5BE08A", success_soft="#103824", warning="#F7BE4B", warning_soft="#3A2A0A",
            danger="#FF8A80", danger_soft="#431A1C", info="#7CC8FA", info_soft="#0D3250",
        ),
    },
    "royal": {
        "light": ThemePalette(
            name="light", scheme="royal",
            bg_canvas="#F3F1F6", bg_surface="#FFFFFF", bg_surface_alt="#F8F8FA", bg_hover="#E7E4EF", bg_input="#FFFFFF",
            border="#CBC5D8", border_subtle="#E5E1EC", border_strong="#7C6F9B",
            text_primary="#171223", text_secondary="#38304B", text_muted="#59516C",
            accent="#5B3BC4", accent_hover="#472CA0", accent_soft="#E7E0FA", accent_fg="#FFFFFF",
            success="#166534", success_soft="#DDF5E4", warning="#8A4B08", warning_soft="#FDF0CF",
            danger="#B42318", danger_soft="#FDE4E1", info="#0B5C94", info_soft="#DCEEFB",
        ),
        "dark": ThemePalette(
            name="dark", scheme="royal",
            bg_canvas="#0D0A14", bg_surface="#14101F", bg_surface_alt="#1A1428", bg_hover="#251D38", bg_input="#100C18",
            border="#322848", border_subtle="#221C31", border_strong="#6C5B95",
            text_primary="#EEECF3", text_secondary="#C9C4D4", text_muted="#9C95AC",
            accent="#B0A2FA", accent_hover="#C8BEFC", accent_soft="#2F2560", accent_fg="#140B30",
            success="#5BE08A", success_soft="#103824", warning="#F7BE4B", warning_soft="#3A2A0A",
            danger="#FF8A80", danger_soft="#431A1C", info="#7CC8FA", info_soft="#0D3250",
        ),
    },
}


def normalize_scheme(scheme: str | None) -> str:
    s = (scheme or "emerald").strip().lower()
    return s if s in COLOR_SCHEMES else "emerald"


def scheme_label(scheme: str, lang: str = "ar") -> str:
    sc = normalize_scheme(scheme)
    return SCHEME_LABELS[sc].get(lang) or SCHEME_LABELS[sc]["en"]


def get_palette(theme: str = "light", scheme: str = "emerald") -> ThemePalette:
    sc = normalize_scheme(scheme)
    mode = "dark" if (theme or "").lower() == "dark" else "light"
    return COLOR_SCHEMES[sc][mode]


def _arrow_png(color_hex: str) -> str:
    folder = Path(tempfile.gettempdir()) / "notebook_app_qss"
    target = folder / f"arrow_{color_hex.lstrip('#').lower()}.png"
    if target.exists():
        return target.as_posix()
    folder.mkdir(parents=True, exist_ok=True)
    w, h, ss = 10, 6, 4
    r, g, b = (int(color_hex[i:i + 2], 16) for i in (1, 3, 5))
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            hit = 0
            for sy in range(ss):
                for sx in range(ss):
                    px, py = x + (sx + 0.5) / ss, y + (sy + 0.5) / ss
                    if abs(px - w / 2) <= (w / 2) * (1 - py / h):
                        hit += 1
            raw += bytes((r, g, b, round(255 * hit / (ss * ss))))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
    try:
        target.write_bytes(png)
    except OSError:
        return ""
    return target.as_posix()


def build_qss(theme: str = "light", rtl: bool = True, scheme: str = "emerald") -> str:
    p = get_palette(theme, scheme)
    bstrong = p.border_strong or p.border
    is_dark = p.name == "dark"
    arrow_path = _arrow_png(p.text_secondary)
    arrow_css = f'image: url("{arrow_path}"); width: 9px; height: 5px;' if arrow_path else ""

    sticky_bg = "#FFFBEA" if not is_dark else "#242214"
    sticky_border = "#D6B24B" if not is_dark else "#7D6826"
    sticky_pin_bg = "#FFF3C4" if not is_dark else "#2E2A14"
    sticky_hid_bg = "#F1F5F9" if not is_dark else "#181F29"

    return f"""
    * {{
        font-family: "Segoe UI", "Tahoma", "Arial", sans-serif;
        border-radius: 0px;
    }}
    QMainWindow, QDialog {{
        background-color: {p.bg_canvas};
        color: {p.text_primary};
    }}
    QFrame#MessengerWindowShell {{
        background-color: {p.bg_canvas};
        border: 1.5px solid {p.accent};
        border-radius: 0px;
    }}
    QWidget {{
        background-color: transparent;
        color: {p.text_primary};
    }}
    QLabel {{
        background-color: transparent;
        color: {p.text_primary};
    }}
    QFrame#WindowTitleBar {{
        background-color: {p.accent};
        border-bottom: 1px solid {p.accent_hover};
        border-radius: 0px;
    }}
    QLabel#TitleBarIcon, QLabel#TitleBarText {{
        background-color: transparent;
        color: {p.accent_fg};
        font-size: 12px;
        font-weight: 800;
    }}
    QLabel#TitleBarBadge {{
        background-color: rgba(255, 255, 255, 0.18);
        color: {p.accent_fg};
        border: 1px solid rgba(255, 255, 255, 0.35);
        padding: 1px 5px;
        font-size: 9.5px;
        font-weight: 800;
        border-radius: 0px;
    }}
    QPushButton#WinCtrlBtn {{
        background-color: transparent;
        color: {p.accent_fg};
        border: none;
        border-radius: 0px;
        font-size: 12px;
        font-weight: 700;
        padding: 0px;
    }}
    QPushButton#WinCtrlBtn:hover {{
        background-color: rgba(255, 255, 255, 0.18);
    }}
    QPushButton#WinCtrlBtn[active="true"] {{
        background-color: rgba(255, 255, 255, 0.28);
        border: 1px solid rgba(255, 255, 255, 0.45);
    }}
    QPushButton#WinCloseBtn {{
        background-color: transparent;
        color: {p.accent_fg};
        border: none;
        border-radius: 0px;
        font-size: 13px;
        font-weight: 700;
        padding: 0px;
    }}
    QPushButton#WinCloseBtn:hover {{
        background-color: {p.danger};
        color: #FFFFFF;
    }}
    QFrame#ControlStrip {{
        background-color: {p.bg_surface};
        border-bottom: 1px solid {p.border};
        border-radius: 0px;
    }}
    QFrame#FilterBar {{
        background-color: {p.bg_surface_alt};
        border-bottom: 1px solid {p.border};
        border-radius: 0px;
    }}
    QFrame#StatusBar {{
        background-color: {p.bg_surface_alt};
        border-top: 1px solid {p.border};
        border-radius: 0px;
    }}
    QLabel#StatusText {{
        color: {p.text_secondary};
        font-size: 11px;
        font-weight: 700;
    }}
    QPushButton {{
        background-color: {p.accent};
        color: {p.accent_fg};
        border: 1px solid {p.accent};
        border-radius: 0px;
        padding: 5px 10px;
        font-size: 12px;
        font-weight: 700;
    }}
    QPushButton:hover {{
        background-color: {p.accent_hover};
        border-color: {p.accent_hover};
    }}
    QPushButton#SecondaryBtn {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {bstrong};
        border-radius: 0px;
        padding: 4px 8px;
        font-size: 11.5px;
        font-weight: 600;
    }}
    QPushButton#SecondaryBtn:hover {{
        background-color: {p.bg_hover};
        border-color: {p.accent};
        color: {p.accent};
    }}
    QPushButton#DangerBtn {{
        background-color: transparent;
        color: {p.danger};
        border: 1px solid transparent;
        border-radius: 0px;
        padding: 3px 6px;
        font-size: 11.5px;
        font-weight: 700;
    }}
    QPushButton#DangerBtn:hover {{
        background-color: {p.danger_soft};
        border-color: {p.danger};
    }}
    QPushButton#ToggleChip {{
        background-color: {p.bg_surface};
        color: {p.text_secondary};
        border: 1px solid {bstrong};
        border-radius: 0px;
        padding: 3px 7px;
        font-size: 11px;
        font-weight: 700;
    }}
    QPushButton#ToggleChip:hover {{
        background-color: {p.bg_hover};
        border-color: {p.accent};
    }}
    QPushButton#ToggleChip:checked {{
        background-color: {p.accent_soft};
        color: {p.accent};
        border: 1px solid {p.accent};
        font-weight: 800;
    }}
    QLineEdit, QTextEdit, QComboBox {{
        background-color: {p.bg_input};
        color: {p.text_primary};
        border: 1px solid {bstrong};
        border-radius: 0px;
        padding: 4px 7px;
        font-size: 12px;
        selection-background-color: {p.accent};
        selection-color: {p.accent_fg};
    }}
    QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
        border: 1.5px solid {p.accent};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        width: 20px;
        border: none;
    }}
    QComboBox::down-arrow {{
        {arrow_css}
    }}
    QComboBox QAbstractItemView {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {bstrong};
        selection-background-color: {p.accent_soft};
        selection-color: {p.accent};
    }}
    QCheckBox {{
        spacing: 6px;
        font-size: 12px;
        font-weight: 600;
        color: {p.text_primary};
    }}
    QFrame#StickyNoteCard {{
        background-color: {sticky_bg};
        border: 1px solid {sticky_border};
        border-top: 3px solid {p.accent};
        border-radius: 0px;
    }}
    QFrame#StickyNoteCard[pinned="true"] {{
        background-color: {sticky_pin_bg};
        border-top: 3px solid {sticky_border};
    }}
    QFrame#StickyNoteCard[hidden_note="true"] {{
        background-color: {sticky_hid_bg};
        border: 1px dashed {p.text_muted};
        border-top: 3px solid {p.text_muted};
    }}
    QFrame#FbTopBar {{
        background-color: #18191A;
        border-bottom: 2px solid {p.accent};
        border-radius: 0px;
    }}
    QPushButton#BrandLogoBtn {{
        background-color: transparent;
        color: #FFFFFF;
        border: none;
        border-radius: 0px;
        padding: 3px 6px;
        font-size: 13px;
        font-weight: 900;
        letter-spacing: 0.7px;
    }}
    QPushButton#BrandLogoBtn:hover {{
        color: {p.accent};
        background-color: #242526;
    }}
    QLabel#FbDragHandle {{
        background-color: #2B2C2E;
        color: #F0F2F5;
        border: 1px solid #4E4F50;
        border-radius: 0px;
        padding: 0px 4px;
        font-size: 13px;
    }}
    QLabel#FbDragHandle:hover {{
        background-color: {p.accent};
        color: {p.accent_fg};
        border-color: {p.accent};
    }}
    QLineEdit#FbSearchInput {{
        background-color: #3A3B3C;
        color: #F0F2F5;
        border: 1px solid #4E4F50;
        border-radius: 0px;
        padding: 4px 8px;
        font-size: 11.5px;
    }}
    QLineEdit#FbSearchInput:focus {{
        border: 1px solid {p.accent};
        background-color: #2C2D2E;
    }}
    QPushButton#FbBarBtn {{
        background-color: #3A3B3C;
        color: #F0F2F5;
        border: 1px solid #4E4F50;
        border-radius: 0px;
        padding: 3px 7px;
        font-size: 11px;
        font-weight: 700;
    }}
    QPushButton#FbBarBtn:hover {{
        background-color: {p.accent};
        color: {p.accent_fg};
        border-color: {p.accent};
    }}
    QPushButton#FbCloseBtn {{
        background-color: #2B2C2E;
        color: #F0F2F5;
        border: 1px solid #4E4F50;
        border-radius: 0px;
        padding: 2px 6px;
        font-size: 12px;
        font-weight: 900;
    }}
    QPushButton#FbCloseBtn:hover {{
        background-color: #E11D48;
        color: #FFFFFF;
        border-color: #E11D48;
    }}
    QFrame#NoteDetailCard {{
        background-color: {p.bg_surface};
        border: 1px solid {bstrong};
        border-top: 3px solid {p.accent};
        border-radius: 0px;
    }}
    QFrame#CommentCard {{
        background-color: {p.bg_surface_alt};
        border: 1px solid {p.border};
        border-radius: 0px;
    }}
    QFrame#CoverBanner {{
        background-color: {p.bg_surface_alt};
        border-bottom: 2px solid {p.accent};
        border-radius: 0px;
    }}
    QPushButton#CoverEditBtn {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {bstrong};
        border-radius: 0px;
        padding: 3px 8px;
        font-size: 10.5px;
        font-weight: 800;
    }}
    QPushButton#CoverEditBtn:hover {{
        background-color: {p.accent};
        color: {p.accent_fg};
    }}
    QFrame#BreadcrumbCenterBar {{
        background-color: {p.bg_surface_alt};
        border-bottom: 1px solid {p.border};
        border-radius: 0px;
    }}
    QLabel#BreadcrumbCenterText {{
        color: {p.text_primary};
        font-size: 11.5px;
        font-weight: 800;
        background: transparent;
    }}
    QFrame#BottomSettingsBar {{
        background-color: {p.bg_surface};
        border-top: 1px solid {p.border};
        border-radius: 0px;
    }}
    QFrame#GoogleImageTile {{
        background-color: {p.bg_surface};
        border: 1px solid {p.border};
        border-radius: 0px;
    }}
    QFrame#GoogleImageTile:hover {{
        background-color: {p.bg_hover};
        border: 2px solid {p.accent};
    }}
    QFrame#GoogleImageTile[selected="true"] {{
        background-color: {p.accent_soft};
        border: 2px solid {p.accent};
    }}
    QFrame#GoogleImagePreview {{
        background-color: {p.bg_surface_alt};
        border: 1px solid {bstrong};
        border-top: 3px solid {p.accent};
        border-radius: 0px;
    }}
    QFrame#ForumCategoryBox {{
        background-color: {p.bg_surface_alt};
        border: 1px solid {bstrong};
        border-radius: 0px;
    }}
    QFrame#ForumCategoryHeader {{
        background-color: {p.accent};
        border: none;
        border-bottom: 2px solid {p.accent_hover};
        border-radius: 0px;
    }}
    QLabel#CategoryHeaderTitle {{
        color: {p.accent_fg};
        font-size: 13px;
        font-weight: 800;
        background: transparent;
    }}
    QLabel#CategoryHeaderDesc {{
        color: {p.accent_fg};
        font-size: 10.5px;
        font-weight: 500;
        background: transparent;
    }}
    QLabel#CategoryHeaderBadge {{
        background-color: {p.accent_hover};
        color: {p.accent_fg};
        border: 1px solid {p.accent_fg};
        border-radius: 0px;
        padding: 1px 5px;
        font-size: 9.5px;
        font-weight: 700;
    }}
    QPushButton#CategoryHeaderBtn {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 0px;
        padding: 2px 7px;
        font-size: 10.5px;
        font-weight: 700;
    }}
    QPushButton#CategoryHeaderBtn:hover {{
        background-color: {p.bg_hover};
    }}
    QFrame#ForumSectionCard {{
        background-color: {p.bg_surface};
        border: 1px solid {bstrong};
        border-top: 3px solid {p.accent};
        border-radius: 0px;
    }}
    QFrame#ForumSectionCard:hover {{
        background-color: {p.bg_hover};
        border: 1px solid {p.accent};
        border-top: 3px solid {p.accent_hover};
    }}
    QFrame#ForumSectionCard[in_category="true"] {{
        border-top: 1px solid {p.border};
        border-left: 3px solid {p.accent};
        border-right: 3px solid {p.accent};
    }}
    QFrame#ForumSectionCard[category_only="true"] {{
        background-color: {p.bg_surface_alt};
        border: 1px solid {p.border};
        border-top: 3px solid {p.warning};
        border-radius: 0px;
    }}
    QLabel#SectionTitle {{
        color: {p.text_primary};
        font-size: 13px;
        font-weight: 800;
    }}
    QLabel#SectionDesc {{
        color: {p.text_secondary};
        font-size: 11px;
        font-weight: 500;
    }}
    QLabel#LatestNoteExcerpt {{
        color: {p.text_primary};
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#LatestNoteDate {{
        color: {p.text_muted};
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#StickyBody {{
        color: {p.text_primary};
        font-size: 12.5px;
        font-weight: 500;
        background: transparent;
    }}
    QLabel#StickyTagChip {{
        background-color: {p.bg_surface};
        color: {p.text_secondary};
        border: 1px solid {p.border};
        border-radius: 0px;
        padding: 1px 6px;
        font-size: 10.5px;
        font-weight: 700;
    }}
    QLabel#StickyTime {{
        color: {p.text_muted};
        font-size: 10px;
        font-weight: 600;
    }}
    QLabel#WordCounter {{
        color: {p.text_secondary};
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#WordCounter[valid="false"] {{
        color: {p.danger};
    }}
    QScrollArea {{
        background-color: transparent;
        border: none;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 0px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.border};
        min-height: 28px;
        border-radius: 0px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """