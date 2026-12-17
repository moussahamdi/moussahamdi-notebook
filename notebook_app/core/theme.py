"""Design system tokens, 12 WCAG-verified colour palettes, and QSS renderer."""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Callable
from xml.sax.saxutils import escape as _xml_escape

# ----------------------------------------------------------------------------
# Design tokens
# ----------------------------------------------------------------------------
FONT_STACK = (
    '"Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Noto Sans Arabic", "Noto Sans", '
    '"Cairo", "Tahoma", "Arial", "Noto Emoji", "Symbola", sans-serif'
)

#: Corner radius scale (px). Every `border-radius` emitted by `build_qss` must be one of `ALLOWED_RADII`.
RADIUS: dict[str, int] = {
    "none": 0,     # maximized windows, flush bars
    "xs": 4,       # tiny indicators (checkbox)
    "sm": 6,       # badges, menu items
    "md": 8,       # buttons, inputs
    "lg": 12,      # cards, panels
    "shell": 14,   # window shell, chips, search pill
    "xl": 16,      # content card, hero banners
}
ALLOWED_RADII: tuple[int, ...] = (0, 4, 6, 8, 10, 12, 13, 14, 16)

NOTE_TYPES: tuple[str, ...] = (
    "simple", "contact", "location", "bookmark", "citation", "procedure", "appointment",
    "meter", "product", "comparison", "environment", "bio", "engineering",
)
NOTE_TYPE_ICONS: dict[str, str] = {
    "simple": "📝",
    "contact": "📇",
    "location": "🗺️",
    "bookmark": "🔗",
    "citation": "❝",
    "procedure": "🧪",
    "appointment": "📅",
    "meter": "⚡",
    "product": "🏷️",
    "comparison": "⚖️",
    "environment": "🌦️",
    "bio": "🧬",
    "engineering": "📐",
}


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

    @property
    def is_dark(self) -> bool:
        return self.name == "dark"


SUPPORTED_SCHEMES: tuple[str, ...] = ("emerald", "forest", "ocean", "harvest", "terracotta", "royal")

SCHEME_LABELS: dict[str, dict[str, str]] = {
    "emerald": {"ar": "الزمرد", "en": "Emerald", "fr": "Émeraude", "es": "Esmeralda", "de": "Smaragd", "it": "Smeraldo", "zh": "祖母绿", "ja": "エメラルド", "ru": "Изумруд", "tr": "Zümrüt"},
    "forest": {"ar": "الزيتون", "en": "Olive", "fr": "Olive", "es": "Olivo", "de": "Olive", "it": "Olivo", "zh": "橄榄绿", "ja": "オリーブ", "ru": "Олива", "tr": "Zeytin"},
    "ocean": {"ar": "الأزرق", "en": "Cobalt", "fr": "Cobalt", "es": "Cobalto", "de": "Kobalt", "it": "Cobalto", "zh": "钴蓝", "ja": "コバルト", "ru": "Кобальт", "tr": "Kobalt"},
    "harvest": {"ar": "الذهبي", "en": "Harvest", "fr": "Doré", "es": "Dorado", "de": "Gold", "it": "Dorato", "zh": "丰收金", "ja": "ゴールド", "ru": "Золотой", "tr": "Altın"},
    "terracotta": {"ar": "الطمي", "en": "Terracotta", "fr": "Terre Cuite", "es": "Terracota", "de": "Terrakotta", "it": "Terra Cotta", "zh": "赤陶红", "ja": "テラコッタ", "ru": "Терракота", "tr": "Terrakota"},
    "royal": {"ar": "الملكي", "en": "Royal", "fr": "Royal", "es": "Real", "de": "Indigo", "it": "Indaco", "zh": "皇家靛", "ja": "ロイヤル", "ru": "Индиго", "tr": "Kraliyet"},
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




# ----------------------------------------------------------------------------
# Colour helpers
# ----------------------------------------------------------------------------
def _rgb(color_hex: str) -> tuple[int, int, int]:
    h = color_hex.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def mix(a: str, b: str, t: float) -> str:
    """Linear mix of two #RRGGBB colours (t=0 -> a, t=1 -> b)."""
    ar, ag, ab = _rgb(a)
    br, bg, bb = _rgb(b)
    return "#{:02X}{:02X}{:02X}".format(
        round(ar + (br - ar) * t), round(ag + (bg - ag) * t), round(ab + (bb - ab) * t)
    )


def rgba(color_hex: str, alpha: float) -> str:
    r, g, b = _rgb(color_hex)
    return f"rgba({r}, {g}, {b}, {alpha})"


# Extra hues for the 7 note types (soft background, strong foreground).
_TYPE_HUES_LIGHT = {
    "bookmark": ("#E9E3FB", "#5B3BC4"),
    "procedure": ("#FCE7F3", "#9D174D"),
    "appointment": ("#FFEBD6", "#9A3412"),
    "meter": ("#FEF3C7", "#92400E"),
    "product": ("#DBEAFE", "#1E40AF"),
    "comparison": ("#E0E7FF", "#3730A3"),
    "environment": ("#CCFBF1", "#115E59"),
    "bio": ("#DCFCE7", "#166534"),
    "engineering": ("#F3E8FF", "#6B21A8"),
}
_TYPE_HUES_DARK = {
    "bookmark": ("#2F2560", "#C3B8FB"),
    "procedure": ("#4A1D36", "#F9A8D4"),
    "appointment": ("#4A2410", "#FDBA74"),
    "meter": ("#451A03", "#FCD34D"),
    "product": ("#1E3A8A", "#93C5FD"),
    "comparison": ("#312E81", "#A5B4FC"),
    "environment": ("#134E4A", "#5EEAD4"),
    "bio": ("#14532D", "#86EFAC"),
    "engineering": ("#3B0764", "#D8B4FE"),
}


def note_type_colors(p: ThemePalette) -> dict[str, tuple[str, str]]:
    """Return {note_type: (soft_background, foreground)} — every pair keeps >= 4.5:1 contrast."""
    extra = _TYPE_HUES_DARK if p.is_dark else _TYPE_HUES_LIGHT
    return {
        "simple": (p.accent_soft, p.accent),
        "contact": (p.info_soft, p.info),
        "location": (p.success_soft, p.success),
        "citation": (p.warning_soft, p.warning),
        "bookmark": extra["bookmark"],
        "procedure": extra["procedure"],
        "appointment": extra["appointment"],
        "meter": extra["meter"],
        "product": extra["product"],
        "comparison": extra["comparison"],
        "environment": extra["environment"],
        "bio": extra["bio"],
        "engineering": extra["engineering"],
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


# ----------------------------------------------------------------------------
# Linux emoji font compatibility (Qt 6 FreeType cannot render COLRv1-only fonts)
# ----------------------------------------------------------------------------
def _is_colrv1_only_font(font_path: Path) -> bool:
    """Return True if `font_path` is a COLRv1 font with no CBDT/sbix bitmap fallback.

    Qt 6's Linux raster FreeType engine draws blank glyphs for COLRv1-only emoji fonts
    (such as Fedora's ``Noto-COLRv1.ttf``). Inspecting the SFNT table directory lets us
    detect those fonts portably without hardcoding distribution paths.
    """
    try:
        with font_path.open("rb") as fh:
            header = fh.read(12)
            if len(header) < 12:
                return False
            sfnt, num_tables = struct.unpack(">4sH", header[:6])
            if sfnt not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
                return False
            records = fh.read(num_tables * 16)
            if len(records) < num_tables * 16:
                return False
            tables: dict[bytes, int] = {}
            for i in range(num_tables):
                tag, _csum, toff, _tlen = struct.unpack(">4sIII", records[i * 16 : (i + 1) * 16])
                tables[tag] = toff
            if b"COLR" not in tables or b"CBDT" in tables or b"sbix" in tables:
                return False
            fh.seek(tables[b"COLR"])
            ver_bytes = fh.read(2)
            return len(ver_bytes) == 2 and struct.unpack(">H", ver_bytes)[0] >= 1
    except OSError:
        return False


def _discover_colrv1_emoji_fonts() -> list[Path]:
    """Find COLRv1-only emoji font files in the active Fontconfig emoji fallback chain."""
    candidates: list[Path] = []
    try:
        res = subprocess.run(
            ["fc-match", "-s", "-f", "%{file}\n", "emoji"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                p = Path(line.strip())
                if p.is_file() and p not in candidates:
                    candidates.append(p)
    except (OSError, subprocess.SubprocessError):
        pass

    fallback_known = Path("/usr/share/fonts/google-noto-color-emoji-fonts/Noto-COLRv1.ttf")
    if fallback_known.is_file() and fallback_known not in candidates:
        candidates.append(fallback_known)

    return [p for p in candidates if _is_colrv1_only_font(p)]


_QSS_CACHE_DIR: Path | None = None


def _get_qss_cache_dir() -> Path | None:
    """Return a per-user private directory for generated QSS glyphs and fontconfig overlays."""
    global _QSS_CACHE_DIR
    if _QSS_CACHE_DIR is not None and _QSS_CACHE_DIR.is_dir():
        return _QSS_CACHE_DIR
    uid_suffix = str(os.getuid()) if hasattr(os, "getuid") else (os.environ.get("USERNAME") or "user")
    candidate = Path(tempfile.gettempdir()) / f"notebook_app_qss_{uid_suffix}"
    try:
        if candidate.is_symlink():
            candidate = Path(tempfile.mkdtemp(prefix="notebook_app_qss_"))
        else:
            candidate.mkdir(mode=0o700, parents=True, exist_ok=True)
            if hasattr(os, "getuid"):
                st = os.lstat(candidate)
                if st.st_uid != os.getuid() or not candidate.is_dir():
                    candidate = Path(tempfile.mkdtemp(prefix="notebook_app_qss_"))
        _QSS_CACHE_DIR = candidate
        return candidate
    except OSError:
        try:
            _QSS_CACHE_DIR = Path(tempfile.mkdtemp(prefix="notebook_app_qss_"))
            return _QSS_CACHE_DIR
        except OSError:
            return None


def _atomic_write_bytes(target: Path, data: bytes) -> bool:
    tmp_path = target.parent / f".{target.name}.{os.getpid()}.tmp"
    try:
        tmp_path.write_bytes(data)
        os.replace(tmp_path, target)
        return True
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def configure_linux_emoji_fontconfig() -> Path | None:
    """Configure a Fontconfig overlay on Linux so emoji icons render reliably in Qt 6.

    Must be called before ``QApplication`` initializes Fontconfig. Leaves non-Linux
    platforms and Linux systems with working CBDT/bitmap emoji fonts untouched.
    """
    if not sys.platform.startswith("linux"):
        return None

    folder = _get_qss_cache_dir()
    if folder is None:
        return None
    target = folder / "emoji_fallback.conf"
    current_cfg = os.environ.get("FONTCONFIG_FILE", "").strip()
    if current_cfg == str(target) and target.is_file():
        return target

    broken_fonts = _discover_colrv1_emoji_fonts()
    if not broken_fonts:
        return None

    base_cfg = current_cfg if (current_cfg and Path(current_cfg).is_file()) else "/etc/fonts/fonts.conf"
    reject_globs = "\n".join(f"      <glob>{_xml_escape(p.as_posix())}</glob>" for p in broken_fonts)
    xml = (
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
        "<fontconfig>\n"
        f'  <include ignore_missing="yes">{_xml_escape(base_cfg)}</include>\n'
        "  <selectfont>\n"
        "    <rejectfont>\n"
        f"{reject_globs}\n"
        "    </rejectfont>\n"
        "  </selectfont>\n"
        "  <alias>\n"
        "    <family>emoji</family>\n"
        "    <prefer>\n"
        "      <family>Noto Emoji</family>\n"
        "      <family>Symbola</family>\n"
        "      <family>Noto Sans Symbols 2</family>\n"
        "    </prefer>\n"
        "  </alias>\n"
        "</fontconfig>\n"
    )
    try:
        if not target.is_file() or target.read_text(encoding="utf-8") != xml:
            if not _atomic_write_bytes(target, xml.encode("utf-8")):
                return None
    except OSError:
        return None

    os.environ["FONTCONFIG_FILE"] = str(target)
    return target


# ----------------------------------------------------------------------------
# Tiny generated PNG glyphs (combo-box chevron, check-box tick) — no binary assets needed
# ----------------------------------------------------------------------------
def _png_bytes(w: int, h: int, pixel: Callable[[int, int], tuple[int, int, int, int]]) -> bytes:
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw += bytes(pixel(x, y))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def _cached_glyph(kind: str, color_hex: str, w: int, h: int, coverage: Callable[[float, float], bool]) -> str:
    folder = _get_qss_cache_dir()
    if folder is None:
        return ""
    target = folder / f"{kind}_{color_hex.lstrip('#').lower()}.png"
    try:
        if target.is_file() and target.stat().st_size > 0:
            return target.as_posix()
    except OSError:
        pass
    r, g, b = _rgb(color_hex)
    ss = 4

    def pixel(x: int, y: int) -> tuple[int, int, int, int]:
        hit = sum(
            1
            for sy in range(ss)
            for sx in range(ss)
            if coverage(x + (sx + 0.5) / ss, y + (sy + 0.5) / ss)
        )
        return r, g, b, round(255 * hit / (ss * ss))

    if not _atomic_write_bytes(target, _png_bytes(w, h, pixel)):
        return ""
    return target.as_posix()


def _dist_to_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1.0)))
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def _arrow_png(color_hex: str) -> str:
    """Down-pointing chevron used by combo boxes and date editors."""
    w, h = 12, 8
    pts = [(2.0, 2.2), (6.0, 6.0), (10.0, 2.2)]

    def cov(px: float, py: float) -> bool:
        return min(_dist_to_segment(px, py, *pts[i], *pts[i + 1]) for i in range(2)) <= 0.95

    return _cached_glyph("chevron", color_hex, w, h, cov)


def _check_png(color_hex: str) -> str:
    """Tick mark drawn inside checked check-boxes."""
    w = h = 18
    pts = [(4.2, 9.4), (7.6, 12.8), (13.8, 5.4)]

    def cov(px: float, py: float) -> bool:
        return min(_dist_to_segment(px, py, *pts[i], *pts[i + 1]) for i in range(2)) <= 1.35

    return _cached_glyph("tick", color_hex, w, h, cov)


# ----------------------------------------------------------------------------
# Style sheet
# ----------------------------------------------------------------------------
_QSS = Template(r"""
/* ===== Base ===== */
* { font-family: ${font}; }
QWidget { background-color: transparent; color: ${text_primary}; font-size: 13px; }
QMainWindow, QDialog { background-color: ${bg_canvas}; color: ${text_primary}; }
QMainWindow#NbWin, QDialog#NbWin { background-color: transparent; }
QMainWindow#NbWinSolid, QDialog#NbWinSolid { background-color: ${bg_canvas}; }
QLabel { background-color: transparent; color: ${text_primary}; }
QToolTip {
    background-color: ${bg_surface}; color: ${text_primary};
    border: 1px solid ${bstrong}; padding: 5px 8px; font-size: 12px;
}
QSizeGrip { background: transparent; }

/* ===== Window shell & title bar ===== */
QFrame#MessengerWindowShell {
    background-color: ${bg_canvas}; border: 1px solid ${border}; border-radius: 14px;
}
QFrame#MessengerWindowShell[surface="dialog"] { background-color: ${bg_surface}; }
QFrame#MessengerWindowShell[winflat="true"], QFrame#MessengerWindowShell[chrome="solid"] {
    border-radius: 0px;
}
QFrame#MessengerWindowShell[winflat="true"] { border: none; }
QFrame#WindowTitleBar { background-color: transparent; border: none; border-radius: 0px; }
QFrame#WindowTitleBar[branded="true"] {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #04291F, stop:0.35 #08543F, stop:0.65 #0B654C, stop:1 #04291F);
    border: none;
    border-bottom: 1px solid rgba(245, 207, 116, 0.45);
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
}
QFrame#WindowTitleBar[branded="true"][winflat="true"],
QFrame#WindowTitleBar[branded="true"][chrome="solid"] {
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
}
QFrame#TitleBarDivider {
    background-color: rgba(245, 207, 116, 0.28);
    border: none;
    border-radius: 0px;
}
QLabel#BrandMark {
    background-color: ${accent}; color: ${accent_fg}; border-radius: 8px;
    font-size: 14px; font-weight: 800;
}
QLabel#BrandMark[logo="true"], QLabel#BrandMarkLarge[logo="true"], QLabel#BrandMarkXL[logo="true"] {
    background-color: transparent; border-radius: 0px;
}
QLabel#TitleBarIcon { background-color: transparent; font-size: 16px; }
QLabel#TitleBarText { background-color: transparent; color: ${text_primary}; font-size: 13px; font-weight: 700; }
QFrame#WindowTitleBar[branded="true"] QLabel#TitleBarText {
    background-color: transparent; color: #F5CF74; font-size: 14px; font-weight: 800;
}
QLabel#TitleBarBadge {
    background-color: ${accent_soft}; color: ${accent}; border-radius: 8px;
    padding: 1px 8px; font-size: 10.5px; font-weight: 700;
}
QPushButton#WinCtrlBtn {
    background-color: transparent; color: ${text_secondary}; border: none; border-radius: 8px;
    font-size: 13px; font-weight: 600; padding: 0px;
}
QPushButton#WinCtrlBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#WinCtrlBtn[active="true"] { background-color: ${accent_soft}; color: ${accent}; }
QPushButton#WinCloseBtn {
    background-color: transparent; color: ${text_secondary}; border: none; border-radius: 8px;
    font-size: 13px; font-weight: 600; padding: 0px;
}
QPushButton#WinCloseBtn:hover { background-color: ${danger}; color: #FFFFFF; }
QFrame#WindowTitleBar[branded="true"] QPushButton#WinCtrlBtn {
    background-color: rgba(255, 255, 255, 0.08); color: #E6F4EE; border: 1px solid transparent; border-radius: 16px;
    font-size: 13px; font-weight: 600; padding: 0px;
}
QFrame#WindowTitleBar[branded="true"] QPushButton#WinCtrlBtn:hover {
    background-color: rgba(245, 207, 116, 0.22); color: #FFE39C; border-color: rgba(245, 207, 116, 0.38);
}
QFrame#WindowTitleBar[branded="true"] QPushButton#WinCtrlBtn[active="true"] {
    background-color: #F5CF74; color: #04261D; border-color: #FFE299;
}
QFrame#WindowTitleBar[branded="true"] QPushButton#WinCloseBtn {
    background-color: rgba(255, 255, 255, 0.08); color: #E6F4EE; border: 1px solid transparent; border-radius: 16px;
    font-size: 13px; font-weight: 600; padding: 0px;
}
QFrame#WindowTitleBar[branded="true"] QPushButton#WinCloseBtn:hover {
    background-color: #DC2626; color: #FFFFFF; border-color: #EF4444;
}
QFrame#DialogFooter { background-color: transparent; border: none; border-top: 1px solid ${border_subtle}; border-radius: 0px; }

/* ===== Layout regions ===== */
QFrame#NbSidebar {
    background-color: ${bg_content_glass}; border: 1px solid ${border_subtle}; border-radius: 14px;
}
QFrame#NbRailDivider { background-color: ${border_subtle}; border: none; border-radius: 0px; }
QPushButton#EdgeRailPrimaryBtn {
    background-color: ${accent}; color: ${accent_fg}; border: none; border-radius: 10px;
    padding: 0px; font-size: 18px; font-weight: 800;
}
QPushButton#EdgeRailPrimaryBtn QLabel {
    color: ${accent_fg}; background: transparent; border: none; font-weight: 700;
}
QPushButton#EdgeRailPrimaryBtn:hover { background-color: ${accent_hover}; }
QPushButton#EdgeRailPrimaryBtn::menu-indicator { image: none; width: 0px; }
QPushButton#EdgeRailBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid transparent; border-radius: 10px;
    padding: 0px; font-size: 16px; font-weight: 600;
}
QPushButton#EdgeRailBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; border-color: ${border_subtle}; }
QPushButton#EdgeRailBtn[active="true"] {
    background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent};
}
QPushButton#CategoryNavBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid transparent; border-radius: 10px;
    padding: 4px 12px; font-size: 12.5px; font-weight: 700;
}
QPushButton#CategoryNavBtn:hover {
    background-color: ${bg_hover}; color: ${text_primary}; border-color: ${border_subtle};
}
QPushButton#CategoryNavBtn[active="true"] {
    background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent}; font-weight: 800;
}
QPushButton#CategoryNavAddBtn {
    background-color: transparent; color: ${text_muted}; border: 1px dashed ${border}; border-radius: 10px;
    padding: 0px; font-size: 14px; font-weight: 700;
}
QPushButton#CategoryNavAddBtn:hover {
    background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent};
}
QPushButton#EdgeNewTabBtn {
    background-color: ${bg_card_glass}; color: ${text_primary}; border: 1px solid ${border}; border-radius: 10px;
    padding: 5px 10px; font-size: 12.5px; font-weight: 700; text-align: ${talign};
}
QPushButton#EdgeNewTabBtn:hover {
    background-color: ${accent_soft}; color: ${accent}; border-color: ${accent};
}
QScrollArea#EdgeTabsScroll {
    background-color: transparent; border: none;
}
QFrame#EdgeVerticalTab {
    background-color: transparent; border: 1px solid transparent; border-radius: 10px;
}
QFrame#EdgeVerticalTab:hover {
    background-color: ${bg_hover}; border-color: ${border_subtle};
}
QFrame#EdgeVerticalTab[active="true"] {
    background-color: ${accent}; border: 1px solid ${accent};
}
QPushButton#EdgeOptionsBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid transparent; border-radius: 10px;
    padding: 5px 10px; font-size: 12.5px; font-weight: 700; text-align: ${talign};
}
QPushButton#EdgeOptionsBtn:hover {
    background-color: ${bg_hover}; color: ${text_primary}; border-color: ${border_subtle};
}
QPushButton#EdgeOptionsBtn[active="true"] {
    background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent};
}
QFrame#NbContent {
    background-color: ${bg_content_glass}; border: 1px solid ${border_subtle}; border-radius: 16px;
}
QFrame#NbTopBar { background-color: transparent; border: none; border-bottom: 1px solid ${border_subtle}; border-radius: 0px; }
QFrame#NbPageHeader { background-color: transparent; border: none; border-radius: 0px; }
QFrame#ControlStrip { background-color: transparent; border: none; border-top: 1px solid ${border_subtle}; border-radius: 0px; }
QFrame#FilterBar {
    background-color: ${bg_surface_alt}; border: 1px solid ${border_subtle}; border-radius: 10px;
}
QFrame#BreadcrumbBar, QFrame#BreadcrumbCenterBar { background-color: transparent; border: none; border-radius: 0px; }
QFrame#StatusBar { background-color: transparent; border: none; border-top: 1px solid ${border_subtle}; border-radius: 0px; }
QFrame#TaskbarFrame {
    background-color: ${bg_card_alt_glass}; border: none; border-top: 1px solid ${border}; border-radius: 0px;
}
QFrame#BottomSettingsBar { background-color: transparent; border: none; border-top: 1px solid ${border_subtle}; border-radius: 0px; }
QFrame#NbDivider { background-color: ${border_subtle}; border: none; }

/* ===== Sidebar ===== */
QPushButton#LogoHomeBtn {
    background-color: transparent; color: ${text_primary}; border: none; border-radius: 10px;
    padding: 6px 8px; font-size: 14px; font-weight: 800; letter-spacing: ${tracking}; text-align: ${talign};
}
QPushButton#LogoHomeBtn:hover { background-color: ${bg_hover}; }
QLabel#NbSidebarLabel {
    color: ${text_muted}; font-size: 11px; font-weight: 700; letter-spacing: ${tracking}; padding: 8px 12px 2px 12px;
}
QPushButton#NbNavBtn {
    background-color: transparent; color: ${text_secondary}; border: none; border-radius: 10px;
    padding: 8px 12px; font-size: 13px; font-weight: 600; text-align: ${talign};
}
QPushButton#NbNavBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#NbNavBtn[active="true"] { background-color: ${accent_soft}; color: ${accent}; font-weight: 700; }
QPushButton#NbTreeBtn {
    background-color: transparent; color: ${text_secondary}; border: none; border-radius: 8px;
    padding: 6px 10px; font-size: 12.5px; font-weight: 500; text-align: ${talign};
}
QPushButton#NbTreeBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#NbTreeBtn[active="true"] { background-color: ${accent_soft}; color: ${accent}; font-weight: 700; }
QLabel#NbTreeCategory { color: ${text_muted}; font-size: 11.5px; font-weight: 700; padding: 8px 10px 2px 10px; }
QLabel#NbTreeCount {
    background-color: ${bg_surface_alt}; color: ${text_muted}; border-radius: 8px;
    padding: 0px 7px; font-size: 10.5px; font-weight: 700;
}
QPushButton#NbPrimaryBtn {
    background-color: ${accent}; color: ${accent_fg}; border: 1px solid ${accent}; border-radius: 10px;
    padding: 9px 14px; font-size: 13.5px; font-weight: 700;
}
QPushButton#NbPrimaryBtn:hover { background-color: ${accent_hover}; border-color: ${accent_hover}; }
QPushButton#NbPrimaryBtn::menu-indicator { image: none; width: 0px; }
QPushButton#NbSearchPill {
    background-color: ${bg_surface_alt}; color: ${text_muted}; border: 1px solid ${border}; border-radius: 16px;
    padding: 6px 14px; font-size: 12.5px; font-weight: 500; text-align: ${talign};
}
QPushButton#NbSearchPill:hover { border-color: ${bstrong}; color: ${text_primary}; background-color: ${bg_hover}; }
QLabel#NbKbdHint {
    background-color: ${bg_surface}; color: ${text_muted}; border: 1px solid ${border}; border-radius: 6px;
    padding: 0px 6px; font-size: 10.5px; font-weight: 700;
}

/* ===== Buttons ===== */
QPushButton {
    background-color: ${accent}; color: ${accent_fg}; border: 1px solid ${accent}; border-radius: 8px;
    padding: 5px 14px; font-size: 13px; font-weight: 600; outline: none;
}
QPushButton:hover { background-color: ${accent_hover}; border-color: ${accent_hover}; }
QPushButton:focus { border: 2px solid ${text_primary}; padding: 4px 13px; }
QPushButton:pressed { background-color: ${accent_press}; border-color: ${accent_press}; }
QPushButton:disabled { background-color: ${bg_hover}; color: ${text_muted}; border-color: ${border_subtle}; }
QPushButton#SecondaryBtn {
    background-color: ${bg_surface}; color: ${text_primary}; border: 1px solid ${border}; border-radius: 8px;
    padding: 5px 12px; font-size: 12.5px; font-weight: 600; outline: none;
}
QPushButton#SecondaryBtn:hover { background-color: ${bg_hover}; border-color: ${bstrong}; color: ${text_primary}; }
QPushButton#SecondaryBtn:focus { border: 2px solid ${accent}; background-color: ${bg_hover}; color: ${text_primary}; padding: 4px 11px; }
QPushButton#SecondaryBtn:pressed { background-color: ${accent_soft}; border-color: ${accent}; color: ${accent}; }
QPushButton#SecondaryBtn:disabled { background-color: ${bg_surface_alt}; color: ${text_muted}; border-color: ${border_subtle}; }
QPushButton#DangerBtn {
    background-color: transparent; color: ${danger}; border: 1px solid transparent; border-radius: 8px;
    padding: 5px 10px; font-size: 12.5px; font-weight: 700; outline: none;
}
QPushButton#DangerBtn:hover { background-color: ${danger_soft}; border-color: ${danger_soft}; }
QPushButton#DangerBtn:focus { background-color: ${danger_soft}; border: 2px solid ${danger}; padding: 4px 9px; }
QPushButton#IconBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid transparent; border-radius: 8px;
    padding: 0px; font-size: 13px; font-weight: 600; outline: none;
}
QPushButton#IconBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#IconBtn:focus { border: 2px solid ${accent}; background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#IconBtn:checked { background-color: ${accent_soft}; color: ${accent}; }
QPushButton#IconDangerBtn {
    background-color: transparent; color: ${text_muted}; border: 1px solid transparent; border-radius: 8px;
    padding: 0px; font-size: 12.5px; font-weight: 700; outline: none;
}
QPushButton#IconDangerBtn:hover { background-color: ${danger_soft}; color: ${danger}; }
QPushButton#IconDangerBtn:focus { border: 2px solid ${danger}; background-color: ${danger_soft}; color: ${danger}; }
QPushButton#ToggleChip {
    background-color: ${bg_card_glass}; color: ${text_secondary}; border: 1px solid ${border}; border-radius: 14px;
    padding: 0px 12px; min-height: 26px; max-height: 28px; font-size: 12px; font-weight: 600; outline: none;
}
QPushButton#ToggleChip:hover { background-color: ${bg_hover}; border-color: ${bstrong}; color: ${text_primary}; }
QPushButton#ToggleChip:focus { border: 2px solid ${accent}; background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#ToggleChip:checked { background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent}; font-weight: 700; }
QPushButton#ToggleChip:checked:focus { border: 2px solid ${text_primary}; background-color: ${accent_soft}; color: ${accent}; }
QPushButton#ChipScrollBtn {
    background-color: ${bg_card_glass}; color: ${text_secondary}; border: 1px solid ${border}; border-radius: 13px;
    padding: 0px; font-size: 13px; font-weight: 700;
}
QPushButton#ChipScrollBtn:hover { background-color: ${bg_hover}; border-color: ${bstrong}; color: ${text_primary}; }
QPushButton#ChipScrollBtn:disabled { background-color: transparent; color: ${border}; border-color: ${border_subtle}; }
QPushButton#CoverEditBtn {
    background-color: rgba(0, 0, 0, 0.42); color: #FFFFFF; border: 1px solid rgba(255, 255, 255, 0.35);
    border-radius: 12px; padding: 3px 12px; font-size: 11.5px; font-weight: 700;
}
QPushButton#CoverEditBtn:hover { background-color: rgba(0, 0, 0, 0.64); }
QPushButton#BreadcrumbLink {
    background-color: transparent; color: ${text_primary}; border: none; border-radius: 8px;
    padding: 4px 8px; font-size: 13px; font-weight: 700;
}
QPushButton#BreadcrumbLink:hover { background-color: ${bg_hover}; color: ${accent}; }
QLabel#BreadcrumbSep { color: ${text_muted}; font-size: 12px; }
QLabel#BreadcrumbCenterText { color: ${text_primary}; font-size: 12.5px; font-weight: 700; background: transparent; }

/* ===== Inputs ===== */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateTimeEdit, QSpinBox, QDoubleSpinBox {
    background-color: ${bg_input}; color: ${text_primary}; border: 1px solid ${bstrong}; border-radius: 8px;
    padding: 5px 10px; font-size: 13px;
    selection-background-color: ${accent}; selection-color: ${accent_fg};
}
QTextEdit, QPlainTextEdit { padding: 7px 10px; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 2px solid ${accent}; padding: 4px 9px;
}
QTextEdit:focus, QPlainTextEdit:focus { padding: 6px 9px; }
QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled {
    background-color: ${bg_surface_alt}; color: ${text_muted}; border-color: ${border_subtle};
}
QLineEdit:read-only { background-color: ${bg_surface_alt}; }
QLineEdit#SearchField { font-size: 14.5px; border-radius: 12px; padding: 8px 14px; }
QLineEdit#SearchField:focus { padding: 7px 13px; }
QLineEdit#PaletteInput {
    background-color: transparent; border: none; border-bottom: 1px solid ${border}; border-radius: 0px;
    padding: 16px 18px; font-size: 15px;
}
QLineEdit#PaletteInput:focus { border: none; border-bottom: 2px solid ${accent}; padding: 16px 18px 15px 18px; }
/* Room for the drop-down arrow on the trailing side (right in LTR, left in RTL); the :focus rules
   below must repeat it, otherwise the focus padding shorthand above wipes it out and text overlaps the arrow. */
QComboBox, QDateTimeEdit { padding-${trail}: 26px; }
QComboBox:focus, QDateTimeEdit:focus { padding-${trail}: 25px; }
QComboBox::drop-down, QDateTimeEdit::drop-down {
    subcontrol-origin: padding; subcontrol-position: center ${trail}; width: 26px; border: none;
}
QComboBox::down-arrow, QDateTimeEdit::down-arrow { ${arrow_css} }
QComboBox#IconCombo {
    font-size: 16px; padding-top: 3px; padding-bottom: 3px;
    padding-${lead}: 10px; padding-${trail}: 28px;
}
QComboBox#IconCombo:focus {
    padding-top: 2px; padding-bottom: 2px;
    padding-${lead}: 9px; padding-${trail}: 27px;
}
QComboBox#IconCombo QAbstractItemView {
    font-size: 16px; padding: 4px;
}
QComboBox#IconCombo QAbstractItemView::item {
    min-height: 28px; padding: 3px 8px;
}
QComboBox QAbstractItemView {
    background-color: ${bg_surface}; color: ${text_primary}; border: 1px solid ${bstrong}; border-radius: 0px;
    padding: 4px; outline: 0px; selection-background-color: ${accent_soft}; selection-color: ${accent};
}
QCheckBox { spacing: 8px; font-size: 13px; font-weight: 500; color: ${text_primary}; outline: none; }
QCheckBox:focus { color: ${accent}; }
QCheckBox::indicator {
    width: 18px; height: 18px; background-color: ${bg_input}; border: 1.5px solid ${bstrong}; border-radius: 4px;
}
QCheckBox::indicator:hover, QCheckBox:focus::indicator { border: 2px solid ${accent}; }
QCheckBox::indicator:checked { background-color: ${accent}; border-color: ${accent}; ${check_css} }

/* ===== Menus ===== */
QMenu {
    background-color: ${bg_surface}; color: ${text_primary}; border: 1px solid ${bstrong}; border-radius: 0px;
    padding: 6px;
}
QMenu::item { padding: 7px 18px; margin: 1px 0px; border-radius: 6px; font-size: 12.5px; font-weight: 600; }
QMenu::item:selected { background-color: ${accent_soft}; color: ${accent}; }
QMenu::separator { height: 1px; background-color: ${border}; margin: 5px 4px; }

/* ===== Calendar widget / date editors ===== */
QCalendarWidget QWidget { background-color: ${bg_surface}; color: ${text_primary}; }
QCalendarWidget QToolButton {
    background-color: ${bg_surface_alt}; color: ${text_primary}; border: 1px solid ${border}; border-radius: 8px;
    padding: 4px 8px; font-weight: 700;
}
QCalendarWidget QToolButton:hover { background-color: ${bg_hover}; border-color: ${accent}; }
QCalendarWidget QAbstractItemView:enabled {
    background-color: ${bg_surface}; color: ${text_primary};
    selection-background-color: ${accent}; selection-color: ${accent_fg}; outline: 0px;
}

/* ===== Scrolling ===== */
QScrollArea { background-color: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: ${border}; min-height: 32px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: ${text_muted}; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: ${border}; min-width: 32px; border-radius: 4px; }
QScrollBar::handle:horizontal:hover { background: ${text_muted}; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ===== Typography ===== */
QLabel#PageTitle { color: ${text_primary}; font-size: 20px; font-weight: 800; }
QLabel#PageSubtitle { color: ${text_muted}; font-size: 12.5px; font-weight: 500; }
QLabel#FieldLabel { color: ${text_secondary}; font-size: 12px; font-weight: 700; }
QLabel#PanelTitle { color: ${accent}; font-size: 13px; font-weight: 800; }
QLabel#CardHeading { color: ${text_primary}; font-size: 13.5px; font-weight: 800; }
QLabel#SectionTitle { color: ${text_primary}; font-size: 15px; font-weight: 800; }
QLabel#SectionDesc { color: ${text_secondary}; font-size: 12.5px; font-weight: 500; }
QLabel#LatestNoteExcerpt { color: ${text_secondary}; font-size: 12px; font-weight: 500; }
QLabel#LatestNoteDate { color: ${text_muted}; font-size: 11.5px; font-weight: 600; }
QLabel#StickyBody { color: ${text_primary}; font-size: 14px; font-weight: 400; background: transparent; }
QLabel#StickyTime { color: ${text_muted}; font-size: 11.5px; font-weight: 500; }
QLabel#StatusText { color: ${text_secondary}; font-size: 12px; font-weight: 600; }
QLabel#WordCounter { color: ${text_secondary}; font-size: 12px; font-weight: 700; }
QLabel#WordCounter[valid="false"] { color: ${danger}; }
QLabel#StickyTagChip {
    background-color: ${bg_surface_alt}; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 8px;
    padding: 2px 8px; font-size: 11.5px; font-weight: 600;
}
QPushButton#StickyTagChip {
    background-color: ${bg_surface_alt}; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 8px;
    padding: 2px 9px; font-size: 11.5px; font-weight: 600;
}
QPushButton#StickyTagChip:hover {
    background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent};
}
QLabel#StatChip {
    background-color: ${bg_surface_alt}; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 10px;
    padding: 1px 8px; font-size: 11.5px; font-weight: 700;
}
QLabel#PinBadge {
    background-color: ${warning_soft}; color: ${warning}; border-radius: 8px;
    padding: 2px 8px; font-size: 11px; font-weight: 700;
}
QLabel#TypeBadge {
    background-color: ${accent_soft}; color: ${accent}; border-radius: 8px;
    padding: 2px 9px; font-size: 11.5px; font-weight: 700;
}
${type_badge_rules}
QLabel#IconBubble { background-color: ${accent_soft}; color: ${accent}; border-radius: 12px; font-size: 18px; }
QLabel#EmptyIcon { font-size: 40px; color: ${text_muted}; }
QLabel#EmptyTitle { color: ${text_primary}; font-size: 15px; font-weight: 800; }
QLabel#EmptyHint { color: ${text_muted}; font-size: 12.5px; font-weight: 500; }
QLabel#PaletteHint { color: ${text_muted}; font-size: 11.5px; font-weight: 600; }
QLabel#NoteImage { background-color: ${bg_surface_alt}; border-radius: 12px; }
QLabel#ImageThumb { background-color: ${bg_surface_alt}; border-radius: 8px; }
QLabel#CalWeekday { color: ${text_muted}; font-size: 11px; font-weight: 700; }
QLabel#CalDayNum { color: ${text_secondary}; font-size: 12px; font-weight: 700; }
QLabel#CalDayNum[today="true"] { background-color: ${accent}; color: ${accent_fg}; border-radius: 10px; }
QLabel#CalPeriod { color: ${text_primary}; font-size: 16px; font-weight: 800; }

/* ===== Cards & panels ===== */
QFrame#StickyNoteCard {
    background-color: ${bg_card_glass}; border: 1px solid ${border}; border-radius: 12px;
}
QFrame#StickyNoteCard:hover { background-color: ${bg_surface}; border: 1px solid ${accent}; }
QFrame#StickyNoteCard[pinned="true"] { background-color: ${pinned_bg_glass}; border: 1px solid ${pinned_border}; }
QFrame#StickyNoteCard[pinned="true"]:hover { border: 1px solid ${accent}; }
QFrame#StickyNoteCard[hidden_note="true"] { background-color: ${bg_card_alt_glass}; border: 1px dashed ${bstrong}; }
QFrame#NoteDetailCard { background-color: ${bg_card_glass}; border: 1px solid ${border}; border-radius: 14px; }
QFrame#CommentCard { background-color: ${bg_card_alt_glass}; border: 1px solid ${border_subtle}; border-radius: 12px; }
QFrame#CommentCard[selected="true"] { background-color: ${accent_soft}; border: 1px solid ${accent}; border-radius: 12px; }
QFrame#CommentSelectionBar {
    background-color: ${accent_soft}; border: 1px solid ${accent}; border-radius: 10px;
}
QFrame#FavStreamCard {
    background-color: ${bg_card_glass}; border: 1px solid ${border}; border-radius: 12px;
}
QFrame#FavStreamCard:hover { border: 1px solid ${accent}; }
QFrame#ForumSectionCard { background-color: ${bg_card_glass}; border: 1px solid ${border}; border-radius: 12px; }
QFrame#ForumSectionCard:hover { background-color: ${bg_surface}; border: 1px solid ${accent}; }
QFrame#ForumCategoryBox { background-color: ${bg_card_alt_glass}; border: 1px solid ${border_subtle}; border-radius: 14px; }
QFrame#ForumCategoryBox[collapsed="true"] { background-color: ${bg_card_glass}; border-color: ${border}; }
QFrame#ForumCategoryHeader { background-color: transparent; border: none; border-radius: 8px; }
QFrame#ForumCategoryHeader:hover { background-color: ${bg_hover}; }
QPushButton#SectionCollapseBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid transparent; border-radius: 6px;
    padding: 0px; font-size: 13px; font-weight: 700;
}
QPushButton#SectionCollapseBtn:hover {
    background-color: ${accent_soft}; color: ${accent}; border-color: ${border};
}
QFrame#ForumCategoryHeader { background-color: transparent; border: none; border-radius: 0px; }
QFrame#EditorSectionPanel { background-color: ${bg_surface_alt}; border: 1px solid ${border_subtle}; border-radius: 12px; }
QFrame#SubRowCard { background-color: ${bg_surface}; border: 1px solid ${border_subtle}; border-radius: 10px; }
QFrame#CoverBanner { background-color: transparent; border: none; border-radius: 0px; }
QFrame#EmptyState { background-color: transparent; border: 1px dashed ${bstrong}; border-radius: 14px; }
QFrame#GoogleImageTile { background-color: ${bg_surface}; border: 1px solid ${border}; border-radius: 12px; }
QFrame#GoogleImageTile:hover { background-color: ${bg_hover}; border: 1px solid ${accent}; }
QFrame#GoogleImageTile[selected="true"] { background-color: ${accent_soft}; border: 1px solid ${accent}; }
QFrame#GoogleImagePreview { background-color: ${bg_surface_alt}; border: 1px solid ${border}; border-radius: 12px; }
QFrame#CalCell { background-color: ${bg_surface}; border: 1px solid ${border_subtle}; border-radius: 10px; }
QFrame#CalCell[muted="true"] { background-color: ${bg_surface_alt}; }
QFrame#CalCell[today="true"] { border: 1px solid ${accent}; background-color: ${accent_soft}; }
QFrame#CalCell[busy="true"] { background-color: ${bg_surface}; border: 1px solid ${border}; }

/* ===== Sidebar items (icon + elided text + count inside a flat button) ===== */
QLabel#NbItemIcon { color: ${text_secondary}; font-size: 15px; background: transparent; }
QLabel#NbItemIcon[active="true"] { color: ${accent}; }
QLabel#NbItemText { color: ${text_secondary}; font-size: 13px; font-weight: 600; background: transparent; }
QLabel#NbItemText[dense="true"] { font-size: 12.5px; font-weight: 500; }
QLabel#NbItemText[active="true"] { color: ${accent}; font-weight: 700; }
QFrame#EdgeVerticalTab[active="true"] QLabel#NbItemIcon,
QFrame#EdgeVerticalTab[active="true"] QLabel#NbItemText {
    color: ${accent_fg}; font-weight: 800;
}
QLabel#NbItemCount {
    background-color: ${bg_surface_alt}; color: ${text_muted}; border-radius: 8px;
    padding: 0px 7px; font-size: 10.5px; font-weight: 700;
}
QLabel#NbItemCount[active="true"] { background-color: ${bg_surface}; color: ${accent}; }

/* ===== Reading view helpers ===== */
QLabel#QuoteText { color: ${text_primary}; font-size: 15px; font-style: italic; font-weight: 600; }
QLabel#MetaLine { color: ${text_secondary}; font-size: 12.5px; font-weight: 500; }
QLabel#MetaLineStrong { color: ${text_primary}; font-size: 13px; font-weight: 700; }
QLabel#UrlText { color: ${info}; font-size: 12px; font-weight: 600; }
QFrame#StickyNoteCard:focus, QFrame#ForumSectionCard:focus, QFrame#GoogleImageTile:focus {
    border: 2px solid ${accent};
}

/* ===== Calendar widgets ===== */
QPushButton#CalDayBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid transparent; border-radius: 6px;
    padding: 0px; font-size: 11.5px; font-weight: 600;
}
QPushButton#CalDayBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; }
QPushButton#CalDayBtn[busy="true"] { background-color: ${accent_soft}; color: ${accent}; font-weight: 800; }
QPushButton#CalDayBtn[today="true"] { border: 1px solid ${accent}; font-weight: 800; }
QPushButton#CalApptChip {
    background-color: ${accent_soft}; color: ${accent}; border: none; border-radius: 6px;
    padding: 3px 8px; font-size: 11.5px; font-weight: 700; text-align: ${talign};
}
QPushButton#CalApptChip:hover { background-color: ${accent}; color: ${accent_fg}; }
QLabel#BrandMarkLarge {
    background-color: ${accent}; color: ${accent_fg}; border-radius: 12px; font-size: 28px; font-weight: 800;
}

/* ===== Week / two-week grid (v1.1.9) ===== */
QFrame#CalHead { background-color: ${bg_surface_alt}; border: 1px solid ${border_subtle}; border-radius: 10px; }
QFrame#CalHead[today="true"] { background-color: ${accent_soft}; border: 1px solid ${accent}; }
QLabel#CalWeekdayFull { color: ${text_primary}; font-size: 12.5px; font-weight: 800; }
QFrame#CalHead[today="true"] QLabel#CalWeekdayFull { color: ${accent}; }
QLabel#CalHeadDate { color: ${text_muted}; font-size: 11px; font-weight: 600; }
QFrame#CalApptCard { background-color: ${accent_soft}; border: 1px solid transparent; border-radius: 8px; }
QFrame#CalApptCard:hover, QFrame#CalApptCard:focus { border: 1px solid ${accent}; }
QLabel#CalApptTime { color: ${accent}; font-size: 11px; font-weight: 800; }
QLabel#CalApptTitle { color: ${text_primary}; font-size: 12px; font-weight: 600; }
QLabel#CalCellEmpty { color: ${text_muted}; font-size: 12px; }

/* ===== Splash screen (v1.4.0 emerald & gold edition) ===== */
QWidget#NbSplashSolid { background-color: #04261D; }
QFrame#SplashCard {
    background-color: #04261D; border: 1px solid #1E6E54; border-radius: 16px;
}
QFrame#SplashCard[chrome="solid"] { border-radius: 0px; }
QFrame#SplashHero { background-color: transparent; border: none; border-radius: 0px; }
QFrame#SplashDock { background-color: #04261D; border: none; border-radius: 0px; }
QLabel#SplashBadge {
    background-color: rgba(4, 38, 29, 0.78); color: #F5CF74;
    border: 1px solid rgba(245, 207, 116, 0.48); border-radius: 10px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}
QLabel#BrandMarkXL {
    background-color: ${accent}; color: ${accent_fg}; border-radius: 14px; font-size: 32px; font-weight: 800;
}
QLabel#SplashTitle { color: #F6FBF8; font-size: 21px; font-weight: 800; }
QLabel#SplashTagline { color: #B4D8CA; font-size: 12.5px; font-weight: 500; }
QLabel#SplashStatus { color: #C9E7DB; font-size: 11.5px; font-weight: 600; }
QLabel#SplashFooter { color: #E2C378; font-size: 11.5px; font-weight: 600; }
QProgressBar#SplashProgress {
    background-color: #0C4334; border: none; border-radius: 4px; min-height: 6px; max-height: 6px; text-align: center;
}
QProgressBar#SplashProgress::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2CC796, stop:1 #F2C45A);
    border-radius: 4px;
}

/* ===== v1.3.0 Specialized Views (Currency, Units, Comparison, Environment, Bio, Engineering Sketch) ===== */
QFrame#CurrencyBar {
    background-color: ${bg_surface}; border: 1px solid ${border_subtle}; border-radius: 10px;
}
QLabel#RateBadge {
    background-color: ${info_soft}; color: ${info}; border-radius: 8px;
    padding: 3px 9px; font-size: 11.5px; font-weight: 700;
}
QLabel#UnitBadge {
    background-color: ${accent_soft}; color: ${accent}; border-radius: 8px;
    padding: 3px 9px; font-size: 11.5px; font-weight: 700;
}
QLabel#EnvSuitability {
    background-color: ${success_soft}; color: ${success}; border-radius: 8px;
    padding: 3px 10px; font-size: 11.5px; font-weight: 700;
}
QLabel#EnvSuitability[level="warn"] { background-color: ${warning_soft}; color: ${warning}; }
QLabel#EnvSuitability[level="danger"] { background-color: ${danger_soft}; color: ${danger}; }
QFrame#StatBox {
    background-color: ${bg_surface}; border: 1px solid ${border_subtle}; border-radius: 10px;
}
QFrame#CompTable {
    background-color: ${bg_surface}; border: 1px solid ${border}; border-radius: 10px;
}
QFrame#CompCell {
    background-color: ${bg_surface_alt}; border: 1px solid ${border_subtle}; border-radius: 8px;
}
QFrame#CompCell[recommended="true"] {
    background-color: ${accent_soft}; border: 1px solid ${accent};
}
QFrame#SketchCanvas {
    background-color: ${bg_surface}; border: 1px solid ${bstrong}; border-radius: 12px;
}

/* ===== Command palette ===== */
QFrame#PaletteCard { background-color: ${bg_surface}; border: 1px solid ${bstrong}; border-radius: 14px; }
QListWidget#PaletteList { background-color: transparent; border: none; outline: 0px; padding: 6px; }
QListWidget#PaletteList::item { padding: 9px 12px; border-radius: 8px; color: ${text_primary}; font-size: 13px; }
QListWidget#PaletteList::item:hover { background-color: ${bg_hover}; }
QListWidget#PaletteList::item:selected { background-color: ${accent_soft}; color: ${accent}; }

/* ===== v1.4.0 Title Bar Inline Search & Branded Actions ===== */
QLineEdit#TitleSearchInput {
    background-color: ${bg_card_glass}; color: ${text_primary}; border: 1px solid ${border}; border-radius: 14px;
    padding: 4px 14px; font-size: 12.5px; font-weight: 500;
}
QLineEdit#TitleSearchInput:hover { border-color: ${bstrong}; background-color: ${bg_surface}; }
QLineEdit#TitleSearchInput:focus { border: 2px solid ${accent}; background-color: ${bg_surface}; padding: 3px 13px; }
QFrame#WindowTitleBar[branded="true"] QLineEdit#TitleSearchInput {
    background-color: rgba(3, 24, 18, 0.56); color: #F6FBF8;
    border: 1px solid rgba(245, 207, 116, 0.34); border-radius: 16px;
    padding: 5px 16px; font-size: 13px; font-weight: 500;
    selection-background-color: #F5CF74; selection-color: #04261D;
}
QFrame#WindowTitleBar[branded="true"] QLineEdit#TitleSearchInput:hover {
    background-color: rgba(3, 24, 18, 0.72); border-color: rgba(245, 207, 116, 0.62);
}
QFrame#WindowTitleBar[branded="true"] QLineEdit#TitleSearchInput:focus {
    background-color: rgba(3, 24, 18, 0.88); border: 2px solid #F5CF74; padding: 4px 15px;
}
QPushButton#TitleActionBtn {
    background-color: rgba(255, 255, 255, 0.10); color: #F5CF74;
    border: 1px solid rgba(245, 207, 116, 0.30); border-radius: 16px;
    padding: 0px; font-size: 16px; font-weight: 700;
}
QPushButton#TitleActionBtn::menu-indicator { image: none; width: 0px; }
QPushButton#TitleActionBtn:hover {
    background-color: rgba(245, 207, 116, 0.22); border-color: #F5CF74; color: #FFF4D2;
}
QPushButton#TitleActionBtn:pressed {
    background-color: rgba(245, 207, 116, 0.34); border-color: #FFE299; color: #FFF4D2;
}
QPushButton#TitleActionBtn[active="true"] {
    background-color: #F5CF74; color: #04261D; border: 1px solid #FFE299;
}
QFrame#SearchSuggestPopup {
    background-color: ${bg_surface}; border: 1px solid ${bstrong}; border-radius: 12px;
}
QListWidget#SearchSuggestList {
    background-color: transparent; border: none; outline: 0px; padding: 4px;
}
QListWidget#SearchSuggestList::item {
    padding: 7px 10px; border-radius: 8px; color: ${text_primary}; font-size: 12.5px;
}
QListWidget#SearchSuggestList::item:hover { background-color: ${bg_hover}; }
QListWidget#SearchSuggestList::item:selected { background-color: ${accent_soft}; color: ${accent}; }
QPushButton#TitleFavBtn {
    background-color: ${bg_card_glass}; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 12px;
    padding: 3px 10px; font-size: 11.5px; font-weight: 600;
}
QPushButton#TitleFavBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; border-color: ${bstrong}; }
QPushButton#TitleFavBtn[active="true"] { background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent}; font-weight: 700; }
QPushButton#TitleFavMenuBtn {
    background-color: transparent; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 12px;
    padding: 3px 10px; font-size: 11.5px; font-weight: 700;
}
QPushButton#TitleFavMenuBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; border-color: ${bstrong}; }

/* ===== v1.4.0 OS Taskbar, Open Items & Statistics ===== */
QPushButton#TaskbarBtn {
    background-color: ${bg_card_glass}; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 8px;
    padding: 0px; font-size: 15px; font-weight: 600;
}
QPushButton#TaskbarBtn:hover { background-color: ${bg_hover}; color: ${text_primary}; border-color: ${bstrong}; }
QPushButton#TaskbarBtn[active="true"] {
    background-color: ${accent_soft}; color: ${accent}; border: 1px solid ${accent}; font-weight: 700;
}
QFrame#TaskbarTab {
    background-color: ${bg_card_glass}; border: 1px solid ${border}; border-radius: 10px;
}
QFrame#TaskbarTab:hover { background-color: ${bg_hover}; border-color: ${bstrong}; }
QFrame#TaskbarTab[active="true"] {
    background-color: ${accent}; border: 1px solid ${accent};
}
QPushButton#TaskbarActiveItem {
    background-color: transparent; color: ${text_secondary}; border: none; border-radius: 8px;
    padding: 2px 8px; font-size: 12px; font-weight: 600; text-align: ${talign};
}
QPushButton#TaskbarActiveItem:hover { background-color: transparent; color: ${text_primary}; }
QPushButton#TaskbarActiveItem[active="true"] {
    background-color: transparent; color: ${accent_fg}; font-weight: 800;
}
QPushButton#TaskbarTabClose {
    background-color: transparent; color: ${text_muted}; border: none; border-radius: 6px;
    padding: 0px; font-size: 10px; font-weight: 700;
}
QPushButton#TaskbarTabClose:hover { background-color: ${danger_soft}; color: ${danger}; }
QPushButton#TaskbarTabClose[active="true"] { color: ${accent_fg}; }
QPushButton#TaskbarTabClose[active="true"]:hover { background-color: ${accent_hover}; color: ${accent_fg}; }
QPushButton#TaskbarNewTabBtn {
    background-color: ${bg_card_glass}; color: ${text_secondary}; border: 1px solid ${border_subtle}; border-radius: 8px;
    padding: 0px; font-size: 14px; font-weight: 700;
}
QPushButton#TaskbarNewTabBtn:hover { background-color: ${accent_soft}; color: ${accent}; border-color: ${accent}; }
QPushButton#TaskbarStatsBtn {
    background-color: ${bg_card_glass}; color: ${text_primary}; border: 1px solid ${border}; border-radius: 8px;
    padding: 0px; font-size: 15px; font-weight: 700;
}
QPushButton#TaskbarStatsBtn:hover { background-color: ${accent_soft}; color: ${accent}; border-color: ${accent}; }
QTextEdit#NarrativeStatsText {
    background-color: ${bg_surface_alt}; color: ${text_primary}; border: 1px solid ${border_subtle}; border-radius: 12px;
    padding: 12px 14px; font-size: 13.5px;
}
QFrame#StatsMetricCard {
    background-color: ${bg_surface_alt}; border: 1px solid ${border_subtle}; border-radius: 10px;
}

/* ===== v1.4.0 Voice Notes & Sequential Audio Radio ===== */
QFrame#AudioClipCard {
    background-color: ${bg_surface}; border: 1px solid ${border}; border-radius: 10px;
}
QFrame#AudioClipCard[playing="true"] {
    background-color: ${accent_soft}; border: 1px solid ${accent};
}
QFrame#AudioRadioBar {
    background-color: ${bg_card_glass}; border: none; border-top: 1px solid ${accent}; border-radius: 0px;
}
QPushButton#RadioTrackBtn {
    background-color: ${bg_surface_alt}; color: ${text_primary}; border: 1px solid ${border_subtle}; border-radius: 8px;
    padding: 3px 10px; font-size: 12px; font-weight: 600; text-align: ${talign};
}
QPushButton#RadioTrackBtn:hover { background-color: ${bg_hover}; border-color: ${accent}; color: ${accent}; }
QPushButton#RadioTrackBtn:disabled { background-color: transparent; border-color: transparent; color: ${text_muted}; }
QPushButton#AudioRecBtn {
    background-color: ${bg_surface}; color: ${text_primary}; border: 1px solid ${border}; border-radius: 8px;
    padding: 4px 10px; font-size: 12px; font-weight: 700;
}
QPushButton#AudioRecBtn[compact="true"] { padding: 0px; font-size: 14px; }
QPushButton#AudioRecBtn:hover { background-color: ${bg_hover}; border-color: ${bstrong}; }
QPushButton#AudioRecBtn[recording="true"] {
    background-color: ${danger}; color: #FFFFFF; border: 1px solid ${danger};
}
QPushButton#AudioPlayBtn {
    background-color: ${accent}; color: ${accent_fg}; border: none; border-radius: 12px;
    padding: 0px; font-size: 12px; font-weight: 700;
}
QPushButton#AudioPlayBtn:hover { background-color: ${accent_hover}; }
QLabel#VoiceIconBadge {
    background-color: ${accent_soft}; border: 1px solid ${border}; border-radius: 8px;
    font-size: 18px; padding: 1px;
}
QFrame#HomeVoiceSyncBanner {
    background-color: ${bg_surface}; border: 1px solid ${border}; border-radius: 12px;
}
QSlider#RadioSeekSlider::groove:horizontal, QSlider#RadioVolSlider::groove:horizontal {
    background-color: ${border}; height: 4px; border-radius: 4px;
}
QSlider#RadioSeekSlider::sub-page:horizontal, QSlider#RadioVolSlider::sub-page:horizontal {
    background-color: ${accent}; height: 4px; border-radius: 4px;
}
QSlider#RadioSeekSlider::handle:horizontal, QSlider#RadioVolSlider::handle:horizontal {
    background-color: ${accent}; border: 1px solid ${bg_surface}; width: 12px; height: 12px;
    margin: -4px 0; border-radius: 6px;
}
QSlider#RadioSeekSlider::handle:horizontal:hover, QSlider#RadioVolSlider::handle:horizontal:hover {
    background-color: ${accent_hover};
}
""")


def build_qss(theme: str = "light", rtl: bool = True, scheme: str = "emerald") -> str:
    """Render the full application style sheet for a theme mode and colour scheme."""
    p = get_palette(theme, scheme)
    bstrong = p.border_strong or p.border
    arrow = _arrow_png(p.text_secondary)
    tick = _check_png(p.accent_fg)

    type_rules = "\n".join(
        f'QLabel#TypeBadge[note_type="{key}"] {{ background-color: {bg}; color: {fg}; }}'
        for key, (bg, fg) in note_type_colors(p).items()
    )
    tokens = {
        "font": FONT_STACK,
        # Direction-aware tokens: QSS left/right are physical and are NOT mirrored by Qt in RTL.
        "talign": "right" if rtl else "left",
        "lead": "right" if rtl else "left",
        "trail": "left" if rtl else "right",
        # Letter-spacing breaks the flow of cursive Arabic script, so it is switched off in RTL.
        "tracking": "0px" if rtl else "0.6px",
        "bstrong": bstrong,
        "accent_press": mix(p.accent_hover, "#000000" if not p.is_dark else "#FFFFFF", 0.12),
        "arrow_css": f'image: url("{arrow}"); width: 12px; height: 8px;' if arrow else "",
        "check_css": f'image: url("{tick}");' if tick else "",
        "pinned_bg": mix(p.bg_surface, p.accent_soft, 0.55),
        "pinned_bg_glass": rgba(mix(p.bg_surface, p.accent_soft, 0.55), 0.90),
        "pinned_border": mix(p.border, p.accent, 0.45),
        "bg_content_glass": rgba(p.bg_surface, 0.62 if not p.is_dark else 0.70),
        "bg_card_glass": rgba(p.bg_surface, 0.90 if not p.is_dark else 0.90),
        "bg_card_alt_glass": rgba(p.bg_surface_alt, 0.84 if not p.is_dark else 0.86),
        "type_badge_rules": type_rules,
    }
    for field in (
        "bg_canvas", "bg_surface", "bg_surface_alt", "bg_hover", "bg_input", "border", "border_subtle",
        "text_primary", "text_secondary", "text_muted", "accent", "accent_hover", "accent_soft", "accent_fg",
        "success", "success_soft", "warning", "warning_soft", "danger", "danger_soft", "info", "info_soft",
    ):
        tokens[field] = getattr(p, field)
    return _QSS.substitute(tokens)
