"""Shared CalendarWiz JSON fetch (Goldenrod Community Park, Meadow Woods).

CalendarWiz intermittently answers with a holding page
(`<meta http-equiv="refresh" content="15">...`) instead of JSON. Waiting
out the refresh and asking again usually works; if every attempt gets
the holding page, raise so the run log shows what came back.
"""

import time

import requests

API_URL = "https://www.calendarwiz.com/cwapi.php"


def fetch_json(params: dict, attempts: int = 3, wait: float = 16) -> dict:
    for attempt in range(attempts):
        response = requests.get(API_URL, params=params, timeout=30)
        response.raise_for_status()
        try:
            return response.json()
        except ValueError as exc:
            if attempt == attempts - 1:
                snippet = response.text[:200].replace("\n", " ")
                raise RuntimeError(f"cwapi returned non-JSON: {snippet!r}") from exc
            time.sleep(wait)
