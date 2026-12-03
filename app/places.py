"""Finds cities and countries, and suggests English news feeds for some countries."""
import json
from urllib.parse import urlencode

from .netguard import fetch

# words that also point to a country in a headline
WORDS = {
    "EE": ["Estonian", "Estonians", "Tallinn"], "LV": ["Latvian", "Latvians", "Riga"],
    "LT": ["Lithuanian", "Lithuanians", "Vilnius"], "RU": ["Russian", "Russians", "Moscow", "Kremlin"],
    "FI": ["Finnish", "Finns", "Helsinki"], "SE": ["Swedish", "Swedes", "Stockholm"],
    "NO": ["Norwegian", "Norwegians", "Oslo"], "DK": ["Danish", "Danes", "Copenhagen"],
    "PL": ["Polish", "Poles", "Warsaw"], "UA": ["Ukrainian", "Ukrainians", "Kyiv"],
    "BY": ["Belarusian", "Belarusians", "Minsk"], "DE": ["German", "Germans", "Berlin"],
    "FR": ["French", "Paris"], "GB": ["British", "Britain", "UK", "London"],
    "US": ["American", "Americans", "U.S.", "Washington"], "ES": ["Spanish", "Madrid"], "IT": ["Italian", "Italians", "Rome"],
    "NL": ["Dutch", "Amsterdam"], "BE": ["Belgian", "Brussels"], "CZ": ["Czech", "Czechs", "Prague"],
    "SK": ["Slovak", "Bratislava"], "HU": ["Hungarian", "Budapest"], "RO": ["Romanian", "Bucharest"],
    "BG": ["Bulgarian", "Sofia"], "GR": ["Greek", "Athens"], "PT": ["Portuguese", "Lisbon"], "IE": ["Irish", "Dublin"],
    "CH": ["Swiss", "Bern"], "AT": ["Austrian", "Vienna"], "TR": ["Turkish", "Ankara"], "GE": ["Georgian", "Tbilisi"],
    "CN": ["Chinese", "Beijing"], "JP": ["Japanese", "Tokyo"], "IN": ["Indian", "New Delhi"], "IL": ["Israeli"],
    "CA": ["Canadian", "Ottawa"], "AU": ["Australian", "Canberra"],
}
# all of these were opened successfully on 2026-12-03
FEEDS = {
    "EE": ["https://news.err.ee/rss", "https://estonianworld.com/feed/"],
    "LV": ["https://eng.lsm.lv/rss/"],
    "LT": ["https://www.lrt.lt/en/news-in-english?rss"],
    "RU": ["https://www.themoscowtimes.com/rss/news", "https://meduza.io/rss/en/all"],
    "FI": ["https://feeds.yle.fi/uutiset/v1/recent.rss?publisherIds=YLE_NEWS"],
    "UA": ["https://www.ukrinform.net/rss/block-lastnews", "https://kyivindependent.com/news-archive/rss/"],
    "PL": ["https://notesfrompoland.com/feed/"],
    "SE": ["https://feeds.thelocal.com/rss/se"],
    "NO": ["https://feeds.thelocal.com/rss/no"],
    "DE": ["https://feeds.thelocal.com/rss/de"],
    "GB": ["https://feeds.bbci.co.uk/news/uk/rss.xml"],
    "US": ["https://feeds.npr.org/1001/rss.xml"],
}
NOTES = {
    "EE": {"err.ee": "Estonian public broadcaster, paid for by the state."},
    "LV": {"lsm.lv": "Latvian public broadcaster."},
    "LT": {"lrt.lt": "Lithuanian public broadcaster."},
    "RU": {"themoscowtimes.com": "Independent Russian news outlet that works from outside Russia. Critical of the Kremlin.",
           "meduza.io": "Independent Russian news outlet based in Latvia. Critical of the Kremlin."},
    "FI": {"yle.fi": "Finnish public broadcaster."},
    "UA": {"ukrinform.net": "Ukrainian state news agency."},
    "US": {"npr.org": "US non-profit public radio network."},
}


def find(text):
    raw = fetch("https://geocoding-api.open-meteo.com/v1/search?" + urlencode(
        {"name": text[:80], "count": 10, "language": "en"}))[0]
    out = []
    for r in json.loads(raw).get("results", []):
        kind = r.get("feature_code", "")
        code = r.get("country_code", "")
        if kind.startswith("PCL"):
            kind = "country"
        elif kind.startswith(("PPL", "ADM")) and kind != "PPLX":
            kind = "city" if kind.startswith("PPL") else "region"
        else:
            continue
        is_country = kind == "country"
        out.append({
            "name": r["name"], "country": r.get("country", ""), "area": r.get("admin1") or "", "code": code, "kind": kind,
            "lat": r["latitude"], "lon": r["longitude"], "words": WORDS.get(code, []) if is_country else [],
            "feeds": FEEDS.get(code, []), "notes": NOTES.get(code, {}), "news": True, "weather": not is_country,
            "search": False})
    return out[:8]
