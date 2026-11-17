import asyncio

import httpx
import pytest

from moggr.pages import PageError, Pages

TOKEN = "cf-token-abcdefghijklmnop"


class Fake:
    """Records commands; the fake Cloudflare serves whatever the last deploy wrote."""
    def __init__(self, tmp_path, deploy_code=0, send_code=0, live=True):
        self.root, self.calls = tmp_path / "pages", []
        self.deploy_code, self.send_code, self.live = deploy_code, send_code, live

    async def run(self, argv, env, timeout):
        self.calls.append((argv, env))
        return (self.deploy_code if "wrangler@4" in argv else self.send_code), "out"

    def http(self):
        def handler(req):
            page = self.root / req.url.path.strip("/") / "index.html"
            if self.live and page.exists():
                return httpx.Response(200, text=page.read_text())
            return httpx.Response(404)
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    def pages(self, notify_to="telegram:42"):
        return Pages(self.http(), self.root, "zoro-pages", "https://zoro-pages.pages.dev",
                     {"CLOUDFLARE_API_TOKEN": TOKEN}, notify_to, "hermes", self.run, wait=0.01)


def publish(p, *a, **k):
    return asyncio.run(p.publish(*a, **k))


def test_html_is_deployed_checked_live_and_the_link_sent(tmp_path):
    f = Fake(tmp_path)
    url, sent = publish(f.pages(), "Monitors", "<html><body><h1>Monitors</h1></body></html>")
    assert url.startswith("https://zoro-pages.pages.dev/") and url.endswith("/") and sent
    slug = url.rstrip("/").rsplit("/", 1)[1]
    assert (f.root / slug / "index.html").read_text().startswith("<html><body><h1>Monitors")
    deploy, send = f.calls
    assert deploy[0][:6] == ["npx", "--yes", "wrangler@4", "pages", "deploy", str(f.root)]
    assert TOKEN not in " ".join(deploy[0]) and deploy[1]["CLOUDFLARE_API_TOKEN"] == TOKEN  # env only, never argv
    assert send[0] == ["hermes", "send", "--to", "telegram:42", f"Monitors — {url}"]


def test_markdown_becomes_a_readable_page_and_its_html_is_escaped(tmp_path):
    f = Fake(tmp_path)
    url, _ = publish(f.pages(), "Notes", "# Notes\n\n- one <script>alert(1)</script>")
    body = (f.root / url.rstrip("/").rsplit("/", 1)[1] / "index.html").read_text()
    assert "<title>Notes</title>" in body and "&lt;script&gt;" in body and "<script>" not in body


@pytest.mark.parametrize("content", [
    "x" * 2_000_001,
    "<p>key sk-abcdefghijklmnopqrstuv</p>",
    "ANTHROPIC_API_KEY=abcdefghijkl",
    "-----BEGIN OPENSSH PRIVATE KEY-----\nabc",
    "<p>bot 1234567890:AAabcdefghijklmnopqrstuvwxyz012345</p>",
])
def test_oversized_or_secret_looking_content_is_refused_before_anything_is_written(tmp_path, content):
    f = Fake(tmp_path)
    with pytest.raises(PageError):
        publish(f.pages(), "Leak", content)
    assert f.calls == [] and not f.root.exists()


def test_a_failed_deploy_leaves_no_folder_and_sends_nothing(tmp_path):
    f = Fake(tmp_path, deploy_code=1)
    with pytest.raises(PageError, match="deploy failed"):
        publish(f.pages(), "Monitors", "<p>hi</p>")
    assert [c[0][2] for c in f.calls] == ["wrangler@4"] and list(f.root.iterdir()) == []


def test_a_page_that_never_comes_up_is_an_error_and_is_not_announced(tmp_path):
    f = Fake(tmp_path, live=False)
    with pytest.raises(PageError, match="in time"):
        publish(f.pages(), "Monitors", "<p>hi</p>")
    assert len(f.calls) == 1


def test_no_notify_means_no_telegram_and_a_failed_send_is_reported(tmp_path):
    f = Fake(tmp_path)
    assert publish(f.pages(), "A", "<p>a</p>", notify=False)[1] is False and len(f.calls) == 1
    f = Fake(tmp_path / "b", send_code=1)
    url, sent = publish(f.pages(), "B", "<p>b</p>")
    assert url and sent is False


def test_publish_page_tool_without_setup_says_so(make_client):
    from moggr import mcp_tools
    from moggr.events import Hub
    tools = mcp_tools.build(None, None, Hub())
    out = asyncio.run(tools.call_tool("publish_page", {"title": "A", "content": "<p>a</p>"}))
    assert "isn't set up" in str(out)


class SiteFake:
    """wrangler for a whole-site deploy, and Cloudflare's API answering with the project's real subdomain."""
    def __init__(self, deploy_code=0, live=True, subdomain="zoro-hello-x1y.pages.dev"):
        self.calls, self.deploy_code, self.live, self.subdomain = [], deploy_code, live, subdomain

    async def run(self, argv, env, timeout):
        self.calls.append((argv, env))
        if "deploy" in argv:
            return self.deploy_code, "Uploading...\n✨ Deployment complete! Take a peek over at https://ab12cd.zoro-hello-x1y.pages.dev"
        return 1, "A project with this name already exists"

    def pages(self, tmp_path):
        def handler(req):
            if req.url.host == "api.cloudflare.com":
                assert req.headers["Authorization"] == f"Bearer {TOKEN}"
                return httpx.Response(200, json={"result": {"subdomain": self.subdomain}})
            return httpx.Response(200 if self.live else 404, text="<h1>hi</h1>")
        return Pages(httpx.AsyncClient(transport=httpx.MockTransport(handler)), tmp_path / "pages", "zoro-pages",
                     "https://zoro-pages.pages.dev", {"CLOUDFLARE_API_TOKEN": TOKEN, "CLOUDFLARE_ACCOUNT_ID": "acct"},
                     "", "hermes", self.run, wait=0.01)


def site(tmp_path, files):
    d = tmp_path / "publish"
    d.mkdir()
    for name, text in files.items():
        (d / name).write_text(text)
    return d


def test_a_site_gets_its_own_project_and_its_lasting_address(tmp_path):
    f = SiteFake()
    url = asyncio.run(f.pages(tmp_path).deploy_site(site(tmp_path, {"index.html": "<h1>hi</h1>"}), "zoro-hello"))
    assert url == "https://zoro-hello-x1y.pages.dev/"
    create, deploy = f.calls
    assert create[0][3:6] == ["pages", "project", "create"] and "zoro-hello" in create[0]  # its failure is ignored
    assert deploy[0][3:6] == ["pages", "deploy", str(tmp_path / "publish")] and deploy[0][6:8] == ["--project-name", "zoro-hello"]
    assert all(TOKEN not in " ".join(c[0]) for c in f.calls)


def test_a_site_with_a_secret_in_it_is_not_deployed(tmp_path):
    f = SiteFake()
    folder = site(tmp_path, {"index.html": "<h1>hi</h1>", "app.js": "const k = 'sk-ant-abcdefghijklmnopqrstu'"})
    with pytest.raises(PageError, match="app.js"):
        asyncio.run(f.pages(tmp_path).deploy_site(folder, "zoro-hello"))
    assert f.calls == []


def test_a_failed_or_dead_site_deploy_is_an_error(tmp_path):
    with pytest.raises(PageError, match="deploy failed"):
        asyncio.run(SiteFake(deploy_code=1).pages(tmp_path).deploy_site(site(tmp_path, {"index.html": "x"}), "p"))
    with pytest.raises(PageError, match="in time"):
        asyncio.run(SiteFake(live=False).pages(tmp_path / "b").deploy_site(tmp_path / "publish", "p"))


def test_without_the_api_the_deploy_address_is_used(tmp_path):
    f = SiteFake(subdomain=None)
    url = asyncio.run(f.pages(tmp_path).deploy_site(site(tmp_path, {"index.html": "x"}), "zoro-hello"))
    assert url == "https://ab12cd.zoro-hello-x1y.pages.dev"



def test_a_site_with_a_link_or_a_dotenv_secret_is_not_deployed(tmp_path):
    f = SiteFake()
    folder = site(tmp_path, {"index.html": "<h1>hi</h1>", ".env.production": "OPENAI_API_KEY=sk-abcdefghijklmnopqrstuv"})
    with pytest.raises(PageError, match=".env.production"):
        asyncio.run(f.pages(tmp_path).deploy_site(folder, "zoro-hello"))
    (folder / ".env.production").unlink()
    (folder / "leak.txt").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(PageError, match="link"):
        asyncio.run(f.pages(tmp_path).deploy_site(folder, "zoro-hello"))
    assert f.calls == []
