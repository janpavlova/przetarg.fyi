"""Geocodes the works locations of notices.

Usage:  python geocode.py data/warsaw_notices_labelled.csv

Notices with precision `address` or `site` get points: one row per point in
data/geocoded_points.csv. Notices with precision `street` get the street's
line and those with `district` the district's area, in
data/geocoded_shapes.json. Raw service responses are kept in
data/geocode_cache.json, so a rerun sends no repeated queries; the one
exception is the street register with geometries (3 MB), fetched once per run.
Requires only Python 3.9+.

Services, in order of preference:
- GUGiK UUG: addresses (official address register). When a street exists
  twice in the city, the match nearest the notice's other places is used;
  without other places the point is marked `ambiguous` and gets no pin.
- GUGiK ULDK: land parcels, and the check that a point lies in the right city
- Nominatim (OpenStreetMap): named sites without an address
- Overpass (OpenStreetMap): street junctions
- GUGiK UUG street register: street lines (the register's street axis)
- Nominatim (OpenStreetMap): district boundaries

A site that Nominatim cannot find by its label can be given an `address`
(looked up in UUG) or another `search` name (looked up in Nominatim) in
data/site_addresses.csv, together with the `source` of that information.
"""
import csv
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from inflection import base_forms

USER_AGENT = "przetarg-fyi/0.1 (+https://github.com/janpavlova/przetarg.fyi)"
CACHE_FILE = "data/geocode_cache.json"
SITE_ADDRESSES_FILE = "data/site_addresses.csv"
STREETS_FILE = "data/warsaw_streets.txt"
WARSAW_SIMC = "0918123"                       # Warsaw's identifier in TERYT
OUTPUT_FILE = "data/geocoded_points.csv"
SHAPES_FILE = "data/geocoded_shapes.json"

WARSAW_BBOX = (52.09, 20.85, 52.37, 21.28)   # south, west, north, east
DELAYS = {"uug": 0.5, "uldk": 0.5, "nominatim": 1.1, "overpass": 2.0}  # seconds

# Street type words in UUG names that the labels leave out
STREET_TYPES = {"ulica", "aleja", "al", "ul", "plac", "pl", "rondo", "skwer", "osiedle"}
# Abbreviations the notices use for street names, expanded before matching
STREET_ABBREVIATIONS = {"KEN": "Komisji Edukacji Narodowej"}

_cache = None
_last_call = {}
_street_register = None


# --- HTTP with cache --------------------------------------------------------

def fetch(service, url, params):
    """GETs url with params, or returns the cached response text."""
    global _cache
    if _cache is None:
        _cache = {}
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, encoding="utf-8") as f:
                _cache = json.load(f)
    full_url = url + "?" + urllib.parse.urlencode(params)
    if full_url in _cache:
        return _cache[full_url]

    text = fetch_uncached(service, url, params)
    _cache[full_url] = text
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(_cache, f, ensure_ascii=False, indent=0)
    return text


def fetch_uncached(service, url, params):
    """GETs url with params, keeping to the service's delay and retrying server errors."""
    full_url = url + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(full_url, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        wait = DELAYS[service] * 10 ** attempt - (time.time() - _last_call.get(service, 0))
        if wait > 0:
            time.sleep(wait)
        _last_call[service] = time.time()
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            # retry server errors and rate limiting, give up on anything else
            if attempt == 2 or (e.code < 500 and e.code != 429):
                raise


# --- Services ---------------------------------------------------------------

def fold(text):
    """Lower case without accents: the register writes "Bolívara", notices "Bolivara"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(c))


def name_tokens(name):
    """"ulica gen. Władysława Andersa" -> {"władysława", "andersa"}."""
    words = re.findall(r"[\wąćęłńóśźż]+\.?", fold(re.sub(r"[„”\"]", "", name)))
    # drop street types, initials and titles ("I.", "gen.", "ks.")
    return {w for w in words if not w.endswith(".") and w not in STREET_TYPES}


def uug(city, street, number):
    """Returns a list of (lat, lon, matched name, note), empty if nothing matches.
    Checks the street name, because UUG may return a different street
    (Trzech Krzyży -> Krasińskich). More than one match means the city has the
    street twice: Warsaw has a Brzozowa in the Old Town and another in Wesoła."""
    numbers = [number]
    if "/" in number:                  # "3/5" may exist only as "3"
        numbers.append(number.split("/")[0])
    # UUG finds nothing for some spellings ("Bolivara" for "Bolívara"),
    # so retry with matching names from the official street list
    for query_street in [street] + (official_streets(street) if city == "Warszawa" else []):
        query_street = re.sub(r"[„”\"]", "", query_street)   # quotes make UUG fail
        for n in numbers:
            text = fetch("uug", "https://services.gugik.gov.pl/uug/", {
                "request": "GetAddress",
                "address": f"{city}, {query_street} {n}",
                "srid": 4326,
            })
            note = "" if n == number else f"number {number} not in register, used {n}"
            matches = [
                (float(r["y"]), float(r["x"]), f"{r['street']} {r['number']}, {r['code']}", note)
                for r in (json.loads(text).get("results") or {}).values()
                if r["city"] == city and name_tokens(street) <= name_tokens(r["street"])
                and r["number"].lower() == n.lower()
            ]
            if matches:
                return matches
    return []


def official_streets(street):
    """Names from the Warsaw street register that contain every word of street."""
    return [name for name in street_names() if name_tokens(street) <= name_tokens(name)]


def register_streets(street):
    """Official names of a street written in any case form, e.g.
    "Jagiellońskiej" -> ["ulica Jagiellońska"]. Every word must be a word of
    the official name as written or in one of its base forms (inflection.py).
    Names with as many words as street win over longer ones, so "Wilcza" is
    "ulica Wilcza", not "ulica Wilcza Łapa". More than one result means the
    name is ambiguous; none means it is not a Warsaw street.
    Without a street type in street, a "ulica" wins over a square or a
    roundabout of the same name ("Starzyńskiego")."""
    for short, full in STREET_ABBREVIATIONS.items():
        street = re.sub(rf"\b{short}\b", full, street)
    options, written_type = [], None
    for word in re.findall(r"[^\W\d_]+\.?|\d+", re.sub(r"[„”\"]", "", street)):
        forms = {fold(f) for f in base_forms(word.rstrip("."))}
        if forms & STREET_TYPES:       # "ul.", "Placu", "Alei"
            written_type = sorted(forms & STREET_TYPES)[0][:2]
            continue
        if word.endswith("."):         # initials and titles: "A.", "gen."
            continue
        options.append(forms)
    if not options:
        return []
    matches = []
    for name in street_names():
        tokens = name_tokens(name)
        if all(forms & tokens for forms in options):
            matches.append((len(tokens) != len(options), name))
    exact = [name for longer, name in matches if not longer]
    names = sorted(set(exact or [name for _, name in matches]))
    # "ul" -> "ulica", "pl" -> "plac", "al" -> "aleja": the first two letters name the type
    same_type = [n for n in names if fold(n)[:2] == (written_type or "ul")]
    return same_type or names


def street_names():
    """Official Warsaw street names, from the register."""
    if not os.path.exists(STREETS_FILE):
        # the full response is 3 MB with geometries, so keep only the names
        text = fetch_uncached("uug", "https://services.gugik.gov.pl/uug/", {
            "request": "GetStreet", "simc": WARSAW_SIMC,
        })
        names = sorted({r["street"] for r in json.loads(text)["results"].values()})
        with open(STREETS_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(names) + "\n")
    with open(STREETS_FILE, encoding="utf-8") as f:
        return f.read().splitlines()


def uldk_parcel(precinct, parcel):
    """Returns (lat, lon, matched id, note) for the centre of the parcel's extent."""
    text = fetch("uldk", "https://uldk.gugik.gov.pl/", {
        "request": "GetParcelByIdOrNr",
        "id": f"{precinct} {parcel}",
        "result": "id,geom_extent",
        "srid": 4326,
    })
    lines = text.strip().splitlines()
    if len(lines) != 2:                # first line is the number of parcels found
        return None
    parcel_id, extent = lines[1].split("|")
    west, south, east, north = map(float, extent.split(","))
    return (south + north) / 2, (west + east) / 2, parcel_id, "centre of parcel extent"


def nominatim(name, city):
    south, west, north, east = WARSAW_BBOX
    text = fetch("nominatim", "https://nominatim.openstreetmap.org/search", {
        "q": f"{name}, {city}",
        "format": "jsonv2",
        "countrycodes": "pl",
        "viewbox": f"{west},{north},{east},{south}",
        "bounded": 1,
        "limit": 1,
    })
    results = json.loads(text)
    if not results:
        return None
    r = results[0]
    return float(r["lat"]), float(r["lon"]), r["display_name"], ""


def overpass_junction(street_a, street_b):
    """Returns the mean of the OSM nodes shared by two streets."""
    bbox = ",".join(map(str, WARSAW_BBOX))
    query = (
        f'[out:json][timeout:25];'
        f'way["highway"]["name"="{street_a}"]({bbox})->.a;'
        f'way["highway"]["name"="{street_b}"]({bbox})->.b;'
        f'node(w.a)->.na;node(w.b)->.nb;node.na.nb;out;'
    )
    text = fetch("overpass", "https://overpass-api.de/api/interpreter", {"data": query})
    nodes = json.loads(text)["elements"]
    if not nodes:
        return None
    lat = sum(n["lat"] for n in nodes) / len(nodes)
    lon = sum(n["lon"] for n in nodes) / len(nodes)
    return lat, lon, f"{street_a} / {street_b}", f"mean of {len(nodes)} shared OSM nodes"


def parse_wkt(wkt):
    """"LINESTRING(20.89 52.23,20.90 52.24)" -> GeoJSON geometry, coordinates
    rounded to 5 decimals (about 1 m). Handles (MULTI)LINESTRING and (MULTI)POLYGON."""
    kind, body = re.match(r"(\w+)\s*(\(.*\))$", wkt.strip()).groups()
    body = re.sub(r"(-?[\d.]+) (-?[\d.]+)",
                  lambda m: f"[{float(m[1]):.5f},{float(m[2]):.5f}]", body)
    types = {"LINESTRING": "LineString", "MULTILINESTRING": "MultiLineString",
             "POLYGON": "Polygon", "MULTIPOLYGON": "MultiPolygon"}
    return {"type": types[kind], "coordinates": json.loads(body.replace("(", "[").replace(")", "]"))}


def street_line(street):
    """Returns a list of (geometry, matched name) from the Warsaw street
    register. More than one match means the city has the street twice."""
    global _street_register
    if _street_register is None:
        text = fetch_uncached("uug", "https://services.gugik.gov.pl/uug/", {
            "request": "GetStreet", "simc": WARSAW_SIMC, "srid": 4326,
        })
        _street_register = list(json.loads(text)["results"].values())
    tokens = name_tokens(street)
    matches = [r for r in _street_register if tokens <= name_tokens(r["street"])]
    # "Górczewska" should not pick a longer name when the exact one exists
    exact = [r for r in matches if tokens == name_tokens(r["street"])]
    return [(parse_wkt(r["geometry_wkt"]), r["street"]) for r in exact or matches]


def district_area(district):
    """Returns a list with (geometry, matched name) for a Warsaw district from
    OpenStreetMap, simplified to about 20 m, or an empty list."""
    text = fetch("nominatim", "https://nominatim.openstreetmap.org/search", {
        "q": f"{district}, Warszawa",
        "format": "jsonv2",
        "countrycodes": "pl",
        "polygon_geojson": 1,
        "polygon_threshold": 0.0002,
        "limit": 5,
    })
    for r in json.loads(text):
        if (r["category"], r["type"]) == ("boundary", "administrative") \
                and "Warszawa" in r["display_name"] \
                and name_tokens(district) == name_tokens(r["name"]) \
                and r["geojson"]["type"] in ("Polygon", "MultiPolygon"):
            geometry = json.loads(re.sub(r"-?\d+\.\d+", lambda m: f"{float(m[0]):.5f}",
                                         json.dumps(r["geojson"])))
            return [(geometry, r["display_name"])]
    return []


def commune_at(lat, lon):
    """Returns the commune name at a point, e.g. "Warszawa (miasto)"."""
    text = fetch("uldk", "https://uldk.gugik.gov.pl/", {
        "request": "GetCommuneByXY",
        "xy": f"{lon},{lat},4326",
        "result": "commune",
    })
    lines = text.strip().splitlines()
    return lines[1] if len(lines) == 2 else ""


# --- Parsing works_location -------------------------------------------------

def parse_points(location, precision):
    """Splits works_location into points, e.g.
    "Szachowa 1 (part 2: Gdańsk, Jaśkowa Dolina 15)" -> two points."""
    points = []
    for text in location.split("; "):
        city, note = "Warszawa", ""
        m = re.match(r"(.*?) \((.*)\)$", text)
        if m:
            text, note = m[1], m[2]
            extra = re.match(r"part \d+: (\w+), (.+)$", note)
            if extra:                  # a second place in another city
                points.append(parse_point(text, precision, city, ""))
                points.append(parse_point(extra[2], precision, extra[1], ""))
                continue
        points.append(parse_point(text, precision, city, note))
    return points


def parse_point(text, precision, city, note):
    point = {"label": text, "city": city, "note": note}
    if m := re.match(r"parcel (\S+), precinct (\S+)$", text):
        point.update(kind="parcel", parcel=m[1], precinct=m[2])
    elif m := re.match(r"junction (.+) / (.+)$", text):
        point.update(kind="junction", streets=(m[1], m[2]))
    elif precision == "site":
        # "Wojskowa Akademia Techniczna, building 69" -> search for the institution
        point.update(kind="site", name=re.sub(r", building \w+$", "", text))
    # "Starzyńskiego 12 m. 9": the flat tells apart two parts in one building
    elif m := re.match(r"(.+?) (\d\S*)(?: m\. (.+))?$", text):
        point.update(kind="address", street=m[1], number=m[2], flat=m[3] or "")
    else:
        point.update(kind="unparsed")
    return point


def load_site_addresses():
    if not os.path.exists(SITE_ADDRESSES_FILE):
        return {}
    with open(SITE_ADDRESSES_FILE, encoding="utf-8-sig") as f:
        return {r["site"]: r for r in csv.DictReader(f, delimiter=";")}


def geocode(point, site_addresses):
    """Returns (service, candidates), each candidate being (lat, lon, matched, note)."""
    service, result = geocode_one(point, site_addresses)
    if isinstance(result, list):
        return service, result
    return service, [result] if result else []


def geocode_safely(point, site_addresses):
    """Like geocode, but a failed request gives service "error" instead of
    stopping the run. Failures are not cached, so the next run retries them."""
    try:
        return geocode(point, site_addresses)
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"ERROR {point['label']}: {e}")
        return "error", []


def geocode_one(point, site_addresses):
    kind = point["kind"]
    if kind == "address":
        return "uug", uug(point["city"], point["street"], point["number"])
    if kind == "parcel":
        return "uldk", uldk_parcel(point["precinct"], point["parcel"])
    if kind == "junction":
        return "overpass", overpass_junction(*point["streets"])
    if kind == "site":
        manual = site_addresses.get(point["label"])
        if not manual:
            return "nominatim", nominatim(point["name"], point["city"])
        if manual["address"]:
            m = re.match(r"(.+) (\d\S*)$", manual["address"])
            service, results = "uug", uug(point["city"], m[1], m[2])
        else:
            result = nominatim(manual["search"], point["city"])
            service, results = "nominatim", [result] if result else []
        source = f"source: {manual['source']}"
        return service, [
            (lat, lon, matched, "; ".join(filter(None, [source, note])))
            for lat, lon, matched, note in results
        ]
    return "", None


def choose_nearest(candidates, anchors):
    """Picks the candidate nearest to the mean of the anchor points."""
    lat0 = sum(a[0] for a in anchors) / len(anchors)
    lon0 = sum(a[1] for a in anchors) / len(anchors)
    scale = math.cos(math.radians(lat0))   # a degree of longitude is shorter
    return min(candidates, key=lambda c: (c[0] - lat0) ** 2 + ((c[1] - lon0) * scale) ** 2)


# --- Main -------------------------------------------------------------------

def main():
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        all_notices = list(csv.DictReader(f, delimiter=";"))
    notices = [r for r in all_notices if r["precision"] in ("address", "site")]
    site_addresses = load_site_addresses()

    rows = []
    for notice in notices:
        points = parse_points(notice["works_location"], notice["precision"])
        geocoded = [geocode_safely(point, site_addresses) for point in points]
        # places with a single match show where the notice is, which settles
        # the points that match a street the city has twice
        anchors = [c[0] for _, c in geocoded if len(c) == 1]

        for i, (point, (service, candidates)) in enumerate(zip(points, geocoded), 1):
            row = {
                "notice_number": notice["notice_number"],
                "point": i,
                "location": point["label"],
                "city": point["city"],
                "kind": point["kind"],
                "service": service,
                "status": "error" if service == "error" else "not_found",
                "lat": "",
                "lon": "",
                "matched": "",
                "note": point["note"],
            }
            result = None
            if len(candidates) == 1:
                result = candidates[0]
            elif len(candidates) > 1 and anchors:
                lat, lon, matched, note = choose_nearest(candidates, anchors)
                note = "; ".join(filter(None, [
                    note, f"{len(candidates)} matches in register, chose the one "
                          f"nearest the notice's other places",
                ]))
                result = lat, lon, matched, note
            elif len(candidates) > 1:
                row.update(status="ambiguous", note="; ".join(filter(None, [
                    point["note"], "matches: " + " | ".join(c[2] for c in candidates),
                ])))
            if result:
                lat, lon, matched, note = result
                commune = commune_at(lat, lon)
                in_city = commune.startswith(point["city"])
                row.update(
                    status="found" if in_city else "outside_city",
                    lat=f"{lat:.6f}", lon=f"{lon:.6f}", matched=matched,
                    note="; ".join(filter(None, [
                        point["note"], note,
                        "" if in_city else f"point is in {commune or 'no commune'}",
                    ])),
                )
            rows.append(row)
            print(f"{row['status']:<13} {row['notice_number']} {point['label']}")

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)

    found = sum(r["status"] == "found" for r in rows)
    print(f"\n{found} of {len(rows)} points found, saved to {OUTPUT_FILE}")
    for status in ("error", "not_found", "ambiguous", "outside_city"):
        for r in rows:
            if r["status"] == status:
                print(f"{status.upper()}  {r['notice_number']} [{r['kind']}] {r['location']}")

    geocode_shapes(all_notices)


def parse_shapes(location):
    """"Górczewska; Sokołowska" -> ["Górczewska", "Sokołowska"],
    "Wola (TZOM Ogrodowa)" -> ["Wola"], "Praga-Północ, many buildings" -> ["Praga-Północ"]."""
    return [re.split(r",| \(", text)[0].strip() for text in location.split("; ")]


def geocode_shapes(notices):
    """Writes the line of each street and the area of each district to SHAPES_FILE."""
    shapes = []
    for notice in notices:
        kind = notice["precision"]
        if kind not in ("street", "district"):
            continue
        for i, name in enumerate(parse_shapes(notice["works_location"]), 1):
            try:
                matches = street_line(name) if kind == "street" else district_area(name)
                status = {0: "not_found", 1: "found"}.get(len(matches), "ambiguous")
            except (urllib.error.URLError, TimeoutError) as e:
                print(f"ERROR {name}: {e}")
                matches, status = [], "error"
            shapes.append({
                "notice_number": notice["notice_number"],
                "shape": i,
                "location": name,
                "kind": kind,
                "service": "uug" if kind == "street" else "nominatim",
                "status": status,
                "matched": " | ".join(m[1] for m in matches),
                "geometry": matches[0][0] if status == "found" else None,
            })
            print(f"{status:<13} {notice['notice_number']} {name}")

    # one shape per line, so changes show up clearly in git
    with open(SHAPES_FILE, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(s, ensure_ascii=False) for s in shapes) + "\n]\n")
    found = sum(s["status"] == "found" for s in shapes)
    print(f"\n{found} of {len(shapes)} streets and districts found, saved to {SHAPES_FILE}")
    for s in shapes:
        if s["status"] != "found":
            print(f"{s['status'].upper()}  {s['notice_number']} [{s['kind']}] {s['location']}  {s['matched']}")


if __name__ == "__main__":
    main()
