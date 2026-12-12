"""Current weather for where the deck is, plus a few fixed cities, from Open-Meteo (no API key), cached."""
import json
import math
import os
import time
from pathlib import Path

import httpx


def cities(raw: str) -> list[tuple[str, float, float]]:
    """MOGGR_CITIES: "Name:lat:lon,Name:lat:lon"."""
    out = []
    for c in filter(str.strip, raw.split(",")):
        parts = c.rsplit(":", 2)
        try:
            ok = len(parts) == 3 and parts[0].strip() and abs(float(parts[1])) <= 90 and abs(float(parts[2])) <= 180
        except ValueError:
            ok = False
        if not ok:  # also catches nan
            raise ValueError(f"MOGGR_CITIES: expected Name:lat:lon, got {c.strip()!r}")
        out.append((parts[0].strip(), float(parts[1]), float(parts[2])))
    return out


CITIES = cities(os.environ.get("MOGGR_CITIES", "Bangalore:12.97:77.59,Mumbai:19.08:72.88"))
NEAR_KM = 30  # the phone this close to a fixed city: that city's row uses the phone's spot, under the city's name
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


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def places(here: dict | None) -> list[tuple[str, float, float]]:
    """Where to fetch weather for: the phone's spot first (when known), then each fixed city it isn't in."""
    if not here:
        return list(CITIES)
    near = next((c for c in CITIES if km(here["lat"], here["lon"], c[1], c[2]) <= NEAR_KM), None)
    first = (near[0] if near else here.get("name") or "Here", here["lat"], here["lon"])
    return [first] + [c for c in CITIES if c is not near]


def shape(raw: list[dict], air: list[dict] | None = None, where: list | None = None) -> list[dict]:
    out = []
    for i, ((name, _, _), r) in enumerate(zip(where or CITIES, raw)):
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
    def __init__(self, client: httpx.AsyncClient, data: Path | None = None):
        self._client = client
        self._cache: list[dict] | None = None
        self._at = 0.0
        self._file = data / "location.json" if data else None
        self.here: dict | None = None  # {lat, lon, name, at}: the phone's last reported spot
        try:
            self.here = json.loads(self._file.read_text()) if self._file and self._file.exists() else None
        except (OSError, ValueError):
            self.here = None

    def set_here(self, lat: float, lon: float, name: str) -> None:
        """The deck moved (or said where it is): keep it, and drop the cache when the place really changed."""
        old = self.here
        self.here = {"lat": lat, "lon": lon, "name": name, "at": int(time.time())}
        if not old or old.get("name") != name or km(old["lat"], old["lon"], lat, lon) >= 1:
            self._at = 0.0
        if self._file:
            tmp = self._file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.here))
            tmp.replace(self._file)

    async def get(self) -> dict:
        if self._cache and time.time() - self._at < TTL:
            return {"cities": self._cache, "stale": False}
        where = places(self.here)
        try:
            r = await self._client.get(URL, timeout=10, params={
                "latitude": ",".join(str(c[1]) for c in where),
                "longitude": ",".join(str(c[2]) for c in where),
                "current": "temperature_2m,weather_code,is_day",
                "daily": "temperature_2m_max,temperature_2m_min",
                "hourly": "temperature_2m,weather_code",
                "timezone": "auto", "forecast_days": 2,
            })
            r.raise_for_status()
            data = r.json()
            self._cache = shape(data if isinstance(data, list) else [data], await self._air(where), where)
            for i, c in enumerate(self._cache):
                c["here"] = bool(self.here) and i == 0
            self._at = time.time()
            return {"cities": self._cache, "stale": False}
        except (httpx.HTTPError, KeyError, ValueError):
            return {"cities": self._cache or [], "stale": True}

    async def _air(self, where: list) -> list[dict] | None:
        """Air quality is extra: if it fails, the weather still shows, without AQI."""
        try:
            r = await self._client.get(AQ_URL, timeout=10, params={
                "latitude": ",".join(str(c[1]) for c in where),
                "longitude": ",".join(str(c[2]) for c in where), "current": "us_aqi"})
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else [data]
        except (httpx.HTTPError, ValueError):
            return None
