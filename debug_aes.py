import collections
from scraper.adapters import aes
def q(filt, top=100):
    r = aes._get("/events", **{"$filter": filt, "$orderby": "startDate asc", "$top": top, "$skip": 0, "$count": "true"})
    return r
for label, f in [
    ("ADULT upcoming, all states", "isPastEvent eq false and eventType/eventMetaType/description eq 'Adult Volleyball'"),
    ("ADULT upcoming, FL", "isPastEvent eq false and eventType/eventMetaType/description eq 'Adult Volleyball' and address/state/abbreviation eq 'FL'"),
    ("ADULT past, FL", "isPastEvent eq true and eventType/eventMetaType/description eq 'Adult Volleyball' and address/state/abbreviation eq 'FL'"),
]:
    try:
        r = q(f); v = r["value"]
        print(f"{label}: count={r.get('@odata.count')} returned={len(v)}")
        print("   isAdult values:", collections.Counter(i["eventType"]["eventMetaType"]["isAdult"] for i in v))
        print("   affiliations:", collections.Counter(i["affiliation"]["description"] for i in v), "| states:", collections.Counter(i["address"]["state"]["abbreviation"] for i in v).most_common(6))
        for i in v[:4]: print("    ", i["eventId"], i["startDate"][:10], i["name"], "|", i["locationName"], "|", i["address"]["city"], i["address"]["state"]["abbreviation"], "|", aes.AESAdapter._min_division_fee(i["eventId"]))
    except Exception as e:
        print(label, "ERR", str(e)[:300])
