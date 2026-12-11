"""Daily DuckDuckGo News alerts for topics explicitly subscribed to by the user."""
import hashlib
import html
import logging
import re
import unicodedata
from datetime import date

from actions.web_search import _ddg_news
from jarvis_services import JarvisStore

_LOG = logging.getLogger(__name__)
_CRYPTO_ROOTS = ("bitcoin", "ethereum", "dogecoin", "solana", "binance", "blockchain",
                 "crypto", "kripto", "cripto", "krypto", "крипто", "仮想通貨", "暗号資産")
_BLOCKED = re.compile(
    r"\b(?:coinbase|coinmarketcap|nfts?|defi|defillama|\w*coins?|tokens?|tokenomics|btc|eth|usdt|"
    r"financ\w*|fintech|invest(?:ing|ments?|ors?)|stocks?|equities|dividends?|forex|securities|"
    r"etfs?|mortgages?|banking|bonds?|loans?|nasdaq|sensex|nifty|"
    r"share (?:prices?|market)|interest rates?|mutual funds?|hedge funds?|"
    r"currency exchange|trading|market cap|wall street|s\s*&\s*p\s*500)\b", re.I)


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _is_blocked(topic):
    key = _key(topic)
    return any(root in key for root in _CRYPTO_ROOTS) or bool(_BLOCKED.search(key))


def add_monitor(topic: str, *, store=None) -> str:
    label = " ".join(topic.split())
    if not label:
        return "Please specify a topic to monitor."
    if _is_blocked(label):
        return "Crypto and financial topics are excluded from news monitoring."
    inserted, saved = (store or JarvisStore()).add_news_topic(label, _key(label))
    return f"Now monitoring: {saved}" if inserted else f"Already monitoring: {saved}"


def remove_monitor(topic: str, *, store=None) -> str:
    key = _key(topic)
    if not key:
        return "Please specify the topic to remove."
    matches = (store or JarvisStore()).remove_news_topic(key)
    if len(matches) == 1:
        return f"Stopped monitoring: {matches[0]}"
    if matches:
        return "More than one topic matches. Use its full name: " + ", ".join(matches)
    return f"Not found in monitored topics: {topic}"


def list_monitors(*, store=None) -> list[str]:
    return [row["topic"] for row in (store or JarvisStore()).news_topics()]


def _text(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(html.unescape(value).split())[:limit]


def check_all(*, store=None, stopped=lambda: False, on_error=_LOG.warning) -> list[str]:
    """Claim at most one lookup per subscribed topic and local date, across restarts."""
    store = store or JarvisStore()
    alerts = []
    for row in store.news_topics(due_on=date.today().isoformat()):
        if stopped():
            break
        topic, topic_id = row["topic"], row["id"]
        today = date.today().isoformat()
        if _is_blocked(topic) or not store.claim_news_check(topic_id, today):
            continue
        try:
            results = _ddg_news(topic, max_results=5)
        except ImportError:
            on_error(f"News lookup for {topic} needs the DDGS client. Install requirements.txt and restart JARVIS.")
            continue
        except Exception as exc:
            reason = ("DuckDuckGo returned no usable results" if str(exc) == "No results found."
                      else f"DuckDuckGo lookup failed ({type(exc).__name__})")
            on_error(f"{topic}: {reason}. Next check is tomorrow.")
            continue
        for result in results or ():
            if not isinstance(result, dict):
                continue
            title = _text(result.get("title"), 600)
            if not title or _is_blocked(title):
                continue
            snippet = _text(result.get("snippet") or result.get("body"), 150)
            source = _text(result.get("source"), 160)
            parts = [f"[MONITOR_ALERT] {topic}", f"Headline: {title}"]
            if snippet:
                parts.append(snippet)
            if source:
                parts.append(f"Source: {source}")
            alert = "\n".join(parts)
            digest = hashlib.sha256(_key(title).encode("utf-8")).hexdigest()
            if store.save_topic_headline(topic_id, today, digest, alert):
                alerts.append(alert)
            break  # Only the current leading eligible headline matters.
    return alerts


def parse_command(text):
    """Recognize news commands without taking over the existing system-monitor commands."""
    text = text.strip().rstrip(".!?").strip()
    lists = {"list monitored topics", "list news topics", "show monitored topics", "topic monitor list"}
    if text.casefold() in lists:
        return "list", ""
    if text.casefold() in {"topic alerts", "show topic alerts", "news alerts", "topic monitor alerts"}:
        return "alerts", ""
    for action, pattern in (
        ("remove", r"(?:stop (?:monitoring|watching) (?:news (?:about|on)|topic)|remove (?:news )?topic|topic monitor remove)"),
        ("add", r"(?:(?:watch|monitor) news (?:about|on)|monitor topic|topic monitor add)"),
    ):
        match = re.fullmatch(pattern + r"(?:\s+(.+))?", text, re.I | re.S)
        if match:
            return action, (match[1] or "").strip()
    return None


def handle_command(request, store):
    action, topic = request
    if action == "add":
        return add_monitor(topic, store=store)
    if action == "remove":
        return remove_monitor(topic, store=store)
    if action == "alerts":
        return "\n\n".join(store.recent_topic_alerts()) or "No topic headlines yet."
    topics = list_monitors(store=store)
    return ("Monitored topics:\n" + "\n".join(topics) if topics else
            "No news topics selected. Say 'watch news about' followed by a topic.")
