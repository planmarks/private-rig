"""Runs user-scanner for one email: at which sites does it have an account? Started by check.py with user-scanner's own Python.

Used instead of its command line because three kinds of its site checks are left out here:
- "loud" ones, which send a message or a password reset to the person (user-scanner's own list),
- those that pose as a Chrome browser to get past a site's bot protection,
- adult sites.
Usage: emailscan.py EMAIL OUT.json
"""
import asyncio
import json
import re
import sys
from pathlib import Path

POSE = re.compile(r"impersonate|curl_cffi")
AT_ONCE, SECONDS = 15, 40


def modules(helpers):
    """(the site checks to run, how many were left out)"""
    use, out = [], 0
    for name, folder in helpers.load_categories(is_email=True, no_nsfw=True).items():
        for m in helpers.load_modules(folder):
            posing = POSE.search(Path(m.__file__).read_text(encoding="utf-8", errors="replace"))
            if posing or helpers.is_loud(helpers.get_site_name(m), is_email=True) or helpers.is_loud(m.__name__, is_email=True):
                out += 1
            else:
                use.append(m)
    return use, out


async def scan(email, engine, helpers, pool):
    use, left_out = modules(helpers)
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(m):
        async with gate:
            try:
                r = (await asyncio.wait_for(engine.check(m, email), SECONDS)).to_dict()
                return {"site": str(r.get("site_name") or m.__name__), "url": str(r.get("url") or ""), "status": str(r.get("status") or "")}
            except Exception as e:  # one broken site check must not stop the others
                return {"site": m.__name__, "url": "", "status": "Error", "why": type(e).__name__}
    with pool():
        return {"left_out": left_out, "sites": list(await asyncio.gather(*map(one, use)))}


if __name__ == "__main__":
    from user_scanner.core import engine, helpers
    from user_scanner.core.orchestrator import _ensure_client_pool
    got = asyncio.run(scan(sys.argv[1], engine, helpers, _ensure_client_pool))
    Path(sys.argv[2]).write_text(json.dumps(got), encoding="utf-8")
