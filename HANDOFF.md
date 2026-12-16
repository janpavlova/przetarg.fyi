# przetarg.fyi: project handoff to Claude Code

As of December 15, 2026.

The project is in a prototyping stage - testing waters in terms of viability.

The whole communication and code in the project is meant to be written in English: code, comments, file names, column names, documentation. 

Polish is allowed (and in many cases required. For example: API fetch results, source material: text copied from the official notices (titles, descriptions, authority names, category names), proper names, and the Polish words the address patterns search for). These have to stay Polish to ensure proper functionality.

## Goal

A map of public tenders for construction works in Warsaw, built on data from the Biuletyn Zamówień Publicznych (BZP, Poland's public procurement bulletin). Each pin should show **where the works take place**, not where the contracting authority is based (the latter should be available in the details).

The user wants this first as a **portfolio** project and may later submit it as a civic project. The longer-term vision is all of Poland, plus property tenders and auctions. That is not in scope for the first version.

## Next task

Build a local prototype of the map:

1. Geocode the 57 notices with precision `address` or `site` in `data/warsaw_notices_labelled.csv`. Save the results to a file so the service is not queried twice.
2. Build a page with a map - leverage OpenStreetMap, more on that below. Each pin shows the title, contracting authority, bid deadline and a link to the notice.
3. Show notices with precision `street`, `district` and `unknown` in a list next to the map, with their precision stated. Do not give them pins.
4. Mark or filter out notices whose deadline has passed. **As of December 15, only 13 of the 57 were still open**, so newer data must be fetched before the map is shown to anyone.

Done when:
- each of the 57 notices has coordinates or an explicit "not found" entry,
- every point lies within Warsaw (with the Gdańsk exception described below),
- the user has checked 10 random pins on the map.

One notice can have many addresses: the 45 `address` notices contain 89 points, 32 of them in a single notice from ZGN Targówek (the district's municipal housing manager). Points in `works_location` are separated by `; `.

## Files

| File | What it does | Status |
|---|---|---|
| `fetch_bzp.py` | Fetches notices from the API into a CSV | The user ran the earlier Polish-language version and got 100 notices. This version sends the same request and gave the same output on sample data, but has not been run live |
| `extract_addresses.py` | Extracts addresses from text and compares them with the manual labels | Works: finds every address in 40 of 45 notices |
| `data/warsaw_notices_labelled.csv` | 100 notices from November 2–30, 2026, with locations labelled | Separator `;`, UTF-8 with BOM. Not in git: descriptions can contain officials' contact details |
| `geocode.py` | Geocodes the `address` and `site` notices into `data/geocoded_points.csv` | Done December 16: 102 of 102 points found (57 notices), all inside the expected city |
| `data/geocode_cache.json` | Raw responses of every geocoding request, keyed by URL | A rerun sends no repeated queries |
| `data/site_addresses.csv` | Manual address or search name for sites the geocoder cannot find, with the source | 4 sites |
| `data/warsaw_streets.txt` | Official Warsaw street names from UUG, used when UUG cannot match a spelling | |
| `build_map.py` | Writes `site/data.js` (no descriptions) from the notices and geocoded points | Set `DATA_FETCHED` after each fetch |
| `site/` | The map page: Leaflet 1.9.4 from unpkg (with SRI), OpenStreetMap tiles | Serve it, e.g. `python -m http.server 8765 -d site`; OSM tiles may be refused for `file://` pages |

Both scripts need only Python 3.9+, no libraries. Python 3.14.10-1 is available on the machine.

```
python extract_addresses.py data/warsaw_notices_labelled.csv
```

`fetch_bzp.py`: before running it, change `DATE_FROM` and `DATE_TO`, and ask the user for an email address to put in `USER_AGENT`. The script takes the **oldest** notices in the range, stops at `MAX_NOTICES` and overwrites `warsaw_notices.csv`.

### CSV columns

From the API: `notice_number`, `published`, `title`, `authority` (contracting authority), `bid_deadline`, `cpv` (procurement category codes), `description`, `link`.

Labelled afterwards:

- `works_location`: address or place name, without flat numbers. Street and institution names stay in Polish because geocoders need them.
- `precision`:
  - `address`: address, also a land parcel or a junction
  - `site`: named site or building
  - `street`: street only
  - `district`: district or part of one
  - `unknown`: no usable location
  - `outside_warsaw`: works outside Warsaw
- `place_type`: `institutional`, `residential` or `public_space`. Empty for notices outside Warsaw.

Claude assigned these values from the titles and descriptions, but need checking and borderline cases are a judgement call.

## What we know so far

- 19 of the 100 notices are for works outside Warsaw. The remaining 81 split into: `address` 45, `site` 12, `street` 6, `district` 10, `unknown` 8.
- 57 of the 81 (70%) can be placed on a map down to a building or site. The viability threshold set before the test was about 70%, so the result is borderline. It covers only one month.
- Only 11 of the 81 notices concern public space. A "what the city is doing near you" map for residents would have little content, so **contractors and subcontractors** look like a better audience. This is a recommendation, not the user's decision.
- Tender maps already exist (Atlas Przetargów, TenderIQ, Przeszukiwacz.pl, Och! Przetargi), but are not master aggregates and often have cons (TenderIQ for example has an unreadable map and (subjectively) looks loosely vibecoded with little effort).

## Data pitfalls

- **`OrganizationCity` is where the contracting authority is based.** Filtering on "Warszawa" catches works in other cities and misses works in Warsaw commissioned from elsewhere. To-do: Find a way to filter out Warsaw-exclusive tenders based on the work location, not the contracting auth.
- **The city sometimes appears only in the description.** 2026/BZP 00519285 is from Warsaw University of Technology, but the works are in Płock. A street and number alone are not enough to place a pin. Requires a comprehensive approach.
- **One notice, two cities.** Instytut Łączności: Szachowa 1 in Warsaw and Jaśkowa Dolina 15 in Gdańsk. Could be handled specifically, if it's a joint project.
- **Street names are inflected** ("Hożej 74" for Hoża 74). `works_location` already uses the base form, but `extract_addresses.py` returns the form found in the text. Requires a specific approach, which also includes inflections.
- **The regexes miss** land parcels, junctions and addresses without "ul." (5 notices). They also give false matches such as "art. 310". They were written against this same data, so results on new data may be worse. Test them on a fresh sample. User note: Polish language does not use "art." as a street abbreviation - regex needs improving.
- **The bid deadline can change.** In one notice the `submittingOffersDate` field said January 13, 2027, while the text said December 16, 2026. The deadline was probably extended and the field is newer. This is yet unconfirmed, needs a way to handle (overwrite updated tenders?).
- API dates are in UTC.

## BZP API

`GET https://ezamowienia.gov.pl/mo-board/api/v1/notice`

- No key or registration. The operator, UZP (Public Procurement Office), asks for a `User-Agent` header.
- Limit: 30 requests per minute per IP. Beyond that it returns HTTP 403.
- Tested parameters: `NoticeType=ContractNotice`, `OrderType=Works`, `OrganizationCity`, `PublicationDateFrom`, `PublicationDateTo`, `PageSize`.
- Next page: `SearchAfter=<objectId of the last record>`.
- The notice text is in `htmlBody`. The short description is field 4.2.2, which is sometimes missing.
- The API does not provide attachments or EU-level notices (those are in TED).
- According to a third-party source, `PageSize` will be capped at 100 from January 11, 2027. The script uses 50.

Documentation (in Polish): https://ezamowienia.gov.pl/pl/integracja/

## Geocoding and base map

Findings from the geocoding run (December 16, 2026):

- UUG returns PUWG 1992 (EPSG:2180) unless `srid=4326` is passed. It fails on typographic quotes („”).
- UUG can return a different street without any error ("Plac Trzech Krzyży 3/5" came back as Plac Krasińskich 3/5), so `geocode.py` checks the returned street name.
- UUG does not match "Bolivara" to the register's "Simóna Bolívara". `geocode.py` retries with names from the official street list.
- Warsaw has duplicate street names, mostly from Wesoła (part of Warsaw since 2002), sometimes even with the same TERYT street code. "Brzozowa 20" matched both the Old Town (00-286) and Wesoła (05-077) and was first placed in Wesoła. `geocode.py` now picks the match nearest the notice's other places, and marks the point `ambiguous` (no pin) when there are none. Checking pins by eye did not catch this: the wrong point was still in Warsaw.
- Some combined numbers ("3/5", "2/4", "40/40A") are not in the register. The first number is used, and this is noted in the output.
- ULDK accepts the precinct name plus the parcel number ("3-02-08 4/1"), so the district code is not needed. Both parcel IDs below are confirmed.
- ULDK `GetCommuneByXY` checks that each point lies in the expected city.
- The junction is taken from OpenStreetMap via Overpass (the nodes the two streets share).
- Approximate pins: "WAT, building 69" points at the campus, not the building; "ZSP nr 7 (main building and branch)" has one pin for two places; "Park Górczewska" points at the middle of the park.

- **Addresses: GUGiK UUG** (https://services.gugik.gov.pl/uug/, docs: http://services.gugik.gov.pl/uug/opis.html). Run by Poland's national mapping agency; first choice. The documentation could not be opened, so read it before writing any code.
- **Land parcels: GUGiK ULDK** (https://uldk.gugik.gov.pl/opis.html). No key; `srid=4326` returns degrees. Limit: 200 requests per minute from 6:00 to 18:00, otherwise 40, and 10,000 per day. Requires attribution. Likely parcel IDs, to be verified: `146507_8.0208.4/1` (precinct 3-02-08) and `146508_8.1501.5` (precinct 4-15-01).
- **Sites without an address: Nominatim** (https://operations.osmfoundation.org/policies/nominatim/). Max 1 request per second, your own `User-Agent`, cache the results. For 12 sites, looking up the addresses by hand may be faster.
- **Base map: OpenStreetMap tiles** are enough for a prototype. They require a visible "© OpenStreetMap contributors" credit and come with no availability guarantee, so consider a paid provider before publishing.

## Rules

- Do not show flat numbers. Some notices concern vacant flats, and this would make break-ins easier. **Note: the `title` and `description` columns still contain them** ("Mokotowska 65 m. 4") - User note: this is already public information and was for some time, I'd say disregard because if someone would use it, **they would have for a long time already.**
- Do not publish officials' names, phone numbers or email addresses. The `description` column sometimes contains them - keep it there.
- State the source (BZP) and the date the data was fetched. Make clear that the site is **not an official government or city website.**
- Make the pin as precise as datapoints allow.

## User decisions

Settled:
- Portfolio first, possibly a civic project later.
- Start with Warsaw.
- Technology - Python, HTML and CSS. Ask the user if there are better options.
- Domain - Considering `przetarg.fyi` at Spaceship (about USD 5 a year). Not bought yet.
- Hosting - Wants to use AWS. Nothing has been set up yet. Do not yet create paid resources without the user's consent, keep the prototype local. Once viability is proven, AWS deployments are in order. 
- Notice language - Once prototype viability is proven, add an option to create an English translation via DeepL api, only on end-user's request, saved and cached once done.
- Repository and licence - A public GitHub repo with MIT.

## Later

- Automatic fetching of new notices and tender results.
- Detecting the city from the notice text.
- Submitting the app to dane.gov.pl (Poland's open data portal).
- Talking to 10–15 subcontractors, if the project is meant to make money.
