"""Bounded, credential-free HTTPS retrieval for public agent inputs."""

import asyncio
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from contextlib import closing
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit


USER_AGENT = "AgentMesh/0.1 (https://github.com/hyunhomon/aws-winterhack)"
MAX_BODY = 512 * 1024
REDIRECT_CODES = {301, 302, 303, 307, 308}
DOMAIN = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.?")


def public_url(url):
    if not isinstance(url, str) or not 0 < len(url) <= 4096:
        raise ValueError("Provide a public HTTPS URL of at most 4,096 characters.")
    if any(ord(character) <= 32 or ord(character) == 127 for character in url):
        raise ValueError("Encode whitespace and control characters in the URL.")
    try:
        parsed = urlsplit(url)
        port = parsed.port
        host = (parsed.hostname or "").encode("idna").decode("ascii")
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Invalid HTTPS URL.") from exc
    if (
        parsed.scheme != "https"
        or port not in {443, None}
        or parsed.username is not None
        or "\\" in url
    ):
        raise ValueError("Use HTTPS on port 443 without credentials.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if not DOMAIN.fullmatch(host) or "." not in host.rstrip("."):
            raise ValueError("Provide a fully qualified public hostname.")
        authority = host
    else:
        if not _is_public(address):
            raise ValueError("The destination must have a public IP address.")
        authority = f"[{host}]" if address.version == 6 else host
    path = quote(parsed.path or "/", safe="/:@!$&'()*+,;=-._~%")
    query = quote(parsed.query, safe="/?:@!$&'()*+,;=-._~%")
    return urlunsplit(("https", authority, path, query, ""))


def _is_public(address):
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        elif address.sixtofour is not None or address.teredo is not None:
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def _public_addresses(host):
    records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    if not addresses or not all(_is_public(ipaddress.ip_address(item)) for item in addresses):
        raise ValueError("The hostname must resolve only to public IP addresses.")
    return addresses


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Connect to the validated IP while verifying TLS for the original hostname.
        raw_socket = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
        except BaseException:
            raw_socket.close()
            raise


@dataclass(frozen=True)
class PublicResponse:
    url: str
    status: int
    content_type: str
    charset: str
    body: bytes

    def text(self):
        try:
            return self.body.decode(self.charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def json(self):
        try:
            return json.loads(self.body, parse_constant=_reject_constant)
        except (ValueError, RecursionError) as exc:
            raise ValueError("The endpoint did not return valid JSON.") from exc

    def require_success(self):
        if not 200 <= self.status < 300:
            raise ValueError(f"The upstream endpoint returned HTTP {self.status}.")
        return self


def _reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _read_body(response, deadline):
    body = bytearray()
    while len(body) <= MAX_BODY:
        if time.monotonic() >= deadline:
            raise TimeoutError
        chunk = response.read1(min(16384, MAX_BODY + 1 - len(body)))
        if not chunk:
            return bytes(body)
        body.extend(chunk)
    raise ValueError("Upstream response exceeded the 512 KiB limit.")


def _fetch_sync(url, headers, post_body, timeout):
    deadline = time.monotonic() + timeout
    for redirect in range(4):
        url = public_url(url)
        parsed = urlsplit(url)
        addresses = _public_addresses(parsed.hostname)
        target = urlunsplit(("", "", parsed.path, parsed.query, ""))
        for address in addresses[:4]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            conn = _PinnedHTTPS(parsed.hostname, address, min(3.0, remaining))
            try:
                conn.connect()
            except OSError:
                conn.close()
                if address == addresses[:4][-1]:
                    raise
                continue
            break
        with closing(conn):
            method = "POST" if post_body is not None else "GET"
            conn.request(method, target, body=post_body, headers=headers)
            with conn.getresponse() as response:
                location = response.getheader("Location")
                if response.status in REDIRECT_CODES and location:
                    if post_body is not None:
                        raise ValueError("The search provider returned an unexpected redirect.")
                    if redirect == 3:
                        raise ValueError("The URL exceeded the redirect limit.")
                    url = urljoin(url, location)
                    continue
                content_encoding = (response.getheader("Content-Encoding") or "").lower().strip()
                if content_encoding not in {"", "identity"}:
                    raise ValueError("The endpoint did not return an uncompressed response.")
                body = _read_body(response, deadline)
                return PublicResponse(
                    url,
                    response.status,
                    response.headers.get_content_type(),
                    response.headers.get_content_charset() or "utf-8",
                    body,
                )
    raise ValueError("Could not retrieve the URL.")


async def _fetch(url, *, accept, post_body=None, token=None):
    headers = {"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "identity"}
    if post_body is not None:
        headers.update({"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_fetch_sync, url, headers, post_body, 9.0), timeout=9.5
        )
    except TimeoutError as exc:
        raise ValueError("The upstream request timed out.") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("The public HTTPS endpoint could not be reached.") from exc


async def fetch(url, *, accept="application/json, text/plain;q=0.8"):
    return await _fetch(url, accept=accept)


async def tavily_search(payload, token):
    return await _fetch(
        "https://api.tavily.com/search",
        accept="application/json",
        post_body=json.dumps(payload).encode("utf-8"),
        token=token,
    )
