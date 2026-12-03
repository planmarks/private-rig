"""One password, kept as a salted hash. Run `python -m app.auth` to set it."""
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time

from . import config

_sessions: dict = {}
_fails: dict = {}
_lock = threading.Lock()
AGE = 7 * 24 * 3600


def _hash(pw, salt):
    return hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def set_password(pw):
    if len(pw) < 10:
        raise ValueError("Use at least 10 characters.")
    salt = os.urandom(16)
    data = {"salt": salt.hex(), "hash": _hash(pw, salt)}
    config.atomic_write(config.STATE / "auth.json", json.dumps(data))


def login(pw, who):
    """Return a session token, or None. Raises PermissionError after 5 wrong tries in 5 minutes."""
    now = time.time()
    with _lock:
        recent = [t for t in _fails.get(who, []) if now - t < 300]
        if len(recent) >= 5:
            raise PermissionError
        _fails[who] = recent + [now]  # counted first, so parallel guesses cannot slip through
    try:
        a = json.loads((config.STATE / "auth.json").read_text())
    except FileNotFoundError:
        return None
    if not hmac.compare_digest(_hash(pw[:500], bytes.fromhex(a["salt"])), a["hash"]):
        return None
    with _lock:
        _fails.pop(who, None)
        for t in [t for t, e in _sessions.items() if e < now]:
            del _sessions[t]
        token = secrets.token_urlsafe(32)
        _sessions[token] = now + AGE
    return token


def valid(token):
    return bool(token) and _sessions.get(token, 0) > time.time()


def logout(token):
    _sessions.pop(token, None)


if __name__ == "__main__":
    first = getpass.getpass(f"Choose a password for {' '.join(sys.argv[1:]) or 'the AI page'} (10+ characters): ")
    if first != getpass.getpass("Type it again: "):
        sys.exit("The passwords do not match.")
    try:
        set_password(first)
    except ValueError as e:
        sys.exit(str(e))
    print("Password saved.")
