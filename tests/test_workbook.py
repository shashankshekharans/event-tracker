import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from tracker.store import EventStore
from tracker.workbook import _add_source_health, export_workbook, import_shortlist


class WorkbookTests(unittest.TestCase):
    def test_source_health_lists_registered_source_without_crawl_log(self):
        source = {"id": "ficci-events", "url": "https://www.ficci.in/event",
                  "publisher": "FICCI", "enabled": True, "permitted_use": "ALLOW",
                  "permission_reason": "Public event facts"}
        with patch("tracker.workbook._load_json") as load:
            load.side_effect = lambda path, default: [source] if path.name == "source_pages.json" else {}
            workbook = Workbook()
            _add_source_health(workbook, [])
        rows = list(workbook["Source Health"].values)
        self.assertEqual(rows[1][0], "ficci-events")
        self.assertEqual(rows[1][4], "NO CRAWL LOG")
        self.assertEqual(rows[1][6], "ENABLED")

    def test_source_health_uses_current_registry_reason(self):
        source = {"id": "whr-ai", "url": "https://whr.ai/",
                  "publisher": "WHR.AI", "enabled": False,
                  "permitted_use": "DISALLOW", "permission_reason": "Current API limits"}
        report = {"sources": [{"source_id": "whr-ai", "url": source["url"],
                               "outcome": "BLOCKED", "error": "Old pricing note",
                               "permission_reason": "Old pricing note"}]}
        with patch("tracker.workbook._load_json") as load:
            load.side_effect = lambda path, default: [source] if path.name == "source_pages.json" else report
            workbook = Workbook()
            _add_source_health(workbook, [])
        notes = list(workbook["Source Health"].values)[1][9]
        self.assertIn("Current API limits", notes)
        self.assertNotIn("Old pricing note", notes)

    def test_shortlist_mark_round_trip(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            root = Path(directory)
            store = EventStore(root / "events.sqlite")
            event_id = store.upsert_event(
                source_key="official:imtex-2027", name="IMTEX 2027",
                city="Bengaluru", start_date="2027-01-21",
                end_date="2027-01-27", source_url="https://www.imtex.in/home",
                details={"industry": "Manufacturing", "edition": "22nd"},
            )
            workbook_path = root / "events.xlsx"
            export_workbook(store, workbook_path)
            workbook = load_workbook(workbook_path)
            self.assertIn("Events", workbook.sheetnames)
            self.assertIn("Source Health", workbook.sheetnames)
            urls = {row[2] for row in workbook["Source Health"].iter_rows(min_row=2, values_only=True)}
            self.assertIn("https://www.imtex.in/home", urls)
            self.assertEqual(workbook["Events"].cell(2, 1).value, event_id)
            workbook["Events"].cell(2, 2).value = "Yes"
            workbook.save(workbook_path)
            import_shortlist(store, workbook_path)
            export_workbook(store, workbook_path)
            self.assertTrue(store.get_shortlist(event_id))
            self.assertEqual(load_workbook(workbook_path)["Events"].cell(2, 2).value, "Yes")


class MasterTableTests(unittest.TestCase):
    def _store(self, root):
        store = EventStore(root / "events.sqlite")
        store.upsert_event(source_key="confirmed", name="Logistics Summit 2027", city="New Delhi",
                           start_date="2027-02-10", end_date="2027-02-11", source_url="https://org.example/summit",
                           details={"region": "Delhi NCR", "audit_status": "Organizer date checked",
                                    "event_type": "CONFERENCE_SUMMIT", "suitability": "GREEN",
                                    "industry": "Logistics, warehousing and supply chain"})
        store.upsert_event(source_key="lead-x", name="Home Expo 2027", city="Mumbai",
                           start_date="2027-03-01", end_date="2027-03-03", source_url="https://venue.example/home",
                           details={"region": "Mumbai", "audit_status": "Auto lead", "event_type": "EXHIBITION",
                                    "suitability": "GREEN"})
        store.upsert_event(source_key="pending", name="Old Fair", city="Chennai", start_date="2027-05-01",
                           end_date=None, source_url="https://old.example/fair",
                           details={"region": "Chennai", "audit_status": "Evidence pending"})
        store.upsert_event(source_key="past", name="Past Fair", city="Kolkata", start_date="2026-01-05",
                           end_date="2026-01-07", source_url="https://past.example/fair",
                           details={"region": "Kolkata", "audit_status": "Organizer date checked"})
        return store

    def test_events_table_holds_every_record_with_status_and_verification(self):
        from datetime import date
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            root = Path(directory)
            store = self._store(root)
            path = root / "events.xlsx"
            export_workbook(store, path, today=date(2026, 12, 7))
            rows = {row[2]: row for row in load_workbook(path)["Events"].iter_rows(min_row=2, values_only=True)}
            self.assertEqual(rows["Logistics Summit 2027"][3:5], ("Upcoming", "Organizer confirmed"))
            self.assertEqual(rows["Logistics Summit 2027"][11], "High")
            self.assertEqual(rows["Home Expo 2027"][3:5], ("Upcoming", "Auto lead"))
            self.assertEqual(rows["Old Fair"][3], "Date TBA")
            self.assertIsNone(rows["Old Fair"][5])
            self.assertEqual(rows["Past Fair"][3], "Ended")
            names = [row[2] for row in load_workbook(path)["Events"].iter_rows(min_row=2, values_only=True)]
            self.assertLess(names.index("Logistics Summit 2027"), names.index("Old Fair"))

    def test_conference_becomes_speaker_route_and_award_marks_persist(self):
        from datetime import date
        from tracker.workbook import import_leadership_shortlist
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            root = Path(directory)
            store = self._store(root)
            path = root / "events.xlsx"
            awards = [{"id": "award-1", "type": "Industry award", "name": "Logistics Award", "location": "India",
                       "timing": "2027", "status": "Check", "fit": "Fit", "next_step": "Next", "source": "https://a.example"}]
            export_workbook(store, path, awards, today=date(2026, 12, 7))
            workbook = load_workbook(path)
            routes = list(workbook["Speaker Opportunities"].iter_rows(min_row=2, values_only=True))
            self.assertEqual([(row[3], row[5]) for row in routes], [("Conference programme", "Logistics Summit 2027")])
            workbook["Awards and CEO Opportunities"]["B2"] = "Yes"
            workbook.save(path)
            import_leadership_shortlist(store, path)
            export_workbook(store, path, awards, today=date(2026, 12, 7))
            self.assertEqual(load_workbook(path)["Awards and CEO Opportunities"]["B2"].value, "Yes")


if __name__ == "__main__":
    unittest.main()
