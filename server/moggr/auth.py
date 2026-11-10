"""Device pairing: single-use pairing codes are swapped for an HMAC-signed device cookie."""
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

COOKIE = "moggr_device"
CODE_TTL = 15 * 60  # unused pairing links stop working after 15 minutes


class Auth:
    def __init__(self, secret: str, data_dir: Path):
        if len(secret) < 32:
            raise ValueError("MOGGR_SECRET must be at least 32 chars")
        self._key = secret.encode()
        self._codes = data_dir / "pair_codes.json"

    def sign(self, value: str) -> str:
        return hmac.new(self._key, value.encode(), hashlib.sha256).hexdigest()

    def verify(self, value: str, sig: str) -> bool:
        return hmac.compare_digest(self.sign(value), sig)

    def valid_token(self, token: str | None) -> bool:
        if not token or "." not in token:
            return False
        device_id, sig = token.split(".", 1)
        return self.verify(device_id, sig)

    def new_code(self) -> str:
        code = secrets.token_urlsafe(18)
        codes = self._load()
        codes[_h(code)] = time.time()
        self._save(codes)
        return code

    def redeem(self, code: str) -> str | None:
        """Returns a device token, or None if the code is unknown, used, or older than CODE_TTL."""
        codes = self._load()
        minted = codes.get(_h(code))
        if not isinstance(minted, float) or time.time() - minted > CODE_TTL:
            return None
        codes[_h(code)] = "used"
        self._save(codes)
        device_id = secrets.token_hex(8)
        return f"{device_id}.{self.sign(device_id)}"

    def _load(self) -> dict:
        return json.loads(self._codes.read_text()) if self._codes.exists() else {}

    def _save(self, codes: dict) -> None:
        tmp = self._codes.with_suffix(".tmp")
        tmp.write_text(json.dumps(codes))
        os.chmod(tmp, 0o600)
        tmp.replace(self._codes)


def _h(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()
