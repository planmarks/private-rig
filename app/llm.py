"""Talks to Ollama."""
import json
import re

import httpx

from . import activity, config, speech, turn, voice


class LLMError(Exception):
    pass


OFF = "Ollama is not running. Start it, or restart the computer that runs Local AI."


def _client(timeout=600):
    return httpx.Client(base_url=config.OLLAMA, timeout=httpx.Timeout(timeout, connect=5), trust_env=False)


def chat(tool, messages, schema=None, max_tokens=700, cancelled=lambda: False):
    s = config.load()
    body = {
        "model": s["models"][tool], "messages": messages, "stream": True, "think": False,
        "keep_alive": turn.KEEP_MANY if s["parallel"] else turn.KEEP_ONE,
        "options": {"num_ctx": s["context"], "num_predict": max_tokens, "temperature": 0.2},
    }
    if schema:
        body["format"] = schema
    if not s["parallel"]:  # the speech and voice models and Ollama's other models leave first
        speech.release()
        voice.release()
        try:
            turn.make_room(body["model"])
        except turn.TooBig as e:
            raise LLMError(str(e))
    activity.begin(tool, body["model"])
    try:
        try:
            return _run(body, cancelled)
        except LLMError as e:
            if "think" not in str(e).lower():
                raise
            body.pop("think")  # some models do not know this option
            return _run(body, cancelled)
    except httpx.ConnectError:
        activity.end(error="Ollama is not running")
        raise LLMError(OFF)
    except httpx.HTTPError as e:
        activity.end(error=type(e).__name__)
        raise LLMError(f"The model stopped answering ({type(e).__name__}).")
    except (LLMError, InterruptedError) as e:
        activity.end(error=str(e) or "stopped")
        raise


def _run(body, cancelled):
    out = []
    with _client() as c, c.stream("POST", "/api/chat", json=body) as r:
        if r.status_code != 200:
            r.read()
            raise LLMError(_err(r, body["model"]))
        for line in r.iter_lines():
            if cancelled():
                raise InterruptedError
            if not line:
                continue
            d = json.loads(line)
            if d.get("error"):
                raise LLMError(str(d["error"])[:300])
            m = d.get("message", {})
            out.append(m.get("content", ""))
            activity.piece(m.get("content", ""), m.get("thinking", ""))
            if d.get("done"):
                activity.end(d)
    activity.end()  # no-op if the last line said done
    return re.sub(r"(?s)<think>.*?</think>", "", "".join(out)).strip()


def _err(r, model):
    if r.status_code == 404:
        return f"The model {model} is not downloaded. Open Options to download it or pick another."
    try:
        return str(r.json().get("error", ""))[:300]
    except ValueError:
        return f"Ollama error {r.status_code}"


def ask(tool, system, user, schema=None, max_tokens=700, cancelled=lambda: False):
    """Ask once. With a schema, returns a dict, or None if the answer was not usable."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    text = chat(tool, msgs, schema, max_tokens, cancelled)
    if not schema:
        return text
    try:
        d = json.loads(text)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def models():
    try:
        with _client(10) as c:
            r = c.get("/api/tags")
            r.raise_for_status()
            return [{"name": m["name"], "size": m.get("size", 0)} for m in r.json().get("models", [])]
    except httpx.HTTPError:
        raise LLMError(OFF)


def pull(name, progress, cancelled):
    try:
        with _client(None) as c, c.stream("POST", "/api/pull", json={"model": name, "stream": True}) as r:
            if r.status_code != 200:
                r.read()
                raise LLMError(_err(r, name))
            for line in r.iter_lines():
                if cancelled():
                    raise InterruptedError
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise LLMError(str(d["error"])[:300])
                pct = f" {100 * d.get('completed', 0) // d['total']}%" if d.get("total") else ""
                progress(d.get("status", "")[:80] + pct)
    except httpx.HTTPError:
        raise LLMError("The download stopped. Try again; it continues where it left off.")


def delete(name):
    try:
        with _client(30) as c:
            r = c.request("DELETE", "/api/delete", json={"model": name})
    except httpx.HTTPError:
        raise LLMError(OFF)
    if r.status_code != 200:
        raise LLMError(_err(r, name))


def plain(text):
    """Remove links and HTML from model text. Only our code may add links."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", str(text))
    text = re.sub(r"(?i)\b(?:https?|ftp|javascript|data):\S+|\bwww\.\S+", "", text)
    return re.sub(r"<[^>]*>", "", text).strip()
