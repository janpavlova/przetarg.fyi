"""Extracts addresses (street + number) from notice titles and descriptions
and measures how well it does.

Usage:  python extract_addresses.py data/warsaw_notices_labelled.csv

The reference is the hand-labelled `works_location` and `precision` columns.
The rules were written against these same 100 notices, so the score is inflated.
Requires only Python 3.9+.

The notices are in Polish, so the patterns match Polish words:
ul./ulicy = street, al. = avenue, pl./placu = square, rynek = market square,
lok./lokal/m. = flat, gen. = General.
"""
import csv
import re
import sys

WORD = r"[A-ZĄĆĘŁŃÓŚŹŻ][\wąćęłńóśźż]+"
NUMBER = r"(\d+[A-Za-z]?(?:/\d+[A-Za-z]?)?)"

# "ul. Hożej 74", "Placu Trzech Krzyży 3/5", "ul. gen. W. Andersa 5"
WITH_PREFIX = re.compile(
    r"(?i:\b(?:ul\.?|ulicy|al\.|pl\.|placu|rynek))\s*"
    r"((?:(?:[A-Z]|gen)\.\s*)*[„”\"A-ZĄĆĘŁŃÓŚŹŻ][^,;:()\d]{2,40}?)\s+"
    + NUMBER + r"(?![\w.]*\d)"
)
# "Mokotowska 65 m. 4" (no "ul.", but followed by a flat number)
WITH_FLAT = re.compile(
    r"\b((?:[A-Z]\. )?" + WORD + r"(?: " + WORD + r"){0,2}) "
    + NUMBER + r" (?:lok\.|lokal|m\.?) ?\d"
)


def extract(text):
    """Returns (street, number) pairs as written in the notice, e.g. ("Hożej", "74")."""
    text = re.sub(r"\s+", " ", text)
    result = []
    for pattern in (WITH_PREFIX, WITH_FLAT):
        for pair in pattern.findall(text):
            if pair not in result:
                result.append(pair)
    return result


def match_key(street, number):
    """Comparison key that survives inflection: "Hoża"/"Hożej" -> ("hoż", "74")."""
    return street.split()[-1].strip("„”\"")[:3].lower(), number.lower()


def reference_keys(location):
    keys = set()
    for point in re.sub(r" \(.*?\)", "", location).split("; "):
        m = re.match(r"(.+) (\d\S*)$", point)
        if point.startswith("parcel") or not m:
            keys.add((point, "?"))          # land parcel / junction
        else:
            keys.add(match_key(m[1], m[2]))
    return keys


def main():
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    complete = total = 0
    for row in rows:
        found = {match_key(*p) for p in extract(row["title"] + " | " + row["description"])}
        if row["precision"] == "address":
            total += 1
            missing = reference_keys(row["works_location"]) - found
            complete += not missing
            if missing:
                print(f"MISSED  {row['notice_number']}: {sorted(missing)}")
        elif found:
            print(f"FALSE   {row['notice_number']} [{row['precision']}]: {sorted(found)}")
    print(f"\nAll addresses found: {complete} of {total} notices")


if __name__ == "__main__":
    main()
