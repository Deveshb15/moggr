"""Zoro's code jobs: queued for Claude Code (user coder, deploy/coder/run.py), then deployed and reported.

moggr writes <spool>/<ms>-<slug>/job.json and touches <spool>/kick; the coder side writes `started`, a live
`log.jsonl`, then `result.json`. The watcher deploys a site's publish folder to its own Cloudflare Pages project (or
checks the Vercel URL Claude deployed to) and tells Devesh on Telegram, with a deck notice that speaks only while he's
at the desk. One project = one Claude session, resumed by every follow-up. A usage-limit stop resumes on its own
after the reset (twice at most); an unanswered question gets one reminder. Login jobs connect coder's gh / vercel.
"""
import asyncio
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .pages import PageError

log = logging.getLogger("moggr")
NEVER_STARTED = 30 * 60   # queued this long with no `started`: the runner isn't picking jobs up
TOO_LONG = 60 * 60        # started this long ago with no result: the runner died (its own limit is 45 min)
REKICK = 60               # a queued job not started yet: touch kick again (one queued as the runner exited)
REMIND_AFTER = 2 * 3600   # an unanswered question: one reminder after this long
LIMIT_RETRIES = 2         # usage-limit stops resumed on their own before giving up
LOGIN_WAIT = 15 * 60      # a login job older than this is over, whatever it says
TZ = ZoneInfo(os.environ.get("MOGGR_TZ") or "UTC")  # quiet hours; ponytail: follow the deck's place when the server does
SERVICES = {"github": "GitHub", "vercel": "Vercel"}
LOGIN_PAGE = {"github": re.compile(r"https://github\.com/login/device"),  # coder writes login.json: only real pages
              "vercel": re.compile(r"https://vercel\.com/oauth/device\?user_code=[A-Z0-9-]+")}
CONTINUE = "Continue where you left off; the last run stopped at the Claude usage limit."
LABELS = {"queued": "waiting to start", "running": "running", "live": "live", "done": "done",
          "needs_you": "waiting for you", "paused": "paused at the Claude usage limit", "failed": "failed"}


FILLER = {"the", "my", "a", "an", "site", "website", "web", "app", "page", "project", "landing"}


def slugify(name: str) -> str:
    """A project's key. Filler words at either end are dropped, so "the hello site" and "hello website" are one
    project: Zoro doesn't always repeat a name word for word."""
    words = re.sub(r"[^a-z0-9]+", " ", name.lower().replace("'", "")).split()
    while len(words) > 1 and words[0] in FILLER:
        words.pop(0)
    while len(words) > 1 and words[-1] in FILLER:
        words.pop()
    return "-".join(words)[:40].strip("-")


def quiet(now: float) -> bool:
    """3-9 am, when Devesh sleeps (the deck's isQuiet window)."""
    return 3 <= datetime.fromtimestamp(now, TZ).hour < 9


def clock(at: float) -> str:
    return datetime.fromtimestamp(at, TZ).strftime("%-I:%M %p")


def last_step(log_file: Path) -> str:
    """What a running job did last, from the tail of Claude's stream: "editing index.html", "running npm install"."""
    try:
        with open(log_file, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 64_000))
            lines = f.read().decode(errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            content = json.loads(line).get("message", {}).get("content") or []
        except (ValueError, AttributeError):
            continue
        for part in reversed(content if isinstance(content, list) else []):
            if not isinstance(part, dict) or part.get("type") != "tool_use":
                continue
            name, args = part.get("name", ""), part.get("input") or {}
            path = Path(str(args.get("file_path") or args.get("path") or "")).name
            if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                return f"editing {path}" if path else "editing files"
            if name == "Read":
                return f"reading {path}" if path else "reading files"
            if name == "Bash":
                return "running " + " ".join(str(args.get("command", "")).split())[:60]
            return {"WebSearch": "searching the web", "WebFetch": "reading a web page", "Grep": "searching the code",
                    "Glob": "looking through files", "Task": "working with a helper",
                    "Agent": "working with a helper"}.get(name, f"using {name}")
    return ""


class Code:
    def __init__(self, spool: Path, index: Path, pages, tell, notice, sites: Path = Path("/home/coder/sites")):
        """tell(text): a Telegram message to Devesh (async). notice(title, body): a present-only deck notice.
        sites: coder's projects; a result may only ask to deploy a folder inside its own project there."""
        self.spool, self.index, self.pages, self.tell, self.notice = spool, index, pages, tell, notice
        self.sites = sites
        try:
            saved = json.loads(index.read_text()) if index.exists() else {}
        except (OSError, ValueError):
            saved = {}
        self.projects: dict[str, dict] = saved.get("projects", {})
        self.logins: dict[str, dict] = saved.get("logins", {})  # service -> {job, at}: logins still waiting

    def _save(self) -> None:
        tmp = self.index.with_suffix(".tmp")
        tmp.write_text(json.dumps({"projects": self.projects, "logins": self.logins}, indent=1))
        tmp.replace(self.index)

    def _kick(self) -> None:
        (self.spool / "kick").write_text(str(time.time()))

    def _job(self, name: str, job: dict) -> None:
        d = self.spool / name
        d.mkdir(mode=0o2770)
        d.chmod(0o2770)  # mkdir's mode is cut by the umask; coder (group zoro) writes its result here
        (d / "job.json").write_text(json.dumps(job))
        (d / "job.json").chmod(0o640)
        self._kick()

    def queue(self, project: str, instruction: str, now: float | None = None) -> str:
        now = now or time.time()
        slug = slugify(project)
        if not slug or not instruction.strip():
            return "error: a project name and an instruction are required"
        p = self.projects.get(slug)
        if p and p["state"] in ("queued", "running"):
            return f"{p['title']}: still working on it, I'll let you know when it's done"
        p = p or {"title": " ".join(project.split())[:60], "session": str(uuid.uuid4()), "url": ""}
        if p.get("state") != "paused":
            p["limit_tries"] = 0  # a fresh ask, not the limit's own resume
        self._start(slug, p, instruction, now)
        return f"queued {p['title']} (project {slug})"

    def _start(self, slug: str, p: dict, instruction: str, now: float) -> None:
        name = f"{int(now * 1000)}-{slug}"
        self._job(name, {"slug": slug, "session": p["session"], "instruction": instruction})
        p.update(state="queued", job=name, at=now, question="", asked_at=0, reminded=False, retry_at=0)
        self.projects[slug] = p
        self._save()

    def status(self, project: str = "", now: float | None = None) -> str:
        now = now or time.time()
        slug = slugify(project) if project else ""
        rows = [(s, p) for s, p in self.projects.items() if not slug or s == slug]
        if not rows:
            return "no code projects yet" if not slug else f"no project called {project}"
        out = []
        for _, p in sorted(rows, key=lambda r: -r[1].get("at", 0)):
            line = f"{p['title']}: {LABELS[p['state']]}"
            if p["state"] == "running":
                d = self.spool / p["job"]
                try:
                    line += f" ({max(0, int((now - (d / 'started').stat().st_mtime) // 60))} min)"
                except OSError:
                    pass
                if step := last_step(d / "log.jsonl"):
                    line += f" — {step}"
            if p.get("url") and p["state"] in ("live", "done", "queued", "running"):
                line += f" — {p['url']}"
            if p["state"] == "needs_you" and p.get("question"):
                line += f" — asked: {p['question']}"
            if p["state"] == "paused":
                line += f" — resumes at {clock(p['retry_at'])}"
            if p["state"] in ("failed", "done") and p.get("summary"):
                line += f" — {p['summary']}"
            out.append(line)
        return "\n".join(out)

    async def login(self, service: str, wait: float = 30, now: float | None = None) -> str:
        """Starts coder's device login for a service and returns the page and one-time code for Zoro's browser."""
        now = now or time.time()
        if service not in SERVICES:
            return f"error: service must be one of {', '.join(SERVICES)}"
        pending = self.logins.get(service)
        if not pending or now - pending["at"] > LOGIN_WAIT:
            name = f"{int(now * 1000)}-login-{service}"
            self._job(name, {"kind": "login", "service": service})
            pending = self.logins[service] = {"job": name, "at": now}
            self._save()
        d = self.spool / pending["job"]
        end = time.monotonic() + wait
        while True:
            try:
                got = json.loads((d / "login.json").read_text())
                if not LOGIN_PAGE[service].fullmatch(got["url"]) or not re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", got["code"]):
                    return f"error: the {SERVICES[service]} login gave an unexpected page; not using it"
                return (f"open {got['url']} in your browser and enter the code {got['code']}, then approve "
                        f"{SERVICES[service]} access. I'll let you know when it's connected.")
            except (OSError, ValueError, KeyError, TypeError):
                pass
            if (d / "result.json").exists() or time.monotonic() > end:
                return f"error: couldn't start the {SERVICES[service]} login"
            await asyncio.sleep(1)

    async def check(self, now: float | None = None) -> None:
        """One pass: started jobs become running, finished ones are deployed and reported, paused ones resume, an old
        question gets its one reminder, finished logins are announced."""
        now = now or time.time()
        for slug, p in list(self.projects.items()):
            if p["state"] == "paused" and now >= p.get("retry_at", 0):
                self._start(slug, p, CONTINUE, now)
                continue
            if p["state"] == "needs_you":
                if not p.get("reminded") and p.get("asked_at") and now - p["asked_at"] >= REMIND_AFTER and not quiet(now):
                    p["reminded"] = True
                    self._save()
                    await self.tell(f"Still waiting on you for {p['title']}: {p['question']}")
                    self.notice(f"{p['title']} still needs you", p["question"])
                continue
            if p["state"] not in ("queued", "running"):
                continue
            d = self.spool / p["job"]
            if (d / "result.json").exists():
                try:
                    result = json.loads((d / "result.json").read_text())
                except (OSError, ValueError):
                    result = {"status": "failed", "summary": "the result couldn't be read"}
                await self._finish(slug, p, result, now)
            elif (d / "started").exists():
                if p["state"] == "queued":
                    p["state"] = "running"
                    self._save()
                if now - (d / "started").stat().st_mtime > TOO_LONG:
                    await self._finish(slug, p, {"status": "failed", "summary": "the run stopped without a result"}, now)
            elif now - p["at"] > NEVER_STARTED:
                await self._finish(slug, p, {"status": "failed", "summary": "Claude Code never picked it up"}, now)
            elif now - p["at"] > REKICK:
                self._kick()
        for service, pending in list(self.logins.items()):
            d = self.spool / pending["job"]
            if not (d / "result.json").exists() and now - pending["at"] <= LOGIN_WAIT + 60:
                continue
            try:
                result = json.loads((d / "result.json").read_text())
            except (OSError, ValueError):
                result = {"status": "failed", "summary": "the login never finished"}
            del self.logins[service]
            self._save()
            name = SERVICES[service]
            if result.get("status") == "done":
                who = f" (account {result['account']})" if result.get("account") else ""
                await self.tell(f"{name} is connected for Claude Code{who}.")
            else:
                await self.tell(f"The {name} login for Claude Code failed: {result.get('summary', '')}")

    async def _finish(self, slug: str, p: dict, result: dict, now: float) -> None:
        status, summary = result.get("status"), str(result.get("summary") or "")
        choices = [c for c in result.get("choices") or [] if isinstance(c, str)]
        p.update(summary=summary, question="")
        title = p["title"]
        if status == "failed" and result.get("retry_at") and p.get("limit_tries", 0) < LIMIT_RETRIES:
            p.update(state="paused", retry_at=float(result["retry_at"]), limit_tries=p.get("limit_tries", 0) + 1)
            self._save()
            if p["limit_tries"] == 1:  # tell once; the next pause in a row goes quietly
                await self.tell(f"{title} paused at your Claude usage limit; I'll pick it up at {clock(p['retry_at'])}.")
            return
        # coder writes the result, so nothing in it is trusted: moggr can read what coder can't (Hermes' secrets)
        folder = Path(str(result.get("publish_dir") or "")).resolve()
        if status == "done" and result.get("publish_dir"):
            if not folder.is_relative_to((self.sites / slug).resolve()):  # resolve() already followed any link
                summary = "the folder to deploy isn't inside the project"
                p.update(state="failed", summary=summary)
            else:
                try:
                    p["url"] = await self.pages.deploy_site(folder, f"zoro-{slug}")
                    p["state"] = "live"
                except PageError as e:
                    summary = str(e)
                    p.update(state="failed", summary=summary)
        elif status == "done" and str(result.get("url") or "").startswith("https://"):
            if await self.pages.is_live(result["url"]):
                p.update(state="live", url=result["url"])
            else:
                summary = "the site didn't come up"
                p.update(state="failed", summary=summary)
        elif status == "done":
            p["state"] = "done"
        elif status == "needs_decision":
            p.update(state="needs_you", question=str(result.get("question") or ""), asked_at=now, reminded=False)
        else:
            p["state"] = "failed"
        self._save()  # before telling, so a crash mid-send never announces twice
        if p["state"] == "live":
            text, deck = f"{title} is live — {p['url']}\n\n{summary}", (f"{title} is live", "The link is on Telegram.")
        elif p["state"] == "done":
            text, deck = f"{title} is done.\n\n{summary}", (f"{title} is done", "Details are on Telegram.")
        elif p["state"] == "needs_you":
            text, deck = f"{title} needs a decision: {p['question']}", (f"{title} needs you", p["question"])
        else:
            text, deck = f"{title} failed: {summary}", (f"{title} failed", "Details are on Telegram.")
        if choices and p["state"] in ("live", "done"):
            text += "\n\nChoices I made:\n" + "\n".join(f"- {c}" for c in choices)
        log.info("code job %s -> %s", slug, p["state"])
        await self.tell(text)
        self.notice(*deck)

    async def watch(self, every: float = 15) -> None:
        while True:
            try:
                await self.check()
            except Exception:
                log.exception("code watcher pass failed")
            await asyncio.sleep(every)
