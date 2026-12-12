"""Tests for run.py. Run: python3 -m unittest discover -s deploy/coder"""
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("MOGGR_TZ", "Asia/Kolkata")  # the tests' times are India time
import run  # noqa: E402

S = str(uuid.uuid4())


def job(**kw):
    return {"slug": "hello-site", "session": S, "instruction": "make a hello page", **kw}


def claude_out(got: dict, **kw) -> str:
    """Claude's stream-json: a few events, then the result."""
    return "\n".join([json.dumps({"type": "system", "subtype": "init"}),
                      json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}),
                      json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": got, **kw})])


def result_line(**kw) -> str:
    return json.dumps({"type": "result", **kw})


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.spool, self.sites, self.home = self.tmp / "spool", self.tmp / "sites", self.tmp / "home"
        for d in (self.spool, self.sites, self.home):
            d.mkdir()

    def queue(self, name: str, j: dict) -> Path:
        d = self.spool / name
        d.mkdir()
        (d / "job.json").write_text(json.dumps(j))
        return d

    def test_model_effort_and_no_questions_are_pinned_whatever_the_job_says(self):
        cmd = run.argv("claude", job(model="claude-haiku-5-5", effort="low"), False)
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "medium")
        self.assertEqual(cmd[cmd.index("--disallowedTools") + 1], "AskUserQuestion,EnterPlanMode,ExitPlanMode")
        self.assertTrue(cmd[cmd.index("--disallowedTools") + 2].startswith("--"))  # a variadic flag: never last
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")
        self.assertNotIn("claude-haiku-5-5", cmd)

    def test_first_run_names_the_session_and_later_runs_resume_it(self):
        self.assertEqual(run.argv("claude", job(), False)[-2:], ["--session-id", S])
        self.assertEqual(run.argv("claude", job(), True)[-2:], ["--resume", S])
        self.assertFalse(run.has_session(S, self.home))
        (self.home / ".claude" / "projects" / "-home-coder-sites-hello-site").mkdir(parents=True)
        (self.home / ".claude" / "projects" / "-home-coder-sites-hello-site" / f"{S}.jsonl").write_text("{}")
        self.assertTrue(run.has_session(S, self.home))

    def test_bad_slugs_and_sessions_are_refused_and_make_no_folder(self):
        for bad in (job(slug="../etc"), job(slug="A B"), job(slug="a" * 41), job(session="not-a-uuid"),
                    job(instruction="  "), {}):
            self.assertFalse(run.valid(bad), bad)
        d = self.queue("1-bad", job(slug="../etc"))
        calls = []
        r = run.run_one(d, self.sites, self.home, "claude", run=lambda *a: calls.append(a))
        self.assertEqual((r["status"], calls, list(self.sites.iterdir())), ("failed", [], []))
        self.assertTrue((d / "result.json").exists())

    def test_done_with_a_publish_folder_inside_the_project(self):
        project = self.sites / "hello-site"
        (project / "publish").mkdir(parents=True)
        r = run.parse(0, claude_out({"status": "done", "summary": "Made it.", "choices": ["Dark theme"],
                                     "publish_dir": "publish"}), project)
        self.assertEqual(r, {"status": "done", "summary": "Made it.", "choices": ["Dark theme"], "question": "",
                             "publish_dir": str((project / "publish").resolve()), "url": ""})

    def test_a_publish_folder_outside_the_project_fails(self):
        project = self.sites / "hello-site"
        project.mkdir()
        r = run.parse(0, claude_out({"status": "done", "summary": "x", "publish_dir": "../../home"}), project)
        self.assertEqual(r["status"], "failed")
        r = run.parse(0, claude_out({"status": "done", "summary": "x", "publish_dir": "missing"}), project)
        self.assertEqual(r["status"], "failed")

    def test_failures_carry_a_reason(self):
        p = self.sites
        limit = run.parse(1, result_line(is_error=True, result="5-hour limit reached ∙ resets 7pm"), p)
        self.assertEqual(limit["summary"], "Claude usage limit reached: 5-hour limit reached ∙ resets 7pm")
        self.assertIn("retry_at", limit)
        self.assertEqual(run.parse(1, "Error: boom", p)["summary"], "Claude Code exited 1 without a result")
        self.assertEqual(run.parse(0, result_line(result="just text"), p)["status"], "failed")
        self.assertEqual(run.parse(0, '{"type": "system"}', p)["summary"], "Claude Code finished without a result")
        other = run.parse(1, result_line(is_error=True, result="API Error: 500"), p)
        self.assertEqual(other["summary"], "API Error: 500")
        self.assertNotIn("retry_at", other)
        self.assertEqual(run.parse(0, claude_out({"status": "maybe"}), p)["status"], "failed")

    def test_needs_decision_passes_the_question_through(self):
        r = run.parse(0, claude_out({"status": "needs_decision", "summary": "Started.", "question": "Which domain?"}),
                      self.sites)
        self.assertEqual((r["status"], r["question"]), ("needs_decision", "Which domain?"))

    def test_structured_result_in_the_text_is_accepted(self):
        r = run.parse(0, result_line(result=json.dumps({"status": "done", "summary": "ok"})), self.sites)
        self.assertEqual(r["status"], "done")

    def test_a_timeout_fails_and_the_log_is_kept(self):
        d = self.queue("1-hello-site", job())
        r = run.run_one(d, self.sites, self.home, "claude", run=lambda *a, **k: (-1, "", "timed out"))
        self.assertEqual(r["summary"], "timed out after 45 minutes")
        self.assertTrue((d / "started").exists())
        self.assertEqual(json.loads((d / "result.json").read_text())["session"], S)

    def test_jobs_run_oldest_first_and_finished_ones_are_skipped(self):
        new, old = self.queue("200-b", job()), self.queue("100-a", job())
        self.assertEqual(run.pending(self.spool), [old, new])
        (old / "result.json").write_text("{}")
        self.assertEqual(run.pending(self.spool), [new])

    def test_a_real_run_writes_the_result_in_the_project_folder(self):
        d = self.queue("1-hello-site", job())
        seen = {}

        def fake(cmd, cwd, timeout, log, **kw):
            seen.update(cwd=cwd, cmd=cmd, log=log)
            (cwd / "publish").mkdir()
            return 0, claude_out({"status": "done", "summary": "Hello page.", "publish_dir": "publish"}), ""
        r = run.run_one(d, self.sites, self.home, "claude", run=fake)
        self.assertEqual(seen["cwd"], self.sites / "hello-site")
        self.assertIn("--session-id", seen["cmd"])
        self.assertEqual(seen["log"], d / "log.jsonl")
        self.assertEqual((r["status"], r["publish_dir"]), ("done", str((self.sites / "hello-site" / "publish").resolve())))


    def test_a_url_it_deployed_itself_passes_through_only_if_https(self):
        r = run.parse(0, claude_out({"status": "done", "summary": "x", "url": "https://todo.vercel.app"}), self.sites)
        self.assertEqual((r["status"], r["url"], r["publish_dir"]), ("done", "https://todo.vercel.app", ""))
        r = run.parse(0, claude_out({"status": "done", "summary": "x", "url": "javascript:alert(1)"}), self.sites)
        self.assertEqual((r["status"], r["url"]), ("done", ""))


class Limits(unittest.TestCase):
    def at(self, hhmm: str) -> float:
        from datetime import datetime
        return datetime.fromisoformat(f"2026-11-17T{hhmm}:00+05:30").timestamp()

    def test_reset_times(self):
        self.assertEqual(run.reset_at("Claude AI usage limit reached|1795000000", 0), 1795000000)
        self.assertEqual(run.reset_at("5-hour limit reached ∙ resets 7pm", self.at("18:00")), self.at("19:00"))
        self.assertEqual(run.reset_at("limit reached, resets 7pm", self.at("20:00")), self.at("19:00") + 86400)
        self.assertEqual(run.reset_at("resets at 9:30 am", self.at("08:00")), self.at("09:30"))
        self.assertEqual(run.reset_at("usage limit reached", 1000.0), 4600.0)


class Scheduling(unittest.TestCase):
    def jobs(self, *slugs):
        return [(Path(f"/s/{i}-{s}"), job(slug=s)) for i, s in enumerate(slugs)]

    def test_three_projects_at_once_oldest_first(self):
        waiting = self.jobs("a", "b", "c", "d", "e")
        self.assertEqual([d.name for d in run.schedule(waiting, set(), 0)], ["0-a", "1-b", "2-c"])
        self.assertEqual([d.name for d in run.schedule(waiting[3:], {"a", "b"}, 2)], ["3-d"])
        self.assertEqual(run.schedule(waiting[3:], {"a", "b", "c"}, 3), [])

    def test_one_run_per_project_even_with_free_slots(self):
        self.assertEqual([d.name for d in run.schedule(self.jobs("a", "a", "b"), set(), 0)], ["0-a", "2-b"])
        self.assertEqual(run.schedule(self.jobs("a"), {"a"}, 1), [])

    def test_logins_and_malformed_jobs_never_wait_for_a_slot(self):
        waiting = [(Path("/s/9-login"), {"kind": "login", "service": "github"}), (Path("/s/8-bad"), {"slug": "../x"})]
        self.assertEqual(len(run.schedule(waiting, {"a", "b", "c"}, 3)), 2)


class Logins(unittest.TestCase):
    GH = ("! First copy your one-time code: AB12-CD34\n"
          "Open this URL to continue in your web browser: https://github.com/login/device\n")

    def test_device_prompts_are_read_from_cli_output(self):
        self.assertEqual(run.device_prompt("github", self.GH),
                         {"url": "https://github.com/login/device", "code": "AB12-CD34"})
        self.assertIsNone(run.device_prompt("github", "! First copy your one-time code: AB12-CD34\n"))
        vercel = "> Visit https://vercel.com/oauth/device?user_code=WXYZ-1234 to log in.\n"
        self.assertEqual(run.device_prompt("vercel", vercel),
                         {"url": "https://vercel.com/oauth/device?user_code=WXYZ-1234", "code": "WXYZ-1234"})
        self.assertFalse(run.valid({"kind": "login", "service": "gitlab"}))

    def test_a_login_writes_the_code_while_it_waits_then_the_account(self):
        tmp = Path(tempfile.mkdtemp())
        d = tmp / "1-login"
        d.mkdir()
        (d / "job.json").write_text(json.dumps({"kind": "login", "service": "github"}))
        seen = []

        def fake(cmd, cwd, timeout, log, stdin="", on_line=None, env=None):
            seen.append((cmd[:3], env.get("GH_BROWSER")))
            if cmd[:3] == ["gh", "auth", "login"]:
                on_line(self.GH)
                seen.append(json.loads((d / "login.json").read_text()))  # written before the CLI returns
                return 0, self.GH + "✓ Logged in as zoro-bot", ""
            return 0, "zoro-bot\n" if cmd[:2] == ["gh", "api"] else "", ""
        r = run.run_one(d, tmp, tmp, "claude", run=fake)
        self.assertEqual(seen[1], {"url": "https://github.com/login/device", "code": "AB12-CD34"})
        self.assertIn((["gh", "auth", "setup-git"], "true"), seen)
        self.assertEqual((r["status"], r["account"]), ("done", "zoro-bot"))

    def test_a_login_with_no_code_or_no_approval_fails(self):
        tmp = Path(tempfile.mkdtemp())
        d = tmp / "1-login"
        d.mkdir()
        (d / "job.json").write_text(json.dumps({"kind": "login", "service": "vercel"}))
        r = run.run_one(d, tmp, tmp, "claude", run=lambda *a, **k: (1, "Error: not a tty", ""))
        self.assertTrue(r["summary"].startswith("no login code appeared"))
        (d / "result.json").unlink()
        r = run.run_one(d, tmp, tmp, "claude", run=lambda *a, **k: (-1, "", "timed out"))
        self.assertEqual(r["summary"], "the login wasn't approved within 15 minutes")


class Stream(unittest.TestCase):
    def test_output_lands_in_the_log_as_it_comes_and_a_timeout_kills_it(self):
        tmp = Path(tempfile.mkdtemp())
        lines = []
        code, out, err = run.stream([sys.executable, "-c", "print('one'); print('two')"], tmp, 10, tmp / "log",
                                    on_line=lines.append)
        self.assertEqual((code, out, err), (0, "one\ntwo\n", ""))
        self.assertEqual((tmp / "log").read_text(), "one\ntwo\n")
        self.assertEqual(lines, ["one\n", "one\ntwo\n"])
        code, _, err = run.stream([sys.executable, "-c", "import time; time.sleep(30)"], tmp, 0.5, tmp / "log2")
        self.assertEqual(err, "timed out")


if __name__ == "__main__":
    unittest.main()
