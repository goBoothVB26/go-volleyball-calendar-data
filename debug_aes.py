from scraper.fetch import fetch_static
from scraper.adapters.bighouse import BigHouseOpenGymAdapter
NEW = "https://www.bighouseusa.com/store/p233/BigHouseAdultVolleyball_OpenGym.html"
OLD = "https://www.bighouseusa.com/store/p228/Big_House_Volleyball_Open_Gym_-_Pick_Your_Date.html"
for u in (NEW, OLD):
    print("=" * 80, "\n", u)
    try:
        s = fetch_static(u)
    except Exception as e:
        print("FETCH ERROR:", str(e)[:200]); continue
    print("title:", s.title.get_text(strip=True) if s.title else None)
    groups = s.select("div[data-modifier-name]")
    print("modifier groups:", [g.get("data-modifier-name") for g in groups])
    d = s.select_one('div[data-modifier-name="Date"]')
    print("Date group:", bool(d))
    if d:
        for c in d.select('input[type="checkbox"]'):
            print("   ", repr(c.get("name")), "price", c.get("data-price"), "value", c.get("value"))
    else:
        print("--- body text ---"); print(s.get_text("\n", strip=True)[:2500])
        print("--- inputs ---")
        for i in s.select("input, select")[:30]: print("   ", i.name, dict(i.attrs))
a = BigHouseOpenGymAdapter(); a.schedule_url = NEW
try:
    ev = a._scrape_open_gym()
    print("ADAPTER w/ NEW URL:", len(ev), "events")
    for e in ev[:25]: print("  ", e.start, e.end, e.title, e.price, e.url)
except Exception as e:
    print("ADAPTER ERROR", repr(e)[:300])
