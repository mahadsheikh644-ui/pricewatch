"""Downloads product pages politely: an honest user agent, robots.txt respected, size capped."""

import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

MAX_PAGE_BYTES = 5 * 1024 * 1024
ROBOTS_CACHE_SECONDS = 24 * 3600


class FetchError(Exception):
    pass


class Fetcher:
    def __init__(self, *, user_agent: str, respect_robots: bool = True, timeout: float = 20.0,
                 transport: httpx.BaseTransport | None = None):
        self.user_agent = user_agent
        self.respect_robots = respect_robots
        self.client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml",
                     "Accept-Language": "en"},
            timeout=timeout, follow_redirects=True, transport=transport)
        self._robots: dict[str, tuple[RobotFileParser, float]] = {}  # origin -> (rules, read at)

    def close(self):
        self.client.close()

    def get(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise FetchError("Not a web address")
        if self.respect_robots and not self._allowed(url):
            raise FetchError("The site's robots.txt asks bots not to visit this page")
        try:
            with self.client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise FetchError(f"The page answered {response.status_code}")
                kind = response.headers.get("content-type", "")
                if "html" not in kind and "xml" not in kind:
                    raise FetchError(f"Not a web page ({kind or 'unknown type'})")
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_PAGE_BYTES:
                        raise FetchError("The page is too large")
                return body.decode(response.encoding or "utf-8", errors="replace")
        except httpx.TimeoutException:
            raise FetchError("The page took too long to answer") from None
        except httpx.HTTPError as exc:
            raise FetchError(f"Could not reach the site ({type(exc).__name__})") from None

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser, read_at = self._robots.get(origin, (None, 0.0))
        if parser is None or time.monotonic() - read_at > ROBOTS_CACHE_SECONDS:
            parser = RobotFileParser()
            try:
                response = self.client.get(origin + "/robots.txt")
            except httpx.HTTPError:
                raise FetchError("Could not read the site's robots.txt") from None
            if response.status_code >= 500:
                raise FetchError("The site's robots.txt is unavailable; trying again later")
            # 4xx (usually 404): the site has no rules, so everything is allowed.
            parser.parse(response.text.splitlines() if response.status_code == 200 else [])
            self._robots[origin] = (parser, time.monotonic())
        return parser.can_fetch(self.user_agent, url)
