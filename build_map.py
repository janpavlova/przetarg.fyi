"""Builds the data file for the map page from the notices and geocoded places.

Usage:  python build_map.py data/warsaw_notices_labelled.csv

Reads data/geocoded_points.csv and data/geocoded_shapes.json (from
geocode.py) and writes site/data.js, which site/index.html loads. Open
site/index.html in a browser to view the map. Requires only Python 3.9+.

Only the fields shown on the page are written: the notice descriptions stay
out, because they can contain officials' names and contact details.

A notice published again (a re-tender, or the same notice twice) is shown
once, as its newest version; the older ones are listed in its details.
"""
import csv
import difflib
import json
import re
import sys
from collections import defaultdict
from datetime import date

POINTS_FILE = "data/geocoded_points.csv"
SHAPES_FILE = "data/geocoded_shapes.json"
OUTPUT_FILE = "site/data.js"
DATA_FETCHED = "2026-12-16"   # when fetch_bzp.py was run; update after each fetch


def is_approximate(point):
    """True when the pin marks an area or a stand-in for the exact place."""
    return (
        point["kind"] == "parcel"                      # centre of the parcel
        or point["service"] == "nominatim"             # a whole site, not a building
        or "not in register" in point["note"]          # "3/5" placed at "3"
        or point["note"] == "main building and branch"
    )


def place_label(point):
    """"Starzyńskiego 12 m. 9" -> "Starzyńskiego 12, flat 9"; another city's name goes first."""
    address, _, flat = point["location"].partition(" m. ")
    if flat:   # "64 i 64A" is one flat with two numbers
        address += f", flats {flat.replace(' i ', ' and ')}" if " i " in flat else f", flat {flat}"
    return address if point["city"] == "Warszawa" else f"{point['city']}, {address}"


def latlngs(coordinates):
    """GeoJSON [lon, lat] pairs, at any depth, -> Leaflet [lat, lon] pairs."""
    if isinstance(coordinates[0], (int, float)):
        return [coordinates[1], coordinates[0]]
    return [latlngs(c) for c in coordinates]


def same_title(a, b):
    """Titles that differ only in small edits ("lokal 12" / "lokal nr 12.")."""
    words = lambda n: " ".join(re.findall(r"\w+", n["title"].casefold()))
    return difflib.SequenceMatcher(None, words(a), words(b)).ratio() >= 0.9


def duplicate_groups(notices):
    """Groups notices that are the same tender published more than once: the
    same authority and works location, nearly the same title, and either the
    same case reference or a different publication day. Notices from one day
    with different references are separate tenders (Ochota published two
    batches of flats under one title). Each group is sorted oldest first."""
    by_place = defaultdict(list)
    for n in notices:
        by_place[(n["authority"].casefold(), n["works_location"])].append(n)
    groups = []
    for same_place in by_place.values():
        place_groups = []
        for n in sorted(same_place, key=lambda n: (n["published"], n["notice_number"])):
            group = next((g for g in place_groups if any(
                same_title(n, e) and (n["reference_number"] == e["reference_number"]
                                      or n["published"] != e["published"])
                for e in g)), None)
            if group:
                group.append(n)
            else:
                place_groups.append([n])
        groups += place_groups
    return groups


def main():
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        notices = list(csv.DictReader(f, delimiter=";"))
    with open(POINTS_FILE, encoding="utf-8-sig") as f:
        points = defaultdict(list)
        for p in csv.DictReader(f, delimiter=";"):
            points[p["notice_number"]].append(p)
    with open(SHAPES_FILE, encoding="utf-8") as f:
        shapes_by_notice = defaultdict(list)
        for s in json.load(f):
            shapes_by_notice[s["notice_number"]].append(s)

    in_warsaw = [n for n in notices if n["precision"] != "outside_warsaw"]
    # several notices can share one street or district, so each shape is written once
    shapes = {}
    result = []
    for group in duplicate_groups(in_warsaw):
        n = group[-1]                  # the newest version
        notice_shapes = []
        for s in shapes_by_notice[n["notice_number"]]:
            if s["status"] != "found":
                continue
            key = f"{s['kind']}:{s['matched']}"
            area = s["geometry"]["type"] in ("Polygon", "MultiPolygon")
            shapes[key] = {"area": area, "latlngs": latlngs(s["geometry"]["coordinates"])}
            notice_shapes.append({"key": key, "label": s["location"], "kind": s["kind"]})
        result.append({
            "number": n["notice_number"],
            "title": n["title"],
            "authority": n["authority"],
            "published": n["published"],
            "deadline": n["bid_deadline"],
            "link": n["link"],
            "precision": n["precision"],
            # a place can have two types, e.g. student dorms: "residential; institutional"
            "placeTypes": n["place_type"].split("; "),
            "location": n["works_location"],
            "points": [
                {
                    "lat": float(p["lat"]),
                    "lon": float(p["lon"]),
                    "label": place_label(p),
                    "approximate": is_approximate(p),
                    "inWarsaw": p["city"] == "Warszawa",
                }
                # a joint project with another town: the Warsaw places come first
                for p in sorted(points[n["notice_number"]], key=lambda p: p["city"] != "Warszawa")
                if p["status"] == "found"
            ],
            "shapes": notice_shapes,
            "earlier": [
                {"number": e["notice_number"], "link": e["link"],
                 "published": e["published"], "deadline": e["bid_deadline"]}
                for e in reversed(group[:-1])
            ],
        })

    data = {
        "fetched": DATA_FETCHED,
        "built": date.today().isoformat(),
        "publishedFrom": min(n["published"] for n in notices),
        "publishedTo": max(n["published"] for n in notices),
        "outsideWarsaw": len(notices) - len(in_warsaw),
        "republished": len(in_warsaw) - len(result),
        "shapes": shapes,
        "notices": result,
    }
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("// Generated by build_map.py, do not edit.\n")
        f.write("window.PRZETARG_DATA = ")
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write(";\n")

    pinned = sum(bool(n["points"]) for n in result)
    drawn = sum(bool(n["shapes"]) and not n["points"] for n in result)
    unmapped = len(result) - pinned - drawn
    print(f"{pinned} notices with pins, {drawn} with a street or district, {unmapped} in the "
          f"list only, {data['republished']} older versions merged, saved to {OUTPUT_FILE}")
    for n in result:
        if n["earlier"]:
            print(f"  {n['number']} also published as "
                  + ", ".join(e["number"] for e in n["earlier"]))


if __name__ == "__main__":
    main()
