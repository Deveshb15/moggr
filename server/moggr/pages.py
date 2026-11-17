"""Zoro's published pages: one Cloudflare Pages project (a separate site from the deck), one folder per page."""
import asyncio
import html
import logging
import os
import re
import secrets
from pathlib import Path

import httpx

log = logging.getLogger("moggr")
MAX_BYTES = 2_000_000
TEXT = {".html", ".htm", ".js", ".mjs", ".css", ".json", ".txt", ".md", ".xml", ".svg", ".map", ".yaml", ".yml"}
# Things that look like credentials. ponytail: a pattern list, not proof of privacy; the persona rule is the other half.
SECRETS = re.compile(
    r"\b(sk-[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}|xox[abpr]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,}|\d{8,10}:AA[A-Za-z0-9_-]{30,})"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|^\s*[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)\s*=\s*\S{8,}", re.MULTILINE)
TEMPLATE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>{title}</title><style>body{{font:16px/1.6 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;
color:#1b1b1b;background:#fafaf7}}@media (prefers-color-scheme:dark){{body{{color:#e8e8e3;background:#141414}}}}
pre{{white-space:pre-wrap;font:inherit}}</style></head><body><h1>{title}</h1><pre>{body}</pre></body></html>"""


class PageError(Exception):
    pass


async def run_cmd(argv: list[str], env: dict, timeout: float) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(*argv, env={**os.environ, **env}, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        return -1, "timed out"
    return proc.returncode, out.decode(errors="replace")[-2000:]


class Pages:
    def __init__(self, http: httpx.AsyncClient, root: Path, project: str, base_url: str, env: dict,
                 notify_to: str = "", hermes: str = "hermes", run=run_cmd, wait: float = 60):
        self.http, self.root, self.project, self.base = http, root, project, base_url.rstrip("/")
        self.env = env  # CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID: given to wrangler's environment only
        self.notify_to, self.hermes, self.run, self.wait = notify_to, hermes, run, wait
        self._lock = asyncio.Lock()  # every deploy uploads the whole folder: one at a time

    @staticmethod
    def render(title: str, content: str) -> str:
        """HTML as given; plain text or Markdown goes into a readable page."""
        if re.search(r"<(html|body|div|p|h[1-6]|table|ul|section|main)\b", content, re.I):
            return content
        return TEMPLATE.format(title=html.escape(title), body=html.escape(content))

    async def publish(self, title: str, content: str, notify: bool = True) -> tuple[str, bool]:
        """The live URL, and whether its link reached Telegram."""
        title = " ".join(title.split())[:120]
        if not title or not content.strip():
            raise PageError("a title and some content are required")
        if len(content.encode()) > MAX_BYTES:
            raise PageError("that page is over 2 MB")
        if SECRETS.search(content):
            raise PageError("that page looks like it contains a key or password, so I didn't publish it")
        slug = secrets.token_urlsafe(16)
        marker = f"<!-- moggr:{slug} -->"
        async with self._lock:
            page = self.root / slug
            page.mkdir(parents=True)
            (page / "index.html").write_text(self.render(title, content) + marker)
            code, out = await self.run(["npx", "--yes", "wrangler@4", "pages", "deploy", str(self.root),
                                        "--project-name", self.project, "--branch", "main", "--commit-dirty=true"],
                                       self.env, 180)
            if code != 0:
                (page / "index.html").unlink()
                page.rmdir()
                log.warning("pages deploy failed (%s): %s", code, out[-300:])
                raise PageError("the deploy failed")
        url = f"{self.base}/{slug}/"
        if not await self._live(url, marker):
            raise PageError("the page didn't come up in time")
        log.info("page published %s chars=%d", url, len(content))
        if not (notify and self.notify_to):
            return url, False
        code, out = await self.run([self.hermes, "send", "--to", self.notify_to, f"{title} — {url}"], {}, 30)
        if code != 0:
            log.warning("page link not sent to Telegram (%s): %s", code, out[-300:])
        return url, code == 0

    async def deploy_site(self, folder: Path, project: str) -> str:
        """A whole folder (a site Claude Code built) as its own Pages project, made on first use. Returns its lasting
        URL once the new deploy serves."""
        for f in folder.rglob("*"):
            if f.is_symlink():  # it could point at moggr's own secrets; moggr reads more than coder does
                raise PageError(f"{f.relative_to(folder)} is a link to another file, so I didn't deploy it")
            if f.is_file() and (f.suffix.lower() in TEXT or f.name.startswith(".env")) \
                    and f.stat().st_size <= MAX_BYTES and SECRETS.search(f.read_text(errors="ignore")):
                raise PageError(f"{f.relative_to(folder)} looks like it contains a key or password, so I didn't deploy it")
        npx = ["npx", "--yes", "wrangler@4", "pages"]
        async with self._lock:
            # fails harmlessly once the project exists
            await self.run(npx + ["project", "create", project, "--production-branch", "main"], self.env, 60)
            code, out = await self.run(npx + ["deploy", str(folder), "--project-name", project, "--branch", "main",
                                              "--commit-dirty=true"], self.env, 300)
        found = re.search(r"https://[a-z0-9.-]+\.pages\.dev", out)
        if code != 0 or not found:
            log.warning("site deploy failed (%s): %s", code, out[-300:])
            raise PageError("the deploy failed")
        if not await self._live(found[0], "", self.wait * 5):  # a new project's address takes minutes to answer
            raise PageError("the site didn't come up in time")
        log.info("site deployed %s -> %s", project, found[0])
        return await self._production(project) or found[0]

    async def _production(self, project: str) -> str | None:
        """The project's own address (Cloudflare adds a suffix when the name is taken), or None if it can't say."""
        acct, token = self.env.get("CLOUDFLARE_ACCOUNT_ID"), self.env.get("CLOUDFLARE_API_TOKEN")
        if not (acct and token):
            return None
        try:
            r = await self.http.get(f"https://api.cloudflare.com/client/v4/accounts/{acct}/pages/projects/{project}",
                                    headers={"Authorization": f"Bearer {token}"}, timeout=10)
            sub = r.json()["result"]["subdomain"] if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None
        return f"https://{sub}/" if isinstance(sub, str) and sub.endswith(".pages.dev") else None

    async def is_live(self, url: str) -> bool:
        """Whether a site (one Claude Code deployed itself) answers 200 within the wait."""
        return await self._live(url, "", self.wait * 5)

    async def _live(self, url: str, marker: str, wait: float | None = None) -> bool:
        end = asyncio.get_running_loop().time() + (wait or self.wait)
        while True:
            try:
                r = await self.http.get(url, timeout=10)
                if r.status_code == 200 and marker in r.text:
                    return True
            except httpx.HTTPError:
                pass
            if asyncio.get_running_loop().time() > end:
                return False
            await asyncio.sleep(2)
