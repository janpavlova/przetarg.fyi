"""Geocodes the works locations of notices with precision `address` or `site`.

Usage:  python geocode.py data/warsaw_notices_labelled.csv

Writes one row per point to data/geocoded_points.csv. Raw service responses
are kept in data/geocode_cache.json, so a rerun sends no repeated queries.
Requires only Python 3.9+.

Services, in order of preference:
- GUGiK UUG: addresses (official address register)
- GUGiK ULDK: land parcels, and the check that a point lies in the right city
- Nominatim (OpenStreetMap): named sites without an address
- Overpass (OpenStreetMap): street junctions

A site that Nominatim cannot find by its label can be given an `address`
(looked up in UUG) or another `search` name (looked up in Nominatim) in
data/site_addresses.csv, together with the `source` of that information.
"""
import csv
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "przetarg-fyi/0.1 (+https://github.com/janpavlova/przetarg.fyi)"
CACHE_FILE = "data/geocode_cache.json"
SITE_ADDRESSES_FILE = "data/site_addresses.csv"
STREETS_FILE = "data/warsaw_streets.txt"
WARSAW_SIMC = "0918123"                       # Warsaw's identifier in TERYT
OUTPUT_FILE = "data/geocoded_points.csv"

WARSAW_BBOX = (52.09, 20.85, 52.37, 21.28)   # south, west, north, east
DELAYS = {"uug": 0.5, "uldk": 0.5, "nominatim": 1.1, "overpass": 2.0}  # seconds

# Street type words in UUG names that the labels leave out
STREET_TYPES = {"ulica", "aleja", "al", "ul", "plac", "pl", "rondo", "skwer", "osiedle"}

_cache = None
_last_call = {}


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

def name_tokens(name):
    """"ulica gen. Władysława Andersa" -> {"władysława", "andersa"}."""
    name = re.sub(r"[„”\"]", "", name.lower())
    # compare without accents: the register writes "Bolívara", notices "Bolivara"
    name = "".join(c for c in unicodedata.normalize("NFKD", name)
                   if not unicodedata.combining(c))
    words = re.findall(r"[\wąćęłńóśźż]+\.?", name)
    # drop street types, initials and titles ("I.", "gen.", "ks.")
    return {w for w in words if not w.endswith(".") and w not in STREET_TYPES}


def uug(city, street, number):
    """Returns (lat, lon, matched name, note) or None. Checks the street name,
    because UUG may return a different street (Trzech Krzyży -> Krasińskich)."""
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
            for r in (json.loads(text).get("results") or {}).values():
                if (r["city"] == city and name_tokens(street) <= name_tokens(r["street"])
                        and r["number"].lower() == n.lower()):
                    note = "" if n == number else f"number {number} not in register, used {n}"
                    return float(r["y"]), float(r["x"]), f"{r['street']} {r['number']}", note
    return None


def official_streets(street):
    """Names from the Warsaw street register that contain every word of street."""
    if not os.path.exists(STREETS_FILE):
        # the full response is 3 MB with geometries, so keep only the names
        text = fetch_uncached("uug", "https://services.gugik.gov.pl/uug/", {
            "request": "GetStreet", "simc": WARSAW_SIMC,
        })
        names = sorted({r["street"] for r in json.loads(text)["results"].values()})
        with open(STREETS_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(names) + "\n")
    with open(STREETS_FILE, encoding="utf-8") as f:
        names = f.read().splitlines()
    return [name for name in names if name_tokens(street) <= name_tokens(name)]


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
    elif m := re.match(r"(.+) (\d\S*)$", text):
        point.update(kind="address", street=m[1], number=m[2])
    else:
        point.update(kind="unparsed")
    return point


def load_site_addresses():
    if not os.path.exists(SITE_ADDRESSES_FILE):
        return {}
    with open(SITE_ADDRESSES_FILE, encoding="utf-8-sig") as f:
        return {r["site"]: r for r in csv.DictReader(f, delimiter=";")}


def geocode(point, site_addresses):
    """Returns (service, result) where result is (lat, lon, matched, note) or None."""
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
            service, result = "uug", uug(point["city"], m[1], m[2])
        else:
            service, result = "nominatim", nominatim(manual["search"], point["city"])
        if result:
            lat, lon, matched, note = result
            result = lat, lon, matched, "; ".join(filter(None, [f"source: {manual['source']}", note]))
        return service, result
    return "", None


# --- Main -------------------------------------------------------------------

def main():
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        notices = [r for r in csv.DictReader(f, delimiter=";")
                   if r["precision"] in ("address", "site")]
    site_addresses = load_site_addresses()

    rows = []
    for notice in notices:
        for i, point in enumerate(parse_points(notice["works_location"], notice["precision"]), 1):
            service, result = geocode(point, site_addresses)
            row = {
                "notice_number": notice["notice_number"],
                "point": i,
                "location": point["label"],
                "city": point["city"],
                "kind": point["kind"],
                "service": service,
                "status": "not_found",
                "lat": "",
                "lon": "",
                "matched": "",
                "note": point["note"],
            }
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
    for status in ("not_found", "outside_city"):
        for r in rows:
            if r["status"] == status:
                print(f"{status.upper()}  {r['notice_number']} [{r['kind']}] {r['location']}")


if __name__ == "__main__":
    main()
