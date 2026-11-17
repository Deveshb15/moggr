"""The reports Hermes saves after each background task (cron/output/<job id>/<time>.md): search, and the line the
deck reads aloud when one finishes."""
import math
import re
from pathlib import Path

from .jobs import topic

CAP = 6000  # characters of each report returned; reports are usually 2-6 KB
STOP = set("the a an and or of for to in on at is it its was what which who did does do you your my me i "
           "about with that this from how much many say said find found research researched recommend "
           "recommended suggest suggested pick picked best".split())


def load(root: Path) -> list[dict]:
    """Task reports as {topic, date, text}, newest first. Other jobs and unreadable files are skipped."""
    out = []
    # ponytail: reads every file per call; fine for dozens of reports, add an index at hundreds
    for f in root.glob("*/*.md"):
        try:
            raw = f.read_text(errors="replace")
        except OSError:
            continue
        name = re.match(r"# Cron Job: (.*)", raw)
        body = raw.split("\n## Response", 1)
        what = topic(name[1]) if name else None
        if what is None or len(body) < 2:
            continue
        date = re.search(r"\*\*Run Time:\*\* (.+)", raw)
        out.append({"topic": what, "date": date[1] if date else "",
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


def latest(root: Path, job_id: str) -> str:
    """The newest report's response text for one job, or "" when there is none."""
    files = sorted((root / job_id).glob("*.md")) if re.fullmatch(r"[A-Za-z0-9_-]+", job_id) else []
    for f in reversed(files):
        try:
            body = f.read_text(errors="replace").split("\n## Response", 1)
        except OSError:
            continue
        if len(body) == 2:
            return body[1].strip()
    return ""


def summary(text: str, limit: int = 160) -> str:
    """The first line of a report, as one plain sentence for the deck to read aloud."""
    line = next((l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("#", "---", "|"))), "")
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)  # [text](url) -> text
    line = re.sub(r"^(?:(?:[>*+-]|\d+[.)])\s+)+|[*_`]", "", line).strip()  # list markers, not a leading count
    first = re.match(r"(.+?[.!?])(\s|$)", line)
    line = first[1] if first else line
    return line if len(line) <= limit else line[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
