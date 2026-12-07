import unittest
from datetime import date

from tracker.source_review import find_prohibition, review_source


class FakeResponse:
    def __init__(self, url, status=200, text="", content_type="text/html"):
        self.url, self.status_code, self.text = url, status, text
        self.headers = {"Content-Type": content_type}
        self.ok = status < 400


def site(pages):
    def get(url):
        if url in pages:
            return FakeResponse(url, *pages[url]) if isinstance(pages[url], tuple) else FakeResponse(url, text=pages[url])
        return FakeResponse(url, 404)
    return get


SOURCE = {"id": "s", "url": "https://org.example/events", "permitted_use": "REVIEW_REQUIRED", "enabled": False}


class SourceReviewTests(unittest.TestCase):
    def test_enables_source_when_robots_and_terms_permit(self):
        reviewed = review_source(SOURCE, get=site({
            "https://org.example/events": '<a href="/terms">Terms of use</a>',
            "https://org.example/robots.txt": "User-agent: *\nDisallow: /admin",
            "https://org.example/terms": "Content is provided for information only.",
        }), today=date(2026, 12, 7))
        self.assertTrue(reviewed["enabled"])
        self.assertEqual(reviewed["permitted_use"], "ALLOW")
        self.assertEqual(reviewed["terms_url"], "https://org.example/terms")

    def test_disallows_when_terms_prohibit_scraping(self):
        reviewed = review_source(SOURCE, get=site({
            "https://org.example/events": '<a href="/terms">Terms</a>',
            "https://org.example/terms": "You must not use any robot or scraper to copy content.",
        }))
        self.assertEqual(reviewed["permitted_use"], "DISALLOW")
        self.assertIn("scraper", reviewed["permission_reason"])

    def test_disallows_when_robots_blocks_page(self):
        reviewed = review_source(SOURCE, get=site({
            "https://org.example/events": "<p>Events</p>",
            "https://org.example/robots.txt": "User-agent: *\nDisallow: /",
        }))
        self.assertEqual(reviewed["permitted_use"], "DISALLOW")
        self.assertFalse(reviewed["enabled"])

    def test_missing_page_stays_for_manual_review(self):
        reviewed = review_source(SOURCE, get=site({}))
        self.assertEqual(reviewed["permitted_use"], "REVIEW_REQUIRED")
        self.assertIn("HTTP 404", reviewed["permission_reason"])

    def test_ordinary_privacy_text_is_not_a_prohibition(self):
        self.assertIsNone(find_prohibition("We use cookies to improve your experience. Contact us for help."))


if __name__ == "__main__":
    unittest.main()
