import httpx

import asyncio
import json
import logging

from moggr.voice import CHUNK, Sentences, clean_transcript, speakable

from .conftest import sse


class FakeVoice:
    """Stands in for the speech models: returns canned text and fake WAV bytes."""
    def __init__(self, heard="what time is it", tts_fails=False):
        self.heard, self.tts_fails, self.spoken = heard, tts_fails, []

    def transcribe(self, audio):
        return self.heard

    def speak(self, text):
        if self.tts_fails:
            raise RuntimeError("tts down")
        self.spoken.append(text)
        return b"RIFF" + text.encode()


def hermes_ok(calls, reply="It's five. Want music?"):
    def handler(req):
        calls.append(req)
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": reply}))
    return handler


def turn(client, audio=b"o" * 2000, headers=None, **params):
    r = client.post("/api/voice", content=audio, params=params, headers={"Content-Type": "audio/webm", **(headers or {})})
    return r, [json.loads(line) for line in r.text.splitlines() if line]


def test_voice_turn_streams_heard_then_sentences_then_done(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="tell me a joke"))
    events = []
    c.app.state.hub.publish = lambda type, **d: events.append(type)
    r, lines = turn(c)
    assert r.headers["content-type"].startswith("application/x-ndjson")
    # no router key in tests: everything not handled by code goes to Hermes, after the spoken "Checking."
    assert lines == [{"type": "heard", "text": "tell me a joke"}, {"type": "say", "text": "Checking."},
                     {"type": "say", "text": "It's five."}, {"type": "say", "text": "Want music?"},
                     {"type": "done", "reply": "It's five. Want music?", "end": False}]
    assert len(calls) == 1
    assert events == ["transcript.user", "transcript.delta", "transcript.done"]


def test_fast_lane_command_skips_hermes(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="Open the dashboard."))
    published = []
    c.app.state.hub.publish = lambda type, **d: published.append((type, d))
    _, lines = turn(c)
    assert lines == [{"type": "heard", "text": "Open the dashboard."},
                     {"type": "done", "reply": "", "earcon": True, "end": True}]
    assert ("deck.command", {"action": "open", "app": "home"}) in published
    assert calls == []


def test_stop_mid_conversation_ends_silently(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="Stop."))
    _, lines = turn(c, follow_up="true")
    assert lines[-1] == {"type": "done", "reply": "", "earcon": False, "end": True}
    assert calls == []


def test_spoken_fast_lane_answer_keeps_conversation_open(make_client):
    c = make_client(voice=FakeVoice(heard="What time is it in Dubai?"))
    _, lines = turn(c)
    assert lines[1]["type"] == "say" and "in Dubai" in lines[1]["text"]
    assert lines[-1]["end"] is False


def test_closing_the_stream_mid_reply_frees_chat_lock(make_client):
    def hermes(req):
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "One. "},
                                             {"type": "response.output_text.delta", "delta": "Two. Three."}))
    c = make_client(hermes, voice=FakeVoice(heard="count"))

    async def run():
        gen = c.app.state.voice_events(b"o" * 2000, False)
        assert json.loads(await anext(gen))["type"] == "heard"
        assert json.loads(await anext(gen)) == {"type": "say", "text": "Checking."}
        assert json.loads(await anext(gen)) == {"type": "say", "text": "One."}
        assert c.app.state.chat_lock.locked()
        await gen.aclose()  # what Starlette does when the client disconnects
        return c.app.state.chat_lock.locked()
    assert asyncio.run(run()) is False
    assert c.app.state.early == {}  # the early synthesis of "One." is dropped: nobody will fetch it


def test_speech_is_synthesized_as_soon_as_it_is_said(make_client):
    voice = FakeVoice(heard="tell me a joke")
    c = make_client(hermes_ok([]), voice=voice)
    turn(c)
    assert c.post("/api/speak", json={"text": "Checking."}).status_code == 200
    assert c.post("/api/speak", json={"text": "It's five."}).content == b"RIFFIt's five."
    assert c.post("/api/speak", json={"text": "Want music?"}).status_code == 200
    assert voice.spoken == ["Checking.", "It's five.", "Want music?"]  # each synthesized once, in order
    assert c.app.state.early == {}
    assert c.post("/api/speak", json={"text": "Want music?"}).status_code == 200  # not cached any more: synthesized
    assert voice.spoken[-1] == "Want music?" and len(voice.spoken) == 4


def test_early_synthesis_failure_fails_soft(make_client):
    c = make_client(hermes_ok([]), voice=FakeVoice(heard="tell me a joke", tts_fails=True))
    turn(c)
    assert c.post("/api/speak", json={"text": "It's five."}).status_code == 503


def test_the_telegram_ack_is_synthesized_once_then_played_from_cache(make_client):
    voice = FakeVoice(heard="research monitors")
    c = make_client(hermes_ok([], reply="On it, I'll send it to you on Telegram."), voice=voice)
    for _ in range(2):
        _, lines = turn(c)
        assert {"type": "say", "text": "On it, I'll send it to you on Telegram."} in lines
        assert c.post("/api/speak", json={"text": "On it, I'll send it to you on Telegram."}).content == \
            b"RIFFOn it, I'll send it to you on Telegram."
    assert voice.spoken == ["On it, I'll send it to you on Telegram."]  # the second turn never waited on TTS
    assert c.post("/api/speak", json={"text": "Done."}).status_code == 200  # another ack: cached after first use
    c.post("/api/speak", json={"text": "Done."})
    assert voice.spoken.count("Done.") == 1


def test_a_near_miss_ack_and_ordinary_text_synthesize_every_time(make_client):
    voice = FakeVoice()
    c = make_client(voice=voice)
    for _ in range(2):
        c.post("/api/speak", json={"text": "On it! I'll send it to you on Telegram."})
        c.post("/api/speak", json={"text": "It's five."})
    assert len(voice.spoken) == 4


def test_a_failed_ack_synthesis_is_not_cached(make_client):
    voice = FakeVoice(tts_fails=True)
    c = make_client(voice=voice)
    assert c.post("/api/speak", json={"text": "Done."}).status_code == 503
    voice.tts_fails = False
    assert c.post("/api/speak", json={"text": "Done."}).content == b"RIFFDone."


def test_turn_id_ties_the_log_lines_together(make_client, caplog):
    caplog.set_level(logging.INFO, logger="moggr")
    c = make_client(hermes_ok([]), voice=FakeVoice(heard="tell me a joke"))
    turn(c, headers={"X-Moggr-Turn": "w123.0"})
    c.post("/api/speak", json={"text": "It's five."}, headers={"X-Moggr-Turn": "w123.0"})
    lines = [r.getMessage() for r in caplog.records if r.name == "moggr"]
    for part in ("recv=", "stt=", "lane=hermes", "say=1", "done="):
        assert any("turn=w123.0" in m and part in m for m in lines), part
    assert any(m.startswith("speak turn=w123.0") and "early=True" in m for m in lines)
    caplog.clear()
    turn(c, headers={"X-Moggr-Turn": "bad id <x>"})
    assert all("turn=badidx" in r.getMessage() for r in caplog.records if r.name == "moggr" and "turn=" in r.getMessage())
    caplog.clear()
    turn(c)
    assert any("turn=- " in r.getMessage() for r in caplog.records if r.name == "moggr")


def test_speak_returns_wav_and_fails_soft(make_client):
    c = make_client(voice=FakeVoice())
    r = c.post("/api/speak", json={"text": "It's five."})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content.startswith(b"RIFF")
    assert c.post("/api/speak", json={"text": ""}).status_code == 400
    assert c.post("/api/speak", json={"text": "x" * (CHUNK * 2 + 1)}).status_code == 400
    assert make_client(voice=FakeVoice(tts_fails=True)).post("/api/speak", json={"text": "hi"}).status_code == 503


def test_silence_never_reaches_zoro(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard=""))
    assert turn(c)[1] == [{"type": "end", "no_speech": True}]
    assert turn(c, audio=b"")[1] == [{"type": "end", "no_speech": True}]
    assert calls == []


def test_zoro_failure_is_reported(make_client):
    _, lines = turn(make_client(lambda r: httpx.Response(502), voice=FakeVoice(heard="tell me a joke")))
    assert lines == [{"type": "heard", "text": "tell me a joke"}, {"type": "say", "text": "Checking."},
                     {"type": "error", "error": "Zoro didn't answer"}]


def test_cloud_transcription_first_local_fallback(make_client, tmp_path):
    from moggr.app import create_app
    from fastapi.testclient import TestClient
    from .conftest import env

    def build(openai):
        def handler(req):
            if req.url.host == "api.openai.com":
                return openai(req)
            return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "Hi."}))
        app = create_app({**env(tmp_path), "OPENAI_API_KEY": "sk-test"},
                         httpx.AsyncClient(transport=httpx.MockTransport(handler)), FakeVoice(heard="local words"))
        c = TestClient(app, base_url="https://testserver")
        c.__enter__()
        c.get(f"/pair?code={app.state.auth.new_code()}", follow_redirects=False)
        return c

    seen = {}
    def ok(req):
        seen["body"] = req.content
        return httpx.Response(200, json={"text": " What's playing? Thank you."})
    assert turn(build(ok))[1][0] == {"type": "heard", "text": "What's playing?"}
    assert b"gpt-transcribe" in seen["body"] and b"Zoro" in seen["body"]
    assert turn(build(lambda r: httpx.Response(429)))[1][0] == {"type": "heard", "text": "local words"}
    seen.clear()
    turn(build(ok), headers={"Content-Type": "audio/wav"})  # a wake turn the phone recorded itself
    assert b'filename="turn.wav"' in seen["body"] and b"audio/wav" in seen["body"]


def test_a_wake_turn_drops_the_wake_phrase_but_other_turns_keep_their_words(make_client):
    _, lines = turn(make_client(voice=FakeVoice(heard="Hey Zoro, what's the weather?")), headers={"X-Moggr-Turn": "w123.0", "Content-Type": "audio/wav"})
    assert lines[0] == {"type": "heard", "text": "what's the weather?"}
    _, lines = turn(make_client(voice=FakeVoice(heard="Zero to one, what a game")), headers={"X-Moggr-Turn": "t5.0"})
    assert lines[0]["text"] == "Zero to one, what a game"  # a tap turn: nothing stripped
    _, lines = turn(make_client(voice=FakeVoice(heard="Zero sugar drinks near me")), headers={"X-Moggr-Turn": "w7.0"})
    assert lines[0]["text"] == "Zero sugar drinks near me"  # a wake turn the deck's mic recorded: no wake phrase in it
    _, lines = turn(make_client(voice=FakeVoice(heard="Hey Zoro.")), headers={"X-Moggr-Turn": "w9.0", "Content-Type": "audio/wav"})
    assert lines == [{"type": "end", "no_speech": True}]  # only the wake phrase: nothing asked


def test_strip_wake_handles_how_stt_spells_it():
    from moggr.voice import strip_wake
    for said in ["Hey Zoro, what time is it?", "hey zorro what time is it?", "Hi, Soro. What time is it?",
                 "Zoro what time is it?", "  Hey, Zoro! What time is it?",
                 # how STT writes the owner's own fast "Hey Zoro" (from his recordings)
                 "Ezoro, what time is it?", "Hezoro what time is it", "Hezoral. What time is it?", "A zero, what time is it?",
                 "Heyzoro what time is it"]:
        assert strip_wake(said).lower().startswith("what time is it"), said
    assert strip_wake("what time is it") == "what time is it"
    assert strip_wake("Hey there Zoro") == "Hey there Zoro"  # only a leading wake phrase goes


def test_limits_and_auth(make_client):
    c = make_client(voice=FakeVoice())
    assert c.post("/api/voice", content=b"x" * 2_000_001).status_code == 413
    unpaired = make_client(paired=False, voice=FakeVoice())
    assert unpaired.post("/api/voice", content=b"x").status_code == 401
    assert unpaired.post("/api/speak", json={"text": "hi"}).status_code == 401


def test_speakable_strips_markdown_and_caps_length():
    assert speakable("**Playing** [Lo-fi](https://x.y) now — `ok`") == "Playing Lo-fi now — ok"
    assert speakable("- one\n- two") == "one two"
    out = speakable("This is a sentence. " * 60)
    assert len(out) <= 700 and out.endswith(".")


def test_sentences_stream_as_soon_as_complete():
    s = Sentences()
    assert s.feed("Hi") == [] and s.feed(" there.") == []  # no space yet: might be "there.5"
    assert s.feed(" It is 3.5 deg") == ["Hi there."]
    assert s.feed("rees, see [docs](https://x.y).\n- next") == ["It is 3.5 degrees, see docs."]
    assert s.flush() == ["next"] and s.flush() == []
    long = Sentences()
    out = long.feed("This is a sentence that goes on. " * 40) + long.flush()
    assert sum(map(len, out)) < 760 and all(len(p) <= CHUNK * 2 for p in out)
    assert Sentences().feed("**") == []
    listed = Sentences()
    assert listed.feed("Three facts: 1. They have three hearts. 2. Blue blood. ") == ["Three facts: 1. They have three hearts.", "2. Blue blood."]
    opener = Sentences().feed("Octopuses have three hearts, two pump blood through the gills and one does the rest. ")
    assert opener == ["Octopuses have three hearts,", "two pump blood through the gills and one does the rest."]
    # a long opener with no early comma is cut at a word before 60 chars, so Zoro starts talking sooner
    long_opener = "The quick brown fox jumps over the lazy dog and then keeps running across the wide open field until dusk."
    first, *rest = (s := Sentences()).feed(long_opener + " Next one has no split at all even though it is long enough. ")
    assert len(first) <= 60 and " ".join([first, rest[0]]) == long_opener
    assert rest[1] == "Next one has no split at all even though it is long enough."  # later sentences stay whole
    assert Sentences().feed("A sixty-ish character sentence with no comma stays whole. ") == [
        "A sixty-ish character sentence with no comma stays whole."]


def test_first_clause_is_spoken_before_the_sentence_ends():
    s = Sentences()
    assert s.feed("Your next meeting is at 3, with the design team") == ["Your next meeting is at 3,"]
    assert s.feed(" about the launch. Then") == ["with the design team about the launch."]
    assert Sentences().feed("Sure, let me") == []  # too short to be worth its own piece
    assert Sentences().feed("It costs about 1,000 rupees") == []  # a number, not a clause


def test_whisper_phantom_thank_you_is_dropped():
    assert clean_transcript("Thank you.") == ""
    assert clean_transcript(" thanks for watching!") == ""
    assert clean_transcript("What's the time in Mumbai? Thank you.") == "What's the time in Mumbai?"
    assert clean_transcript("Thank you for the help with the playlist") == "Thank you for the help with the playlist"
    assert clean_transcript("Play some lo-fi") == "Play some lo-fi"
    assert clean_transcript("Zoro, Spotify, lo-fi, Mumbai, Bangalore, focus.") == ""  # echoed hint list
    assert clean_transcript("Huh?") == ""
    assert clean_transcript("Focus.") == "Focus."
    assert clean_transcript("Open the dashboard") == "Open the dashboard"


def test_photo_turn_sends_the_image_to_hermes_without_speech_to_text(make_client):
    calls = []
    c = make_client(hermes_ok(calls, reply="That's a USB-C cable."), voice=FakeVoice(heard="never used"))
    _, lines = turn(c, audio=b"\xff\xd8jpeg" * 300, headers={"Content-Type": "image/jpeg"})
    assert lines[0] == {"type": "heard", "text": "What's this?"} and lines[-1]["reply"] == "That's a USB-C cable."
    content = json.loads(calls[0].content)["input"][0]["content"]
    assert content[0]["type"] == "input_text" and "What is this" in content[0]["text"]
    assert content[1]["type"] == "input_image" and content[1]["image_url"].startswith("data:image/jpeg;base64,/9hq")


def test_look_and_song_commands_hand_the_deck_an_action(make_client):
    c = make_client(hermes_ok([]), voice=FakeVoice(heard="Hey Zoro, what's this?"))
    assert turn(c)[1][-1] == {"type": "done", "reply": "Show me.", "earcon": False, "end": False, "action": "look"}
    c = make_client(hermes_ok([]), voice=FakeVoice(heard="What song is this?"))

    async def silent():
        return None
    c.app.state.spotify.now_playing = silent
    assert turn(c)[1][-1]["action"] == "song"


def test_song_recording_is_named_and_played(make_client):
    def audd(req):
        assert str(req.url).startswith("https://api.audd.io")
        return httpx.Response(200, json={"status": "success", "result": {
            "title": "Kesariya", "artist": "Arijit Singh", "spotify": {"uri": "spotify:track:abc"}}})
    c = make_client(audd)
    played = []

    async def play(uri=None, offset=None):
        played.append(uri)
    c.app.state.spotify.play = play
    _, lines = turn(c, headers={"X-Moggr-Mode": "song"})
    assert [ln["text"] for ln in lines if ln["type"] == "say"] == ["That's Kesariya by Arijit Singh.", "Playing it."]
    assert lines[-1]["end"] is False and played == ["spotify:track:abc"]  # stays open for "add it to my likes"


def test_unrecognised_or_failed_song_says_so(make_client):
    c = make_client(lambda req: httpx.Response(200, json={"status": "success", "result": None}))
    assert turn(c, headers={"X-Moggr-Mode": "song"})[1][-1]["reply"] == "I couldn't tell what song that is."
    c = make_client(lambda req: httpx.Response(200, json={"status": "error", "error": {"error_message": "limit"}}))
    assert turn(c, headers={"X-Moggr-Mode": "song"})[1][-1]["reply"] == "I couldn't check that song right now."


def test_desk_only_answers_reach_hermes_with_the_next_question(make_client):
    calls = []

    def handler(req):
        if str(req.url).startswith("https://api.audd.io"):
            return httpx.Response(200, json={"status": "success", "result": {"title": "Kesariya", "artist": "Arijit Singh"}})
        return hermes_ok(calls, reply="Playing it.")(req)
    voice = FakeVoice(heard="What's the weather?")
    c = make_client(handler, voice=voice)
    turn(c, headers={"X-Moggr-Mode": "song"})
    voice.heard = "Play the song you just found"
    turn(c)
    sent = json.loads(calls[0].content)["input"]
    assert "Earlier on the desk" in sent and "That's Kesariya by Arijit Singh." in sent and "Play the song you just found\n[Spoken reply" in sent
    turn(c)  # already handed over: not repeated
    assert "Earlier on the desk" not in json.loads(calls[1].content)["input"]


def test_play_by_name_during_a_spotify_block_hands_over_to_hermes(make_client):
    from moggr.spotify import SpotifyError
    calls = []
    c = make_client(hermes_ok(calls, reply="Playing Kesariya on your Mac."), voice=FakeVoice(heard="Play Kesariya"))

    async def blocked(query):
        raise SpotifyError("Spotify is busy. Trying again shortly.", "rate_limited", 600)
    c.app.state.spotify.play_query = blocked
    _, lines = turn(c)
    assert [ln["text"] for ln in lines if ln["type"] == "say"][0] == "Spotify's search is down, so I'm finding it another way."
    sent = json.loads(calls[0].content)["input"]
    assert "Play Kesariya" in sent and "spotify_play_link" in sent
    assert lines[-1]["reply"] == "Playing Kesariya on your Mac."


def test_every_voice_turn_is_logged(make_client, tmp_path):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="tell me a joke"))
    turn(c)
    lines = [json.loads(l) for f in (tmp_path / "voice").glob("*.jsonl") for l in f.read_text().splitlines()]
    assert len(lines) == 1 and lines[0]["heard"] == "tell me a joke" and lines[0]["lane"] == "hermes"
    assert lines[0]["said"] == "It's five. Want music?" and lines[0]["first_text_ms"] is not None


def test_spoken_questions_ask_hermes_for_one_short_sentence(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="what's on my calendar"))
    turn(c)
    body = json.loads(calls[0].content)
    assert "what's on my calendar" in body["input"] and "one short sentence" in body["input"]


def test_aqi_questions_survive_the_phantom_filter():
    assert clean_transcript("What's the AQI?") == "What's the AQI?"
    assert clean_transcript("AQI.") == "AQI."


def spoken(text, limit=2):
    s = Sentences(limit=limit)
    out = s.feed(text) + s.flush()
    return " ".join(out), s.more


def test_spoken_answers_are_short_and_free_of_filler():
    assert spoken("Hey Devesh, it's 32 degrees. Humidity is high. Anything else?") == ("It's 32 degrees. Humidity is high.", False)
    assert spoken("Sure! Done, reminder set for 6.") == ("Done, reminder set for 6.", False)
    assert spoken("Hi there.") == ("Hi there.", False)  # a greeting back is the answer, not filler
    assert spoken("One. Two. Three. Four.") == ("One. Two.", True)  # the rest stays on screen
    assert spoken("Done. Let me know if you need anything else. Have a great day!") == ("Done.", False)
    assert spoken("I'm doing well, thanks for asking. How can I help?") == ("I'm doing well, thanks for asking.", False)


def test_a_question_hermes_asks_is_always_heard():
    assert spoken("Found two Priyas. Sharma messaged yesterday. Which one?") == ("Found two Priyas. Which one?", False)
    assert spoken("Draft ready. Want me to send it?") == ("Draft ready. Want me to send it?", False)


def test_the_cap_still_streams_the_first_sentence_at_once():
    s = Sentences(limit=2)
    assert s.feed("It's 32 degrees outside right now, quite warm. Humidity") == ["It's 32 degrees outside right now, quite warm."]
    assert s.feed(" is high. It may rain") == []  # the second sentence waits: a question may still come
    assert s.flush() == ["Humidity is high."] and s.more


def test_unfinished_sentences_are_spotted():
    from moggr.voice import unfinished
    for t in ["can you tell me?", "what happened between India and Pakistan in the...", "play the", "remind me to call…"]:
        assert unfinished(t), t
    for t in ["what time is it?", "how are you?", "play Kesariya", "tell me a joke", "do you know where my phone is?",
              "what's that movie about?", "who did you talk to?"]:
        assert not unfinished(t), t
