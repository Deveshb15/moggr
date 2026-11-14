import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone

from moggr import calendar

NOW = datetime(2026, 11, 14, 9, 0, tzinfo=timezone.utc)
iso = lambda minutes: (NOW + timedelta(minutes=minutes)).isoformat()


def test_upcoming_skips_all_day_and_ended_events_and_names_free_busy_ones():
    events = [{"id": "a", "summary": "Standup", "start": iso(30), "end": iso(45)},
              {"id": "b", "summary": "(no title)", "start": iso(4), "end": iso(34)},
              {"id": "c", "summary": "Holiday", "start": "2026-11-14", "end": "2026-11-15"},
              {"id": "d", "summary": "Done", "start": iso(-60), "end": iso(-30)},
              {"id": "e", "summary": "Broken", "start": "nope T", "end": ""}]
    got = calendar.upcoming(events, NOW)
    assert [(e["id"], e["title"]) for e in got] == [("b", "Busy"), ("a", "Standup")]


def fake_cli(tmp_path, events):
    """A stand-in for google_api.py: prints the events as JSON, like the real CLI."""
    f = tmp_path / "events.json"
    f.write_text(json.dumps(events))
    return [sys.executable, "-c", f"import sys; print(open({str(f)!r}).read())"]


def run(tmp_path, cmd, ticks, clock=lambda: NOW):
    published, reminded = [], []

    async def no_sleep(_):
        pass
    asyncio.run(calendar.watch(tmp_path, ["primary"], lambda t, **d: published.append(d), reminded.append,
                               cmd=cmd, clock=clock, sleep=no_sleep, ticks=ticks))
    return published, reminded


def test_nothing_happens_until_google_is_connected(tmp_path):
    assert run(tmp_path, fake_cli(tmp_path, [{"start": iso(3), "end": iso(30)}]), ticks=2) == ([], [])


def test_next_meeting_is_published_and_reminded_once(tmp_path):
    (tmp_path / "google_token.json").write_text("{}")
    cmd = fake_cli(tmp_path, [{"id": "x", "summary": "1:1", "start": iso(4), "end": iso(30)}])
    published, reminded = run(tmp_path, cmd, ticks=3)
    assert published[0] == {"title": "1:1", "start": iso(4)} and len(published) == 3
    assert [e["id"] for e in reminded] == ["x"]  # three ticks inside the window, one reminder


def test_a_failed_read_keeps_the_last_good_list(tmp_path):
    (tmp_path / "google_token.json").write_text("{}")
    cmd = fake_cli(tmp_path, [{"id": "x", "summary": "Sync", "start": iso(60), "end": iso(90)}])
    out = []

    async def break_cli(_):  # after the first good read the CLI starts printing garbage
        (tmp_path / "events.json").write_text("not json")
    asyncio.run(calendar.watch(tmp_path, ["primary"], lambda t, **d: out.append(d), lambda e: None,
                               cmd=cmd, clock=lambda: NOW, sleep=break_cli, ticks=2))
    assert [p.get("title") for p in out] == ["Sync", "Sync"]


def test_todays_meetings_tool_says_when_google_isnt_connected():
    from moggr import mcp_tools
    from moggr.events import Hub
    call = lambda state: str(asyncio.run(mcp_tools.build(None, None, Hub(), meetings=state).call_tool("todays_meetings", {})))
    assert '"connected": false' in call({})
    got = call({"upcoming": [{"title": "Standup", "start": NOW}]})
    assert '"connected": true' in got and "Sat 2:30 PM" in got and "Standup" in got
