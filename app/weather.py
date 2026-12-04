"""Weather from Open-Meteo. No AI is involved, so the numbers cannot be made up."""
import json
import threading
import time
import re
from datetime import date, timedelta
from urllib.parse import urlencode

from . import config, when
from .netguard import FetchError, fetch

CODES = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers", 81: "Showers",
    82: "Heavy showers", 85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm",
    96: "Thunderstorm, hail", 99: "Thunderstorm, hail",
}


def _get(url, **q):
    return json.loads(fetch(url + "?" + urlencode(q))[0])


def _n(v, unit=""):
    return "?" if v is None else f"{round(v)}{unit}"


def chosen():
    return [p for p in config.load_interests()["places"] if p["weather"]]


# words in weather questions that are not a place
NOT_PLACE = set("""weather forecast forecasts what whats what's how hows how's is it its it's the a an be will would going to like look
looks tell me show give please temperature temperatures temp rain raining rainy snow snowing snowy sunny sun warm cold hot wind windy
outside there do does i we need umbrella jacket coat should and of for in at on over during expected expect gonna get any chance
can could you about from until till between ilm ilma ilmateade ilmaennustus milline mis kas tuleb sajab vihma lund on saab olema
kuidas palju sooja külma tuult päike päikest ja""".split())


def place_in(text):
    """(place, sure). 'sure' is False when the place is only a guess from leftover words."""
    t = re.sub(r"[?!,;]+", " ", text).strip()
    m = re.search(r"(?i)\b(?:in|at|near|for|around)\s+([^\W\d][\w'. -]{1,60})$", t) or \
        re.search(r"(?i)\b(?:in|at|near)\s+([^\W\d][\w'.-]+(?:\s+[^\W\d][\w'.-]+){0,2})", t)
    if m:
        words = [w for w in m[1].split() if w.lower().strip(".") not in NOT_PLACE]
        if words:
            return " ".join(words).strip(" .")[:100], True
    words = [w for w in re.findall(r"[^\W\d][\w'.-]*", t) if w.lower().strip(".") not in NOT_PLACE]
    return (" ".join(words)[:100], False) if 0 < len(words) <= 3 else ("", False)


def answer(text, hint=""):
    """A weather question in plain words: which days, and which place."""
    today = date.today()
    got = when.read(text, today)
    first, last, rest = got if got else (today, today + timedelta(days=6), text)
    note = ""
    if last < today:
        return "I can only give forecasts, not past weather. Ask about today or a day after it."
    end = today + timedelta(days=when.REACH - 1)
    if first > end:
        return f"Forecasts reach only {when.REACH} days ahead, up to {when.describe(end, end, today)}. Ask again closer to the day."
    if last > end:
        note = f"Forecasts reach only {when.REACH} days ahead, so this ends on {when.describe(end, end, today)}.\n\n"
        last = end
    first = max(first, today)
    place, sure = place_in(hint) if hint.strip() else place_in(rest)
    sure = sure or bool(hint.strip())
    if place:
        try:
            return note + forecast(place, start=first, end=last)
        except FetchError:
            if sure:
                raise
    return note + forecast(start=first, end=last)


def forecast(place="", days=7, start=None, end=None):
    """One named place, or every place chosen for weather in Options."""
    start = start or date.today()
    end = end or start + timedelta(days=days - 1)
    if place.strip():
        return _one({"name": place.strip()[:100], "lat": None, "lon": None, "country": ""}, start, end) + _source()
    mine = chosen()
    if not mine:
        raise FetchError("Choose a place for weather in Options, or type one here.")
    out, bad = [], []
    for p in mine:
        try:
            out.append(_one(p, start, end))
        except FetchError as e:
            bad.append(f"Weather for {p['name']} is not available: {e}")
    if not out:
        raise FetchError(" ".join(bad))
    return "\n\n".join(out + bad) + _source()


_cache, _lock = {}, threading.Lock()


def now():
    """Current weather for up to three chosen places, for the home screen."""
    out = []
    for p in chosen()[:3]:
        k = (p["name"], p["lat"], p["lon"])
        with _lock:
            old = _cache.get(k)
        if old and time.monotonic() - old[0] < 900:
            out.append(old[1])
            continue
        try:
            q = _find(p)
            c = _get("https://api.open-meteo.com/v1/forecast", latitude=q["lat"], longitude=q["lon"],
                     current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day",
                     wind_speed_unit="ms", timezone="auto")["current"]
            r = {"name": p["name"], "temp": _n(c["temperature_2m"], "°"), "feels": _n(c["apparent_temperature"], "°"),
                 "wind": _n(c["wind_speed_10m"], " m/s"), "text": CODES.get(c["weather_code"], "?"),
                 "code": c["weather_code"], "day": bool(c["is_day"])}
        except (FetchError, KeyError, TypeError, ValueError):
            out.append(old[1] if old else {"name": p["name"], "temp": None})
            continue
        with _lock:
            _cache[k] = (time.monotonic(), r)
        out.append(r)
    return out


def _source():
    return "\n\nSource: [Open-Meteo](https://open-meteo.com/)"


def _find(p):
    if p["lat"] is None:
        found = _get("https://geocoding-api.open-meteo.com/v1/search", name=p["name"], count=10).get("results")
        if not found:
            raise FetchError(f"I could not find a place called {p['name']}.")
        # the exact name first, then places in the user's own countries; the service lists bigger places first
        mine = {x["code"] for x in config.load_interests()["places"] if x["code"]}
        want = when.fold(p["name"])
        best = min(range(len(found)), key=lambda i: (when.fold(found[i]["name"]) != want, found[i].get("country_code") not in mine, i))
        f = found[best]
        p = {"name": f["name"], "country": f.get("country", ""), "lat": f["latitude"], "lon": f["longitude"]}
    return p


SLOTS = [(3, "Night"), (9, "Morning"), (15, "Afternoon"), (21, "Evening")]


def _one(p, start, end):
    p = _find(p)
    single = start == end
    q = {"latitude": p["lat"], "longitude": p["lon"], "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
         "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
         "wind_speed_unit": "ms", "timezone": "auto", "start_date": start.isoformat(), "end_date": end.isoformat()}
    if single:
        q["hourly"] = "temperature_2m,weather_code,precipitation_probability,wind_speed_10m"
    d = _get("https://api.open-meteo.com/v1/forecast", **q)
    c, day = d["current"], d["daily"]
    title = ", ".join(x for x in (p["name"], p["country"]) if x)
    out = [f"## Weather in {title}, {when.describe(start, end, date.fromisoformat(c['time'][:10]) if c.get('time') else None)}", ""]
    if c.get("time", "")[:10] == start.isoformat() or not c.get("time"):
        out += [f"**Now:** {CODES.get(c['weather_code'], '?')}, {_n(c['temperature_2m'], ' °C')} "
                f"(feels like {_n(c['apparent_temperature'], ' °C')}), wind {_n(c['wind_speed_10m'], ' m/s')}", ""]
    if single and d.get("hourly"):
        h, now = d["hourly"], c.get("time", "")[:13]
        out += [f"**Whole day:** {CODES.get(day['weather_code'][0], '?')}, {_n(day['temperature_2m_min'][0])} to "
                f"{_n(day['temperature_2m_max'][0], ' °C')}, rain or snow chance {_n(day['precipitation_probability_max'][0], '%')}", "",
                "| Time | Weather | Temperature | Rain or snow chance | Wind |", "|---|---|---|---|---|"]
        for hour, name in SLOTS:
            k = f"{day['time'][0]}T{hour:02d}:00"
            if k not in h["time"] or k[:13] < now[:13] and now[:10] == k[:10] and hour + 3 <= int(now[11:13] or 0):
                continue
            i = h["time"].index(k)
            out.append(f"| {name} ({hour}:00) | {CODES.get(h['weather_code'][i], '?')} | {_n(h['temperature_2m'][i], ' °C')} "
                       f"| {_n(h['precipitation_probability'][i], '%')} | {_n(h['wind_speed_10m'][i], ' m/s')} |")
        return "\n".join(out)
    out += ["| Day | Weather | Low to high | Rain or snow chance | Wind |", "|---|---|---|---|---|"]
    for i, t in enumerate(day["time"]):
        out.append(
            f"| {date.fromisoformat(t).strftime('%a %d %b')} | {CODES.get(day['weather_code'][i], '?')} "
            f"| {_n(day['temperature_2m_min'][i])} to {_n(day['temperature_2m_max'][i], ' °C')} "
            f"| {_n(day['precipitation_probability_max'][i], '%')} | {_n(day['wind_speed_10m_max'][i], ' m/s')} |")
    return "\n".join(out)
