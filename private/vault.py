"""The password vault: a list of passwords, locked with its own password.

The file is encrypted (scrypt and AES-GCM). Without the vault password nobody can read it, including this program and
your backups. The key is kept in memory only while the vault is open, and it locks by itself after a while.
Nothing here is shown to Ask, and passwords never leave the computer: the leak check sends only 5 letters of a fingerprint.
"""
import base64
import json
import os
import threading
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import files

IDLE = 15 * 60  # seconds without use before it locks
N, R, P = 2**15, 8, 1
_open: dict = {}  # key, time
_lock = threading.Lock()
_tries = {"n": 0, "until": 0.0}


def path():
    return files.ROOT / "me" / ".password-vault"


def _key(password, salt, n=N, r=R, p=P):
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode())


def _write(key, salt, entries):
    nonce = os.urandom(12)
    data = AESGCM(key).encrypt(nonce, json.dumps({"entries": entries}, ensure_ascii=False).encode(), b"local-ai-vault-1")
    raw = json.dumps({"v": 1, "kdf": "scrypt", "n": N, "r": R, "p": P, "salt": base64.b64encode(salt).decode(),
                      "nonce": base64.b64encode(nonce).decode(), "data": base64.b64encode(data).decode()})
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = files._temp(p.parent)
    try:
        with files.open_new(tmp) as f:
            f.write(raw.encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _read(password):
    d = json.loads(path().read_text(encoding="utf-8"))
    salt = base64.b64decode(d["salt"])
    key = _key(password, salt, d["n"], d["r"], d["p"])
    plain = AESGCM(key).decrypt(base64.b64decode(d["nonce"]), base64.b64decode(d["data"]), b"local-ai-vault-1")
    return key, salt, json.loads(plain)["entries"]


def _strong(password):
    if len(password) < 10:
        raise files.Bad("Use at least 10 characters for the vault password.")


def state():
    with _lock:
        if _open and time.time() - _open["time"] > IDLE:
            _open.clear()
        return {"exists": path().is_file(), "open": bool(_open), "idle_minutes": IDLE // 60}


def create(password):
    _strong(password)
    with _lock:
        if path().is_file():
            raise files.Bad("There is a vault already.")
        salt = os.urandom(16)
        key = _key(password, salt)
        _write(key, salt, [])
        _open.update(key=key, salt=salt, time=time.time())
    return []


def unlock(password):
    with _lock:
        if time.time() < _tries["until"]:
            raise files.Bad(f"Too many wrong tries. Wait {int(_tries['until'] - time.time()) + 1} seconds.")
        if not path().is_file():
            raise files.Bad("There is no vault yet.")
        try:
            key, salt, entries = _read(password)
        except (InvalidTag, ValueError, KeyError):
            _tries["n"] += 1
            if _tries["n"] >= 5:
                _tries.update(n=0, until=time.time() + 60)
            raise files.Bad("Wrong vault password.")
        _tries["n"] = 0
        _open.update(key=key, salt=salt, time=time.time())
        return entries


def _need():
    if not _open or time.time() - _open["time"] > IDLE:
        _open.clear()
        raise files.Bad("The vault is locked. Unlock it first.")
    _open["time"] = time.time()


def clean(entries):
    out = []
    for e in entries[:1000]:
        where, pw = " ".join(str(e.get("where", "")).split())[:200], str(e.get("password", ""))[:500]
        if where or pw:
            out.append({"where": where, "password": pw})
    return out


def entries():
    """The open vault's entries. For the leak check."""
    with _lock:
        _need()
        key = _open["key"]
    d = json.loads(path().read_text(encoding="utf-8"))
    return json.loads(AESGCM(key).decrypt(base64.b64decode(d["nonce"]), base64.b64decode(d["data"]), b"local-ai-vault-1"))["entries"]


def save(new):
    new = clean(new)
    with _lock:
        _need()
        _write(_open["key"], _open["salt"], new)
    return new


def change(old, new):
    _strong(new)
    with _lock:
        try:
            _, _, items = _read(old)
        except (InvalidTag, ValueError, KeyError):
            raise files.Bad("The old vault password is wrong.")
        salt = os.urandom(16)
        key = _key(new, salt)
        _write(key, salt, items)
        _open.update(key=key, salt=salt, time=time.time())


def lock():
    with _lock:
        _open.clear()
