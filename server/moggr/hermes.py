"""Client for the Hermes API server (loopback only; the browser never sees the key)."""
import json
from collections.abc import AsyncIterator

import httpx

CONVERSATION = "desk"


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


async def stream_reply(client: httpx.AsyncClient, url: str, key: str, text: str) -> AsyncIterator[str]:
    body = {"model": "hermes-agent", "input": text, "conversation": CONVERSATION, "stream": True}
    headers = {"Authorization": f"Bearer {key}", "X-Hermes-Session-Key": CONVERSATION}
    try:
        async with client.stream("POST", f"{url}/v1/responses", json=body, headers=headers,
                                 timeout=httpx.Timeout(300, connect=5)) as r:
            if r.status_code != 200:
                raise HermesError(f"hermes returned {r.status_code}")
            async for delta in parse_sse(r.aiter_lines()):
                yield delta
    except httpx.HTTPError as e:
        raise HermesError(f"hermes unreachable: {type(e).__name__}") from e
