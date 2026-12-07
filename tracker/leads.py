"""Turn scanned listings and calendar tables into dated, reviewable event leads.

A lead is an event edition seen on a registered source but not yet confirmed on
the organizer's own page. Leads carry their evidence link, a keyword-based
suitability hint and audit_status "Auto lead", so they never pass as verified.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import re
from datetime import date
from urllib.parse import urlsplit

from tracker.paths import planning_years

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
M = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
D = r"(\d{1,2})"
Y = r"(20\d\d)"
SEP = r"\s*(?:-|to|till|until|&)\s*"
DATE_PATTERNS = [
    # kind, regex; groups are named by position in the handler below
    ("iso", re.compile(r"\b" + Y + r"-(\d{2})-(\d{2})(?!\d)")),
    ("dMy-dMy", re.compile(r"\b" + D + r"\s*" + M + r"(?:,?\s*" + Y + r")?" + SEP + D + r"\s*" + M + r",?\s*" + Y + r"\b", re.I)),
    ("Md-Md", re.compile(r"\b" + M + r"\s*" + D + r"(?:,?\s*" + Y + r")?" + SEP + M + r"\s*" + D + r",?\s*" + Y + r"\b", re.I)),
    ("d-dMy", re.compile(r"\b" + D + SEP + D + r"\s*" + M + r",?\s*" + Y + r"\b", re.I)),
    ("Md-d", re.compile(r"\b" + M + r"\s*" + D + SEP + D + r",?\s*" + Y + r"\b", re.I)),
    ("dMy", re.compile(r"\b" + D + r"\s*" + M + r",?\s*" + Y + r"\b", re.I)),
    ("Mdy", re.compile(r"\b" + M + r"\s*" + D + r",?\s*" + Y + r"\b", re.I)),
]


def _clean_date_text(text: str) -> str:
    text = re.sub(r"[‐-―−]", "-", text or "")
    text = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    return re.sub(r"\s+", " ", text)


def _month(name: str) -> int:
    return MONTHS[name[:3].lower()]


def _dates_from_match(kind: str, g: tuple) -> tuple[date, date]:
    if kind == "iso":
        start = date(int(g[0]), int(g[1]), int(g[2]))
        return start, start
    if kind == "dMy-dMy":
        d1, m1, y1, d2, m2, y2 = g
        end = date(int(y2), _month(m2), int(d2))
        start = date(int(y1 or y2), _month(m1), int(d1))
    elif kind == "Md-Md":
        m1, d1, y1, m2, d2, y2 = g
        end = date(int(y2), _month(m2), int(d2))
        start = date(int(y1 or y2), _month(m1), int(d1))
    elif kind == "d-dMy":
        d1, d2, m, y = g
        start, end = date(int(y), _month(m), int(d1)), date(int(y), _month(m), int(d2))
    elif kind == "Md-d":
        m, d1, d2, y = g
        start, end = date(int(y), _month(m), int(d1)), date(int(y), _month(m), int(d2))
    elif kind == "dMy":
        d1, m, y = g
        start = end = date(int(y), _month(m), int(d1))
    else:
        m, d1, y = g
        start = end = date(int(y), _month(m), int(d1))
    if start > end and start.month > end.month:
        start = start.replace(year=start.year - 1)
    return start, end


def parse_dates(text: str) -> tuple[str, str] | None:
    """Return ISO (start, end) for the first date or date range in text."""
    text = _clean_date_text(text)
    found = []
    for kind, pattern in DATE_PATTERNS:
        for match in pattern.finditer(text):
            try:
                start, end = _dates_from_match(kind, match.groups())
            except (ValueError, KeyError):
                continue
            if end < start or (end - start).days > 45:
                continue
            found.append((match.start(), -(match.end() - match.start()), start, end))
    if not found:
        return None
    _, _, start, end = min(found)
    return start.isoformat(), end.isoformat()


def date_span(text: str) -> tuple[int, int] | None:
    """Character span of the first date in already-cleaned text, for trimming names."""
    best = None
    for kind, pattern in DATE_PATTERNS:
        match = pattern.search(text)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), match.end())
    return best


# --- Places ---------------------------------------------------------------
CITY_ALIASES = [
    # (alias regex, city, region) — most specific first
    (r"greater noida|india expo (?:centre|center|mart)|ieml", "Greater Noida", "Delhi NCR"),
    (r"noida", "Noida", "Delhi NCR"),
    (r"gurugram|gurgaon", "Gurugram", "Delhi NCR"),
    (r"faridabad", "Faridabad", "Delhi NCR"),
    (r"ghaziabad", "Ghaziabad", "Delhi NCR"),
    (r"new delhi|delhi|dwarka|pragati maidan|bharat mandapam|yashobhoomi|iicc|aerocity", "New Delhi", "Delhi NCR"),
    (r"navi mumbai|vashi|cidco", "Navi Mumbai", "Mumbai"),
    (r"mumbai|bombay|goregaon|nesco|jio world|bkc|bandra kurla", "Mumbai", "Mumbai"),
    (r"thane", "Thane", "Mumbai"),
    (r"kolkata|calcutta|new town|salt lake|biswa bangla|milan mela", "Kolkata", "Kolkata"),
    (r"bengaluru|bangalore|biec|ktpo|whitefield|palace grounds", "Bengaluru", "Bengaluru"),
    (r"hyderabad|hitex|hicc|secunderabad", "Hyderabad", "Hyderabad"),
    (r"chennai|madras|nandambakkam", "Chennai", "Chennai"),
    (r"pune|moshi|piecc|chinchwad|pimpri", "Pune", "Western India"),
    (r"gandhinagar|mahatma mandir|helipad exhibition", "Gandhinagar", "Western India"),
    (r"ahmedabad|gucec", "Ahmedabad", "Western India"),
    (r"surat|siecc", "Surat", "Western India"),
    (r"vadodara|baroda", "Vadodara", "Western India"),
    (r"rajkot", "Rajkot", "Western India"),
    (r"gandhidham|kutch", "Gandhidham", "Western India"),
    (r"nagpur", "Nagpur", "Central India"),
    (r"indore|labh ganga", "Indore", "Central India"),
    (r"bhopal", "Bhopal", "Central India"),
    (r"raipur", "Raipur", "Central India"),
    (r"jaipur|sitapura|jecc", "Jaipur", "Northern India"),
    (r"lucknow", "Lucknow", "Northern India"),
    (r"kanpur", "Kanpur", "Northern India"),
    (r"varanasi", "Varanasi", "Northern India"),
    (r"agra", "Agra", "Northern India"),
    (r"chandigarh|mohali", "Chandigarh", "Northern India"),
    (r"ludhiana", "Ludhiana", "Northern India"),
    (r"amritsar", "Amritsar", "Northern India"),
    (r"dehradun", "Dehradun", "Northern India"),
    (r"coimbatore|codissia", "Coimbatore", "Southern India"),
    (r"kochi|cochin|adlux", "Kochi", "Southern India"),
    (r"thiruvananthapuram|trivandrum", "Thiruvananthapuram", "Southern India"),
    (r"tiruppur|tirupur", "Tiruppur", "Southern India"),
    (r"madurai", "Madurai", "Southern India"),
    (r"mysuru|mysore", "Mysuru", "Southern India"),
    (r"visakhapatnam|vizag", "Visakhapatnam", "Southern India"),
    (r"vijayawada", "Vijayawada", "Southern India"),
    (r"goa|panaji", "Goa", "Western India"),
    (r"bhubaneswar", "Bhubaneswar", "Eastern India"),
    (r"guwahati", "Guwahati", "Eastern India"),
    (r"patna", "Patna", "Eastern India"),
    (r"ranchi", "Ranchi", "Eastern India"),
]
CITY_PATTERNS = [(re.compile(r"\b(?:" + alias + r")\b", re.I), city, region) for alias, city, region in CITY_ALIASES]
FOREIGN = re.compile(
    r"\b(?:turkey|istanbul|germany|frankfurt|munich|hannover|cologne|dubai|uae|abu dhabi|saudi|riyadh|qatar|doha|"
    r"usa|united states|las vegas|new york|china|shanghai|guangzhou|hong ?kong|laos|singapore|malaysia|kuala lumpur|"
    r"thailand|bangkok|vietnam|indonesia|jakarta|japan|tokyo|korea|seoul|london|uk|united kingdom|paris|france|"
    r"italy|milan|spain|madrid|barcelona|russia|moscow|kenya|nairobi|nigeria|lagos|south africa|egypt|cairo|"
    r"bangladesh|dhaka|nepal|kathmandu|sri lanka|colombo|australia|sydney|melbourne|canada|toronto|brazil|"
    r"mexico|kazakhstan|uzbekistan|tashkent|oman|muscat|bahrain|kuwait|middle east|africa|cambodia|philippines|"
    r"manila|myanmar|bhutan|maldives|europe|netherlands|amsterdam|belgium|poland|switzerland|sweden|"
    r"new zealand|argentina|chile|peru|colombia|ghana|tanzania|ethiopia|morocco|jordan|israel|iran|"
    r"pakistan|afghanistan|mongolia|taiwan|gcc countries|asean region)\b",
    re.I,
)


def find_city(text: str) -> tuple[str, str] | None:
    best = None
    for pattern, city, region in CITY_PATTERNS:
        match = pattern.search(text or "")
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), city, region)
    return (best[1], best[2]) if best else None


# --- Classification ---------------------------------------------------------
INDUSTRIES = [
    ("Logistics, warehousing and supply chain", r"logistic|warehous|supply chain|freight|cargo|shipping|material handling|intralogistic|transport|fleet|3pl|courier|port\b|maritime"),
    ("E-commerce, D2C and retail", r"e-?commerce|d2c|retail|franchise|omnichannel|marketplace|brand|consumer"),
    ("Apparel, textiles and footwear", r"apparel|garment|textile|fashion|yarn|fabric|denim|footwear|shoe|knit|tex\b|sportswear"),
    ("Publishing and stationery", r"book|publish|stationery|paper\b|paperworld|print"),
    ("Packaging", r"packag|pack\b|printpack|label"),
    ("Consumer electronics and appliances", r"electronic|appliance|mobile|gadget|consumer tech|led\b|lighting|elecrama|electrical"),
    ("Automotive and EV", r"auto|automotive|\bev\b|electric vehicle|motor|tyre|component"),
    ("Pharma, healthcare and wellness", r"pharma|health|medical|hospital|ayur|nutra|wellness|dental|diagnostic|lab\b"),
    ("Home, furniture and gifting", r"home|furniture|furnish|decor|gift|handicraft|houseware|kitchen|lifestyle|interior|toy|kids"),
    ("Beauty and personal care", r"beauty|cosmetic|personal care|salon|spa\b|cosmoprof"),
    ("Industrial manufacturing", r"machine|engineering|manufactur|industrial|tool|plastic|polymer|chemical|hardware|steel|metal|automation|robot"),
    ("Food and beverage", r"food|beverage|aahar|bakery|hospitality|hotel|restaurant|tea\b|coffee|spice|snack|confection"),
    ("Technology and startups", r"\bit\b|software|digital|startup|tech|\bai\b|data|cloud|cyber|saas"),
    ("Travel and tourism", r"travel|tourism|satte|otm\b"),
    ("Construction and building products", r"build|construction|tile|ceramic|stone|glass|cement|architect|realty|real estate"),
]
INDUSTRY_PATTERNS = [(label, re.compile(pattern, re.I)) for label, pattern in INDUSTRIES]
RED_TERMS = re.compile(r"\b(?:meat|poultry|seafood|fisheries|fish|liquor|wine|beer|spirits|alcohol|alcobev|whisky|abattoir)\b", re.I)
AMBER_TERMS = re.compile(r"\b(?:leather|dairy|frozen|cold chain|refrigerat|perishable|fresh produce|food|aahar|bakery|ice cream|pet food)\b", re.I)
SAFE_LEATHER = re.compile(r"\b(?:synthetic|vegan|faux|pu|artificial) leather\b|leather-free", re.I)
GREEN_INDUSTRIES = {
    "Logistics, warehousing and supply chain", "E-commerce, D2C and retail", "Apparel, textiles and footwear",
    "Publishing and stationery", "Packaging", "Consumer electronics and appliances", "Automotive and EV",
    "Pharma, healthcare and wellness", "Home, furniture and gifting", "Beauty and personal care",
    "Industrial manufacturing", "Construction and building products",
}
TYPE_TERMS = [
    ("AWARDS_NETWORKING", re.compile(r"\bawards?\b|honours|recognition|excellence awards|ranking", re.I)),
    ("CONFERENCE_SUMMIT", re.compile(r"summit|conclave|conference|congress|forum|symposium|convention|roundtable|seminar|meet\b|dialogue|leadership", re.I)),
    ("EXHIBITION", re.compile(r"expo|exhibition|fair|show\b|mart\b|bazaar|mela|trade ?show|pavilion", re.I)),
]


def classify(text: str) -> dict:
    """Keyword hints for event type, industry and product suitability."""
    text = text or ""
    industries = [label for label, pattern in INDUSTRY_PATTERNS if pattern.search(text)]
    types = [name for name, pattern in TYPE_TERMS if pattern.search(text)]
    event_type = types[0] if len(types) == 1 else ("MIXED" if types else "UNKNOWN")
    red = set(match.lower() for match in RED_TERMS.findall(text))
    amber_text = SAFE_LEATHER.sub(" ", text)
    amber = set(match.lower() for match in AMBER_TERMS.findall(amber_text))
    green = [label for label in industries if label in GREEN_INDUSTRIES]
    if red and not green:
        suitability, reason = "RED", f"Restricted focus ({', '.join(sorted(red))}); no eligible product line identified."
    elif red or amber:
        concern = ", ".join(sorted(red | amber))
        suitability = "AMBER"
        reason = f"Check restricted products ({concern})" + (f"; eligible lines possible in {', '.join(green[:2])}." if green else ".")
    elif green:
        suitability, reason = "GREEN", f"Keyword match: {', '.join(green[:3])}."
    else:
        suitability, reason = "UNKNOWN", "Not enough information to assess product fit."
    return {
        "event_type": event_type,
        "industry": "; ".join(industries[:3]) or None,
        "suitability": suitability,
        "suitability_reason": reason + " Auto-assessed from the listing; confirm before acting.",
    }


# --- Names and identity -----------------------------------------------------
GENERIC_LABEL = re.compile(r"^(?:read more|explore now|event details|know more|view details|details|click here|more info|register now|visit website|awards?|events?)$", re.I)


def normalize_name(name: str) -> str:
    text = (name or "").lower()
    text = re.sub(r"\b20\d\d\b|\b\d+(?:st|nd|rd|th)\b|\bedition\b|\bthe\b", " ", text)
    return re.sub(r"[^a-z0-9]+", "", text)


def _fix_pdf_spacing(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"\b([A-Za-z]) (?=[a-z]{2,})", r"\1", text)
    text = re.sub(r"(?<=[A-Z]{2}) ([A-Z]) (?=[A-Z]{2})", r"\1", text)
    text = re.sub(r"\b([A-Z]) (?=[A-Z]{3,}\b)", r"\1", text)
    return text


MOJIBAKE = {"â€”": "—", "â€“": "–", "â€™": "'", "â€˜": "'", "â€œ": '"', "â€\x9d": '"', "Â ": " ", "Â": ""}
NOT_A_NAME = re.compile(r"^(?:#|skip to|dated event listing\b|home\b|menu\b|search\b|login\b|sign in\b)", re.I)


def _clean_name(title: str, context: str, url: str) -> str:
    """A usable event name from a link label, or "" when the label is navigation, a tag or a bare place."""
    name = html.unescape(title or "")
    for broken, fixed in MOJIBAKE.items():
        name = name.replace(broken, fixed)
    name = re.sub(r"\s+", " ", name).strip()
    if NOT_A_NAME.match(name):
        return ""
    cleaned = _clean_date_text(name)
    span = date_span(cleaned)
    if span and span[0] <= 3:
        return ""  # label opens with dates, so the rest is a venue rather than a name
    if span:
        cleaned = _original_prefix(name, cleaned[:span[0]])
    else:
        cleaned = name  # keep ordinals such as "12th" that the date cleaner strips
    name = re.sub(r"\s+event$", "", cleaned.strip(" -|,:;"), flags=re.I)
    if not name or GENERIC_LABEL.match(name) or len(name) < 4:
        slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
        slug = re.sub(r"\.(?:php|html?|aspx?)$", "", slug)
        name = re.sub(r"[-_]+", " ", slug).strip().title()
    if _is_bare_place(name):
        return ""
    return name[:140]


def _original_prefix(original: str, cleaned_prefix: str) -> str:
    """The part of ``original`` that _clean_date_text turned into ``cleaned_prefix`` (ordinals kept)."""
    pattern = ""
    for piece in re.split(r"(\d+|-)", cleaned_prefix):
        if piece == "-":
            pattern += r"[‐-―−-]"
        elif piece.isdigit():
            pattern += piece + r"(?:st|nd|rd|th)?"
        else:
            pattern += re.escape(piece)
    match = re.match(pattern, original, re.I)
    return match.group(0) if match else cleaned_prefix


def _is_bare_place(name: str) -> bool:
    """True when the label is only a city or region, e.g. "Delhi" or "Greater Noida, NCR"."""
    rest = name
    for pattern, _city, _region in CITY_PATTERNS:
        rest = pattern.sub(" ", rest)
    words = [w for w in re.sub(r"[^a-z]+", " ", rest.lower()).split() if w not in {"india", "ncr", "new", "greater", "in"}]
    return not words and rest != name


def _lead_key(*parts: str) -> str:
    return "lead-" + hashlib.sha256("|".join(parts).encode()).hexdigest()[:14]


# --- PDF calendar tables ------------------------------------------------------
HEADER_FIELDS = [
    ("date", re.compile(r"date", re.I)),
    ("organizer", re.compile(r"organi[sz]|epc\b|organizer", re.I)),
    ("website", re.compile(r"website|web\b|url", re.I)),
    ("venue", re.compile(r"venue|location|place|city", re.I)),
    ("overview", re.compile(r"overview|description|profile|products?|sector|theme", re.I)),
    ("name", re.compile(r"event|name|exhibition|fair|show|title", re.I)),
]


def _header_map(row: list) -> dict[str, int] | None:
    cells = [re.sub(r"\s+", "", (cell or "")).lower() for cell in row]
    if not any("date" in cell for cell in cells):
        return None
    mapping = {}
    for field, pattern in HEADER_FIELDS:
        for index, cell in enumerate(cells):
            if cell and index not in mapping.values() and pattern.search(cell) and field not in mapping:
                mapping[field] = index
                break
    return mapping if "name" in mapping and "date" in mapping else None


def records_from_table(table: list[list], header: dict | None = None) -> list[dict]:
    """Rows of a calendar table as {name, dates, venue, overview, organizer, website}."""
    records = []
    for row in table:
        found = _header_map(row)
        if found:
            header = found
            continue
        if not header or len(row) <= max(header.values()):
            continue
        record = {field: _fix_pdf_spacing(row[index] or "") for field, index in header.items()}
        if "website" in record:
            record["website"] = re.sub(r"\s+", "", record["website"])
        if record.get("name") and record.get("date"):
            records.append(record)
    return records


def pdf_calendar_records(pdf_bytes: bytes) -> list[dict]:
    import pdfplumber
    records, header = [], None
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    found = _header_map(row)
                    if found:
                        header = found
                page_records = records_from_table(table, header)
                records.extend(page_records)
    return records


# --- Building leads -----------------------------------------------------------

def _existing_index(existing: list[dict]) -> dict[tuple[str, str], dict]:
    index = {}
    for record in existing:
        norm = normalize_name(record.get("name", ""))
        year = (record.get("start") or "")[:4]
        index.setdefault((norm, year), record)
        index.setdefault((norm, ""), record)
    return index


def _contained_match(norm: str, year: str, index: dict) -> dict | None:
    """Same-year record whose normalised name contains this one, or the reverse (min 8 characters)."""
    if len(norm) < 8:
        return None
    for (other, other_year), record in index.items():
        if other_year == year and len(other) >= 8 and (norm in other or other in norm):
            return record
    return None


def _make_lead(*, key, name, city, region, start, end, url, evidence_url, source_ids, venue, organizer,
               overview, today, possible_duplicate=None):
    details = classify(" ".join(filter(None, [name, overview])))
    details.update({
        "region": region, "venue": venue or None, "organizer": organizer or None,
        "audit_status": "Auto lead", "verification": "Lead - verify with organizer",
        "date_certainty": "AUTO-EXTRACTED FROM LISTING",
        "lead_sources": ", ".join(source_ids), "source_crosscheck_url": evidence_url if evidence_url != url else None,
        "last_checked": today.isoformat(), "overview": overview or None,
        "missing_information": "Organizer confirmation of edition, dates and venue; exhibitor and footfall figures",
        "participation": "Visit; check stall and speaking options",
        "possible_duplicate": possible_duplicate,
    })
    return {"key": key, "name": name, "city": city, "start": start, "end": end, "url": url,
            "details": {k: v for k, v in details.items() if v is not None}}


def build_event_leads(candidates: list[dict], pdf_records: list[dict], existing: list[dict],
                      today: date | None = None, source_cities: dict[str, tuple[str, str]] | None = None) -> list[dict]:
    """Dated, upcoming, India-located leads that are not already tracked."""
    today = today or date.today()
    last_year = planning_years(today)[-1]
    index = _existing_index(existing)
    source_cities = source_cities or {}
    leads, seen = [], set()

    def consider(*, key, title, context, url, evidence_url, source_ids, venue="", organizer="", overview=""):
        dates = parse_dates(context) or parse_dates(title)
        if not dates:
            return
        start, end = dates
        if end < today.isoformat() or int(start[:4]) > last_year:
            return
        located = find_city(" ".join([venue, context, title]))
        if FOREIGN.search(" ".join([venue, context, title])) and not located:
            return
        if not located:
            located = next((source_cities[s] for s in source_ids if s in source_cities), None)
        if not located:
            return
        name = _clean_name(title, context, url)
        norm = normalize_name(name)
        if not norm or (norm, start[:4]) in seen:
            return
        if len(norm) >= 8 and any(year == start[:4] and len(other) >= 8 and (norm in other or other in norm)
                                  for other, year in seen):
            return
        seen.add((norm, start[:4]))
        match = index.get((norm, start[:4])) or _contained_match(norm, start[:4], index)
        undated = index.get((norm, ""))
        if match and match.get("start"):
            return
        duplicate = (match or undated or {}).get("key")
        if undated and undated.get("start") and undated["start"][:4] == start[:4]:
            return
        city, region = located
        leads.append(_make_lead(key=key, name=name, city=city, region=region, start=start, end=end, url=url,
                                evidence_url=evidence_url, source_ids=source_ids, venue=venue,
                                organizer=organizer, overview=overview, today=today,
                                possible_duplicate=duplicate))

    for candidate in candidates:
        if candidate.get("verification_status") in {"REJECTED", "VERIFIED"}:
            continue
        if candidate.get("candidate_type") == "government_calendar_pdf":
            continue  # calendar PDFs are read as tables below
        context = " ".join(filter(None, [candidate.get("observed_date_city_text", ""), candidate.get("page_text", "")]))
        consider(key="lead-" + candidate["candidate_id"], title=candidate.get("title", ""), context=context,
                 url=candidate["url"], evidence_url=candidate["url"],
                 source_ids=candidate.get("discovery_source_ids", []))
    for record in pdf_records:
        website = record.get("website", "")
        url = website if re.match(r"https?://[^\s/]+\.[^\s]+", website) else record["source_url"]
        if not url.startswith("http"):
            url = "https://" + url
        consider(key=_lead_key(normalize_name(record["name"]), record.get("date", "")),
                 title=record["name"], context=record.get("date", ""), url=url,
                 evidence_url=record["source_url"], source_ids=[record["source_id"]],
                 venue=record.get("venue", ""), organizer=record.get("organizer", ""),
                 overview=record.get("overview", ""))
    return sorted(leads, key=lambda lead: (lead["start"], lead["name"]))


# --- Page enrichment -----------------------------------------------------------

def page_event_text(html: str) -> str:
    """Event facts from one page: JSON-LD event data first, then title and leading text."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    parts = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(script.string or script.get_text())
        except (TypeError, json.JSONDecodeError):
            continue
        items = payload if isinstance(payload, list) else payload.get("@graph", [payload]) if isinstance(payload, dict) else []
        for item in items:
            if isinstance(item, dict) and str(item.get("@type", "")).lower().endswith("event"):
                location = item.get("location") or {}
                if isinstance(location, list):
                    location = location[0] if location else {}
                address = location.get("address", "") if isinstance(location, dict) else ""
                if isinstance(address, dict):
                    address = " ".join(str(value) for value in address.values() if isinstance(value, str))
                parts.append(" | ".join(filter(None, [str(item.get("startDate", "")), str(item.get("endDate", "")),
                                                       str(location.get("name", "")) if isinstance(location, dict) else "",
                                                       str(address)])))
    for selector in ("title", "h1", "h2", 'meta[name="description"]', 'meta[property="og:description"]'):
        for node in soup.select(selector)[:2]:
            parts.append(node.get("content", "") if node.name == "meta" else node.get_text(" ", strip=True))
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    body = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    parts.append(body[:1500])
    return " | ".join(part for part in parts if part)[:3000]


def enrich_candidates(candidates: list[dict], allowed_source_ids: set[str], fetch, allowed, limit: int = 150,
                      today: date | None = None, delay: float = 2.0, sleep=None, clock=None) -> int:
    """Fetch undated candidate pages from enabled sources to find their dates. Returns pages fetched.

    Requests to the same host are spaced by ``delay`` seconds.
    """
    import time
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    today = today or date.today()
    fetched = 0
    last_request: dict[str, float] = {}
    for candidate in candidates:
        if fetched >= limit:
            break
        if candidate.get("page_checked") or candidate.get("candidate_type") == "government_calendar_pdf":
            continue
        if parse_dates(candidate.get("observed_date_city_text", "")):
            continue
        if not set(candidate.get("discovery_source_ids", [])) & allowed_source_ids:
            continue
        url = candidate["url"]
        if re.search(r"/20(?:1\d|2[0-4])/|2k2[0-4]|-20(?:1\d|2[0-4])\b", url):
            candidate["page_checked"] = today.isoformat()
            continue  # an older edition's page
        if not allowed(url):
            candidate["page_checked"] = today.isoformat()
            continue
        host = urlsplit(url).hostname or ""
        if host in last_request:
            wait = delay - (clock() - last_request[host])
            if wait > 0:
                sleep(wait)
        last_request[host] = clock()
        try:
            candidate["page_text"] = page_event_text(fetch(url))
        except Exception as error:  # a failed page leaves the candidate for the next run
            candidate["page_error"] = str(error)[:200]
        candidate["page_checked"] = today.isoformat()
        fetched += 1
    return fetched
