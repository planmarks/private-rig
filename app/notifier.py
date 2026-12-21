"""The desktop notifier: shows normal Ubuntu notifications for Chat and My Space, also when the browser is closed.

It runs in your own desktop session (system/local-ai-notify.service) with the system's Python and nothing else. It only
asks this computer: Chat for finished answers, news, Geonews and downloads, and My Space for reminders. Each has its own
key, which only you and that program can read, so Chat still cannot see My Space."""
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

KEYS = Path(os.environ.get("LOCALAI_NOTIFY_KEYS", "/etc/local-ai-notify"))
STATE = Path(os.environ.get("STATE_DIRECTORY") or Path.home() / ".local" / "state" / "local-ai-notify")
CHAT = os.environ.get("LOCALAI_CHAT", "http://127.0.0.1:8080")
SPACE = os.environ.get("LOCALAI_SPACE", "http://127.0.0.1:8081")
EVERY, SPACE_EVERY = 10, 30  # seconds
MANY = 3  # more at once become one notification
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # never through a proxy


def ask(base, path, key):
    """The program's answer, or None when it is off or does not answer well."""
    try:
        with _open(urllib.request.Request(base + path, headers={"x-notify-key": key}), timeout=15) as r:
            d = json.loads(r.read(1_000_000))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def show(title, text, url):
    """One notification. A click opens the page."""
    cmd = ["notify-send", "--app-name=Local AI", "--icon=dialog-information", "--action=default=Open", "--",
           str(title)[:200], html.escape(str(text)[:300])]

    def run():  # notify-send waits for the click, so each has its own thread
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=6 * 3600)
        except (OSError, subprocess.TimeoutExpired):
            return
        if r.stdout.strip() == "default":  # on its own, so the browser does not end when this program does
            subprocess.run(["systemd-run", "--user", "--collect", "--quiet", "xdg-open", url], capture_output=True, timeout=30)
    threading.Thread(target=run, daemon=True).start()


def chat(key, at):
    """Shows what Chat finished. at: where the last question ended. Returns where this one did."""
    d = ask(CHAT, f"/api/desktop?boot={at.get('boot', '')}&after={at.get('last', 0)}", key)
    if d is None or not re.fullmatch(r"[0-9a-f]{16}", str(d.get("boot"))):
        return at
    items = d.get("items") or []
    if len(items) > MANY:
        show(f"{len(items)} things are finished", "Open Local AI Chat to see them.", "http://localhost:8080/")
    else:
        for x in items:
            show(x.get("title", ""), "Local AI Chat", "http://localhost:8080/")
    return {"boot": d["boot"], "last": int(d.get("last") or 0)}


def space(key, shown):
    """Shows My Space's reminders that were not shown yet. Returns all that were shown."""
    d = ask(SPACE, "/api/desktop", key)
    if d is None:
        return shown
    fresh = [x for x in d.get("items") or [] if x.get("key") and x["key"] not in shown]
    if len(fresh) > MANY:
        show(f"{len(fresh)} things are waiting in My Space", "Open My Space to see them.", "http://localhost:8081/")
    else:
        for x in fresh:
            tab = x.get("tab", "")
            show(x.get("title", ""), "My Space", "http://localhost:8081/" + (f"#tab={tab}" if re.fullmatch(r"[a-z]{1,20}", str(tab)) else ""))
    return (shown + [x["key"] for x in fresh])[-500:]


def load():
    try:
        d = json.loads((STATE / "shown.json").read_text())
        return [str(x) for x in d] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def save(shown):
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        tmp = STATE / "shown.tmp"
        tmp.write_text(json.dumps(shown))
        os.replace(tmp, STATE / "shown.json")
    except OSError:
        pass  # they may show once more after a restart


def main():
    try:
        keys = {n: (KEYS / f"{n}.key").read_text().strip() for n in ("chat", "space")}
    except OSError:
        print("No keys for this account; nothing to show.")
        return 0  # another account on this computer
    at, shown, last = {}, load(), 0.0
    while True:
        at = chat(keys["chat"], at)
        if time.monotonic() - last >= SPACE_EVERY or not last:
            last = time.monotonic()
            now = space(keys["space"], shown)
            if now != shown:
                shown = now
                save(shown)
        time.sleep(EVERY)


if __name__ == "__main__":
    sys.exit(main())
