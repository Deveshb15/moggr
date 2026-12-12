"""MCP server Hermes connects to (registered as `moggr`, so tools appear as mcp_moggr_*)."""
import asyncio
import os
import time
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer

from . import notes as notebook
from .events import Hub
from .pages import PageError, Pages
from .reports import search
from .spotify import Spotify, SpotifyError, link_uri
from .voice import Sentences
from .weather import Weather

DECK_APPS = ["home", "music", "clock", "zoro", "weather", "world", "focus", "apps", "launcher"]


def notify(hub: Hub, title: str, body: str = "", speak: bool = True, present_only: bool = False) -> None:
    """A deck notice: shown on the desk and, with speak, read aloud (also used by the research watcher).
    present_only: spoken only while presence sees the owner at the desk (code-build news)."""
    split = Sentences()
    hub.publish("notify", id=uuid.uuid4().hex[:12], at=int(time.time()), title=title, body=body,
                speak=bool(speak), present_only=present_only, say=split.feed(f"{title}. {body} ") + split.flush())


def build(spotify: Spotify, weather: Weather, hub: Hub, pages: Pages | None = None,
          reports: Path | None = None, notes: Path | None = None, meetings: dict | None = None,
          code=None) -> MCPServer:
    mcp = MCPServer("moggr", instructions=(
        "Controls the user's desk: the phone deck on their desk (a small landscape screen with apps) and "
        "Spotify playback on their Mac. Use deck_open / deck_focus for anything shown on the deck."))

    @mcp.tool()
    async def deck_open(app: str) -> str:
        """Open an app on the desk screen. app: home, music (now playing), clock, zoro (chat),
        weather, world (world clocks), focus (focus timer), apps (Android apps), launcher (all apps)."""
        if app not in DECK_APPS:
            return f"error: app must be one of {DECK_APPS}"
        hub.publish("deck.command", action="open", app=app)
        return "ok"

    @mcp.tool()
    async def deck_focus(action: str, minutes: int | None = None) -> str:
        """Control the focus timer on the desk screen (it also opens the Focus app).
        action: start (optional minutes, default 25), pause, stop."""
        if action not in ("start", "pause", "stop"):
            return "error: action must be start, pause or stop"
        hub.publish("deck.command", action="focus", op=action,
                    minutes=max(1, min(int(minutes), 180)) if minutes and action == "start" else None)
        return "ok"

    @mcp.tool()
    async def notify_deck(title: str, body: str = "", speak: bool = True) -> str:
        """Show a notification on the desk screen and (speak=true) have Zoro say it aloud, e.g. a reminder or a
        morning briefing. title: a few words. body: one or two short sentences. Use this for every reminder:
        a scheduled job that should reach the user must call notify_deck when it runs."""
        title, body = title.strip()[:120], body.strip()[:600]
        if not title:
            return "error: title is required"
        notify(hub, title, body, speak)
        return "shown on the desk" + (" and spoken" if speak else "")

    @mcp.tool()
    async def deck_battery() -> str:
        """The desk phone's battery: percent, whether it's charging, and roughly how many hours are left."""
        from .intents import spoken_battery
        return spoken_battery(hub.battery)

    @mcp.tool()
    async def desk_weather() -> dict:
        """Current weather, today's high/low, the next hours and air quality (US AQI). The first entry is where the owner
        is right now (the deck's phone travels with them; here=true), then the fixed cities (MOGGR_CITIES)."""
        return await weather.get()

    @mcp.tool()
    async def spotify_now_playing() -> dict:
        """What is playing on Spotify right now (title, artist, device, volume), or nothing."""
        try:
            return await spotify.now_playing() or {"playing": None}
        except SpotifyError as e:
            return {"error": str(e)}

    @mcp.tool()
    async def spotify_control(action: str, value: int | str | None = None) -> str:
        """Control Spotify on the user's Mac. action: play, pause, toggle, next, previous,
        volume (value 0-100), shuffle (value 1 on / 0 off), seek (value: position in ms),
        repeat (value: "off", "context" for the whole album/playlist, or "track")."""
        try:
            await spotify.control(action, value)
            return "ok"
        except SpotifyError as e:
            return f"error: {e}"

    @mcp.tool()
    async def spotify_search_play(query: str, kind: str = "playlist") -> str:
        """Search Spotify and start playing the best match on the user's Mac.
        kind: playlist (default, good for moods/genres like 'lo-fi focus'), track, album, artist.
        If this says Spotify is busy or rate limited, find the item's open.spotify.com link with web search
        (e.g. "<song> <artist> site:open.spotify.com/track") and play it with spotify_play_link."""
        try:
            return f"playing {await spotify.search_play(query, kind)}"
        except SpotifyError as e:
            return f"error: {e}"

    @mcp.tool()
    async def spotify_play_link(link: str) -> str:
        """Play one exact Spotify track, album, playlist or artist on the Mac, from its open.spotify.com link or
        spotify: URI. Opens Spotify on the Mac first if it's closed. Use it when spotify_search_play can't search."""
        uri = link_uri(link)
        if not uri:
            return "error: that isn't a Spotify track, album, playlist or artist link"
        try:
            await spotify.play(uri)
        except SpotifyError as e:
            return f"error: {e}"
        return f"playing {uri}"

    @mcp.tool()
    async def publish_page(title: str, content: str, notify: bool = True) -> str:
        """Publish a web page the owner asked for and get its link. content: a full HTML page (preferred), or plain
        text / Markdown, which is shown as a simple readable page. notify=true also sends the link to the owner on
        Telegram. The link is unlisted, not private: never include email contents, addresses, phone numbers,
        calendar details or anything remembered about other people unless the owner asked for that exact page."""
        if pages is None:
            return "error: page publishing isn't set up"
        try:
            url, sent = await pages.publish(title, content, notify)
        except PageError as e:
            return f"error: {e}"
        tail = " — link sent to Telegram" if sent else (" — but the Telegram message failed" if notify else "")
        return f"published: {url} (unlisted, not private){tail}"

    @mcp.tool()
    async def code_task(project: str, instruction: str) -> str:
        """Hand code work to Claude Code: building or changing a website, a script, an app, fixing code. It runs in
        the background; a website is deployed when done and the link goes to the owner on Telegram. project: a short
        name, the same one for every follow-up on that work (e.g. "hello"); a follow-up continues where the
        last run left off. For a change to an existing project, use its name exactly as code_status lists it. instruction: self-contained, what to build or change and anything the owner said about it;
        never include passwords or keys. Returns "queued ..." on success."""
        if code is None:
            return "error: Claude Code isn't set up"
        return code.queue(project, instruction.strip()[:8000])

    @mcp.tool()
    async def code_status(project: str = "") -> str:
        """Where the owner's code projects stand: waiting to start, running, live (with the link), done, waiting for
        you (with the question Claude Code asked) or failed (with why). project: one project's name, or empty for
        all of them, newest first."""
        if code is None:
            return "error: Claude Code isn't set up"
        return code.status(project)

    @mcp.tool()
    async def code_login(service: str) -> str:
        """Connect Claude Code to your own GitHub or Vercel account (service: github or vercel), after you have
        signed up in your browser. Returns a page and a one-time code: open that page in your browser, enter the
        code and approve. The code is single-use; never ask the owner for a password or token instead."""
        if code is None:
            return "error: Claude Code isn't set up"
        return await code.login(service.strip().lower())

    @mcp.tool()
    async def search_reports(query: str) -> dict:
        """Search the reports of background tasks and research you did for the owner earlier (the ones sent to Telegram).
        Use it whenever they ask what an earlier task or research found, or to pick up a task that stopped for them. query: the key words, e.g. "split keyboard price".
        Returns the best-matching reports in full. If matches is empty, all_reports lists every report's topic:
        retry with words from a fitting topic, or tell them there's no past research on that."""
        if reports is None:
            return {"error": "report search isn't set up"}
        return await asyncio.to_thread(search, reports, query)

    @mcp.tool()
    async def todays_meetings() -> dict:
        """The owner's meetings for the next 12 hours (title, or "Busy" when only free/busy is shared; start in your time zone).
        connected=false means Google Calendar isn't connected yet: say so instead of guessing."""
        if meetings is None or "upcoming" not in meetings:
            return {"connected": False, "meetings": []}
        tz = ZoneInfo(os.environ.get("MOGGR_TZ") or "UTC")
        return {"connected": True, "meetings": [{"title": e["title"], "start": e["start"].astimezone(tz).strftime("%a %-I:%M %p")}
                                                for e in meetings["upcoming"]]}

    @mcp.tool()
    async def save_note(text: str) -> str:
        """Save a note when the owner says "note that ...", "make a note ..." or "jot down ...". text: the note itself
        in their words, without the "note that". Then confirm in a few words."""
        if notes is None:
            return "error: notes aren't set up"
        try:
            note = await asyncio.to_thread(notebook.save, notes, text)
        except ValueError:
            return "error: the note is empty"
        return f"saved ({note['at']})"

    @mcp.tool()
    async def search_notes(query: str = "") -> dict:
        """Find the owner's saved notes. query: key words ("passport", "gift ideas"); empty gives the newest notes.
        Each note has its time and text. If nothing matches, say you have no note about that."""
        if notes is None:
            return {"error": "notes aren't set up"}
        return {"notes": await asyncio.to_thread(notebook.search, notes, query)}

    return mcp
