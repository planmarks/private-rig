"""Prices of stocks, currencies, crypto and metals from Yahoo Finance. The service is free but unofficial, so it may change."""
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
# metals: the nearest futures price in US dollars (Yahoo has no spot price for them). Words to find them by, also Estonian.
METALS = [
    {"symbol": "GC=F", "name": "Gold (troy oz)", "words": ["gold", "kuld", "xau"]},
    {"symbol": "SI=F", "name": "Silver (troy oz)", "words": ["silver", "hõbe", "hobe", "xag"]},
    {"symbol": "PL=F", "name": "Platinum (troy oz)", "words": ["platinum", "plaatina", "xpt"]},
    {"symbol": "PA=F", "name": "Palladium (troy oz)", "words": ["palladium", "pallaadium", "xpd"]},
    {"symbol": "HG=F", "name": "Copper (pound)", "words": ["copper", "vask"]},
]
ALL_METALS = {"metal", "metals", "precious metals", "metallid", "väärismetallid"}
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
    low = text.lower()
    words = set(re.findall(r"[a-zõäöü]+", low))  # "gold price", "XAU/USD" and "xauusd" find gold; "Goldman" does not
    out = [{"symbol": m["symbol"], "name": m["name"], "kind": "metal", "where": "futures, USD"} for m in METALS
           if low in ALL_METALS or any(w in words or w + "usd" in words for w in m["words"])]
    if low in ALL_METALS:
        return out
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


SPANS = {"1mo": "1d", "6mo": "1d", "1y": "1d", "5y": "1wk"}
_past = {}


def history(symbol, span="1y"):
    """Closing prices: {"currency", "points": [[YYYY-MM-DD, close], ...]}. Kept for an hour."""
    from datetime import datetime, timezone
    key = (symbol, span)
    with _lock:
        old = _past.get(key)
    if old and time.monotonic() - old[0] < 3600:
        return old[1]
    try:
        r = _get("/v8/finance/chart/" + quote(symbol, safe=""), range=span, interval=SPANS[span])["chart"]["result"][0]
        closes = r["indicators"]["quote"][0]["close"]
        pts = {}
        for t, v in zip(r.get("timestamp") or [], closes):
            if _num(t) is not None and _num(v) is not None:
                pts[datetime.fromtimestamp(t, timezone.utc).date().isoformat()] = v  # the last one of a day counts
        out = {"currency": str(r["meta"].get("currency") or "")[:8], "points": sorted(pts.items())}
    except (FetchError, KeyError, IndexError, TypeError, AttributeError):
        return old[1] if old else {"currency": "", "points": []}
    with _lock:
        if len(_past) > 300:
            _past.clear()
        _past[key] = (time.monotonic(), out)
    return out
