"""Reviewable staging records for event-like links found by public crawls."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from tracker.paths import year_pattern


PAGE_FIELDS = ("page_checked", "page_text")


def _pages_path(candidates_path: Path) -> Path:
    return candidates_path.with_name("candidate_pages.json")


def load_candidates(path: Path) -> list[dict]:
    """Staged candidates with the text read from their pages, which is kept in an ignored side file."""
    if not path.exists():
        return []
    candidates = json.loads(path.read_text(encoding="utf-8"))
    pages_path = _pages_path(path)
    pages = json.loads(pages_path.read_text(encoding="utf-8")) if pages_path.exists() else {}
    for candidate in candidates:
        candidate.update({k: v for k, v in pages.get(candidate.get("candidate_id"), {}).items() if v})
    return candidates


def save_candidates(candidates: list[dict], path: Path) -> None:
    """Write the reviewable list (tracked in Git) and the page text beside it (ignored)."""
    pages_path = _pages_path(path)
    pages = json.loads(pages_path.read_text(encoding="utf-8")) if pages_path.exists() else {}
    tracked = []
    for candidate in candidates:
        found = {field: candidate[field] for field in PAGE_FIELDS if candidate.get(field)}
        if found:
            pages.setdefault(candidate["candidate_id"], {}).update(found)
        tracked.append({k: v for k, v in candidate.items() if k not in PAGE_FIELDS})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tracked, indent=2, ensure_ascii=False), encoding="utf-8")
    pages_path.write_text(json.dumps(pages, indent=1, ensure_ascii=False), encoding="utf-8")


def stage_candidates(scan_result: dict, output_path: Path) -> list[dict]:
    existing = load_candidates(output_path)
    by_id = {item.get("candidate_id") or hashlib.sha256(item.get("url", "").encode()).hexdigest()[:16]: item for item in existing if item.get("url")}
    fetched_at = scan_result.get("generated_at", datetime.now(timezone.utc).isoformat())
    for item in scan_result.get("candidates", []):
        url = item["url"]
        identity = url + ("#" + item.get("label", "") if item.get("source_type") else "")
        candidate_id = hashlib.sha256(identity.encode()).hexdigest()[:16]
        previous = by_id.get(candidate_id, {})
        source_ids = sorted(set(previous.get("discovery_source_ids", [])) | set(item.get("discovered_from", [])))
        by_id[candidate_id] = {
            "candidate_id": candidate_id,
            "title": item.get("label", "").strip() or url.rsplit("/", 1)[-1],
            "url": url,
            "candidate_type": item.get("source_type", "event_page_link"),
            "discovery_source_ids": source_ids,
            "observed_date_city_text": item.get("observed_date_city_text", previous.get("observed_date_city_text", "")),
            "retrieved_at": fetched_at,
            "verification_status": previous.get("verification_status", "UNVERIFIED"),
            "opportunity_kind": item.get("opportunity_kind", previous.get("opportunity_kind")),
            "page_checked": previous.get("page_checked"),
            "page_text": previous.get("page_text"),
            "possible_year": (re.search(year_pattern(), url + " " + item.get("label", "")) or [""])[0],
        }
    output = sorted(by_id.values(), key=lambda item: (item.get("possible_year", ""), item.get("title", "").casefold(), item["url"]))
    save_candidates(output, output_path)
    return output
