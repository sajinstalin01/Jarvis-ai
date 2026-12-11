"""News search used by the desktop topic monitor."""


def _ddg_news(topic, max_results=5):
    from ddgs import DDGS

    return DDGS(timeout=8).news(query=topic, backend="duckduckgo", max_results=max_results)
