import asyncio

import httpx

from moggr.weather import AQ_URL, CITIES, Weather, band, label, places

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


DELHI = (28.61, 77.21)


def fetcher(calls):
    """Answers with one forecast per requested place and records the places asked for."""
    def handler(req):
        n = len(req.url.params["latitude"].split(","))
        calls.append((str(req.url).startswith(AQ_URL), req.url.params["latitude"]))
        if str(req.url).startswith(AQ_URL):
            return httpx.Response(200, json=[{"current": {"us_aqi": 40 + i}} for i in range(n)])
        return httpx.Response(200, json=[CITY] * n if n > 1 else CITY)  # Open-Meteo sends one place unwrapped
    return handler


def test_no_location_keeps_the_fixed_cities():
    assert places(None) == CITIES
    got = asyncio.run(Weather(httpx.AsyncClient(transport=httpx.MockTransport(fetcher([])))).get())
    assert [(c["city"], c["here"]) for c in got["cities"]] == [("Bangalore", False), ("Mumbai", False)]


def test_the_phone_leads_and_a_nearby_fixed_city_takes_its_spot(tmp_path):
    assert places({"lat": DELHI[0], "lon": DELHI[1], "name": "Delhi"}) == [("Delhi", *DELHI)] + CITIES
    assert places({"lat": 12.93, "lon": 77.62, "name": "Bengaluru"}) == [("Bangalore", 12.93, 77.62), CITIES[1]]
    assert places({"lat": DELHI[0], "lon": DELHI[1], "name": ""})[0][0] == "Here"
    calls = []
    w = Weather(httpx.AsyncClient(transport=httpx.MockTransport(fetcher(calls))), tmp_path)
    w.set_here(*DELHI, "Delhi")
    got = asyncio.run(w.get())["cities"]
    assert [(c["city"], c["here"], c["aqi"]) for c in got] == [("Delhi", True, 40), ("Bangalore", False, 41),
                                                              ("Mumbai", False, 42)]
    assert calls[0] == (False, "28.61,12.97,19.08")


def test_a_real_move_refetches_and_a_jitter_does_not(tmp_path):
    calls = []
    w = Weather(httpx.AsyncClient(transport=httpx.MockTransport(fetcher(calls))), tmp_path)
    w.set_here(*DELHI, "Delhi")
    asyncio.run(w.get())
    w.set_here(DELHI[0] + 0.001, DELHI[1], "Delhi")  # ~100 m: same place, cache kept
    asyncio.run(w.get())
    assert len(calls) == 2
    w.set_here(19.08, 72.88, "Mumbai")
    asyncio.run(w.get())
    assert len(calls) == 4 and calls[2] == (False, "19.08,12.97")


def test_the_place_survives_a_restart(tmp_path):
    Weather(httpx.AsyncClient(), tmp_path).set_here(*DELHI, "Delhi")
    assert Weather(httpx.AsyncClient(), tmp_path).here["name"] == "Delhi"
    (tmp_path / "location.json").write_text("{not json")
    assert Weather(httpx.AsyncClient(), tmp_path).here is None


def test_the_location_endpoint_validates_and_leads_the_weather(make_client):
    calls = []
    client = make_client(fetcher(calls))
    for bad in ({"lat": 200, "lon": 0}, {"lat": True, "lon": 0}, {"lat": 1, "lon": 2, "name": "x" * 61},
                {"lat": 1, "lon": 2, "name": "a\nb"}, {"lon": 2}):
        assert client.post("/api/location", json=bad).status_code == 400
    assert client.get("/api/weather").json()["cities"][0]["city"] == "Bangalore"
    assert client.post("/api/location", json={"lat": DELHI[0], "lon": DELHI[1], "name": "Delhi"}).json() == {"ok": True}
    assert client.get("/api/weather").json()["cities"][0] == {**client.get("/api/weather").json()["cities"][0],
                                                              "city": "Delhi", "here": True}


def test_the_location_endpoint_needs_the_deck(make_client):
    assert make_client(paired=False).post("/api/location", json={"lat": 1, "lon": 2}).status_code == 401


def test_cities_come_from_moggr_cities():
    import pytest
    from moggr.weather import cities
    assert cities("London:51.51:-0.13, New York:40.71:-74.01,") == [("London", 51.51, -0.13), ("New York", 40.71, -74.01)]
    assert cities("") == []
    for bad in ("Paris", "Paris:48.9", ":1:2", "Nowhere:999:0", "Nowhere:nan:0"):
        with pytest.raises(ValueError, match="MOGGR_CITIES"):
            cities(bad)
