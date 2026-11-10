import asyncio

import httpx

from moggr.weather import Weather, label

CITY = {"current": {"temperature_2m": 24.4, "weather_code": 3, "is_day": 1},
        "daily": {"temperature_2m_max": [28.6], "temperature_2m_min": [19.2]}}


def test_shape_and_labels():
    calls = []

    def ok(req):
        calls.append(req)
        return httpx.Response(200, json=[CITY, {**CITY, "current": {**CITY["current"], "weather_code": 61}}])

    w = Weather(httpx.AsyncClient(transport=httpx.MockTransport(ok)))
    got = asyncio.run(w.get())
    assert got["stale"] is False
    assert got["cities"][0] == {"city": "Bangalore", "temp": 24, "code": 3, "label": "Cloudy",
                                "is_day": True, "hi": 29, "lo": 19}
    assert got["cities"][1]["city"] == "Mumbai" and got["cities"][1]["label"] == "Rain"
    asyncio.run(w.get())
    assert len(calls) == 1  # second call served from cache
    assert label(999) == "—"


def test_failure_returns_last_good_value_as_stale():
    responses = [httpx.Response(200, json=[CITY, CITY]), httpx.Response(500)]
    w = Weather(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: responses.pop(0))))
    first = asyncio.run(w.get())
    w._at = 0  # expire cache
    second = asyncio.run(w.get())
    assert second == {"cities": first["cities"], "stale": True}
