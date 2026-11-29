"""Import of browser cookies (Netscape `cookies.txt` format).

Export the file from your browser with a "cookies.txt" extension (it is also the format
used by curl, wget and yt-dlp). The cookies are loaded into the HTTP client's cookie jar,
which only sends them to the sites and paths they belong to (domain, path, Secure flag,
expiry), including after redirects. Cookie values are never copied into the saved state:
only the path of the file is stored.
"""

from __future__ import annotations

import http.cookiejar
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

HTTPONLY_PREFIX = "#HttpOnly_"  # browsers mark HttpOnly cookies with this prefix


@dataclass(frozen=True)
class CookieEntry:
    domain: str
    include_subdomains: bool
    path: str
    secure: bool
    expires: int  # Unix timestamp, 0 for a session cookie
    name: str
    value: str


def parse_cookies(text: str) -> list[CookieEntry]:
    """Parse the content of a cookies.txt file. Lines that are not valid cookies are ignored."""
    entries: list[CookieEntry] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue
        if line.startswith(HTTPONLY_PREFIX):
            line = line[len(HTTPONLY_PREFIX):]
        elif line.lstrip().startswith("#"):  # comment (such as the "Netscape HTTP Cookie File" header)
            continue
        fields = line.split("\t")
        if len(fields) < 7:  # some tools separate the fields with spaces instead of tabs
            fields = line.split(None, 6)
        if len(fields) < 7:
            continue
        domain, subdomains, path, secure, expires, name = (field.strip() for field in fields[:6])
        value = "\t".join(fields[6:]).strip()
        try:
            expires_at = int(float(expires))
        except ValueError:
            continue
        if not domain or not (name or value):
            continue
        entries.append(CookieEntry(
            domain=domain,
            # A domain starting with a dot always applies to its subdomains, whatever the flag says
            include_subdomains=subdomains.upper() == "TRUE" or domain.startswith("."),
            path=path or "/",
            secure=secure.upper() == "TRUE",
            expires=max(0, expires_at),
            name=name,
            value=value,
        ))
    return entries


def load_cookies(path: str) -> list[CookieEntry]:
    """Read a cookies.txt file. Raises ValueError if it cannot be read or holds no cookie."""
    try:
        text = Path(path).expanduser().read_text("utf-8-sig", errors="replace")
    except OSError as e:
        raise ValueError(f"cannot read the cookies file: {e}") from e
    entries = parse_cookies(text)
    if not entries:
        raise ValueError("no cookie found in the file (the Netscape cookies.txt format is expected)")
    return entries


def to_http_cookies(entries: list[CookieEntry], now: float | None = None) -> list[http.cookiejar.Cookie]:
    """Convert the entries to cookie-jar cookies, skipping the ones that already expired."""
    now = time.time() if now is None else now
    cookies = []
    for entry in entries:
        if entry.expires and entry.expires < now:
            continue
        domain = entry.domain
        if entry.include_subdomains and not domain.startswith("."):
            domain = "." + domain
        cookies.append(http.cookiejar.Cookie(
            version=0, name=entry.name, value=entry.value,
            port=None, port_specified=False,
            domain=domain, domain_specified=entry.include_subdomains,
            domain_initial_dot=domain.startswith("."),
            path=entry.path, path_specified=True,
            secure=entry.secure,
            expires=entry.expires or None, discard=entry.expires == 0,
            comment=None, comment_url=None, rest={}, rfc2109=False,
        ))
    return cookies


def add_to_client(client: httpx.AsyncClient, entries: list[CookieEntry]) -> int:
    """Put the cookies in the client's jar. Returns how many are usable (not expired)."""
    jar = client.cookies.jar
    # Cookies without the "subdomains" flag must only go back to the exact host that owns them
    jar.set_policy(http.cookiejar.DefaultCookiePolicy(
        strict_ns_domain=http.cookiejar.DefaultCookiePolicy.DomainStrictNonDomain))
    cookies = to_http_cookies(entries)
    for cookie in cookies:
        jar.set_cookie(cookie)
    return len(cookies)


def is_readable_by_others(path: str) -> bool:
    """True if other users of the machine can read the file (it holds session secrets)."""
    if sys.platform.startswith("win"):
        return False
    try:
        return bool(os.stat(path).st_mode & 0o077)
    except OSError:
        return False
