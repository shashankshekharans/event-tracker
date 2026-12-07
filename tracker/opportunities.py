"""Speaker routes and award/CEO leads assembled from every evidence stream.

Three kinds of speaker route reach the workbook:
- Published call: an organizer's speaker call recorded in data/speaker_opportunities.json.
- Scanned link: a call-for-speakers page the scanner found on a registered source.
- Conference programme: an upcoming conference or summit whose programme may take
  speakers or panellists; the team asks the organizer.
Awards and CEO opportunities combine the curated list, scanned award or nomination
pages, and award events from the event list.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlsplit

from tracker.leads import FOREIGN, GENERIC_LABEL, find_city, parse_dates

CONFERENCE_TYPES = re.compile(r"CONFERENCE|SUMMIT|MIXED|CONCLAVE|FORUM", re.I)
AWARD_TYPES = re.compile(r"AWARD", re.I)
AWARD_TITLE = re.compile(r"\bawards?\b|nominat|call for applications|honours", re.I)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _label(candidate: dict) -> str:
    title = (candidate.get("title") or "").strip()
    title = re.sub(r"\s*[↗→»]+\s*$", "", title)
    vague = len(title.split()) <= 3 and not re.search(r"\d", title) and (
        not SPECIFIC_LABEL.search(title) or re.fullmatch(r"(?i)(?:nominate|apply|register)( now)?|nomination form", title))
    if not title or GENERIC_LABEL.match(title) or len(title) < 6 or vague or BARE_LABEL.match(title):
        slug = urlsplit(candidate["url"]).path.rstrip("/").rsplit("/", 1)[-1]
        slug = re.sub(r"\.(?:php|html?|aspx?)$", "", slug)
        title = f"{_host(candidate['url'])}: {re.sub(r'[-_]+', ' ', slug).strip() or title or 'awards'}"
    return title[:140]


YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


def _upcoming(text: str, today: date) -> tuple[bool, tuple[str, str] | None]:
    dates = parse_dates(text or "")
    return (not dates or dates[1] >= today.isoformat()), dates


NEWS_PATH = re.compile(r"/20\d{2}/\d{1,2}/\d{1,2}/")
UTILITY_PATH = re.compile(
    r"(?:^|/|-)(?:login|signin|sign-in|register-login|terms|privacy|sponsors?|become-a-sponsor|categories|"
    r"contact(?:-us)?|faqs?|what-we-do[\w-]*)(?:[./-]|$)", re.I)
BARE_LABEL = re.compile(r"(?i)^(?:(?:events?|awards?|accolades|achievements|international|regional|innovation|"
                        r"what we do|more|and|&|amp;)\s*)+$")
SPECIFIC_LABEL = re.compile(r"award|nominat|speaker|honour|excellence|leader|ceo|summit|conclave|competition", re.I)


def _current_and_in_india(candidate: dict, context: str, today: date) -> bool:
    """False for a page about a past edition only, or one located abroad with no Indian city.

    Years in the link's own title or URL decide the edition; page text is used only when they name none.
    """
    own = " ".join([candidate.get("title") or "", candidate["url"]])
    years = {int(year) for year in YEAR.findall(own)} or {int(year) for year in YEAR.findall(context)}
    if years and max(years) < today.year:
        return False
    readable = re.sub(r"[-_/.]+", " ", " ".join([own, context]))
    return not (FOREIGN.search(readable) and not find_city(readable))


def _route_link(candidate: dict, seen: set[str]) -> bool:
    """Skip navigation (query-filtered listings), news articles and repeats of the same page."""
    parts = urlsplit(candidate["url"])
    if re.search(r"(?:^|&)(?:filter|sort|page|tag|category)\w*=", parts.query) or NEWS_PATH.search(parts.path):
        return False
    if UTILITY_PATH.search(parts.path):
        return False
    key = f"{(parts.hostname or '').removeprefix('www.')}{parts.path.rstrip('/')}".lower()
    if key in seen:
        return False
    seen.add(key)
    return True


def scanned_speaker_routes(candidates: list[dict], today: date) -> list[dict]:
    routes, seen = [], set()
    for candidate in candidates:
        if candidate.get("opportunity_kind") != "SPEAKER" or candidate.get("verification_status") == "REJECTED":
            continue
        if not _route_link(candidate, seen):
            continue
        context = " ".join(filter(None, [candidate.get("observed_date_city_text"), candidate.get("page_text")]))
        upcoming, dates = _upcoming(context, today)
        if not upcoming or not _current_and_in_india(candidate, context, today):
            continue
        place = find_city(context)
        routes.append({
            "id": "opp-" + candidate["candidate_id"], "route": "Scanned link", "status": "LEAD",
            "opportunity": _label(candidate), "event": "", "city": place[0] if place else "",
            "region": place[1] if place else "", "event_start": dates[0] if dates else None,
            "deadline": None, "topic": "", "eligibility": "", "application_url": candidate["url"],
            "evidence_url": candidate["url"], "next_step": "Open the call; confirm edition, deadline, topics and fees.",
            "last_checked": (candidate.get("retrieved_at") or "")[:10] or None,
            "missing_information": "Edition, deadline and eligibility not yet confirmed",
            "source": ", ".join(candidate.get("discovery_source_ids", [])),
        })
    return routes


def conference_routes(events: list[dict], published_event_ids: set[str], today: date) -> list[dict]:
    """Upcoming conferences and summits: each is a route to pitch a speaker or panellist."""
    routes = []
    for event in events:
        details = event["details"]
        event_type = details.get("event_type") or ""
        if not CONFERENCE_TYPES.search(event_type) or event["event_id"] in published_event_ids:
            continue
        end = event["end_date"] or event["start_date"]
        if not event["start_date"] or end < today.isoformat():
            continue
        routes.append({
            "id": "route-" + event["event_id"], "route": "Conference programme", "status": "UNKNOWN",
            "opportunity": f"Speaker or panel slot: {event['name']}", "event": event["name"],
            "city": event["city"], "region": details.get("region", ""), "event_start": event["start_date"],
            "deadline": None, "topic": "Warehousing, fulfilment or supply chain session for the event's audience",
            "eligibility": "", "application_url": "", "evidence_url": event["source_url"],
            "next_step": "Ask the organizer about speaker, panel or sponsored-session slots.",
            "last_checked": details.get("last_checked"),
            "missing_information": "No published speaker call; organizer contact needed",
            "source": details.get("organizer") or _host(event["source_url"]),
            "event_id": event["event_id"],
        })
    return routes


def scanned_award_leads(candidates: list[dict], today: date) -> list[dict]:
    leads, seen = [], set()
    for candidate in candidates:
        if candidate.get("verification_status") == "REJECTED":
            continue
        title = candidate.get("title") or ""
        if candidate.get("opportunity_kind") != "AWARD" and not AWARD_TITLE.search(title):
            continue
        if not _route_link(candidate, seen):
            continue
        context = " ".join(filter(None, [candidate.get("observed_date_city_text"), candidate.get("page_text")]))
        upcoming, dates = _upcoming(context, today)
        if not upcoming or not _current_and_in_india(candidate, context, today):
            continue
        place = find_city(context)
        leads.append({
            "id": "opp-" + candidate["candidate_id"], "type": "Award or nomination (scanned)",
            "category": "Award", "name": _label(candidate),
            "location": place[0] if place else "Check page", "timing": f"{dates[0]} to {dates[1]}" if dates else "Check page",
            "deadline": None, "status": "Lead - check page",
            "fit": "Enter a measurable warehousing, fulfilment or transport result if a category fits.",
            "next_step": "Open the page; confirm the current edition, categories, deadline and fees.",
            "source": candidate["url"], "route": "Scanned link",
        })
    return leads


def award_event_leads(events: list[dict], today: date) -> list[dict]:
    leads = []
    for event in events:
        details = event["details"]
        if not AWARD_TYPES.search(details.get("event_type") or "") and not AWARD_TITLE.search(event["name"]):
            continue
        end = event["end_date"] or event["start_date"]
        if end and end < today.isoformat():
            continue
        leads.append({
            "id": "event-" + event["event_id"], "type": "Awards event", "category": "Award",
            "name": event["name"], "location": event["city"],
            "timing": f"{event['start_date']} to {event['end_date'] or event['start_date']}" if event["start_date"] else "Date TBA",
            "deadline": None, "status": "Check entry window",
            "fit": details.get("suitability_reason") or "Check categories for warehousing, logistics or e-commerce operations.",
            "next_step": "Confirm nomination categories, deadline and fees with the organizer.",
            "source": event["source_url"], "route": "Event list",
        })
    return leads


def curated_leadership(records: list[dict]) -> list[dict]:
    rows = []
    for record in records:
        rows.append({
            "id": record["id"], "type": record["type"], "category": record.get("category") or _category(record["type"]),
            "name": record["name"], "location": record["location"], "timing": record["timing"],
            "deadline": record.get("deadline"), "status": record["status"], "fit": record["fit"],
            "next_step": record["next_step"], "source": record["source"], "route": "Curated research",
            "last_checked": record.get("last_checked"),
        })
    return rows


def _category(kind: str) -> str:
    kind = kind.lower()
    if "award" in kind or "ranking" in kind:
        return "Award"
    if "competition" in kind or "challenge" in kind:
        return "Competition"
    return "CEO platform"
