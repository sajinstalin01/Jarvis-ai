"""Structured facts, local recall and bounded context for the desktop assistant."""
from collections import Counter, defaultdict, deque
import re

CATEGORIES = ("identity", "preferences", "projects", "relationships", "wishes", "notes")
PROMPT_CORE_CHARS = 900
PROMPT_INDEX_CHARS = 420
PROMPT_MAX_PER_CATEGORY = 6
STOP_WORDS = frozenset("a an the is are was were what who do does did can you i me my about of in to and "
                       "please tell remember recall know have has with that this".split())


def terms(query):
    words = re.findall(r"[^\W_]+", query.casefold())
    return tuple(dict.fromkeys(word for word in words if word not in STOP_WORDS))[:12]


def unpack_archive(data):
    """Read old HUD rows or the categorized long_term.json format and its handoffs."""
    if isinstance(data, list):
        rows = [row for row in data if isinstance(row, dict) and isinstance(row.get("key"), str)
                and isinstance(row.get("value"), str)]
        return rows, []
    if not isinstance(data, dict):
        raise ValueError("Expected a list of memory records or a categorized memory object.")
    rows = []
    for category, items in data.items():
        if category == "sessions":
            continue
        if not isinstance(items, dict):
            raise ValueError(f"Invalid memory category: {category}")
        for key, entry in items.items():
            # Some older long_term.json files also contain background-monitor state.
            if (category == "monitors" and isinstance(entry, dict) and "topic" in entry
                    and "last_check" in entry and "value" not in entry):
                continue
            value = entry.get("value") if isinstance(entry, dict) else entry
            if not isinstance(value, str):
                raise ValueError(f"Expected text for {category}/{key}.")
            if value.strip():
                rows.append({"category": category, "key": key, "value": value,
                             "updated": entry.get("updated", "") if isinstance(entry, dict) else ""})
    sessions = data.get("sessions", [])
    if not isinstance(sessions, list) or any(not isinstance(s, dict) or not isinstance(s.get("summary"), str)
                                             for s in sessions):
        raise ValueError("Invalid saved session summaries.")
    return rows, sessions


def key_label(row):
    return row["key"].replace("_", " ") if row["key"] else f"note #{row['id']}"


def format_memory_for_prompt(candidates, matches=()):
    """Prioritize identity and keyword hits, then rotate through recent facts by category."""
    groups = defaultdict(deque)
    for row in candidates:
        groups[row["category"]].append(row)
    identities = sorted(groups.get("identity", ()), key=lambda r: (r["key"] or "").casefold() != "name")
    rotated = []
    while groups:
        for category in list(groups):
            rotated.append(groups[category].popleft())
            if not groups[category]:
                del groups[category]
    used = set()
    counts = Counter()
    core = []
    remaining = PROMPT_CORE_CHARS
    # Reserve space for relevant older facts even when identity has many fields.
    for row in [*identities[:2], *matches, *rotated]:
        category = row["category"]
        if row["id"] in used or counts[category] >= PROMPT_MAX_PER_CATEGORY:
            continue
        content = row["content"]
        if row["key"]:
            content = content.removeprefix(row["key"] + ": ")
            label = key_label(row)
            if category == "identity" and label.casefold() == "language":
                label = "previously used language"
            if label.casefold() != content.casefold():
                content = f"{label}: {content}"
        line = f"{category} · {' '.join(content.split())}"
        if len(line) > 220:
            line = line[:219] + "…"
        if len(line) + 1 > remaining:
            continue
        core.append(line)
        remaining -= len(line) + 1
        used.add(row["id"])
        counts[category] += 1

    index = []
    remaining = PROMPT_INDEX_CHARS - len("Other saved keys: ")
    for row in rotated:
        if row["id"] in used:
            continue
        label = f"{row['category']}/{key_label(row)}"
        if len(label) + 2 <= remaining:
            index.append(label)
            remaining -= len(label) + 2
    if index:
        core.append("Other saved keys: " + ", ".join(index))
    return "\n".join(core)


def command(store, text):
    """Handle explicit local memory requests before desktop action interpretation."""
    match = re.fullmatch(r"remember\s+(.+)", text, re.I | re.S)
    if match:
        fact = match[1].strip()
        named = re.fullmatch(r"([\w-]+)/([^/=\n]+?)\s*=\s*(.+)", fact, re.S)
        if named:
            category, key, value = named.groups()
            memory_id = store.remember_fact(category, key, value)
        else:
            memory_id = store.remember(fact)
        return f"Saved memory #{memory_id} locally."
    match = re.fullmatch(r"(?:recall[ _]memory|what do you remember about)(?:[\s:]+(.+?))?[?!.]*", text, re.I | re.S)
    if match:
        query = (match[1] or "").strip()
        if query.casefold() == "me":
            query = ""
        return store.search_memory(query)
    match = re.fullmatch(r"save session summary\s+(.+)", text, re.I | re.S)
    if match:
        store.save_session_summary(match[1])
        return "Saved the session summary locally."
    if text.casefold().strip(" .!?") == "resume last session":
        session = store.pop_last_session()
        return f"{session['date']} · {session['summary']}" if session else "No saved session summary."
    match = re.fullmatch(r"forget memory\s+([\w-]+)/([^/\n]+)", text, re.I)
    if match:
        return "Memory deleted." if store.forget_fact(*match.groups()) else "No matching saved memory."
    return "Use recall memory followed by a keyword, or remember followed by a fact."


def is_memory_request(text):
    # A memory can mention an app or contain several verbs. Keep its text literal.
    return re.match(r"^(?:remember\s|recall[ _]memory\b|what do you remember about\b|"
                    r"forget memory\s+[\w-]+/|save session summary\s|resume last session[ .!?]*$)", text, re.I) is not None


def answer_with_recall(generate, prompt, *, lookup, saved_memories, on_delta, cancelled, **options):
    """Allow one read-only keyword lookup across providers, preserving ordinary streamed replies."""
    if not saved_memories:
        return generate(prompt, saved_memories="", on_delta=on_delta, cancelled=cancelled, **options)
    marker = "RECALL_MEMORY:"
    prefix = ""
    forwarding = False

    def stream(text, reset=False):
        nonlocal prefix, forwarding
        if reset:
            prefix, forwarding = "", False
            on_delta("", True)
        if forwarding:
            if text:
                on_delta(text, False)
            return
        prefix += text
        possible = prefix.lstrip().upper()
        if marker.startswith(possible) or possible.startswith(marker):
            return
        forwarding = True
        on_delta(prefix, False)
        prefix = ""

    options.update(on_delta=stream, cancelled=cancelled)
    answer, provider = generate(prompt, saved_memories=saved_memories, allow_memory_lookup=True, **options)
    request = re.fullmatch(r"RECALL_MEMORY:[ \t]*([^\r\n]{1,160})", answer.strip(), re.I)
    if not request or cancelled():
        return answer, provider
    result = lookup(request[1].strip())[:PROMPT_CORE_CHARS]
    if cancelled():
        return "", provider
    stream("", True)
    answer, provider = generate(prompt, saved_memories=f"{saved_memories}\nLocal recall result:\n{result}",
                                allow_memory_lookup=False, **options)
    if answer.strip().upper().startswith(marker):
        return result, provider
    return answer, provider
