"""The one live match worth a glance on the desk, from ESPN's public scoreboards (no key).

What qualifies, most important first:
1. Cricket: India's men in a Test, ODI or T20I (so India v Pakistan); any match of an ICC men's World Cup, Champions
   Trophy or World Test Championship; the IPL.
2. F1: the race itself, not practice or qualifying.
3. Football: every World Cup and Euros match; Premier League and Champions League games between two big clubs.
Everything else (domestic and A-team cricket, women's and minor leagues, friendlies, mid-table games) stays off.
"""
import asyncio
import logging
import random
import re
import time
from functools import partial

import httpx

log = logging.getLogger("moggr.scores")
# ESPN publishes no limits for these unofficial feeds, so: a full sweep a minute, and only the live match's feed
# faster, and only while a deck is watching. Its edge caches them for 1-10 s, so faster than 10 s gains nothing.
TICK = 60
FAST = 10
CRICKET = "https://site.web.api.espn.com/apis/v2/scoreboard/header?sport=cricket&lang=en&region=in"
SITE = "https://site.api.espn.com/apis/site/v2/sports/"
FOOTBALL = {"fifa.world": ("World Cup", False), "uefa.euro": ("Euros", False),  # league: (label, big clubs only)
            "eng.1": ("Premier League", True), "uefa.champions": ("Champions League", True)}
BIG = {"Arsenal", "Chelsea", "Liverpool", "Manchester City", "Manchester United", "Tottenham Hotspur", "Real Madrid",
       "Barcelona", "Atlético Madrid", "Bayern Munich", "Borussia Dortmund", "Paris Saint-Germain", "Internazionale",
       "AC Milan", "Juventus"}
ICC = re.compile(r"\bICC\b.*\b(World Cup|Champions Trophy|World Test Championship)\b")
NOT_ICC = re.compile(r"Women|Under-19|U19|Qualif|League")


def cricket(header: dict) -> list[dict]:
    out = []
    for sport in header.get("sports", []):
        for league in sport.get("leagues", []):
            name = league.get("name", "")
            ipl, icc = "Indian Premier League" in name, bool(ICC.search(name)) and not NOT_ICC.search(name)
            for e in league.get("events", []):
                sides = sorted(e.get("competitors", []), key=lambda t: t.get("order", 0))
                india = (any(t.get("displayName") == "India" for t in sides)
                         and e.get("class", {}).get("internationalClassId") in ("1", "2", "3"))  # Test, ODI, T20I
                if e.get("status") != "in" or len(sides) != 2 or not (india or ipl or icc):
                    continue
                batting, overs, target, teams = str(e.get("fullStatus", {}).get("battingTeamId", "")), "", "", []
                for t in sides:  # "29/1 (6/50 ov, target 210)" -> runs "29/1", overs "6", target "210"
                    runs, ov, tgt = re.match(r"(.*?)\s*(?:\(([\d.]+)(?:/\d+)? ov(?:, target (\d+))?[^)]*\))?$",
                                             t.get("score") or "").groups()
                    on = str(t.get("id")) == batting
                    overs, target = (ov or overs, tgt or target) if on else (overs, target)
                    teams.append({"name": t.get("displayName", ""), "abbr": t.get("abbreviation", ""), "score": runs,
                                  "logo": t.get("logo"), "flag": bool(t.get("isNational")), "on": on})
                short = "IPL" if ipl else re.sub(r"ICC |Men's |\s*\d{4}(/\d{2})?", "", name).strip() if icc else ""
                title = re.sub(r"\s*\(.*?\)", "", e.get("title", ""))
                out.append({"sport": "cricket", "rank": 0 if india else 1, "teams": teams,
                            "eyebrow": " · ".join(x for x in (short, title, overs and f"{overs} ov",
                                                              target and f"target {target}") if x),
                            "line": " v ".join(" ".join(x for x in (t["name"], t["score"], "*" if t["on"] else "") if x)
                                               for t in teams)})
    return out


def football(label: str, big_only: bool, board: dict) -> list[dict]:
    out = []
    for e in board.get("events", []):
        status, sides = e["status"], sorted(e["competitions"][0]["competitors"], key=lambda t: t["homeAway"] != "home")
        if status["type"]["state"] != "in" or (big_only and not all(t["team"]["displayName"] in BIG for t in sides)):
            continue
        teams = [{"name": t["team"]["displayName"], "abbr": t["team"]["abbreviation"], "score": t.get("score", ""),
                  "logo": t["team"].get("logo"), "flag": "/countries/" in (t["team"].get("logo") or "")} for t in sides]
        out.append({"sport": "football", "rank": 3, "teams": teams,
                    "eyebrow": f"{label} · {status['type']['shortDetail']}",
                    "line": " v ".join(f"{t['name']} {t['score']}" for t in teams)})
    return out


def f1(board: dict) -> list[dict]:
    out, logo = [], next((x["href"] for lg in board.get("leagues", []) for x in lg.get("logos", [])), None)
    for e in board.get("events", []):
        for race in e.get("competitions", []):
            if race["type"]["abbreviation"] != "Race" or race["status"]["type"]["state"] != "in":
                continue
            # the top two by surname, with their flags; event names carry sponsors ("Heineken Las Vegas GP"),
            # so the eyebrow just says F1
            teams = [{"name": d["athlete"]["displayName"], "abbr": d["athlete"]["displayName"].split()[-1], "score": "",
                      "logo": d["athlete"].get("flag", {}).get("href"), "flag": True}
                     for d in sorted(race.get("competitors", []), key=lambda d: d.get("order", 99))[:2]]
            lap = race["status"].get("period")
            head = f"{teams[0]['abbr']} leads {teams[1]['abbr']}" if len(teams) == 2 else "Race on"
            out.append({"sport": "f1", "rank": 2, "logo": logo, "teams": teams if len(teams) == 2 else [], "headline": head,
                        "eyebrow": f"F1 · Lap {lap}" if lap else "F1", "line": f"Formula 1, lap {lap}: {head}"})
    return out


SOURCES = [("cricket", CRICKET, cricket), ("f1", SITE + "racing/f1/scoreboard", f1),
           *[("football", f"{SITE}soccer/{lg}/scoreboard", partial(football, *how)) for lg, how in FOOTBALL.items()]]


async def live(client: httpx.AsyncClient, last: dict | None = None, sources=SOURCES,
               resting: dict | None = None) -> dict | None:
    """The most important qualifying match on now, or None. A feed that fails once keeps its last match on screen.
    A 403 or 429 rests that feed (resting: {url: (until, strikes)}): Retry-After, else 2, 4, 8 ... up to 30 minutes,
    and while it rests its match is dropped rather than left up stale."""
    resting = {} if resting is None else resting
    found, failed = [], set()
    for sport, url, pick in sources:
        if resting.get(url, (0, 0))[0] > time.monotonic():
            continue
        try:
            r = await client.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code in (403, 429):
                strikes, after = resting.get(url, (0, 0))[1] + 1, r.headers.get("retry-after", "")
                wait = max(int(after) if after.isdigit() else 0, min(60 * 2 ** strikes, 1800))
                resting[url] = (time.monotonic() + wait, strikes)
                log.warning("%s scores: ESPN said %s, resting the feed %d s", sport, r.status_code, wait)
            r.raise_for_status()
            resting.pop(url, None)
            found += [{**m, "feed": url} for m in pick(r.json())]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            log.info("%s scores unavailable: %s", sport, type(e).__name__)
            failed.add(sport)
    if last and last["sport"] in failed and not last.get("kept"):  # one tick only, never a frozen score
        found.append({**last, "kept": True})
    return min(found, key=lambda m: m["rank"], default=None)


def spoken(title: str) -> str:
    """ "India 245/6 *" reads aloud as "India 245 for 6"."""
    text = re.sub(r"(\d+)/(\d+)", r"\1 for \2", title.replace("*", ""))
    return " ".join(text.split()).replace(" v ", " versus ")


async def watch(client: httpx.AsyncClient, publish, *, state: dict | None = None, watching=lambda: True,
                sleep=asyncio.sleep, ticks: int | None = None):
    """Publish the match worth showing (or none) to the deck. Every TICK all feeds; while a match is on and
    watching() (a deck is connected), just its feed every FAST. The deck hears only changes, plus every sweep (so a
    deck that reconnects catches up). Nothing is spoken. state["score"]: the match as a sentence, for "what's the
    score"."""
    state = {} if state is None else state
    last: dict | None = None
    since, resting = TICK, {}  # seconds since the last full sweep; feeds ESPN told to slow down
    while ticks is None or ticks > 0:
        try:  # one odd score must not stop the watcher for good
            sweep = not last or since >= TICK
            now = await live(client, last, SOURCES if sweep else [s for s in SOURCES if s[1] == last["feed"]], resting)
            since = 0 if sweep else since
            if sweep or now != last:
                publish("score", **({"match": now} if now else {}))
            last, state["score"] = now, now and now["line"]
        except Exception:
            log.exception("scores tick failed")
        ticks = None if ticks is None else ticks - 1
        wait = FAST if last and watching() else TICK
        since += wait
        await sleep(wait + random.uniform(0, 2))  # jitter, so the requests don't land on a fixed beat
