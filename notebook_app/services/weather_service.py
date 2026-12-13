"""Weather API client (Open-Meteo) and irrigation water suitability evaluator."""

from __future__ import annotations

import json
import math
import urllib.request
from typing import Any

from notebook_app import __version__


class WeatherService:
    """Encapsulates weather fetching and environmental water quality assessment."""

    @staticmethod
    def fetch_weather_for_coords(lat: float, lng: float, timeout: int = 6) -> dict[str, Any]:
        lat_f, lng_f = float(lat), float(lng)
        if not (math.isfinite(lat_f) and math.isfinite(lng_f) and -90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
            raise ValueError("INVALID_COORDINATES")
        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat_f:.5f}&longitude={lng_f:.5f}"
            "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,"
            "surface_pressure,precipitation,weather_code"
            "&daily=temperature_2m_max,temperature_2m_min&timezone=auto"
        )
        req = urllib.request.Request(url, headers={"User-Agent": f"MOUSSAHAMDI-Notebook/{__version__}"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError(str(data.get("reason") if isinstance(data, dict) else "WEATHER_API_ERROR"))
        cur = data.get("current")
        if not isinstance(cur, dict) or not cur:
            raise ValueError("EMPTY_WEATHER_DATA")
        daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
        tmax_list = daily.get("temperature_2m_max") or []
        tmin_list = daily.get("temperature_2m_min") or []
        wcode = int(cur.get("weather_code") or 0)
        if wcode == 0:
            cond = "Clear"
        elif wcode in (1, 2, 3):
            cond = "Partly Cloudy"
        elif wcode in (45, 48):
            cond = "Fog"
        elif wcode in (71, 73, 75, 77, 85, 86):
            cond = "Snow"
        elif wcode in (95, 96, 99):
            cond = "Thunderstorm"
        elif wcode >= 51:
            cond = "Rain"
        else:
            cond = "Cloudy"
        return {
            "temp_c": cur.get("temperature_2m"),
            "temp_max": tmax_list[0] if tmax_list else cur.get("temperature_2m"),
            "temp_min": tmin_list[0] if tmin_list else cur.get("temperature_2m"),
            "humidity_pct": cur.get("relative_humidity_2m"),
            "wind_kmh": cur.get("wind_speed_10m"),
            "wind_dir": cur.get("wind_direction_10m"),
            "rain_mm": cur.get("precipitation"),
            "pressure_hpa": cur.get("surface_pressure"),
            "condition": cond,
        }

    @staticmethod
    def assess_water_suitability(ec: float | None, ph: float | None, tds: float | None = None) -> dict[str, str]:
        ec_v = ec if (ec is not None and math.isfinite(float(ec))) else None
        tds_v = tds if (tds is not None and math.isfinite(float(tds))) else None
        ph_v = ph if (ph is not None and math.isfinite(float(ph))) else None
        eff_ec = ec_v if ec_v is not None else (tds_v / 640.0 if tds_v is not None else None)
        if eff_ec is None and ph_v is None:
            return {"level": "ok", "label": "—"}
        issues, level = [], "ok"
        if eff_ec is not None:
            if eff_ec < 0:
                level = "danger"
                issues.append(f"Invalid Salinity ({eff_ec:.2f} dS/m)")
            elif eff_ec > 3.0:
                level = "danger"
                issues.append("High Salinity (EC > 3.0 dS/m)")
            elif eff_ec > 0.75:
                level = "warn"
                issues.append("Moderate Salinity (0.75–3.0 dS/m)")
            else:
                issues.append("Low Salinity (Excellent)")
        if ph_v is not None:
            if ph_v < 0.0 or ph_v > 14.0 or ph_v < 6.0 or ph_v > 8.5:
                level = "danger"
                issues.append(f"pH Out of Range ({ph_v})")
            elif ph_v < 6.5 or ph_v > 8.0:
                if level == "ok":
                    level = "warn"
                issues.append(f"pH Borderline ({ph_v})")
        return {"level": level, "label": " • ".join(issues) if issues else "Suitable"}


fetch_weather_for_coords = WeatherService.fetch_weather_for_coords
assess_water_suitability = WeatherService.assess_water_suitability
