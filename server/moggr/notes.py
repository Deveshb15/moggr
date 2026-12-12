"""Voice notes ("Zoro, note that ..."): one JSON line per note in notes.jsonl, searchable later."""
import json
import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .reports import rank

TZ = ZoneInfo(os.environ.get("MOGGR_TZ") or "UTC")


def save(path: Path, text: str, clock=time.time) -> dict:
    text = " ".join(text.split())
    if not text:
        raise ValueError("empty note")
    note = {"at": datetime.fromtimestamp(clock(), TZ).strftime("%Y-%m-%d %H:%M"), "text": text}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(note, ensure_ascii=False) + "\n")
    return note


def load(path: Path) -> list[dict]:
    """Every note, newest first; unreadable lines are skipped."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def search(path: Path, query: str = "", limit: int = 20) -> list[dict]:
    """Notes matching any query word, best first; an empty query gives the newest notes."""
    notes = load(path)
    if not query.strip():
        return notes[:limit]
    return [notes[i] for i in rank([n.get("text", "") for n in notes], query)[:limit]]
