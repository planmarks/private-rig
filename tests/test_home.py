import json

import httpx
import pytest
from test_private import c  # noqa: F401

from private import home as hm

KEY = "test-token-123"
URL = "http://192.168.1.50:8123"
CONFIGS = {
    "automation/1001": {"id": "1001", "alias": "Evening lights", "description": "Lights at dusk",
                        "triggers": [{"trigger": "sun", "event": "sunset", "offset": "-00:30:00"}],
                        "conditions": [{"condition": "state", "entity_id": "person.me", "state": "home"}],
                        "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.living_room", "light.kitchen"]}},
                                    {"delay": "00:05:00"}, {"choose": [{"sequence": [{"action": "scene.turn_on", "target": {"entity_id": "scene.cozy"}}]}]}]},
    # old style names, and a door lock
    "automation/1002": {"id": "1002", "alias": "Let the cleaner in", "trigger": [{"platform": "time", "at": "09:00"}],
                        "action": [{"service": "lock.unlock", "entity_id": "lock.front_door"}]},
    "script/movie_time": {"alias": "Movie time", "sequence": [{"action": "media_player.turn_on", "target": {"area_id": "living_room"}},
                                                             {"scene": "scene.cinema"}]},
}


class FakeHA:
    def __init__(self):
        self.calls, self.states = [], {
            "automation.evening_lights": ("on", {"id": "1001", "friendly_name": "Evening lights", "last_triggered": "2026-12-06T16:01:00+00:00"}),
            "automation.let_the_cleaner_in": ("on", {"id": "1002", "friendly_name": "Let the cleaner in"}),
            "automation.from_yaml": ("off", {"friendly_name": "From a YAML file"}),
            "script.movie_time": ("off", {"friendly_name": "Movie time"}),
            "light.kitchen": ("off", {"friendly_name": "Kitchen light"}),
            "person.me": ("home", {"friendly_name": "Me"}),
        }

    def __call__(self, req: httpx.Request):
        if req.headers.get("authorization") != f"Bearer {KEY}":
            return httpx.Response(401, json={"message": "Unauthorized"})
        p = req.url.path
        if p == "/api/":
            return httpx.Response(200, json={"message": "API running."})
        if p == "/api/config":
            return httpx.Response(200, json={"location_name": "Our flat", "version": "2026.12.1"})
        if p == "/api/states":
            return httpx.Response(200, json=[{"entity_id": k, "state": s, "attributes": a} for k, (s, a) in self.states.items()])
        if p.startswith("/api/states/"):
            k = p.rsplit("/", 1)[1]
            return httpx.Response(200, json={"entity_id": k, "state": self.states[k][0]}) if k in self.states else httpx.Response(404, json={"message": "Entity not found."})
        if p.startswith("/api/config/"):
            kind, _, i = p.removeprefix("/api/config/").split("/")
            got = CONFIGS.get(f"{kind}/{i}")
            return httpx.Response(200, json=got) if got else httpx.Response(404, json={"message": "Resource not found"})
        if p.startswith("/api/services/") and req.method == "POST":
            body = json.loads(req.content)
            self.calls.append((p.removeprefix("/api/services/"), body))
            if p.endswith("/turn_off") or p.endswith("/turn_on") and p.startswith("/api/services/automation"):
                k = body["entity_id"]
                self.states[k] = ("off" if p.endswith("off") else "on", self.states[k][1])
            return httpx.Response(200, json=[])
        return httpx.Response(404, json={"message": "Not found"})


@pytest.fixture()
def ha(monkeypatch):
    fake = FakeHA()
    monkeypatch.setattr(hm, "TRANSPORT", httpx.MockTransport(fake))
    yield fake
    hm.STATE.unlink(missing_ok=True)


def test_addresses_are_checked():
    assert hm.address("192.168.1.50") == URL and hm.address("https://10.0.0.2") == "https://10.0.0.2:443"
    assert hm.address("http://127.0.0.1:8123/") == "http://127.0.0.1:8123" and hm.address("[fd00::5]:8123") == "http://[fd00::5]:8123"
    assert hm.address("100.101.1.2:8123") == "http://100.101.1.2:8123"  # Tailscale
    for bad, why in [("homeassistant.local:8123", "number address"), ("8.8.8.8", "home network"), ("127.0.0.1:8081", "Local AI's own"),
                     ("http://192.168.1.50:8123/api", "only the address"), ("ftp://192.168.1.50", "only the address"),
                     ("169.254.1.1", "home network"), ("", "Write the address")]:
        with pytest.raises(hm.Trouble, match=why):
            hm.address(bad)


def test_connect_imports_and_describes(c, ha):  # noqa: F811
    assert "access token" in c.post("/api/home/connect", json={"url": "192.168.1.50", "token": "wrong"}).json()["detail"]
    assert not hm.STATE.exists()
    d = c.post("/api/home/connect", json={"url": "192.168.1.50", "token": KEY}).json()
    assert d["connected"] and d["ha"] == {"name": "Our flat", "version": "2026.12.1"} and d["unread"] == 1
    assert d["helper"] == "sudo local-ai-home 192.168.1.50"
    assert KEY not in json.dumps(c.get("/api/home").json())  # the key never goes to the page
    got = {x["entity_id"]: x for x in d["items"]}
    assert list(got) == ["automation.evening_lights", "automation.from_yaml", "automation.let_the_cleaner_in", "script.movie_time"]
    ev = got["automation.evening_lights"]
    assert ev["when"] == ["At sunset (-00:30:00)"] and ev["only_if"] == ["Me is home"] and ev["about"] == "Lights at dusk"
    assert ev["does"] == ["light.turn_on on light.living_room, Kitchen light", "Waits 00:05:00", "Chooses between 1 option, which can",
                          "scene.turn_on on scene.cozy"]
    assert not ev["risky"] and not ev["hidden"] and ev["conditions"]
    door = got["automation.let_the_cleaner_in"]
    assert door["when"] == ["At 09:00"] and door["does"] == ["lock.unlock on lock.front_door"] and door["risky"] and door["hidden"]
    assert got["automation.from_yaml"]["hidden"] and not got["automation.from_yaml"]["read"]
    assert got["script.movie_time"]["does"] == ["media_player.turn_on on area living_room", "Turns on the scene scene.cinema"]
    # connecting again with an empty token keeps the saved one
    assert c.post("/api/home/connect", json={"url": "http://192.168.1.50:8123", "token": ""}).json()["connected"]


def test_run_switch_and_rules(c, ha):  # noqa: F811
    c.post("/api/home/connect", json={"url": URL, "token": KEY})
    assert c.post("/api/home/run", json={"entity_id": "automation.evening_lights"}).status_code == 200
    assert ha.calls[-1] == ("automation/trigger", {"entity_id": "automation.evening_lights", "skip_condition": False})
    c.post("/api/home/rule", json={"entity_id": "automation.evening_lights", "conditions": False})
    c.post("/api/home/run", json={"entity_id": "automation.evening_lights", "by": "ai"})
    assert ha.calls[-1][1]["skip_condition"] is True
    # a script that is off is idle, not switched off; it runs
    c.post("/api/home/run", json={"entity_id": "script.movie_time"})
    assert ha.calls[-1] == ("script/turn_on", {"entity_id": "script.movie_time"})
    # switched off in Home Assistant: refused
    assert "switched off" in c.post("/api/home/run", json={"entity_id": "automation.from_yaml"}).json()["detail"]
    # gone from Home Assistant since the import
    del ha.states["automation.let_the_cleaner_in"]
    assert "no longer in Home Assistant" in c.post("/api/home/run", json={"entity_id": "automation.let_the_cleaner_in"}).json()["detail"]
    # never anything outside the imported list
    n = len(ha.calls)
    assert c.post("/api/home/run", json={"entity_id": "automation.not_imported"}).status_code == 400
    assert c.post("/api/home/run", json={"entity_id": "lock.front_door"}).status_code == 422
    assert len(ha.calls) == n
    d = c.post("/api/home/switch", json={"entity_id": "automation.evening_lights", "on": False}).json()
    assert ha.calls[-1] == ("automation/turn_off", {"entity_id": "automation.evening_lights"})
    assert next(x for x in d["items"] if x["entity_id"] == "automation.evening_lights")["state"] == "off"
    assert c.post("/api/home/switch", json={"entity_id": "script.movie_time", "on": False}).status_code == 400
    log = c.get("/api/home").json()["log"]
    assert log[0]["what"] == "Switched off" and any(e["by"] == "ai" for e in log) and any(not e["ok"] for e in log)
    c.post("/api/home/rule", json={"entity_id": "automation.let_the_cleaner_in", "hidden": False})
    got = {x["entity_id"]: x for x in c.get("/api/home").json()["items"]}
    assert not got["automation.let_the_cleaner_in"]["hidden"]
    d = c.post("/api/home/forget", json={}).json()
    assert not d["connected"] and d["items"] == [] and d["log"]


def test_cannot_reach_tells_how_to_allow(c, monkeypatch):  # noqa: F811
    def refuse(req):
        raise httpx.ConnectError("[Errno 1] Operation not permitted")
    monkeypatch.setattr(hm, "TRANSPORT", httpx.MockTransport(refuse))
    r = c.post("/api/home/connect", json={"url": "192.168.1.50", "token": KEY}).json()
    assert "sudo local-ai-home 192.168.1.50" in r["detail"]
    r = c.post("/api/home/connect", json={"url": "127.0.0.1:8123", "token": KEY}).json()
    assert "Could not reach" in r["detail"] and "sudo" not in r["detail"]
    assert "Connect to Home Assistant first" in c.post("/api/home/sync", json={}).json()["detail"]
    hm.STATE.unlink(missing_ok=True)


def test_ai_picks_only_from_the_open_list(c, ha, monkeypatch):  # noqa: F811
    import private.ask
    c.post("/api/home/connect", json={"url": URL, "token": KEY})
    seen, answers = [], []

    async def name(tool="ask"):
        assert tool == "home"
        return "test:4b"

    async def chat(model, messages, limit, schema=None):
        seen.append(messages[1]["content"])
        yield answers.pop(0)
    monkeypatch.setattr(private.ask, "_model", name)
    monkeypatch.setattr(private.ask, "_chat", chat)
    answers.append(json.dumps({"choice": 1, "sure": True, "why": "It turns on the lights."}))
    n = len(ha.calls)
    got = c.post("/api/home/pick", json={"text": "lights on please"}).json()
    assert got == {"pick": "automation.evening_lights", "why": "It turns on the lights.", "sure": True}
    assert len(ha.calls) == n  # finding is not running
    assert "lights on please" in seen[0] and "Evening lights" in seen[0] and "Movie time" in seen[0]
    assert "cleaner" not in seen[0] and "YAML" not in seen[0]  # hidden ones are never shown to the model
    for bad in ({"choice": 0, "sure": False, "why": ""}, {"choice": 9, "sure": True, "why": "x"}, "not json"):
        answers.append(bad if isinstance(bad, str) else json.dumps(bad))
        assert c.post("/api/home/pick", json={"text": "open the garage"}).json()["pick"] is None
    for x in ("automation.evening_lights", "script.movie_time"):
        c.post("/api/home/rule", json={"entity_id": x, "hidden": True})
    assert "Nothing is open to the AI" in c.post("/api/home/pick", json={"text": "x"}).json()["detail"]


def test_describe_odd_settings():
    d = hm.describe({"triggers": [{"trigger": "numeric_state", "entity_id": "sensor.t", "below": 18}, "junk", {"trigger": "new_thing"}],
                     "conditions": [{"condition": "or", "conditions": [{"condition": "time", "after": "22:00"}, "{{ true }}"]}],
                     "actions": [{"if": [], "then": [{"action": "climate.set_temperature", "target": {"entity_id": "climate.hall"}}]},
                                 {"repeat": {"count": 2, "sequence": [{"event": "ping"}]}}, {"weird": 1}, {"variables": {"a": 1}}]},
                    "automation", {"sensor.t": "Hall temperature"})
    assert d["when"] == ["When Hall temperature goes below 18", "A trigger", "A new_thing trigger"]
    assert d["only_if"] == ["(it is after 22:00 or A template is true)"]
    assert d["does"] == ["If something is true, it can", "climate.set_temperature on climate.hall", "Repeats", "Sends the event ping",
                         "A step that is not described here"]
    assert d["risky"]
    deep = {"actions": [{"sequence": [{"sequence": [{"delay": 1}] * 40}]}]}
    assert len(hm.describe(deep, "script")["does"]) <= 26
