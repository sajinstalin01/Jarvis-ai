"""Local Ollama chat client. Only the loopback service receives prompts."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

_BASE = "http://127.0.0.1:11434"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request, timeout):
    try:
        return build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=timeout)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 404:
            raise RuntimeError("Ollama could not find that model. Choose an installed model in Engine & Voice.") from None
        raise RuntimeError(f"Ollama returned HTTP {code}. Check the local service and model.") from None
    except (URLError, OSError):
        raise RuntimeError("Start Ollama locally and check its model in Engine & Voice.") from None


def installed_models():
    with _open(Request(_BASE + "/api/tags"), 3) as response:
        payload = json.loads(response.read(512_000))
    return tuple(row["name"] for row in payload.get("models", []) if isinstance(row, dict)
                 and isinstance(row.get("name"), str))


def request_chat(model, messages, *, timeout, stream, temperature=None, on_usage=None):
    if (not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,100}", model)
            or model.casefold().endswith((":cloud", "-cloud"))
            or model not in installed_models()):
        raise RuntimeError("Choose a downloaded Ollama model in Engine & Voice. Use its exact name from ollama list.")
    body = {"model": model, "messages": messages, "stream": stream, "options": {"num_predict": 1200}}
    if temperature is not None:
        body["options"]["temperature"] = temperature
    request = Request(_BASE + "/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})

    def chunks():
        with _open(request, timeout) as response:
            while line := response.readline(512_000):
                reply = json.loads(line)
                if reply.get("error"):
                    raise RuntimeError("Ollama could not generate a response. Check the model and available memory.")
                content = reply.get("message", {}).get("content")
                if isinstance(content, str) and content:
                    yield content
                if reply.get("done"):
                    if on_usage:
                        on_usage(reply.get("prompt_eval_count"), reply.get("eval_count"))
                    break

    if stream:
        return chunks()
    return "".join(chunks()) or "No response returned."
