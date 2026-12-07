import unittest
from datetime import date

from tracker.leads import (
    build_event_leads, classify, find_city, normalize_name, parse_dates, records_from_table,
)

TODAY = date(2026, 12, 7)


class DateParsingTests(unittest.TestCase):
    def test_common_listing_formats(self):
        cases = {
            "Plastivision India 2027 Jan 21– 25, 2027": ("2027-01-21", "2027-01-25"),
            "Dec 18 - Dec 20, 2026 Bharat Mandapam": ("2026-12-18", "2026-12-20"),
            "12 - 14 March 2027, Mumbai": ("2027-03-12", "2027-03-14"),
            "30 January to 3 February 2027": ("2027-01-30", "2027-02-03"),
            "April 29- May 2,2027": ("2027-04-29", "2027-05-02"),
            "16th January 2027": ("2027-01-16", "2027-01-16"),
            "2027-01-16T11:00:00+05:30": ("2027-01-16", "2027-01-16"),
            "March 23-25, 2027": ("2027-03-23", "2027-03-25"),
            "Feb 5–7, 2027": ("2027-02-05", "2027-02-07"),
            "30 Dec 2026 - 2 Jan 2027": ("2026-12-30", "2027-01-02"),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_dates(text), expected)

    def test_text_without_a_date(self):
        self.assertIsNone(parse_dates("Show catalogue 2027"))
        self.assertIsNone(parse_dates("Read more"))


class ClassificationTests(unittest.TestCase):
    def test_city_and_region(self):
        self.assertEqual(find_city("India Expo Centre, Greater Noida"), ("Greater Noida", "Delhi NCR"))
        self.assertEqual(find_city("Bombay Exhibition Centre, Goregaon"), ("Mumbai", "Mumbai"))
        self.assertEqual(find_city("BIEC, Bengaluru"), ("Bengaluru", "Bengaluru"))
        self.assertIsNone(find_city("Istanbul, Turkey"))

    def test_suitability_hints(self):
        self.assertEqual(classify("International Leather Fair")["suitability"], "AMBER")
        self.assertEqual(classify("India Warehousing Show")["suitability"], "GREEN")
        self.assertEqual(classify("Meat and Poultry Expo")["suitability"], "RED")
        self.assertEqual(classify("Synthetic leather footwear fair")["suitability"], "GREEN")
        self.assertEqual(classify("Annual Gala")["suitability"], "UNKNOWN")
        self.assertEqual(classify("Supply Chain Summit")["event_type"], "CONFERENCE_SUMMIT")
        self.assertEqual(classify("Logistics Excellence Awards")["event_type"], "AWARDS_NETWORKING")

    def test_names_match_across_years_and_editions(self):
        self.assertEqual(normalize_name("17th PRINTPACK INDIA 2027"), normalize_name("PrintPack India"))


class LeadBuildingTests(unittest.TestCase):
    def test_pdf_table_rows_become_records(self):
        table = [
            ["S. No", "Event Name", "Dates", "Location/V enue", "Overview", "Name of Organization/EPC", "Website"],
            ["1.", "Plastivision India 2027", "Jan 21-25, 2027", "Bombay Exhibition Centre, Mumbai",
             "Plastics exhibition", "AIPMA", "https://www.plastivision.org/"],
            ["2.", "Old Fair 2026", "Feb 1-3, 2026", "Chennai Trade Centre, Chennai", "", "", ""],
        ]
        records = records_from_table(table)
        self.assertEqual(records[0]["name"], "Plastivision India 2027")
        self.assertEqual(records[0]["website"], "https://www.plastivision.org/")

    def test_upcoming_indian_events_become_leads_and_duplicates_are_skipped(self):
        candidates = [
            {"candidate_id": "a1", "title": "India Women Trade Fair IWTF 2026", "url": "https://www.ficci.in/event-details/1",
             "observed_date_city_text": "India Women Trade Fair IWTF 2026 Dec 18 - Dec 20, 2026 Bharat Mandapam, New Delhi.",
             "discovery_source_ids": ["ficci-events"], "candidate_type": "event_page_link"},
            {"candidate_id": "a2", "title": "InterDye 2026, Istanbul", "url": "https://www.ficci.in/event-details/2",
             "observed_date_city_text": "InterDye 2026 Nov 25 - Nov 27, 2026 Istanbul, Turkey",
             "discovery_source_ids": ["ficci-events"], "candidate_type": "event_page_link"},
            {"candidate_id": "a3", "title": "New Delhi World Book Fair 2027", "url": "https://www.nbtindia.gov.in/x",
             "observed_date_city_text": "2027-01-16T11:00:00+05:30 | New Delhi | Bharat Mandapam",
             "discovery_source_ids": ["nbt-ndwbf"], "candidate_type": "event_page_link"},
        ]
        existing = [{"key": "nbt", "name": "New Delhi World Book Fair 2027", "start": "2027-01-16"}]
        leads = build_event_leads(candidates, [], existing, today=TODAY)
        self.assertEqual([lead["name"] for lead in leads], ["India Women Trade Fair IWTF 2026"])
        lead = leads[0]
        self.assertEqual(lead["start"], "2026-12-18")
        self.assertEqual(lead["city"], "New Delhi")
        self.assertEqual(lead["details"]["region"], "Delhi NCR")
        self.assertEqual(lead["details"]["audit_status"], "Auto lead")
        self.assertTrue(lead["key"].startswith("lead-"))


class LeadNameTests(unittest.TestCase):
    def test_tags_navigation_and_bare_places_are_not_event_names(self):
        from tracker.leads import _clean_name
        for title in ["# Coffee", "Skip to content 22", "Delhi", "Dated event listing â€” Delhi",
                      "20-24 February, 2027 India Expo Mart, Greater Noida NCR, India"]:
            with self.subTest(title=title):
                self.assertEqual(_clean_name(title, "", "https://x.example/e/1"), "")

    def test_names_are_tidied(self):
        from tracker.leads import _clean_name
        self.assertEqual(_clean_name("Cosmoprof India Mumbai 2026 event", "", "https://x.example/a"),
                         "Cosmoprof India Mumbai 2026")
        self.assertEqual(_clean_name("CIO 100 Awards &amp; Conference India", "", "https://x.example/b"),
                         "CIO 100 Awards & Conference India")
        self.assertEqual(_clean_name("12th India Water Conclave 16th Feb 2027", "", "https://x.example/c"),
                         "12th India Water Conclave")
        self.assertEqual(_clean_name("3rd Edition of Education Summit", "", "https://x.example/d"),
                         "3rd Edition of Education Summit")
        self.assertEqual(_clean_name("Award", "", "https://ih.example/awards-2027"), "Awards 2027")


class LeadIdentityTests(unittest.TestCase):
    def test_name_contained_in_tracked_event_is_a_duplicate(self):
        candidates = [{"candidate_id": "p1", "title": "PrintPack 2027", "url": "https://x.example/pp",
                       "observed_date_city_text": "30 Jan - 3 Feb 2027, India Expo Centre, Greater Noida",
                       "discovery_source_ids": ["s"], "candidate_type": "event_page_link"}]
        existing = [{"key": "pp", "name": "17th PrintPack India 2027", "start": "2027-01-30"}]
        self.assertEqual(build_event_leads(candidates, [], existing, today=TODAY), [])

    def test_page_reads_to_one_host_are_spaced(self):
        from tracker.leads import enrich_candidates
        waits, now = [], [0.0]
        candidates = [{"candidate_id": str(i), "url": f"https://org.example/e{i}", "observed_date_city_text": "",
                       "discovery_source_ids": ["s"]} for i in range(3)]
        fetched = enrich_candidates(candidates, {"s"}, lambda url: "<title>Expo</title>", lambda url: True,
                                    sleep=waits.append, clock=lambda: now[0], delay=2.0)
        self.assertEqual(fetched, 3)
        self.assertEqual(waits, [2.0, 2.0])


if __name__ == "__main__":
    unittest.main()
