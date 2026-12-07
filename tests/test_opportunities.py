import unittest
from datetime import date

from tracker.opportunities import scanned_award_leads, scanned_speaker_routes

TODAY = date(2026, 12, 7)


def candidate(cid, title, url, kind="AWARD", text=""):
    return {"candidate_id": cid, "title": title, "url": url, "opportunity_kind": kind,
            "observed_date_city_text": text, "discovery_source_ids": ["s"]}


class ScannedOpportunityTests(unittest.TestCase):
    def test_past_editions_and_foreign_awards_are_dropped(self):
        candidates = [
            candidate("a", "2025 AWARDS EVENT Executive of the Year Awards", "https://m.example/events/eoy-2025"),
            candidate("b", "CEO of the Year Awards", "https://m.example/events/ceo-awards-united-states"),
            candidate("c", "Supply Chain Excellence Awards 2027", "https://m.example/awards/sce",
                      text="Nominations open; ceremony in Mumbai"),
            candidate("d", "Logistics Leaders Awards", "https://m.example/awards/ll"),
        ]
        names = [lead["name"] for lead in scanned_award_leads(candidates, TODAY)]
        self.assertEqual(names, ["Supply Chain Excellence Awards 2027", "Logistics Leaders Awards"])

    def test_title_year_outranks_page_text_and_navigation_is_dropped(self):
        candidates = [
            candidate("a", "CFO Awards 2025", "https://bw.example/event/cfo-awards-2025",
                      text="Upcoming: HR Awards 2026"),
            candidate("b", "Categories", "https://cmo.example/oman-leadership-awards.html"),
            candidate("c", "7 days popular", "https://news.example/category/wow-awards?filter_by=popular7"),
            candidate("d", "day one of awards", "https://news.example/2026/07/07/day-one-of-wow-awards"),
            candidate("e", "Nominate Now", "https://bw.example/bw-scm-org-awards-2026"),
            candidate("h", "Awards login", "https://ih.example/awards/app/login.php"),
            candidate("i", "Sponsors", "https://ceo.example/india-awards/sponsors"),
            candidate("f", "Speaker Nomination", "https://ih.example/forms/nomination?ref=website"),
            candidate("g", "Speaker Nomination", "https://ih.example/forms/nomination"),
        ]
        candidates.append(candidate("j", "Awards", "https://rls.example/awards-2027.php"))
        names = [lead["name"] for lead in scanned_award_leads(candidates, TODAY)]
        self.assertEqual(names, ["bw.example: bw scm org awards 2026", "Speaker Nomination", "rls.example: awards 2027"])

    def test_past_speaker_calls_are_dropped(self):
        candidates = [
            candidate("s1", "Call for speakers 2024", "https://c.example/cfp-2024", kind="SPEAKER"),
            candidate("s2", "Call for speakers", "https://c.example/cfp", kind="SPEAKER"),
        ]
        self.assertEqual([r["id"] for r in scanned_speaker_routes(candidates, TODAY)], ["opp-s2"])


if __name__ == "__main__":
    unittest.main()
