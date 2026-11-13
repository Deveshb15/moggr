"""In-process pub/sub fanned out to deck clients over SSE."""
import asyncio
import json
from collections import deque


class Hub:
    def __init__(self, keepalive: float = 45):  # each ping wakes the phone's radio; 45 s stays under proxy idle cuts
        self._subs: set[asyncio.Queue] = set()
        self._keepalive = keepalive
        self.notices: deque = deque(maxlen=20)  # replayed to a deck that (re)connects, so nothing is missed
        self.battery: dict | None = None  # the deck's latest battery report: {level, charging, hours, at}

    @property
    def listening(self) -> bool:
        return bool(self._subs)

    def publish(self, type: str, **data) -> None:
        event = {"type": type, **data}
        if type == "notify":
            self.notices.append(event)
        for q in list(self._subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:  # slow client: drop rather than block everyone
                pass

    async def stream(self):
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        try:
            yield ": connected\nretry: 15000\n\n"  # a dropped deck retries every 15 s, not the 3 s default
            for event in list(self.notices):
                yield f"data: {json.dumps({**event, 'replay': True})}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), self._keepalive)
                    yield f"data: {json.dumps(event)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            self._subs.discard(q)
