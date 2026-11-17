"""Zoro's Mac helper: tells moggr-server what's playing on this Mac and runs its playback commands.

It only connects out (HTTPS to the server, with a bearer token); nothing listens on the Mac. It runs only the
commands in command_argv(): play/pause/toggle/next/previous for whatever is playing (MediaRemote, via
../nowplaying), and for Spotify: play a spotify: URI (opening Spotify first if it's closed), open it, set its volume,
seek, shuffle and repeat. It also uploads each new artwork once (a YouTube thumbnail, an album cover).
Standard library only, so the system /usr/bin/python3 (3.9) runs it from a LaunchAgent (see install.sh).
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("ZORO_HOME") or Path.home() / "Library/Application Support/Zoro")
URI = re.compile(r"spotify:(track|album|playlist|artist):[A-Za-z0-9]{10,40}")
SIMPLE = {"play", "pause", "toggle", "next", "previous"}
HEARTBEAT = 30.0  # a full read and post even when nothing changed, so the server knows the Mac is still here
log = logging.getLogger("zoro-mac")


def changed(old: dict | None, new: dict, dt: float) -> bool:
    """Worth telling the server: another track, app or play state, or a seek (position off by more than 5 s)."""
    if old is None or any(old.get(k) != new.get(k) for k in ("title", "artist", "app", "playing", "volume")):
        return True
    expected = float(old.get("elapsed") or 0) + (dt if old.get("playing") else 0)
    return abs(float(new.get("elapsed") or 0) - expected) > 5


def spotify_script(*lines: str) -> list[str]:
    return ["/usr/bin/osascript", *[a for line in lines for a in ("-e", line)]]


def command_argv(cmd: dict) -> list[str] | None:
    """The one process to run for a server command, or None when it isn't allowed."""
    op = cmd.get("op")
    if op in SIMPLE:
        return ["/usr/bin/perl", str(HOME / "nowplaying.pl"), str(HOME / "libzoronp.dylib"), op]
    if op == "play_uri":
        uri, ctx = str(cmd.get("uri", "")), cmd.get("context")
        if not URI.fullmatch(uri) or (ctx is not None and not URI.fullmatch(str(ctx))):
            return None
        target = f'play track "{uri}"' + (f' in context "{ctx}"' if ctx else "")
        return spotify_script('set wasRunning to application "Spotify" is running',
                              'tell application "Spotify" to launch',
                              "if not wasRunning then delay 4",  # a cold start ignores play for a few seconds
                              f'tell application "Spotify" to {target}')
    if op == "seek":  # Spotify only: seconds into the song
        v = cmd.get("value")
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 6 * 3600:
            return None
        return spotify_script(f'if application "Spotify" is running then tell application "Spotify" to set player position to {v}')
    if op in ("shuffle", "repeat"):  # Spotify only: on or off
        v = cmd.get("value")
        if not isinstance(v, bool):
            return None
        prop = "shuffling" if op == "shuffle" else "repeating"
        return spotify_script(f'if application "Spotify" is running then tell application "Spotify" to set {prop} to '
                              + ("true" if v else "false"))
    if op == "open":
        return spotify_script('tell application "Spotify" to activate')
    if op == "volume":
        v = cmd.get("value")
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 100:
            return None
        return spotify_script('if application "Spotify" is running then tell application "Spotify" to set sound volume to '
                              + str(v))
    return None


def run(argv: list[str], timeout: float = 20) -> str:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("%s failed: %s", argv[0], e)
        return ""


NP = ["/usr/bin/perl", str(HOME / "nowplaying.pl"), str(HOME / "libzoronp.dylib")]


def parse(line: str) -> dict:
    try:
        state = json.loads(line)
    except ValueError:
        return {}
    return state if isinstance(state, dict) and "error" not in state else {}


def spotify_extras() -> dict:
    """Track URI, volume, shuffle and repeat, only while Spotify runs (addressing it through its scripting would start
    it). The artwork comes from MediaRemote like every other app's (see Reporter.upload_art)."""
    if not run(["/usr/bin/pgrep", "-x", "Spotify"]):
        return {}
    extra = run(spotify_script('tell application "Spotify" to (id of current track) & "|" & (sound volume as string) '
                               '& "|" & (shuffling as string) & "|" & (repeating as string)'), timeout=8).split("|")
    if len(extra) != 4:
        return {}
    uri, vol, shuffling, repeating = extra
    return {"uri": uri if URI.fullmatch(uri) else None, "volume": int(vol) if vol.isdigit() else None,
            "shuffle": shuffling == "true", "repeat": "context" if repeating == "true" else "off"}


# Browsers that play media; macOS only says which browser, so the tab's site comes from its own scripting.
BROWSERS = {"com.brave.Browser": "Brave Browser", "com.google.Chrome": "Google Chrome",
            "company.thebrowser.Browser": "Arc", "com.microsoft.edgemac": "Microsoft Edge", "com.apple.Safari": "Safari"}
# The playing tab is the one whose title contains the now-playing title. The title is the web page's, so it reaches the
# script as an argument (data), never inside the script text (code); the browser name is ours (BROWSERS), written in so
# AppleScript can load that browser's dictionary.
FIND_TAB = """on run argv
  set wanted to item 1 of argv
  tell application "{browser}"
    repeat with w in windows
      repeat with t in tabs of w
        if ({name} of t) contains wanted then return URL of t
      end repeat
    end repeat
  end tell
  return ""
end run"""


def site_of(app: str, title: str) -> str | None:
    """The playing tab's site ("netflix.com") for a browser, else None. Only the host leaves the Mac, not the URL."""
    from urllib.parse import urlsplit
    browser = BROWSERS.get(app)
    if not browser or not title:  # (it's running: it's what macOS says is playing)
        return None
    script = FIND_TAB.replace("{browser}", browser).replace("{name}", "name" if app == "com.apple.Safari" else "title")
    url = run(["/usr/bin/osascript", "-e", script, title], timeout=8)
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host or None


def artwork() -> tuple[str, str, bytes] | None:
    """(art_id, mime, bytes) of the current artwork, or None."""
    import base64
    env = {**os.environ, "ZORO_NP_ART": "1"}
    try:
        raw = subprocess.run([*NP, "get"], capture_output=True, text=True, timeout=8, env=env).stdout.strip()
        d = json.loads(raw.splitlines()[-1])
        data = base64.b64decode(d.get("art") or "")
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return None
    mime = d.get("mime") or "image/jpeg"
    if not data or not d.get("art_id") or not mime.startswith("image/") or len(data) > 1_000_000:
        return None
    return d["art_id"], mime, data


class Reporter:
    """Sends the Mac's state to the server: on every change from the stream, after a command, and every HEARTBEAT.
    Spotify's extras are asked for only when the track changes or after a command, not on every report."""

    def __init__(self, server, extras=spotify_extras, clock=time.monotonic, art=artwork, site=site_of):
        self.server, self.extras, self.clock, self.art, self.site = server, extras, clock, art, site
        self.uploaded: set[str] = set()  # art_ids the server already has (since this helper started)
        self.lock = threading.Lock()
        self.last: dict | None = None
        self.last_at = self.sent_at = 0.0
        self.key = None
        self.cached: dict = {}

    def report(self, state: dict, fresh_extras: bool = False, force: bool = False):
        with self.lock:
            key = (state.get("app"), state.get("title"), state.get("artist"))
            if state.get("app") == "com.spotify.client":
                if fresh_extras or key != self.key:
                    self.cached = self.extras()
                state = {**state, **self.cached}
            elif state.get("app") in BROWSERS:
                # asked once per title; while unknown (e.g. macOS still asking you to allow it), again every minute
                if key != self.key or (not self.cached.get("site") and self.clock() - self.cached.get("at", 0) > 60):
                    self.cached = {"site": self.site(state["app"], state.get("title", "")), "at": self.clock()}
                if self.cached.get("site"):
                    state = {**state, "site": self.cached["site"]}
            self.key = key
            if state.get("art_id") and state["art_id"] not in self.uploaded:
                self.upload_art(state["art_id"])
            now = self.clock()
            if force or changed(self.last, state, now - self.last_at) or now - self.sent_at > HEARTBEAT:
                try:
                    reply = self.server.call("POST", "/mac/state", state)
                    self.sent_at = now
                    if isinstance(reply, dict) and reply.get("need_art"):  # the server dropped it since (it keeps a few)
                        self.uploaded.discard(state["art_id"])
                        self.upload_art(state["art_id"])
                except (OSError, ValueError) as e:  # offline or the server restarting: the next report retries
                    log.info("state not sent: %s", e)
                    self.uploaded.clear()  # a restarted server has lost its artwork: send it again
            self.last, self.last_at = state, now
            current.clear()
            current.update(state)


    def upload_art(self, art_id: str):
        got = self.art()
        if not got or got[0] != art_id:  # the track moved on while we looked: the next report uploads the new one
            return
        try:
            self.server.upload(f"/mac/art?id={art_id}", got[1], got[2])
            self.uploaded.add(art_id)
        except (OSError, ValueError) as e:
            log.info("art not sent: %s", e)


def read_state() -> dict:
    raw = run([*NP, "get"], timeout=8)
    return parse(raw.splitlines()[-1]) if raw else {}


def streamer(reporter: Reporter):
    """Follows macOS's now-playing change notifications (nowplaying.pl stream): no work while nothing changes."""
    while True:
        try:
            proc = subprocess.Popen([*NP, "stream"], stdout=subprocess.PIPE, text=True)
            for line in proc.stdout:
                log.info("now playing changed")
                reporter.report(parse(line))
            proc.wait()
        except OSError as e:
            log.warning("stream failed: %s", e)
        time.sleep(5)  # the stream ended (e.g. after a macOS update): start it again


def ticker(reporter: Reporter):
    """The safety net: a full read every HEARTBEAT, in case a notification was missed (and to stay online)."""
    while True:
        time.sleep(HEARTBEAT)
        reporter.report(read_state(), force=True)


class Server:
    def __init__(self, url: str, token: str):
        self.url, self.token = url.rstrip("/"), token

    def upload(self, path: str, mime: str, data: bytes):
        req = urllib.request.Request(self.url + path, method="POST", data=data,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": mime,
                                              "User-Agent": "zoro-mac"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 15):
        req = urllib.request.Request(self.url + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json", "User-Agent": "zoro-mac"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)


current: dict = {}  # the latest state, for the commander


def commander(server: Server, reporter: Reporter):
    backoff = 2.0
    while True:
        try:
            cmds = server.call("GET", "/mac/commands?wait=25", timeout=35)
            backoff = 2.0
        except (OSError, ValueError) as e:
            log.info("command poll failed: %s", e)
            reporter.uploaded.clear()  # the server went away (a restart drops this held request): it needs the artwork again
            time.sleep(backoff)
            backoff = min(60.0, backoff * 2)
            continue
        for cmd in cmds if isinstance(cmds, list) else []:
            argv = command_argv(cmd) if isinstance(cmd, dict) else None
            if argv is None:
                log.warning("refused command %r", cmd)
                continue
            if cmd["op"] == "play_uri" and current.get("playing") and current.get("app") != "com.spotify.client":
                run(command_argv({"op": "pause"}))  # a YouTube tab or Netflix is playing: stop it first
            run(argv, timeout=30)
            time.sleep(0.6)  # let the player settle, then report at once (and refresh Spotify's volume and artwork)
            reporter.report(read_state(), fresh_extras=True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = json.loads((HOME / "config.json").read_text())
    server = Server(config["server"], config["token"])
    reporter = Reporter(server)
    threading.Thread(target=streamer, args=(reporter,), daemon=True).start()
    threading.Thread(target=ticker, args=(reporter,), daemon=True).start()
    commander(server, reporter)


if __name__ == "__main__":
    main()
