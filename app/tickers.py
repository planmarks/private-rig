"""Prices of stocks, currencies and crypto from Yahoo Finance. The service is free but unofficial, so it may change."""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode

from . import config
from .netguard import FetchError, fetch

SYMBOL = re.compile(r"[A-Z0-9^][A-Z0-9.^=&-]{0,19}")
BASE = "https://query1.finance.yahoo.com"
KINDS = {"EQUITY": "stock", "ETF": "fund", "MUTUALFUND": "fund", "INDEX": "index", "CURRENCY": "currency",
         "CRYPTOCURRENCY": "crypto", "FUTURE": "future"}
FRESH = 300  # seconds
_cache, _lock = {}, threading.Lock()


def _get(path, **q):
    try:
        return json.loads(fetch(BASE + path + "?" + urlencode(q), seconds=12)[0])
    except ValueError:
        raise FetchError("The price service did not answer properly.")


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def price(symbol):
    with _lock:
        old = _cache.get(symbol)
    if old and time.monotonic() - old[0] < FRESH:
        return old[1]
    try:
        meta = _get("/v8/finance/chart/" + quote(symbol, safe=""), range="1d", interval="1d")["chart"]["result"][0]["meta"]
        now, before = _num(meta.get("regularMarketPrice")), _num(meta.get("chartPreviousClose"))
        if now is None:
            raise FetchError("No price")
        out = {"price": now, "currency": str(meta.get("currency") or "")[:8],
               "digits": min(6, max(2, _num(meta.get("priceHint")) or 2)), "time": _num(meta.get("regularMarketTime")),
               "name": str(meta.get("shortName") or meta.get("longName") or symbol)[:60],
               "change": round(100 * (now - before) / before, 2) if before else None, "old": False}
    except (FetchError, KeyError, IndexError, TypeError, AttributeError):
        # keep showing the last price, and try again in a minute
        out = {**old[1], "old": True} if old else {"price": None}
        with _lock:
            _cache[symbol] = (time.monotonic() - FRESH + 60, out)
        return out
    with _lock:
        _cache[symbol] = (time.monotonic(), out)
    return out


def saved():
    return config.load()["tickers"]


def prices():
    mine = saved()
    if not mine:
        return []
    with ThreadPoolExecutor(5) as ex:
        return [{**p, **t} for t, p in zip(mine, ex.map(lambda t: price(t["symbol"]), mine))]


def find(text):
    """Find symbols by company name, symbol, or a currency pair such as EUR/USD."""
    text = text.strip()[:60]
    out = []
    pair = re.fullmatch(r"([A-Za-z]{3})\s*[/ -]?\s*([A-Za-z]{3})", text)
    if pair:
        a, b = pair[1].upper(), pair[2].upper()
        if price(f"{a}{b}=X")["price"] is not None:
            out.append({"symbol": f"{a}{b}=X", "name": f"{a}/{b}", "kind": "currency", "where": ""})
        text = f"{a}-{b}" if re.search(r"[/ -]", text) else text
    got = _get("/v1/finance/search", q=text, quotesCount=8, newsCount=0).get("quotes")
    for x in got if isinstance(got, list) else []:
        s = str(x.get("symbol", "")) if isinstance(x, dict) else ""
        if SYMBOL.fullmatch(s) and s not in [o["symbol"] for o in out] and x.get("quoteType") in KINDS:
            out.append({"symbol": s, "name": str(x.get("shortname") or x.get("longname") or s)[:60],
                        "kind": KINDS[x["quoteType"]], "where": str(x.get("exchDisp") or "")[:30]})
    return out[:8]
