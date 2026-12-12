#!/usr/bin/env python3
"""Hermes pre_tool_call shell hook: ask the user (Telegram yes/no) before Zoro clicks or types on a signed-in site.

Reads stay silent. computer_use is not matched: Hermes already gates its input actions.
Wired in config.yaml as hooks.pre_tool_call (matcher browser_exec|browser_cdp, fail_closed: true).
Bad input exits 2, which blocks the tool call.
"""
import json
import re
import sys
from urllib.parse import unquote

# ponytail: a static list. Add a site here after logging Zoro in to it; move it to config if it grows past a handful.
SIGNED_IN = ("google.com", "x.com", "twitter.com", "reddit.com", "github.com", "vercel.com")

_SITE = re.compile(r"(?<![a-z0-9.-])(?:[a-z0-9-]+\.)*(" + "|".join(map(re.escape, SIGNED_IN)) + r")(?![a-z0-9-]|\.[a-z])", re.I)
# Anything that clicks, types, submits or sends from the page. Matching a harmless click just means one extra "yes".
_INPUT = re.compile(r"click|fill_input|Input\.|submit\(|requestSubmit|dispatchEvent|execCommand|insertText|press_key|type_text"
                    r"|\b(?:value|innerText|innerHTML|textContent|checked)\s*=(?!=)|fetch\(|XMLHttpRequest|sendBeacon", re.I)
# any call that may load a page: new_tab, goto_url, or a helper we don't know by name
_NAV = re.compile(r"\b\w*(?:url|tab|open|navigat|goto|visit|redirect|reload)\w*\s*\(", re.I)
# the only navigation that can skip the gate: one call, a plain https URL literal, nothing built at run time
_LITERAL_NAV = re.compile(r"""\b(?:new_tab|goto_url)\s*\(\s*(['"])https?://[^'"\s+{}$`\\]+\1\s*\)""")
# other ways a page can move, so the act may not land on the literal URL
_JS_NAV = re.compile(r"location|window\.open|\bopen\(|href|history\.|navigate|\.submit\(", re.I)
_CDP_WRITES = ("Input.", "Runtime.evaluate", "Runtime.callFunctionOn", "DOM.set", "DOM.remove", "DOM.insert")


def _ask(message):
    return {"action": "approve", "message": message}


def decide(tool_name, tool_input):
    """The hook's directive for one tool call, or None to let it run."""
    if tool_name == "browser_cdp":
        method = str(tool_input.get("method", ""))
        return _ask(f"Zoro wants to send {method} to the current browser tab.") if method.startswith(_CDP_WRITES) else None
    if tool_name != "browser_exec":
        return None
    code = tool_input.get("code")
    if not isinstance(code, str):
        raise ValueError("browser_exec call without code")
    act = _INPUT.search(code)
    if not act:
        return None
    site = _SITE.search(unquote(unquote(code)))  # %2F-encoded URLs hide the host from the pattern
    if site:
        where = site.group(1).lower()
    else:
        navs = list(_NAV.finditer(code))
        lit = _LITERAL_NAV.match(code, navs[0].start()) if len(navs) == 1 else None
        # ponytail: a server redirect (a link shortener) can still move an unlisted URL onto a signed-in site.
        # Checking the tab's real URL at click time would close that; this hook only sees the code.
        if lit and lit.end() <= act.start() and not _JS_NAV.search(code):
            return None  # it opens one unlisted page first, then acts there
        where = "the current tab (it could be a signed-in site)"
    return _ask(f"Zoro wants to click or type on {where}:\n{code[:400]}")


def main():
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict) or not isinstance(payload.get("tool_input"), dict):
            raise ValueError("payload has no tool_input")
        directive = decide(payload.get("tool_name"), payload["tool_input"])
    except Exception as e:  # fail closed: a gate that cannot read the call must not let it through
        print(f"approve_outward: blocked, could not read the tool call ({e})", file=sys.stderr)
        sys.exit(2)
    if directive:
        print(json.dumps(directive))


if __name__ == "__main__":
    main()
