"""Name a song from ~10 s of room audio with AudD. Works without a key at a low daily limit; AUDD_API_TOKEN raises it."""
import httpx

URL = "https://api.audd.io/"


class SongIdError(Exception):
    pass


async def identify(client: httpx.AsyncClient, audio: bytes, ctype: str, token: str = "") -> dict | None:
    """{title, artist, uri (Spotify track or None)}, or None when AudD doesn't recognise it."""
    data = {"return": "spotify", **({"api_token": token} if token else {})}
    try:
        r = await client.post(URL, data=data, files={"file": ("clip", audio, ctype)}, timeout=30)
        r.raise_for_status()
        body = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise SongIdError(f"AudD unreachable: {type(e).__name__}") from e
    if body.get("status") != "success":
        raise SongIdError((body.get("error") or {}).get("error_message", "AudD error"))
    song = body.get("result")
    if not song:
        return None
    return {"title": song.get("title", ""), "artist": song.get("artist", ""),
            "uri": (song.get("spotify") or {}).get("uri")}
