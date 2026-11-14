import asyncio

import httpx

from moggr import cricket

FEED = """<?xml version="1.0"?><rss><channel>
<item><title>Australia Women 120/3 v England Women</title></item>
<item><title>{}</title></item></channel></rss>"""


def test_india_match_and_wickets():
    assert cricket.india_match(FEED.format("India 245/6 * v Australia 301/10")) == "India 245/6 * v Australia 301/10"
    assert cricket.india_match(FEED.format("No Match in progress..")) is None
    assert cricket.wickets("India 245/6 * v Australia 301/10") == {"India": 6, "Australia": 10}
    assert cricket.wickets("England 301/10 & 120/2 * v India 400/10") == {"England": 2, "India": 10}
    assert cricket.wickets("India v Australia") == {}
    assert cricket.spoken("India 245/6 * v Australia") == "India 245 for 6 versus Australia"


def test_watch_speaks_once_per_wicket_and_keeps_the_last_score_on_errors():
    feeds = [FEED.format("India 100/2 * v Australia"), FEED.format("India 104/3 * v Australia"), None,
             FEED.format("India 110/3 * v Australia")]

    def handler(req):
        body = feeds.pop(0)
        return httpx.Response(500) if body is None else httpx.Response(200, text=body)
    published, said = [], []

    async def no_sleep(_):
        pass
    asyncio.run(cricket.watch(httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                              lambda t, **d: published.append(d), said.append, sleep=no_sleep, ticks=4))
    assert said == ["India 104/3 * v Australia"]
    assert [p.get("score") for p in published] == ["India 100/2 * v Australia", "India 104/3 * v Australia",
                                                   "India 104/3 * v Australia", "India 110/3 * v Australia"]
