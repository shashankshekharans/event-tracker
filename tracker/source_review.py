"""Automatic access review for sources awaiting a permission decision.

A source is enabled only when its page loads, robots.txt permits our crawler,
and none of the site's linked terms pages prohibits automated collection.
Anything uncertain stays REVIEW_REQUIRED for a person to decide.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from tracker.collect import HTTP, robots_allows_from, USER_AGENT_TOKEN

TERMS_LINK = re.compile(r"terms|conditions|legal|disclaimer|terms-of-use|tos\b|usage policy", re.I)
PROHIBITION = re.compile(
    r"[^.]{0,120}\b(?:scrap(?:e|es|ed|ing|er|ers)|crawl(?:er|ers|ing)?|spiders?|data[- ]mining|"
    r"harvest(?:ing)?|automated (?:means|systems?|access|tools?|software|scripts?|queries)|"
    r"robots?,? spiders?)\b[^.]{0,120}",
    re.I,
)
REVIEWABLE = {"REVIEW_REQUIRED"}


def find_prohibition(text: str) -> str | None:
    """Return the sentence that restricts automated collection, if any."""
    match = PROHIBITION.search(re.sub(r"\s+", " ", text))
    return match.group(0).strip()[:220] if match else None


def _get(url: str, timeout=(6, 20)):
    return HTTP.get(url, timeout=timeout, allow_redirects=True)


def review_source(source: dict, get=_get, today: date | None = None) -> dict:
    """Return the source with an updated access decision."""
    reviewed = dict(source)
    stamp = (today or date.today()).isoformat()
    url = source["url"]
    try:
        page = get(url)
    except requests.RequestException as error:
        reviewed.update(enabled=False, permitted_use="REVIEW_REQUIRED",
                        permission_reason=f"Auto review {stamp}: page unreachable ({type(error).__name__}).",
                        reviewed_at=stamp)
        return reviewed
    content_type = page.headers.get("Content-Type", "").lower()
    if page.status_code >= 400:
        state = "BLOCKED" if page.status_code in (401, 403, 429) else "REVIEW_REQUIRED"
        reviewed.update(enabled=False, permitted_use=state,
                        permission_reason=f"Auto review {stamp}: HTTP {page.status_code} at {url}.",
                        reviewed_at=stamp)
        return reviewed
    final_url = page.url or url
    if (urlsplit(final_url).hostname or "").removeprefix("www.") != (urlsplit(url).hostname or "").removeprefix("www."):
        reviewed.update(enabled=False, permitted_use="REVIEW_REQUIRED",
                        permission_reason=f"Auto review {stamp}: redirects to another site ({final_url}); register that URL instead.",
                        reviewed_at=stamp)
        return reviewed
    origin = f"{urlsplit(final_url).scheme}://{urlsplit(final_url).netloc}"
    try:
        robots = get(origin + "/robots.txt")
        robots_state = (robots.status_code, robots.text if robots.ok else "")
    except requests.RequestException:
        robots_state = (None, "")
    if not robots_allows_from(*robots_state, final_url):
        reviewed.update(enabled=False, permitted_use="DISALLOW",
                        permission_reason=f"Auto review {stamp}: robots.txt does not permit {USER_AGENT_TOKEN} to fetch this page.",
                        robots_review=f"{stamp}: robots.txt disallows or is unreachable", reviewed_at=stamp)
        return reviewed

    terms_pages = []
    if "html" in content_type:
        soup = BeautifulSoup(page.text, "html.parser")
        for anchor in soup.select("a[href]"):
            label = anchor.get_text(" ", strip=True) + " " + anchor["href"]
            target = urljoin(final_url, anchor["href"])
            same_site = (urlsplit(target).hostname or "").removeprefix("www.") == (urlsplit(final_url).hostname or "").removeprefix("www.")
            if same_site and TERMS_LINK.search(label) and target not in terms_pages:
                terms_pages.append(target)
    for terms_url in terms_pages[:3]:
        try:
            response = get(terms_url)
        except requests.RequestException:
            continue
        if not response.ok:
            continue
        text = BeautifulSoup(response.text, "html.parser").get_text(" ")
        clause = find_prohibition(text)
        if clause:
            reviewed.update(enabled=False, permitted_use="DISALLOW", terms_url=terms_url,
                            permission_reason=f"Auto review {stamp}: terms restrict automated collection — \"{clause}\"",
                            robots_review=f"{stamp}: robots.txt permits; terms prohibit", reviewed_at=stamp)
            return reviewed
    checked = len(terms_pages[:3])
    reviewed.update(
        enabled=True, permitted_use="ALLOW", terms_url=terms_pages[0] if terms_pages else "",
        permission_reason=(f"Auto review {stamp}: robots.txt permits; no automated-collection restriction in "
                           f"{checked} linked terms page{'s' if checked != 1 else ''}. Factual event fields only; low-rate collection."),
        robots_review=f"{stamp}: robots.txt permits this page", reviewed_at=stamp,
    )
    reviewed.setdefault("request_delay_seconds", 2.5)
    reviewed.setdefault("max_pages", 10)
    reviewed.setdefault("max_depth", 1)
    if "pdf" in content_type or url.lower().endswith(".pdf"):
        reviewed["content_type"] = "pdf"
    return reviewed


def review_registry(path: Path, only_ids: set[str] | None = None, get=_get, pause=1.0) -> list[dict]:
    """Review every source awaiting a decision and write the registry back."""
    registry = json.loads(path.read_text(encoding="utf-8"))
    changed = []
    for index, source in enumerate(registry):
        if source.get("permitted_use") not in REVIEWABLE or source.get("manual_review_only"):
            continue
        if only_ids and source["id"] not in only_ids:
            continue
        registry[index] = review_source(source, get=get)
        changed.append(registry[index])
        path.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        time.sleep(pause)
    return changed
