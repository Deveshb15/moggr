"""Speech in and out on the droplet: faster-whisper for STT, Kokoro for TTS.

Models load lazily (or via warm() at startup) so tests and the rest of the app never need them.
"""
import io
import logging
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
KEYWORDS = ["Zoro", "Spotify", "lo-fi", "Mumbai", "Bangalore", "dashboard", "focus"]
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


class Sentences:
    """Turns Hermes's streamed text into speakable pieces the moment each sentence is complete."""
    def __init__(self):
        self.buf, self.spoken = "", 0

    def feed(self, delta: str) -> list[str]:
        self.buf += delta
        parts = re.split(r"(?<=[^\d\s][.!?])\s+|\n+", self.buf)  # not after "1." in a numbered list
        self.buf = parts.pop()  # the unfinished sentence waits for more text
        return self._emit(parts)

    def flush(self) -> list[str]:
        parts, self.buf = [self.buf], ""
        return self._emit(parts)

    def _emit(self, parts: list[str]) -> list[str]:
        out = []
        for p in parts:
            s = speakable(p)
            if not s or self.spoken >= MAX_SPOKEN:  # long answers stay on screen; only the start is read aloud
                continue
            if len(s) > CHUNK * 2:  # /api/speak's limit
                s = s[: CHUNK * 2].rsplit(" ", 1)[0]
            # The first piece decides how soon Zoro starts talking: speak a long opener in two parts.
            head = re.match(r"(.{15,60}?[,:;—])\s+(.+)", s) if not self.spoken and len(s) > 50 else None
            self.spoken += len(s)
            out.extend(head.groups() if head else [s])
        return out


async def transcribe_cloud(http, key: str, audio: bytes, timeout: float = 3.0) -> str:
    """OpenAI gpt-transcribe: ~4x faster than Whisper on the droplet's CPU. Raises on any failure."""
    t = time.perf_counter()
    r = await http.post(OPENAI_STT, headers={"Authorization": f"Bearer {key}"}, timeout=timeout,
                        data={"model": "gpt-transcribe", "languages[]": ["en"], "keywords[]": KEYWORDS},
                        files={"file": ("turn.webm", audio, "audio/webm")})
    r.raise_for_status()
    text = clean_transcript(r.json().get("text", "").strip())
    log.info("stt cloud %.2fs: %r", time.perf_counter() - t, text[:80])
    return text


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
            t = time.perf_counter()
            segments, _ = self._stt().transcribe(io.BytesIO(audio), language="en", beam_size=1, vad_filter=True,
                                                    initial_prompt=VOCAB, condition_on_previous_text=False)
            text = clean_transcript(" ".join(s.text.strip() for s in segments).strip())
            log.info("stt %.2fs: %r", time.perf_counter() - t, text[:80])
            return text

    def speak(self, text: str) -> bytes:
        """Synthesize one chunk of text to WAV bytes."""
        with self._tts_lock:
            t = time.perf_counter()
            samples, rate = self._tts().create(text, voice=self.voice, speed=1.05, lang="en-us")
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
            log.info("tts %.2fs for %d chars", time.perf_counter() - t, len(text))
            return buf.getvalue()
