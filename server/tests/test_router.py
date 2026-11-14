import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from moggr import router
from moggr.app import create_app

from .conftest import env, sse
from .test_voice import FakeVoice


@pytest.mark.parametrize("text,key", [
    ("What's the AQI right now?", "aqi"),
    ("Remind me at 6 to call mum", "reminder"),
    ("What did I tell you about my dog?", "memory"),
    ("Who won yesterday's match?", "score"),
    ("What's on my calendar today?", "calendar"),
    ("Research the best monitors for coding", "research"),
    ("Send Priya a message", "generic"),
    ("Why is the sky blue?", None),
    ("Give me a cat name", None),
    ("What's 12 times 8?", None),
])
def test_guard_sends_personal_current_and_actions_to_hermes(text, key):
    assert router.guard(text) == key


@pytest.mark.parametrize("line,text,follow_up,want", [
    ("SELF general Shadow.", "give me a cat name", False, ("SELF", "general", "Shadow.")),
    ("SELF maths 96.", "what's 12 times 8", False, ("SELF", "maths", "96.")),
    ("SELF general It's 32 degrees.", "is it hot", False, ("HERMES", "generic")),        # a number nobody gave it
    ("SELF general It happened on Monday.", "when was that", False, ("HERMES", "generic")),  # a date: current
    ("SELF thanks My pleasure.", "thanks zoro", False, ("SELF", "thanks", "My pleasure.")),
    ("SELF opinion Sure.", "x", False, ("HERMES", "generic")),                           # not an allowed category
    ("SELF general One. Two. Three.", "x", False, ("HERMES", "generic")),                 # too long
    ("HERMES aqi", "x", False, ("HERMES", "aqi")),
    ("HERMES bogus", "x", False, ("HERMES", "generic")),
    ("IGNORE", "the score now is 145", True, ("IGNORE",)),
    ("IGNORE", "hello", False, ("UNCLEAR",)),                                            # first turn: never silent
    ("UNCLEAR", "x", False, ("UNCLEAR",)),
    ("sure thing!", "x", False, ("HERMES", "generic")),
    ("", "x", False, ("HERMES", "generic")),
])
def test_router_output_is_validated(line, text, follow_up, want):
    assert router.parse(line, text, follow_up) == want


def test_router_failure_or_no_key_goes_to_hermes():
    slow = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow"))))
    assert asyncio.run(router.route(slow, "k", "tell me a joke", follow_up=False, recent=[], memory="")) == ("HERMES", "generic")
    assert asyncio.run(router.route(slow, "", "tell me a joke", follow_up=False, recent=[], memory="")) == ("HERMES", "generic")


def test_router_request_carries_follow_up_flag_memory_and_recent_turns():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"content": [{"type": "text", "text": "SELF general Pepper."}]})
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    out = asyncio.run(router.route(http, "k", "and another one", follow_up=True, recent=["Devesh: cat name | Zoro: Shadow."],
                                   memory="Likes cats."))
    assert out == ("SELF", "general", "Pepper.")
    msg = seen[0]["messages"][0]["content"]
    assert "FOLLOW-UP Transcript: and another one" in msg and "Likes cats." in msg and "Shadow." in msg
    assert seen[0]["thinking"] == {"type": "disabled"} and seen[0]["model"] == router.MODEL


# --- whole voice turns -----------------------------------------------------------------------------------------------

def client(tmp_path, route_line, hermes_reply="AQI is 142, moderate.", heard="what's the AQI", calls=None):
    calls = [] if calls is None else calls

    def handler(req):
        if req.url.host == "api.anthropic.com":
            calls.append(("router", json.loads(req.content)))
            return httpx.Response(200, json={"content": [{"type": "text", "text": route_line}]})
        calls.append(("hermes", json.loads(req.content)))
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": hermes_reply}))
    app = create_app({**env(tmp_path), "ANTHROPIC_API_KEY": "ak"}, httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                     FakeVoice(heard=heard))
    c = TestClient(app, base_url="https://testserver")
    c.__enter__()
    c.get(f"/pair?code={app.state.auth.new_code()}", follow_redirects=False)
    return c, calls


def voice(c, follow_up=False):
    r = c.post("/api/voice", content=b"o" * 2000, params={"follow_up": follow_up}, headers={"Content-Type": "audio/webm"})
    return [json.loads(line) for line in r.text.splitlines() if line]


def says(lines):
    return [l["text"] for l in lines if l["type"] == "say"]


def test_guard_hit_says_the_ack_first_then_hermes_with_a_hint(tmp_path):
    c, calls = client(tmp_path, "SELF general nope")
    lines = voice(c)
    assert says(lines) == ["Checking the AQI.", "AQI is 142, moderate."]
    assert [k for k, _ in calls] == ["hermes"]  # no router call on a first-turn guard hit
    assert 'already said "Checking the AQI."' in calls[0][1]["input"]


def test_safe_chat_is_answered_without_hermes(tmp_path):
    c, calls = client(tmp_path, "SELF general How about Shadow?", heard="give me a cat name")
    lines = voice(c)
    assert says(lines) == ["How about Shadow?"] and lines[-1]["type"] == "done"
    assert [k for k, _ in calls] == ["router"]


def test_tv_talk_in_a_follow_up_is_ignored_even_with_guard_words(tmp_path):
    c, calls = client(tmp_path, "IGNORE", heard="the score now is 145 for 3")
    lines = voice(c, follow_up=True)
    assert says(lines) == [] and lines[-1] == {"type": "end", "no_speech": True}
    assert [k for k, _ in calls] == ["router"]


def test_unclear_asks_once_then_lets_it_go(tmp_path):
    c, _ = client(tmp_path, "UNCLEAR", heard="truly right")
    assert says(voice(c)) == ["Sorry?"]
    assert voice(c, follow_up=True)[-1] == {"type": "end", "no_speech": True}


def test_a_long_hermes_answer_is_cut_with_a_pointer_to_the_screen(tmp_path):
    c, _ = client(tmp_path, "HERMES calendar", heard="what's on my calendar",
                  hermes_reply="You have three meetings. Standup at 10. Design review at 2. Launch sync at 5.")
    lines = voice(c)
    assert says(lines) == ["Checking your calendar.", "You have three meetings.", "Standup at 10.", "More on screen."]
    assert lines[-1]["reply"].endswith("Launch sync at 5.")  # the screen gets all of it


def test_a_question_cut_by_a_pause_waits_for_the_rest(tmp_path):
    c, calls = client(tmp_path, "HERMES score", heard="Can you tell me what happened between India, Pakistan in the...")
    lines = voice(c)
    assert lines == [{"type": "more", "text": "Can you tell me what happened between India, Pakistan in the..."}]
    assert calls == []  # nothing answered half a question
    c2, calls2 = client(tmp_path, "HERMES score", heard="under-19 final today?")
    r = c2.post("/api/voice", content=b"o" * 2000, params={"follow_up": True},
                headers={"Content-Type": "audio/webm", "X-Moggr-Prefix": "Can%20you%20tell%20me%20what%20happened%20between"})
    heard = [json.loads(l) for l in r.text.splitlines() if l][0]
    assert heard == {"type": "heard", "text": "Can you tell me what happened between under-19 final today?"}
    r = c2.post("/api/voice", content=b"", params={"follow_up": True},  # nothing more came: answer the first half
                headers={"Content-Type": "audio/webm", "X-Moggr-Prefix": "how%20tall%20is%20Everest"})
    assert [json.loads(l) for l in r.text.splitlines() if l][0] == {"type": "heard", "text": "how tall is Everest"}


def test_news_and_scores_ask_hermes_for_the_newest_dated_result(tmp_path):
    c, calls = client(tmp_path, "x", heard="who won the under-19 match")
    voice(c)
    sent = calls[-1][1]["input"]
    assert "Today is" in sent and "newest" in sent and "say its date" in sent
