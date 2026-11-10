"""In-process pub/sub fanned out to deck clients over SSE."""
import asyncio
import json


class Hub:
    def __init__(self, keepalive: float = 15):
        self._subs: set[asyncio.Queue] = set()
        self._keepalive = keepalive

    def publish(self, type: str, **data) -> None:
        event = {"type": type, **data}
        for q in list(self._subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:  # slow client: drop rather than block everyone
                pass

    async def stream(self):
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        try:
            yield ": connected\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), self._keepalive)
                    yield f"data: {json.dumps(event)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            self._subs.discard(q)
