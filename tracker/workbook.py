"""Build the Excel tracker and import its editable shortlist marks."""

import json
import os
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from openpyxl import Workbook, load_workbook

from tracker.event_status import is_scheduled
from tracker.leads import INDUSTRY_PATTERNS
from tracker.opportunities import (
    award_event_leads, conference_routes, curated_leadership, scanned_award_leads, scanned_speaker_routes,
)
from tracker.paths import CONFIG, DATA
from tracker.workbook_views import (
    DASHBOARD_SHEET, EVENTS_SHEET, LEADERSHIP_SHEET, PENDING_SHEET, SPEAKER_SHEET,
    add_dashboard, add_navigation, excel_date, format_table,
)

COLUMNS = [
    "Event ID", "Shortlist", "Event", "Status", "Verification", "Start date", "End date", "Days to go",
    "Month", "City", "Region", "Priority", "Suitability", "Sector", "Industry", "Event type", "Venue", "Organizer",
    "Edition", "Suitability reason", "Business model", "Exhibitors", "Footfall", "Footfall period",
    "Booking deadline", "Participation options", "Speaker status", "Source URL", "Corroborating source URL",
    "Date certainty", "Planning window", "Prior edition dates", "Prior edition source",
    "Previously supplied date", "Last checked", "Missing information", "Audit note", "Possible duplicate key",
    "Lead sources",
]
WIDTHS = [22, 11, 42, 12, 21, 13, 13, 10, 10, 16, 15, 10, 12, 24, 28, 20, 30, 28, 11, 45, 18, 18, 14, 14,
          16, 26, 15, 32, 32, 26, 22, 22, 30, 15, 13, 42, 45, 26, 22]
DASHBOARD_REGIONS = ["Delhi NCR", "Mumbai", "Bengaluru", "Kolkata", "Other India"]
REGION_ALIASES = {"Mumbai Metro": "Mumbai", "Mumbai Metropolitan Region": "Mumbai", "": "Unassigned"}
VERIFICATION = {
    "Organizer date checked": "Organizer confirmed",
    "Previously recorded": "Previously recorded",
    "Auto lead": "Auto lead",
}
FIRST_STAGE = {"Mumbai", "Bengaluru", "Kolkata"}
PRIORITY_INDUSTRY = ("E-commerce", "Logistics", "retail", "Retail", "warehous")


def _load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _region(details):
    region = details.get("region") or ""
    return REGION_ALIASES.get(region, region)


def _verification(details, scheduled):
    status = details.get("audit_status") or "Previously recorded"
    if status in VERIFICATION:
        return VERIFICATION[status]
    if scheduled:
        return "Previously recorded"
    if status.lower().startswith("out of scope"):
        return "Out of scope"
    if status.startswith("Announced") or status == "Date pending":
        return "Announced, date pending"
    return status


def event_type_label(raw):
    """Group the many recorded event-type spellings into five slicer-friendly labels."""
    text = (raw or "").upper()
    exhibition = any(term in text for term in ("EXHIBITION", "FAIR", "TRADE", "BUYER", "SHOW", "EXPO"))
    conference = any(term in text for term in ("CONFERENCE", "SUMMIT", "CONCLAVE", "FORUM"))
    if "AWARD" in text:
        return "Awards / networking"
    if exhibition and conference or text == "MIXED":
        return "Exhibition + conference"
    if exhibition:
        return "Exhibition"
    if conference:
        return "Conference / summit"
    return "Other / unknown"


def sector(event):
    """One standard sector per event, for pivots and slicers; Industry keeps the recorded wording."""
    details = event["details"]
    for text in (details.get("industry"), event["name"]):
        for label, pattern in INDUSTRY_PATTERNS:
            if text and pattern.search(text):
                return label
    return "Multi-industry / other"


def _priority(event, region, status, verification):
    details = event["details"]
    suitability = details.get("suitability") or "UNKNOWN"
    if suitability == "RED":
        return "Low"
    score = 3 if region == "Delhi NCR" else 2 if region in FIRST_STAGE else 1
    score += {"GREEN": 2, "AMBER": 1}.get(suitability, 1)
    score += 1 if verification in {"Organizer confirmed", "Previously recorded"} else 0
    score += 1 if any(term in " ".join(filter(None, [details.get("industry"), details.get("business_model")])) for term in PRIORITY_INDUSTRY) else 0
    return "High" if score >= 6 else "Medium" if score >= 4 else "Low"


def event_rows(events, speaker_status, today):
    """One row per event edition with the status, verification and priority used by every view."""
    rows = []
    for event in events:
        details = event["details"]
        scheduled = is_scheduled(event)
        lead = details.get("audit_status") == "Auto lead"
        dated = scheduled or lead
        start = event["start_date"] if dated else None
        end = (event["end_date"] or event["start_date"]) if dated else None
        status = "Date TBA" if not start else "Ended" if end < today.isoformat() else "Upcoming"
        region = _region(details)
        verification = _verification(details, scheduled)
        rows.append({
            "event": event, "status": status, "verification": verification, "region": region,
            "start": start, "end": event["end_date"] if dated else None,
            "month": start[:7] if start else None,
            "priority": _priority(event, region, status, verification),
            "speaker": speaker_status.get(event["event_id"], "UNKNOWN"),
        })
    order = {"Upcoming": 0, "Date TBA": 1, "Ended": 2}
    rows.sort(key=lambda row: (order[row["status"]], row["start"] or "9999",
                               row["region"] != "Delhi NCR", row["event"]["name"]))
    return rows


def _add_events(workbook, rows):
    sheet = workbook.active
    sheet.title = EVENTS_SHEET
    sheet.append(COLUMNS)
    for index, row in enumerate(rows, 2):
        event, details = row["event"], row["event"]["details"]
        unscheduled_date = None if row["start"] else excel_date(event["start_date"])
        sheet.append([
            event["event_id"], "Yes" if event["shortlisted"] else "No", event["name"], row["status"],
            row["verification"], excel_date(row["start"]), excel_date(row["end"]),
            f'=IF(F{index}="","",MAX(0,F{index}-TODAY()))' if row["status"] == "Upcoming" else None,
            row["month"], event["city"], row["region"], row["priority"], details.get("suitability") or "UNKNOWN",
            sector(event), details.get("industry"), event_type_label(details.get("event_type")), details.get("venue"), details.get("organizer"),
            details.get("edition"), details.get("suitability_reason"), details.get("business_model"),
            details.get("exhibitors"), details.get("footfall"), details.get("footfall_period"),
            details.get("booking_deadline"), details.get("participation"), row["speaker"], event["source_url"],
            details.get("source_crosscheck_url"), details.get("date_certainty") or ("SOURCE DATE ON FILE" if row["start"] else None),
            details.get("planning_window"), details.get("prior_dates"), details.get("prior_url"),
            unscheduled_date, excel_date(details.get("last_checked")), details.get("missing_information"),
            details.get("audit_note"), details.get("possible_duplicate"), details.get("lead_sources"),
        ])
    format_table(sheet, "EventSchedule", WIDTHS, freeze="D2", hidden=(1,), links=(28, 29, 33), shortlist=True,
                 badges=(4, 12, 13), formula_columns=(8,))
    for cell in sheet["H"][1:]:
        cell.number_format = "0"


def speaker_rows(store, events, candidates, marks, today):
    published = store.list_speaker_opportunities()
    rows = []
    for item in published:
        rows.append({
            "id": item["opportunity_id"], "shortlisted": bool(item["shortlisted"]),
            "opportunity": item["session_type"] or f"Speaker route: {item['event_name']}", "route": "Published call",
            "status": item["status"], "event": item["event_name"], "city": item["event_city"],
            "region": _region(next((e["details"] for e in events if e["event_id"] == item["event_id"]), {})),
            "event_start": item["event_start_date"], "deadline": item["deadline"], "topic": item["topic"],
            "eligibility": item["eligibility"], "application_url": item["application_url"],
            "evidence_url": item["evidence_url"], "next_step": "Confirm the current edition's call, then submit.",
            "last_checked": item["last_checked"], "missing_information": item["missing_information"],
            "source": item["source_key"],
        })
    published_events = {item["event_id"] for item in published}
    for route in scanned_speaker_routes(candidates, today) + conference_routes(events, published_events, today):
        route["shortlisted"] = marks.get(route["id"], False)
        rows.append(route)
    order = {"OPEN": 0, "UPCOMING": 1, "LEAD": 2, "UNKNOWN": 3, "CLOSED": 4, "NOT_APPLICABLE": 5}
    rows.sort(key=lambda row: (order.get(row["status"], 6), row["event_start"] or "9999", row["opportunity"]))
    return rows


def _add_speakers(workbook, rows):
    sheet = workbook.create_sheet(SPEAKER_SHEET)
    sheet.append(["Opportunity ID", "Shortlist", "Opportunity", "Route", "Status", "Event", "City", "Region",
                  "Event start", "Deadline", "Topic or session", "Eligibility", "Application URL", "Evidence URL",
                  "Next step", "Last checked", "Missing information", "Source"])
    for row in rows:
        sheet.append([
            row["id"], "Yes" if row["shortlisted"] else "No", row["opportunity"], row["route"], row["status"],
            row["event"], row["city"], row["region"], excel_date(row["event_start"]), excel_date(row["deadline"]),
            row["topic"], row["eligibility"], row["application_url"], row["evidence_url"], row["next_step"],
            excel_date(row["last_checked"]), row["missing_information"], row["source"],
        ])
    format_table(sheet, "SpeakerLeads", [22, 11, 46, 20, 12, 36, 15, 14, 13, 13, 40, 28, 32, 32, 44, 13, 40, 22],
                 freeze="D2", hidden=(1,), links=(13, 14), shortlist=True, color="7B5EA7", badges=(5,))


def leadership_rows(records, events, candidates, marks, today):
    rows = curated_leadership(records) + scanned_award_leads(candidates, today) + award_event_leads(events, today)
    seen, unique = set(), []
    for row in rows:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        row["shortlisted"] = marks.get(row["id"], False)
        unique.append(row)
    order = {"Curated research": 0, "Event list": 1, "Scanned link": 2}
    unique.sort(key=lambda row: (order.get(row["route"], 3), row["category"], row["name"]))
    return unique


def _add_leadership(workbook, rows):
    sheet = workbook.create_sheet(LEADERSHIP_SHEET)
    sheet.append(["Opportunity ID", "Shortlist", "Opportunity", "Category", "Type", "Location", "Timing",
                  "Deadline", "Status", "AAJ angle", "Next action", "Organizer / source", "Route", "Last checked"])
    for row in rows:
        sheet.append([row["id"], "Yes" if row["shortlisted"] else "No", row["name"], row["category"], row["type"],
                      row["location"], row["timing"], excel_date(row.get("deadline")), row["status"], row["fit"],
                      row["next_step"], row["source"], row["route"], excel_date(row.get("last_checked"))])
    format_table(sheet, "LeadershipOpportunities", [22, 11, 46, 15, 24, 18, 24, 13, 22, 48, 48, 34, 17, 13],
                 freeze="D2", hidden=(1,), links=(12,), shortlist=True, color="655195")


def _add_source_health(workbook, events, candidates=()):
    sheet = workbook.create_sheet("Source Health")
    sheet.append(["Source ID", "Publisher", "Source URL", "Domain", "Outcome", "Pages fetched",
                  "Registry state", "Leads staged", "Last checked", "Notes"])
    report = _load_json(DATA / "discovered_links.json", {})
    registry = {item["id"]: item for item in _load_json(CONFIG / "source_pages.json", [])
                if isinstance(item, dict) and item.get("id")}
    produced = Counter(source for candidate in candidates for source in candidate.get("discovery_source_ids", []))
    scanned = {row["source_id"]: row for row in report.get("sources", []) if row.get("source_id")}

    def state(source):
        return ("ENABLED" if source.get("enabled") else source.get("permitted_use")) or "UNREGISTERED"

    for key, result in sorted(scanned.items()):
        source = registry.get(key, {})
        reason = source.get("permission_reason") or result.get("permission_reason")
        error = result.get("error") if source.get("enabled") or not source else None
        notes = " | ".join(dict.fromkeys(filter(None, [error, reason])))
        url = result.get("url") or source.get("url")
        sheet.append([key, result.get("publisher") or source.get("publisher"), url,
                      (urlsplit(url).hostname or "").removeprefix("www.") if url else "",
                      result.get("outcome", "UNKNOWN"), result.get("pages_fetched", 0), state(source),
                      produced.get(key, 0), result.get("checked_at"), notes])
    for key, source in sorted(registry.items()):
        if key in scanned:
            continue
        url = source.get("url", "")
        sheet.append([key, source.get("publisher"), url, (urlsplit(url).hostname or "").removeprefix("www."),
                      "NO CRAWL LOG", 0, state(source), produced.get(key, 0), None, source.get("permission_reason", "")])
    evidence_urls = {url for event in events for url in (
        event["source_url"], event["details"].get("source_crosscheck_url"), event["details"].get("prior_url")
    ) if url}
    scanned_urls = {item.get("url") for item in scanned.values()}
    for url in sorted(evidence_urls - scanned_urls):
        domain = (urlsplit(url).hostname or "").removeprefix("www.")
        domain_sources = [item for item in registry.values()
                          if (urlsplit(item.get("url", "")).hostname or "").removeprefix("www.") == domain]
        sheet.append(["event-evidence", "Event evidence", url, domain, "EVIDENCE LINK (NOT SCANNED)", 0,
                      state(domain_sources[0]) if domain_sources else "UNREGISTERED", 0, None,
                      "Evidence reference only; check the event record for its evidence status."])
    format_table(sheet, "SourceChecks", [25, 32, 42, 26, 27, 12, 18, 12, 30, 70], links=(3,), color="597183")


def _add_dictionary(workbook):
    sheet = workbook.create_sheet("Data Dictionary")
    sheet.append(["Field or label", "Meaning"])
    for name, meaning in [
        ("Shortlist", "Yes or No. Marks are stored in the local database and survive every refresh, date change and verification change."),
        ("Status", "Upcoming (ends today or later), Ended (already finished, kept for history) or Date TBA (no confirmed date yet)."),
        ("Verification: Organizer confirmed", "A current organizer page shows this edition's dates."),
        ("Verification: Previously recorded", "A dated entry carried forward from the original tracker with its source link on file."),
        ("Verification: Auto lead", "Dates and place were read automatically from a registered listing, venue page or government calendar. Confirm with the organizer before booking."),
        ("Verification: Evidence pending", "The edition, date or venue lacks adequate supporting evidence. Any earlier date is shown under Previously supplied date."),
        ("Priority", "High, Medium or Low from transparent rules: Delhi NCR first, then Mumbai, Bengaluru and Kolkata; suitability; verification; e-commerce or logistics relevance. RED is always Low."),
        ("Suitability", "GREEN: relevant eligible product lines. AMBER: mixed or needs a product check. RED: restricted focus. UNKNOWN: not enough information. Auto leads carry a keyword-based hint."),
        ("Days to go", "Days until the start date, recalculated by Excel each day."),
        ("Planning window", "A month or period from a sourced prior edition or organizer announcement. Recheck before booking."),
        ("Possible duplicate key", "Another record that may be the same event. Co-located shows may still be distinct."),
        ("Speaker route: Published call", "An organizer's speaker call or nomination form recorded for a specific edition."),
        ("Speaker route: Scanned link", "A call-for-speakers page found on a registered source. Confirm the edition and deadline."),
        ("Speaker route: Conference programme", "An upcoming conference or summit without a published call. Ask the organizer about speaker, panel or sponsored slots."),
        ("Speaker status", "OPEN or UPCOMING calls need an edition-specific organizer call; LEAD is unconfirmed; UNKNOWN means ask the organizer."),
        ("Award routes", "Curated research (checked programmes), Event list (award events in the event table) and Scanned link (award or nomination pages found by the scanner)."),
        ("Source Health", "Crawl outcome per registered source, how many leads it has produced, and access decisions from terms and robots.txt reviews."),
    ]:
        sheet.append([name, meaning])
    format_table(sheet, "TrackerDefinitions", [36, 110], color="597183")


def _months(today, count=13):
    year, month = today.year, today.month
    labels = []
    for _ in range(count):
        labels.append(f"{year}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return labels


def export_workbook(store, output_path, leadership_records=(), *, candidates=(), active_keys=None, today=None):
    today = today or date.today()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    events = store.list_events()
    if active_keys is not None:
        events = [event for event in events if event["source_key"] in active_keys or event["shortlisted"]]
    marks = store.opportunity_marks()
    speakers = speaker_rows(store, events, list(candidates), marks, today)
    published_status = store.speaker_status_by_event()
    rows = event_rows(events, published_status, today)
    leadership = leadership_rows(list(leadership_records), events, list(candidates), marks, today)
    workbook = Workbook()
    _add_events(workbook, rows)
    _add_speakers(workbook, speakers)
    _add_leadership(workbook, leadership)
    _add_source_health(workbook, events, list(candidates))
    _add_dictionary(workbook)
    add_dashboard(workbook, _months(today), DASHBOARD_REGIONS, today)
    upcoming = sum(row["status"] == "Upcoming" for row in rows)
    add_navigation(workbook, {DASHBOARD_SHEET: upcoming, EVENTS_SHEET: len(rows), SPEAKER_SHEET: len(speakers),
                              LEADERSHIP_SHEET: len(leadership)}, today)
    temporary_path = output_path.with_suffix(".new.xlsx")
    try:
        workbook.save(temporary_path)
        os.replace(temporary_path, output_path)
    finally:
        workbook.close()
        temporary_path.unlink(missing_ok=True)
    return {"events": len(rows), "upcoming": upcoming, "speaker_routes": len(speakers), "leadership": len(leadership)}


def _read_marks(workbook_path, sheet_names):
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        marks = {}
        for name in sheet_names:
            if name not in workbook.sheetnames:
                continue
            for key, mark in workbook[name].iter_rows(min_row=2, max_col=2, values_only=True):
                if key is None or mark in (None, ""):
                    continue
                if mark not in ("Yes", "No"):
                    raise ValueError(f"Invalid shortlist value in {name} for {key}: {mark}")
                if key in marks and marks[key] != mark:
                    raise ValueError(f"Conflicting shortlist values for {key}")
                marks[key] = mark
        return marks
    finally:
        workbook.close()


def import_shortlist(store, workbook_path):
    known = {event["event_id"] for event in store.list_events()}
    marks = _read_marks(workbook_path, (EVENTS_SHEET, PENDING_SHEET))
    unknown = marks.keys() - known
    if unknown:
        raise ValueError(f"Unknown event ID in workbook: {sorted(unknown)[0]}")
    for key, mark in marks.items():
        store.set_shortlist(key, mark == "Yes")


def import_speaker_shortlist(store, workbook_path):
    known = {item["opportunity_id"] for item in store.list_speaker_opportunities()}
    for key, mark in _read_marks(workbook_path, (SPEAKER_SHEET,)).items():
        if key in known:
            store.set_speaker_shortlist(key, mark == "Yes")
        else:
            store.set_opportunity_mark(key, mark == "Yes")


def import_leadership_shortlist(store, workbook_path):
    for key, mark in _read_marks(workbook_path, (LEADERSHIP_SHEET,)).items():
        store.set_opportunity_mark(key, mark == "Yes")
