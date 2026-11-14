"""Meeting reminders from Google Calendar, read through the Hermes google-workspace skill's CLI with its token.

Inert until Devesh connects Google: each tick first checks that the token file exists. Calendars come from
MOGGR_CALENDARS (comma-separated ids; a work calendar shared to Zoro's account is listed by its owner's address).
A free/busy-only share has no titles, so those events show as "Busy".
"""
import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("moggr.calendar")
TICK = 120   # seconds between calendar reads
WARN = 300   # remind this many seconds before a start (TICK < WARN, so every start gets one tick inside the window)
AHEAD = timedelta(hours=12)


def upcoming(events: list[dict], now: datetime) -> list[dict]:
    """Timed events that haven't ended, soonest first. All-day events (a date, no time) are skipped."""
    out = []
    for e in events:
        start, end = str(e.get("start", "")), str(e.get("end", "") or e.get("start", ""))
        if "T" not in start:
            continue
        try:
            s, f = datetime.fromisoformat(start), datetime.fromisoformat(end)
        except ValueError:
            continue
        if f > now:
            title = e.get("summary") or ""
            out.append({"id": e.get("id") or f"{start}|{title}", "title": "Busy" if title in ("", "(no title)") else title,
                        "start": s})
    return sorted(out, key=lambda e: e["start"])


async def read(cmd: list[str], calendars: list[str], now: datetime, home: str) -> list[dict] | None:
    """Events from every calendar for the next AHEAD; None if any read failed (keep the last good list)."""
    events = []
    for cal in calendars:
        argv = [*cmd, "calendar", "list", "--start", now.isoformat(), "--end", (now + AHEAD).isoformat(),
                "--calendar", cal]
        try:
            proc = await asyncio.create_subprocess_exec(*argv, env={**os.environ, "HERMES_HOME": home},
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(proc.communicate(), 60)
            if proc.returncode != 0:
                log.warning("calendar %s read failed (%s): %s", cal, proc.returncode, err.decode(errors="replace")[-300:])
                return None
            got = json.loads(out)
        except (OSError, TimeoutError, ValueError) as e:
            log.warning("calendar %s read failed: %s", cal, type(e).__name__)
            return None
        if not isinstance(got, list):
            return None
        events += [e for e in got if isinstance(e, dict)]
    return events


async def watch(home: Path, calendars: list[str], publish, remind, *, state: dict | None = None,
                cmd: list[str] | None = None, clock=lambda: datetime.now(timezone.utc), sleep=asyncio.sleep,
                ticks: int | None = None):
    """Every TICK: publish the next meeting (or none) and remind once per event WARN seconds before it starts.
    state (shared with the todays_meetings tool) gets "upcoming": the next AHEAD of meetings, once connected."""
    state = {} if state is None else state
    if cmd is None:  # Hermes's own Python (its install pins a versioned folder), where the skill's Google libs live
        pythons = sorted(home.glob("tools/python-*/bin/python3"))
        cmd = [str(pythons[-1]) if pythons else "python3",
               str(home / "hermes-agent/skills/productivity/google-workspace/scripts/google_api.py")]
    told: set[str] = set()
    events: list[dict] = []
    while ticks is None or ticks > 0:
        if (home / "google_token.json").exists():
            now = clock()
            got = await read(cmd, calendars, now, str(home))
            if got is not None:
                events = got
            soon = state["upcoming"] = upcoming(events, now)
            nxt = soon[0] if soon else None
            view = {"title": nxt["title"], "start": nxt["start"].isoformat()} if nxt else {}
            publish("calendar.next", **view)  # every tick: a deck that just connected gets it within TICK
            for e in soon:
                if 0 <= (e["start"] - now).total_seconds() <= WARN and e["id"] not in told:
                    told.add(e["id"])
                    remind(e)
        ticks = None if ticks is None else ticks - 1
        await sleep(TICK)
