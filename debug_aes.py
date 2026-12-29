import requests
from scraper.adapters import aes
ev = aes.AESAdapter().scrape()
print("LIVE ADAPTER RESULT:", len(ev), "events")
for e in ev[:10]: print("  ", e.start.date(), e.end.date(), e.title, "|", e.location, "|", e.price, "|", e.url)
# sanity: does the isAdult/USAV path find real adult events elsewhere (all states)?
r = aes._get("/events", **{"$filter": "isPastEvent eq false", "$orderby": "startDate asc", "$top": 100, "$skip": 600})
adult = [i for i in r["value"] if (i["eventType"]["eventMetaType"] or {}).get("isAdult")]
print("adult in sample of", len(r["value"]), ":", len(adult))
for i in adult[:5]:
    print("  ", i["eventId"], i["name"], "|", i["address"]["state"]["abbreviation"], "|", i["affiliation"]["description"], "|", aes.AESAdapter._min_division_fee(i["eventId"]))
