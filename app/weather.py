"""Weather from Open-Meteo. No AI is involved, so the numbers cannot be made up."""
import json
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


def forecast(place="", days=7):
    place = (place or config.load_interests()["location"]).strip()
    if not place:
        raise FetchError("Set your location in Options first.")
    found = _get("https://geocoding-api.open-meteo.com/v1/search", name=place, count=1).get("results")
    if not found:
        raise FetchError(f"I could not find a place called {place}.")
    p = found[0]
    d = _get(
        "https://api.open-meteo.com/v1/forecast", latitude=p["latitude"], longitude=p["longitude"],
        current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
        wind_speed_unit="ms", timezone="auto", forecast_days=days)
    c, day = d["current"], d["daily"]
    out = [
        f"## Weather in {p['name']}, {p.get('country', '')}", "",
        f"**Now:** {CODES.get(c['weather_code'], '?')}, {_n(c['temperature_2m'], ' °C')} "
        f"(feels like {_n(c['apparent_temperature'], ' °C')}), wind {_n(c['wind_speed_10m'], ' m/s')}", "",
        "| Day | Weather | Low to high | Rain or snow chance | Wind |", "|---|---|---|---|---|"]
    for i, t in enumerate(day["time"]):
        out.append(
            f"| {date.fromisoformat(t).strftime('%a %d %b')} | {CODES.get(day['weather_code'][i], '?')} "
            f"| {_n(day['temperature_2m_min'][i])} to {_n(day['temperature_2m_max'][i], ' °C')} "
            f"| {_n(day['precipitation_probability_max'][i], '%')} | {_n(day['wind_speed_10m_max'][i], ' m/s')} |")
    return "\n".join(out + ["", "Source: [Open-Meteo](https://open-meteo.com/)"])
