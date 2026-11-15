import asyncio

import httpx

from moggr import scores


def side(name, abbr, score="", id=1, order=1):
    return {"id": str(id), "displayName": name, "abbreviation": abbr, "score": score, "order": order, "logo": f"{abbr}.png",
            "isNational": "-" not in abbr and len(abbr) <= 3 and abbr not in ("MI", "CSK")}


def header(*leagues):
    return {"sports": [{"leagues": [{"name": name, "events": events} for name, events in leagues]}]}


def match(title, sides, status="in", cls="2", batting=1):
    return {"status": status, "title": title, "class": {"internationalClassId": cls},
            "fullStatus": {"battingTeamId": batting}, "competitors": sides}


INDIA_ODI = match("5th ODI (D/N)", [side("New Zealand", "NZ", id=5, order=2), side("India", "IND", "168/8 (37.3/50 ov)", id=6)],
                  batting=6)


def test_only_top_tier_cricket_qualifies():
    feed = header(
        ("India tour of New Zealand 2026/27", [INDIA_ODI]),
        ("Ranji Trophy", [match("Elite Group A", [side("Hyderabad (India)", "HYD", "172/10"), side("Mumbai", "MUM", "174/3")], cls="")]),
        ("India A tour of Australia", [match("1st unofficial Test", [side("India A", "IND-A", "200/3"), side("Australia A", "AUS-A")], cls="")]),
        ("ICC Women's T20 World Cup 2026", [match("Final", [side("India Women", "IND-W", "100/1"), side("England Women", "ENG-W")], cls="3")]),
        ("ICC Men's T20 World Cup Asia Qualifier", [match("1st Match", [side("Nepal", "NEP", "90/1"), side("Oman", "OMA")], cls="3")]),
        ("Indian Premier League", [match("Final", [side("Mumbai Indians", "MI", "180/4 (18.2/20 ov)"), side("Chennai Super Kings", "CSK", "190/7")], cls="")]),
        ("ICC Men's T20 World Cup 2026", [match("Super 8", [side("England", "ENG", "50/1 (6/20 ov)"), side("Australia", "AUS", "")], cls="3")]),
        ("Pakistan tour of South Africa", [match("1st Test", [side("South Africa", "SA", "300/4"), side("Pakistan", "PAK")], cls="1"),
                                           match("2nd Test", [side("India", "IND", "1/0"), side("Pakistan", "PAK")], status="pre", cls="1")]),
    )
    got = scores.cricket(feed)
    assert [m["eyebrow"] for m in got] == ["5th ODI · 37.3 ov", "IPL · Final · 18.2 ov", "T20 World Cup · Super 8 · 6 ov"]
    india = got[0]
    assert india["rank"] == 0 and india["line"] == "India 168/8 * v New Zealand"
    assert india["teams"][0] == {"name": "India", "abbr": "IND", "score": "168/8", "logo": "IND.png", "flag": True, "on": True}
    assert not got[1]["teams"][0]["flag"]  # an IPL crest is shown whole, not cropped like a flag
    assert [m["rank"] for m in got[1:]] == [1, 1]


def test_football_needs_a_big_tournament_or_two_big_clubs_and_f1_only_the_race():
    def game(home, away, state="in", detail="67'"):
        return {"status": {"type": {"state": state, "shortDetail": detail}}, "competitions": [{"competitors": [
            {"homeAway": "away", "score": "1", "team": {"displayName": away, "abbreviation": away[:3].upper()}},
            {"homeAway": "home", "score": "2", "team": {"displayName": home, "abbreviation": home[:3].upper()}}]}]}
    board = {"events": [game("Arsenal", "Chelsea"), game("Brentford", "Liverpool"), game("Liverpool", "Manchester City", "post")]}
    assert [(m["eyebrow"], m["line"]) for m in scores.football("Premier League", True, board)] == \
           [("Premier League · 67'", "Arsenal 2 v Chelsea 1")]
    assert len(scores.football("World Cup", False, {"events": [game("Tahiti", "Cook Islands")]})) == 1

    def race(kind, state, period=34):
        return {"type": {"abbreviation": kind}, "status": {"period": period, "type": {"state": state}}, "competitors": [
            {"order": 2, "athlete": {"displayName": "Max Verstappen"}},
            {"order": 1, "athlete": {"displayName": "Lando Norris", "flag": {"href": "gbr.png"}}}]}
    gp = {"events": [{"competitions": [race("Qual", "in"), race("Race", "pre")]}]}
    assert scores.f1(gp) == []
    gp["events"][0]["competitions"][1] = race("Race", "in")
    gp["leagues"] = [{"logos": [{"href": "f1.png"}]}]
    [m] = scores.f1(gp)
    assert (m["eyebrow"], m["headline"], m["logo"]) == ("F1 · Lap 34", "Norris leads Verstappen", "f1.png")
    assert [(t["abbr"], t["logo"]) for t in m["teams"]] == [("Norris", "gbr.png"), ("Verstappen", None)]


def test_spoken():
    assert scores.spoken("India 245/6 * v Australia") == "India 245 for 6 versus Australia"


def test_watch_rereads_only_the_live_feed_and_keeps_the_last_match_when_a_feed_fails():
    def odi(score):
        return header(("India tour of New Zealand", [match("5th ODI", [side("India", "IND", score, id=6), side("New Zealand", "NZ", id=5, order=2)], batting=6)]))
    feeds = [odi("100/2 (20/50 ov)"), odi("104/3 (21/50 ov)"), None, odi("110/3 (23/50 ov)"), None, None]
    others, waits = [], []

    def handler(req):
        if "cricket" not in str(req.url):
            others.append(req.url)
            return httpx.Response(200, json={"events": []})
        body = feeds.pop(0)
        return httpx.Response(500) if body is None else httpx.Response(200, json=body)
    published, state = [], {}

    async def no_sleep(s):
        waits.append(s)
    asyncio.run(scores.watch(httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                             lambda t, **d: published.append(d), state=state, sleep=no_sleep, ticks=6))
    # the failed read keeps the match up and sends nothing new; once live, only cricket is re-read, every FAST
    lines = [p.get("match", {}).get("line") for p in published]
    # a second failure in a row drops the match instead of freezing it
    assert lines == ["India 100/2 * v New Zealand", "India 104/3 * v New Zealand", "India 104/3 * v New Zealand",
                     "India 110/3 * v New Zealand", "India 110/3 * v New Zealand", None]
    assert len(others) == len(scores.SOURCES) - 1 and all(scores.FAST <= w <= scores.FAST + 2 for w in waits[:5])
    assert state["score"] is None


def test_india_cricket_beats_el_clasico_when_both_are_live():
    clasico = {"events": [{"status": {"type": {"state": "in", "shortDetail": "74'"}}, "competitions": [{"competitors": [
        {"homeAway": "home", "score": "2", "team": {"displayName": "Real Madrid", "abbreviation": "RMA"}},
        {"homeAway": "away", "score": "2", "team": {"displayName": "Barcelona", "abbreviation": "BAR"}}]}]}]}
    feed = header(("Pakistan tour of India", [match("1st ODI", [side("India", "IND", "120/2 (20/50 ov)", id=6), side("Pakistan", "PAK", id=7, order=2)], batting=6)]))

    def handler(req):
        url = str(req.url)
        return httpx.Response(200, json=feed if "cricket" in url else clasico if "uefa.champions" in url else {"events": []})

    async def pick():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await scores.live(c)
    assert asyncio.run(pick())["line"] == "India 120/2 * v Pakistan"
    feed = header()  # cricket over: the Clásico takes the spot
    assert asyncio.run(pick())["line"] == "Real Madrid 2 v Barcelona 2"


def test_a_chase_shows_overs_and_target_not_the_raw_bracket():
    feed = header(("India tour of New Zealand", [match("5th ODI (D/N)", [side("India", "IND", "209", id=6),
        side("New Zealand", "NZ", "29/1 (6/50 ov, target 210)", id=5, order=2)], batting=5)]))
    [m] = scores.cricket(feed)
    assert m["eyebrow"] == "5th ODI · 6 ov · target 210"
    assert [t["score"] for t in m["teams"]] == ["209", "29/1"] and m["line"] == "India 209 v New Zealand 29/1 *"


def test_watch_survives_an_all_out_score_and_slows_down_when_no_deck_is_watching():
    def chase(nz):
        return header(("India tour of New Zealand", [match("5th ODI", [side("India", "IND", "209", id=6),
            side("New Zealand", "NZ", nz, id=5, order=2)], batting=5)]))
    feeds = [chase("29/1 (6/50 ov, target 210)"), chase("31/2 (7/50 ov, target 210)"), chase("40/2 (8/50 ov, target 210)")]

    def handler(req):
        return httpx.Response(200, json=feeds.pop(0) if "cricket" in str(req.url) else {"events": []})
    published, waits = [], []

    async def no_sleep(s):
        waits.append(s)
    asyncio.run(scores.watch(httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                             lambda t, **d: published.append(d), watching=lambda: False, sleep=no_sleep, ticks=3))
    assert len(published) == 3 and all(w >= scores.TICK for w in waits)


def test_a_429_rests_that_feed_and_drops_its_match_instead_of_showing_it_stale():
    feed = header(("Pakistan tour of India", [match("1st ODI", [side("India", "IND", "120/2 (20/50 ov)", id=6), side("Pakistan", "PAK", id=7, order=2)], batting=6)]))
    calls, answers = [], [httpx.Response(429, headers={"Retry-After": "300"})]

    def handler(req):
        calls.append(str(req.url))
        return answers.pop(0) if answers else httpx.Response(200, json=feed)
    resting, cricket = {}, [s for s in scores.SOURCES if s[0] == "cricket"]

    async def go(last=None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await scores.live(c, last, cricket, resting)
    first = asyncio.run(go())
    assert first is None and resting[scores.CRICKET][1] == 1
    shown = {"sport": "cricket", "rank": 0, "line": "India 100/1 * v Pakistan"}
    assert asyncio.run(go(shown)) is None and len(calls) == 1  # resting: not asked again, old score not kept
