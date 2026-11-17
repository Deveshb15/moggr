import asyncio
import json

from moggr import jobs


def job(**kw):
    return {"id": "j1", "name": "research: budget keyboards", "last_run_at": "2026-11-13T08:16:00", "last_status": "ok",
            "last_delivery_error": None, "last_delivery_unverified": None, **kw}


def test_a_delivered_report_is_announced_once():
    seen = {}
    assert jobs.changes(seen, [job()]) == [("sent", "budget keyboards", "j1")]
    assert jobs.changes(seen, [job()]) == []


def test_an_unconfirmed_delivery_waits_until_hermes_confirms_it():
    seen = {}
    assert jobs.changes(seen, [job(last_delivery_unverified=True)]) == []
    assert jobs.changes(seen, [job()]) == [("sent", "budget keyboards", "j1")]


def test_failures_and_failed_deliveries_are_announced_as_failed():
    assert jobs.changes({}, [job(last_status="error")]) == [("failed", "budget keyboards", "j1")]
    assert jobs.changes({}, [job(last_delivery_error="telegram 502")]) == [("failed", "budget keyboards", "j1")]


def test_a_running_or_never_run_job_and_reminders_are_ignored():
    assert jobs.changes({}, [job(last_status=None), job(last_run_at=None)]) == []
    assert jobs.changes({}, [job(name="Stretch reminder")]) == []


def test_a_second_run_of_the_same_job_is_new():
    seen = {}
    jobs.changes(seen, [job()])
    assert jobs.changes(seen, [job(last_run_at="2026-11-13T09:00:00")]) == [("sent", "budget keyboards", "j1")]


def test_watch_skips_old_runs_survives_a_bad_file_and_announces_new_ones(tmp_path):
    path = tmp_path / "jobs.json"
    path.write_text(json.dumps({"jobs": [job()]}))  # finished before moggr started: old news
    heard = []

    async def run():
        task = asyncio.create_task(jobs.watch(path, lambda *a: heard.append(a), every=0.01))
        await asyncio.sleep(0.05)
        path.write_text('{"jobs": [')  # Hermes mid-write
        await asyncio.sleep(0.05)
        path.unlink()  # gone
        await asyncio.sleep(0.05)
        path.write_text(json.dumps({"jobs": [job(), job(id="j2", name="research: monitors", last_run_at="t2")]}))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(run())
    assert heard == [("sent", "monitors", "j2")]


def test_task_jobs_are_announced_and_other_jobs_are_not():
    assert jobs.changes({}, [job(id="t1", name="task: GitHub account")]) == [("sent", "GitHub account", "t1")]
    assert jobs.changes({}, [job(name="taskforce sync"), job(name="morning briefing")]) == []


def test_the_server_turns_research_runs_into_deck_notices(tmp_path, monkeypatch):
    import httpx
    from fastapi.testclient import TestClient
    from moggr.app import create_app
    from tests.conftest import env

    watched = []

    out = tmp_path / "hermes" / "cron" / "output"
    for job_id, response in (("j1", "Found 3 keyboards under ₹5,000. The Keychron K2 is the pick.\n\nDetails..."),
                             ("j3", "Needs you: approve the Google sign-in. Reply on Telegram to continue.")):
        (out / job_id).mkdir(parents=True)
        (out / job_id / "2026-11-17_08-00.md").write_text(f"# Cron Job: task: x\n\n## Prompt\n\nhi\n\n## Response\n\n{response}\n")

    async def fake_watch(path, announce, every=30):
        watched.append(path)
        announce("sent", "budget keyboards", "j1")
        announce("failed", "monitors", "j2")
        announce("sent", "GitHub account", "j3")
        announce("sent", "no report", "j9")

    monkeypatch.setattr(jobs, "watch", fake_watch)
    app = create_app({**env(tmp_path), "MOGGR_HERMES_HOME": str(tmp_path / "hermes")},
                     httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
    with TestClient(app):
        pass
    assert watched == [tmp_path / "hermes" / "cron" / "jobs.json"]
    notes = [(n["title"], n["body"], n["present_only"]) for n in app.state.hub.notices]
    assert notes == [("budget keyboards", "Found 3 keyboards under ₹5,000.", True),
                     ("monitors failed", "Details are on Telegram.", True),
                     ("GitHub account needs you", "Approve the Google sign-in.", True),
                     ("no report", "It's on Telegram.", True)]


def test_no_hermes_home_means_no_watcher(tmp_path, monkeypatch, make_client):
    monkeypatch.setattr(jobs, "watch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started")))
    make_client()  # builds and starts the app without MOGGR_HERMES_HOME


def test_the_task_ack_is_spoken_in_two_warmed_pieces():
    from moggr.app import ACKS
    from moggr.voice import Sentences
    split = Sentences()
    pieces = split.feed("On it. I'll get back to you when I have something. ") + split.flush()
    assert pieces == ["On it.", "I'll get back to you when I have something."] and all(p in ACKS for p in pieces)
