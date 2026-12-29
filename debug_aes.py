import json, requests
B = "https://www.advancedeventsystems.com/api/landing"
H = {"User-Agent": "Mozilla/5.0 (compatible; calendar-data-bot)", "Accept": "application/json"}

def get(path, **params):
    r = requests.get(B + path, params=params, headers=H, timeout=40)
    print(f"GET {r.url}\n -> {r.status_code} {len(r.text)} bytes")
    return r

f = get("/events/filters")
print("FILTERS (full):"); print(f.text[:7000])

r = get("/events", **{"$filter": "isPastEvent eq false", "$orderby": "startDate asc,name asc,eventId asc,eventSchedulerId asc", "$top": "3", "$skip": "0", "$count": "true"})
d = r.json()
print("keys:", list(d.keys()), "count:", d.get("@odata.count"))
for e in d["value"][:3]:
    print(json.dumps(e, indent=1)[:2500]); print("-----")

# Try candidate server-side filters (affiliation USAV, Florida, adult volleyball)
cands = [
    "isPastEvent eq false and affiliations/any(a: a eq 250004)",
    "isPastEvent eq false and state eq 'FL'",
    "isPastEvent eq false and stateAbbreviation eq 'FL'",
    "isPastEvent eq false and contains(location,', FL')",
    "isPastEvent eq false and eventMetaTypeId eq 30001",
]
for c in cands:
    try:
        rr = get("/events", **{"$filter": c, "$top": "2", "$count": "true"})
        j = rr.json() if rr.status_code == 200 else {}
        print("  count:", j.get("@odata.count"), "| first:", (j.get("value") or [{}])[0].get("name"), "|", rr.text[:200] if rr.status_code != 200 else "")
    except Exception as ex:
        print("  ERR", str(ex)[:200])
