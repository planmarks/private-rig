"""What a public wallet address holds, read from public blockchain services. Only the online check helper uses this.

My Space sends one address at a time: never the wallet's name, amounts or totals. Nothing here can move money:
an address only lets anyone read what the blockchain already shows to everyone.

Ethereum-style addresses are checked on several networks at once, through public nodes (publicnode.com), for the coin
of each network and a short list of well-known tokens. Unknown tokens are left out there, so tokens that strangers send
to wallets as bait never show. On Solana and Aptos every token is read, but only those with a price at CoinGecko are kept.
"""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .netguard import FetchError, fetch

EVM = re.compile(r"0x[0-9a-fA-F]{40}")
APTOS = re.compile(r"0x[0-9a-fA-F]{1,64}")
BITCOIN = re.compile(r"(bc1[02-9ac-hj-np-z]{11,71})|[13][1-9A-HJ-NP-Za-km-z]{24,34}")
TRON = re.compile(r"T[1-9A-HJ-NP-Za-km-z]{33}")
SOLANA = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
CHAINS = {"evm": "Ethereum and similar", "bitcoin": "Bitcoin", "aptos": "Aptos", "solana": "Solana", "tron": "Tron"}


def chain_of(address):
    """Which blockchain an address belongs to, from its look, or ''."""
    a = address.strip()
    if EVM.fullmatch(a):
        return "evm"
    if APTOS.fullmatch(a):
        return "aptos"
    if BITCOIN.fullmatch(a.lower() if a.lower().startswith("bc1") else a):
        return "bitcoin"
    if TRON.fullmatch(a):
        return "tron"
    if SOLANA.fullmatch(a):
        return "solana"
    return ""


def _post(url, body, seconds=25):
    raw = fetch(url, headers={"Accept": "application/json", "Content-Type": "application/json"}, body=json.dumps(body).encode(),
                seconds=seconds, kinds=("json",), max_bytes=3_000_000)[0]
    return json.loads(raw)


def _get(url, seconds=25):
    return json.loads(fetch(url, headers={"Accept": "application/json"}, seconds=seconds, kinds=("json",))[0])


def _asset(network, symbol, name, amount, yahoo="", coin="", price=None):
    return {"network": network, "symbol": symbol, "name": name, "amount": amount, "yahoo": yahoo, "coin": coin, "price": price}


# ---------- Ethereum and the networks that use the same addresses

# (network, publicnode name, coin, its Yahoo symbol)
NETWORKS = [("Ethereum", "ethereum-rpc", "ETH", "ETH-USD"), ("BNB Chain", "bsc-rpc", "BNB", "BNB-USD"),
            ("Arbitrum", "arbitrum-one-rpc", "ETH", "ETH-USD"), ("Optimism", "optimism-rpc", "ETH", "ETH-USD"),
            ("Base", "base-rpc", "ETH", "ETH-USD"), ("Polygon", "polygon-bor-rpc", "POL", "POL28321-USD"),
            ("Avalanche", "avalanche-c-chain-rpc", "AVAX", "AVAX-USD")]
# well-known tokens: (symbol, contract, decimals, Yahoo symbol). Each was checked on its network (its symbol and decimals).
TOKENS = {
    "Ethereum": [("USDT", "0xdac17f958d2ee523a2206206994597c13d831ec7", 6, "USDT-USD"),
                 ("USDC", "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", 6, "USDC-USD"),
                 ("DAI", "0x6b175474e89094c44da98b954eedeac495271d0f", 18, "DAI-USD"),
                 ("WETH", "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", 18, "ETH-USD"),
                 ("WBTC", "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599", 8, "WBTC-USD"),
                 ("LINK", "0x514910771af9ca656af840dff83e8264ecf986ca", 18, "LINK-USD"),
                 ("UNI", "0x1f9840a85d5af5bf1d1762f925bdaddc4201f984", 18, "UNI7083-USD"),
                 ("SHIB", "0x95ad61b0a150d79219dcf64e1e6cc01f0b64c4ce", 18, "SHIB-USD"),
                 ("CRO", "0xa0b73e1ff0b80914ab6fe0444e65848c4c34450b", 8, "CRO-USD"),
                 ("POL", "0x455e53cbb86018ac2b8092fdcd39d8444affc3f6", 18, "POL28321-USD"),
                 ("MATIC", "0x7d1afa7b718fb893db30a3abc0cfc608aacfebb0", 18, "POL28321-USD")],
    "BNB Chain": [("USDT", "0x55d398326f99059ff775485246999027b3197955", 18, "USDT-USD"),
                  ("USDC", "0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d", 18, "USDC-USD"),
                  ("ETH", "0x2170ed0880ac9a755fd29b2688956bd959f933f8", 18, "ETH-USD"),
                  ("LINK", "0xf8a0bf9cf54bb92f17374d9e9a321e6a111a51bd", 18, "LINK-USD"),
                  ("UNI", "0xbf5140a22578168fd562dccf235e5d43a02ce9b1", 18, "UNI7083-USD")],
    "Arbitrum": [("USDT", "0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9", 6, "USDT-USD"),
                 ("USDC", "0xaf88d065e77c8cc2239327c5edb3a432268e5831", 6, "USDC-USD"),
                 ("USDC.e", "0xff970a61a04b1ca14834a43f5de4533ebddb5cc8", 6, "USDC-USD"),
                 ("ARB", "0x912ce59144191c1204e64559fe8253a0e49e6548", 18, "ARB11841-USD"),
                 ("LINK", "0xf97f4df75117a78c1a5a0dbb814af92458539fb4", 18, "LINK-USD"),
                 ("UNI", "0xfa7f8980b0f1e64a2062791cc3b0871572f1f7f0", 18, "UNI7083-USD"),
                 ("WETH", "0x82af49447d8a07e3bd95bd0d56f35241523fbab1", 18, "ETH-USD"),
                 ("WBTC", "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f", 8, "WBTC-USD"),
                 ("DAI", "0xda10009cbd5d07dd0cecc66161fc93d7c9000da1", 18, "DAI-USD")],
    "Optimism": [("USDT", "0x94b008aa00579c1307b0ef2c499ad98a8ce58e58", 6, "USDT-USD"),
                 ("USDC", "0x0b2c639c533813f4aa9d7837caf62653d097ff85", 6, "USDC-USD"),
                 ("OP", "0x4200000000000000000000000000000000000042", 18, "OP-USD"),
                 ("LINK", "0x350a791bfc2c21f9ed5d10980dad2e2638ffa7f6", 18, "LINK-USD"),
                 ("WETH", "0x4200000000000000000000000000000000000006", 18, "ETH-USD"),
                 ("DAI", "0xda10009cbd5d07dd0cecc66161fc93d7c9000da1", 18, "DAI-USD")],
    "Base": [("USDC", "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", 6, "USDC-USD"),
             ("WETH", "0x4200000000000000000000000000000000000006", 18, "ETH-USD"),
             ("LINK", "0x88fb150bdc53a65fe94dea0c9ba0a6daf8c6e196", 18, "LINK-USD"),
             ("DAI", "0x50c5725949a6f0c72e6c4a641f24049a917db0cb", 18, "DAI-USD")],
    "Polygon": [("USDT", "0xc2132d05d31c914a87c6611c10748aeb04b58e8f", 6, "USDT-USD"),
                ("USDC", "0x3c499c542cef5e3811e1192ce70d8cc03d5c3359", 6, "USDC-USD"),
                ("USDC.e", "0x2791bca1f2de4661ed88a30c99a7a9449aa84174", 6, "USDC-USD"),
                ("WETH", "0x7ceb23fd6bc0add59e62ac25578270cff1b9f619", 18, "ETH-USD"),
                ("WBTC", "0x1bfd67037b42cf73acf2047067bd4f2c47d9bfd6", 8, "WBTC-USD"),
                ("LINK", "0x53e0bca35ec356bd5dddfebbd1fc0fd03fabad39", 18, "LINK-USD"),
                ("DAI", "0x8f3cf7ad23cd3cadbd9735aff958023239c6a063", 18, "DAI-USD")],
    "Avalanche": [("USDT", "0x9702230a8ea53601f5cd2dc00fdbc13d4df4a8c7", 6, "USDT-USD"),
                  ("USDC", "0xb97ef9ef8734c71904d8002f8b6bc66dd9c48a6e", 6, "USDC-USD"),
                  ("LINK", "0x5947bb275c521040051d82396192181b413227a3", 18, "LINK-USD")],
}
NAMES = {"ETH": "Ether", "BNB": "BNB", "POL": "Polygon", "AVAX": "Avalanche", "USDT": "Tether", "USDC": "USD Coin",
         "USDC.e": "USD Coin (bridged)", "DAI": "Dai", "WETH": "Wrapped Ether", "WBTC": "Wrapped Bitcoin", "LINK": "Chainlink",
         "UNI": "Uniswap", "SHIB": "Shiba Inu", "CRO": "Cronos", "MATIC": "Polygon (old MATIC)", "ARB": "Arbitrum", "OP": "Optimism",
         "BTC": "Bitcoin", "APT": "Aptos", "SOL": "Solana", "TRX": "Tron"}


def _int(hexed):
    return int(hexed, 16) if isinstance(hexed, str) and re.fullmatch(r"0x[0-9a-fA-F]{0,64}", hexed) and len(hexed) > 2 else 0


def _evm_one(address, network, node, coin, yahoo):
    toks = TOKENS.get(network, [])
    data = "0x70a08231" + "0" * 24 + address[2:].lower()  # balanceOf(address)
    batch = [{"jsonrpc": "2.0", "id": 0, "method": "eth_getBalance", "params": [address, "latest"]}]
    batch += [{"jsonrpc": "2.0", "id": n + 1, "method": "eth_call", "params": [{"to": t[1], "data": data}, "latest"]} for n, t in enumerate(toks)]
    got = _post(f"https://{node}.publicnode.com", batch)
    if not isinstance(got, list):
        raise FetchError("No answer")
    res = {x.get("id"): x.get("result") for x in got if isinstance(x, dict)}
    if 0 not in res or res[0] is None:
        raise FetchError("No balance")
    out = []
    if _int(res[0]):
        out.append(_asset(network, coin, NAMES[coin], _int(res[0]) / 10 ** 18, yahoo))
    for n, (sym, _, dec, y) in enumerate(toks):
        v = _int(res.get(n + 1))
        if v:
            out.append(_asset(network, sym, NAMES.get(sym, sym), v / 10 ** dec, y))
    return out


def _evm(address):
    with ThreadPoolExecutor(len(NETWORKS)) as ex:
        jobs = [(n[0], ex.submit(_evm_one, address, *n)) for n in NETWORKS]
    assets, failed = [], []
    for network, job in jobs:
        try:
            assets += job.result()
        except (FetchError, ValueError, TypeError, KeyError):
            failed.append(network)
    return assets, failed


# ---------- Bitcoin

def _bitcoin(address):
    for site in ("https://mempool.space/api/address/", "https://blockstream.info/api/address/"):
        try:
            d = _get(site + address)
            sats = sum(d[k]["funded_txo_sum"] - d[k]["spent_txo_sum"] for k in ("chain_stats", "mempool_stats"))
            return ([_asset("Bitcoin", "BTC", "Bitcoin", sats / 1e8, "BTC-USD")] if sats > 0 else []), []
        except (FetchError, ValueError, KeyError, TypeError):
            continue
    return [], ["Bitcoin"]


# ---------- CoinGecko prices for tokens found on Solana and Aptos (free, but it allows only a few questions a minute)

_prices, _plock = {}, threading.Lock()
FRESH = 600


def token_prices(platform, addresses):
    """{address: {price, change}} in US dollars. Addresses without a price are left out."""
    now, out, ask = time.monotonic(), {}, []
    with _plock:
        for a in addresses:
            old = _prices.get((platform, a))
            if old and now - old[0] < FRESH:
                if old[1]:
                    out[a] = old[1]
            else:
                ask.append(a)
    for n in range(0, len(ask), 50):
        part = ask[n:n + 50]
        try:
            got = _get(f"https://api.coingecko.com/api/v3/simple/token_price/{platform}?contract_addresses={','.join(part)}"
                       "&vs_currencies=usd&include_24hr_change=true")
        except (FetchError, ValueError):
            for a in part:  # no answer is not "no price": keep what was known
                with _plock:
                    old = _prices.get((platform, a))
                if old and old[1]:
                    out[a] = old[1]
            continue
        low = {k.lower(): v for k, v in got.items()} if isinstance(got, dict) else {}
        for a in part:
            v = low.get(a.lower()) or {}
            p = v.get("usd") if isinstance(v.get("usd"), (int, float)) else None
            one = {"price": p, "change": v.get("usd_24h_change") if isinstance(v.get("usd_24h_change"), (int, float)) else None} if p else None
            with _plock:
                _prices[(platform, a)] = (now, one)
            if one:
                out[a] = one
    return out


# ---------- Solana

SOL_RPC = "https://api.mainnet-beta.solana.com"
SOL_PROGRAMS = ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
SOL_KNOWN = {"EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": ("USDC", "USDC-USD")}


def _solana(address):
    rpc = lambda m, p: _post(SOL_RPC, {"jsonrpc": "2.0", "id": 1, "method": m, "params": p})["result"]  # noqa: E731
    try:
        lamports = rpc("getBalance", [address])["value"]
        mints = {}
        for prog in SOL_PROGRAMS:
            for acc in rpc("getTokenAccountsByOwner", [address, {"programId": prog}, {"encoding": "jsonParsed"}])["value"][:300]:
                info = acc["account"]["data"]["parsed"]["info"]
                amt = info["tokenAmount"]
                if amt.get("decimals") and float(amt.get("uiAmountString") or 0) > 0:  # 0 decimals: a picture (NFT)
                    mints[info["mint"]] = mints.get(info["mint"], 0) + float(amt["uiAmountString"])
    except (FetchError, ValueError, KeyError, TypeError):
        return [], ["Solana"]
    out = [_asset("Solana", "SOL", "Solana", lamports / 1e9, "SOL-USD")] if lamports else []
    priced = token_prices("solana", [m for m in mints if m not in SOL_KNOWN])
    for m, amount in mints.items():
        if m in SOL_KNOWN:
            sym, y = SOL_KNOWN[m]
            out.append(_asset("Solana", sym, NAMES.get(sym, sym), amount, y))
        elif m in priced:
            out.append(_asset("Solana", m[:4] + "…" + m[-4:], "Solana token " + m[:4] + "…" + m[-4:], amount, "", "solana:" + m, priced[m]))
    return out, []


# ---------- Aptos

APTOS_NODE = "https://api.mainnet.aptoslabs.com/v1"
APT_TYPES = {"0x1::aptos_coin::AptosCoin", "0xa", "0x000000000000000000000000000000000000000000000000000000000000000a"}


def _aptos(address):
    full = "0x" + address[2:].lower().rjust(64, "0")
    try:
        apt = int(_post(APTOS_NODE + "/view", {"function": "0x1::coin::balance", "type_arguments": ["0x1::aptos_coin::AptosCoin"],
                                               "arguments": [full]})[0])
    except FetchError as e:
        if e.status != 400:  # 400: the account was never used, so it holds nothing
            return [], ["Aptos"]
        apt = 0
    except (ValueError, IndexError, TypeError):
        return [], ["Aptos"]
    out = [_asset("Aptos", "APT", "Aptos", apt / 1e8, "APT21794-USD")] if apt else []
    q = ("query($a:String){current_fungible_asset_balances(where:{owner_address:{_eq:$a},amount:{_gt:0}},limit:100)"
         "{amount asset_type metadata{symbol name decimals}}}")
    try:
        rows = _post(APTOS_NODE + "/graphql", {"query": q, "variables": {"a": full}})["data"]["current_fungible_asset_balances"]
    except (FetchError, ValueError, KeyError, TypeError):
        return out, ["Aptos tokens"]
    rows = [r for r in rows if isinstance(r, dict) and r.get("asset_type") not in APT_TYPES and r.get("metadata")]
    priced = token_prices("aptos", [r["asset_type"] for r in rows])
    for r in rows:
        if r["asset_type"] in priced:
            m = r["metadata"]
            sym = str(m.get("symbol") or "?")[:12]
            out.append(_asset("Aptos", sym, str(m.get("name") or sym)[:60], int(r["amount"]) / 10 ** int(m.get("decimals") or 0), "",
                              "aptos:" + r["asset_type"], priced[r["asset_type"]]))
    return out, []


# ---------- Tron: TRX and Tether

TRON_USDT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"


def _tron(address):
    try:
        rows = _get("https://api.trongrid.io/v1/accounts/" + address)["data"]
    except (FetchError, ValueError, KeyError, TypeError):
        return [], ["Tron"]
    if not rows:
        return [], []  # never used
    a, out = rows[0], []
    if a.get("balance"):
        out.append(_asset("Tron", "TRX", "Tron", int(a["balance"]) / 1e6, "TRX-USD"))
    usdt = sum(int(v) for t in a.get("trc20") or [] for k, v in t.items() if k == TRON_USDT)
    if usdt:
        out.append(_asset("Tron", "USDT", "Tether", usdt / 1e6, "USDT-USD"))
    return out, []


READERS = {"evm": _evm, "bitcoin": _bitcoin, "aptos": _aptos, "solana": _solana, "tron": _tron}


def holdings(address, chain=""):
    """{chain, assets: [...], failed: [networks that did not answer]}. Amounts of 0 are left out."""
    chain = chain or chain_of(address)
    if chain not in READERS or chain != chain_of(address) and not (chain == "aptos" and EVM.fullmatch(address)):
        raise ValueError("This address cannot be read.")
    assets, failed = READERS[chain](address.strip())
    return {"chain": chain, "assets": assets, "failed": failed}


def coin_prices(coins):
    """Fresh prices for tokens found earlier: 'solana:<mint>' or 'aptos:<type>'."""
    by = {}
    for c in coins:
        platform, _, a = c.partition(":")
        if platform in ("solana", "aptos") and a:
            by.setdefault(platform, []).append(a)
    out = {}
    for platform, addrs in by.items():
        for a, p in token_prices(platform, addrs).items():
            out[f"{platform}:{a}"] = p
    return out
