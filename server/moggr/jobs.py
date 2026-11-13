"""Tells the deck when a research job's report has reached Telegram (or failed), from Hermes' cron records."""
import asyncio
import json
import logging
from pathlib import Path

log = logging.getLogger("moggr")
PREFIX = "research:"


def changes(seen: dict[str, str], jobs: list[dict]) -> list[tuple[str, str]]:
    """New finished research runs as (outcome, topic), outcome "sent" or "failed"; updates `seen` (job id -> run time).
    A run whose delivery isn't confirmed yet is left unseen, so a later poll can still announce it."""
    out = []
    for j in jobs:
        name, at = str(j.get("name") or ""), j.get("last_run_at")
        if not name.startswith(PREFIX) or not at or seen.get(j.get("id")) == at:
            continue
        status = j.get("last_status")
        if status == "ok" and j.get("last_delivery_unverified"):
            continue  # Hermes hasn't confirmed the Telegram send yet
        if status == "ok" and not j.get("last_delivery_error"):
            out.append(("sent", name[len(PREFIX):].strip()))
        elif status:  # an engine failure or a failed delivery
            out.append(("failed", name[len(PREFIX):].strip()))
        else:
            continue  # still running
        seen[j.get("id")] = at
    return out


def read_jobs(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    return data.get("jobs", []) if isinstance(data, dict) else data


async def watch(path: Path, announce, every: float = 30) -> None:
    """Polls Hermes' jobs file; announce(outcome, topic) for each finished research run. Old runs are never replayed."""
    seen: dict[str, str] | None = None
    broken = False
    while True:
        try:
            jobs = read_jobs(path)
            broken = False
            if seen is None:  # first read: everything already finished is old news
                seen = {}
                changes(seen, jobs)
            else:
                for outcome, topic in changes(seen, jobs):
                    announce(outcome, topic)
        except (OSError, ValueError, AttributeError) as e:  # missing, mid-write or reshaped by a Hermes upgrade
            if not broken:
                log.warning("research watcher can't read %s (%s)", path, type(e).__name__)
            broken = True
        await asyncio.sleep(every)
