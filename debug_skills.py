from scraper.fetch import fetch_static
BASE = "https://goadultsportsleague.leagueapps.com"
lst = fetch_static(BASE + "/classes?ngmp_2023_iframe_transition=1")
for li in lst.select('li[id^="baseevent-"]'):
    if "skills" in li.get_text(" ", strip=True).lower():
        print("=== LIST LI ===")
        print(li.prettify()[:5000])
d = fetch_static(BASE + "/classes/5225072-skills-training-workout?ngmp_2023_iframe_transition=1")
print("=== DETAIL: div.mod summary ===")
for el in d.select("div.mod"):
    t = el.get_text(" ", strip=True)
    print(len(t), el.get("class"), "|", t[:200].replace("\n", " "))
print("=== DETAIL: program-cat-header / program-row count ===",
      len(d.select(".program-cat-header")), len(d.select(".program-row")))
for el in d.select(".program-cat-header")[:3]:
    print("--- CAT HEADER ---"); print(el.prettify()[:1500])
for el in d.select(".program-row")[:4]:
    print("--- ROW ---"); print(el.prettify()[:3500])
print("=== DETAIL: text outside the table (h1/h2/p) ===")
for el in d.select("h1, h2, h3, p"):
    t = el.get_text(" ", strip=True)
    if t: print(el.name, "|", t[:300])
