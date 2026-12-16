"""Extracts addresses (street + number) from notice titles and descriptions
and measures how well it does.

Usage:  python extract_addresses.py data/warsaw_notices_labelled.csv

The reference is the hand-labelled `works_location` and `precision` columns.
Street names are compared as official names from the Warsaw street register
(geocode.register_streets, which undoes inflection with inflection.py).
The rules were written against these same 100 notices, so the score is inflated.
Requires only Python 3.9+.

The notices are in Polish, so the patterns match Polish words:
ul./ulicy = street, al. = avenue, pl./placu = square, rynek = market square,
lok./lokal/m. = flat, gen. = General.
"""
import csv
import re
import sys

from geocode import register_streets

WORD = r"[A-ZĄĆĘŁŃÓŚŹŻ][\wąćęłńóśźż]+"
# Streets named after a date keep the day: "11 Listopada", "3 Maja"
MONTHS = ("Stycznia|Lutego|Marca|Kwietnia|Maja|Czerwca|Lipca|Sierpnia|Września|"
          "Października|Listopada|Grudnia")
DATE = r"(?:\d{1,2} (?=(?:" + MONTHS + r")\b))?"
NUMBER = r"(\d+[A-Za-z]?(?:/\d+[A-Za-z]?)?)"

# "ul. Hożej 74", "Placu Trzech Krzyży 3/5", "ul. gen. W. Andersa 5"
WITH_PREFIX = re.compile(
    r"(?i:\b(?:ul\.?|ulicy|al\.|pl\.|placu|rynek))\s*"
    r"(" + DATE + r"(?:(?:[A-Z]|gen)\.\s*)*[„”\"A-ZĄĆĘŁŃÓŚŹŻ][^,;:()\d]{2,40}?)\s+"
    + NUMBER + r"(?![\w.]*\d)"
)
# "Mokotowska 65 m. 4" (no "ul.", but followed by a flat number)
WITH_FLAT = re.compile(
    r"(?<!\d )\b(" + DATE + r"(?:[A-Z]\. )?" + WORD + r"(?: " + WORD + r"){0,2}) "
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
    """Comparison key that survives inflection: the official street name, e.g.
    "Hożej", "74" -> ("ulica Hoża", "74"). A name that matches no street or
    several streets keeps its written form, marked "?", so it never matches."""
    names = register_streets(street)
    return (names[0] if len(names) == 1 else "?" + street), number.lower()


def reference_keys(location):
    keys = set()
    for point in re.sub(r" \(.*?\)", "", location).split("; "):
        m = re.match(r"(.+?) (\d\S*)(?: m\. .+)?$", point)   # "Starzyńskiego 12 m. 9"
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
