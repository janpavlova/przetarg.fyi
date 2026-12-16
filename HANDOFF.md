# przetarg.fyi: project handoff to Claude Code

As of December 16, 2026.

The project is in a prototyping stage - testing waters in terms of viability.

The whole communication and code in the project is meant to be written in English: code, comments, file names, column names, documentation. 

Polish is allowed (and in many cases required. For example: API fetch results, source material: text copied from the official notices (titles, descriptions, authority names, category names), proper names, and the Polish words the address patterns search for). These have to stay Polish to ensure proper functionality.

## Goal

A map of public tenders for construction works in Warsaw, built on data from the Biuletyn Zamówień Publicznych (BZP, Poland's public procurement bulletin). Each pin should show **where the works take place**, not where the contracting authority is based (the latter should be available in the details).

The user wants this first as a **portfolio** project and may later submit it as a civic project. The longer-term vision is all of Poland, plus property tenders and auctions. That is not in scope for the first version.

## Status (December 16, 2026)

The local prototype is done: all four steps below are complete and the user checked 10 random pins. Data was refreshed on December 16 (152 notices published November 2 – December 15). After the user's label review (see below), streets are drawn as lines and districts as areas, and a tender published more than once is shown once. The map now has 118 notices (3 older versions merged): 90 with pins, 20 with a street or district, 8 without a location; 50 of the 118 are open. The next task has not been chosen yet.

Workflow for new data:

```
python fetch_bzp.py                      # set DATE_FROM / DATE_TO first; writes data/warsaw_notices.csv
python merge_notices.py data/warsaw_notices.csv data/warsaw_notices_labelled.csv
# label the new rows (works_location, precision, place_type) by hand
python geocode.py data/warsaw_notices_labelled.csv
python build_map.py data/warsaw_notices_labelled.csv   # set DATA_FETCHED first
python review_list.py data/warsaw_notices_labelled.csv  # updates the list of notices without a location
python -m http.server 8765 -d site
```

## Completed task: local prototype

Build a local prototype of the map:

1. Geocode the 57 notices with precision `address` or `site` in `data/warsaw_notices_labelled.csv`. Save the results to a file so the service is not queried twice.
2. Build a page with a map - leverage OpenStreetMap, more on that below. Each pin shows the title, contracting authority, bid deadline and a link to the notice.
3. Show notices with precision `street`, `district` and `unknown` in a list next to the map, with their precision stated. Do not give them pins. *Changed on December 16 at the user's request: streets are now drawn as lines and districts as areas; only `unknown` stays in the list.*
4. Mark or filter out notices whose deadline has passed. As of December 15, only 13 of the 57 were still open, so newer data had to be fetched. Done on December 16.

Done when:
- each of the 57 notices has coordinates or an explicit "not found" entry,
- every point lies within Warsaw (with the Gdańsk exception described below),
- the user has checked 10 random pins on the map.

One notice can have many addresses: the 45 `address` notices contain 89 points, 32 of them in a single notice from ZGN Targówek (the district's municipal housing manager). Points in `works_location` are separated by `; `.

## Files

| File | What it does | Status |
|---|---|---|
| `fetch_bzp.py` | Fetches notices from the API into `data/warsaw_notices.csv` | Run live on December 16: 152 notices |
| `merge_notices.py` | Merges a fetch into the labelled file: keeps labels, updates API fields, adds new notices unlabelled, prints changes | |
| `extract_addresses.py` | Extracts addresses from text and compares them with the manual labels, by official street name | Finds every address in 64 of 73 `address` notices |
| `inflection.py` | Suffix rules that turn inflected Polish words into candidate base forms; used by `geocode.register_streets()` | Rules from `inflections/inflections` |
| `inflections/inflections` | Summary of Polish endings (in Polish, no named author), the source of the rules | Local only, gitignored |
| `data/warsaw_notices_labelled.csv` | 100 notices from November 2–30, 2026, with locations labelled | Separator `;`, UTF-8 with BOM. Not in git: descriptions can contain officials' contact details |
| `geocode.py` | Geocodes the `address` and `site` notices into `data/geocoded_points.csv`, and the `street` and `district` notices into `data/geocoded_shapes.json` | December 16: 163 of 163 points and 23 of 23 streets and districts found |
| `data/geocoded_shapes.json` | One street line (UUG street register axis) or district area (OpenStreetMap boundary via Nominatim, simplified to about 20 m) per row, as GeoJSON | One row per line, for readable git diffs |
| `data/geocode_cache.json` | Raw responses of every geocoding request, keyed by URL | A rerun sends no repeated queries |
| `data/site_addresses.csv` | Manual address or search name for sites the geocoder cannot find, with the source | 4 sites |
| `data/warsaw_streets.txt` | Official Warsaw street names from UUG, used when UUG cannot match a spelling | |
| `build_map.py` | Writes `site/data.js` (no descriptions) from the notices, points and shapes. Merges republished tenders (see User decisions) | Set `DATA_FETCHED` after each fetch |
| `data/notices.jsonl` | Full archive written by `fetch_bzp.py`: every API field, every field of the notice text parsed into `{no, label, value}`, the full plain text and the original HTML | Not in git (contact details). About 80 KB per notice. Input for future AI labelling |
| `review_list.py` | Writes `review/missing_location.csv`: notices with precision `unknown`, with a `user_note` column that survives rewrites | |
| `review/label_review.csv` | One-off label check sheet (87 rows, December 16): borderline cases, 15 random addresses, all 31 `outside_warsaw` | Results under "Label review" below |
| `review/missing_location.csv` | The user's list of notices without a usable location, to check against the attachments by hand | 8 notices, all from the first batch. Their full text was searched: no location outside the attachments |
| `site/` | The map page: Leaflet 1.9.4 from unpkg (with SRI), OpenStreetMap tiles | Serve it, e.g. `python -m http.server 8765 -d site`; OSM tiles may be refused for `file://` pages |

Both scripts need only Python 3.9+, no libraries. Python 3.14.10-1 is available on the machine.

```
python extract_addresses.py data/warsaw_notices_labelled.csv
```

`fetch_bzp.py`: before running it, change `DATE_FROM` and `DATE_TO`. `USER_AGENT` names the GitHub repo. The script takes the **oldest** notices in the range, stops at `MAX_NOTICES` (now 500) and overwrites `data/warsaw_notices.csv`. Fetch the whole period that can still have open notices, not only the newest days, so `merge_notices.py` also sees changed deadlines.

### CSV columns

From the API: `notice_number`, `published`, `title`, `authority` (contracting authority), `bid_deadline` (current deadline, see the pitfalls), `cpv` (procurement category codes), `description` (field 4.2.2, all parts), `link`.

Parsed from the notice text (since December 16): `notice_version`, `original_deadline` (field 8.1, or 8.9 for procedures without a bid deadline, local time as written), `procedure` (2.16), `reference_number` (4.1.2), `in_parts` (4.1.4), `cpv_additional` (4.2.7), `duration` (4.2.10), `below_eu_threshold`, `authority_street` and `authority_city` (1.5.1, 1.5.2; for the details view, since pins show the works), `other_info` (section IX). Everything else is in `data/notices.jsonl`.

Labelled afterwards:

- `works_location`: address or place name. Street and institution names stay in Polish because geocoders need them. Flats are written as `Starzyńskiego 12 m. 9`, one entry per flat, so two parts in one building stay apart and the number of places matches the notice; `geocode.py` drops the flat for the lookup, and the map shows "Starzyńskiego 12, flat 9". A flat with two numbers in the notice stays one entry: `Grójecka 56/58 m. 64 i 64A`.
- `precision`:
  - `address`: address, also a land parcel or a junction
  - `site`: named site or building
  - `street`: street only
  - `district`: district or part of one
  - `unknown`: no usable location
  - `outside_warsaw`: works outside Warsaw
- `place_type`: `institutional`, `residential` or `public_space`, or two of them separated by `; ` (student dorms are `residential; institutional`). The map colours by the first and shows the notice while either is ticked in the filter. Empty for notices outside Warsaw.

Claude assigned these values from the titles and descriptions, but need checking and borderline cases are a judgement call.

## What we know so far

- 19 of the 100 notices are for works outside Warsaw. The remaining 81 split into: `address` 45, `site` 12, `street` 6, `district` 10, `unknown` 8.
- 57 of the 81 (70%) can be placed on a map down to a building or site. The viability threshold set before the test was about 70%, so the result is borderline. It covers only one month.
- Second batch (December 16, 52 new notices): 12 outside Warsaw; of the 40 in Warsaw, 35 (88%) can be placed: `address` 28, `site` 7, `street` 1, `district` 4. 15 of the 40 come from one housing cooperative (SMB „Jary”, Ursynów), but without them the share is the same (22 of 25). All 152 notices together: 92 of 121 in Warsaw (76%).
- Only 11 of the 81 notices concern public space. A "what the city is doing near you" map for residents would have little content, so **contractors and subcontractors** look like a better audience. This is a recommendation, not the user's decision.
- Tender maps already exist (Atlas Przetargów, TenderIQ, Przeszukiwacz.pl, Och! Przetargi), but are not master aggregates and often have cons (TenderIQ for example has an unreadable map and (subjectively) looks loosely vibecoded with little effort).

## Data pitfalls

- **`OrganizationCity` is where the contracting authority is based.** Filtering on "Warszawa" catches works in other cities and misses works in Warsaw commissioned from elsewhere. To-do: Find a way to filter out Warsaw-exclusive tenders based on the work location, not the contracting auth.
- **The city sometimes appears only in the description.** 2026/BZP 00519285 is from Warsaw University of Technology, but the works are in Płock. A street and number alone are not enough to place a pin. Requires a comprehensive approach.
- **One notice, two cities.** Instytut Łączności: Szachowa 1 in Warsaw and Jaśkowa Dolina 15 in Gdańsk. Could be handled specifically, if it's a joint project.
- **Street names are inflected** ("Hożej 74" for Hoża 74). `works_location` already uses the base form, but `extract_addresses.py` returns the form found in the text. Requires a specific approach, which also includes inflections.
- **The regexes miss** land parcels, junctions and addresses without "ul." (5 notices). They also give false matches such as "art. 310". They were written against this same data, so results on new data may be worse. Test them on a fresh sample. User note: Polish language does not use "art." as a street abbreviation - regex needs improving.
- **Some procedures have no bid deadline.** The 15 SMB „Jary” notices (innovation partnership, art. 297) have an empty `submittingOffersDate` and no field 4.2.2. Their deadline is the one for requests to participate (field 8.9), which `fetch_bzp.py` now uses when `submittingOffersDate` is empty.
- **The bid deadline can change, and the API field is the current one.** Confirmed December 16: in 36 of 152 notices `submittingOffersDate` is later than field 8.1 of the text, every time later, while all notices are still version 01. Extensions come as separate change notices (`NoticeType=NoticeUpdateNotice`, which returns nothing with `OrderType=Works`; query without it). Example: change notice 2026/BZP 00542389 moves 00517535 from 2026-11-18 10:00 to 2026-11-19 10:00, matching the API field. `bid_deadline` uses the API field; `original_deadline` keeps 8.1. Fetching the whole period again and running `merge_notices.py` picks up later extensions.
- API dates are in UTC, and `bid_deadline` keeps only the date. A deadline shortly after midnight Polish time would show the previous day. None of the current notices has one.
- **Field 3.15 (GDPR information) and section I contain addresses that are not the works site** (the authority's seat, the data protection officer). Any extraction, by rules or AI, must ignore them.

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
- Overpass sometimes answers 502 for minutes at a time. `geocode.py` records such points as `error` without caching them, so a rerun retries them.
- ULDK `GetCommuneByXY` checks that each point lies in the expected city.
- The junction is taken from OpenStreetMap via Overpass (the nodes the two streets share).
- Approximate pins: "WAT, building 69" points at the campus, not the building; "ZSP nr 7 (main building and branch)" has one pin for two places; "Park Górczewska" points at the middle of the park.

- **Addresses: GUGiK UUG** (https://services.gugik.gov.pl/uug/, docs: http://services.gugik.gov.pl/uug/opis.html). Run by Poland's national mapping agency; first choice. The documentation could not be opened, so read it before writing any code.
- **Land parcels: GUGiK ULDK** (https://uldk.gugik.gov.pl/opis.html). No key; `srid=4326` returns degrees. Limit: 200 requests per minute from 6:00 to 18:00, otherwise 40, and 10,000 per day. Requires attribution. Likely parcel IDs, to be verified: `146507_8.0208.4/1` (precinct 3-02-08) and `146508_8.1501.5` (precinct 4-15-01).
- **Sites without an address: Nominatim** (https://operations.osmfoundation.org/policies/nominatim/). Max 1 request per second, your own `User-Agent`, cache the results. For 12 sites, looking up the addresses by hand may be faster.
- **Base map: OpenStreetMap tiles** are enough for a prototype. They require a visible "© OpenStreetMap contributors" credit and come with no availability guarantee, so consider a paid provider before publishing.

## Rules

- ~~Do not show flat numbers.~~ Reversed by the user on December 16: flat numbers are public in the notices anyway, and without them two parts in one building look like a missing part. The map shows them.
- Do not publish officials' names, phone numbers or email addresses. The `description` column sometimes contains them - keep it there.
- State the source (BZP) and the date the data was fetched. Make clear that the site is **not an official government or city website.**
- Make the pin as precise as datapoints allow. An approximate pin is better than none: the map is informational, it does not have to point at the building's entrance (user, December 16).

## User decisions

Settled:
- Portfolio first, possibly a civic project later.
- Start with Warsaw.
- Technology - Python, HTML and CSS. Ask the user if there are better options.
- Domain - `przetarg.fyi` bought at Spaceship on December 16, 2026 (about USD 5 a year, same price at renewal, WHOIS privacy included). Spaceship stays the registrar. DNS is not set up yet and the domain points nowhere: do not connect it until the site is ready to be public.
- Hosting - Wants to use AWS. Nothing has been set up yet. Do not yet create paid resources without the user's consent, keep the prototype local. Once viability is proven, AWS deployments are in order. 
- Notice language - Once prototype viability is proven, add an option to create an English translation via DeepL api, only on end-user's request, saved and cached once done.
- Repository and licence - A public GitHub repo with MIT.
- **Determinism (user, December 16): the whole workflow should be as deterministic as possible.** Prefer rules, official registers and lookup tables over judgement; every external response stays cached, so a rerun gives the same result; an LLM, if used at all, only for what the rules cannot resolve, and its output must pass the same checks.
- Approximate pins (a campus for one of its buildings, the centre of a park or parcel) are fine, and better than no pin. They are marked "Approximate" in the popup.
- Streets get a line and districts an area instead of no place on the map. A district takes clicks only on its outline, so the map inside it stays usable; notices sharing a street or district are listed in its popup.
- Republished tenders (a re-tender, or the same notice published twice) are shown once, as the newest notice; the older notice numbers are listed in its popup and links to them lead to it. `build_map.py` treats notices as one tender when the authority and works location are the same, the titles are at least 90% similar, and either the case reference is the same or they were published on different days. On December 16 this merged 3 pairs: SMB Jary 00570220 → 00584522, PWPW 00549889 → 00581361, ZGN Wola 00522909 → 00578971. It correctly keeps apart Ochota 00533294 / 00533668 (same title and day, different flats) and Praga-Północ 00517404 / 00517408 (parts I and II).

## Label review (December 16)

The user went through `review/label_review.csv` from the bottom up:
- `outside_warsaw`: all 31 confirmed.
- Random sample of addresses: the pins checked were correct. 8 closed notices did not appear, because the page ignored a "Show closed notices" box that the browser had restored as ticked after a reload (fixed in `map.js`).
- Duplicates, streets and districts, approximate pins: decided as above.
- Modelling: road sections as their end junctions (Białołęka) are fine; the playground at Dunikowskiego 3 is fine; the Orangery pinned at the building is "spot on".
- Joint projects with another town (Szachowa 1 + Gdańsk, 00554969): keep both pins. The Warsaw place is the main one: it comes first, and the map opens on it. The other town's pin is reachable with the place arrows and is tagged "Outside Warsaw".
- Address lists: almost complete. The fix was to add flat numbers (see `works_location`): Praga-Północ 00584151 has 10 parts but only 9 addresses, because parts VI and VII are flats 9 and 17 at Starzyńskiego 12. 16 notices now list their flats (172 places in all).
- ZGN Targówek 00544307 itself is incomplete: its 15 parts list flats 1–40, but the text for part XIII repeats part XII, so flats 33–35 appear nowhere in the notice. The map shows the 37 that do. They may be in the attachments.
- Bambusowa 5 / Kąkolowa 52 (00525089) is left without flats: its "pustostany nr 2, 3 i 4" run on across two buildings, so they look like item numbers, not flat numbers.
- `place_type`: student dorms are both residential and institutional (now `residential; institutional`). The sports fields depend on context; both labels stand. Bazar Różyckiego is public space. The cooperative's commercial pavilion (Surowieckiego 12, `residential`) is ambiguous: open question, possibly a sign that a commercial type is needed.
- Design-only notices (traffic organisation project, facade design) and the hospital LAN stay: the page is meant to aggregate all tenders later on.

## Later

- Automatic fetching of new notices and tender results.
- **All tenders, not only construction works** (user, December 16: the page is meant to aggregate all tenders later on). `fetch_bzp.py` now asks only for `OrderType=Works`.
- **Towns next to Warsaw** (the user's idea, prompted by a notice in Otwock): Pruszków, Piaseczno, Otwock and other towns around the city are close, well connected and add to the number of tenders. Needs: fetching authorities from those towns too (`fetch_bzp.py` filters by the authority's city), a way to label works there instead of `outside_warsaw`, and wider map bounds. `geocode.py` already handles cities other than Warsaw for addresses.
- Detecting the city from the notice text.
- Submitting the app to dane.gov.pl (Poland's open data portal).
- Talking to 10–15 subcontractors, if the project is meant to make money.
- **Deterministic labelling first** (replaces the hand labelling; see Determinism under User decisions):
  - Extract addresses, parcels and junctions from the notice fields with rules. `extract_addresses.py` finds every address in 64 of 73 `address` notices (December 16, exact official names). The 9 misses are not inflection: junctions and parcels (no pattern yet), "47 L" with a space, and addresses without "ul." or a flat number (SMB Jary, "przy budynku gen. W. Andersa 5").
  - **Done:** inflected street names become official register names. `inflection.py` holds suffix rules taken from the user's grammar summary `inflections/inflections` (noun and adjective endings, stem changes such as ręce → ręka, mieście → miasto, stołu → stół); they propose candidate base forms. `geocode.register_streets()` keeps only candidates that are words of an official name in the Warsaw street register (5,908 names), so "przy ul. Jagiellońskiej" → "ulica Jagiellońska" and a name either matches one street or is reported as ambiguous or unknown. Names with as many words as written win ("Wilcza" is not "Wilcza Łapa"); without a written type, "ulica" wins over a roundabout ("Starzyńskiego"); `STREET_ABBREVIATIONS` expands "KEN". Of the 102 street forms in the Warsaw notices, 100 resolve to one street; the other 2 are not Warsaw streets (Gdańsk's "Jaśkowa Dolina", a false match "Zgodnie z art.").
  - The SJP.PL dictionary was tried and dropped: too large to use, and its word-games list has no base forms. The user deleted it.
- **AI labelling, only as a fallback** for what the rules leave unresolved (agreed direction, not started):
  - An LLM reads the notice from `data/notices.jsonl` and returns JSON: city, places (address, parcel, junction, site, street, district, with street names in base form), precision, place type.
  - Deterministic checks verify it: every returned street or site must occur in the notice text, and geocoding must pass the existing street name, city and duplicate street checks.
  - Notices that pass go on the map; the rest go to a review queue.
  - Measure agreement with the 152 hand labels field by field before running it unattended. The user checks a sample of the hand labels first.
  - **Model choice: use a cheaper, faster model for the bulk extraction**, and possibly a stronger one only for notices that fail the checks. The user will look into the options and their prices before this is built.
- Connecting the domain to AWS, once the site is ready to be public:
  - Create a Route 53 hosted zone for `przetarg.fyi` (about USD 0.50 a month) and set its four nameservers at Spaceship. No transfer is needed.
  - Use Route 53 rather than Spaceship's DNS: the bare domain can point at CloudFront only through an alias record, which Route 53 supports natively.
  - Request the certificate for CloudFront in ACM in `us-east-1`, whatever region the rest runs in.
  - Before going public: automate fetching, replace OpenStreetMap's own tile servers (not meant for a public site's traffic), and have the user check the hand labels.
