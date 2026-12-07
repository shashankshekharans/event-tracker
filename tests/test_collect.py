import unittest

from tracker.collect import discover_event_links, scan_sources


def approved(url):
    return {"id": url, "url": url, "enabled": True, "permitted_use": "ALLOW", "max_depth": 0}


class CollectionTests(unittest.TestCase):
    def test_follows_relevant_event_links_on_new_source(self):
        html = '''<a href="/events/india-fashion-expo-2027">India Fashion Expo 2027</a>
        <a href="/about">About us</a>
        <a href="https://other.example/2027/book-fair">Book Fair 2027</a>'''
        included, rejected = discover_event_links("https://organizer.example/calendar", html)
        links = {item["url"] for item in included}
        self.assertIn("https://organizer.example/events/india-fashion-expo-2027", links)
        self.assertIn("https://other.example/2027/book-fair", {item["url"] for item in rejected})
        self.assertNotIn("https://organizer.example/about", links)

    def test_scan_source_reports_candidates_from_fetched_page(self):
        result = scan_sources(
            [approved("https://organizer.example/calendar")],
            fetch_html=lambda url: '<a href="/events/home-expo-2027">Home Expo 2027</a>',
        )
        self.assertEqual(result["sources"][0]["outcome"], "SUCCESS_WITH_EVENTS")
        self.assertEqual(result["candidate_links"], ["https://organizer.example/events/home-expo-2027"])

    def test_discovers_generic_link_from_dated_event_card(self):
        html = '''<ul class="slider"><li class="item"><div class="content">
        Delhi 29 - 31 July, 2027 <a href="/del/">Explore Now</a>
        </div></li></ul>'''
        included, _ = discover_event_links("https://giftsworldexpo.com/", html)
        self.assertEqual(len(included), 1)
        self.assertEqual(included[0]["url"], "https://giftsworldexpo.com/del")
        self.assertIn("Delhi", included[0]["observed_date_city_text"])
        self.assertIn("2027", included[0]["observed_date_city_text"])
        self.assertIn("2027", included[0]["label"])

    def test_ficci_card_uses_title_and_skips_calendar_actions(self):
        html = '''<div class="single-list"><div class="main-content">
        <h3>India Women Trade Fair 2026</h3><h4>Dec 18 - Dec 20, 2026</h4>
        Bharat Mandapam, New Delhi
        <a href="/event-details/12345">Event Details</a>
        <a href="/event/12345">Add To Calendar</a>
        </div></div>
        <div class="single-item"><a href="/event-details/99999"><img alt="FICCI: Forthcoming Event"></a></div>'''
        included, _ = discover_event_links("https://www.ficci.in/event", html)
        self.assertEqual(len(included), 1)
        self.assertEqual(included[0]["url"], "https://www.ficci.in/event-details/12345")
        self.assertEqual(included[0]["label"], "India Women Trade Fair 2026")
        self.assertIn("Dec 18 - Dec 20, 2026", included[0]["observed_date_city_text"])

    def test_scan_sources_deduplicates_links_across_pages(self):
        html = '<a href="https://event.example/home-expo-2027">Home Expo 2027</a>'
        result = scan_sources(
            [approved("https://event.example/one"), approved("https://event.example/two")],
            fetch_html=lambda url: html,
        )
        self.assertEqual(len(result["sources"]), 2)
        self.assertEqual(result["candidate_links"], ["https://event.example/home-expo-2027"])


    def test_recognises_events_two_years_ahead(self):
        from tracker.paths import planning_years
        year = planning_years()[-1]
        html = f'<p>Mumbai 12 - 14 March {year} <a href="/mumbai/">Explore Now</a></p>'
        included, _ = discover_event_links("https://organizer.example/", html)
        self.assertEqual(len(included), 1)

    def test_robots_disallowed_page_is_blocked_without_fetching(self):
        from tracker.collect import scan_source, source_spec
        fetched = []
        result = scan_source(source_spec(approved("https://organizer.example/calendar")),
                             fetch_page=lambda url: fetched.append(url) or "",
                             allowed=lambda url: False)
        self.assertEqual(result["outcome"], "BLOCKED")
        self.assertIn("robots.txt", result["error"])
        self.assertEqual(fetched, [])

    def test_missing_page_keeps_http_status_in_error(self):
        import requests
        from tracker.collect import scan_source, source_spec

        def missing(url):
            response = requests.Response()
            response.status_code = 404
            raise requests.HTTPError("404 Client Error", response=response)

        result = scan_source(source_spec(approved("https://organizer.example/calendar")), fetch_page=missing)
        self.assertEqual(result["error"], "HTTP 404: https://organizer.example/calendar")

    def test_robots_rules_follow_rfc_9309(self):
        from tracker.collect import robots_allows_from
        self.assertTrue(robots_allows_from(404, "", "https://a.example/events"))
        self.assertFalse(robots_allows_from(503, "", "https://a.example/events"))
        self.assertFalse(robots_allows_from(200, "User-agent: *\nDisallow: /events", "https://a.example/events"))
        self.assertTrue(robots_allows_from(200, "User-agent: *\nDisallow: /admin", "https://a.example/events"))


    def test_speaker_and_award_links_are_kept_as_opportunities(self):
        html = """<a href="/call-for-speakers">Call for Speakers</a>
        <a href="/awards/nominations">Submit your nomination</a>
        <a href="/awards/2023-winners">2023 Award winners</a>"""
        included, _ = discover_event_links("https://summit.example/", html)
        kinds = {item["url"]: item.get("opportunity_kind") for item in included}
        self.assertEqual(kinds["https://summit.example/call-for-speakers"], "SPEAKER")
        self.assertEqual(kinds["https://summit.example/awards/nominations"], "AWARD")
        self.assertNotIn("https://summit.example/awards/2023-winners", kinds)


if __name__ == "__main__":
    unittest.main()
