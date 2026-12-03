"""Optional OpenAI API transport with incremental Server-Sent Events."""
import json
from urllib.request import Request, urlopen

DEFAULT_MODEL = "gpt-4.1-mini"


def request_chat(key, model, messages, timeout, stream):
    body = json.dumps({"model": model, "messages": messages, "stream": stream}).encode("utf-8")
    request = Request("https://api.openai.com/v1/chat/completions", data=body,
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    if stream:
        return _events(request, timeout)
    with urlopen(request, timeout=timeout) as response:
        content = json.load(response)
    return content["choices"][0]["message"].get("content") or "No response returned."


def _events(request, timeout):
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
            if choices:
                text = choices[0].get("delta", {}).get("content")
                if text:
                    yield text
