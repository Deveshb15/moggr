import asyncio

import httpx

from moggr.weather import AQ_URL, Weather, band, label

CITY = {"current": {"time": "2026-11-10T23:15", "temperature_2m": 24.4, "weather_code": 3, "is_day": 1},
        "daily": {"temperature_2m_max": [28.6], "temperature_2m_min": [19.2]},
        "hourly": {"time": [f"2026-11-{d}T{h:02d}:00" for d in (10, 11) for h in range(24)],
                   "temperature_2m": [20.4] * 48, "weather_code": [0] * 48}}


def test_shape_and_labels():
    calls = []

    def ok(req):
        calls.append(req)
        if str(req.url).startswith(AQ_URL):
            return httpx.Response(200, json=[{"current": {"us_aqi": 87.4}}, {"current": {"us_aqi": None}}])
        return httpx.Response(200, json=[CITY, {**CITY, "current": {**CITY["current"], "weather_code": 61}}])

    w = Weather(httpx.AsyncClient(transport=httpx.MockTransport(ok)))
    got = asyncio.run(w.get())
    assert got["stale"] is False
    first = got["cities"][0]
    assert {k: first[k] for k in ("city", "temp", "label", "is_day", "hi", "lo")} == \
        {"city": "Bangalore", "temp": 24, "label": "Cloudy", "is_day": True, "hi": 29, "lo": 19}
    # next hours start at the current hour and cross midnight
    assert [h["time"] for h in first["hourly"][:3]] == ["23:00", "00:00", "01:00"]
    assert len(first["hourly"]) == 8 and first["hourly"][0] == {"time": "23:00", "temp": 20, "label": "Clear"}
    assert got["cities"][1]["city"] == "Mumbai" and got["cities"][1]["label"] == "Rain"
    assert (first["aqi"], first["aqi_label"]) == (87, "Moderate") and "aqi" not in got["cities"][1]
    asyncio.run(w.get())
    assert len(calls) == 2  # weather + air quality; the second get is served from cache
    assert label(999) == "Unknown"


def test_air_quality_failure_still_returns_the_weather():
    def handler(req):
        return httpx.Response(500) if str(req.url).startswith(AQ_URL) else httpx.Response(200, json=[CITY, CITY])
    got = asyncio.run(Weather(httpx.AsyncClient(transport=httpx.MockTransport(handler))).get())
    assert got["stale"] is False and got["cities"][0]["temp"] == 24 and "aqi" not in got["cities"][0]


def test_aqi_bands():
    assert [band(n) for n in (0, 50, 51, 100, 101, 151, 201, 301)] == \
        ["Good", "Good", "Moderate", "Moderate", "Unhealthy for some", "Unhealthy", "Very unhealthy", "Hazardous"]


def test_failure_returns_last_good_value_as_stale():
    responses = [httpx.Response(200, json=[CITY, CITY]), httpx.Response(500), httpx.Response(500)]
    w = Weather(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: responses.pop(0))))
    first = asyncio.run(w.get())
    w._at = 0  # expire cache
    second = asyncio.run(w.get())
    assert second == {"cities": first["cities"], "stale": True}
