import httpx

from moggr.voice import CHUNK, chunks, clean_transcript, speakable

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


def test_voice_turn_transcribes_answers_and_returns_chunks(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice())
    events = []
    c.app.state.hub.publish = lambda type, **d: events.append(type)
    body = c.post("/api/voice", content=b"o" * 2000, headers={"Content-Type": "audio/webm"}).json()
    assert body == {"text": "what time is it", "reply": "It's five. Want music?", "speak": ["It's five.", "Want music?"]}
    assert len(calls) == 1
    assert events == ["transcript.user", "transcript.delta", "transcript.done"]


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
    assert c.post("/api/voice", content=b"x" * 2000).json() == {"text": "", "no_speech": True}
    assert calls == []


def test_zoro_failure_is_reported(make_client):
    r = make_client(lambda r: httpx.Response(502), voice=FakeVoice()).post("/api/voice", content=b"x" * 2000)
    assert r.status_code == 502 and r.json()["text"] == "what time is it"


def test_limits_and_auth(make_client):
    c = make_client(voice=FakeVoice())
    assert c.post("/api/voice", content=b"x" * 2_000_001).status_code == 413
    unpaired = make_client(paired=False, voice=FakeVoice())
    assert unpaired.post("/api/voice", content=b"x").status_code == 401
    assert c.post("/api/voice", content=b"").json() == {"text": "", "no_speech": True}
    assert unpaired.post("/api/speak", json={"text": "hi"}).status_code == 401


def test_speakable_strips_markdown_and_caps_length():
    assert speakable("**Playing** [Lo-fi](https://x.y) now — `ok`") == "Playing Lo-fi now — ok"
    assert speakable("- one\n- two") == "one two"
    out = speakable("This is a sentence. " * 60)
    assert len(out) <= 700 and out.endswith(".")


def test_chunks_first_sentence_alone_then_grouped():
    text = "Done. " + " ".join(f"Sentence number {i} is here." for i in range(8))
    parts = chunks(text)
    assert parts[0] == "Done."
    assert all(len(p) <= CHUNK for p in parts[1:])
    assert " ".join(parts) == speakable(text)
    assert chunks("") == [] and chunks("**") == []


def test_whisper_phantom_thank_you_is_dropped():
    assert clean_transcript("Thank you.") == ""
    assert clean_transcript(" thanks for watching!") == ""
    assert clean_transcript("What's the time in Mumbai? Thank you.") == "What's the time in Mumbai?"
    assert clean_transcript("Thank you for the help with the playlist") == "Thank you for the help with the playlist"
    assert clean_transcript("Play some lo-fi") == "Play some lo-fi"
