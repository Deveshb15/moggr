"""Mint a single-use pairing link: `python -m moggr.pair` (reads MOGGR_SECRET, MOGGR_DATA, MOGGR_PUBLIC_URL)."""
import os
from pathlib import Path

from .auth import Auth

if __name__ == "__main__":
    data = Path(os.environ.get("MOGGR_DATA", "data"))
    data.mkdir(parents=True, exist_ok=True)
    code = Auth(os.environ["MOGGR_SECRET"], data).new_code()
    print(f"{os.environ.get('MOGGR_PUBLIC_URL', 'http://localhost:8000').rstrip('/')}/pair?code={code}")
