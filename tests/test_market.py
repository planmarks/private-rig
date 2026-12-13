from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from test_business import model, said  # noqa: F401
from test_private import c  # noqa: F401

from app import check, tickers
from private import files
from private import market as mk

KEY = "k" * 40
PRICES = {"AAPL": {"price": 200.0, "currency": "USD", "change": 1.0, "name": "Apple"},
          "BTC-USD": {"price": 50000.0, "currency": "USD", "change": -2.0, "name": "Bitcoin"},
          "VOD.L": {"price": 80.0, "currency": "GBp", "change": 0.0, "name": "Vodafone"},
          "USDEUR=X": {"price": 0.9, "currency": "EUR", "change": 0.0},
          "GBPEUR=X": {"price": 1.2, "currency": "EUR", "change": 0.0},
          "ETH-USD": {"price": 3000.0, "currency": "USD", "change": 1.0, "name": "Ethereum"},
          "USDT-USD": {"price": 1.0, "currency": "USD", "change": 0.0, "name": "Tether"}}


@pytest.fixture()
def online(monkeypatch):
    calls = []

    def call(path, body, seconds=40):
        calls.append((path, body))
        if path == "/prices":
            return {s: PRICES.get(s, {"price": None}) for s in body["symbols"]}
        if path == "/history":
            days = [(date.today() - timedelta(days=n)).isoformat() for n in (2, 1, 0)]
            return {s: {"currency": PRICES[s]["currency"], "points": [[d, PRICES[s]["price"] * (1 if "=X" in s else f)] for d, f in zip(days, (0.5, 0.75, 1))]}
                    for s in body["symbols"] if s in PRICES}
        if path == "/coins":
            return {c: {"price": 2.0, "change": 5.0} for c in body["coins"]}
        return None
    monkeypatch.setattr(mk, "_call", call)
    monkeypatch.setattr(mk, "search", lambda q: [{"symbol": "AAPL", "name": "Apple Inc.", "kind": "stock", "where": "NASDAQ"}])
    yield calls


@pytest.fixture()
def empty(c):  # noqa: F811
    def clear():
        (files.ROOT / "me" / mk.FILE).unlink(missing_ok=True)
    clear()
    yield
    clear()


def test_numbers():
    assert mk.number("1 234,56") == 1234.56 and mk.number("1,234.56") == 1234.56 and mk.number("0,5") == 0.5
    assert mk.number("1,234") == 1234 and mk.number("$ 12.5") == 12.5 and mk.number("", "x", "") == ""
    with pytest.raises(files.Bad):
        mk.number("abc")


def test_values_in_one_currency(c, empty, online):  # noqa: F811
    mk.save({"symbol": "AAPL", "name": "Apple", "platform": "Revolut", "amount": 10, "cost": 150, "currency": "USD"})
    mk.save({"symbol": "BTC-USD", "name": "Bitcoin", "kind": "crypto", "platform": "Kraken", "amount": "0,1"})
    mk.save({"symbol": "VOD.L", "name": "Vodafone", "platform": "Revolut", "amount": 100, "cost": 0.5, "currency": "GBP"})
    mk.save({"kind": "cash", "symbol": "EUR", "platform": "Kraken", "amount": 500})
    v = c.get("/api/market").json()
    assert v["online"] and v["base"] == "EUR"
    by = {r["symbol"]: r for r in v["holdings"]}
    assert by["AAPL"]["worth"] == pytest.approx(10 * 200 * 0.9) and by["AAPL"]["gain"] == pytest.approx(10 * 50 * 0.9)
    assert by["VOD.L"]["price"] == 0.8 and by["VOD.L"]["worth"] == pytest.approx(100 * 0.8 * 1.2)  # pence are pounds
    assert by["BTC-USD"]["gain"] is None and by["EUR"]["worth"] == 500
    t = v["total"]
    assert t["worth"] == pytest.approx(1800 + 4500 + 96 + 500)
    assert t["gain"] == pytest.approx(450 + (96 - 60)) and t["missing"] == 0
    assert {p["name"]: round(p["worth"]) for p in v["platforms"]} == {"Kraken": 5000, "Revolut": 1896}
    assert v["history"][-1] == [date.today().isoformat(), round(t["worth"], 2)]
    note = (files.ROOT / "me" / mk.NOTE).read_text(encoding="utf-8")
    assert "## Revolut" in note and "Apple (AAPL): 10, bought at 150.00 USD" in note and "500" in note


def test_only_symbols_go_out(c, empty, online):  # noqa: F811
    mk.save({"symbol": "AAPL", "name": "Apple", "platform": "Secret broker", "amount": 1234})
    c.get("/api/market")
    sent = repr(online)
    assert "AAPL" in sent and "1234" not in sent and "Secret" not in sent


def test_last_prices_when_offline(c, empty, online, monkeypatch):  # noqa: F811
    mk.save({"symbol": "AAPL", "name": "Apple", "amount": 2})
    c.get("/api/market")
    monkeypatch.setattr(mk, "_call", lambda *a, **k: None)
    v = c.get("/api/market").json()
    assert not v["online"] and v["holdings"][0]["worth"] == pytest.approx(360)


def test_trades(c, empty, online):  # noqa: F811
    h = mk.save({"symbol": "AAPL", "name": "Apple", "platform": "Revolut", "amount": 10, "cost": 100})
    c.post("/api/market/trade", json={"id": h["id"], "op": "buy", "amount": 10, "price": 200})
    [h] = mk.holdings()
    assert h["amount"] == 20 and h["cost"] == 150
    assert c.post("/api/market/trade", json={"id": h["id"], "op": "sell", "amount": 30}).status_code == 400
    c.post("/api/market/trade", json={"id": h["id"], "op": "sell", "amount": 5})
    assert mk.holdings()[0]["amount"] == 15 and mk.holdings()[0]["cost"] == 150
    c.post("/api/market/trade", json={"id": h["id"], "op": "sell", "amount": 15})
    assert mk.holdings() == []  # sold out
    assert [x["op"] for x in mk.data()["log"]] == ["buy", "sell", "sell"]


def test_chart_of_todays_holdings(c, empty, online):  # noqa: F811
    mk.save({"symbol": "AAPL", "name": "Apple", "amount": 10})
    mk.save({"kind": "cash", "symbol": "EUR", "amount": 100})
    r = c.get("/api/market/chart?span=1mo").json()
    assert [v for _, v in r["points"]] == [pytest.approx(100 + 900), pytest.approx(100 + 1350), pytest.approx(100 + 1800)]
    one = c.get("/api/market/chart?span=1y&symbol=VOD.L").json()
    assert one["currency"] == "GBP" and one["points"][-1][1] == 0.8


CSV = b"""Symbol;Name;Quantity;Average price;Currency
AAPL;Apple Inc;10;150,5;USD
BTC;Bitcoin;0,5;30000;USD
EUR;;250;;EUR
;Some fund;3;10;EUR
XYZ;Nothing;0;1;USD
"""


def test_import_mirrors_a_platform(c, empty, online):  # noqa: F811
    mk.save({"symbol": "TSLA", "name": "Tesla", "platform": "Revolut", "amount": 1})
    mk.save({"symbol": "MSFT", "name": "Microsoft", "platform": "Other", "amount": 1})
    rows = c.post("/api/market/read?name=x.csv&platform=Revolut", content=CSV, headers={"content-type": "text/csv"}).json()
    assert [(r["symbol"], r["kind"], r["amount"]) for r in rows] == [("AAPL", "stock", 10), ("BTC-USD", "crypto", 0.5), ("EUR", "cash", 250),
                                                                    ("", "stock", 3)]
    assert rows[0]["cost"] == 150.5
    rows = rows[:3]
    r = c.post("/api/market/import", json={"platform": "Revolut", "holdings": rows}).json()
    assert r == {"saved": 3, "skipped": 0}
    names = sorted((h["platform"], h["symbol"]) for h in mk.holdings())
    assert names == [("Other", "MSFT"), ("Revolut", "AAPL"), ("Revolut", "BTC-USD"), ("Revolut", "EUR")]  # Tesla was sold there
    c.post("/api/market/import", json={"platform": "Revolut", "replace": False, "holdings": rows[:1]})
    assert len(mk.holdings()) == 4  # the same file twice does not double it


def test_check_helper_prices(monkeypatch):
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    monkeypatch.setattr(tickers, "price", lambda s: {"price": 1.0, "currency": "USD"})
    t, h = TestClient(check.app), {"x-check-key": KEY}
    assert t.post("/prices", json={"symbols": ["AAPL", "AAPL"]}, headers=h).json() == {"AAPL": {"price": 1.0, "currency": "USD"}}
    assert t.post("/prices", json={"symbols": ["../etc"]}, headers=h).status_code == 400
    assert t.post("/prices", json={"symbols": ["AAPL"]}).status_code == 403


def test_ask_saves_a_buy_after_the_click(c, empty, online, model):  # noqa: F811
    mk.save({"symbol": "ETH-USD", "name": "Ethereum", "kind": "crypto", "platform": "Kraken", "amount": 1, "cost": 2000, "currency": "USD"})
    model.append({"op": "buy", "asset": "ETH", "amount": "2", "price": "3500", "platform": "Kraken"})
    text, end = said(c, "I bought 2 ETH on Kraken at 3500")
    assert end["state"] == "ready", text
    rows = dict(end["card"]["rows"])
    assert rows["Bought"] == "2 at 3,500.00 USD each" and rows["You will have"].startswith("3, bought at 3,000.00 USD")
    assert mk.holdings()[0]["amount"] == 1  # nothing is saved before the click
    c.post(f"/api/action/{end['draft']}/do", json={})
    [h] = mk.holdings()
    assert h["amount"] == 3 and h["cost"] == 3000


def test_ask_sells_and_asks_what_is_missing(c, empty, online, model):  # noqa: F811
    mk.save({"symbol": "AAPL", "name": "Apple", "platform": "Revolut", "amount": 5})
    model.append({"op": "sell", "asset": "Apple"})
    text, end = said(c, "I sold some Apple shares")
    assert end["state"] == "asking" and "How many Apple" in text
    model.append({"amount": "9"})
    text, end = said(c, "9", end["draft"])
    assert "only 5" in text
    model.append({"amount": "5"})
    _, end = said(c, "5", end["draft"])
    assert "sold out" in end["card"]["note"].lower()
    c.post(f"/api/action/{end['draft']}/do", json={})
    assert mk.holdings() == []


def test_ask_finds_a_new_investment(c, empty, online, model):  # noqa: F811
    model.append({"op": "buy", "asset": "Apple", "amount": "3", "price": "180", "currency": "USD"})
    text, end = said(c, "I bought 3 Apple shares at 180 dollars")
    assert end["state"] == "ready", text
    assert dict(end["card"]["rows"])["Investment"] == "Apple Inc. (AAPL)" and "new in Markets" in end["card"]["note"]
    c.post(f"/api/action/{end['draft']}/do", json={})
    [h] = mk.holdings()
    assert (h["symbol"], h["amount"], h["cost"], h["currency"]) == ("AAPL", 3, 180, "USD")


def test_ask_knows_the_portfolio_exactly(c, empty, online):  # noqa: F811
    mk.save({"symbol": "AAPL", "name": "Apple", "platform": "Revolut", "amount": 10, "cost": 150})
    text, _ = said(c, "List my investments")
    assert "1 holding" in text and "1,800.00 EUR" in text and "Apple (AAPL), Revolut: 10" in text, text


def test_trade_words():
    from app import router
    from private import actions
    for q in ("I bought 2 ETH on Kraken at 3000", "Sold 3 NVDA on Revolut", "I now have 12 shares of Apple"):
        assert actions.kind_of(q) == "holding" and router.changes_space(q), q
    for q in ("I bought milk", "Should I buy bitcoin?", "What is the price of bitcoin?", "Add a portfolio entry about my investment app"):
        assert actions.kind_of(q) != "holding", q
    assert not router.changes_space("Should I buy bitcoin?")


def test_imported_names():
    rows = mk.read_table([[["Asset", "Total"], ["BTC", "0.1"], ["EUR", "5"]]], "Kraken")
    assert [r["name"] for r in rows] == ["BTC", "Cash EUR"]
    rows = mk.read_table([[["Asset", "Total"], ["APT", "2"], ["ARB", "3"], ["ETH", "1"]]], "Kraken")
    assert [r["symbol"] for r in rows] == ["APT21794-USD", "ARB11841-USD", "ETH-USD"]  # Yahoo's ARB-USD is another coin


ADDR = "0x130758008d016e9FecE09eB0a0B75191599B0e22"


def test_wallet_addresses():
    from app import wallets
    for a, chain in [(ADDR, "evm"), ("0x" + "ab" * 32, "aptos"), ("bc1qhp3prnqp8g6lqj8qkf4ytpv3a30lkezsmvjhyv", "bitcoin"),
                     ("33uT3Xgjh9beJb34PSHu1KFzCRsBuF2UQ5", "bitcoin"), ("TNMFCyEqBzS8s7hT1SrkBZEY8kmhqgybxL", "tron"),
                     ("vines1vzrYbzLMRdu58ou5XTby4qAqVRLmqo36NKPTg", "solana"), ("0:" + "a" * 64, ""), ("hello", "")]:
        assert mk.chain_of(a) == wallets.chain_of(a) == chain, a


def test_wallet_is_read_and_kept_in_step(c, empty, online, monkeypatch):  # noqa: F811
    from private import incognito
    sent, answer = [], {"assets": [{"network": "Ethereum", "symbol": "ETH", "amount": 0.5, "yahoo": "ETH-USD", "coin": ""},
                                   {"network": "BNB Chain", "symbol": "USDT", "amount": 7.15, "yahoo": "USDT-USD", "coin": ""},
                                   {"network": "Solana", "symbol": "ABCD…WXYZ", "amount": 100, "yahoo": "", "coin": "solana:mint1",
                                    "price": {"price": 0.5, "change": 1.0}}], "failed": []}

    def call(path, body, seconds=40):
        sent.append((path, body))
        return answer
    monkeypatch.setattr(incognito, "call", call)
    for bad in ("word " * 12, "a" * 64, "0:" + "a" * 64, "not an address"):
        assert c.post("/api/market/wallet", json={"name": "X", "address": bad}).status_code == 400, bad
    assert not mk.data()["wallets"] and not sent  # nothing was saved or sent
    r = c.post("/api/market/wallet", json={"name": "Metamask Main", "address": ADDR}).json()
    assert r["found"] == 3 and sent == [("/wallet", {"address": ADDR, "chain": "evm"})]  # only the address goes out
    w = r["wallet"]
    rows = {h["name"]: h for h in mk.holdings()}
    assert set(rows) == {"ETH", "USDT on BNB Chain", "ABCD…WXYZ on Solana"} and all(h["platform"] == "Metamask Main" for h in rows.values())
    v = c.get("/api/market").json()
    worth = {h["name"]: round(h["worth"], 2) for h in v["holdings"]}
    assert worth == {"ETH": 1350.0, "USDT on BNB Chain": 6.44, "ABCD…WXYZ on Solana": 180.0}  # the token's price came from /coins
    assert v["wallets"][0]["chains"].startswith("Ethereum") and v["wallets"][0]["checked"]
    assert c.get("/api/market/chart?span=1mo").json()["points"]  # a token without past prices does not break the chart
    assert "Wallet address (Ethereum" in (files.ROOT / "me" / mk.NOTE).read_text(encoding="utf-8")

    # a buy price stays; the amount follows the wallet; a network that did not answer keeps its coins
    eth = rows["ETH"]
    c.post("/api/market/holding", json={"id": eth["id"], "cost": 2000, "wallet": "", "coin": "x"})
    assert mk.holdings()[[h["id"] for h in mk.holdings()].index(eth["id"])]["wallet"] == w["id"]  # not changed by hand
    answer = {"assets": [{"network": "Ethereum", "symbol": "ETH", "amount": 0.75, "yahoo": "ETH-USD", "coin": ""}], "failed": ["Solana"]}
    assert c.post("/api/market/wallets/check", json={"id": w["id"]}).json()["errors"] == ["Solana did not answer"]
    rows = {h["name"]: h for h in mk.holdings()}
    assert set(rows) == {"ETH", "ABCD…WXYZ on Solana"}  # USDT left the wallet; Solana did not answer, so it stays
    assert rows["ETH"]["amount"] == 0.75 and rows["ETH"]["cost"] == 2000 and rows["ETH"]["id"] == eth["id"]
    assert "Solana" in mk.data()["wallets"][0]["error"]

    # only old wallets are read when Markets opens; importing a platform of the same name leaves the wallet alone
    sent.clear()
    assert c.post("/api/market/wallets/check", json={}).json() == {"checked": 0, "errors": []} and not sent
    assert c.post("/api/market/wallets/check", json={"force": True}).json()["checked"] == 1
    mk.mirror("Metamask Main", [{"symbol": "AAPL", "name": "Apple", "amount": 1}])
    assert len(mk.holdings()) == 3
    assert c.post("/api/market/wallet", json={"name": "Other", "address": ADDR.lower()}).status_code == 400  # the same address twice
    c.post("/api/market/wallet/remove", json={"id": w["id"]})
    assert [h["name"] for h in mk.holdings()] == ["Apple"] and not mk.data()["wallets"]


def test_check_helper_reads_wallets(monkeypatch):
    from app import wallets
    from app.netguard import FetchError
    monkeypatch.setenv("LOCALAI_CHECK_KEY", KEY)
    asked = []

    def post(url, body, seconds=25):
        asked.append(url)
        if "ethereum-rpc" in url:  # 1 ETH and 5 USDT; the other tokens are 0
            return [{"id": 0, "result": hex(10 ** 18)}, {"id": 1, "result": "0x" + format(5 * 10 ** 6, "064x")}] + \
                [{"id": n, "result": "0x" + "0" * 64} for n in range(2, 12)]
        if "solana" in url:
            if body["method"] == "getBalance":
                return {"result": {"value": 2 * 10 ** 9}}
            return {"result": {"value": [] if "zQ" in body["params"][1]["programId"] else [
                {"account": {"data": {"parsed": {"info": {"mint": m, "tokenAmount": {"decimals": d, "uiAmountString": "10"}}}}}}
                for m, d in (("GOOD", 6), ("BAIT", 6), ("PICTURE", 0), ("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", 6))]}}
        raise FetchError("down")
    monkeypatch.setattr(wallets, "_post", post)
    monkeypatch.setattr(wallets, "token_prices", lambda platform, addrs: {"GOOD": {"price": 3.0, "change": 0}} if "GOOD" in addrs else {})
    t, h = TestClient(check.app), {"x-check-key": KEY}
    r = t.post("/wallet", json={"address": ADDR}, headers=h).json()
    assert [(a["network"], a["symbol"], a["amount"], a["yahoo"]) for a in r["assets"]] == [("Ethereum", "ETH", 1.0, "ETH-USD"), ("Ethereum", "USDT", 5.0, "USDT-USD")]
    assert set(r["failed"]) == {"BNB Chain", "Arbitrum", "Optimism", "Base", "Polygon", "Avalanche"}
    r = t.post("/wallet", json={"address": "vines1vzrYbzLMRdu58ou5XTby4qAqVRLmqo36NKPTg"}, headers=h).json()
    assert [(a["symbol"], a["amount"], a["coin"]) for a in r["assets"]] == [("SOL", 2.0, ""), ("GOOD…GOOD", 10.0, "solana:GOOD"), ("USDC", 10.0, "")]
    assert t.post("/wallet", json={"address": "not a wallet address at all"}, headers=h).status_code == 400
    assert t.post("/wallet", json={"address": ADDR}).status_code == 403
    assert all("publicnode.com" in u or "solana.com" in u for u in asked)
