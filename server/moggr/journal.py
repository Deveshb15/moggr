"""The desk journal: exchanges Hermes didn't answer (fast-lane commands, the router's own answers, song ID), kept on disk
until Hermes has seen them, so Hermes's memory stays complete across restarts and long runs of desk-only turns.

One JSONL file: {"id", "line"} entries and {"delivered": [ids]} marks. Delivery is at least once: an entry is marked
only after a Hermes turn that carried it finished without error.
"""
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("moggr")


class Journal:
    def __init__(self, path: Path):
        self.path = path
        self.entries: dict[str, str] = {}  # id -> line, undelivered only, oldest first
        try:
            lines = path.read_text().splitlines()
        except OSError:
            lines = []
        for raw in lines:
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue  # a torn last line from a crash
            if "delivered" in rec:
                for i in rec["delivered"]:
                    self.entries.pop(i, None)
            elif "id" in rec:
                self.entries[rec["id"]] = rec["line"]
        self._rewrite()  # drop what's delivered: the file only ever holds what Hermes hasn't seen

    def _rewrite(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps({"id": i, "line": l}) + "\n" for i, l in self.entries.items()))
            tmp.replace(self.path)
        except OSError:
            log.exception("journal rewrite failed")

    def _append(self, rec: dict):
        try:
            with open(self.path, "a") as f:
                f.write(json.dumps(rec) + "\n")
        except OSError:
            log.exception("journal write failed")  # still held in memory for this run

    def add(self, line: str) -> str:
        i = str(time.time_ns())
        self.entries[i] = line
        self._append({"id": i, "line": line})
        return i

    def pending(self, limit: int | None = None) -> list[tuple[str, str]]:
        items = list(self.entries.items())
        return items[-limit:] if limit else items

    def mark(self, ids: list[str]):
        ids = [i for i in ids if i in self.entries]
        if not ids:
            return
        for i in ids:
            del self.entries[i]
        self._append({"delivered": ids})
