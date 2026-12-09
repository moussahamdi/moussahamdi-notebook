"""Weather API client (Open-Meteo) and irrigation water suitability evaluator."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from notebook_app import __version__


class WeatherService:
    """Encapsulates weather fetching and environmental water quality assessment."""

    @staticmethod
    def fetch_weather_for_coords(lat: float, lng: float, timeout: int = 6) -> dict[str, Any]:
        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={float(lat):.5f}&longitude={float(lng):.5f}"
            "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,"
            "surface_pressure,precipitation,weather_code"
            "&daily=temperature_2m_max,temperature_2m_min&timezone=auto"
        )
        req = urllib.request.Request(url, headers={"User-Agent": f"MOUSSAHAMDI-Notebook/{__version__}"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        tmax_list = daily.get("temperature_2m_max") or []
        tmin_list = daily.get("temperature_2m_min") or []
        wcode = int(cur.get("weather_code") or 0)
        cond = "Clear" if wcode == 0 else ("Partly Cloudy" if wcode in (1, 2, 3) else ("Rain" if wcode >= 51 else "Cloudy"))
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
        eff_ec = ec if ec is not None else (tds / 640.0 if tds is not None else None)
        if eff_ec is None and ph is None:
            return {"level": "ok", "label": "—"}
        issues, level = [], "ok"
        if eff_ec is not None:
            if eff_ec > 3.0:
                level = "danger"
                issues.append("High Salinity (EC > 3.0 dS/m)")
            elif eff_ec > 0.75:
                level = "warn"
                issues.append("Moderate Salinity (0.75–3.0 dS/m)")
            else:
                issues.append("Low Salinity (Excellent)")
        if ph is not None:
            if ph < 6.0 or ph > 8.5:
                level = "danger"
                issues.append(f"pH Out of Range ({ph})")
            elif ph < 6.5 or ph > 8.0:
                if level == "ok":
                    level = "warn"
                issues.append(f"pH Borderline ({ph})")
        return {"level": level, "label": " • ".join(issues) if issues else "Suitable"}


fetch_weather_for_coords = WeatherService.fetch_weather_for_coords
assess_water_suitability = WeatherService.assess_water_suitability
