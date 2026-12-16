"""Merges a fresh fetch into the labelled notices file.

Usage:  python merge_notices.py data/warsaw_notices.csv data/warsaw_notices_labelled.csv

Notices already in the labelled file keep their labels (works_location,
precision, place_type) and get the fetched values of every other field, so
a changed bid deadline replaces the old one. New notices are added with
empty labels. Every changed field is printed. Requires only Python 3.9+.
"""
import csv
import sys

LABELS = ("works_location", "precision", "place_type")


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def main():
    fetched_path, labelled_path = sys.argv[1:3]
    labelled = {r["notice_number"]: r for r in read(labelled_path)}
    fields = list(next(iter(labelled.values())).keys())

    added = changed = 0
    for row in read(fetched_path):
        old = labelled.get(row["notice_number"])
        if old is None:
            labelled[row["notice_number"]] = {f: row.get(f, "") for f in fields}
            added += 1
            print(f"NEW      {row['notice_number']}  {row['title'][:70]}")
            continue
        for f in fields:
            if f not in LABELS and old[f] != row[f]:
                print(f"CHANGED  {row['notice_number']}  {f}: {old[f][:40]!r} -> {row[f][:40]!r}")
                old[f] = row[f]
                changed += 1

    rows = sorted(labelled.values(), key=lambda r: (r["published"], r["notice_number"]))
    with open(labelled_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{added} new notices, {changed} changed fields, {len(rows)} in {labelled_path}")


if __name__ == "__main__":
    main()
