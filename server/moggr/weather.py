"""Current weather for a few cities from Open-Meteo (no API key), cached."""
import time

import httpx

CITIES = [("Bangalore", 12.97, 77.59), ("Mumbai", 19.08, 72.88)]
TTL = 600
URL = "https://api.open-meteo.com/v1/forecast"
AQ_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
# US AQI bands (what Open-Meteo reports), upper bound inclusive
_BANDS = [(50, "Good"), (100, "Moderate"), (150, "Unhealthy for some"), (200, "Unhealthy"), (300, "Very unhealthy")]

# WMO weather codes -> short label
_LABELS = [
    ((0,), "Clear"), ((1, 2), "Partly cloudy"), ((3,), "Cloudy"), ((45, 48), "Fog"),
    ((51, 53, 55, 56, 57), "Drizzle"), ((61, 63, 65, 66, 67, 80, 81, 82), "Rain"),
    ((71, 73, 75, 77, 85, 86), "Snow"), ((95, 96, 99), "Storm"),
]


def label(code: int) -> str:
    return next((name for codes, name in _LABELS if code in codes), "Unknown")


def band(aqi: int) -> str:
    return next((name for top, name in _BANDS if aqi <= top), "Hazardous")


def shape(raw: list[dict], air: list[dict] | None = None) -> list[dict]:
    out = []
    for i, ((name, _, _), r) in enumerate(zip(CITIES, raw)):
        cur, day = r["current"], r["daily"]
        out.append({
            "city": name,
            "temp": round(cur["temperature_2m"]),
            "code": cur["weather_code"],
            "label": label(cur["weather_code"]),
            "is_day": bool(cur["is_day"]),
            "hi": round(day["temperature_2m_max"][0]),
            "lo": round(day["temperature_2m_min"][0]),
            "hourly": _next_hours(r.get("hourly"), cur.get("time")),
        })
        aq = air[i].get("current", {}) if air and i < len(air) else {}
        if (aqi := aq.get("us_aqi")) is not None:
            out[-1].update(aqi=round(aqi), aqi_label=band(round(aqi)))
    return out


def _next_hours(hourly: dict | None, now: str | None, n: int = 8) -> list[dict]:
    """The next n hours starting from the current hour (Open-Meteo times are local ISO strings)."""
    if not hourly or not now:
        return []
    start = next((i for i, t in enumerate(hourly["time"]) if t >= now[:13]), 0)
    return [{"time": t[11:16], "temp": round(temp), "label": label(code)}
            for t, temp, code in list(zip(hourly["time"], hourly["temperature_2m"], hourly["weather_code"]))[start:start + n]]


class Weather:
    def __init__(self, client: httpx.AsyncClient):
        self._client = client
        self._cache: list[dict] | None = None
        self._at = 0.0

    async def get(self) -> dict:
        if self._cache and time.time() - self._at < TTL:
            return {"cities": self._cache, "stale": False}
        try:
            r = await self._client.get(URL, timeout=10, params={
                "latitude": ",".join(str(c[1]) for c in CITIES),
                "longitude": ",".join(str(c[2]) for c in CITIES),
                "current": "temperature_2m,weather_code,is_day",
                "daily": "temperature_2m_max,temperature_2m_min",
                "hourly": "temperature_2m,weather_code",
                "timezone": "auto", "forecast_days": 2,
            })
            r.raise_for_status()
            data = r.json()
            self._cache, self._at = shape(data if isinstance(data, list) else [data], await self._air()), time.time()
            return {"cities": self._cache, "stale": False}
        except (httpx.HTTPError, KeyError, ValueError):
            return {"cities": self._cache or [], "stale": True}

    async def _air(self) -> list[dict] | None:
        """Air quality is extra: if it fails, the weather still shows, without AQI."""
        try:
            r = await self._client.get(AQ_URL, timeout=10, params={
                "latitude": ",".join(str(c[1]) for c in CITIES),
                "longitude": ",".join(str(c[2]) for c in CITIES), "current": "us_aqi"})
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else [data]
        except (httpx.HTTPError, ValueError):
            return None
