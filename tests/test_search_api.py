import asyncio
import json
import socket

import pytest

from agentmesh.agents import api, public_http, search


def sample_spec():
    return {
        "openapi": "3.1.1",
        "info": {"title": "Widget API", "version": "1"},
        "servers": [{"url": "https://{host}/v1", "variables": {"host": {"default": "api.example.com"}}}],
        "paths": {
            "/widgets/{id}": {
                "parameters": [{"$ref": "#/components/parameters/WidgetId"}],
                "get": {
                    "operationId": "getWidget",
                    "parameters": [
                        {"name": "expanded", "in": "query", "schema": {"type": "boolean"}},
                    ],
                },
                "delete": {"operationId": "deleteWidget"},
            },
        },
        "components": {
            "parameters": {"WidgetId": {"name": "id", "in": "path", "schema": {"type": "string"}}},
        },
    }


def test_public_url_rejects_unsafe_targets():
    for target in (
        "http://example.com/",
        "https://127.0.0.1/",
        "https://[::ffff:127.0.0.1]/",
        "https://[ff02::1]/",
        "https://172.16.0.3/",
        "https://example.com:8443/",
        "https://editor@example.com/",
        "https://example.com\\path/",
        "https://example.com/\r\n",
    ):
        with pytest.raises(ValueError):
            public_http.public_url(target)
    assert public_http.public_url("https://example.com/a%20b#part") == "https://example.com/a%20b"


def test_dns_rejects_mixed_public_and_private_addresses(monkeypatch):
    monkeypatch.setattr(
        public_http.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.30.40", 443)),
        ],
    )
    with pytest.raises(ValueError, match="only to public"):
        public_http._public_addresses("example.com")


def test_search_keeps_sources_and_strips_snippet_markup(monkeypatch):
    async def get(url):
        assert "srsearch=Richard+Feynman" in url
        data = {
            "query": {
                "search": [
                    {"title": "Richard Feynman", "pageid": 25536, "snippet": "<em>Richard</em> Feynman"}
                ]
            }
        }
        return public_http.PublicResponse(url, 200, "application/json", "utf-8", json.dumps(data).encode())

    monkeypatch.setattr(search, "fetch", get)
    result = asyncio.run(search.run({"query": "Richard Feynman", "limit": 1}, None))
    assert result["results"] == [
        {
            "title": "Richard Feynman",
            "url": "https://en.wikipedia.org/?curid=25536",
            "snippet": "Richard Feynman",
        }
    ]


def test_extract_ignores_non_content_and_preserves_final_url(monkeypatch):
    async def get(url, *, accept):
        return public_http.PublicResponse(
            "https://example.com/final", 200, "text/html", "utf-8",
            b"<title>Test &amp; title</title><nav>Skip</nav><h1>Hello</h1>"
            b"<script>hidden</script><p>Real text</p>",
        )

    monkeypatch.setattr(search, "fetch", get)
    result = asyncio.run(search.run({"url": "https://example.com/"}, None))
    assert result == {
        "source_url": "https://example.com/final",
        "title": "Test & title",
        "text": "Hello Real text",
        "truncated": False,
    }


def test_openapi_to_rest_round_trip(monkeypatch):
    async def get(url):
        assert url == "https://api.example.com/v1/widgets/a%2Fb?expanded=false"
        return public_http.PublicResponse(url, 200, "application/json", "utf-8", b'{"id":"a/b"}')

    spec = sample_spec()
    inspection = asyncio.run(api.run({"spec": spec}, None))
    assert inspection["operation_count"] == 2
    result = asyncio.run(api.run({"action": "adapter", "spec": spec, "operation_id": "getWidget"}, None))
    monkeypatch.setattr(api, "fetch", get)
    response = asyncio.run(
        api.run(
            {
                "action": "call",
                "adapter": result["adapter"],
                "arguments": {"path": {"id": "a/b"}, "query": {"expanded": False}},
            },
            None,
        )
    )
    assert response["status"] == 200
    assert response["body"] == {"id": "a/b"}


def test_api_rejects_write_operations_and_undeclared_parameters():
    spec = sample_spec()
    with pytest.raises(ValueError, match="read-only GET"):
        asyncio.run(api.run({"action": "adapter", "spec": spec, "operation_id": "deleteWidget"}, None))
    result = asyncio.run(api.run({"action": "adapter", "spec": spec, "operation_id": "getWidget"}, None))
    with pytest.raises(ValueError, match="undeclared"):
        asyncio.run(
            api.run(
                {
                    "action": "call",
                    "adapter": result["adapter"],
                    "arguments": {"path": {"id": "one"}, "query": {"invented": True}},
                },
                None,
            )
        )
