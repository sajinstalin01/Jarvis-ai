"""Optional OpenAI API transport with incremental Server-Sent Events."""
import json
from urllib.request import Request, urlopen

DEFAULT_MODEL = "gpt-4.1-mini"


def request_chat(key, model, messages, timeout, stream, on_usage=None):
    payload = {"model": model, "messages": messages, "stream": stream}
    if stream and on_usage:
        payload["stream_options"] = {"include_usage": True}
    body = json.dumps(payload).encode("utf-8")
    request = Request("https://api.openai.com/v1/chat/completions", data=body,
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    if stream:
        return _events(request, timeout, on_usage)
    with urlopen(request, timeout=timeout) as response:
        content = json.load(response)
    _report(content, on_usage)
    return content["choices"][0]["message"].get("content") or "No response returned."


def _report(payload, callback):
    usage = payload.get("usage")
    if callback and isinstance(usage, dict):
        callback(usage.get("prompt_tokens"), usage.get("completion_tokens"))


def _events(request, timeout, on_usage=None):
    with urlopen(request, timeout=timeout) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                break
            data = json.loads(payload)
            if "error" in data:
                raise RuntimeError("OpenAI returned a streaming API error.")
            choices = data.get("choices") or []
            _report(data, on_usage)
            if choices:
                text = choices[0].get("delta", {}).get("content")
                if text:
                    yield text
