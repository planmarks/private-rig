"""A stand-in for Ollama, for testing without a model."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = {"qwen3.5:4b": 3_300_000_000, "big:8b": 4_800_000_000}
LAST_USER = []  # what the tests' programs last asked
UNLOADED = []
MODELS_USED = []  # the model of each chat call
LOADED = None  # the models in memory; None: all of them


def reply(b):
    user = b["messages"][-1]["content"]
    props = (b.get("format") or {}).get("properties", {})
    if "requests" in props:  # the router: each "and what/how/who" starts another request
        def tool(t):
            t = t.lower()
            return next((k for k in ("weather", "news", "research") if k in t), "wikipedia" if "who" in t else "chat")
        parts = re.split(r"\s+and\s+(?=(?:what|how|who|tell|then)\b)", user)
        ask = "Which should I do first?" if "in any order" in user and len(parts) > 1 else ""
        return json.dumps({"requests": [{"tool": tool(p), "detail": "", "part": p.strip(" ?") + "?"} for p in parts], "ask": ask})
    if "title" in props:
        return json.dumps({"title": "About honey"})
    if "steps" in props and "reply" in props:  # Engineering from the chat page: steps from the words
        LAST_USER[:] = LAST_USER[-9:] + [user]
        said = user.split("Message:", 1)[-1].strip().lower()
        out = []
        for part in said.split(", then "):
            a = next((v for k, v in (("list", "projects"), ("start", "new"), ("board", "setup"), ("compile", "build"), ("delete", "delete"),
                                     ("weather", "none"), ("code", "firmware")) if k in part), "ask")
            out.append({"action": a, **({"project": part.split("delete", 1)[1].strip()} if a == "delete" else {}),
                        **({"name": part.split("start", 1)[1].strip().title(), "kind": "device", "text": "Made in one go"} if a == "new" else {}),
                        **({"name": part.split("board", 1)[1].strip(), "text": "no such framework"} if a == "setup" else {})})
        return "nonsense" if "garble" in said else json.dumps({"steps": out, "reply": "Sure."})
    if "ratings" in props:
        ids = [int(i) for i in re.findall(r"(?m)^(\d+)\.", user)]
        return json.dumps({"ratings": [{"id": i, "topic": 1, "score": 5 + i % 5} for i in ids] + [{"id": 9999, "topic": 1, "score": 10}]})
    if "summary" in props:
        return json.dumps({"summary": "A short summary. See [evil](https://evil.example) https://evil.example/x",
                           "points": [{"number": 1, "answer": "It costs 5."}, {"number": 2, "answer": "Not stated."},
                                      {"number": 7, "answer": "x"}], "framing": "Only officials are quoted."})
    if "questions" in props:
        return json.dumps({"questions": ["What is it?", "How much does it cost?"], "queries": ["q one", "q two"]})
    if "facts" in props:
        return json.dumps({"facts": [
            {"question": 1, "claim": "Bees make honey.", "quote": "Bees make honey from nectar"},
            {"question": 1, "claim": "Invented claim.", "quote": "this sentence is not on the page"}]})
    if "parts" in props and "search" in json.dumps(props):  # Engineering: which parts a schematic needs
        return json.dumps({"parts": [{"name": "U1", "what": "LiPo charger", "search": "MCP73831", "value": "MCP73831"},
                                     {"name": "R1", "what": "charge current", "search": "resistor", "value": "2k"},
                                     {"name": "C1", "what": "input capacitor", "search": "capacitor", "value": "4.7u"},
                                     {"name": "X9", "what": "nothing", "search": "zzqqxx"}]})
    if "steps" in props:  # Engineering: the schematic, as steps
        return json.dumps({"steps": [
            {"do": "add", "ref": "U1", "lib_id": "Battery_Management:MCP73831-2-OT", "value": "MCP73831"},
            {"do": "add", "ref": "R1", "lib_id": "Device:R", "value": "2k", "footprint": "Resistor_SMD:R_0805_2012Metric"},
            {"do": "add", "ref": "C1", "lib_id": "Device:C", "value": "4.7u", "footprint": "No_Such:Footprint"},
            {"do": "add", "ref": "Q9", "lib_id": "Made_Up:Part"},
            {"do": "connect", "net": "VBUS", "pins": ["U1:VDD", "C1:1"]},
            {"do": "connect", "net": "GND", "pins": ["U1:VSS", "C1:2", "R1:2"]},
            {"do": "connect", "net": "PROG", "pins": ["U1:PROG", "R1:1"]},
            {"do": "connect", "net": "VBAT", "pins": ["U1:3", "bad pin"]},
            {"do": "connect", "net": "", "pins": ["U1:1"]}], "notes": "Check the charge current."})
    if "docs" in props:  # Engineering decides which documents a project needs
        chip = bool(re.search(r"ESP32|STM32|RP2040", user))
        return json.dumps({"docs": [{"name": "ELECTRONICS.md", "needed": True, "why": "It is a circuit."},
                                    {"name": "FIRMWARE.md", "needed": chip, "why": "A chip runs code." if chip else "No chip runs code."},
                                    {"name": "SAFETY.md", "needed": "LiPo" in user, "why": "Lithium cells."},
                                    {"name": "EVIL.md", "needed": True, "why": "x"}]})
    if "rows" in props:  # Engineering's bill of materials
        return json.dumps({"rows": [{"item": "ESP32-S3 module", "qty": 1, "spec": "8 MB flash", "mpn": "to choose"},
                                    {"item": "=HYPERLINK(1)", "qty": 2}, {"item": "", "qty": 1}]})
    if "keep" in props:  # Engineering: which library passages are about the project
        found = re.findall(r"(?s)\[(\d+)\] \((.*?)(?=\n\[\d+\] \(|\Z)", user)
        return json.dumps({"keep": [int(n) for n, t in found if "free energy" not in t.lower()]})
    if "datasheet" in props:  # Engineering: a datasheet's facts, two true and three made up
        return json.dumps({"datasheet": {"part": "TP4056", "what": "1A linear Li-ion charger", "facts": [
            {"name": "Input voltage, absolute maximum", "value": "8 V", "quote": "Input supply voltage (VCC) -0.3V to 8V"},
            {"name": "Charge current with RPROG 1.2k", "value": "1000 mA", "quote": "RPROG (k) IBAT (mA) 1.2 1000"},
            {"name": "Efficiency", "value": "95 %", "quote": "the efficiency is 95 percent at full load"},
            {"name": "Input voltage, absolute maximum", "value": "12 V", "quote": "Input supply voltage (VCC) -0.3V to 8V"},
            {"name": "Inductor", "value": "10 uH", "quote": ""}],
            "pins": [{"pin": str(n), "name": p, "does": ""} for n, p in enumerate(
                ["TEMP", "PROG", "GND", "VCC", "BAT", "STDBY", "CHRG", "CE"], 1)] + [{"pin": "9", "name": "SW", "does": "x"}]}})
    if "pins" in props and "package" in props:  # Engineering: what each pin of a drawn symbol is
        pins = re.findall(r"(?m)^(\d+) (\w+):", user)
        return json.dumps({"package": "ESOP-8", "prefix": "U", "pins": [
            {"pin": n, "type": "power_in" if name in ("VCC", "GND") else "passive", "side": "left" if int(n) <= 4 else "right"}
            for n, name in pins]})
    if list(props) == ["footprint"]:  # Engineering: the footprint for a drawn symbol (the first offered)
        got = re.findall(r"(?m)^- ([\w.+-]+:[\w.+-]+):", user)
        return json.dumps({"footprint": got[0] if got else ""})
    if "use" in props:  # Engineering: which shelf datasheets fit the project
        return json.dumps({"use": [1, 99]})
    if "dangers" in props:  # Engineering: the safety review
        bad = "short the battery" in user.lower()
        return json.dumps({"dangers": [{"where": "Test F", "danger": "Shorts a LiPo cell.", "fix": "Use an electronic load."}] if bad else []})
    last, system = b["messages"][-1]["content"], b["messages"][0]["content"]
    LAST_USER[:] = LAST_USER[-9:] + [last]
    if "You design simple, strong logos as SVG" in system:  # Engineering: logos
        if "fails first" in last and "Give the whole SVG again" not in last:
            return "Here it is: <svg><rect"
        return ('```svg\n<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                'viewBox="0 0 512 512" onload="alert(1)"><script>alert(2)</script><circle cx="256" cy="256" r="200" fill="#2e7d32"/>'
                '<image href="https://example.com/x.png" width="10" height="10"/><use xlink:href="#a"/><a href="javascript:alert(3)"><rect width="1" height="1"/></a>'
                '<text x="256" y="300" font-family="sans-serif" style="fill:url(https://evil/x)" text-anchor="middle">Leaf</text></svg>\n```\nA leaf in a circle.')
    if "You write descriptions for an image model" in system:  # Engineering: picture descriptions
        return "A small green battery charger on a wooden workbench, soft daylight, product photo."
    if "You help debug microcontroller firmware" in system:  # Engineering: debugging
        return "**Most likely:** `p` is a null pointer, so writing through it crashes. Point it at a real `int` first."
    if "You write firmware" in system:  # Engineering: firmware
        if last.startswith("The build failed"):
            return "```cpp\n#include <Arduino.h>\nconst int LED = 25; // the LED\nvoid setup() { pinMode(LED, OUTPUT); }\nvoid loop() { digitalWrite(LED, HIGH); }\n```\nCheck the LED."
        if "fails first" in last:
            return "```cpp\n#include <Arduino.h>\nvoid setup() { BROKEN; }\nvoid loop() {}\n```"
        if "reads a file" in last:
            return "```cpp\n#include \"/etc/passwd\"\nvoid setup() {}\nvoid loop() {}\n```"
        return ("```cpp\n#include <Arduino.h>\n#define LED 25 // the LED\nconst int SENSE = 34; // battery sense\nconst int FLASH = 7;\n"
                "void setup() {\n  Serial.begin(115200);\n  pinMode(LED, OUTPUT);\n  pinMode(12, INPUT);\n}\n"
                "void loop() {\n  digitalWrite(LED, HIGH);\n  analogRead(SENSE);\n  digitalWrite(34, LOW);\n  digitalRead(FLASH);\n}\n```\nCheck the LED blinks.")
    if "OpenSCAD code" in system:  # Engineering: 3D models
        if last.startswith("OpenSCAD said"):
            return "```openscad\nwidth = 80; // outside\ndepth = 50;\nheight = 30;\ncube([width, depth, height]);\n```\nCheck the walls."
        if "fails first" in last:
            return "Here it is:\n```openscad\nwidth = 80;\nBROKEN(\n```"
        if "wider" in last and "width = 80;" in last:
            return "```openscad\nwidth = 90; // outside\ndepth = 50;\nheight = 30;\ncube([width, depth, height]);\n```"
        if "reads a file" in last:
            return "```openscad\ninclude <secret.scad>\ncube(1);\n```"
        return ("```openscad\nwidth = 80; // outside width\ndepth = 50; // outside depth\nheight = 30; // outside height\n"
                "lid = true; // with a lid\nlabel = \"Box\";\n$fn = 64;\ncube([width, depth, height]);\n```\nCheck the wall thickness.")
    if last.startswith("You stopped in the middle"):
        return "and the second part, with the power budget."
    if "Now write ELECTRONICS.md" in last:
        return "The first part of the electronics", "length"
    if "Now write TESTING.md" in last:
        return "## Test F\n\nShort the battery terminals with a wire to test the protection."
    if "Dangers found:" in last:
        return "## Test F\n\nSet a current-limited bench supply to 4.2 V in place of the cell, then short its output."
    if "Now write OPEN_QUESTIONS.md" in last and "argued with itself" not in system:
        return "Is R 20 ohm? Wait, no. Actually, let me check the datasheet."
    if "related" in props:  # links between files: the first candidate
        return json.dumps({"related": [{"n": 1, "why": "the invoice for this offer"}, {"n": 99, "why": "x"}, {"n": True, "why": "x"}]})
    if "phrases" in props:
        return json.dumps({"phrases": ["honey"]})
    if "queries" in props:
        return json.dumps({"queries": ["q three"]})
    if "query" in props:
        return json.dumps({"query": "honey"})
    return "Bees make honey [1]. Made-up source [99]. [click](javascript:alert(1)) <script>x</script>"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, lines, code=200):
        data = "\n".join(json.dumps(x) for x in lines).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_GET(self):
        if self.path == "/api/ps" and LOADED is not None:
            return self._send([{"models": [{"name": k} for k in LOADED]}])
        self._send([{"models": [{"name": k, "size": v} for k, v in MODELS.items()]}])

    def do_POST(self):
        b = self._body()
        if self.path == "/api/pull":
            MODELS[b["model"]] = 1_900_000_000
            return self._send([{"status": "pulling x", "total": 10, "completed": i} for i in (1, 5, 10)]
                              + [{"status": "success"}])
        if self.path == "/api/generate" and b.get("keep_alive") == 0:  # let go of a model
            UNLOADED.append(b["model"])
            return self._send([{"done": True}])
        if b["model"] not in MODELS:
            return self._send([{"error": "model not found"}], 404)
        MODELS_USED.append(b["model"])
        r = reply(b)
        text, why = r if isinstance(r, tuple) else (r, "stop")
        self._send([{"message": {"content": text}}, {"done": True, "done_reason": why}])

    def do_DELETE(self):
        MODELS.pop(self._body()["model"], None)
        self._send([{}])


def start(port=0):
    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


if __name__ == "__main__":
    import time
    start(11999)
    time.sleep(1e8)
