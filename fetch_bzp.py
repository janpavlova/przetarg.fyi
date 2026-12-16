"""Fetches construction works notices from BZP and saves them to a CSV file.

BZP (Biuletyn Zamówień Publicznych) is Poland's public procurement bulletin.

Usage:  python fetch_bzp.py
Requires only Python 3.9+ (no extra libraries).

Writes two files:
- data/warsaw_notices.csv: one row per notice with the main fields
- data/notices.jsonl: everything the API returns for each notice, plus every
  field of the notice text parsed into {no, label, value} and the full text.
  Later steps can use it without fetching again.
Both stay out of git: the notice text contains officials' contact details.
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
DATE_TO = "2026-12-16"
CITY = "Warszawa"        # where the AUTHORITY is based, not the works (API needs the Polish name)
MAX_NOTICES = 500        # how many notices to fetch, oldest first
OUTPUT_FILE = "data/warsaw_notices.csv"
ARCHIVE_FILE = "data/notices.jsonl"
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


def clean(fragment):
    """HTML fragment -> plain text, keeping line breaks."""
    text = re.sub(r"<br\s*/?>|</p>", "\n", fragment)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def parse_fields(notice_html):
    """Splits the notice text into fields. Each field is a heading such as
    "8.1.) Termin składania ofert:" with its value either in the heading's
    <span> or in the paragraphs after it. Section headings get an empty "no"."""
    body = notice_html or ""
    body = body[body.find("<main>"):body.find("</main>")]
    body = re.sub(r"(?s)<style.*?</style>|<!--.*?-->", "", body)
    fields = []
    for part in re.split(r"(?=<h[23][ >])", body):
        m = re.match(r"<h([23])[^>]*>(.*?)</h\1>(.*)", part, re.S)
        if not m:
            continue
        head, rest = m[2], m[3]
        span = re.search(r"<span[^>]*>(.*)</span>", head, re.S)
        heading = clean(re.sub(r"<span.*", "", head, flags=re.S))
        number = re.match(r"(\d+(?:\.\d+)*)\.?\)?\s*", heading)
        fields.append({
            "no": number[1] if number else "",
            "label": heading[number.end():] if number else heading,
            "value": "\n".join(filter(None, [clean(span[1]) if span else "", clean(rest)])),
        })
    return fields


def values(fields, number):
    """All values of a field; parts of a notice repeat fields such as 4.2.2."""
    return [f["value"] for f in fields if f["no"] == number and f["value"]]


def joined(fields, number, separator=" | "):
    return separator.join(dict.fromkeys(values(fields, number)))   # unique, in order


def main():
    rows, archive, seen, after_id = [], [], set(), None
    while len(rows) < MAX_NOTICES:
        page = fetch_page(after_id)
        new = [n for n in page if n["objectId"] not in seen]
        if not new:
            break
        for n in new:
            seen.add(n["objectId"])
            fields = parse_fields(n.get("htmlBody"))
            # The API's submittingOffersDate is the current deadline: extensions
            # come as separate change notices, and the API applies them. Field
            # 8.1 in the text keeps the original one. Procedures such as an
            # innovation partnership (art. 297) have only 8.9, the deadline for
            # requests to participate, and submittingOffersDate is then empty.
            deadline_text = joined(fields, "8.1") or joined(fields, "8.9")
            rows.append({
                "notice_number": n["bzpNumber"],
                "published": n["publicationDate"][:10],
                "title": n["orderObject"],
                "authority": n["organizationName"],
                "bid_deadline": (n.get("submittingOffersDate") or "")[:10]
                                or deadline_text[:10],
                "cpv": n["cpvCode"],
                "description": re.sub(r"\s+", " ", " | ".join(values(fields, "4.2.2"))),
                "link": "https://ezamowienia.gov.pl/mo-client-board/bzp/"
                        "notice-details/id/" + n["objectId"],
                "notice_version": n["noticeNumber"].rsplit("/", 1)[-1],
                "original_deadline": deadline_text,   # local time, as written
                "procedure": joined(fields, "2.16"),
                "reference_number": joined(fields, "4.1.2"),
                "in_parts": joined(fields, "4.1.4"),
                "cpv_additional": joined(fields, "4.2.7", "\n"),
                "duration": joined(fields, "4.2.10"),
                "below_eu_threshold": n.get("isTenderAmountBelowEU"),
                "authority_street": joined(fields, "1.5.1"),
                "authority_city": joined(fields, "1.5.2"),
                "other_info": "\n".join(f["value"] for f in fields
                                        if f["label"].startswith("SEKCJA IX") and f["value"]),
                "works_location": "",  # to be filled in
                "precision": "",       # see HANDOFF.md for allowed values
                "place_type": "",      # see HANDOFF.md for allowed values
            })
            archive.append({
                "notice_number": n["bzpNumber"],
                "api": {k: v for k, v in n.items() if k != "htmlBody"},
                "fields": fields,
                "text": "\n".join(
                    " ".join(filter(None, [f["no"] and f["no"] + ")", f["label"], f["value"]]))
                    for f in fields
                ),
                "html": n.get("htmlBody"),
            })
        after_id = page[-1]["objectId"]
        print(f"Fetched {len(rows)}")
        if len(page) < PAGE_SIZE:
            break
        time.sleep(DELAY)

    rows, archive = rows[:MAX_NOTICES], archive[:MAX_NOTICES]
    if not rows:
        print("No results. Check the dates and the city.")
        return
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        for record in archive:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Saved {len(rows)} notices to {OUTPUT_FILE} and {ARCHIVE_FILE}")


if __name__ == "__main__":
    main()
