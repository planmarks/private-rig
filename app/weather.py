"""Weather from Open-Meteo. No AI is involved, so the numbers cannot be made up."""
import json
import threading
import time
from datetime import date
from urllib.parse import urlencode

from . import config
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


def forecast(place="", days=7):
    """One named place, or every place chosen for weather in Options."""
    if place.strip():
        return _one({"name": place.strip()[:100], "lat": None, "lon": None, "country": ""}, days) + _source()
    mine = chosen()
    if not mine:
        raise FetchError("Choose a place for weather in Options, or type one here.")
    out, bad = [], []
    for p in mine:
        try:
            out.append(_one(p, days))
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
        found = _get("https://geocoding-api.open-meteo.com/v1/search", name=p["name"], count=1).get("results")
        if not found:
            raise FetchError(f"I could not find a place called {p['name']}.")
        p = {"name": found[0]["name"], "country": found[0].get("country", ""),
             "lat": found[0]["latitude"], "lon": found[0]["longitude"]}
    return p


def _one(p, days):
    p = _find(p)
    d = _get(
        "https://api.open-meteo.com/v1/forecast", latitude=p["lat"], longitude=p["lon"],
        current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
        wind_speed_unit="ms", timezone="auto", forecast_days=days)
    c, day = d["current"], d["daily"]
    title = ", ".join(x for x in (p["name"], p["country"]) if x)
    out = [
        f"## Weather in {title}", "",
        f"**Now:** {CODES.get(c['weather_code'], '?')}, {_n(c['temperature_2m'], ' °C')} "
        f"(feels like {_n(c['apparent_temperature'], ' °C')}), wind {_n(c['wind_speed_10m'], ' m/s')}", "",
        "| Day | Weather | Low to high | Rain or snow chance | Wind |", "|---|---|---|---|---|"]
    for i, t in enumerate(day["time"]):
        out.append(
            f"| {date.fromisoformat(t).strftime('%a %d %b')} | {CODES.get(day['weather_code'][i], '?')} "
            f"| {_n(day['temperature_2m_min'][i])} to {_n(day['temperature_2m_max'][i], ' °C')} "
            f"| {_n(day['precipitation_probability_max'][i], '%')} | {_n(day['wind_speed_10m_max'][i], ' m/s')} |")
    return "\n".join(out)
