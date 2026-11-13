import asyncio
import json

from moggr import jobs


def job(**kw):
    return {"id": "j1", "name": "research: budget keyboards", "last_run_at": "2026-11-13T08:16:00", "last_status": "ok",
            "last_delivery_error": None, "last_delivery_unverified": None, **kw}


def test_a_delivered_report_is_announced_once():
    seen = {}
    assert jobs.changes(seen, [job()]) == [("sent", "budget keyboards")]
    assert jobs.changes(seen, [job()]) == []


def test_an_unconfirmed_delivery_waits_until_hermes_confirms_it():
    seen = {}
    assert jobs.changes(seen, [job(last_delivery_unverified=True)]) == []
    assert jobs.changes(seen, [job()]) == [("sent", "budget keyboards")]


def test_failures_and_failed_deliveries_are_announced_as_failed():
    assert jobs.changes({}, [job(last_status="error")]) == [("failed", "budget keyboards")]
    assert jobs.changes({}, [job(last_delivery_error="telegram 502")]) == [("failed", "budget keyboards")]


def test_a_running_or_never_run_job_and_reminders_are_ignored():
    assert jobs.changes({}, [job(last_status=None), job(last_run_at=None)]) == []
    assert jobs.changes({}, [job(name="Stretch reminder")]) == []


def test_a_second_run_of_the_same_job_is_new():
    seen = {}
    jobs.changes(seen, [job()])
    assert jobs.changes(seen, [job(last_run_at="2026-11-13T09:00:00")]) == [("sent", "budget keyboards")]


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
    assert heard == [("sent", "monitors")]


def test_the_server_turns_research_runs_into_deck_notices(tmp_path, monkeypatch):
    import httpx
    from fastapi.testclient import TestClient
    from moggr.app import create_app
    from tests.conftest import env

    watched = []

    async def fake_watch(path, announce, every=30):
        watched.append(path)
        announce("sent", "budget keyboards")
        announce("failed", "monitors")

    monkeypatch.setattr(jobs, "watch", fake_watch)
    app = create_app({**env(tmp_path), "MOGGR_HERMES_HOME": str(tmp_path / "hermes")},
                     httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
    with TestClient(app):
        pass
    assert watched == [tmp_path / "hermes" / "cron" / "jobs.json"]
    notes = [(n["title"], n["body"], n["speak"]) for n in app.state.hub.notices]
    assert notes == [("Research ready", "budget keyboards is on Telegram.", True),
                     ("Research failed", "monitors. Details are on Telegram.", True)]


def test_no_hermes_home_means_no_watcher(tmp_path, monkeypatch, make_client):
    monkeypatch.setattr(jobs, "watch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started")))
    make_client()  # builds and starts the app without MOGGR_HERMES_HOME
