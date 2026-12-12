"""Routes a voice turn the fast lane didn't take: straight to Hermes (with a spoken acknowledgement), answered by a fast
model, ignored as background talk, or "Sorry?".

Code decides first (the guard): anything about the owner, anything current, anything that does something goes to Hermes,
which has the memory and the tools. Only the rest reaches the fast model, and code checks what it says. When in doubt,
Hermes. (A realtime model that decided all this itself answered "Truly right now." to "What's the AQI right now?".)
"""
import logging
import re
import time
from pathlib import Path

import httpx

log = logging.getLogger("moggr")

MODEL = "claude-haiku-5-5"
TIMEOUT = 2.0  # seconds; slower than that and Hermes answers instead
CATEGORIES = {"greeting", "thanks", "maths", "conversion", "general"}
MEMORY_CAP = 2000  # characters per memory file in the router's prompt

# What Zoro says the moment a request goes to Hermes: names the job, never "let me think". Pre-synthesized (app.ACKS).
ACKS = {"aqi": "Checking the AQI.", "weather": "Checking the weather.", "score": "Checking the score.",
        "calendar": "Checking your calendar.", "reminder": "Setting that up.", "notes": "Checking your notes.",
        "memory": "Let me look back.", "music": "Finding that.", "news": "Checking the latest.",
        "search": "Looking that up.", "generic": "Checking.",
        "research": ""}  # Hermes's own fixed line ("On it. I'll get back to you ...") is the acknowledgement

# Word-boundary guards, checked in order: the first match names the acknowledgement.
GUARDS = [
    ("research", r"\b(research|compare|comparison|deep dive|report on|look into)\b"),
    ("aqi", r"\b(aqi|air quality|pollution|smog)\b"),
    ("weather", r"\b(weather|forecast|rain(ing)?|temperature|humid(ity)?|degrees)\b"),
    ("score", r"\b(score|wickets?|innings|cricket|match|won|winning|lost)\b"),
    ("calendar", r"\b(calendar|meetings?|schedule|appointments?|events?)\b"),
    ("reminder", r"\b(remind(er)?s?|alarm|wake me)\b"),
    ("notes", r"\b(notes?|jot|write (that|this|it) down)\b"),
    ("memory", r"\b(remember|told you|did i|have i|i said|what was the|last time)\b"),
    ("music", r"\b(songs?|music|playlist|album|artist|spotify|track)\b"),
    ("news", r"\b(news|headlines?|latest|happening|price|prices|cost|stocks?|bitcoin|sensex|nifty)\b"),
    ("search", r"\b(search|look up|google|find out|who is|what's new)\b"),
    # anything about the owner, anything time-bound, anything that acts: Hermes, with a plain "Checking."
    ("generic", r"\b(my|mine|i'm|i am|i have|today|tonight|tomorrow|yesterday|this (week|month|year)|last night|now|"
                r"currently|still|send|message|text|email|call|book|order|buy|add|delete|remove|cancel|create|turn "
                r"(on|off)|set up|share|post|publish|research|telegram)\b"),
]
GUARD_RES = [(k, re.compile(p)) for k, p in GUARDS]

SYSTEM = """You route one spoken request for Zoro, a voice assistant on its owner's desk. Reply with exactly one line:
SELF <category> <reply>  — ONLY for these categories: greeting, thanks, maths, conversion, general (timeless general
  knowledge, definitions, a joke, a name or idea suggestion). <reply> is what Zoro says aloud: one short sentence,
  two at most. No greeting, no name, no follow-up question, no offer.
HERMES <key>  — anything about the owner (their life, plans, memory, files), anything current or that changes, any action,
  or anything you are unsure about. <key> is one of: aqi weather score calendar reminder notes memory music news
  search research generic.
UNCLEAR  — the transcript is garbled, cut off or makes no sense.
IGNORE  — only when marked FOLLOW-UP: it is TV, a song, or people talking to each other, not a request to Zoro.
Prefer HERMES over SELF whenever in doubt. Output only that one line."""

DATE_WORDS = re.compile(r"\b(today|tonight|tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                        r"january|february|march|april|june|july|august|september|october|november|december|20\d\d)\b", re.I)
NUMBER_WORDS = re.compile(r"\d|\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|"
                          r"forty|fifty|hundred|thousand|lakh|crore|million|half|quarter|percent)\b", re.I)


def guard(text: str) -> str | None:
    """The acknowledgement key when code alone knows this belongs to Hermes, else None."""
    t = text.lower()
    for key, rx in GUARD_RES:
        if rx.search(t):
            return key
    return None


def parse(line: str, text: str, follow_up: bool) -> tuple:
    """The model's line as a validated route: ("SELF", category, reply) | ("HERMES", key) | ("UNCLEAR",) | ("IGNORE",).
    Anything malformed or suspicious becomes ("HERMES", "generic")."""
    line = line.strip().splitlines()[0].strip() if line.strip() else ""
    if line == "IGNORE":
        return ("IGNORE",) if follow_up else ("UNCLEAR",)
    if line == "UNCLEAR":
        return ("UNCLEAR",)
    if m := re.fullmatch(r"HERMES (\w+)", line):
        return ("HERMES", m[1] if m[1] in ACKS else "generic")
    if m := re.fullmatch(r"SELF (\w+) (.+)", line):
        cat, reply = m[1], m[2].strip()
        sentences = len(re.findall(r"[.!?](\s|$)", reply))
        if cat not in CATEGORIES or not reply or sentences > 2:
            return ("HERMES", "generic")
        digits = bool(re.search(r"\d", reply)) or bool(DATE_WORDS.search(reply))
        if digits and not (cat in ("maths", "conversion") and NUMBER_WORDS.search(text)):
            return ("HERMES", "generic")  # a number the question didn't give: likely current or invented
        return ("SELF", cat, reply)
    return ("HERMES", "generic")


async def route(http: httpx.AsyncClient, key: str, text: str, *, follow_up: bool, recent: list[str], memory: str) -> tuple:
    """Ask the fast model where this goes. Any failure or slowness: Hermes."""
    if not key:
        return ("HERMES", "generic")
    context = ""
    if memory:
        context += "What Zoro knows about its owner (for tone only; personal questions still go to HERMES):\n" + memory + "\n\n"
    if recent:
        context += "This conversation so far:\n" + "\n".join(recent) + "\n\n"
    body = {"model": MODEL, "max_tokens": 80, "thinking": {"type": "disabled"},
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": f"{context}{'FOLLOW-UP ' if follow_up else ''}Transcript: {text}"}]}
    t = time.perf_counter()
    try:
        r = await http.post("https://api.anthropic.com/v1/messages", json=body, timeout=TIMEOUT,
                            headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        r.raise_for_status()
        line = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    except (httpx.HTTPError, ValueError) as e:
        log.warning("router failed after %dms: %s", (time.perf_counter() - t) * 1000, type(e).__name__)
        return ("HERMES", "generic")
    return parse(line, text, follow_up)


def memory_text(home: str | None) -> str:
    """Hermes's saved memory (read-only), capped; empty when there is none."""
    if not home:
        return ""
    parts = []
    for name in ("USER.md", "MEMORY.md"):
        try:
            text = (Path(home) / "memories" / name).read_text(errors="replace").strip()
        except OSError:
            continue
        if text:
            parts.append(text[:MEMORY_CAP])
    return "\n".join(parts)
