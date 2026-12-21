"""Adapter for Greater Orlando Volleyball Club (LeagueApps-hosted).

Aggregates four separate program-listing pages on the same site --
tournaments (single/multi-day events), leagues (weekly recurring
series), classes (long-running weekly recurring sessions), and club
teams (one-off dated tryout sessions) -- into one combined set of
events. The site's outer pages are a React shell
that embeds the actual program listing in an iframe pointing at
LeagueApps' older server-rendered "monolith" markup (same `<li
id="baseevent-...">` structure as Out Sports League); appending
`?ngmp_2023_iframe_transition=1` fetches that monolith page directly
without needing a browser. See `scraper/leagueapps.py` for the shared
parsing helpers.

Subprogram pages (e.g. Open Gym class detail) use a different
`div.program-row` layout where each row is a single dated session.
The date comes from the `.program-name` text (e.g. "July 5th @
College Park"), the time and location come from the 2nd and 3rd
`<em>` tags inside `.col-4` of that row.

Some subprogram pages (e.g. Open Gym) group their rows under
`header.program-cat-header` banners naming the session's net height
("Women's Net Height", "Men's Net Height") -- these headers are
siblings of the `.program-row` divs they precede, not ancestors, so
each row's net height is whatever category header last appeared
before it in document order (a plain `.program-cat-header` like
"Completed" names no net height, leaving it for the usual
title/description keyword inference).
"""

import re
from datetime import date, datetime, timedelta
from typing import Optional

from dateutil import parser as dateparser

from .. import leagueapps
from ..tagging import infer_gym_type, infer_net_heights
from ..fetch import fetch_rendered, fetch_static
from ..models import Event
from .base import ClubAdapter

BASE_URL = "https://goadultsportsleague.leagueapps.com"

# How far ahead to expand a program that has no "Ends:" field (an
# ongoing/indefinite weekly game) -- same horizon goldenrod.py's
# open-ended calendar already uses.
LOOKAHEAD_DAYS = 90

LIST_PAGE_URLS = [
    f"{BASE_URL}/tournaments?ngmp_2023_iframe_transition=1",
    f"{BASE_URL}/leagues?ngmp_2023_iframe_transition=1",
    f"{BASE_URL}/events?ngmp_2023_iframe_transition=1",
    # Classes are handled separately by _scrape_classes() which auto-discovers
    # each class and picks the right parser per entry -- do not add classes here.
]

# Classes list page -- scraped to auto-discover all active class links.
# Any new class added to the site is picked up automatically without
# code changes.
CLASSES_PAGE_URL = f"{BASE_URL}/classes?ngmp_2023_iframe_transition=1"

# Club teams list page (tryouts) -- scraped to auto-discover each
# tryout group's own detail page, e.g. "Greater Orlando Volleyball Club
# Tryouts". See _scrape_club_teams() for why these need their own
# parser instead of the standard baseevent li one.
CLUB_TEAMS_PAGE_URL = f"{BASE_URL}/clubteams?ngmp_2023_iframe_transition=1"

# A clock-time range like "2:00PM to 5:00PM" (the session's time slot).
_TIME_RANGE_RE = re.compile(r"\d{1,2}(:\d{2})?\s*(am|pm)\s+to\s+\d", re.IGNORECASE)

# A season date range like "Jul 1 - Sep 30": month name + day + dash.
_DATE_RANGE_HINT_RE = re.compile(
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\.?\s+\d{1,2}\s*[-–]",
    re.IGNORECASE,
)

# A session row named by date ("December 13", "July 5th @ College Park").
_DATED_ROW_RE = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d", re.IGNORECASE)

# ISO date in a session row's date em ("2026-12-13 00:00:00.0 - ...").
_ISO_DATE_RE = re.compile(r"(\d{4})-\d{2}-\d{2}")

# A venue name in prose, e.g. "Come play grass with us at Cady Way Park"
# -> "Cady Way Park". Used when a program has no structured location.
_VENUE_RE = re.compile(
    r"\b([A-Z][\w'.-]*(?:\s+[A-Z][\w'.-]*){0,4}\s+"
    r"(?:Park|Center|Complex|Gymnasium|Gym|Courts?|Field[s]?))\b"
)

# A dollar amount described as a registration/entry fee in prose, e.g.
# "$250 registration per team". Requires a fee keyword within the same
# sentence so prize money ("$500 cash prize") isn't mistaken for the fee.
_PROSE_FEE_RE = re.compile(
    r"\$\s*([\d,]+(?:\.\d{2})?)(?=[^.\n$]*\b(registration|entry|per\s+team|per\s+player|per\s+person)\b)",
    re.IGNORECASE,
)


def _parse_time_range(text: str) -> tuple[Optional[datetime], Optional[datetime]]:
    """Parse '2:00PM to 5:00PM' into a (start_time, end_time) pair."""
    parts = [p.strip() for p in text.lower().split(" to ")]
    try:
        start = dateparser.parse(parts[0]).time()
        end = dateparser.parse(parts[1]).time() if len(parts) > 1 else None
    except (ValueError, AttributeError):
        return None, None
    return start, end


class GreaterOrlandoVolleyballClubAdapter(ClubAdapter):
    club_name = "Greater Orlando Volleyball Club"
    schedule_url = BASE_URL

    def __init__(self) -> None:
        # Per-run memo of program detail pages: several extractors
        # (full description, prose fee, prose venue) all read the same
        # detail page, so it's fetched exactly once per program.
        self._detail_soups: dict = {}
        self._full_descriptions: dict = {}

    def scrape(self) -> list[Event]:
        events: list[Event] = []
        events.extend(self._scrape_list_pages())
        events.extend(self._scrape_classes())
        events.extend(self._scrape_club_teams())
        return events

    def _detail_soup(self, url: str):
        """Fetch (once) and memoize a program's detail page.
        Returns None if every fetch strategy fails."""
        if url not in self._detail_soups:
            self._detail_soups[url] = self._fetch_detail(url)
        return self._detail_soups[url]

    # Server-rendered program content: the monolith's module divs, or the
    # React page's rich-text container. A response with neither is the
    # empty React shell (content arrives via client-side JS), which is
    # useless to every extractor that reads the detail page.
    _CONTENT_SELECTORS = ('div.mod', 'div[class*="StyledHTML__StylesContainer"]')

    def _fetch_detail(self, url: str):
        """Fetch a program detail page, working around the site's newer
        `/app/...` links (e.g. /app/tournaments/5018478): those serve a
        React shell whose content only exists after client-side render,
        so fetch_static gets an empty page. The same program is still
        served fully rendered at the old monolith path (the URL minus
        `/app`) with the iframe-transition param, so that's tried first,
        then the URL as given; a static response only counts if it
        actually contains program content. Last resort: headless
        Chromium on the original URL, waiting for the React content."""
        candidates = []
        if "/app/" in url:
            candidates.append(url.replace("/app/", "/", 1))
        candidates.append(url)
        for candidate in candidates:
            static_url = candidate + ("&" if "?" in candidate else "?") + "ngmp_2023_iframe_transition=1"
            try:
                soup = fetch_static(static_url)
            except Exception:
                continue
            if any(soup.select_one(sel) for sel in self._CONTENT_SELECTORS):
                return soup
        try:
            return fetch_rendered(url, wait_selector=", ".join(self._CONTENT_SELECTORS))
        except Exception:
            return None

    def _scrape_full_description(self, url: str) -> Optional[str]:
        """Full rich description from the program's detail page via the
        shared LeagueApps extractor. Memoized separately from the soup
        because the extractor mutates the parse tree it flattens."""
        if url not in self._full_descriptions:
            soup = self._detail_soup(url)
            try:
                self._full_descriptions[url] = leagueapps.extract_rich_description(soup) if soup else None
            except Exception:
                self._full_descriptions[url] = None
        return self._full_descriptions[url]

    # ------------------------------------------------------------------
    # Tournaments + leagues: standard baseevent li markup
    # ------------------------------------------------------------------

    def _scrape_list_pages(self) -> list[Event]:
        """Scrape tournaments, leagues, and events pages using standard
        LeagueApps baseevent li markup. Events-page programs (pick-up
        style) also pull their prose description from the detail page."""
        events: list[Event] = []
        for page_url in LIST_PAGE_URLS:
            soup = fetch_static(page_url)
            fetch_prose = "/events?" in page_url
            for li in soup.select('li[id^="baseevent-"]'):
                events.extend(self._parse_baseevent_li(li, fetch_prose=fetch_prose))
        return events

    def _parse_baseevent_li(self, li, fetch_prose: bool = False) -> list[Event]:
        title_el = li.select_one("h2 a")
        if not title_el:
            return []
        title = title_el.get_text(strip=True)

        weekdays = leagueapps.resolve_weekdays(li, title)
        if not weekdays:
            return []

        details = leagueapps.parse_details(li)
        start_date = leagueapps.parse_date(details.get("starts"))
        end_date = leagueapps.parse_date(details.get("ends"))
        if start_date is None:
            return []
        if end_date is None:
            # Some programs (e.g. an ongoing weekly pickup game) have no
            # "Ends:" field at all -- LeagueApps shows them as running
            # indefinitely. Without this, the missing end date made the
            # whole program return zero events (confirmed live: GOVC's
            # "Grass Pick Up", a real Mon/Wed weekly game, silently
            # vanished this way). Expand a near-term window instead of
            # the whole season, same LOOKAHEAD_DAYS horizon goldenrod.py's
            # own open-ended calendar already uses.
            start_date = max(start_date, datetime.now())
            end_date = start_date + timedelta(days=LOOKAHEAD_DAYS)

        start_time, end_time = leagueapps.parse_time_range(li)
        price = leagueapps.parse_fee(li)

        location_el = li.select_one("dd.program-list-location a")
        location = location_el.get_text(strip=True) if location_el else None

        url = title_el["href"]
        if url.startswith("/"):
            url = BASE_URL + url

        if price is None:
            # Some programs (e.g. Summer Bash tournament) state their fee
            # only in the detail page's prose ("$250 registration per team").
            price = self._scrape_prose_fee(url)

        # Every list-page program (tournaments/leagues/events) gets its
        # FULL rich description from its detail page -- tournament
        # details, formats, entry/prizes, how-to-register, etc. -- via
        # the shared LeagueApps extractor. The terse season label is
        # appended below it (or used alone if the fetch fails) as its
        # own "Season: ..." block -- a bare trailing line with no label
        # would otherwise be the one block that doesn't match the
        # "Label: value" shape extract_section_blocks() already put
        # every other block in, which is exactly what the website's
        # card renderer checks for before laying descriptions out as a
        # table instead of one long paragraph (see descHtml() in
        # squarespace_calendar.html) -- one unlabeled line would silently
        # knock a fully-sectioned description back to plain-paragraph
        # rendering.
        season = details.get("season")
        season_block = f"Season: {season}" if season else None
        full_description = self._scrape_full_description(url)
        if full_description:
            description = full_description + (f"\n\n{season_block}" if season_block else "")
        else:
            description = season_block

        if fetch_prose or location is None:
            # Events-page programs name their venue in prose ("...at
            # Cady Way Park...") -- used as the location fallback when
            # the structured Location field is missing. (Their prose
            # description is covered by the full description above; the
            # single-paragraph fallback only fills in when that failed.)
            prose_location, prose_description = self._scrape_detail_venue(url)
            if location is None:
                location = prose_location
            if prose_description and not full_description:
                description = prose_description + (f"\n\n{season_block}" if season_block else "")

        return [
            Event(
                club=self.club_name,
                title=title,
                start=datetime.combine(day, start_time) if start_time else datetime.combine(day, datetime.min.time()),
                end=datetime.combine(day, end_time) if end_time else None,
                location=location,
                description=description,
                url=url,
                price=price,
            )
            for day in leagueapps.weekly_dates(start_date.date(), end_date.date(), weekdays)
        ]

    # ------------------------------------------------------------------
    # Classes: auto-discover from list page, then pick parser per class
    # ------------------------------------------------------------------

    def _scrape_classes(self) -> list[Event]:
        """Auto-discover all active classes from the classes list page.

        For each class: if the list-page li already has time + location
        AND an end date, the standard baseevent parser can expand it into
        weekly events on its own. If any of those are missing (e.g. Open
        Gym has no time/location; the Skills Training classes have no
        "Ends:" date), the real sessions are individual dated sub-rows on
        the detail page, so fetch that and use the subprogram parser.
        """
        events: list[Event] = []
        soup = fetch_static(CLASSES_PAGE_URL)

        for li in soup.select('li[id^="baseevent-"]'):
            title_el = li.select_one("h2 a")
            if not title_el:
                continue

            has_time = bool(li.select_one(".base-schedule em"))
            has_location = bool(li.select_one("dd.program-list-location a"))
            has_end_date = leagueapps.parse_date(leagueapps.parse_details(li).get("ends")) is not None

            href = title_el["href"]
            detail_url = (BASE_URL + href) if href.startswith("/") else href
            program_title = title_el.get_text(strip=True)

            if has_time and has_location and has_end_date:
                # A class whose detail page lists its real dated sessions
                # ("December 13", ...) runs only on those dates -- the
                # list page's "every Sunday until Ends:" pattern invents
                # sessions (and wrong end times) the page never offers.
                soup = self._detail_soup(detail_url)
                rows = soup.select(".program-row .program-name") if soup else []
                if rows and all(_DATED_ROW_RE.match(r.get_text(strip=True)) for r in rows):
                    season = leagueapps.parse_details(li).get("season")
                    blocks = [self._scrape_full_description(detail_url), f"Season: {season}" if season else None]
                    events.extend(self._scrape_subprogram_detail(
                        detail_url, program_title, soup=soup, li=li,
                        base_description="\n\n".join(b for b in blocks if b) or None,
                    ))
                else:
                    events.extend(self._parse_baseevent_li(li))
            else:
                # Append the iframe-transition param so fetch_static gets the
                # server-rendered content instead of the empty React shell.
                detail_url += "?ngmp_2023_iframe_transition=1"
                events.extend(self._scrape_subprogram_detail(detail_url, program_title))

        return events

    # ------------------------------------------------------------------
    # Club teams (tryouts): auto-discover groups, then dated sessions
    # ------------------------------------------------------------------

    def _scrape_club_teams(self) -> list[Event]:
        """Auto-discover tryout groups from the club teams list page
        (e.g. "Greater Orlando Volleyball Club Tryouts"), then fetch
        each group's own detail page, which lists its individual dated
        sessions (e.g. "Women's Club Tryouts - 9/20") as standard
        baseevent li markup.

        Despite the standard markup, these rows are NOT run through the
        normal _parse_baseevent_li(): some sessions carry a "Starts" /
        "Ends" pair spanning a full week (e.g. Starts Sep 20, Ends
        Sep 27) even though the title names one specific date and a
        SEPARATE sibling li already covers the other end of that range
        as its own session. Expanding Starts..Ends across matching
        weekdays (as leagues/tournaments correctly do) would duplicate
        that sibling's date under the wrong title. _parse_club_team_session()
        instead trusts "Starts" alone as the session's one real date.
        """
        events: list[Event] = []
        soup = fetch_static(CLUB_TEAMS_PAGE_URL)

        for li in soup.select('li[id^="baseevent-"]'):
            title_el = li.select_one("h2 a")
            if not title_el:
                continue
            href = title_el["href"]
            detail_url = (BASE_URL + href) if href.startswith("/") else href
            detail_url += "?ngmp_2023_iframe_transition=1"

            detail_soup = fetch_static(detail_url)
            for session_li in detail_soup.select('li[id^="baseevent-"]'):
                events.extend(self._parse_club_team_session(session_li))

        return events

    def _parse_club_team_session(self, li) -> list[Event]:
        """One tryout session li -> a single-day Event dated by its
        "Starts" field (see _scrape_club_teams() for why "Ends" isn't
        used to expand this into multiple dates)."""
        title_el = li.select_one("h2 a")
        if not title_el:
            return []
        title = title_el.get_text(strip=True)

        details = leagueapps.parse_details(li)
        start_date = leagueapps.parse_date(details.get("starts"))
        if start_date is None:
            return []

        start_time, end_time = leagueapps.parse_time_range(li)
        price = leagueapps.parse_fee(li)

        location_el = li.select_one("dd.program-list-location a")
        location = location_el.get_text(strip=True) if location_el else None

        url = title_el["href"]
        if url.startswith("/"):
            url = BASE_URL + url

        day = start_date.date()
        return [
            Event(
                club=self.club_name,
                title=title,
                start=datetime.combine(day, start_time) if start_time else datetime.combine(day, datetime.min.time()),
                end=datetime.combine(day, end_time) if end_time else None,
                location=location,
                url=url,
                price=price,
            )
        ]

    def _scrape_detail_venue(self, url: str) -> tuple[Optional[str], Optional[str]]:
        """(venue, description) from a detail page whose description
        paragraph names the venue in prose. Returns (None, None) on any
        failure. Uses the memoized detail-page fetch."""
        try:
            soup = self._detail_soup(url)
            if soup is None:
                return None, None
            for p in soup.find_all("p"):
                text = p.get_text(" ", strip=True)
                match = _VENUE_RE.search(text)
                if match:
                    return match.group(1), text
        except Exception:
            pass
        return None, None

    def _scrape_prose_fee(self, url: str) -> Optional[float]:
        """Fee from a detail page's free-text description, keyed to
        registration/entry wording. Returns None on any failure. Uses
        the memoized detail-page fetch."""
        try:
            soup = self._detail_soup(url)
            if soup is None:
                return None
            match = _PROSE_FEE_RE.search(soup.get_text(" ", strip=True))
            if match:
                return float(match.group(1).replace(",", ""))
        except Exception:
            pass
        return None

    def _scrape_subprogram_detail(
        self, url: str, program_title: str = "", soup=None, li=None, base_description: Optional[str] = None,
    ) -> list[Event]:
        """Parse a class detail page that lists individual dated sessions
        as div.program-row rows.

        Date → .program-name text before '@' (e.g. 'July 5th @ College Park').

        The .col-4 <em> elements are identified by content, not position:
        the time is the em matching a clock-time range ('2:00PM to 5:00PM'),
        the location is the last em that isn't the time and isn't the
        season date-range ('Jul 1 - Sep 30'). Some rows carry extra ems
        (e.g. a notes line), so fixed indexes mis-assign fields.

        Rows are walked alongside `header.program-cat-header` banners in
        document order (both matched in one pass, since the headers are
        siblings of the rows they group, not ancestors) so each row picks
        up whichever category header last appeared before it, e.g.
        "Women's Net Height" -> net_height="Women's".
        """
        events: list[Event] = []
        year = datetime.now().year
        if soup is None:
            soup = fetch_static(url)
        # Rows that carry no time or venue of their own inherit the list
        # page entry's (when the caller passed it).
        li_start, li_end = leagueapps.parse_time_range(li) if li is not None else (None, None)
        li_loc_el = li.select_one("dd.program-list-location a") if li is not None else None
        li_location = li_loc_el.get_text(strip=True) if li_loc_el else None

        # Session rows are titled by date ("July 5th @ College Park"), so
        # the gym type comes from the parent program's title instead
        # ("Open Gym - Summer Series" -> Open Gym; "Skills Training
        # Workout" -> Clinics/Training).
        gym_type = infer_gym_type(program_title) if program_title else None

        category_net_height: Optional[str] = None
        for el in soup.find_all(class_=lambda c: c and ("program-cat-header" in c or "program-row" in c)):
            classes = el.get("class") or []
            if "program-cat-header" in classes:
                cat_name_el = el.select_one(".program-cat-name")
                category_text = cat_name_el.get_text(strip=True) if cat_name_el else ""
                category_net_height = infer_net_heights(category_text)
                continue

            row = el
            name_el = row.select_one(".program-name")
            if not name_el:
                continue

            raw_name = name_el.get_text(strip=True)
            date_text = raw_name.split("@")[0].strip()
            # Bundle/summary rows like "All July Sessions @ College Park"
            # have no day number; fuzzy parsing would fill in TODAY's day
            # and invent a phantom event dated whenever the scraper ran.
            if not re.search(r"\d", date_text):
                continue
            em_texts = [em.get_text(strip=True) for em in row.select(".col-4 em")]
            # The row's own ISO date says which year the session is in.
            iso = next((m for m in map(_ISO_DATE_RE.search, em_texts) if m), None)
            row_year = int(iso.group(1)) if iso else year
            try:
                event_date = dateparser.parse(f"{date_text} {row_year}", fuzzy=True)
            except (ValueError, OverflowError):
                continue
            if event_date is None:
                continue
            if event_date.date() < date.today():
                # The classes page leaves finished session rows up for a
                # while instead of archiving them promptly, and with no
                # year in the markup ("July 5th @ College Park") a
                # cross-year roll-forward would turn an already-finished
                # session into a phantom one a year out, re-appearing on
                # every run instead of just quietly dropping out once the
                # site actually removes the row.
                continue

            time_text = next((t for t in em_texts if _TIME_RANGE_RE.search(t)), "")
            location_candidates = [
                t for t in em_texts
                if t and t != time_text and not _DATE_RANGE_HINT_RE.search(t) and not _ISO_DATE_RE.search(t)
            ]
            location = location_candidates[-1] if location_candidates else li_location

            price = None
            fee_el = row.select_one(".col-price .program-fee-amount")
            if fee_el:
                try:
                    price = float(fee_el.get_text(strip=True).replace(",", ""))
                except ValueError:
                    pass

            # Instructor column: the non-price .col-2 in the details grid
            instructor = None
            instructor_el = row.select_one(".program-details .col-2:not(.col-price) em")
            if instructor_el:
                name = instructor_el.get_text(strip=True)
                if name and name.upper() != "TBD":
                    instructor = f"Instructor: {name}"

            start_time, end_time = _parse_time_range(time_text) if time_text else (li_start, li_end)

            # Skill level shown beside the season ("Novice" / "Fall 2026"):
            # the .col-3 text that isn't the season label (those have a year).
            level = next(
                (t for t in (em.get_text(strip=True) for em in row.select(".program-details .col-3 em"))
                 if t and not re.search(r"\d{4}", t)),
                None,
            )
            description = "\n\n".join(b for b in (base_description, f"Level: {level}" if level else None, instructor) if b) or None

            events.append(
                Event(
                    club=self.club_name,
                    # Date-named rows ("December 13") are all the same class.
                    title=raw_name if "@" in raw_name or not program_title else program_title,
                    start=datetime.combine(event_date.date(), start_time) if start_time else event_date,
                    end=datetime.combine(event_date.date(), end_time) if end_time else None,
                    location=location,
                    description=description,
                    url=url,
                    price=price,
                    gym_type=gym_type,
                    net_height=category_net_height,
                )
            )

        return events
