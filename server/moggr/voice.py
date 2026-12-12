"""Speech in and out on the droplet: faster-whisper for STT, Kokoro for TTS.

Models load lazily (or via warm() at startup) so tests and the rest of the app never need them.
"""
import io
import logging
import os
import re
import threading
import time
import wave
from pathlib import Path

log = logging.getLogger("moggr.voice")
MAX_SPOKEN = 700  # characters; long answers stay on screen, only the start is read aloud
CHUNK = 160       # characters per synthesized piece; Kokoro runs ~2.4x real time on 4 vCPU
# Biases Whisper toward the names it hears most here (otherwise "Zoro" comes out as "Zorro").
VOCAB = "Zoro, Spotify, lo-fi, Mumbai, Bangalore."
KEYWORDS = ["Zoro", "Spotify", "lo-fi", "Mumbai", "Bangalore", "Bengaluru", "focus", "AQI", "Hermes"]
# Context for gpt-transcribe: who is speaking and about what, so their accent and desk words come out right.
STT_PROMPT = os.environ.get("MOGGR_STT_PROMPT") or ("Someone talking to the desk assistant Zoro. "
                                                    "Topics: music, cricket, AQI, weather, meetings, reminders, notes.")
HINT_WORDS = set(re.findall(r"[a-z]+", " ".join(KEYWORDS).lower() + " " + VOCAB.lower()))
OPENAI_STT = "https://api.openai.com/v1/audio/transcriptions"


# Phrases Whisper invents on silence or noise (a well-known quirk); never a real request on their own.
HALLUCINATIONS = {"thank you", "thank you so much", "thanks", "thanks for watching", "thank you for watching", "you",
                  "huh", "hmm", "mm", "uh", "um"}


def clean_transcript(text: str) -> str:
    """Drop Whisper's phantom 'thank you' when it's the whole transcript or tacked onto the end."""
    norm = lambda t: re.sub(r"[^a-z ]", "", t.lower()).strip()
    if norm(text) in HALLUCINATIONS:
        return ""
    words = re.findall(r"[a-z]+", text.lower())
    if len(words) >= 3 and set(words) <= HINT_WORDS:  # on silence the model "hears" our hint list (a lone "Focus." is real)
        return ""
    return re.sub(r"\s*(thank you|thanks for watching)[.!]?\s*$", "", text, flags=re.I).strip() or text


def speakable(text: str) -> str:
    """Strip markdown and links so TTS doesn't read symbols aloud; cap the length at a sentence."""
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)           # [label](url) -> label
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#>|~]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > MAX_SPOKEN:
        cut = t[:MAX_SPOKEN]
        end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = cut[: end + 1] if end > 0 else cut
    return t


# Chat-window habits that don't belong in a spoken answer: a greeting or opener at the start, an offer or sign-off.
FILLER_START = re.compile(r"^(?:(?:hey|hi|hello)(?: there)?(?: \w+)?[,!.]\s+|(?:sure|okay|ok|alright|got it|"
                          r"great question|of course|absolutely|let me check(?: that)?)[!.,]\s*)", re.I)
OFFER = re.compile(r"^(?:anything else\??|is there anything else\b.*|let me know if\b.*|want me to (?:do|help with) anything "
                   r"else\b.*|(?:how|what) (?:else )?can i (?:help|do for you)\b.*|need anything else\??|(?:have a (?:great|good|nice) (?:day|night|evening)|take care|bye|goodbye)\b.*)$", re.I)


class Sentences:
    """Turns Hermes's streamed text into speakable pieces the moment each sentence is complete.
    `limit`: speak at most that many sentences (the rest stays on screen). The last slot waits for the end, so a
    question Hermes ends with is always the one spoken; `more` then says whether anything was left unsaid."""
    def __init__(self, limit: int | None = None):
        self.buf, self.spoken = "", 0
        self.limit, self.count, self.held, self.trimmed, self.more = limit, 0, None, False, False

    def feed(self, delta: str) -> list[str]:
        self.buf += delta
        parts = []
        for p in re.split(r"(?<=[.!?])\s+|\n+", self.buf):
            # "Three facts: 1." is a list number, not a sentence end ("Standup at 10." is one): keep it with what follows
            if parts and re.search(r"(^|[:\n]\s*)\d{1,2}\.$", parts[-1]):
                parts[-1] += " " + p
            else:
                parts.append(p)
        self.buf = parts.pop()  # the unfinished sentence waits for more text
        if not parts and not self.spoken and (m := re.match(r"(.{15,60}?[,:;—])\s+(?=\S)", self.buf)):
            self.buf = self.buf[m.end():]  # the opening clause is complete: start talking before the sentence ends
            return self._pieces([self._clean(m[1])])
        return self._pieces(self._sentences(parts))

    def flush(self) -> list[str]:
        parts, self.buf = [self.buf], ""
        out = self._sentences(parts)
        if self.held:
            out.append(self.held)
        self.more = self.trimmed and not (self.held or "").endswith("?")
        self.held = None
        return self._pieces(out)

    def _clean(self, text: str) -> str:
        s = cut = speakable(text)
        while not self.spoken and not self.count and (m := FILLER_START.match(cut)):
            cut = cut[m.end():]  # "Sure! Hey Devesh, it's 32 degrees." -> "It's 32 degrees."
        return cut[:1].upper() + cut[1:] if cut != s else s

    def _sentences(self, parts: list[str]) -> list[str]:
        out = []
        for p in parts:
            s = self._clean(p)
            if not s or OFFER.match(s):
                continue
            self.count += 1
            if self.limit is None or self.count < self.limit:
                out.append(s)
            elif self.count == self.limit:
                self.held = s  # the last spoken slot: a question may still come
            else:
                self.trimmed = True
                if s.endswith("?"):
                    self.held = s  # Hermes asked something: that's what must be heard
        return out

    def _pieces(self, sentences: list[str]) -> list[str]:
        out = []
        for s in sentences:
            if not s or self.spoken >= MAX_SPOKEN:  # long answers stay on screen; only the start is read aloud
                continue
            if len(s) > CHUNK * 2:  # /api/speak's limit
                s = s[: CHUNK * 2].rsplit(" ", 1)[0]
            # The first piece decides how soon Zoro starts talking: speak a long opener in two parts.
            head = re.match(r"(.{15,60}?[,:;—])\s+(.+)", s) if not self.spoken and len(s) > 50 else None
            pieces = list(head.groups()) if head else [s]
            if not head and not self.spoken and len(s) > 90:  # no early comma: cut at a word before 60 chars
                cut = s.rfind(" ", 20, 60)
                pieces = [s[:cut], s[cut + 1:]] if cut > 0 else pieces
            self.spoken += len(s)
            out.extend(pieces)
        return out


# A wake turn the phone recorded itself starts with the wake phrase: "Hey Zoro, what time is it?"
# Also the fused way the owner says it, as STT writes it from his recordings: "Ezoro", "Hezoro", "Hezoral", "Azero".
WAKE_PHRASE = re.compile(r"^\W*(?:(?:hey|hi|hay|ok|okay|a|eh|he)\W+)?(?:h?[ae]y?)?(?:zoro|zorro|soro|sorro|sorrow|zero|zoral)\b\W*", re.I)


# A question that trails off ("can you tell me", "what happened between India and Pakistan in the...") was cut by a
# thinking pause, not finished: Zoro waits for the rest instead of answering half of it.
# Only words that leave a sentence hanging: "where my phone is?" and "what's it about?" are complete questions.
DANGLING = re.compile(r"(\.\.\.|…|\b(the|a|an|and|or|but|so|because|if|my|your|between|tell me|show me|give me)\W*)$",
                      re.I)


def unfinished(text: str) -> bool:
    return bool(DANGLING.search(text.strip()))


def strip_wake(text: str) -> str:
    return WAKE_PHRASE.sub("", text, count=1).strip()


async def transcribe_cloud(http, key: str, audio: bytes, timeout: float = 3.0, ctype: str = "audio/webm") -> str:
    """OpenAI gpt-transcribe: ~4x faster than Whisper on the droplet's CPU. Raises on any failure."""
    wav = ctype.startswith("audio/wav")
    r = await http.post(OPENAI_STT, headers={"Authorization": f"Bearer {key}"}, timeout=timeout,
                        data={"model": "gpt-transcribe", "languages[]": ["en"], "keywords[]": KEYWORDS, "prompt": STT_PROMPT},
                        files={"file": ("turn.wav" if wav else "turn.webm", audio, "audio/wav" if wav else "audio/webm")})
    r.raise_for_status()
    return clean_transcript(r.json().get("text", "").strip())


class Voice:
    def __init__(self, models_dir: Path, stt_model: str = "small.en", voice: str = "af_heart"):
        self.models = models_dir
        self.stt_model = stt_model
        self.voice = voice
        self._whisper = None
        self._kokoro = None
        self._lock = threading.Lock()      # one transcription at a time; the CPU has 4 cores
        self._tts_lock = threading.Lock()  # one synthesis at a time

    def _stt(self):
        if self._whisper is None:
            from faster_whisper import WhisperModel
            self._whisper = WhisperModel(self.stt_model, device="cpu", compute_type="int8",
                                         download_root=str(self.models / "whisper"))
        return self._whisper

    def _tts(self):
        if self._kokoro is None:
            from kokoro_onnx import Kokoro
            self._kokoro = Kokoro(str(self.models / "kokoro-v1.0.int8.onnx"), str(self.models / "voices-v1.0.bin"))
        return self._kokoro

    def warm(self) -> None:
        t = time.perf_counter()
        self._stt()
        self._tts()
        log.info("voice models ready in %.1fs", time.perf_counter() - t)

    def transcribe(self, audio: bytes) -> str:
        with self._lock:
            segments, _ = self._stt().transcribe(io.BytesIO(audio), language="en", beam_size=1, vad_filter=True,
                                                    initial_prompt=VOCAB, condition_on_previous_text=False)
            return clean_transcript(" ".join(s.text.strip() for s in segments).strip())

    def speak(self, text: str) -> bytes:
        """Synthesize one chunk of text to WAV bytes."""
        asked = time.perf_counter()
        with self._tts_lock:
            t = time.perf_counter()
            samples, rate = self._tts().create(text, voice=self.voice, speed=1.05, lang="en-us")
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
            log.info("tts wait=%dms synth=%dms chars=%d", (t - asked) * 1000, (time.perf_counter() - t) * 1000, len(text))
            return buf.getvalue()
