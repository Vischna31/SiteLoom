from audit_core.profile_loader import find_profile
from crawler.crawl import CrawlLimits, crawl_site
from crawler.http import FetchResult


def test_crawl_stops_at_max_pages():
    profile = find_profile("edu_center", "1.0.0")
    pages = {
        "https://vector-edu.example/": b"<html><body><a href='https://vector-edu.example/a'>A</a><a href='https://vector-edu.example/b'>B</a><p>start page with enough text for parser to keep going here</p></body></html>",
        "https://vector-edu.example/a": b"<html><body><p>page a with enough visible text for the crawler parser to accept it as html content</p></body></html>",
        "https://vector-edu.example/b": b"<html><body><p>page b with enough visible text for the crawler parser to accept it as html content</p></body></html>",
        "https://vector-edu.example/robots.txt": b"User-agent: *\nAllow: /\n",
    }

    def fetcher(url):
        body = pages.get(url, b"")
        status = 200 if body else 404
        return FetchResult(str(status), status, "text/html", body, url)

    result = crawl_site(
        "https://vector-edu.example/",
        profile,
        CrawlLimits(max_pages=1, max_depth=3, timeout_sec=30, respect_robots=True, delay_sec=0),
        fetcher=fetcher,
    )
    assert len(result.pages) == 1
    assert "max_pages" in result.limits_hit
    assert result.plan_closed is False
