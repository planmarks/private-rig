"""Markets: what you own, on which platform, and what it is worth.

Holdings sit in a hidden file in About me; a readable note, Investments.md, is made from them for you and for Ask.
My Space has no internet, so prices come from the online check helper. Only symbols (such as AAPL or BTC-USD) go to it,
never amounts, platforms or totals. Values are worked out here.
A crypto wallet is read by its public address alone, also through the helper.
"""
import csv
import io
import json
import re
import secrets
import time
from datetime import date

from . import business as biz
from . import files

FILE, NOTE = ".portfolio.json", "Investments.md"
MOST = 500  # holdings
KINDS = ("stock", "fund", "crypto", "metal", "currency", "index", "future", "cash", "other")
SYMBOL = re.compile(r"[A-Z0-9^][A-Z0-9.^=&-]{0,19}")
CURRENCY = re.compile(r"[A-Z]{3}")
# Yahoo gives London prices in pence, Johannesburg in cents and Tel Aviv in agorot
MINOR = {"GBp": ("GBP", 100), "GBX": ("GBP", 100), "ZAc": ("ZAR", 100), "ILA": ("ILS", 100)}
FIAT = set("""EUR USD GBP CHF SEK NOK DKK PLN CZK HUF JPY CNY CAD AUD NZD HKD SGD INR KRW TRY ZAR ILS MXN BRL UAH RON BGN ISK""".split())
CRYPTO = set("""BTC ETH SOL XRP ADA DOGE DOT LTC BNB AVAX LINK MATIC POL TRX TON SHIB XLM ATOM UNI BCH ETC XMR NEAR APT ARB OP
SUI USDT USDC DAI ALGO FIL ICP HBAR VET AAVE MKR PEPE KAS INJ RNDR GRT SAND MANA EGLD XTZ EOS""".split())
STALE = 24 * 3600  # older prices are shown as old
# Yahoo's symbol where the plain one is taken by another coin (ARB-USD is not Arbitrum) or missing
YAHOO = {"APT": "APT21794-USD", "ARB": "ARB11841-USD", "UNI": "UNI7083-USD", "SUI": "SUI20947-USD", "PEPE": "PEPE24478-USD",
         "POL": "POL28321-USD", "MATIC": "POL28321-USD", "GRT": "GRT6719-USD", "TON": "TON11419-USD", "RNDR": "RENDER-USD"}
WALLETS = 50
WALLET_AGE = 12 * 3600  # wallets are read again after this, when Markets is opened
# how an address looks on each blockchain (the same rules as the check helper's)
ADDRESS = [("evm", re.compile(r"0x[0-9a-fA-F]{40}")), ("aptos", re.compile(r"0x[0-9a-fA-F]{1,64}")),
           ("bitcoin", re.compile(r"(bc1[02-9ac-hj-np-z]{11,71})|[13][1-9A-HJ-NP-Za-km-z]{24,34}")),
           ("tron", re.compile(r"T[1-9A-HJ-NP-Za-km-z]{33}")), ("solana", re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}"))]
CHAIN_NAMES = {"evm": "Ethereum, BNB Chain, Arbitrum, Optimism, Base, Polygon, Avalanche", "bitcoin": "Bitcoin", "aptos": "Aptos",
               "solana": "Solana", "tron": "Tron"}


def _folder():
    return biz._dir(files.ROOT / "me")


def data():
    d = biz._load(_folder() / FILE, {})
    d = d if isinstance(d, dict) else {}
    d["base"] = d.get("base") if isinstance(d.get("base"), str) and CURRENCY.fullmatch(d["base"]) else "EUR"
    d["holdings"] = [h for h in d.get("holdings", []) if isinstance(h, dict) and h.get("id")]
    for k in ("prices", "history"):
        d.setdefault(k, {} if k == "prices" else [])
    d.setdefault("log", [])
    d["wallets"] = [w for w in d.get("wallets", []) if isinstance(w, dict) and w.get("id")]
    return d


def holdings():
    return data()["holdings"]


def platforms():
    return sorted({h["platform"] for h in holdings() if h["platform"]}, key=str.lower)


def number(v, what="Amount", empty=None):
    """'1 234,56', '1,234.56', '0.5' or 2 as a number. empty is returned for nothing."""
    if isinstance(v, bool):
        raise files.Bad(f"{what} must be a number.")
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.,'\-]", "", str(v or "").replace("−", "-"))
    if not re.search(r"\d", s):
        if empty is not None or not str(v or "").strip():
            return empty
        raise files.Bad(f"{what} must be a number.")
    s = s.replace("'", "")
    if "," in s and "." in s:  # the last one is the decimal point
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif s.count(",") == 1 and len(s.split(",")[1]) != 3:
        s = s.replace(",", ".")
    elif "," in s:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        raise files.Bad(f"{what} must be a number.")


def _symbol(v):
    s = biz.line(v, 20).upper().replace(" ", "")
    if s and not SYMBOL.fullmatch(s):
        raise files.Bad(f"{s} is not a market symbol. Use one such as AAPL, BTC-USD or EURUSD=X.")
    return s


def clean(d, old=None):
    old = old or {}
    get = lambda k: d[k] if k in d else old.get(k, "")  # noqa: E731
    kind = get("kind") if get("kind") in KINDS else "stock"
    sym = _symbol(get("symbol"))
    cur = biz.line(get("currency"), 3).upper()
    if kind == "cash":
        sym = sym or cur
        if not CURRENCY.fullmatch(sym):
            raise files.Bad("For cash, give the currency, such as EUR.")
        cur = sym
    elif kind != "other" and not sym and not get("coin"):
        raise files.Bad("Give the symbol, such as AAPL. Search finds it by name.")
    if cur and not CURRENCY.fullmatch(cur):
        raise files.Bad("The currency is three letters, such as EUR or USD.")
    amount = number(get("amount"), "Amount", 0.0)
    if amount < 0:
        raise files.Bad("The amount cannot be below zero.")
    cost = number(get("cost"), "Buy price", "")
    value = number(get("value"), "Value", "")
    name = biz.line(get("name"), 80) or ("Cash " + sym if kind == "cash" else sym)
    if not name:
        raise files.Bad("Give it a name.")
    if kind == "other" and value == "":
        raise files.Bad("Give a value for one unit, such as the price of the flat.")
    return {"id": old.get("id") or secrets.token_hex(6), "symbol": sym, "name": name, "kind": kind,
            "platform": biz.line(get("platform"), 60), "amount": amount, "cost": cost if cost == "" or cost >= 0 else "",
            "currency": cur or ("EUR" if kind == "other" else ""), "value": value if kind == "other" else "",
            "note": str(get("note") or "").replace("\r", "").strip()[:1000], "time": old.get("time") or time.time(),
            # from a wallet: which one, the network, and CoinGecko's name for a token that Yahoo does not have
            "wallet": str(old.get("wallet") or d.get("wallet") or "")[:20], "network": biz.line(old.get("network") or d.get("network"), 40),
            "coin": str(old.get("coin") or d.get("coin") or "")[:120]}


def _store(d):
    d["holdings"].sort(key=lambda h: (h["platform"].lower(), h["name"].lower()))
    d["log"] = d["log"][-500:]
    d["history"] = d["history"][-3700:]
    biz._write(_folder() / FILE, json.dumps(d, ensure_ascii=False, indent=1))


def _note(d):
    t = f"# Investments\nWhat you own, by platform. Values are in My Space, Markets. Main currency: {d['base']}.\n"
    by = {}
    for h in d["holdings"]:
        by.setdefault(h["platform"] or "No platform", []).append(h)
    for w in d["wallets"]:
        by.setdefault(w["name"], [])
    where = {w["name"]: w for w in d["wallets"]}
    for p, rows in by.items():
        t += f"\n## {p}\n"
        if p in where:
            t += f"Wallet address ({CHAIN_NAMES.get(where[p]['chain'], where[p]['chain'])}): {where[p]['address']}\n"
        for h in rows:
            t += f"- {h['name']}" + (f" ({h['symbol']})" if h["symbol"] and h["symbol"] != h["name"] else "") + f": {qty(h['amount'])}" \
                + (f", bought at {fmt(h['cost'])} {h['currency']}" if h["cost"] != "" else "") \
                + (f", worth {fmt(h['value'])} {h['currency']} each" if h["value"] != "" else "") \
                + (f". {h['note']}".replace("\n", " ") if h["note"] else "") + "\n"
    if not d["holdings"]:
        t += "\nNothing saved yet.\n"
    biz._note(_folder(), NOTE, t)


def _changed(d):
    _store(d)
    _note(d)


def save(h):
    with files._lock:
        d = data()
        rows = d["holdings"]
        at = next((n for n, x in enumerate(rows) if h.get("id") and x["id"] == h["id"]), None)
        if h.get("id") and at is None:
            raise files.Bad("That holding is gone. Reload the page.")
        h = {k: v for k, v in h.items() if k not in ("wallet", "coin", "network")}  # only a wallet check sets them
        x = clean(h, rows[at] if at is not None else None)
        if at is None:
            if len(rows) >= MOST:
                raise files.Bad(f"You can keep up to {MOST} holdings.")
            rows.append(x)
        else:
            rows[at] = x
        _changed(d)
    return x


def remove(i):
    with files._lock:
        d = data()
        d["holdings"] = [h for h in d["holdings"] if h["id"] != i]
        _changed(d)


def set_base(cur):
    cur = biz.line(cur, 3).upper()
    if not CURRENCY.fullmatch(cur):
        raise files.Bad("The currency is three letters, such as EUR.")
    with files._lock:
        d = data()
        if d["base"] != cur:
            d["base"], d["history"] = cur, []  # old totals were in another currency
            _changed(d)


def trade(op, h, amount, price=""):
    """A buy, a sale or a new amount. h is a holding (with an id if it is saved). Returns the holding, or None if it is
    sold out. Buying changes the buy price to the average."""
    with files._lock:
        d = data()
        rows = d["holdings"]
        old = next((x for x in rows if h.get("id") and x["id"] == h["id"]), None)
        x = clean({**h, "amount": 0, "cost": h.get("cost", "")}, old) if not old else dict(old)
        have = old["amount"] if old else 0.0
        if op == "buy":
            new = have + amount
            if price != "" and (x["cost"] != "" or not have):
                x["cost"] = ((have * (x["cost"] or 0)) + amount * price) / new if new else price
        elif op == "sell":
            if amount > have + 1e-12:
                raise files.Bad(f"You have only {qty(have)} {x['name']} there.")
            new = have - amount
        else:
            new = amount
            if price != "":
                x["cost"] = price
        x["amount"] = round(new, 10)
        d["log"].append({"date": date.today().isoformat(), "op": op, "symbol": x["symbol"], "name": x["name"],
                         "platform": x["platform"], "amount": amount, "price": price, "currency": x["currency"]})
        rows[:] = [r for r in rows if r["id"] != x["id"]]
        if x["amount"] > 0 or op == "set" and x["kind"] == "cash":
            if len(rows) >= MOST:
                raise files.Bad(f"You can keep up to {MOST} holdings.")
            rows.append(x)
        _changed(d)
    return x if x["amount"] > 0 else None


def find_holding(text, platform=""):
    """Saved holdings that a name or symbol means."""
    from .ask import fold
    n = fold(text).strip()
    if not n:
        return []
    rows = [h for h in holdings() if not platform or fold(h["platform"]) == fold(platform)]
    for test in (lambda h: fold(h["symbol"]) == n or fold(h["symbol"]).split("-")[0] == n or fold(h["name"]) == n,
                 lambda h: n in fold(h["name"]) or len(n) > 3 and fold(h["name"]) in n):
        hits = [h for h in rows if test(h)]
        if hits:
            return hits
    return []


# ---------- prices, from the check helper

def _call(path, body, seconds=40):
    from .incognito import Off, call
    try:
        return call(path, body, seconds)
    except (Off, files.Bad):
        return None


def search(q):
    from .incognito import call
    return call("/find", {"q": biz.line(q, 60)}, 30)


def _unit(p):
    """A price in a main currency unit: pence become pounds."""
    cur, div = MINOR.get(p.get("currency", ""), (p.get("currency", ""), 1))
    return {**p, "price": p["price"] / div if p.get("price") is not None else None, "currency": cur}


def fx_symbol(cur, base):
    return f"{cur}{base}=X"


def refresh(d=None, online=True):
    """Fresh prices for every holding and the money they are in. Prices are kept, so a later failure shows the last ones."""
    d = d or data()
    syms = {h["symbol"] for h in d["holdings"] if h["kind"] not in ("cash", "other") and h["symbol"]}
    curs = {h["currency"] for h in d["holdings"] if h["currency"]} | {_unit(d["prices"].get(s, {})).get("currency", "") for s in syms}
    curs |= {"USD"} if any(_coin_only(h) for h in d["holdings"]) else set()
    want = sorted(syms | {fx_symbol(c, d["base"]) for c in curs if c and c != d["base"]})
    got = _call("/prices", {"symbols": want[:80]}) if online and want else None
    ok = online and (not want or got is not None)
    coins = sorted({h["coin"] for h in d["holdings"] if _coin_only(h)})
    fresh = _call("/coins", {"coins": coins[:200]}) if online and coins else None
    for c, p in (fresh or {}).items():
        if isinstance(p, dict) and isinstance(p.get("price"), (int, float)):
            d["prices"]["coin:" + c] = {"price": p["price"], "currency": "USD", "change": p.get("change"), "at": time.time()}
    if got:
        # a currency only learned now (a new holding) needs its own rate
        more = {_unit(p).get("currency", "") for s, p in got.items() if s in syms and p.get("price") is not None}
        more = sorted(fx_symbol(c, d["base"]) for c in more if c and c != d["base"] and fx_symbol(c, d["base"]) not in got)
        if more:
            got.update(_call("/prices", {"symbols": more}) or {})
        now = time.time()
        d["prices"] = {s: p for s, p in d["prices"].items() if s in want or s in got or s.startswith("coin:")}  # sold ones go
        for s, p in got.items():
            if isinstance(p, dict) and p.get("price") is not None:
                d["prices"][s] = {k: p.get(k) for k in ("price", "currency", "change", "name", "time")} | {"at": now if not p.get("old") else d["prices"].get(s, {}).get("at", now)}
    return d, ok


def _coin_only(h):
    """A token from a wallet that Yahoo does not have: its price comes from CoinGecko, through the check helper."""
    return h.get("coin") and not h["symbol"] and h["kind"] not in ("cash", "other")


def _rate(d, cur):
    if not cur or cur == d["base"]:
        return 1.0
    p = d["prices"].get(fx_symbol(cur, d["base"]))
    return p["price"] if p and p.get("price") else None


def values(online=True, keep=True):
    """Every holding with its value in the main currency, and totals: by platform, by kind and in all."""
    d, ok = refresh(online=online)  # outside the lock: the helper can take a while
    if keep and ok:
        with files._lock:
            now_d = data()
            now_d["prices"] = d["prices"]
            _store(now_d)
    rows, now = [], time.time()
    for h in d["holdings"]:
        r = dict(h)
        if h["kind"] == "cash":
            price, cur, change, at = 1.0, h["currency"], 0.0, now
        elif h["kind"] == "other":
            price, cur, change, at = h["value"], h["currency"], None, h["time"]
        else:
            p = _unit(d["prices"].get("coin:" + h["coin"] if _coin_only(h) else h["symbol"], {}))
            price, cur, change, at = p.get("price"), p.get("currency") or h["currency"], p.get("change"), p.get("at")
        rate = _rate(d, cur)
        r.update(price=price, price_currency=cur, change=change, old=bool(at and now - at > STALE) or price is None)
        r["worth"] = h["amount"] * price * rate if price is not None and rate is not None else None
        r["paid"] = h["amount"] * h["cost"] * rate if h["cost"] != "" and rate is not None else None
        r["gain"] = r["worth"] - r["paid"] if r["worth"] is not None and r["paid"] is not None else None
        r["gain_pct"] = 100 * r["gain"] / r["paid"] if r["gain"] is not None and r["paid"] else None
        r["day"] = r["worth"] * change / (100 + change) if r["worth"] is not None and change else 0.0
        rows.append(r)

    def total(group):
        w = [r for r in group if r["worth"] is not None]
        paid = [r for r in w if r["paid"] is not None]
        worth, cost = sum(r["worth"] for r in w), sum(r["paid"] for r in paid)
        gain = sum(r["worth"] for r in paid) - cost
        day = sum(r["day"] for r in w)
        return {"worth": worth, "paid": cost, "gain": gain if paid else None, "gain_pct": 100 * gain / cost if cost else None,
                "day": day, "day_pct": 100 * day / (worth - day) if worth - day else None, "missing": len(group) - len(w)}

    by_platform, by_kind = {}, {}
    for r in rows:
        by_platform.setdefault(r["platform"] or "No platform", []).append(r)
        by_kind.setdefault(r["kind"], []).append(r)
    out = {"base": d["base"], "online": ok, "holdings": rows, "total": total(rows), "wallets": wallet_list(d),
           "platforms": [{"name": k, **total(v)} for k, v in sorted(by_platform.items(), key=lambda kv: kv[0].lower())],
           "kinds": [{"name": k, **total(v)} for k, v in by_kind.items()], "history": d["history"][-400:]}
    if keep and ok and rows and not out["total"]["missing"]:
        out["history"] = _snapshot(out["total"]["worth"])[-400:]
    return out


def _snapshot(worth):
    """Today's total, kept for the chart of what was really there. The last one of a day counts."""
    with files._lock:
        d = data()
        today = date.today().isoformat()
        d["history"] = [x for x in d["history"] if x[0] != today] + [[today, round(worth, 2)]]
        _store(d)
    return d["history"]


def chart(span="1y", symbol=""):
    """Past values. With a symbol: its price. Without: what today's holdings were worth then, in the main currency."""
    d = data()
    if symbol:
        got = _call("/history", {"symbols": [_symbol(symbol)], "span": span}, 60)
        if got is None:
            raise files.Bad("Prices cannot be fetched now: the online check helper is not running.")
        h = got.get(symbol) or {"currency": "", "points": []}
        cur, div = MINOR.get(h["currency"], (h["currency"], 1))
        return {"currency": cur, "points": [[t, v / div] for t, v in h["points"]]}
    priced = [h for h in d["holdings"] if h["kind"] not in ("cash", "other") and h["symbol"]]
    curs = {h["currency"] for h in d["holdings"] if h["currency"] and h["currency"] != d["base"]}
    curs |= {_unit(d["prices"].get(h["symbol"], {})).get("currency", "") for h in priced} - {"", d["base"]}
    curs |= {"USD"} - {d["base"]} if any(_coin_only(h) for h in d["holdings"]) else set()
    want = sorted({h["symbol"] for h in priced} | {fx_symbol(c, d["base"]) for c in curs})
    got = _call("/history", {"symbols": want[:80], "span": span}, 90) if want else {}
    if got is None:
        raise files.Bad("Prices cannot be fetched now: the online check helper is not running.")
    more = {MINOR.get(v.get("currency", ""), (v.get("currency", ""), 1))[0] for v in got.values()} - {"", d["base"]}
    more = sorted(fx_symbol(c, d["base"]) for c in more if fx_symbol(c, d["base"]) not in got)
    if more:  # money that was only learned from the prices
        got.update(_call("/history", {"symbols": more, "span": span}, 60) or {})
    days = sorted({t for s in got.values() for t, _ in s.get("points", [])} if got else {date.today().isoformat()})
    series = {s: dict(v.get("points", [])) for s, v in got.items()}

    def at(s, day, last):
        v = series.get(s, {}).get(day)
        if v is not None:
            last[s] = v
        return last.get(s)

    last, out = {}, []
    for day in days:
        worth, full = 0.0, True
        for s in series:
            at(s, day, last)
        for h in d["holdings"]:
            if h["kind"] == "cash":
                price, cur = 1.0, h["currency"]
            elif h["kind"] == "other":
                price, cur = h["value"], h["currency"]
            elif _coin_only(h):  # no past prices for these: today's price, so the line is not broken
                p = d["prices"].get("coin:" + h["coin"], {})
                price, cur = p.get("price"), "USD"
                if price is None:
                    continue
            else:
                raw = last.get(h["symbol"])
                c = got.get(h["symbol"], {}).get("currency", "")
                cur, div = MINOR.get(c, (c or h["currency"], 1))
                price = raw / div if raw is not None else None
            rate = 1.0 if not cur or cur == d["base"] else last.get(fx_symbol(cur, d["base"]))
            if price is None or rate is None:
                full = False
                continue
            worth += h["amount"] * price * rate
        if full:
            out.append([day, round(worth, 2)])
    return {"currency": d["base"], "points": out, "history": d["history"]}


def fmt(v, digits=None):
    if v is None or v == "":
        return ""
    if digits is None:
        a = abs(v)
        digits = 0 if a >= 10000 else 2 if a >= 1 else 6
    s = f"{v:,.{digits}f}"
    return s.rstrip("0").rstrip(".") if "." in s and digits > 2 else s


def qty(v):
    """An amount as it was given: 10, 0.5 or 0.00012345."""
    return f"{v:,.8f}".rstrip("0").rstrip(".") if isinstance(v, (int, float)) else ""


def describe(v=None):
    """Lines for Ask: each holding with its value, and the total."""
    v = v or values()
    b = v["base"]
    items = []
    for r in v["holdings"]:
        t = f"{r['name']}" + (f" ({r['symbol']})" if r["symbol"] and r["symbol"] != r["name"] else "") + f", {r['platform'] or 'no platform'}: {qty(r['amount'])}"
        if r["worth"] is not None:
            t += f", worth {fmt(r['worth'], 2)} {b}"
        if r["gain"] is not None:
            t += f", {'+' if r['gain'] >= 0 else ''}{fmt(r['gain'], 2)} {b} ({r['gain_pct']:+.1f}%) since bought"
        if r["change"]:
            t += f", {r['change']:+.2f}% today"
        if r["old"]:
            t += " (price may be old)"
        items.append(t)
    t = v["total"]
    extra = f", worth {fmt(t['worth'], 2)} {b} together"
    if t["gain"] is not None:
        extra += f" ({'+' if t['gain'] >= 0 else ''}{fmt(t['gain'], 2)} {b}, {t['gain_pct']:+.1f}% on what has a buy price)" if t["gain_pct"] is not None else ""
    if t["day"]:
        extra += f"; today {'+' if t['day'] >= 0 else ''}{fmt(t['day'], 2)} {b}"
    if not v["online"]:
        extra += "; prices could not be fetched now, so they are the last known ones"
    return items, extra


# ---------- importing a platform's list of holdings

HEADS = {
    "symbol": ("symbol", "ticker", "tickersymbol", "instrumentsymbol", "code", "asset", "coin", "cryptocurrency", "sumbol", "tahis"),
    "isin": ("isin",),
    "name": ("name", "instrument", "instrumentname", "description", "security", "securityname", "product", "title", "nimi",
             "vaartpaber", "company"),
    "amount": ("quantity", "qty", "shares", "units", "amount", "balance", "holdings", "holding", "position", "total", "kogus",
               "noofshares", "numberofshares", "available", "totalbalance"),
    "cost": ("averageprice", "avgprice", "averagecost", "avgcost", "averagebuyprice", "buyprice", "purchaseprice", "openprice",
             "costpershare", "averageopenprice", "keskminehind", "soetushind", "avgopenprice", "averageacquisitionprice"),
    "total_cost": ("costbasis", "totalcost", "bookcost", "invested", "bookvalue", "investedamount", "soetusmaksumus", "acquisitioncost"),
    "currency": ("currency", "ccy", "valuuta", "pricecurrency", "currencyofprice"),
}


def _head(h):
    return re.sub(r"[^a-z]", "", str(h).lower())


def _which(head):
    out = {}
    for k, names in HEADS.items():
        for i, h in enumerate(head):
            if h in names and k not in out and i not in out.values():
                out[k] = i
    return out


def sheets_from_csv(raw):
    t = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
    first = t[:3000]
    sep = max((";", ",", "\t"), key=first.count)
    return [list(csv.reader(io.StringIO(t), delimiter=sep))]


def read_table(sheets, platform=""):
    """Holdings in a platform's export, checked but not saved. Symbols that look like crypto get -USD, as Yahoo has them."""
    for rows in sheets:
        for n, row in enumerate(rows[:10]):
            got = _which([_head(x) for x in row])
            if "amount" not in got or not ("symbol" in got or "name" in got or "isin" in got):
                continue
            out = []
            for r in rows[n + 1:n + 1 + MOST]:
                cell = lambda k: str(r[got[k]]).strip() if k in got and got[k] < len(r) else ""  # noqa: E731
                try:
                    amount = number(cell("amount"), "Amount", None)
                except files.Bad:
                    continue
                if not amount or amount <= 0:
                    continue
                sym = re.sub(r"\s+", "", cell("symbol").upper())
                name, cur = biz.line(cell("name"), 80), cell("currency").upper()[:3]
                try:
                    cost = number(cell("cost"), "Price", "")
                    if cost == "" and cell("total_cost"):
                        cost = abs(number(cell("total_cost"), "Cost", "")) / amount
                except files.Bad:
                    cost = ""
                kind = "stock"
                if sym in FIAT:
                    kind, cur = "cash", sym
                elif sym in CRYPTO or sym in YAHOO or re.fullmatch(r"[A-Z0-9]{2,10}-(USD|EUR)", sym):
                    kind, sym = "crypto", sym if "-" in sym else YAHOO.get(sym, sym + "-USD")
                    cur = "USD" if sym.endswith("-USD") else "EUR"
                    cost = cost if cell("currency") in ("", "USD", "EUR") else ""
                if sym and not SYMBOL.fullmatch(sym):
                    sym = ""
                out.append({"symbol": sym, "isin": cell("isin").upper()[:12], "name": name or ("Cash " + sym if kind == "cash" else sym.split("-")[0] if kind == "crypto" else sym), "kind": kind, "amount": amount,
                            "cost": cost, "currency": cur if CURRENCY.fullmatch(cur) else "", "platform": biz.line(platform, 60)})
            if out:
                return out
    return []


def read(raw, kind, platform=""):
    if kind == "csv":
        sheets = sheets_from_csv(raw)
    else:
        from .business_api import _table
        sheets = _table(raw, kind)
    got = read_table(sheets, platform)
    if not got:
        raise files.Bad("No holdings were found. The file needs a column for the amount (such as Quantity or Shares), and one "
                        "for the symbol or the name.")
    missing = [x for x in got if not x["symbol"] and x["isin"]]
    for x in missing[:30]:  # Yahoo finds a symbol by its ISIN
        try:
            hit = search(x["isin"])
        except Exception:  # noqa: BLE001 - no helper or no answer: the owner fills it in
            break
        if hit:
            x["symbol"], x["name"] = hit[0]["symbol"], x["name"] or hit[0]["name"]
            x["kind"] = hit[0]["kind"] if hit[0]["kind"] in KINDS else "stock"
    return got


def mirror(platform, rows, replace=True):
    """Saves a platform's holdings. With replace, what that platform had before goes, so it matches the platform."""
    platform = biz.line(platform, 60)
    if not platform:
        raise files.Bad("Name the platform, such as Revolut or Kraken.")
    clean_rows, skipped = [], 0
    for x in rows:
        try:
            clean_rows.append(clean({**x, "platform": platform, "id": ""}))
        except files.Bad:
            skipped += 1
    with files._lock:
        d = data()
        keep = [h for h in d["holdings"] if not replace or h["platform"].lower() != platform.lower() or h.get("wallet")]
        old = {(h["platform"].lower(), h["symbol"], h["name"]): h for h in keep}
        for x in clean_rows:
            same = old.get((platform.lower(), x["symbol"], x["name"]))
            if same:  # importing the same file twice does not double it
                same.update(amount=x["amount"], cost=x["cost"] if x["cost"] != "" else same["cost"])
            else:
                keep.append(x)
        if len(keep) > MOST:
            raise files.Bad(f"You can keep up to {MOST} holdings.")
        d["holdings"] = keep
        _changed(d)
    return {"saved": len(clean_rows), "skipped": skipped}


# ---------- crypto wallets: a public address is read through the check helper, and its coins become holdings

def chain_of(address):
    a = address.strip()
    for chain, rx in ADDRESS:
        if rx.fullmatch(a.lower() if chain == "bitcoin" and a.lower().startswith("bc1") else a):
            return chain
    return ""


def wallet_list(d=None):
    d = d or data()
    return [{**w, "chains": CHAIN_NAMES.get(w["chain"], w["chain"])} for w in d["wallets"]]


def add_wallet(name, address):
    """Saves a wallet. Its holdings come with the first check."""
    name, address = biz.line(name, 60), str(address or "").strip()
    if not name:
        raise files.Bad("Name the wallet, such as Metamask Main.")
    if len(address.split()) >= 6 or re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", address) and not address.startswith("0x"):
        raise files.Bad("That looks like a recovery phrase or a private key, not an address. It was not saved. Never type those "
                        "anywhere but the wallet app itself.")
    if address.startswith("0:"):
        raise files.Bad("Venom and TON addresses cannot be read yet. Add those coins by hand.")
    chain = chain_of(address)
    if not chain:
        raise files.Bad("This does not look like a wallet address. Copy it from the wallet app: it starts with 0x, bc1, 1, 3 or T, "
                        "or it is a Solana address.")
    with files._lock:
        d = data()
        if any(w["address"].lower() == address.lower() for w in d["wallets"]):
            raise files.Bad("This address is already in Markets.")
        if any(w["name"].lower() == name.lower() for w in d["wallets"]) or any(
                h["platform"].lower() == name.lower() and not h.get("wallet") for h in d["holdings"]):
            raise files.Bad(f"{name} is already used in Markets. Give the wallet another name.")
        if len(d["wallets"]) >= WALLETS:
            raise files.Bad(f"You can keep up to {WALLETS} wallets.")
        w = {"id": secrets.token_hex(6), "name": name, "address": address, "chain": chain, "added": time.time(), "checked": 0, "error": ""}
        d["wallets"].append(w)
        _changed(d)
    return w


def remove_wallet(i):
    with files._lock:
        d = data()
        d["wallets"] = [w for w in d["wallets"] if w["id"] != i]
        d["holdings"] = [h for h in d["holdings"] if h.get("wallet") != i]
        _changed(d)


def check_wallet(i):
    """Reads what the wallet holds now, and makes its holdings match. A network that did not answer keeps what it had."""
    from .incognito import Off, call
    w = next((x for x in data()["wallets"] if x["id"] == i), None)
    if not w:
        raise files.Bad("That wallet is gone. Reload the page.")
    try:  # only the address goes out: not the name, not amounts
        got = call("/wallet", {"address": w["address"], "chain": w["chain"]}, 90)
    except Off as e:
        raise files.Bad(str(e))
    assets = [a for a in got.get("assets", []) if isinstance(a, dict) and isinstance(a.get("amount"), (int, float)) and a["amount"] > 0]
    failed = [str(x)[:40] for x in got.get("failed", [])]
    with files._lock:
        d = data()
        w = next((x for x in d["wallets"] if x["id"] == i), None)
        if not w:
            raise files.Bad("That wallet is gone. Reload the page.")
        mine = [h for h in d["holdings"] if h.get("wallet") == i]
        old = {(h["network"], h["coin"] or h["symbol"], h["name"]): h for h in mine}
        new = [h for h in mine if h["network"] in failed or "Aptos tokens" in failed and h["network"] == "Aptos" and h["coin"]]
        for a in assets:
            sym, net = biz.line(a.get("symbol"), 12), biz.line(a.get("network"), 40)
            yahoo = a.get("yahoo") if isinstance(a.get("yahoo"), str) and SYMBOL.fullmatch(a.get("yahoo") or "") else ""
            coin = str(a.get("coin") or "")[:120] if not yahoo else ""
            if not (yahoo or coin):
                continue
            name = sym if net in ("Ethereum", "Bitcoin", "Solana", "Aptos", "Tron") and sym in ("ETH", "BTC", "SOL", "APT", "TRX") \
                else f"{sym} on {net}"
            same = old.get((net, coin or yahoo, name))
            h = {"id": same["id"] if same else secrets.token_hex(6), "symbol": yahoo, "name": name, "kind": "crypto", "platform": w["name"],
                 "amount": round(float(a["amount"]), 12), "cost": same["cost"] if same else "", "currency": "USD", "value": "",
                 "note": same["note"] if same else "", "time": same["time"] if same else time.time(), "wallet": i, "network": net, "coin": coin}
            if (net, coin or yahoo, name) not in {(x["network"], x["coin"] or x["symbol"], x["name"]) for x in new}:
                new.append(h)
            p = a.get("price")
            if coin and isinstance(p, dict) and isinstance(p.get("price"), (int, float)):
                d["prices"]["coin:" + coin] = {"price": p["price"], "currency": "USD", "change": p.get("change"), "at": time.time()}
        others = [h for h in d["holdings"] if h.get("wallet") != i]
        if len(others) + len(new) > MOST:
            raise files.Bad(f"You can keep up to {MOST} holdings.")
        d["holdings"] = others + new
        w.update(checked=time.time(), error=("Did not answer: " + ", ".join(failed) + ". Their coins are as they were.") if failed else "")
        _changed(d)
    return {"found": len([h for h in new if h["network"] not in failed]), "failed": failed}


def check_wallets(force=False):
    """Every wallet that has not been read for a while (or all of them). Returns how many were read and what failed."""
    done, errors = 0, []
    for w in data()["wallets"]:
        if force or time.time() - (w.get("checked") or 0) > WALLET_AGE:
            try:
                r = check_wallet(w["id"])
                done += 1
                if r["failed"]:
                    errors.append(f"{w['name']}: {', '.join(r['failed'])} did not answer")
            except files.Bad as e:
                errors.append(f"{w['name']}: {e}")
                if "helper" in str(e):
                    break
    return {"checked": done, "errors": errors}
