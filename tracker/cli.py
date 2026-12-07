"""Commands for the local Event Tracker.

Weekly use:   python -m tracker.cli update      (scan, extract leads, refresh)
Single steps: scan | extract-leads | refresh | status | review-sources
"""

import argparse
import json
import os
import shutil
from datetime import date
from pathlib import Path

from tracker.candidates import load_candidates, save_candidates, stage_candidates
from tracker.collect import SourceSpec, _fetch_bytes, fetch_html, robots_allows, scan_sources, write_scan_result
from tracker.event_status import is_scheduled
from tracker.paths import CONFIG, DATA, WORKBOOK
from tracker.speakers import refresh_speaker_opportunities, validate_speaker_input
from tracker.store import EventStore
from tracker.workbook import (
    export_workbook, import_leadership_shortlist, import_shortlist, import_speaker_shortlist,
)

LEADS_PATH = DATA / "event_leads.json"
CANDIDATES_PATH = DATA / "discovered_candidates.json"


class WorkbookOpenError(RuntimeError):
    """The workbook is open in Excel, so it cannot be replaced."""


def ensure_closed(workbook_path: Path) -> None:
    lock = workbook_path.with_name("~$" + workbook_path.name)
    if lock.exists():
        raise WorkbookOpenError(f"{workbook_path.name} is open in Excel. Save and close it, then run the command again.")
    if workbook_path.exists():
        try:
            with open(workbook_path, "r+b"):
                pass
        except PermissionError as error:
            raise WorkbookOpenError(f"{workbook_path.name} is locked by another program. Close it and retry.") from error


def _validate(records: list) -> None:
    if not isinstance(records, list):
        raise ValueError("Event input must be a JSON list")
    keys = set()
    for record in records:
        for field in ("key", "name", "city", "url"):
            if not isinstance(record.get(field), str) or not record[field].strip():
                raise ValueError(f"Missing event field: {field}")
        if record["key"] in keys:
            raise ValueError(f"Duplicate event key: {record['key']}")
        keys.add(record["key"])
        start = date.fromisoformat(record["start"]) if record.get("start") else None
        end = date.fromisoformat(record["end"]) if record.get("end") else None
        if start and end and end < start:
            raise ValueError(f"End date precedes start date: {record['key']}")


def refresh_from_file(database_path: Path, input_path: Path, workbook_path: Path,
                      speaker_input_path: Path | None = None, *, excel_features: bool = False) -> int:
    records = json.loads(input_path.read_text(encoding="utf-8"))
    _validate(records)
    use_project_data = input_path.resolve() == (DATA / "verified_events.json").resolve()
    leads, candidates, leadership = [], [], []
    if use_project_data:
        verified_keys = {record["key"] for record in records}
        leads = [lead for lead in json.loads(LEADS_PATH.read_text(encoding="utf-8"))
                 if lead["key"] not in verified_keys] if LEADS_PATH.exists() else []
        _validate(leads)
        candidates = load_candidates(CANDIDATES_PATH)
        leadership_path = DATA / "leadership_opportunities.json"
        leadership = json.loads(leadership_path.read_text(encoding="utf-8")) if leadership_path.exists() else []
        if speaker_input_path is None and (DATA / "speaker_opportunities.json").exists():
            speaker_input_path = DATA / "speaker_opportunities.json"
    if speaker_input_path is not None:
        validate_speaker_input(records, speaker_input_path)
    ensure_closed(workbook_path)
    store = EventStore(database_path)
    if workbook_path.exists():
        import_shortlist(store, workbook_path)
        import_speaker_shortlist(store, workbook_path)
        import_leadership_shortlist(store, workbook_path)
        backup_path = database_path.parent / f"{workbook_path.stem}.previous.xlsx"
        shutil.copy2(workbook_path, backup_path)
    for record in records + leads:
        store.upsert_event(
            source_key=record["key"], name=record["name"], city=record["city"],
            start_date=record.get("start"), end_date=record.get("end"),
            source_url=record["url"], details=record.get("details", {}),
        )
    if speaker_input_path is not None:
        refresh_speaker_opportunities(store, speaker_input_path)
    active = {record["key"] for record in records + leads}
    export_workbook(store, workbook_path, leadership, candidates=candidates,
                    active_keys=active if use_project_data else None)
    if excel_features:
        from tracker.excel_features import add_excel_features
        message = add_excel_features(workbook_path)
        if message:
            print(message)
    return len(records) + len(leads)


def run_scan(sources: list[SourceSpec | dict | str], output_path: Path, fetch_html=fetch_html) -> dict:
    result = scan_sources(sources, fetch_html=fetch_html)
    write_scan_result(result, output_path)
    stage_candidates(result, output_path.with_name("discovered_candidates.json"))
    return result


def extract_leads(page_limit: int = 150) -> dict:
    """Read dates from undated candidate pages and calendar PDFs, then write event leads."""
    from tracker.leads import build_event_leads, enrich_candidates, find_city, pdf_calendar_records
    registry = json.loads((CONFIG / "source_pages.json").read_text(encoding="utf-8"))
    enabled = {source["id"]: source for source in registry
               if source.get("enabled") and source.get("permitted_use") == "ALLOW"}
    candidates = load_candidates(CANDIDATES_PATH)
    fetched = enrich_candidates(candidates, set(enabled), fetch_html, robots_allows, limit=page_limit)
    save_candidates(candidates, CANDIDATES_PATH)
    pdf_records, pdf_errors = [], []
    for source in enabled.values():
        if source.get("content_type") != "pdf":
            continue
        try:
            content, _ = _fetch_bytes(source["url"], timeout=(5, 40))
            for record in pdf_calendar_records(content):
                record.update(source_url=source["url"], source_id=source["id"])
                pdf_records.append(record)
        except Exception as error:
            pdf_errors.append(f"{source['id']}: {error}")
    source_cities = {}
    for source_id, source in enabled.items():
        place = find_city(source.get("scope", "")) if source.get("source_layer") == "venue" else None
        if place:
            source_cities[source_id] = place
    existing = json.loads((DATA / "verified_events.json").read_text(encoding="utf-8"))
    leads = build_event_leads(candidates, pdf_records, existing, source_cities=source_cities)
    LEADS_PATH.write_text(json.dumps(leads, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"pages_fetched": fetched, "pdf_rows": len(pdf_records), "leads": len(leads), "pdf_errors": pdf_errors}


def main() -> None:
    parser = argparse.ArgumentParser(description="Event Tracker")
    parser.add_argument("command", choices=["update", "refresh", "status", "scan", "extract-leads", "review-sources"])
    parser.add_argument("--input", type=Path, default=DATA / "verified_events.json")
    parser.add_argument("--database", type=Path, default=DATA / "events.sqlite")
    parser.add_argument("--output", type=Path, default=WORKBOOK)
    parser.add_argument("--speaker-input", type=Path, default=None,
                        help="Optional speaker-opportunity JSON; default is paired only with data/verified_events.json")
    parser.add_argument("--page-limit", type=int, default=150, help="Most candidate pages to read per extract-leads run")
    parser.add_argument("--no-excel", action="store_true",
                        help="Skip the pivot tables and slicers that need Microsoft Excel installed")
    args = parser.parse_args()
    excel = not args.no_excel and os.name == "nt"
    try:
        if args.command in ("scan", "update"):
            source_pages = json.loads((CONFIG / "source_pages.json").read_text(encoding="utf-8"))
            result = run_scan(source_pages, DATA / "discovered_links.json")
            counts = result["counts"]
            staged = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))
            blocked_sources = sum(source["outcome"] == "BLOCKED" for source in result["sources"])
            print(f"Scanned {counts['sources']} registered sources, fetched {counts['pages_fetched']} pages; "
                  f"found {counts['unique_candidates']} unique links; staged {len(staged)} cumulative candidates; "
                  f"{blocked_sources} sources blocked or refused")
        if args.command in ("extract-leads", "update"):
            summary = extract_leads(args.page_limit)
            print(f"Read {summary['pages_fetched']} candidate pages and {summary['pdf_rows']} calendar rows; "
                  f"{summary['leads']} dated event leads written")
            for error in summary["pdf_errors"]:
                print(f"  calendar not read: {error}")
        if args.command in ("refresh", "update"):
            count = refresh_from_file(args.database, args.input, args.output, args.speaker_input, excel_features=excel)
            print(f"Refreshed the tracker from {count} event records in {args.output}")
        elif args.command == "review-sources":
            from tracker.source_review import review_registry
            reviewed = review_registry(CONFIG / "source_pages.json")
            decisions = {}
            for source in reviewed:
                decisions[source["permitted_use"]] = decisions.get(source["permitted_use"], 0) + 1
            print(f"Reviewed {len(reviewed)} sources: " + ", ".join(f"{count} {state}" for state, count in sorted(decisions.items())))
        elif args.command == "status":
            store = EventStore(args.database)
            events = store.list_events()
            speakers = store.list_speaker_opportunities()
            scheduled = sum(is_scheduled(event) for event in events)
            leads = sum(event["details"].get("audit_status") == "Auto lead" for event in events)
            print(f"{len(events)} event records: {scheduled} on the schedule, {leads} auto leads, "
                  f"{len(events) - scheduled - leads} pending; {len(speakers)} published speaker calls")
    except WorkbookOpenError as error:
        raise SystemExit(str(error))


if __name__ == "__main__":
    main()
