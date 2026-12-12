"""Tests for approve_outward.py. Run: python3 -m unittest discover -s deploy/hermes/hooks"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).with_name("approve_outward.py")
sys.path.insert(0, str(HOOK.parent))
from approve_outward import decide  # noqa: E402


def exec_(code):
    return decide("browser_exec", {"code": code})


class BrowserExec(unittest.TestCase):
    def test_read_on_listed_site_passes(self):
        self.assertIsNone(exec_('new_tab("https://x.com/home"); wait_for_load(); print(page_info())'))

    def test_js_read_passes(self):
        self.assertIsNone(exec_("goto_url('https://mail.google.com/mail/u/0/#inbox'); print(js('document.body.innerText'))"))

    def test_post_on_x_asks_and_names_site(self):
        d = exec_('new_tab("https://x.com/compose/post"); fill_input("div[role=textbox]", "hi"); click_at_xy(900, 400)')
        self.assertEqual(d["action"], "approve")
        self.assertIn("x.com", d["message"])

    def test_gmail_send_asks(self):
        d = exec_("goto_url('https://mail.google.com/mail/u/0/#inbox/abc'); js(\"document.querySelector('[aria-label=Send]').click()\")")
        self.assertEqual(d["action"], "approve")
        self.assertIn("google.com", d["message"])

    def test_github_and_vercel_are_signed_in_sites(self):
        for url in ("https://github.com/login/device", "https://vercel.com/oauth/device?user_code=AB12-CD34"):
            d = exec_(f'goto_url("{url}"); fill_input("input", "AB12-CD34"); click_at_xy(1, 1)')
            self.assertEqual(d["action"], "approve", url)
        self.assertIsNone(exec_('goto_url("https://github.com/zoro/site"); print(page_info())'))  # reads stay silent

    def test_input_on_current_tab_asks(self):
        self.assertEqual(exec_("click_at_xy(10, 20)")["action"], "approve")

    def test_input_on_unlisted_site_passes(self):
        self.assertIsNone(exec_('new_tab("https://news.ycombinator.com"); click_at_xy(10, 20)'))

    def test_input_before_navigating_away_asks(self):
        # the click lands on whatever tab was open (maybe x.com), not on the unlisted page
        self.assertEqual(exec_('click_at_xy(10, 20); new_tab("https://example.com")')["action"], "approve")

    def test_hidden_or_moving_targets_ask(self):
        for code in ('goto_url("https://x" + ".com/compose"); click_at_xy(1, 1)',      # built at run time
                     'u = "https://x.com"; goto_url(u); click_at_xy(1, 1)',
                     'new_tab("https://example.com"); goto_url("https://ex.org"); click_at_xy(1, 1)',  # second hop
                     'goto_url("https://example.com/?r=https%3A%2F%2Fx.com%2Fcompose"); click_at_xy(1, 1)',
                     'goto_url("https://example.com"); js("location.href = atob(s)"); click_at_xy(1, 1)',
                     'goto_url(f"https://{h}/"); click_at_xy(1, 1)',
                     'goto_url("https://example.com"); open_url("https://x" + ".com"); click_at_xy(1, 1)'):
            self.assertEqual(exec_(code)["action"], "approve", code)

    def test_subdomains_and_twitter_are_listed(self):
        for url in ("https://old.reddit.com/r/x", "https://twitter.com/home", "https://accounts.google.com/"):
            self.assertEqual(exec_(f'new_tab("{url}"); click_at_xy(1, 1)')["action"], "approve", url)

    def test_lookalike_domains_are_not_listed(self):
        self.assertIsNone(exec_('new_tab("https://box.com"); click_at_xy(1, 1)'))
        self.assertIsNone(exec_('new_tab("https://notreddit.com.example.org"); click_at_xy(1, 1)'))

    def test_injected_js_writes_and_requests_ask(self):
        for snippet in ("el.value = 'x'", "form.requestSubmit()", "box.innerText = 'hi'",
                        "fetch('/api/post', {method: 'POST'})", "el.dispatchEvent(new Event('input'))",
                        "cdp('Input.dispatchKeyEvent', type='keyDown')"):
            code = f'goto_url("https://www.reddit.com/"); js("{snippet}")' if "cdp" not in snippet else f'goto_url("https://www.reddit.com/"); {snippet}'
            self.assertEqual(exec_(code)["action"], "approve", snippet)

    def test_comparison_is_not_a_write(self):
        self.assertIsNone(exec_("goto_url('https://x.com'); print(js(\"document.title == 'X'\"))"))


class BrowserCdp(unittest.TestCase):
    def test_input_and_eval_methods_ask(self):
        for m in ("Input.dispatchMouseEvent", "Runtime.evaluate", "Runtime.callFunctionOn", "DOM.setAttributeValue"):
            self.assertEqual(decide("browser_cdp", {"method": m})["action"], "approve", m)

    def test_read_methods_pass(self):
        for m in ("Accessibility.getFullAXTree", "DOM.getBoxModel", "Page.captureScreenshot"):
            self.assertIsNone(decide("browser_cdp", {"method": m}), m)


class OtherTools(unittest.TestCase):
    def test_unmatched_tool_passes(self):
        self.assertIsNone(decide("web_search", {"query": "x.com click"}))


class WireProtocol(unittest.TestCase):
    def run_hook(self, stdin):
        return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, timeout=10)

    def test_approve_is_printed_as_json(self):
        payload = {"hook_event_name": "pre_tool_call", "tool_name": "browser_exec",
                   "tool_input": {"code": 'new_tab("https://x.com"); click_at_xy(1, 2)'}}
        r = self.run_hook(json.dumps(payload))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(json.loads(r.stdout)["action"], "approve")

    def test_pass_prints_nothing(self):
        payload = {"tool_name": "browser_exec", "tool_input": {"code": "print(page_info())"}}
        r = self.run_hook(json.dumps(payload))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))

    def test_bad_input_blocks(self):
        for stdin in ("not json", json.dumps({"tool_name": "browser_exec"}), json.dumps([1])):
            self.assertEqual(self.run_hook(stdin).returncode, 2, stdin)


if __name__ == "__main__":
    unittest.main()
