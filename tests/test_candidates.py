import json
import tempfile
import unittest
from pathlib import Path

from tracker.candidates import load_candidates, save_candidates, stage_candidates


class CandidatePageTextTests(unittest.TestCase):
    def test_page_text_is_kept_beside_the_tracked_list(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = Path(folder) / "discovered_candidates.json"
            candidates = [{"candidate_id": "a", "url": "https://x.example/a", "title": "Expo",
                           "page_checked": "2026-12-07", "page_text": "Expo 12-14 March 2027, Mumbai"}]
            save_candidates(candidates, path)
            tracked = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("page_text", tracked[0])
            self.assertNotIn("page_checked", tracked[0])
            loaded = load_candidates(path)
            self.assertEqual(loaded[0]["page_text"], "Expo 12-14 March 2027, Mumbai")
            self.assertEqual(loaded[0]["page_checked"], "2026-12-07")

    def test_staging_does_not_write_page_text_into_the_tracked_list(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = Path(folder) / "discovered_candidates.json"
            path.write_text(json.dumps([{"candidate_id": "old", "url": "https://x.example/o", "title": "Old",
                                         "page_text": "Fair 1 Feb 2027 Delhi", "page_checked": "2026-12-01"}]),
                            encoding="utf-8")
            stage_candidates({"candidates": [{"url": "https://x.example/n", "label": "New Expo"}]}, path)
            self.assertNotIn("page_text", path.read_text(encoding="utf-8"))
            by_url = {c["url"]: c for c in load_candidates(path)}
            self.assertEqual(by_url["https://x.example/o"]["page_text"], "Fair 1 Feb 2027 Delhi")


if __name__ == "__main__":
    unittest.main()
