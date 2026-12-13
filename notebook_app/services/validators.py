"""Domain payload validators, text/tag helpers, coordinate parsers, and geometry/statistics calculators."""

from __future__ import annotations

import json
import math
import re
import statistics
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from notebook_app.services.unit_service import TEMPERATURE_UNITS, UNIT_FACTORS, UnitService
from notebook_app.services.weather_service import WeatherService, assess_water_suitability, fetch_weather_for_coords

SUPPORTED_METER_TYPES: tuple[str, ...] = ("electricity", "water", "gas", "fuel", "internet", "general")
SUPPORTED_ENV_KINDS: tuple[str, ...] = ("weather", "water", "soil", "combined")
SUPPORTED_SHAPES_3D: tuple[str, ...] = ("prism", "cylinder", "cone", "sphere")

DEFAULT_BIO_TEMPLATES: list[dict[str, Any]] = [
    {"name": "نمو خضري وزهري / Vegetative & Floral", "domain": "botany", "fields": [
        {"name": "عدد الأوراق / Leaf Count", "unit": "count", "category": "vegetative"},
        {"name": "مساحة مسطح الورقة / Leaf Area", "unit": "cm2", "category": "vegetative"},
        {"name": "عدد الأزهار بالمتر المربع / Flowers per m²", "unit": "count/m2", "category": "floral"},
        {"name": "طول النبات / Plant Height", "unit": "cm", "category": "vegetative"},
    ]},
    {"name": "جودة ومحصول / Yield & Quality", "domain": "production", "fields": [
        {"name": "نسبة الرطوبة / Moisture %", "unit": "%", "category": "quality"},
        {"name": "الوزن الطازج للعينة / Fresh Weight", "unit": "g", "category": "yield"},
        {"name": "الوزن الجاف للعينة / Dry Weight", "unit": "g", "category": "yield"},
        {"name": "درجة الجودة / Quality Grade", "unit": "score", "category": "quality"},
    ]},
    {"name": "تجربة مخبرية وإنتاج / Lab & Batch QC", "domain": "lab", "fields": [
        {"name": "وزن العينة / Sample Mass", "unit": "g", "category": "physical"},
        {"name": "حجم العينة / Sample Volume", "unit": "ml", "category": "physical"},
        {"name": "نسبة النقاء / Purity", "unit": "%", "category": "quality"},
        {"name": "زمن التفاعل / Reaction Time", "unit": "min", "category": "process"},
    ]},
]

NOTE_MIN_WORDS = 2
NOTE_MAX_WORDS = 250
COMPOUND_TITLE_MAX_WORDS = 25
SECTION_LIST_EXCERPT_WORDS = 25
IMAGE_CAPTION_MAX_WORDS = 5
MAX_IMAGES_PER_NOTE = 2
DEFAULT_PAGE_SIZE = 5

SUPPORTED_NOTE_TYPES: tuple[str, ...] = (
    "simple", "contact", "location", "bookmark", "citation", "procedure", "appointment",
    "meter", "product", "comparison", "environment", "bio", "engineering",
)
SUPPORTED_GEOMETRY_TYPES: tuple[str, ...] = ("point", "path", "rectangle", "polygon")
SUPPORTED_ADDRESS_SLOTS: tuple[str, ...] = ("none", "home", "work", "custom")
SUPPORTED_SOURCE_KINDS: tuple[str, ...] = ("printed", "electronic", "website")
SUPPORTED_PROCEDURE_DOMAINS: tuple[str, ...] = ("general", "cooking", "fertilization", "pest_control")
SUPPORTED_DURATION_UNITS: tuple[str, ...] = ("minutes", "hours", "days")
SUPPORTED_APPOINTMENT_STATUSES: tuple[str, ...] = ("scheduled", "completed", "cancelled")
SUPPORTED_CALENDAR_VIEWS: tuple[str, ...] = ("year", "month", "two_weeks", "week", "day", "hours")

COVER_PRESETS: dict[str, tuple[str, str, str]] = {
    "emerald_grid": ("#065A42", "#0A7456", "#F5B63F"),
    "gold_horizon": ("#774505", "#955807", "#F5B63F"),
    "ocean_wave": ("#0F356E", "#1B5FC4", "#7CC8FA"),
    "forest_canopy": ("#2C4607", "#476F0F", "#B3D95A"),
    "terracotta_dunes": ("#7A270B", "#B03E17", "#F59868"),
    "royal_night": ("#351F7D", "#5B3BC4", "#B0A2FA"),
}

WINDOW_PATTERNS: tuple[str, ...] = (
    "geometric",
    "dots",
    "grid",
    "waves",
    "diagonal",
    "hexagons",
    "none",
)

_BBCODE_RE = re.compile(r"\[/?(?:b|i|u|quote|list|code|\*)\]", flags=re.IGNORECASE)


def strip_forum_markup(text: str) -> str:
    return re.sub(r"\s+", " ", _BBCODE_RE.sub(" ", text or "")).strip()


def count_words(text: str) -> int:
    clean = strip_forum_markup(text)
    return len(clean.split()) if clean else 0


def first_n_words(text: str, n: int) -> str:
    words = strip_forum_markup(text).split()
    if len(words) <= n:
        return " ".join(words)
    return " ".join(words[:n]) + "…"


def clamp_caption_5_words(text: str) -> str:
    words = (text or "").strip().split()
    return " ".join(words[:IMAGE_CAPTION_MAX_WORDS])


def split_tags(raw: str) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[,،;|\n]+", raw)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        tok = p.strip().lstrip("#").strip()
        if tok and tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok)
    return out


def normalize_tags(raw: str) -> str:
    return "، ".join(split_tags(raw))


def validate_note_body(body: str, note_type: str = "simple") -> str:
    clean = (body or "").strip()
    wc = count_words(clean)
    ntype = (note_type or "simple").strip().lower()
    if ntype == "simple":
        if wc < NOTE_MIN_WORDS:
            raise ValueError(f"NOTE_TOO_SHORT:{wc}:{NOTE_MIN_WORDS}")
        if wc > NOTE_MAX_WORDS:
            raise ValueError(f"NOTE_TOO_LONG:{wc}:{NOTE_MAX_WORDS}")
    else:
        if wc < 1:
            raise ValueError("COMPOUND_TITLE_REQUIRED")
        if wc > COMPOUND_TITLE_MAX_WORDS:
            raise ValueError(f"COMPOUND_TITLE_TOO_LONG:{wc}:{COMPOUND_TITLE_MAX_WORDS}")
    return clean


def normalize_bookmark_url(raw_url: str) -> str:
    u = (raw_url or "").strip()
    if not u or any(ch.isspace() for ch in u):
        return ""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", u):
        parsed = urlsplit(u)
        if parsed.scheme.lower() not in ("http", "https"):
            return ""
    else:
        u = "https://" + u
        parsed = urlsplit(u)
    host = (parsed.hostname or "").strip()
    if not host or not host.strip("."):
        return ""
    if host.lower() != "localhost" and "." not in host:
        return ""
    if host.startswith(".") or host.endswith(".") or ".." in host:
        return ""
    return u


def validate_bookmark_payload(bookmark_data: dict[str, Any] | None) -> dict[str, str]:
    data = bookmark_data or {}
    url = normalize_bookmark_url(str(data.get("url") or ""))
    if not url:
        raise ValueError("BOOKMARK_URL_REQUIRED")
    return {
        "url": url,
        "site_name": str(data.get("site_name") or "").strip(),
        "notes_summary": str(data.get("notes_summary") or "").strip(),
    }


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def normalize_rectangle_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(points) == 2:
        lat1, lng1 = float(points[0]["latitude"]), float(points[0]["longitude"])
        lat2, lng2 = float(points[1]["latitude"]), float(points[1]["longitude"])
        min_lat, max_lat = min(lat1, lat2), max(lat1, lat2)
        min_lng, max_lng = min(lng1, lng2), max(lng1, lng2)
        return [
            {"latitude": max_lat, "longitude": min_lng, "label": "NW"},
            {"latitude": max_lat, "longitude": max_lng, "label": "NE"},
            {"latitude": min_lat, "longitude": max_lng, "label": "SE"},
            {"latitude": min_lat, "longitude": min_lng, "label": "SW"},
        ]
    return [dict(p) for p in points]


def compute_location_metrics(geometry_type: str, points: list[dict[str, Any]]) -> dict[str, Any]:
    gtype = (geometry_type or "point").strip().lower()
    pts = normalize_rectangle_points(points) if gtype == "rectangle" else points
    n = len(pts)
    if n == 0:
        return {"points_count": 0, "length_m": 0.0, "area_m2": 0.0, "center_lat": None, "center_lng": None}

    clat = sum(float(p["latitude"]) for p in pts) / n
    clng = sum(float(p["longitude"]) for p in pts) / n
    length_m = 0.0
    area_m2 = 0.0

    if gtype == "path" and n >= 2:
        for i in range(n - 1):
            length_m += haversine_meters(
                float(pts[i]["latitude"]), float(pts[i]["longitude"]),
                float(pts[i + 1]["latitude"]), float(pts[i + 1]["longitude"]),
            )
    elif gtype in ("rectangle", "polygon") and n >= 3:
        for i in range(n):
            j = (i + 1) % n
            length_m += haversine_meters(
                float(pts[i]["latitude"]), float(pts[i]["longitude"]),
                float(pts[j]["latitude"]), float(pts[j]["longitude"]),
            )
        cos_lat = math.cos(math.radians(clat))
        m_per_deg_lat = 111132.92
        m_per_deg_lng = 111412.84 * cos_lat
        xy = [(float(p["longitude"]) * m_per_deg_lng, float(p["latitude"]) * m_per_deg_lat) for p in pts]
        shoelace = 0.0
        for i in range(n):
            j = (i + 1) % n
            shoelace += xy[i][0] * xy[j][1] - xy[j][0] * xy[i][1]
        area_m2 = abs(shoelace) * 0.5

    return {
        "points_count": len(points),
        "length_m": round(length_m, 2),
        "area_m2": round(area_m2, 2),
        "center_lat": round(clat, 6),
        "center_lng": round(clng, 6),
    }


def validate_location_payload(location_data: dict[str, Any] | None) -> dict[str, Any]:
    data = location_data or {}
    gtype = str(data.get("geometry_type") or "point").strip().lower()
    if gtype not in SUPPORTED_GEOMETRY_TYPES:
        gtype = "point"
    slot = str(data.get("address_slot") or "none").strip().lower()
    if slot not in SUPPORTED_ADDRESS_SLOTS:
        slot = "none"

    clean_pts: list[dict[str, Any]] = []
    for p in data.get("points") or []:
        try:
            lat = float(p["latitude"])
            lng = float(p["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(lat) and math.isfinite(lng) and -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
            clean_pts.append({"latitude": round(lat, 6), "longitude": round(lng, 6), "label": str(p.get("label") or "").strip()})

    if gtype == "point" and len(clean_pts) < 1:
        raise ValueError("LOCATION_NEEDS_1_POINT")
    if gtype in ("path", "rectangle") and len(clean_pts) < 2:
        raise ValueError("LOCATION_NEEDS_2_POINTS")
    if gtype == "polygon" and len(clean_pts) < 3:
        raise ValueError("LOCATION_NEEDS_3_POINTS")

    clean_cid = _safe_opt_int(data.get("contact_note_id"))
    return {
        "geometry_type": gtype,
        "address_text": str(data.get("address_text") or "").strip(),
        "contact_note_id": clean_cid,
        "address_slot": slot,
        "notes": str(data.get("notes") or "").strip(),
        "points": clean_pts,
    }


def _dms_to_decimal(deg: float, mins: float, secs: float, hemi: str) -> float:
    val = abs(deg) + (abs(mins) / 60.0) + (abs(secs) / 3600.0)
    if deg < 0 or hemi.strip().upper() in ("S", "W", "ج", "جنوب", "غ", "غرب"):
        val = -val
    return val


def _valid_lat_lng(lat: float, lng: float) -> bool:
    return math.isfinite(lat) and math.isfinite(lng) and -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0


def parse_copied_coordinates(raw_text: str) -> list[dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return []
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    results: list[dict[str, Any]] = []

    def _add(lat: float, lng: float, label: str = "") -> None:
        if _valid_lat_lng(lat, lng):
            results.append({"latitude": round(lat, 6), "longitude": round(lng, 6), "label": label})

    kml_blocks = re.findall(r"<coordinates>(.*?)</coordinates>", text, flags=re.IGNORECASE | re.DOTALL)
    if kml_blocks:
        for blk in kml_blocks:
            for token in re.split(r"\s+", blk.strip()):
                parts = token.split(",")
                if len(parts) >= 2:
                    try:
                        _add(float(parts[1]), float(parts[0]))
                    except ValueError:
                        pass
        if results:
            return results

    wkt_m = re.search(r"\b(?:POINT|LINESTRING|POLYGON)\s*\((.+)\)", text, flags=re.IGNORECASE | re.DOTALL)
    if wkt_m:
        inner = wkt_m.group(1).replace("(", " ").replace(")", " ")
        for pair in inner.split(","):
            nums = re.findall(r"[-+]?\d+(?:\.\d+)?", pair)
            if len(nums) >= 2:
                try:
                    _add(float(nums[1]), float(nums[0]))
                except ValueError:
                    pass
        if results:
            return results

    gm_pins = re.findall(r"!3d([-+]?\d+\.\d+)!4d([-+]?\d+\.\d+)", text)
    if gm_pins:
        for s_lat, s_lng in gm_pins:
            _add(float(s_lat), float(s_lng))
        if results:
            return results

    if "/dir/" in text:
        dir_part = text.split("/dir/", 1)[1].split("/@", 1)[0]
        for s_lat, s_lng in re.findall(r"([-+]?\d+\.\d+)\s*,\s*([-+]?\d+\.\d+)", dir_part):
            _add(float(s_lat), float(s_lng))
        if results:
            return results

    osm_hash = re.search(r"#map=\d+(?:\.\d+)?/([-+]?\d+\.\d+)/([-+]?\d+\.\d+)", text)
    if osm_hash:
        _add(float(osm_hash.group(1)), float(osm_hash.group(2)))
        if results:
            return results
    osm_lat = re.search(r"[?&]mlat=([-+]?\d+\.\d+)", text)
    osm_lon = re.search(r"[?&]mlon=([-+]?\d+\.\d+)", text)
    if osm_lat and osm_lon:
        _add(float(osm_lat.group(1)), float(osm_lon.group(1)))
        if results:
            return results

    bing_m = re.search(r"[?&]cp=([-+]?\d+\.\d+)~([-+]?\d+\.\d+)", text)
    if bing_m:
        _add(float(bing_m.group(1)), float(bing_m.group(2)))
        if results:
            return results

    url_pairs = re.findall(r"(?:@|[?&](?:q|ll|sll|center)=|geo:)([-+]?\d+\.\d+)\s*,\s*([-+]?\d+\.\d+)", text, flags=re.IGNORECASE)
    if url_pairs:
        for s_lat, s_lng in url_pairs:
            _add(float(s_lat), float(s_lng))
        if results:
            return results

    dms_pat = re.compile(r"(\d{1,3})\s*[°º]\s*(\d{1,2})\s*[′']\s*(\d{1,2}(?:\.\d+)?)\s*[″\"]?\s*([NSEWnsew]|شمال|جنوب|شرق|غرب|[شجغ])")
    dms_matches = dms_pat.findall(text)
    if len(dms_matches) >= 2:
        for i in range(0, len(dms_matches) - 1, 2):
            d1, m1, s1, h1 = dms_matches[i]
            d2, m2, s2, h2 = dms_matches[i + 1]
            v1 = _dms_to_decimal(float(d1), float(m1), float(s1), h1)
            v2 = _dms_to_decimal(float(d2), float(m2), float(s2), h2)
            _add(v2, v1) if h1.upper() in ("E", "W", "شرق", "غرب", "غ") else _add(v1, v2)
        if results:
            return results

    dir_dec = re.findall(r"([-+]?\d{1,3}(?:\.\d+\s*[°º]?|[°º]))\s*([NSEWnsew]|شمال|جنوب|شرق|غرب|[شجغ])\b", text)
    if len(dir_dec) >= 2:
        for i in range(0, len(dir_dec) - 1, 2):
            v1 = _dms_to_decimal(float(dir_dec[i][0].rstrip("°º ")), 0.0, 0.0, dir_dec[i][1])
            v2 = _dms_to_decimal(float(dir_dec[i + 1][0].rstrip("°º ")), 0.0, 0.0, dir_dec[i + 1][1])
            _add(v2, v1) if dir_dec[i][1].upper() in ("E", "W", "شرق", "غرب", "غ") else _add(v1, v2)
        if results:
            return results

    for line in text.splitlines():
        clean_line = line.replace("،", ",").replace(";", ",").strip()
        if not clean_line:
            continue
        for s_lat, s_lng in re.findall(r"([-+]?\d{1,3}\.\d+)\s*[, \t]+\s*([-+]?\d{1,3}\.\d+)", clean_line):
            _add(float(s_lat), float(s_lng))
    return results


def validate_citation_payload(citation_data: dict[str, Any] | None) -> dict[str, Any]:
    data = citation_data or {}
    quote_text = str(data.get("quote_text") or "").strip()
    if not quote_text:
        raise ValueError("CITATION_QUOTE_REQUIRED")
    ref_name = str(data.get("reference_name") or "").strip()
    if not ref_name:
        raise ValueError("CITATION_REFERENCE_NAME_REQUIRED")
    skind = str(data.get("source_kind") or "printed").strip().lower()
    if skind not in SUPPORTED_SOURCE_KINDS:
        skind = "printed"
    raw_url = str(data.get("source_url") or "").strip()
    clean_url = normalize_bookmark_url(raw_url) if raw_url else ""
    clean_custom: list[dict[str, str]] = []
    for item in data.get("custom_details") or []:
        k = str(item.get("field_name") or "").strip()
        v = str(item.get("field_value") or "").strip()
        if k:
            clean_custom.append({"field_name": k, "field_value": v})
    return {
        "quote_text": quote_text,
        "source_kind": skind,
        "reference_name": ref_name,
        "author": str(data.get("author") or "").strip(),
        "publication_year": str(data.get("publication_year") or "").strip(),
        "source_url": clean_url,
        "page_or_location": str(data.get("page_or_location") or "").strip(),
        "custom_details": clean_custom,
    }


def _to_minutes(val: float, unit: str) -> float:
    u = (unit or "minutes").strip().lower()
    if u == "days":
        return val * 1440.0
    if u == "hours":
        return val * 60.0
    return val


def format_offset_minutes(total_mins: float) -> str:
    total = int(round(max(0.0, float(total_mins))))
    days, rem = divmod(total, 1440)
    hours, mins = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if mins or not parts:
        parts.append(f"{mins}m")
    return " ".join(parts)


def validate_procedure_payload(procedure_data: dict[str, Any] | None) -> dict[str, Any]:
    data = procedure_data or {}
    domain = str(data.get("domain") or "general").strip().lower()
    if domain not in SUPPORTED_PROCEDURE_DOMAINS:
        domain = "general"

    clean_ings: list[dict[str, Any]] = []
    for raw_i in data.get("ingredients") or []:
        name = str(raw_i.get("name") or "").strip()
        if not name:
            continue
        qty = max(0.0, _safe_float(raw_i.get("quantity"), 0.0))
        parts = max(1, _safe_opt_int(raw_i.get("split_parts")) or 1)
        clean_ings.append({
            "name": name,
            "quantity": qty,
            "unit": str(raw_i.get("unit") or "").strip(),
            "split_parts": parts,
            "notes": str(raw_i.get("notes") or "").strip(),
        })

    clean_steps: list[dict[str, Any]] = []
    for raw_s in data.get("steps") or []:
        instr = str(raw_s.get("instruction") or "").strip()
        if not instr:
            continue
        dval = max(0.0, _safe_float(raw_s.get("duration_value"), 0.0))
        dunit = str(raw_s.get("duration_unit") or "minutes").strip().lower()
        if dunit not in SUPPORTED_DURATION_UNITS:
            dunit = "minutes"
        clean_steps.append({"instruction": instr, "duration_value": dval, "duration_unit": dunit})

    if not clean_ings and not clean_steps:
        raise ValueError("PROCEDURE_REQUIRES_INGREDIENT_OR_STEP")

    return {
        "domain": domain,
        "default_splits": max(1, _safe_opt_int(data.get("default_splits")) or 1),
        "summary_notes": str(data.get("summary_notes") or "").strip(),
        "ingredients": clean_ings,
        "steps": clean_steps,
    }


def _parse_iso_dt(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    s = str(raw or "").strip()
    if not s:
        raise ValueError("APPOINTMENT_DATETIME_REQUIRED")
    s_norm = re.sub(r"\s+([+-]\d{2}:?\d{2}|Z)$", r"\1", s)
    s_norm = s_norm.replace(" ", "T", 1)
    if s_norm.endswith("Z"):
        s_norm = s_norm[:-1] + "+00:00"
    dt = datetime.fromisoformat(s_norm)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def validate_appointment_payload(appointment_data: dict[str, Any] | None) -> dict[str, Any]:
    data = appointment_data or {}
    start_dt = _parse_iso_dt(data.get("start_at"))
    end_raw = data.get("end_at")
    end_dt = _parse_iso_dt(end_raw) if end_raw else start_dt
    if end_dt < start_dt:
        raise ValueError("APPOINTMENT_END_BEFORE_START")
    status = str(data.get("status") or "scheduled").strip().lower()
    if status not in SUPPORTED_APPOINTMENT_STATUSES:
        status = "scheduled"
    clean_linked = _safe_opt_int(data.get("linked_note_id"))
    return {
        "start_at": start_dt,
        "end_at": end_dt,
        "is_all_day": bool(data.get("is_all_day", False)),
        "linked_note_id": clean_linked,
        "location_text": str(data.get("location_text") or "").strip(),
        "status": status,
    }


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val in (None, ""):
            return default
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _safe_opt_float(val: Any) -> float | None:
    try:
        if val in (None, ""):
            return None
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_opt_int(val: Any) -> int | None:
    if val in (None, "", 0, "0"):
        return None
    try:
        iv = int(val)
        return iv if iv > 0 else None
    except (TypeError, ValueError):
        return None


def validate_contact_payload(contact_data: dict[str, Any] | None) -> dict[str, Any]:
    data = contact_data or {}
    raw_lat = data.get("latitude")
    raw_lng = data.get("longitude")
    lat = _safe_opt_float(raw_lat) if str(raw_lat or "").strip() else None
    lng = _safe_opt_float(raw_lng) if str(raw_lng or "").strip() else None
    if str(raw_lat or "").strip() and (lat is None or not (-90.0 <= lat <= 90.0)):
        raise ValueError("INVALID_CONTACT_COORDINATES")
    if str(raw_lng or "").strip() and (lng is None or not (-180.0 <= lng <= 180.0)):
        raise ValueError("INVALID_CONTACT_COORDINATES")
    clean_phones = []
    for ph in data.get("phones") or []:
        num = str(ph.get("phone_number") or "").strip()
        if num:
            clean_phones.append({"label": str(ph.get("label") or "Mobile").strip() or "Mobile", "phone_number": num})
    clean_sites = []
    for ws in data.get("websites") or []:
        raw_u = str(ws.get("url") or "").strip()
        if raw_u:
            clean_u = normalize_bookmark_url(raw_u)
            if clean_u:
                clean_sites.append({"label": str(ws.get("label") or "Website").strip() or "Website", "url": clean_u})
    return {
        "full_name": str(data.get("full_name") or "").strip(),
        "email": str(data.get("email") or "").strip(),
        "home_address": str(data.get("home_address") or "").strip(),
        "work_address": str(data.get("work_address") or "").strip(),
        "latitude": lat,
        "longitude": lng,
        "notes": str(data.get("notes") or "").strip(),
        "phones": clean_phones,
        "websites": clean_sites,
    }


def validate_meter_payload(meter_data: dict[str, Any] | None) -> dict[str, Any]:
    data = meter_data or {}
    mtype = str(data.get("meter_type") or "electricity").strip().lower()
    if mtype not in SUPPORTED_METER_TYPES:
        mtype = "general"
    clean_readings = []
    for r in data.get("readings") or []:
        val = _safe_opt_float(r.get("value"))
        if val is not None:
            clean_readings.append({"reading_date": str(r.get("reading_date") or "").strip(), "value": val, "note": str(r.get("note") or "").strip()})
    return {
        "meter_type": mtype,
        "meter_number": str(data.get("meter_number") or "").strip(),
        "unit": str(data.get("unit") or "kWh").strip() or "kWh",
        "unit_price": max(0.0, _safe_float(data.get("unit_price"), 0.0)),
        "currency": str(data.get("currency") or "EGP").strip().upper() or "EGP",
        "notes": str(data.get("notes") or "").strip(),
        "readings": clean_readings,
    }


def compute_meter_metrics(readings: list[dict[str, Any]], unit_price: float = 0.0) -> dict[str, Any]:
    if not readings:
        return {"readings_with_delta": [], "total_consumption": 0.0, "avg_daily": 0.0, "estimated_cost": 0.0}

    def _parse_d(r: dict[str, Any]) -> datetime | None:
        d_str = str(r.get("reading_date") or "").strip()
        if len(d_str) >= 10:
            try:
                return datetime.fromisoformat(d_str[:10])
            except ValueError:
                return None
        return None

    ordered = sorted(
        enumerate(readings),
        key=lambda item: (0, _parse_d(item[1]), item[0]) if _parse_d(item[1]) is not None else (1, datetime.min, item[0]),
    )
    enriched, total_cons, total_days, prev_val, prev_dt = [], 0.0, 0, None, None
    for _, r in ordered:
        v = _safe_float(r.get("value"), 0.0)
        cur_dt = _parse_d(r)
        delta = round(v - prev_val, 3) if prev_val is not None else 0.0
        if prev_val is not None and delta > 0:
            total_cons += delta
        days_gap = 0
        if prev_dt is not None and cur_dt is not None and cur_dt > prev_dt:
            days_gap = (cur_dt - prev_dt).days
            if delta > 0:
                total_days += days_gap
        enriched.append({**r, "delta": delta, "days_gap": days_gap, "cost": round(max(0.0, delta) * unit_price, 2)})
        prev_val = v
        if cur_dt is not None:
            prev_dt = cur_dt
    return {
        "readings_with_delta": enriched,
        "total_consumption": round(total_cons, 3),
        "avg_daily": round(total_cons / total_days, 3) if total_days > 0 else 0.0,
        "estimated_cost": round(total_cons * unit_price, 2),
    }


def validate_product_payload(product_data: dict[str, Any] | None) -> dict[str, Any]:
    data = product_data or {}
    base_cur = str(data.get("currency") or "EGP").strip().upper() or "EGP"
    clean_prices = []
    for p in data.get("prices") or []:
        pv = _safe_opt_float(p.get("price"))
        if pv is not None:
            clean_prices.append({
                "store_name": str(p.get("store_name") or "").strip(), "price": max(0.0, pv),
                "currency": str(p.get("currency") or base_cur).strip().upper() or base_cur,
                "price_date": str(p.get("price_date") or "").strip(), "note": str(p.get("note") or "").strip(),
            })
    clean_specs = [
        {"spec_name": str(sp.get("spec_name") or "").strip(), "spec_value": str(sp.get("spec_value") or "").strip(), "unit": str(sp.get("unit") or "").strip()}
        for sp in data.get("specs") or [] if str(sp.get("spec_name") or "").strip()
    ]
    return {"category": str(data.get("category") or "").strip(), "brand": str(data.get("brand") or "").strip(), "currency": base_cur, "notes": str(data.get("notes") or "").strip(), "prices": clean_prices, "specs": clean_specs}


def validate_comparison_payload(comparison_data: dict[str, Any] | None) -> dict[str, Any]:
    data = comparison_data or {}
    disp_cur = str(data.get("display_currency") or "USD").strip().upper() or "USD"
    clean_items = []
    for it in data.get("items") or []:
        name = str(it.get("name") or "").strip()
        clean_pid = _safe_opt_int(it.get("product_note_id"))
        if not name and clean_pid is None:
            continue
        clean_items.append({
            "product_note_id": clean_pid, "name": name or f"Product #{clean_pid}",
            "price": max(0.0, _safe_float(it.get("price"), 0.0)),
            "currency": str(it.get("currency") or disp_cur).strip().upper() or disp_cur,
            "rating": max(0.0, min(5.0, _safe_float(it.get("rating"), 0.0))),
            "is_recommended": bool(it.get("is_recommended", False)),
        })
    if len(clean_items) < 2:
        raise ValueError("COMPARISON_NEEDS_2_ITEMS")
    clean_rows = [{"criterion": str(rw.get("criterion") or "").strip(), "values": [str(v).strip() for v in (rw.get("values") or [])]} for rw in data.get("rows") or [] if str(rw.get("criterion") or "").strip()]
    return {"display_currency": disp_cur, "summary_notes": str(data.get("summary_notes") or "").strip(), "items": clean_items, "rows": clean_rows}


def _legacy_assess_water_suitability(ec: float | None, ph: float | None, tds: float | None = None) -> dict[str, str]:
    return assess_water_suitability(ec, ph, tds)


def validate_environment_payload(env_data: dict[str, Any] | None) -> dict[str, Any]:
    data = env_data or {}
    kind = str(data.get("env_kind") or "combined").strip().lower()
    if kind not in SUPPORTED_ENV_KINDS:
        kind = "combined"
    custom_list = [
        {"name": str(m.get("name") or "").strip(), "value": str(m.get("value") or "").strip(), "unit": str(m.get("unit") or "").strip(), "ref_limit": str(m.get("ref_limit") or "").strip()}
        for m in data.get("custom_metrics") or [] if str(m.get("name") or "").strip()
    ]
    return {
        "env_kind": kind, "measured_at": str(data.get("measured_at") or "").strip(),
        "station_or_lab": str(data.get("station_or_lab") or "").strip(),
        "location_note_id": _safe_opt_int(data.get("location_note_id")),
        "weather": dict(data.get("weather") or {}), "water": dict(data.get("water") or {}),
        "soil": dict(data.get("soil") or {}), "custom_metrics": custom_list, "notes": str(data.get("notes") or "").strip(),
    }


def validate_bio_payload(bio_data: dict[str, Any] | None) -> dict[str, Any]:
    data = bio_data or {}
    clean_m = []
    for m in data.get("measurements") or []:
        mname = str(m.get("name") or "").strip()
        if not mname:
            continue
        raw_val = m.get("value")
        raw_txt = raw_val if raw_val not in (None, "") else m.get("value_text")
        clean_m.append({
            "name": mname,
            "value": _safe_opt_float(raw_txt),
            "value_text": str(raw_txt if raw_txt is not None else "").strip(),
            "unit": str(m.get("unit") or "").strip(),
            "category": str(m.get("category") or "").strip(),
            "note": str(m.get("note") or "").strip(),
        })
    return {
        "experiment_code": str(data.get("experiment_code") or "").strip(), "replicate": str(data.get("replicate") or "").strip(),
        "species": str(data.get("species") or "").strip(), "stage": str(data.get("stage") or "").strip(),
        "measured_at": str(data.get("measured_at") or "").strip(), "template_name": str(data.get("template_name") or "").strip(),
        "location_note_id": _safe_opt_int(data.get("location_note_id")), "env_note_id": _safe_opt_int(data.get("env_note_id")),
        "procedure_note_id": _safe_opt_int(data.get("procedure_note_id")), "measurements": clean_m, "notes": str(data.get("notes") or "").strip(),
    }


def compute_bio_stats(measurements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[float]] = {}
    for m in measurements or []:
        v = _safe_opt_float(m.get("value"))
        if v is not None:
            groups.setdefault((str(m.get("name") or "").strip(), str(m.get("unit") or "").strip()), []).append(v)
    return [
        {"name": name, "unit": unit, "count": len(vals), "mean": round(statistics.mean(vals), 4),
         "min": round(min(vals), 4), "max": round(max(vals), 4), "sd": round(statistics.stdev(vals) if len(vals) >= 2 else 0.0, 4)}
        for (name, unit), vals in groups.items() if vals
    ]


def compute_engineering_metrics(sketch: dict[str, Any] | str | None, pixels_per_unit: float = 40.0, depth_or_height: float = 0.0, shape_3d: str = "prism") -> dict[str, float]:
    if isinstance(sketch, str):
        try:
            sketch_obj = json.loads(sketch) if sketch.strip() else {}
        except Exception:
            sketch_obj = {}
    else:
        sketch_obj = sketch or {}
    if not isinstance(sketch_obj, dict):
        sketch_obj = {}
    ppu = max(1e-6, _safe_float(pixels_per_unit, 40.0))
    total_perimeter, total_area, sphere_volume_sum = 0.0, 0.0, 0.0
    has_circle = False

    def _clean_pts(raw_pts: Any) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        if not isinstance(raw_pts, (list, tuple)):
            return out
        for pt in raw_pts:
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                continue
            x = _safe_opt_float(pt[0])
            y = _safe_opt_float(pt[1])
            if x is not None and y is not None:
                out.append((x, y))
        return out

    raw_shapes = sketch_obj.get("shapes")
    for sh in (raw_shapes if isinstance(raw_shapes, list) else []):
        if not isinstance(sh, dict):
            continue
        kind = str(sh.get("type") or "").lower()
        pts = _clean_pts(sh.get("points"))
        if kind in ("line", "freehand") and len(pts) >= 2:
            for i in range(len(pts) - 1):
                total_perimeter += math.hypot((pts[i + 1][0] - pts[i][0]) / ppu, (pts[i + 1][1] - pts[i][1]) / ppu)
        elif kind == "rect" and len(pts) >= 2:
            w, h = abs(pts[1][0] - pts[0][0]) / ppu, abs(pts[1][1] - pts[0][1]) / ppu
            total_perimeter += 2.0 * (w + h)
            total_area += w * h
        elif kind == "circle" and len(pts) >= 2:
            r = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) / ppu
            has_circle = True
            sphere_volume_sum += (4.0 / 3.0) * math.pi * (r ** 3)
            total_perimeter += 2.0 * math.pi * r
            total_area += math.pi * r * r
        elif kind == "polygon" and len(pts) >= 3:
            n, shoelace = len(pts), 0.0
            for i in range(n):
                j = (i + 1) % n
                xi, yi = pts[i][0] / ppu, pts[i][1] / ppu
                xj, yj = pts[j][0] / ppu, pts[j][1] / ppu
                total_perimeter += math.hypot(xj - xi, yj - yi)
                shoelace += xi * yj - xj * yi
            total_area += abs(shoelace) * 0.5
    h_val = max(0.0, _safe_float(depth_or_height, 0.0))
    s3d = str(shape_3d or "prism").strip().lower()
    if s3d == "sphere":
        if has_circle:
            volume = sphere_volume_sum
        else:
            r_eff = math.sqrt(total_area / math.pi) if total_area > 0 else h_val / 2.0
            volume = (4.0 / 3.0) * math.pi * (r_eff ** 3)
    elif s3d == "cone":
        volume = (1.0 / 3.0) * total_area * h_val
    else:
        volume = total_area * h_val
    return {"perimeter": round(total_perimeter, 4), "area": round(total_area, 4), "volume": round(volume, 4)}


def validate_engineering_payload(eng_data: dict[str, Any] | None) -> dict[str, Any]:
    data = eng_data or {}
    scale_unit = str(data.get("scale_unit") or "m").strip() or "m"
    ppu = max(1.0, _safe_float(data.get("pixels_per_unit"), 40.0))
    depth = max(0.0, _safe_float(data.get("depth_or_height"), 0.0))
    shape_3d = str(data.get("shape_3d") or "prism").strip().lower()
    if shape_3d not in SUPPORTED_SHAPES_3D:
        shape_3d = "prism"
    sketch = data.get("sketch")
    if isinstance(sketch, str):
        try:
            loaded = json.loads(sketch) if sketch.strip() else {"shapes": []}
            sketch_obj = loaded if isinstance(loaded, dict) else {"shapes": []}
        except Exception:
            sketch_obj = {"shapes": []}
    elif isinstance(sketch, dict):
        sketch_obj = dict(sketch)
    else:
        sketch_obj = {"shapes": []}
    metrics = compute_engineering_metrics(sketch_obj, ppu, depth, shape_3d)
    return {"scale_unit": scale_unit, "pixels_per_unit": ppu, "depth_or_height": depth, "shape_3d": shape_3d, "sketch": sketch_obj, **metrics, "notes": str(data.get("notes") or "").strip()}


