"""Search over the research reports Hermes saves after each research job (cron/output/<job>/<time>.md)."""
import math
import re
from pathlib import Path

from .jobs import PREFIX

CAP = 6000  # characters of each report returned; reports are usually 2-6 KB
STOP = set("the a an and or of for to in on at is it its was what which who did does do you your my me i "
           "about with that this from how much many say said find found research researched recommend "
           "recommended suggest suggested pick picked best".split())


def load(root: Path) -> list[dict]:
    """Research reports as {topic, date, text}, newest first. Other jobs and unreadable files are skipped."""
    out = []
    # ponytail: reads every file per call; fine for dozens of reports, add an index at hundreds
    for f in root.glob("*/*.md"):
        try:
            raw = f.read_text(errors="replace")
        except OSError:
            continue
        name = re.match(r"# Cron Job: (.*)", raw)
        body = raw.split("\n## Response", 1)
        if not name or not name[1].startswith(PREFIX) or len(body) < 2:
            continue
        date = re.search(r"\*\*Run Time:\*\* (.+)", raw)
        out.append({"topic": name[1][len(PREFIX):].strip(), "date": date[1] if date else "",
                    "text": body[1].strip()})
    return sorted(out, key=lambda r: r["date"], reverse=True)


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in STOP}


def rank(texts: list[str], query: str) -> list[int]:
    """Indexes of the texts containing any query word, best first; rarer words count more, ties keep input order."""
    bags = [words(t) for t in texts]
    scored = []
    for i, bag in enumerate(bags):
        score = sum(math.log(1 + len(bags) / sum(w in b for b in bags)) for w in words(query) if w in bag)
        if score > 0:
            scored.append((score, i))
    scored.sort(key=lambda s: s[0], reverse=True)  # stable
    return [i for _, i in scored]


def search(root: Path, query: str, limit: int = 3) -> dict:
    """Reports ranked by the query words they contain, rarer words counting more. Any word can match, not all.
    No match: every report's topic and date, so the caller can pick one or retry with other words."""
    reports = load(root)
    matches = [{**reports[i], "text": reports[i]["text"][:CAP]}
               for i in rank([r["topic"] + " " + r["text"] for r in reports], query)[:limit]]
    if matches:
        return {"matches": matches}
    return {"matches": [], "all_reports": [{"topic": r["topic"], "date": r["date"]} for r in reports[:50]]}
