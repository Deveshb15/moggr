"""MCP server Hermes connects to (registered as `moggr`, so tools appear as mcp_moggr_*)."""
from mcp.server.mcpserver import MCPServer

from .spotify import Spotify, SpotifyError


def build(spotify: Spotify) -> MCPServer:
    mcp = MCPServer("moggr", instructions="Controls the user's desk: Spotify playback on their Mac.")

    @mcp.tool()
    async def spotify_now_playing() -> dict:
        """What is playing on Spotify right now (title, artist, device, volume), or nothing."""
        try:
            return await spotify.now_playing() or {"playing": None}
        except SpotifyError as e:
            return {"error": str(e)}

    @mcp.tool()
    async def spotify_control(action: str, value: int | None = None) -> str:
        """Control Spotify on the user's Mac. action: play, pause, toggle, next, previous,
        volume (value 0-100), shuffle (value 1 on / 0 off)."""
        try:
            await spotify.control(action, value)
            return "ok"
        except SpotifyError as e:
            return f"error: {e}"

    @mcp.tool()
    async def spotify_search_play(query: str, kind: str = "playlist") -> str:
        """Search Spotify and start playing the best match on the user's Mac.
        kind: playlist (default, good for moods/genres like 'lo-fi focus'), track, album, artist."""
        try:
            return f"playing {await spotify.search_play(query, kind)}"
        except SpotifyError as e:
            return f"error: {e}"

    return mcp
