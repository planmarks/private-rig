"""First-time choices, asked by the installer."""
import copy
import sys

from . import config, places
from .netguard import FetchError


def model(name):
    config.update(lambda s: s["models"].update({t: name for t in config.TOOLS}))


def interests(city=None):
    """Starter news settings. Without a city there is no weather and no local news."""
    d = copy.deepcopy(config.INTERESTS)
    home = set(places.FEEDS["EE"])  # the built-in list is Estonian; keep only the general part
    d["feeds"] = [f for f in d["feeds"] if f not in home]
    d["source_notes"] = {k: v for k, v in d["source_notes"].items() if k not in places.NOTES["EE"]}
    d["places"] = []
    if city:
        keys = ("name", "country", "code", "kind", "lat", "lon", "words")
        d["places"].append({**{k: city[k] for k in keys}, "news": city["kind"] == "country", "weather": True, "search": False})
        if city["kind"] != "country" and city["country"]:
            try:
                land = [p for p in places.find(city["country"]) if p["kind"] == "country" and p["code"] == city["code"]]
            except FetchError:
                land = []
            if land:
                d["places"].append({**{k: land[0][k] for k in keys}, "news": True, "weather": False, "search": False})
        d["feeds"] = city["feeds"] + [f for f in d["feeds"] if f not in city["feeds"]]
        d["source_notes"] = {**city["notes"], **d["source_notes"]}
    return d


def ask_place(ask=input):
    while True:
        text = ask("Your city, for weather and local news (Enter to skip): ").strip()
        if not text:
            return None
        try:
            found = places.find(text)[:6]
        except FetchError as e:
            print(f"The place search did not work ({e}). You can set this in Options later.")
            return None
        for i, p in enumerate(found, 1):
            print(f"  {i}. " + ", ".join(dict.fromkeys(x for x in (p["name"], p["area"], p["country"]) if x)))
        if not found:
            print("Nothing found. Try the English name.")
            continue
        n = ask("Number of your place (Enter to search again): ").strip()
        if n.isdigit() and 1 <= int(n) <= len(found):
            return found[int(n) - 1]


if __name__ == "__main__":
    if sys.argv[1] == "model":
        model(sys.argv[2])
    elif sys.argv[1] == "place":
        config.save_interests(interests(ask_place()))
