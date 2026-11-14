"""India's live cricket score from Cricinfo's live-scores RSS (no key). Titles look like
"India 245/6 * v Australia 301/10" (* marks the batting side) or "No Match in progress..".
"""
import asyncio
import logging
import re
import xml.etree.ElementTree as ET

import httpx

log = logging.getLogger("moggr.cricket")
URL = "https://static.cricinfo.com/rss/livescores.xml"
TICK = 120  # the feed's own ttl is 2 minutes


def india_match(rss: str) -> str | None:
    """The first live item mentioning India, as its score line; None when there's none."""
    for item in ET.fromstring(rss).iter("item"):
        title = " ".join((item.findtext("title") or "").split())
        if re.search(r"\bIndia\b", title) and "No Match" not in title:
            return title
    return None


def wickets(title: str) -> dict[str, int]:
    """Wickets per side: "India 245/6 * v Australia 301/10" -> {"India": 6, "Australia": 10}."""
    out = {}
    for part in title.replace("*", "").split(" v "):
        name, scores = re.match(r"\s*([^\d]*?)\s*((?:\d+/\d+.*)?)$", part).groups()
        if found := re.findall(r"\d+/(\d+)", scores):  # Tests: "245/10 & 120/2" -> the current innings
            out[name] = int(found[-1])
    return out


def spoken(title: str) -> str:
    """ "India 245/6 *" reads aloud as "India 245 for 6"."""
    text = re.sub(r"(\d+)/(\d+)", r"\1 for \2", title.replace("*", ""))
    return " ".join(text.split()).replace(" v ", " versus ")


async def watch(client: httpx.AsyncClient, publish, wicket, *, state: dict | None = None, sleep=asyncio.sleep,
                ticks: int | None = None):
    """Every TICK: publish India's match (or none) to the deck and call wicket(title) when a side loses one.
    state["score"]: the latest score line (or None), for "what's the score"."""
    state = {} if state is None else state
    last: str | None = None
    while ticks is None or ticks > 0:
        try:
            r = await client.get(URL, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            now = india_match(r.text)
        except (httpx.HTTPError, ET.ParseError) as e:
            log.info("cricket feed unavailable: %s", type(e).__name__)
            now = last  # keep showing the last score
        if now and last and any(w > wickets(last).get(side, w) for side, w in wickets(now).items()):
            wicket(now)
        publish("cricket", **({"score": now} if now else {}))
        last = state["score"] = now
        ticks = None if ticks is None else ticks - 1
        await sleep(TICK)
