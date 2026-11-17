#!/usr/bin/env python3
"""Zoro's code jobs: runs as user `coder` (zoro-code.service). Up to three projects at once, one run per job.

moggr-server (user hermes) queues a job as <spool>/<id>/job.json and touches <spool>/kick; the path unit starts this.
A project run writes <id>/started, a live <id>/log.jsonl (Claude's stream), then <id>/result.json; moggr's watcher
takes it from there (deploy, Telegram). A login job ({"kind": "login", "service": "github"|"vercel"}) runs the CLI's
device login and writes <id>/login.json ({url, code}) as soon as the code shows, for Zoro to enter in its browser.
Model, effort and the no-questions rule are fixed here, whatever a job says. Stdlib only.
"""
import collections
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MODEL, EFFORT = "claude-opus-5-5", "medium"
NO_QUESTIONS = "AskUserQuestion,EnterPlanMode,ExitPlanMode"  # headless: nobody is there to answer
CAP = 3                # projects running at once; they share one subscription limit
TIMEOUT = 45 * 60
LOGIN_TIMEOUT = 15 * 60
TZ = ZoneInfo("Asia/Kolkata")  # ponytail: Claude's "resets 7pm" is read as India time; follow the deck's place later
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
SCHEMA = {
    "type": "object", "required": ["status", "summary"], "additionalProperties": False,
    "properties": {
        "status": {"enum": ["done", "needs_decision", "failed"]},
        "summary": {"type": "string", "description": "two or three sentences: what you made or changed"},
        "choices": {"type": "array", "items": {"type": "string"}, "description": "choices you made on your own"},
        "question": {"type": "string", "description": "needs_decision only: the one question for Devesh"},
        "publish_dir": {"type": "string", "description": "static site folder for Zoro to deploy, relative; '' if none"},
        "url": {"type": "string", "description": "the live URL if you deployed it yourself (Vercel); '' otherwise"},
    },
}
PREAMBLE = """You are working for Devesh, through Zoro, his assistant. He is not watching and cannot answer questions \
mid-run: follow your standing rules in ~/.claude/CLAUDE.md. Your final answer is the JSON result.

The task:
"""
LOGINS = {  # service: (command, the device page, what the one-time code looks like)
    "github": (["gh", "auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"],
               re.compile(r"https://github\.com/login/device\S*"), re.compile(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b")),
    "vercel": (["vercel", "login"],
               re.compile(r"https://vercel\.com/\S*device\S*"), re.compile(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b")),
}


def valid(job: dict) -> bool:
    try:
        if job.get("kind") == "login":
            return job.get("service") in LOGINS
        return bool(SLUG.fullmatch(job.get("slug", ""))) and str(uuid.UUID(job["session"])) == job["session"] \
            and isinstance(job.get("instruction"), str) and bool(job["instruction"].strip())
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def has_session(session: str, home: Path) -> bool:
    """Claude Code keeps each session as ~/.claude/projects/<folder>/<id>.jsonl; a failed first run may have none."""
    return any((home / ".claude" / "projects").glob(f"*/{session}.jsonl"))


def argv(claude: str, job: dict, resume: bool) -> list[str]:
    return [claude, "-p", PREAMBLE + job["instruction"], "--model", MODEL, "--effort", EFFORT,
            "--disallowedTools", NO_QUESTIONS, "--permission-mode", "bypassPermissions",
            "--output-format", "stream-json", "--verbose", "--json-schema", json.dumps(SCHEMA),
            "--resume" if resume else "--session-id", job["session"]]


def failed(reason: str) -> dict:
    return {"status": "failed", "summary": reason[:300], "choices": [], "question": "", "publish_dir": "", "url": ""}


def reset_at(text: str, now: float) -> float:
    """When a usage limit lifts, from Claude's message: an epoch, a clock time ("resets 7pm"), or else in an hour."""
    if m := re.search(r"\b(1[6-9]\d{8})\b", text):
        return float(m[1])
    if m := re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", text, re.I):
        hour = int(m[1]) % 12 + (12 if m[3].lower() == "pm" else 0)
        local = datetime.fromtimestamp(now, TZ)
        at = local.replace(hour=hour, minute=int(m[2] or 0), second=0, microsecond=0)
        return (at if at > local else at + timedelta(days=1)).timestamp()
    return now + 3600


def last_result(out: str) -> dict | None:
    """The final `result` event of Claude's stream-json output."""
    for line in reversed(out.splitlines()):
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "result":
            return ev
    return None


def parse(code: int, out: str, project: Path, now: float | None = None) -> dict:
    """Claude's output (exit code, stream) as a job result; anything unexpected is a failure with a reason."""
    res = last_result(out)
    if res is None:
        return failed(f"Claude Code exited {code} without a result" if code else "Claude Code finished without a result")
    text = str(res.get("result") or "")
    if code != 0 or res.get("is_error"):
        why = text.strip().splitlines()[0] if text.strip() else str(res.get("subtype") or f"exit {code}")
        if re.search(r"limit", why, re.I):
            return {**failed("Claude usage limit reached: " + why), "retry_at": reset_at(why, now or time.time())}
        return failed(why)
    got = res.get("structured_output")
    if not isinstance(got, dict):
        try:
            got = json.loads(text)
        except ValueError:
            return failed("Claude Code finished without the expected result")
    if not isinstance(got, dict) or got.get("status") not in ("done", "needs_decision", "failed"):
        return failed("Claude Code finished without the expected result")
    url = str(got.get("url") or "")
    result = {"status": got["status"], "summary": str(got.get("summary") or "")[:1000],
              "choices": [str(c)[:200] for c in got.get("choices") or [] if isinstance(c, str)][:10],
              "question": str(got.get("question") or "")[:500], "publish_dir": "",
              "url": url[:300] if url.startswith("https://") else ""}
    if got.get("publish_dir"):
        target = (project / str(got["publish_dir"])).resolve()
        if not target.is_relative_to(project.resolve()) or not target.is_dir():
            return failed(f"the folder to publish ({got['publish_dir']}) isn't inside the project")
        result["publish_dir"] = str(target)
    return result


def device_prompt(service: str, text: str) -> dict | None:
    """The device-login page and one-time code a CLI printed, once both have shown."""
    _, page, code = LOGINS[service]
    p, c = page.search(text), code.search(text)
    if not (p and c):
        return None
    return {"url": p[0].rstrip(".,)"), "code": c[1]}


def pending(spool: Path) -> list[Path]:
    """Queued jobs, oldest first (their folders are named <ms since epoch>-<slug>)."""
    return sorted((d for d in spool.iterdir() if (d / "job.json").exists() and not (d / "result.json").exists()),
                  key=lambda d: d.name)


def read_job(d: Path) -> dict:
    try:
        job = json.loads((d / "job.json").read_text())
        return job if isinstance(job, dict) else {}
    except (OSError, ValueError):
        return {}


def schedule(waiting: list[tuple[Path, dict]], busy: set[str], projects_running: int, cap: int = CAP) -> list[Path]:
    """Which waiting jobs to start now: logins and malformed jobs at once; projects oldest first, one per project,
    up to the cap."""
    start, busy = [], set(busy)
    for d, job in waiting:
        if job.get("kind") == "login" or not valid(job):
            start.append(d)
        elif job["slug"] not in busy and projects_running < cap:
            start.append(d)
            busy.add(job["slug"])
            projects_running += 1
    return start


def stream(cmd: list[str], cwd: Path, timeout: float, log: Path, stdin: str = "", on_line=None,
           env: dict | None = None) -> tuple[int, str, str]:
    """Runs cmd in its own process group, appending its output to `log` as it comes. A timeout also stops what it
    started (dev servers, builds). Returns (exit code, the output's tail, "timed out" or "")."""
    p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, start_new_session=True, env=env)
    hit = threading.Event()

    def kill():
        hit.set()
        os.killpg(p.pid, signal.SIGKILL)
    timer = threading.Timer(timeout, kill)
    timer.start()
    tail: collections.deque[str] = collections.deque(maxlen=400)
    try:
        if stdin:
            p.stdin.write(stdin)
        p.stdin.close()
        with open(log, "a") as f:
            for line in p.stdout:
                f.write(line)
                f.flush()
                tail.append(line)
                if on_line:
                    on_line("".join(tail))
        p.wait()
    finally:
        timer.cancel()
        p.stdout.close()
    return p.returncode, "".join(tail), "timed out" if hit.is_set() else ""


def write(path: Path, data: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data)
    tmp.chmod(0o664)  # moggr (group zoro) reads it
    tmp.replace(path)


def run_project(d: Path, job: dict, sites: Path, home: Path, claude: str, run, timeout: float) -> dict:
    write(d / "started", str(int(time.time())))
    project = sites / job["slug"]
    project.mkdir(parents=True, exist_ok=True)
    code, out, err = run(argv(claude, job, has_session(job["session"], home)), project, timeout, d / "log.jsonl")
    result = failed("timed out after 45 minutes") if err == "timed out" else parse(code, out, project)
    result["session"] = job["session"]
    return result


def run_login(d: Path, job: dict, home: Path, run, timeout: float) -> dict:
    service = job["service"]
    cmd, *_ = LOGINS[service]
    shown = {}

    def on_line(text):
        if not shown and (got := device_prompt(service, text)):
            shown.update(got)
            write(d / "login.json", json.dumps(got))
    # GH_BROWSER/BROWSER "true": the CLIs try to open a browser; there is none here, Zoro opens the page instead
    env = {**os.environ, "GH_BROWSER": "true", "BROWSER": "true"}
    code, out, err = run(cmd, home, timeout, d / "log.txt", stdin="\n", on_line=on_line, env=env)
    if err == "timed out":
        return failed("the login wasn't approved within 15 minutes")
    if code != 0:
        if shown:
            return failed(f"the {service} login wasn't approved")
        last = next((l.strip() for l in reversed(out.splitlines()) if l.strip()), f"exit {code}")
        return failed(f"no login code appeared: {last[:160]}")
    who_cmd = ["gh", "api", "user", "--jq", ".login"] if service == "github" else ["vercel", "whoami"]
    if service == "github":
        run(["gh", "auth", "setup-git"], home, 60, d / "log.txt", env=env)  # git push over https uses gh's login
    _, who, _ = run(who_cmd, home, 60, d / "log.txt", env=env)
    return {"status": "done", "summary": f"{service} connected", "account": who.strip().splitlines()[-1][:80]
            if who.strip() else "", "choices": [], "question": "", "publish_dir": "", "url": ""}


def run_one(d: Path, sites: Path, home: Path, claude: str, run=stream, timeout: float = TIMEOUT) -> dict:
    job = read_job(d)
    if not valid(job):
        result = failed("the job was malformed")
    elif job.get("kind") == "login":
        result = run_login(d, job, home, run, min(timeout, LOGIN_TIMEOUT))
    else:
        result = run_project(d, job, sites, home, claude, run, timeout)
    result["finished_at"] = int(time.time())
    write(d / "result.json", json.dumps(result))
    return result


def main() -> None:
    home = Path.home()
    spool = Path(os.environ.get("ZORO_SPOOL", "/srv/zoro/spool"))
    sites = Path(os.environ.get("ZORO_SITES", home / "sites"))
    claude = os.environ.get("ZORO_CLAUDE", str(home / ".local" / "bin" / "claude"))
    running: dict[Path, tuple[threading.Thread, str | None]] = {}  # job folder -> (worker, project slug or None)

    def work(d: Path):
        try:
            r = run_one(d, sites, home, claude)
            print(f"{d.name}: {r['status']}", file=sys.stderr)
        except Exception as e:  # one job's crash must not stop the others
            write(d / "result.json", json.dumps({**failed(f"the runner crashed: {e}"), "finished_at": int(time.time())}))
    while True:  # re-scan as jobs finish: one queued meanwhile doesn't wait for the next kick
        running = {d: w for d, w in running.items() if w[0].is_alive()}
        waiting = [(d, read_job(d)) for d in pending(spool) if d not in running]
        slugs = {s for _, s in running.values() if s}
        for d in schedule(waiting, slugs, len(slugs)):
            job = read_job(d)
            t = threading.Thread(target=work, args=(d,), daemon=True)
            running[d] = (t, job.get("slug") if job.get("kind") != "login" else None)
            t.start()
        if not running:
            return
        time.sleep(2)


if __name__ == "__main__":
    main()
