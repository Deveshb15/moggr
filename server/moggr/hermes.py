"""Client for the Hermes API server (loopback only; the browser never sees the key)."""
import json
import time
from collections.abc import AsyncIterator

import httpx

IDLE_RESET = 30 * 60  # seconds of quiet before the desk starts a fresh Hermes conversation


class Session:
    """The Hermes conversation the desk talks in. A long-lived one makes every turn re-read its whole history
    (79 messages, ~26k tokens, +1.5 s per turn), so a new one starts after IDLE_RESET of quiet.
    Long-term facts survive in Hermes's memory tool."""
    def __init__(self, clock=time.time):
        self._clock, self._last, self.id = clock, 0.0, ""

    def current(self) -> str:
        now = self._clock()
        if not self.id or now - self._last > IDLE_RESET:
            self.id = "desk-" + time.strftime("%Y%m%d-%H%M%S", time.gmtime(now))
        self._last = now
        return self.id


class HermesError(Exception):
    pass


async def parse_sse(lines: AsyncIterator[str]) -> AsyncIterator[str]:
    """Yield text deltas from an OpenAI Responses SSE stream."""
    async for line in lines:
        if not line.startswith("data:"):
            continue  # skips "event:" lines and ": keepalive" comments
        payload = line[5:].strip()
        if payload == "[DONE]":
            return
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "response.output_text.delta":
            yield event.get("delta", "")
        elif kind in ("response.failed", "error"):
            raise HermesError(json.dumps(event)[:300])


async def stream_reply(client: httpx.AsyncClient, url: str, key: str, text: str,
                       session: str = "desk", image: str | None = None) -> AsyncIterator[str]:
    """image: a data:image/... URL sent with the text (the deck's camera snapshot)."""
    content = [{"type": "input_text", "text": text}, {"type": "input_image", "image_url": image}] if image else text
    body = {"model": "hermes-agent", "input": [{"role": "user", "content": content}] if image else text,
            "conversation": session, "stream": True}
    headers = {"Authorization": f"Bearer {key}", "X-Hermes-Session-Key": session}
    try:
        async with client.stream("POST", f"{url}/v1/responses", json=body, headers=headers,
                                 timeout=httpx.Timeout(300, connect=5)) as r:
            if r.status_code != 200:
                raise HermesError(f"hermes returned {r.status_code}")
            async for delta in parse_sse(r.aiter_lines()):
                yield delta
    except httpx.HTTPError as e:
        raise HermesError(f"hermes unreachable: {type(e).__name__}") from e
