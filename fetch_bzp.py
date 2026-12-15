"""Fetches construction works notices from BZP and saves them to a CSV file.

BZP (Biuletyn Zamówień Publicznych) is Poland's public procurement bulletin.

Usage:  python fetch_bzp.py
Requires only Python 3.9+ (no extra libraries).
"""
import csv
import html
import json
import re
import time
import urllib.parse
import urllib.request

# --- Settings -------------------------------------------------------------
DATE_FROM = "2026-11-01"
DATE_TO = "2026-12-14"
CITY = "Warszawa"        # where the AUTHORITY is based, not the works (API needs the Polish name)
MAX_NOTICES = 100        # how many notices to fetch, oldest first
OUTPUT_FILE = "warsaw_notices.csv"
USER_AGENT = "przetarg-fyi/0.1 (+https://github.com/janpavlova/przetarg.fyi)"
# --------------------------------------------------------------------------

API = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"
PAGE_SIZE = 50           # records per request
DELAY = 2.5              # seconds; the API allows 30 requests per minute


def fetch_page(after_id=None):
    params = {
        "NoticeType": "ContractNotice",
        "OrderType": "Works",
        "OrganizationCity": CITY,
        "PublicationDateFrom": DATE_FROM,
        "PublicationDateTo": DATE_TO,
        "PageSize": PAGE_SIZE,
    }
    if after_id:
        params["SearchAfter"] = after_id
    url = API + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def extract_description(notice_html):
    """Extracts every field 4.2.2 (short description) from the notice text."""
    parts = re.findall(
        r"4\.2\.2\.\)[^<]*</h3>(.*?)<h3", notice_html or "", flags=re.S
    )
    text = " | ".join(re.sub(r"<[^>]+>", " ", p) for p in parts)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def main():
    rows, seen, after_id = [], set(), None
    while len(rows) < MAX_NOTICES:
        page = fetch_page(after_id)
        new = [n for n in page if n["objectId"] not in seen]
        if not new:
            break
        for n in new:
            seen.add(n["objectId"])
            rows.append({
                "notice_number": n["bzpNumber"],
                "published": n["publicationDate"][:10],
                "title": n["orderObject"],
                "authority": n["organizationName"],
                "bid_deadline": (n.get("submittingOffersDate") or "")[:10],
                "cpv": n["cpvCode"],
                "description": extract_description(n.get("htmlBody")),
                "link": "https://ezamowienia.gov.pl/mo-client-board/bzp/"
                        "notice-details/id/" + n["objectId"],
                "works_location": "",  # to be filled in
                "precision": "",       # see HANDOFF.md for allowed values
                "place_type": "",      # see HANDOFF.md for allowed values
            })
        after_id = page[-1]["objectId"]
        print(f"Fetched {len(rows)}")
        if len(page) < PAGE_SIZE:
            break
        time.sleep(DELAY)

    rows = rows[:MAX_NOTICES]
    if not rows:
        print("No results. Check the dates and the city.")
        return
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} notices to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
