"""Currency exchange rate engine with configurable reference currency (default: USD)."""

from __future__ import annotations

import json
import math
import urllib.request
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from notebook_app import __version__
from notebook_app.core.database import DatabaseManager
from notebook_app.models import AppSetting, CurrencyRate

DEFAULT_CURRENCY_RATES: dict[str, float] = {
    "USD": 1.0, "EGP": 49.50, "EUR": 0.92, "SAR": 3.75, "AED": 3.6725,
    "GBP": 0.79, "KWD": 0.307, "QAR": 3.64, "JOD": 0.709, "TRY": 34.50,
    "CNY": 7.25, "JPY": 154.0, "CHF": 0.88, "CAD": 1.39, "AUD": 1.53,
}


class CurrencyService:
    """Manages exchange rates, online daily refresh, manual overrides, and currency conversion."""

    def __init__(self, db: DatabaseManager):
        self.db = db

    @staticmethod
    def _format_ts(dt: datetime | None) -> str:
        return dt.strftime("%Y-%m-%d %H:%M") if dt is not None else ""

    def get_reference_currency(self) -> str:
        with self.db.session() as s:
            row = s.get(AppSetting, "reference_currency")
            cur = (row.value if row is not None else "USD").strip().upper()
        return cur if cur else "USD"

    def set_reference_currency(self, code: str) -> str:
        clean = (code or "USD").strip().upper() or "USD"
        with self.db.session() as s:
            row = s.get(AppSetting, "reference_currency")
            if row is None:
                s.add(AppSetting(key="reference_currency", value=clean))
            else:
                row.value = clean
        return clean

    def get_exchange_rates(self) -> dict[str, dict[str, Any]]:
        rates = {
            k: {"code": k, "rate_to_usd": float(v), "is_manual": False, "updated_at": ""}
            for k, v in DEFAULT_CURRENCY_RATES.items()
        }
        with self.db.session() as s:
            for row in s.scalars(select(CurrencyRate)).all():
                rates[row.code.upper()] = {
                    "code": row.code.upper(),
                    "rate_to_usd": float(row.rate_to_usd),
                    "is_manual": bool(row.is_manual),
                    "updated_at": self._format_ts(row.updated_at),
                }
        rates["USD"] = {"code": "USD", "rate_to_usd": 1.0, "is_manual": False, "updated_at": rates.get("USD", {}).get("updated_at", "")}
        return rates

    def list_supported_currencies(self) -> list[str]:
        return sorted(self.get_exchange_rates().keys())

    def set_manual_rate(self, code: str, rate_to_usd: float) -> dict[str, Any]:
        c, r = (code or "").strip().upper(), float(rate_to_usd)
        if not c or len(c) > 12 or not math.isfinite(r) or r <= 0:
            raise ValueError("INVALID_CURRENCY_RATE")
        if c == "USD" and abs(r - 1.0) > 1e-9:
            raise ValueError("CANNOT_OVERRIDE_USD_BASE")
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            row = s.get(CurrencyRate, c)
            if row is None:
                s.add(CurrencyRate(code=c, rate_to_usd=r, is_manual=True, updated_at=now))
            else:
                row.rate_to_usd, row.is_manual, row.updated_at = r, True, now
        return {"code": c, "rate_to_usd": r, "is_manual": True, "updated_at": self._format_ts(now)}

    def refresh_rates_online(self, timeout: int = 6) -> dict[str, Any]:
        req = urllib.request.Request(
            "https://open.er-api.com/v6/latest/USD",
            headers={"User-Agent": f"MOUSSAHAMDI-Notebook/{__version__}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        raw_rates = payload.get("rates") if isinstance(payload, dict) else None
        if not isinstance(raw_rates, dict) or not raw_rates:
            raise ValueError("EMPTY_EXCHANGE_RATES")
        now, count = datetime.now(timezone.utc), 0
        with self.db.session() as s:
            for code, val in raw_rates.items():
                c = str(code).strip().upper()
                try:
                    rv = float(val)
                except (TypeError, ValueError):
                    continue
                if not c or not math.isfinite(rv) or rv <= 0 or len(c) > 10:
                    continue
                row = s.get(CurrencyRate, c)
                if row is None:
                    s.add(CurrencyRate(code=c, rate_to_usd=rv, is_manual=False, updated_at=now))
                else:
                    row.rate_to_usd, row.is_manual, row.updated_at = rv, False, now
                count += 1
        return {"updated_count": count, "updated_at": self._format_ts(now)}

    def convert(self, amount: float, from_code: str, to_code: str) -> float:
        fc, tc = (from_code or "USD").strip().upper(), (to_code or "USD").strip().upper()
        if fc == tc:
            return round(float(amount), 2)
        rates = self.get_exchange_rates()
        r_from = (rates.get(fc) or {}).get("rate_to_usd", 1.0)
        r_to = (rates.get(tc) or {}).get("rate_to_usd", 1.0)
        return round((float(amount) / max(1e-9, float(r_from))) * float(r_to), 2)

    def get_rate_relative_to_reference(self, code: str) -> dict[str, Any]:
        ref = self.get_reference_currency()
        c = (code or ref).strip().upper()
        rates = self.get_exchange_rates()
        r_ref = float((rates.get(ref) or {}).get("rate_to_usd", 1.0))
        r_cur = float((rates.get(c) or {}).get("rate_to_usd", 1.0))
        meta = rates.get(c) or {}
        return {
            "code": c,
            "ref": ref,
            "rate_per_ref": round(r_cur / max(1e-9, r_ref), 4),
            "ref_per_unit": round(r_ref / max(1e-9, r_cur), 4),
            "updated_at": meta.get("updated_at", ""),
            "is_manual": bool(meta.get("is_manual", False)),
        }
