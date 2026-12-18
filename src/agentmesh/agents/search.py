"""Live source discovery and public-page extraction."""

import os
from html.parser import HTMLParser
from urllib.parse import urlencode

from .public_http import fetch, public_url, tavily_search


WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
MAX_TEXT = 8_000


class PageText(HTMLParser):
    ignored_elements = {"script", "style", "template", "noscript", "svg", "nav", "footer"}
    block_elements = {
        "article", "br", "dd", "div", "dl", "dt", "h1", "h2", "h3", "h4",
        "header", "li", "main", "ol", "p", "section", "table", "td", "tr", "ul",
    }

    def __init__(self):
        super().__init__()
        self.parts = []
        self.title_parts = []
        self.in_title = False
        self.ignored = []

    def handle_starttag(self, tag, attrs):
        if tag in self.ignored_elements:
            self.ignored.append(tag)
        elif tag == "title":
            self.in_title = True
        elif tag in self.block_elements and not self.ignored:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.ignored and tag == self.ignored[-1]:
            self.ignored.pop()
        elif tag == "title":
            self.in_title = False
        elif tag in self.block_elements and not self.ignored:
            self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag in self.block_elements and not self.ignored:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.ignored:
            return
        if self.in_title:
            self.title_parts.append(data)
        else:
            self.parts.append(data)

    @property
    def text(self):
        return " ".join("".join(self.parts).split())

    @property
    def title(self):
        return " ".join("".join(self.title_parts).split())


def _parse_html(data):
    parser = PageText()
    try:
        parser.feed(data)
        parser.close()
    except (ValueError, AssertionError) as exc:
        raise ValueError("The upstream page could not be parsed as HTML.") from exc
    return parser


async def _wikipedia(query, limit):
    params = urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": limit,
            "srnamespace": 0,
            "srprop": "snippet",
            "format": "json",
            "formatversion": 2,
        }
    )
    response = (await fetch(f"{WIKIPEDIA_API}?{params}")).require_success().json()
    data = response.get("query") if isinstance(response, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("search"), list):
        raise ValueError("Wikipedia returned an invalid search response.")
    return [
        {
            "title": item["title"],
            "url": f"https://en.wikipedia.org/?curid={item['pageid']}",
            "snippet": _parse_html(item.get("snippet", "")).text,
        }
        for item in data["search"][:limit]
        if isinstance(item, dict)
        and isinstance(item.get("title"), str)
        and isinstance(item.get("pageid"), int)
    ]


async def _tavily(query, limit):
    token = os.getenv("TAVILY_API_KEY")
    if not token:
        raise ValueError("Web-wide search requires TAVILY_API_KEY. Wikipedia search is available.")
    response = await tavily_search(
        {"query": query, "max_results": limit, "search_depth": "basic", "safe_search": True},
        token,
    )
    data = response.require_success().json()
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("Tavily returned an invalid search response.")
    results = []
    for item in data["results"][:limit]:
        if not isinstance(item, dict):
            continue
        try:
            url = public_url(item.get("url"))
        except ValueError:
            continue
        results.append(
            {
                "title": str(item.get("title") or "")[:300],
                "url": url,
                "snippet": str(item.get("content") or "")[:1200],
            }
        )
    return results


async def _extract(payload):
    response = (
        await fetch(payload.get("url"), accept="text/html, application/xhtml+xml, text/plain")
    ).require_success()
    if response.content_type in {"text/html", "application/xhtml+xml"}:
        page = _parse_html(response.text())
        text = page.text
        title = page.title[:300]
    elif response.content_type == "text/plain":
        text = response.text().strip()
        title = ""
    else:
        raise ValueError("The URL must return an HTML or plain-text document.")
    if not text:
        raise ValueError("The page contains no extractable text.")
    return {
        "source_url": response.url,
        "title": title,
        "text": text[:MAX_TEXT],
        "truncated": len(text) > MAX_TEXT,
    }


async def run(payload, services):
    action = payload.get("action", "extract" if "url" in payload else "search")
    if action == "extract":
        return await _extract(payload)
    if action != "search":
        raise ValueError("Choose action 'search' or 'extract'.")
    query = payload.get("query")
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 300:
        raise ValueError("Provide a search query of 1 to 300 characters.")
    limit = payload.get("limit", 3)
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("Search limit must be an integer from 1 to 5.")
    provider = payload.get("provider", "wikipedia")
    if provider == "wikipedia":
        results = await _wikipedia(query.strip(), limit)
    elif provider == "tavily":
        results = await _tavily(query.strip(), limit)
    else:
        raise ValueError("Choose provider 'wikipedia' or 'tavily'.")
    return {"provider": provider, "query": query.strip(), "results": results}
