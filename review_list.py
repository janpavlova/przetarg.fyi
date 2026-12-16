"""Keeps a list of notices that give no usable location, for manual review.

Usage:  python review_list.py data/warsaw_notices_labelled.csv

Writes review/missing_location.csv with every notice whose precision is
`unknown`: the location is probably only in the attachments, which the API
does not provide. The `user_note` column survives rewrites, and a notice with
a note stays listed after it is relabelled, so no note is lost.
Only public fields are written, so the file can be committed.
Requires only Python 3.9+.
"""
import csv
import os
import sys

OUTPUT_FILE = "review/missing_location.csv"
COLUMNS = ["notice_number", "published", "bid_deadline", "authority", "title",
           "link", "precision", "user_note"]


def main():
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        notices = {r["notice_number"]: r for r in csv.DictReader(f, delimiter=";")}

    notes = {}
    if os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, encoding="utf-8-sig") as f:
            notes = {r["notice_number"]: r["user_note"]
                     for r in csv.DictReader(f, delimiter=";") if r["user_note"]}

    listed = [n for n in notices.values()
              if n["precision"] == "unknown" or n["notice_number"] in notes]
    rows = [{**{c: n.get(c, "") for c in COLUMNS}, "user_note": notes.get(n["notice_number"], "")}
            for n in sorted(listed, key=lambda n: (n["published"], n["notice_number"]))]

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    unreviewed = sum(not r["user_note"] for r in rows)
    print(f"{len(rows)} notices in {OUTPUT_FILE}, {unreviewed} without a note")


if __name__ == "__main__":
    main()
