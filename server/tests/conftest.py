import json
import os
import time

import httpx
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("MOGGR_TZ", "Asia/Kolkata")  # before moggr is imported: the tests' times are India time

from moggr.app import create_app
from moggr.auth import COOKIE

SECRET = "x" * 40


def env(tmp_path):
    return {"MOGGR_SECRET": SECRET, "MOGGR_DATA": str(tmp_path), "MOGGR_MCP_TOKEN": "mcp-token-123456",
            "HERMES_KEY": "hk", "SPOTIFY_CLIENT_ID": "cid", "SPOTIFY_CLIENT_SECRET": "cs",
            "SPOTIFY_REDIRECT_URI": "https://x/spotify/callback", "MOGGR_CRICKET": "0",  # no live feed in tests
            "MOGGR_TZ": "Asia/Kolkata"}


@pytest.fixture
def make_client(tmp_path):
    """Build a TestClient whose outbound HTTP goes to `handler(request) -> httpx.Response`."""
    def build(handler=lambda r: httpx.Response(404), paired=True, voice=None):
        app = create_app(env(tmp_path), httpx.AsyncClient(transport=httpx.MockTransport(handler)), voice)
        client = TestClient(app, base_url="https://testserver")
        client.__enter__()
        if paired:
            code = app.state.auth.new_code()
            client.get(f"/pair?code={code}", follow_redirects=False)
        return client
    return build


def wait_for(pred, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def sse(*events):
    return "".join(f"event: x\ndata: {json.dumps(e)}\n\n" for e in events)
