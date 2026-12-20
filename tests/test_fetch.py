import pytest

from app.fetch import MAX_PAGE_BYTES, FetchError


def test_fetches_a_page(web, fetcher):
    web.set("https://shop.example/item", "<p>hello</p>")
    assert fetcher.get("https://shop.example/item") == "<p>hello</p>"


def test_robots_txt_is_respected_and_read_once(web, fetcher):
    web.set("https://shop.example/robots.txt", "User-agent: *\nDisallow: /private/", kind="text/plain")
    web.set("https://shop.example/ok", "<p>fine</p>")
    with pytest.raises(FetchError, match="robots.txt"):
        fetcher.get("https://shop.example/private/item")
    fetcher.get("https://shop.example/ok")
    assert web.requests.count("https://shop.example/robots.txt") == 1


def test_robots_can_be_turned_off(web, fetcher):
    web.set("https://shop.example/robots.txt", "User-agent: *\nDisallow: /", kind="text/plain")
    web.set("https://shop.example/item", "<p>ok</p>")
    fetcher.respect_robots = False
    assert fetcher.get("https://shop.example/item") == "<p>ok</p>"


def test_robots_server_error_means_try_later(web, fetcher):
    web.set("https://shop.example/robots.txt", "oops", status=503, kind="text/plain")
    with pytest.raises(FetchError, match="unavailable"):
        fetcher.get("https://shop.example/item")


@pytest.mark.parametrize("status, body, kind, message", [
    (404, "gone", "text/html", "answered 404"),
    (200, "%PDF", "application/pdf", "Not a web page"),
    (200, "x" * (MAX_PAGE_BYTES + 1), "text/html", "too large"),
])
def test_bad_pages(web, fetcher, status, body, kind, message):
    web.set("https://shop.example/item", body, status=status, kind=kind)
    with pytest.raises(FetchError, match=message):
        fetcher.get("https://shop.example/item")


def test_only_web_addresses(fetcher):
    with pytest.raises(FetchError, match="Not a web address"):
        fetcher.get("file:///etc/passwd")
