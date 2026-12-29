import json
from scraper import fetch

URLS = [
    "https://www.advancedeventsystems.com/events",
    "https://www.advancedeventsystems.com",
    "https://www.advancedeventsystems.com/public-site/legacy",
]
OLD_SELECTORS = ['[data-test-id="filter-dropdown-affiliation"]', "a.aes-card", ".public-event-card-title"]

for url in URLS:
    print("\n" + "=" * 100 + f"\nGOTO {url}")
    page = fetch.new_page()
    api = []

    def on_response(r):
        ct = r.headers.get("content-type", "")
        if "json" in ct and r.request.resource_type in ("xhr", "fetch"):
            try:
                body = r.text()
            except Exception:
                body = ""
            api.append((r.status, r.request.method, r.url, len(body), body[:400].replace("\n", " ")))

    page.on("response", on_response)
    try:
        page.goto(url, timeout=45000, wait_until="networkidle")
    except Exception as e:
        print("goto problem:", str(e)[:200])
    page.wait_for_timeout(4000)
    print("FINAL URL:", page.url, "| TITLE:", page.title())
    for sel in OLD_SELECTORS:
        print("  old selector", sel, "->", len(page.query_selector_all(sel)))
    print("--- BODY TEXT (first 2500) ---")
    print(page.inner_text("body")[:2500])
    links = page.eval_on_selector_all("a[href]", "els => els.map(e => [e.getAttribute('href'), (e.innerText||'').trim().slice(0,60)])")
    ev = [l for l in links if "/events/" in l[0] or "legacy" in l[0].lower()]
    print("--- links with /events/ or legacy (first 20 of", len(ev), ") ---")
    for l in ev[:20]: print("  ", l)
    print("--- form controls ---")
    for c in page.eval_on_selector_all("select, input, [role=combobox], button", "els => els.slice(0,40).map(e => e.tagName + ' ' + (e.getAttribute('data-test-id')||e.id||e.name||e.getAttribute('aria-label')||'') + ' | ' + (e.innerText||e.placeholder||'').trim().slice(0,50).replace(/\\n/g,' '))"):
        print("  ", c)
    print("--- JSON API calls (", len(api), ") ---")
    for a in api[:25]: print("  ", a)
    print("--- card-like first element html ---")
    html = page.content()
    print("html length:", len(html))
    page.close()
fetch.shutdown()
