import asyncio
import json
import os
import time
import uuid

import pytest

from datetime import datetime

from moggr.code import CONTINUE, NEVER_STARTED, REKICK, TOO_LONG, Code, last_step, slugify
from moggr.pages import PageError


class FakePages:
    def __init__(self, fail=None, live=True):
        self.deploys, self.fail, self.live = [], fail, live

    async def is_live(self, url):
        return self.live

    async def deploy_site(self, folder, project):
        self.deploys.append((str(folder), project))
        if self.fail:
            raise PageError(self.fail)
        return f"https://{project}.pages.dev/"


@pytest.fixture
def make(tmp_path):
    def build(pages=None):
        spool = tmp_path / "spool"
        spool.mkdir(exist_ok=True)
        told, notices = [], []

        async def tell(text):
            told.append(text)
        c = Code(spool, tmp_path / "code.json", pages or FakePages(), tell, lambda t, b: notices.append((t, b)),
                 sites=tmp_path / "sites")
        return c, told, notices
    return build


def pub(c, slug):
    """A project's publish folder, as coder would leave it."""
    d = c.sites / slug / "publish"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def job_dir(c, slug):
    return c.spool / c.projects[slug]["job"]


def finish(c, slug, **result):
    (job_dir(c, slug) / "result.json").write_text(json.dumps(result))
    asyncio.run(c.check())


def test_slugs():
    assert slugify("Devesh's Portfolio!") == "deveshs-portfolio"
    assert slugify("  Hello   Site ") == "hello"
    assert slugify("e2e zoro") == slugify("e2e zoro site") == slugify("the e2e zoro website") == "e2e-zoro"
    assert slugify("my app") == "app" and slugify("site") == "site"  # never empty
    assert slugify("!!!") == "" and len(slugify("x" * 80)) == 40


def test_a_new_project_queues_one_job_with_a_fresh_session(make):
    c, _, _ = make()
    assert c.queue("Hello Site", "make a hello page", now=1000.0) == "queued Hello Site (project hello)"
    p = c.projects["hello"]
    assert p["state"] == "queued" and str(uuid.UUID(p["session"])) == p["session"]
    d = job_dir(c, "hello")
    assert d.name == "1000000-hello" and oct(d.stat().st_mode & 0o7777) == "0o2770"
    assert json.loads((d / "job.json").read_text()) == {"slug": "hello", "session": p["session"],
                                                         "instruction": "make a hello page"}
    assert (c.spool / "kick").exists()


def test_bad_input_and_a_busy_project_queue_nothing(make):
    c, _, _ = make()
    assert c.queue("!!!", "x").startswith("error") and c.queue("site", "  ").startswith("error")
    c.queue("site", "build it")
    assert "still working" in c.queue("site", "and another thing")
    assert len([d for d in c.spool.iterdir() if d.is_dir()]) == 1


def test_done_site_is_deployed_and_the_link_sent_once(make):
    c, told, notices = make()
    c.queue("Hello Site", "make a hello page")
    (job_dir(c, "hello") / "started").write_text("1")
    asyncio.run(c.check())
    assert c.projects["hello"]["state"] == "running"
    finish(c, "hello", status="done", summary="A hello page.", choices=["Dark theme"],
           publish_dir=pub(c, "hello"))
    assert c.pages.deploys == [(str((c.sites / "hello" / "publish").resolve()), "zoro-hello")]
    assert c.projects["hello"]["state"] == "live"
    assert told == ["Hello Site is live — https://zoro-hello.pages.dev/\n\nA hello page.\n\nChoices I made:\n- Dark theme"]
    assert notices == [("Hello Site is live", "The link is on Telegram.")]
    asyncio.run(c.check())
    assert len(told) == 1  # handled once


def test_a_failed_deploy_reports_failure_not_a_link(make):
    c, told, _ = make(FakePages(fail="the site didn't come up in time"))
    c.queue("site", "build it")
    finish(c, "site", status="done", summary="Built.", publish_dir=pub(c, "site"))
    assert c.projects["site"]["state"] == "failed"
    assert told == ["site failed: the site didn't come up in time"]


def test_done_without_a_site_and_failures(make):
    c, told, _ = make()
    c.queue("script", "write a script")
    finish(c, "script", status="done", summary="Wrote backup.sh.")
    assert c.projects["script"]["state"] == "done" and c.pages.deploys == [] and told == ["script is done.\n\nWrote backup.sh."]
    c.queue("other", "x")
    finish(c, "other", status="failed", summary="Claude usage limit reached: resets 7pm")
    assert told[-1] == "other failed: Claude usage limit reached: resets 7pm"


def test_a_question_waits_for_devesh_and_the_answer_resumes_the_same_session(make):
    c, told, notices = make()
    c.queue("site", "build it")
    session = c.projects["site"]["session"]
    finish(c, "site", status="needs_decision", summary="Started.", question="Which colour?")
    assert c.projects["site"]["state"] == "needs_you" and told == ["site needs a decision: Which colour?"]
    assert notices[-1] == ("site needs you", "Which colour?")
    assert "waiting for you — asked: Which colour?" in c.status("site")
    assert c.queue("site", "Blue.").startswith("queued")
    d = job_dir(c, "site")
    assert json.loads((d / "job.json").read_text())["session"] == session


def test_stuck_jobs_fail_and_unstarted_ones_are_kicked_again(make):
    c, told, _ = make()
    c.queue("a", "x", now=1000.0)
    (c.spool / "kick").unlink()
    asyncio.run(c.check(now=1000.0 + REKICK + 1))
    assert (c.spool / "kick").exists() and c.projects["a"]["state"] == "queued"
    asyncio.run(c.check(now=1000.0 + NEVER_STARTED + 1))
    assert c.projects["a"]["state"] == "failed" and told == ["a failed: Claude Code never picked it up"]
    c.queue("b", "x")
    started = job_dir(c, "b") / "started"
    started.write_text("1")
    os.utime(started, (time.time() - TOO_LONG - 5,) * 2)
    asyncio.run(c.check())
    assert c.projects["b"]["state"] == "failed" and told[-1] == "b failed: the run stopped without a result"


def test_projects_survive_a_restart_and_status_lists_them(make, tmp_path):
    c, _, _ = make()
    c.queue("Hello Site", "x", now=1.0)
    finish(c, "hello", status="done", summary="ok", publish_dir=pub(c, "hello"))
    c.queue("script", "x", now=2.0)
    again, _, _ = make()
    assert again.status() == "script: waiting to start\nHello Site: live — https://zoro-hello.pages.dev/"
    assert again.status("nope") == "no project called nope"
    (tmp_path / "code.json").write_text("{broken")
    assert make()[0].status() == "no code projects yet"


def test_mcp_tools_reach_the_queue(make):
    from moggr.mcp_tools import build
    c, _, _ = make()
    mcp = build(None, None, None, code=c)
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    assert {"code_task", "code_status"} <= tools.keys()
    asyncio.run(mcp.call_tool("code_task", {"project": "hello", "instruction": "a page"}))
    assert c.projects["hello"]["state"] == "queued"


def test_the_spoken_ack_stays_one_piece_and_is_warmed():
    from moggr.app import ACKS
    from moggr.voice import Sentences
    ack = "On it, I'll tell you when it's live."
    split = Sentences()
    assert split.feed(ack + " ") + split.flush() == [ack] and ack in ACKS



def ist(day: int, hhmm: str) -> float:
    return datetime.fromisoformat(f"2026-11-{day:02d}T{hhmm}:00+05:30").timestamp()


def test_a_usage_limit_pauses_tells_once_and_resumes_the_same_session(make):
    c, told, _ = make()
    c.queue("site", "build it", now=ist(17, "18:00"))
    session = c.projects["site"]["session"]
    (job_dir(c, "site") / "result.json").write_text(json.dumps(
        {"status": "failed", "summary": "Claude usage limit reached", "retry_at": ist(17, "19:00")}))
    asyncio.run(c.check(now=ist(17, "18:30")))
    assert c.projects["site"]["state"] == "paused" and told == ["site paused at your Claude usage limit; I'll pick it up at 7:00 PM."]
    assert "paused at the Claude usage limit — resumes at 7:00 PM" in c.status()
    first = c.projects["site"]["job"]
    asyncio.run(c.check(now=ist(17, "18:59")))
    assert c.projects["site"]["job"] == first  # not yet
    asyncio.run(c.check(now=ist(17, "19:00")))
    d = job_dir(c, "site")
    assert d.name != first and json.loads((d / "job.json").read_text()) == {
        "slug": "site", "session": session, "instruction": CONTINUE}


def test_the_third_limit_stop_in_a_row_fails_and_other_failures_never_retry(make):
    c, told, _ = make()
    c.queue("site", "build it", now=ist(17, "10:00"))
    for i in range(3):
        (job_dir(c, "site") / "result.json").write_text(json.dumps(
            {"status": "failed", "summary": "Claude usage limit reached", "retry_at": ist(17, f"1{i + 1}:00")}))
        asyncio.run(c.check(now=ist(17, f"1{i}:30")))
        if c.projects["site"]["state"] == "paused":
            asyncio.run(c.check(now=ist(17, f"1{i + 1}:00")))
    assert c.projects["site"]["state"] == "failed"
    assert len([t for t in told if "paused" in t]) == 1 and told[-1].startswith("site failed: Claude usage limit")
    c.queue("other", "x", now=ist(17, "12:00"))
    finish(c, "other", status="failed", summary="API Error: 500")
    asyncio.run(c.check(now=ist(18, "12:00")))
    assert c.projects["other"]["state"] == "failed"


def test_a_fresh_ask_after_a_limit_failure_gets_fresh_retries(make):
    c, _, _ = make()
    c.queue("site", "x", now=1.0)
    c.projects["site"]["limit_tries"] = 2
    c.projects["site"]["state"] = "failed"
    c.queue("site", "try again", now=2.0)
    assert c.projects["site"]["limit_tries"] == 0


def test_one_reminder_for_an_unanswered_question_never_at_night(make):
    c, told, notices = make()
    c.queue("site", "x", now=ist(17, "09:30"))
    (job_dir(c, "site") / "result.json").write_text(json.dumps(
        {"status": "needs_decision", "summary": "", "question": "Which domain?"}))
    asyncio.run(c.check(now=ist(17, "10:00")))
    asyncio.run(c.check(now=ist(17, "11:59")))
    assert len(told) == 1
    asyncio.run(c.check(now=ist(17, "12:01")))
    assert told[-1] == "Still waiting on you for site: Which domain?" and notices[-1] == ("site still needs you", "Which domain?")
    asyncio.run(c.check(now=ist(17, "18:00")))
    assert len(told) == 2  # only one reminder
    c.queue("night", "x", now=ist(18, "01:00"))
    (job_dir(c, "night") / "result.json").write_text(json.dumps({"status": "needs_decision", "question": "Colour?"}))
    asyncio.run(c.check(now=ist(18, "01:30")))
    asyncio.run(c.check(now=ist(18, "03:30")))
    assert not any("night" in t and "Still" in t for t in told)
    asyncio.run(c.check(now=ist(18, "09:00")))
    assert told[-1] == "Still waiting on you for night: Colour?"
    c.queue("night", "Blue", now=ist(18, "09:05"))
    assert c.projects["night"]["reminded"] is False and c.projects["night"]["asked_at"] == 0


def test_a_site_claude_deployed_to_vercel_is_checked_before_it_is_announced(make):
    c, told, _ = make()
    c.queue("app", "x")
    finish(c, "app", status="done", summary="A todo app.", url="https://todo-zoro.vercel.app")
    assert c.projects["app"]["state"] == "live" and told[-1].startswith("app is live — https://todo-zoro.vercel.app")
    c2, told2, _ = make(FakePages(live=False))
    c2.queue("dead", "x")
    finish(c2, "dead", status="done", summary="x", url="https://dead.vercel.app")
    assert c2.projects["dead"]["state"] == "failed" and told2[-1] == "dead failed: the site didn't come up"


def test_status_shows_what_a_running_job_is_doing(make):
    c, _, _ = make()
    c.queue("Hello", "x")
    d = job_dir(c, "hello")
    (d / "started").write_text("1")
    os.utime(d / "started", (time.time() - 4 * 60 - 5,) * 2)
    edit = {"type": "assistant", "message": {"content": [
        {"type": "text", "text": "Now the page."},
        {"type": "tool_use", "name": "Edit", "input": {"file_path": "/home/coder/sites/hello/index.html"}}]}}
    (d / "log.jsonl").write_text(json.dumps({"type": "system"}) + "\n" + json.dumps(edit) + "\n{partial")
    asyncio.run(c.check())
    assert c.status() == "Hello: running (4 min) — editing index.html"
    bash = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                                                          "input": {"command": "npm   install"}}]}}
    with open(d / "log.jsonl", "a") as f:
        f.write("\n" + json.dumps(bash) + "\n")
    assert last_step(d / "log.jsonl") == "running npm install"
    assert last_step(d / "missing.jsonl") == ""


def test_a_paused_project_survives_a_restart(make):
    c, _, _ = make()
    c.queue("site", "x", now=ist(17, "18:00"))
    finish(c, "site", status="failed", summary="limit", retry_at=ist(17, "19:00"))
    again, _, _ = make()
    asyncio.run(again.check(now=ist(17, "19:01")))
    assert again.projects["site"]["state"] == "queued"


def test_a_login_returns_the_device_code_and_is_announced_once(make):
    c, told, _ = make()

    async def go():
        task = asyncio.create_task(c.login("github", wait=5))
        await asyncio.sleep(0.05)
        d = c.spool / c.logins["github"]["job"]
        assert json.loads((d / "job.json").read_text()) == {"kind": "login", "service": "github"}
        (d / "login.json").write_text(json.dumps({"url": "https://github.com/login/device", "code": "AB12-CD34"}))
        return await task, d
    reply, d = asyncio.run(go())
    assert "https://github.com/login/device" in reply and "AB12-CD34" in reply
    again = asyncio.run(c.login("github", wait=0))
    assert again == reply and len([x for x in c.spool.iterdir() if x.is_dir()]) == 1  # the same code, no new job
    (d / "result.json").write_text(json.dumps({"status": "done", "account": "zoro-bot"}))
    asyncio.run(c.check())
    asyncio.run(c.check())
    assert told == ["GitHub is connected for Claude Code (account zoro-bot)."] and c.logins == {}


def test_bad_or_stuck_logins(make):
    c, told, _ = make()
    assert asyncio.run(c.login("gitlab")).startswith("error")
    assert asyncio.run(c.login("vercel", wait=0)) == "error: couldn't start the Vercel login"
    d = c.spool / c.logins["vercel"]["job"]
    (d / "result.json").write_text(json.dumps({"status": "failed", "summary": "no login code appeared: not a tty"}))
    asyncio.run(c.check())
    assert told == ["The Vercel login for Claude Code failed: no login code appeared: not a tty"]


def test_a_result_cant_make_moggr_deploy_outside_its_project(make, tmp_path):
    """coder writes result.json; moggr can read Hermes' secrets, so it must deploy only inside that project."""
    c, told, _ = make()
    secrets = tmp_path / "hermes-home"
    secrets.mkdir()
    (c.sites / "other" / "publish").mkdir(parents=True)
    link = c.sites / "site" / "publish"
    link.parent.mkdir(parents=True)
    link.symlink_to(secrets)
    for folder in (str(secrets), str(c.sites / "other" / "publish"), str(c.sites / "site" / ".." / "other" / "publish"),
                   str(link)):
        c.queue("site", "x")
        finish(c, "site", status="done", summary="x", publish_dir=folder)
        assert c.projects["site"]["state"] == "failed", folder
    assert c.pages.deploys == [] and told[-1] == "site failed: the folder to deploy isn't inside the project"
    c.queue("site", "x")
    finish(c, "site", status="done", summary="x", url="http://127.0.0.1:8642/")
    assert c.projects["site"]["state"] == "done"  # not an https URL: never fetched, never announced as live


def test_a_tampered_login_page_is_not_handed_to_zoro(make):
    c, _, _ = make()

    async def go():
        task = asyncio.create_task(c.login("github", wait=5))
        await asyncio.sleep(0.05)
        d = c.spool / c.logins["github"]["job"]
        (d / "login.json").write_text(json.dumps({"url": "https://github.com.evil.example/login/device", "code": "AB12-CD34"}))
        return await task
    assert "unexpected page" in asyncio.run(go())
