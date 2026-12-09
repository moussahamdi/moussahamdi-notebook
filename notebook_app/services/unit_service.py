"""Offline unit conversion service (time, mass, volume, area, length, temperature, concentration)."""

from __future__ import annotations

UNIT_FACTORS: dict[str, dict[str, float]] = {
    "time": {"s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0, "wk": 604800.0, "mo": 2592000.0, "yr": 31536000.0},
    "mass": {"mg": 0.001, "g": 1.0, "kg": 1000.0, "t": 1_000_000.0, "oz": 28.349523125, "lb": 453.59237},
    "volume": {"ml": 0.001, "cm3": 0.001, "L": 1.0, "m3": 1000.0, "gal": 3.785411784},
    "area": {"cm2": 0.0001, "m2": 1.0, "dunam": 1000.0, "feddan": 4200.833333, "ha": 10000.0, "km2": 1_000_000.0},
    "length": {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0, "in": 0.0254, "ft": 0.3048},
    "concentration": {"ppm": 1.0, "mg/L": 1.0, "g/L": 1000.0, "%": 10000.0},
}
TEMPERATURE_UNITS: tuple[str, ...] = ("C", "F", "K")


class UnitService:
    """Stateless unit conversion engine across 7 physical categories."""

    @staticmethod
    def list_categories() -> list[str]:
        return list(UNIT_FACTORS.keys()) + ["temperature"]

    @staticmethod
    def list_units(category: str) -> list[str]:
        cat = (category or "").strip().lower()
        if cat == "temperature":
            return list(TEMPERATURE_UNITS)
        return list(UNIT_FACTORS.get(cat, {}).keys())

    @staticmethod
    def find_category(unit: str) -> str | None:
        u = (unit or "").strip()
        if u in TEMPERATURE_UNITS:
            return "temperature"
        for cat, table in UNIT_FACTORS.items():
            if u in table:
                return cat
        return None

    @staticmethod
    def convert(value: float, from_unit: str, to_unit: str, category: str | None = None) -> float:
        val = float(value)
        fu, tu = (from_unit or "").strip(), (to_unit or "").strip()
        if fu == tu:
            return round(val, 6)
        cat = (category or "").strip().lower() or UnitService.find_category(fu)
        if cat == "temperature":
            if fu not in TEMPERATURE_UNITS or tu not in TEMPERATURE_UNITS:
                raise ValueError(f"UNSUPPORTED_TEMP_UNIT:{fu}->{tu}")
            c = val if fu == "C" else ((val - 32.0) * 5.0 / 9.0 if fu == "F" else val - 273.15)
            out = c if tu == "C" else (c * 9.0 / 5.0 + 32.0 if tu == "F" else c + 273.15)
            return round(out, 4)
        table = UNIT_FACTORS.get(cat or "")
        if not table or fu not in table or tu not in table:
            raise ValueError(f"UNSUPPORTED_UNIT_CONVERSION:{fu}->{tu}")
        return round((val * table[fu]) / table[tu], 6)
