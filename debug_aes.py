import json, requests
from scraper import fetch
B = "https://www.advancedeventsystems.com/api/landing"
H = {"User-Agent": "Mozilla/5.0 (compatible; calendar-data-bot)", "Accept": "application/json"}

def ev(filt, top=3, skip=0):
    r = requests.get(B + "/events", params={"$filter": filt, "$orderby": "startDate asc,name asc,eventId asc,eventSchedulerId asc",
                                            "$top": str(top), "$skip": str(skip), "$count": "true"}, headers=H, timeout=40)
    return r

cands = [
    "isPastEvent eq false and address/state/abbreviation eq 'FL'",
    "isPastEvent eq false and address/state/abbreviation eq 'FL' and eventType/eventMetaType/isAdult eq true",
    "isPastEvent eq false and address/state/abbreviation eq 'FL' and eventType/eventMetaType/isAdult eq true and affiliation/isUSAV eq true",
    "isPastEvent eq false and address/state/abbreviation eq 'FL' and eventType/eventMetaType/isAdult eq true and affiliation/eventAffiliationId eq 250004",
]
good = None
for c in cands:
    r = ev(c, top=100)
    print("FILTER:", c, "->", r.status_code)
    if r.status_code == 200:
        j = r.json(); print("  count:", j.get("@odata.count"), "returned:", len(j["value"]))
        good = (c, j)
    else:
        print("  ", r.text[:300])
if good:
    c, j = good
    for e in j["value"][:100]:
        print(" ", e["eventId"], e["startDate"][:10], e["endDate"][:10], "|", e["name"], "|", e["locationName"], "|",
              e["address"]["city"], e["address"]["state"]["abbreviation"], "|", e["eventType"]["eventMetaType"]["description"], "/", e["eventType"]["description"],
              "|", e["affiliation"]["description"], "|", [g["displayName"] for g in e["genderClassTypes"]], "|", e["age"])
    first = j["value"][0]["eventId"]
    # detail page: which JSON calls carry the division fees?
    page = fetch.new_page(); calls = []
    def on(r):
        if "json" in r.headers.get("content-type", "") and "advancedeventsystems" in r.url and r.request.resource_type in ("xhr", "fetch"):
            try: b = r.text()
            except Exception: b = ""
            calls.append((r.status, r.url, len(b), b[:700].replace("\n", " ")))
    page.on("response", on)
    page.goto(f"https://www.advancedeventsystems.com/events/{first}", timeout=45000, wait_until="networkidle"); page.wait_for_timeout(4000)
    print("DETAIL", first, page.url, page.title()); print(page.inner_text("body")[:1800])
    for cl in calls: print("  CALL", cl)
    page.close()
fetch.shutdown()
