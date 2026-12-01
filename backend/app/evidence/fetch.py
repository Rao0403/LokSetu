from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.evidence.models import AccessMode, SourceSpec, now_utc


USER_AGENT = "LokSetuEvidence/1.0 (+https://github.com/Rao0403/LokSetu)"


class FetchBlocked(ValueError):
    pass


class FetchUnavailable(FetchBlocked):
    def __init__(self, message: str, *, retry_after: float = 0):
        super().__init__(message)
        self.retry_after = retry_after


def current_fetch_policy(source: SourceSpec, today: date) -> bool:
    checked = source.policy_checked_on
    return bool(source.access_mode == AccessMode.FETCH and source.reuse_allowed and checked
                and 0 <= (today - checked).days <= 180)


@dataclass(frozen=True)
class FetchResult:
    url: str
    status_code: int
    content: bytes
    media_type: str
    etag: str | None = None
    last_modified: str | None = None


class OfficialFetcher:
    def __init__(self, *, client: httpx.Client | None = None, sleep=time.sleep, clock=time.monotonic, resolver=socket.getaddrinfo, rate_limit=None):
        self.client = client or httpx.Client(timeout=httpx.Timeout(25, connect=10), trust_env=False, follow_redirects=False, limits=httpx.Limits(max_keepalive_connections=0))
        self.owns_client = client is None
        self.sleep, self.clock, self.resolver = sleep, clock, resolver
        self.rate_limit = rate_limit
        self.last_request: dict[str, float] = {}
        self.host_intervals: dict[str, float] = {}
        self.lock = threading.Lock()

    def close(self) -> None:
        if self.owns_client:
            self.client.close()

    def validate_url(self, url: str, source: SourceSpec) -> list[str]:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname not in source.allowed_hosts or parsed.username or parsed.password or parsed.port:
            raise FetchBlocked("URL or redirect is outside the approved HTTPS hosts")
        try:
            addresses = self.resolver(parsed.hostname, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise FetchBlocked("Source DNS resolution failed") from exc
        if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise FetchBlocked("Source must resolve exclusively to public IP addresses")
        return list(dict.fromkeys(item[4][0] for item in addresses))

    def _pace(self, host: str, seconds: float) -> None:
        if self.rate_limit:
            self.sleep(self.rate_limit(host, seconds))
            return
        with self.lock:
            remaining = seconds - (self.clock() - self.last_request.get(host, float("-inf")))
            if remaining > 0:
                self.sleep(remaining)
            self.last_request[host] = self.clock()

    def _request(self, url: str, source: SourceSpec, headers: dict[str, str], *, max_bytes: int, authorize=None) -> FetchResult:
        for redirect in range(5):
            addresses = self.validate_url(url, source)
            if authorize:
                authorize(url)
            for attempt in range(3):
                host = urlsplit(url).hostname or ""
                self._pace(host, max(source.minimum_interval_seconds, self.host_intervals.get(host, 0)))
                try:
                    # Connect to the validated IP while retaining hostname certificate verification.
                    target = httpx.URL(url).copy_with(host=addresses[attempt % len(addresses)])
                    request_headers = {"User-Agent": USER_AGENT, "Host": host, "Connection": "close", **headers}
                    with self.client.stream("GET", target, headers=request_headers, extensions={"sni_hostname": host}, follow_redirects=False) as response:
                        status = response.status_code
                        if status in (429, 500, 502, 503, 504):
                            retry_after = response.headers.get("Retry-After", "")
                            if retry_after.isascii() and retry_after.isdecimal():
                                delay = float(retry_after)
                            elif retry_after:
                                try:
                                    delay = max(0, (parsedate_to_datetime(retry_after) - now_utc()).total_seconds())
                                except (TypeError, ValueError):
                                    delay = 2 ** attempt
                            else:
                                delay = 2 ** attempt
                            if delay > 30:
                                raise FetchUnavailable("Server Retry-After exceeds immediate retry budget", retry_after=delay)
                            if attempt == 2:
                                raise FetchUnavailable(f"Source unavailable (HTTP {status})", retry_after=delay)
                            response.close()
                            self.sleep(max(delay, 1))
                            continue
                        if status in (301, 302, 303, 307, 308):
                            location = response.headers.get("location")
                            if not location:
                                raise FetchBlocked("Redirect has no Location")
                            url = urljoin(url, location)
                            # Do not send conditional headers to a different resource.
                            headers = {}
                            break
                        content = bytearray()
                        for chunk in response.iter_bytes():
                            content.extend(chunk)
                            if len(content) > max_bytes:
                                raise FetchBlocked("Response exceeds snapshot size limit")
                        return FetchResult(
                            url=url, status_code=status, content=bytes(content),
                            media_type=response.headers.get("content-type", "").split(";")[0].lower().strip(),
                            etag=response.headers.get("etag"), last_modified=response.headers.get("last-modified"),
                        )
                except httpx.TransportError as exc:
                    if attempt == 2:
                        raise FetchUnavailable("Source transport failed after three attempts") from exc
                    self.sleep(2 ** attempt)
            else:
                raise FetchBlocked("Source retry budget exhausted")
        raise FetchBlocked("Too many source redirects")

    def fetch(self, source: SourceSpec, *, etag: str | None = None, last_modified: str | None = None) -> FetchResult:
        if source.access_mode != AccessMode.FETCH or not source.reuse_allowed:
            raise FetchBlocked(f"Source requires {source.access_mode.value}")
        if not current_fetch_policy(source, date.today()):
            raise FetchBlocked("Source policy review is missing or older than 180 days")
        policies: dict[str, RobotFileParser | None] = {}

        def authorize(url: str) -> None:
            host = urlsplit(url).hostname or ""
            if host not in policies:
                robots = self._request("https://" + host + "/robots.txt", source, {}, max_bytes=1024 * 1024)
                if robots.status_code == 200:
                    text = robots.content.decode("utf-8", errors="replace")
                    if re.search(r"<\s*(?:!doctype|html|body)", text, re.I):
                        raise FetchBlocked("robots.txt returned an HTML challenge")
                    rules = RobotFileParser()
                    rules.parse(text.splitlines())
                    policies[host] = rules
                    delay = rules.crawl_delay(USER_AGENT) or 0
                    rate = rules.request_rate(USER_AGENT)
                    interval = rate.seconds / rate.requests if rate else 0
                    if max(delay, interval) > 60:
                        raise FetchBlocked("Robots crawl interval exceeds interactive refresh budget")
                    self.host_intervals[host] = max(source.minimum_interval_seconds, delay, interval)
                elif robots.status_code == 404:
                    policies[host] = None
                else:
                    raise FetchBlocked("robots.txt could not be verified")
            rules = policies[host]
            if rules is not None and not rules.can_fetch(USER_AGENT, url):
                raise FetchBlocked("robots.txt disallows source access")

        authorize(source.url)
        headers = {}
        if etag:
            headers["If-None-Match"] = etag
        elif last_modified:
            headers["If-Modified-Since"] = last_modified
        result = self._request(source.url, source, headers, max_bytes=20 * 1024 * 1024, authorize=authorize)
        if result.status_code not in (200, 304):
            raise FetchBlocked(f"Source returned HTTP {result.status_code}")
        if result.status_code == 200 and result.media_type not in ("text/html", "application/xhtml+xml", "application/pdf"):
            raise FetchBlocked("Source is not an HTML or PDF document")
        return result
