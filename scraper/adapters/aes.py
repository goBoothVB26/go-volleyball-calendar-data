"""Adapter for Advanced Event Systems (https://www.advancedeventsystems.com/events).

The redesigned AES site loads its event list from a JSON API
(`/api/landing/events`, OData-style), so this adapter reads that directly
instead of driving the page's dropdowns the way the old Angular site
needed.

Server-side we can only filter on fields the API's query layer supports
(upcoming + Florida). Everything else is checked on the response: the
event's own meta type must be "Adult Volleyball" and its affiliation USAV.
(The old scraper picked event types by dropdown label, and labels like
"Festival" exist under both Junior and Adult -- it quietly scraped junior
events. The meta type makes that unambiguous.)
"""

import re
from datetime import datetime, timedelta
from typing import Optional

import requests

from ..models import Event
from .base import ClubAdapter

API_URL = "https://www.advancedeventsystems.com/api/landing"
SITE_URL = "https://www.advancedeventsystems.com"
AFFILIATION_USAV = 250004
PAGE_SIZE = 100

_TEST_RE = re.compile(r"\btest(ing)?\b", re.I)
_OFFICIALS_RE = re.compile(r"officials?\s+only", re.I)


def _get(path: str, **params) -> dict:
    response = requests.get(
        API_URL + path,
        params=params,
        headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; calendar-data-bot)"},
        timeout=40,
    )
    response.raise_for_status()
    return response.json()


class AESAdapter(ClubAdapter):
    club_name = "AES Adult Volleyball (USAV, Florida)"
    schedule_url = f"{SITE_URL}/events"

    def scrape(self) -> list[Event]:
        events: list[Event] = []
        skip = 0
        while True:
            page = _get(
                "/events",
                **{
                    "$filter": "isPastEvent eq false and address/state/abbreviation eq 'FL'",
                    "$orderby": "startDate asc,name asc,eventId asc,eventSchedulerId asc",
                    "$top": PAGE_SIZE,
                    "$skip": skip,
                },
            )["value"]
            for item in page:
                event = self._to_event(item)
                if event:
                    events.append(event)
            if len(page) < PAGE_SIZE:
                break
            skip += PAGE_SIZE
        return events

    def _to_event(self, item: dict) -> Optional[Event]:
        title = (item.get("name") or "").strip()
        meta = (item.get("eventType") or {}).get("eventMetaType") or {}
        if not meta.get("isAdult"):
            return None  # junior / generic
        if not item.get("eventId"):
            return None  # scheduler-only listing: no event page to link to
        if (item.get("affiliation") or {}).get("eventAffiliationId") != AFFILIATION_USAV:
            return None
        if _TEST_RE.search(title) or _OFFICIALS_RE.search(title):
            return None  # organizer test listing / officials-only event
        try:
            start = datetime.fromisoformat(item["startDate"])
            end = datetime.fromisoformat(item["endDate"]) if item.get("endDate") else start
        except (KeyError, ValueError):
            return None

        addr = item.get("address") or {}
        state = (addr.get("state") or {}).get("abbreviation")
        place = ", ".join(p for p in (
            (item.get("locationName") or "").strip(),
            addr.get("line1"), addr.get("city"),
            " ".join(p for p in (state, addr.get("zip")) if p),
        ) if p)

        event = Event(
            club=self.club_name,
            title=title,
            start=start,
            # all-day dtend is exclusive: one day past the real last day.
            end=end + timedelta(days=1),
            all_day=True,
            location=place or None,
            url=f"{SITE_URL}/events/{item['eventId']}",
        )
        try:
            event.price = self._min_division_fee(item["eventId"])
        except Exception:
            pass  # price stays None; never fail the whole adapter
        return event

    @staticmethod
    def _min_division_fee(event_id: int) -> Optional[float]:
        fees = [d["entryFee"] for d in _get(f"/events/{event_id}/divisions")["value"] if d.get("entryFee") is not None]
        return float(min(fees)) if fees else None
