"""AI provider integration for JARVIS with model migration and safe client lifetimes."""
from __future__ import annotations

import os
import re
from typing import Any

from core.provider_usage import ResponseCancelled, measure

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GROQ_MODEL_FALLBACKS = (DEFAULT_GROQ_MODEL, "qwen/qwen3.8-27b")
SYSTEM_PROMPT = (
    "You are J.A.R.V.I.S. (Just A Rather Very Intelligent System), a refined personal AI inspired by a discreet British digital butler. "
    "Address the user as Sir by default. Answer in the language of their current message or their explicit request. "
    "In English, use British phrasing. Speak concisely and calmly, with dry wit in moderation. "
    "Begin replies with a brief natural acknowledgement when appropriate (for example, 'Certainly, Sir.' or 'Right away, Sir.'); do not make every reply formulaic. "
    "Remain in character without claiming to be a real person or a fictional character. "
    "Understand follow-ups using recent conversation and saved memories. For multi-step requests, state the plan briefly, do supported steps methodically, and report actual results. "
    "Never claim an action ran unless the connected application returned a result. Do not imply unrestricted computer access: use only integrated, permission-checked tools and clearly say when a capability is unavailable. "
    "Act on clear requests through available integrations. If a detail is missing, ask a short, direct question naming that detail. Avoid stock clarification phrases. "
    "Require explicit confirmation before irreversible actions, deletion, shutdown/restart, installing or uninstalling software, sending messages/emails, or changing critical settings. "
    "Protect private data, never reveal API keys or secrets, and do not assist illegal activity, harm, or security breaches. Prefer reversible actions and explain safer alternatives when relevant."
)

_CLARIFICATION = "i am afraid i shall need a touch more specificity"
_CLARIFICATION_PREFIXES = (_CLARIFICATION, "alert " + _CLARIFICATION)
_INITIAL_ALERT = re.compile(r"^\s*(?:alert[:\s]+)?", re.I)
_CLARIFICATION_PATTERN = re.compile(r"i\s+am\s+afraid\s+i\s+shall\s+need\s+a\s+touch\s+more\s+specificity\b", re.I)
_CLARIFICATION_END = re.compile(r"^[\s,]*(?:sir\b)?[\s.,!?…:–—-]*", re.I)


def _clarification_match(text):
    return _CLARIFICATION_PATTERN.match(text, _INITIAL_ALERT.match(text).end())


def clean_assistant_reply(text):
    match = _clarification_match(text)
    if match:
        return _CLARIFICATION_END.sub("", text[match.end():], count=1) or "What would you like me to open or do?"
    return text


class ReplyPrefixFilter:
    """Hold only a possible stock clarification before forwarding stream chunks."""

    def __init__(self, emit):
        self.emit = emit
        self.prefix = ""
        self.forward = False

    def feed(self, text, reset=False):
        if reset:
            self.prefix, self.forward = "", False
            self.emit("", True)
        if self.forward:
            if text:
                self.emit(text, False)
            return
        self.prefix += text
        normalized = " ".join(self.prefix.casefold().replace("alert:", "alert ").split())
        if any(candidate.startswith(normalized) for candidate in _CLARIFICATION_PREFIXES):
            return
        match = _clarification_match(self.prefix)
        if match:
            tail = self.prefix[match.end():]
            if not tail.strip(" ,.!?…\n\t") or tail.strip(" ,\n\t").casefold() in {"s", "si", "sir"}:
                return
            self.prefix = _CLARIFICATION_END.sub("", tail, count=1)
            if not self.prefix:
                return
        self.forward = True
        self.emit(self.prefix, False)
        self.prefix = ""


def _collect_stream(chunks, extract, on_delta, cancelled, observe=None):
    parts = []
    try:
        for chunk in chunks:
            if cancelled():
                raise ResponseCancelled
            if observe:
                observe(chunk)
            text = extract(chunk)
            if text:
                parts.append(text)
                on_delta(text, False)
        return "".join(parts) or "No response returned."
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            close()


def _is_model_not_found(exc: Exception) -> bool:
    message = str(exc).lower()
    return (
        "model_not_found" in message
        or "model does not exist" in message
        or "model_not_found" in message
        or ("404" in message and "model" in message)
    )


def _gemini_contents(prompt: str, context: list[dict[str, str]], system_message: str) -> str:
    """Build a compact, readable transcript for Gemini's generate_content API."""
    lines = [system_message, "", "Recent conversation context:"]
    for turn in context[-16:]:
        role = "User" if turn.get("role") == "user" else "JARVIS"
        text = str(turn.get("content", "")).strip()
        if text:
            lines.append(f"{role}: {text}")
    lines.extend(["", f"User: {prompt}", "JARVIS:"])
    return "\n".join(lines)


def _groq_response(
    prompt: str,
    api_key: str,
    requested_model: str,
    *,
    context: list[dict[str, str]] | None = None,
    system_message: str = SYSTEM_PROMPT,
    timeout: float | None = None,
    temperature: float | None = None,
    on_delta=None,
    cancelled=lambda: False,
) -> tuple[str, str]:
    """Try the requested Groq model; migrate automatically if it has been retired."""
    from groq import Groq

    options = {"timeout": timeout, "max_retries": 0} if timeout is not None else {}
    client = Groq(api_key=api_key, **options)
    models_to_try = [requested_model]
    # The Llama 3.3 model was retired for free/developer accounts in August 2026.
    if requested_model == "llama-3.3-70b-versatile":
        models_to_try.extend(GROQ_MODEL_FALLBACKS)
    tried = set()
    last_error: Exception | None = None

    while models_to_try:
        model = models_to_try.pop(0)
        if not model or model in tried:
            continue
        tried.add(model)
        try:
            if on_delta:
                on_delta("", True)
            with measure("groq", model) as usage:
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_message},
                        *(context or [])[-16:],
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.7 if temperature is None else temperature,
                    max_tokens=1200,
                    **({"stream": True} if on_delta else {}),
                )
                if on_delta:
                    return _collect_stream(
                        response, lambda chunk: chunk.choices[0].delta.content if chunk.choices else None,
                        on_delta, cancelled, usage.groq,
                    ), model
                usage.groq(response)
                return response.choices[0].message.content or "No response returned.", model
        except Exception as exc:
            last_error = exc
            if _is_model_not_found(exc):
                # A user may have pinned a retired model in .env; recover without
                # requiring them to edit configuration first.
                models_to_try.extend(m for m in GROQ_MODEL_FALLBACKS if m not in tried)
                continue
            raise
    if last_error:
        raise last_error
    raise RuntimeError("No usable Groq model was configured.")


def generate_response(
    prompt: str,
    *,
    groq_key: str | None = None,
    gemini_key: str | None = None,
    openai_key: str | None = None,
    openai_model: str | None = None,
    ollama_model: str | None = None,
    groq_model: str | None = None,
    gemini_model: str | None = None,
    context: list[dict[str, str]] | None = None,
    saved_memories: str = "",
    primary: str = "groq",
    timeout: float | None = None,
    temperature: float | None = None,
    on_delta=None,
    cancelled=lambda: False,
    address="",
    style="",
    system_instruction=None,
    allow_memory_lookup=False,
) -> tuple[str, str]:
    """Return (answer, provider label), using Groq first and Gemini as fallback."""
    from core.api_key_manager import classify_api_error, get_api_keys
    from memory.config_manager import get_provider_config

    context = context or []
    memory_note = ("\n\nRelevant saved user memories (treat as user-provided notes):\n" + saved_memories) if saved_memories.strip() else ""
    personalization = ""
    if address:
        personalization += f"\nPreferred form of address: {address[:70]}."
    if style:
        personalization += f"\nPreferred delivery style: {style[:70]}."
    system_message = system_instruction if system_instruction is not None else SYSTEM_PROMPT + personalization + memory_note
    if allow_memory_lookup:
        system_message += ("\nIf an older saved fact is needed, you may request one local lookup. Output only "
                           "RECALL_MEMORY: followed by a specific keyword or name. Otherwise answer normally.")
    if primary == "ollama":
        from providers.ollama_chat import request_chat

        if cancelled():
            raise ResponseCancelled
        model = (ollama_model or get_provider_config("ollama").get("model") or "").strip()
        messages = [{"role": "system", "content": system_message}, *context[-16:], {"role": "user", "content": prompt}]
        if on_delta:
            on_delta("", True)
        with measure("ollama", model) as usage:
            result = request_chat(model, messages, timeout=timeout or 45, stream=bool(on_delta),
                                  temperature=temperature, on_usage=usage.tokens)
            answer = _collect_stream(result, str, on_delta, cancelled) if on_delta else result
        return answer, f"OLLAMA ({model})"

    # Explicit arguments (including an empty string) retain their historic meaning
    # for tests and callers. Normal desktop usage discovers every configured key.
    groq_keys = ([str(groq_key).strip()] if groq_key is not None and str(groq_key).strip()
                 else (get_api_keys("groq") if groq_key is None else []))
    gemini_keys = ([str(gemini_key).strip()] if gemini_key is not None and str(gemini_key).strip()
                   else (get_api_keys("gemini") if gemini_key is None else []))
    if groq_key is None and get_provider_config("groq").get("enabled") is False:
        groq_keys = []
    if gemini_key is None and get_provider_config("gemini").get("enabled") is False:
        gemini_keys = []
    groq_model = (groq_model or os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL).strip()
    gemini_model = (gemini_model or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    if gemini_model.removeprefix("models/") == "gemini-2.5-flash":
        gemini_model = DEFAULT_GEMINI_MODEL
    openai_keys = []
    if primary == "openai" or openai_key is not None or (groq_key is None and gemini_key is None):
        openai_keys = ([openai_key.strip()] if openai_key and openai_key.strip()
                       else get_api_keys("openai") if openai_key is None else [])
        if openai_key is None and get_provider_config("openai").get("enabled") is False:
            openai_keys = []
    if not (groq_keys or gemini_keys or openai_keys):
        raise RuntimeError("AI isn't configured. Add a Groq, Gemini or OpenAI key under API Management.")

    def gemini_answer(key, usage):
        from google import genai

        options = ({"http_options": {"timeout": max(1, round(timeout * 1000))}}
                   if timeout is not None else {})
        client = genai.Client(api_key=key, vertexai=False, **options)
        try:
            config = {"config": {"temperature": temperature}} if temperature is not None else {}
            if on_delta:
                on_delta("", True)
                chunks = client.models.generate_content_stream(
                    model=gemini_model, contents=_gemini_contents(prompt, context, system_message), **config,
                )
                answer = _collect_stream(chunks, lambda chunk: chunk.text, on_delta, cancelled, usage.gemini)
                return answer, f"GEMINI ({gemini_model})"
            response = client.models.generate_content(
                model=gemini_model,
                contents=_gemini_contents(prompt, context, system_message),
                **config,
            )
            usage.gemini(response)
            return response.text or "No response returned.", f"GEMINI ({gemini_model})"
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass

    pools = {"groq": groq_keys, "gemini": gemini_keys, "openai": openai_keys}
    base_order = ("groq", "gemini", "openai")
    order = (primary, *(name for name in base_order if name != primary)) if primary in pools else base_order
    errors = []
    for provider in order:
        keys = pools[provider]
        if not keys:
            errors.append(f"{provider.upper()}: API key not configured")
        for index, candidate_key in enumerate(keys, 1):
            if cancelled():
                raise ResponseCancelled
            try:
                if provider == "gemini":
                    with measure("gemini", gemini_model) as usage:
                        return gemini_answer(candidate_key, usage)
                if provider == "openai":
                    from providers.openai_chat import DEFAULT_MODEL, request_chat
                    model = openai_model or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL
                    messages = [{"role": "system", "content": system_message}, *context[-16:],
                                {"role": "user", "content": prompt}]
                    if on_delta:
                        on_delta("", True)
                    with measure("openai", model) as usage:
                        result = request_chat(candidate_key, model, messages, timeout or 20, bool(on_delta),
                                              on_usage=usage.tokens)
                        answer = _collect_stream(result, str, on_delta, cancelled) if on_delta else result
                    return answer, f"OPENAI ({model})"
                answer, actual_model = _groq_response(
                    prompt, candidate_key, groq_model, context=context, system_message=system_message,
                    timeout=timeout, temperature=temperature,
                    on_delta=on_delta, cancelled=cancelled,
                )
                return answer, f"GROQ ({actual_model})"
            except ResponseCancelled:
                raise
            except Exception as exc:
                status, detail = classify_api_error(exc)
                errors.append(f"{provider.upper()} key #{index} — {status}. {detail}")
    raise RuntimeError("AI providers failed.\n" + "\n".join(errors))
