import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import requests
from protego import Protego


class RequestPolicy:
    """Apply robots.txt rules and request pacing to direct publisher requests."""

    USER_AGENT = "StockAnalyzer/1.0"
    MIN_INTERVAL = 2.0
    MAX_PACING_WAIT = 10.0
    ROBOTS_TTL = 24 * 60 * 60
    ERROR_TTL = 5 * 60
    REDIRECTS = {301, 302, 303, 307, 308}

    def __init__(self, session: requests.Session):
        self.session = session
        self.robots = {}
        self.last_request = {}
        self.blocked_until = {}

    @staticmethod
    def retry_delay(value: str | None, default: float = 60.0) -> float:
        """Parse Retry-After as seconds or an HTTP date."""
        if value:
            try:
                value = value.strip()
                if value.isascii() and value.isdigit():
                    return float(int(value))
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
        return default

    @staticmethod
    def _origin(url: str) -> tuple[str, str]:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValueError("Invalid publisher URL.")
        return f"{parts.scheme}://{parts.netloc.lower()}", parts.hostname.lower()

    def _request(self, url: str, accept: str, interval: float = MIN_INTERVAL) -> requests.Response | None:
        """Make one paced request, without automatic redirects or retries."""
        _, host = self._origin(url)
        now = time.monotonic()
        if now < self.blocked_until.get(host, 0):
            return None

        wait = self.last_request.get(host, float("-inf")) + interval - now
        if wait > self.MAX_PACING_WAIT:
            return None
        if wait > 0:
            time.sleep(wait)

        try:
            response = self.session.get(url, headers={"Accept": accept, "User-Agent": self.USER_AGENT},
                                        timeout=20, allow_redirects=False)
        finally:
            self.last_request[host] = time.monotonic()

        retry_after = response.headers.get("Retry-After")
        if response.status_code in {429, 503} or retry_after is not None:
            delay = self.retry_delay(retry_after)
            self.blocked_until[host] = time.monotonic() + delay
            print(f"Deferring publisher {host} for {delay:.0f} seconds.")
            return None
        return response

    def _robots_rules(self, origin: str) -> Protego | None:
        """Cache robots rules per origin; skip sites whose rules cannot be checked."""
        cached = self.robots.get(origin)
        if cached and time.monotonic() < cached[0]:
            return cached[1]

        rules = None
        ttl = self.ERROR_TTL
        url = f"{origin}/robots.txt"
        try:
            # Robots redirects are bounded and paced, even across origins.
            for _ in range(6):
                response = self._request(url, "text/plain")
                if response is None:
                    break
                if response.status_code in self.REDIRECTS and response.headers.get("Location"):
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status_code == 200:
                    rules = Protego.parse(response.text[:512 * 1024])
                    ttl = self.ROBOTS_TTL
                elif response.status_code in {404, 410}:
                    rules = Protego.parse("")
                    ttl = self.ROBOTS_TTL
                break
        except (requests.RequestException, ValueError):
            pass

        self.robots[origin] = (time.monotonic() + ttl, rules)
        return rules

    def get_article(self, url: str) -> requests.Response | None:
        """Check every article URL, including redirect destinations, before fetching."""
        for _ in range(6):
            origin, host = self._origin(url)
            if time.monotonic() < self.blocked_until.get(host, 0):
                return None
            rules = self._robots_rules(origin)
            if rules is None or not rules.can_fetch(url, self.USER_AGENT):
                print(f"Skipping {url}: robots.txt disallows access or is unavailable.")
                return None

            interval = max(self.MIN_INTERVAL, rules.crawl_delay(self.USER_AGENT) or 0)
            rate = rules.request_rate(self.USER_AGENT)
            if rate and rate.requests > 0:
                interval = max(interval, rate.seconds / rate.requests)

            response = self._request(url, "text/html", interval)
            if response is None:
                return None
            if response.status_code in self.REDIRECTS:
                location = response.headers.get("Location")
                if not location:
                    return None
                url = urljoin(url, location)
                continue
            response.raise_for_status()
            return response if response.status_code == 200 else None
        return None
