"""Where things are, for the map shots: city names to coordinates (Natural Earth's 7,300
populated places, public domain) and country names to the shapes the map draws (Natural Earth's
countries, as world-atlas ships them), with the usual other names for both."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"

# Other names people use for the countries (world-atlas names them as Natural Earth does)
COUNTRY_ALIASES = {
    "usa": "United States of America", "us": "United States of America", "u.s.": "United States of America",
    "united states": "United States of America", "america": "United States of America",
    "uk": "United Kingdom", "britain": "United Kingdom", "great britain": "United Kingdom",
    "england": "United Kingdom", "scotland": "United Kingdom", "wales": "United Kingdom",
    "south korea": "South Korea", "korea": "South Korea", "republic of korea": "South Korea",
    "north korea": "North Korea", "czech republic": "Czechia", "drc": "Dem. Rep. Congo",
    "democratic republic of the congo": "Dem. Rep. Congo", "congo-kinshasa": "Dem. Rep. Congo",
    "republic of the congo": "Congo", "bosnia": "Bosnia and Herz.", "bosnia and herzegovina": "Bosnia and Herz.",
    "uae": "United Arab Emirates", "emirates": "United Arab Emirates", "holland": "Netherlands",
    "the netherlands": "Netherlands", "russia": "Russia", "russian federation": "Russia", "ivory coast": "Côte d'Ivoire",
    "cote d'ivoire": "Côte d'Ivoire", "dominican republic": "Dominican Rep.", "central african republic": "Central African Rep.",
    "south sudan": "S. Sudan", "equatorial guinea": "Eq. Guinea", "solomon islands": "Solomon Is.",
    "taiwan": "Taiwan", "hong kong": "Hong Kong", "macau": "Macao", "vatican": "Vatican",
    "burma": "Myanmar", "swaziland": "eSwatini", "eswatini": "eSwatini", "east timor": "Timor-Leste",
    "turkey": "Turkey", "turkiye": "Turkey", "persia": "Iran", "west germany": "Germany", "east germany": "Germany",
    "soviet union": "Russia", "ussr": "Russia", "northern ireland": "United Kingdom", "republic of ireland": "Ireland",
    "prc": "China", "people's republic of china": "China", "viet nam": "Vietnam", "vatican city": "Vatican", "trinidad": "Trinidad and Tobago",
    "democratic republic of congo": "Dem. Rep. Congo", "dr congo": "Dem. Rep. Congo", "north macedonia": "Macedonia",
    "bvi": "British Virgin Is.", "us virgin islands": "U.S. Virgin Is.", "turks and caicos": "Turks and Caicos Is.",
    # and as places.json (the same Natural Earth, another table) spells them
    "congo kinshasa": "Dem. Rep. Congo", "congo brazzaville": "Congo", "guinea bissau": "Guinea-Bissau",
    "hong kong sar": "Hong Kong", "macau sar": "Macao", "cape verde": "Cabo Verde", "antigua and barbuda": "Antigua and Barb.",
    "cayman islands": "Cayman Is.", "british virgin islands": "British Virgin Is.", "united states virgin islands": "U.S. Virgin Is.",
    "turks and caicos islands": "Turks and Caicos Is.", "cook islands": "Cook Is.", "falkland islands": "Falkland Is.",
    "faroe islands": "Faeroe Is.", "federated states of micronesia": "Micronesia", "french polynesia": "Fr. Polynesia",
    "marshall islands": "Marshall Is.", "necw zealand": "New Zealand", "northern cyprus": "N. Cyprus",
    "northern mariana islands": "N. Mariana Is.", "western sahara": "W. Sahara", "st vincent and the grenadines": "St. Vin. and Gren.",
}
PART_OF = {"Hong Kong": "China", "Macao": "China", "Puerto Rico": "United States of America"}   # "Hong Kong" in "China"
# Names people use for a city that the atlas has under another, and the short forms of states and provinces
CITY_ALIASES = {"washington": "washington dc", "new york city": "new york", "nyc": "new york", "peking": "beijing",
                "saigon": "ho chi minh city", "quebec city": "quebec", "macao": "macau"}
STATES = dict(x.split(":") for x in (
    "al:alabama ak:alaska az:arizona ar:arkansas ca:california co:colorado ct:connecticut de:delaware dc:district_of_columbia "
    "fl:florida ga:georgia hi:hawaii id:idaho il:illinois in:indiana ia:iowa ks:kansas ky:kentucky la:louisiana me:maine "
    "md:maryland ma:massachusetts mi:michigan mn:minnesota ms:mississippi mo:missouri mt:montana ne:nebraska nv:nevada "
    "nh:new_hampshire nj:new_jersey nm:new_mexico ny:new_york nc:north_carolina nd:north_dakota oh:ohio ok:oklahoma or:oregon "
    "pa:pennsylvania ri:rhode_island sc:south_carolina sd:south_dakota tn:tennessee tx:texas ut:utah vt:vermont va:virginia "
    "wa:washington wv:west_virginia wi:wisconsin wy:wyoming on:ontario qc:quebec bc:british_columbia ab:alberta").split())


def norm(s: str) -> str:
    """Lower case, no accents, single spaces: how names are compared."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    s = " ".join(re.sub(r"[^a-z0-9' -]", " ", s.lower().replace(".", "")).split())
    return re.sub(r"\b(saint|sainte|ste)\b", "st", s)   # St. Louis, Saint Louis


@lru_cache(maxsize=1)
def countries() -> dict:
    """{name: {lon, lat, bounds: [[west, south], [east, north]]}} (the country's largest part)."""
    return json.loads((DATA / "countries.json").read_text())["countries"]


@lru_cache(maxsize=1)
def _places() -> dict:
    """{normalised name: [(country, region, lat, lon, population), ...]}"""
    out = {}
    for names, country, region, lat, lon, pop in json.loads((DATA / "places.json").read_text())["places"]:
        for n in names:
            out.setdefault(norm(n), []).append((country, region, lat, lon, pop))
    return out


def country(name: str) -> str | None:
    """The map's own name for a country, or None."""
    n = norm(str(name or "").replace("&", " and ")).removeprefix("the ")
    if not n:
        return None
    by = {norm(k): k for k in countries()}
    hit = by.get(n) or COUNTRY_ALIASES.get(n)
    return hit if hit in countries() else None


@lru_cache(maxsize=None)
def _states() -> dict:
    """{a US state's or a Canadian province's name: {lat, lon, country}}: the middle of its towns."""
    out = {}
    for s in {v.replace("_", " ") for v in STATES.values()} - {"washington", "district of columbia"}:   # (Washington: the city)
        towns = [h for hits in _places().values() for h in hits if norm(h[1]) == s and h[0] in ("United States of America", "Canada")]
        if towns and s not in {norm(k) for k in ("New York", "Quebec")}:   # (those two are the city of that name)
            out[s] = {"lat": round(sum(h[2] for h in towns) / len(towns), 3), "lon": round(sum(h[3] for h in towns) / len(towns), 3), "country": towns[0][0]}
    return out


def _state(n: str, within: str) -> dict | None:
    """A state given as a place: itself, never a town of that name elsewhere ("Florida" was pinned in Uruguay, "Montana" in
    Bulgaria). "Georgia" is the country unless it is said to be in the US."""
    hit = _states().get(n)
    return hit if hit and (country(within) == hit["country"] if within else not country(n)) else None


def near(name: str, area: str = "") -> dict | None:
    """place, for the town a site is near: in the state or country the site is in when there is one of that name there
    ("near Portland", in Maine). A town over the border is fine for a site in a country (the Strait of Hormuz, near
    Dubai), but a site in a US state is not near a Paris in France."""
    hit = place(name, area) or place(name)
    home = _states().get(STATES.get(norm(area), norm(area)).replace("_", " "))
    return None if hit and home and hit["country"] != home["country"] else hit


def place(name: str, within: str = "") -> dict | None:
    """{lat, lon, country} for a city or town, or None. The biggest place of that name; within (a
    country or a state/region) narrows it, and when nothing of that name is there it is None,
    never a namesake elsewhere ('Paris', 'Texas' is not Paris, France). A country's own name gives
    its centre."""
    n = norm(name)
    if not n:
        return None
    state = _state(n, within)
    if state:
        return state
    if "," in str(name) and not within and n not in _places():   # "Orlando, Florida" (but "Washington, D.C." is a name)
        first, rest = [x.strip() for x in str(name).split(",", 1)]
        return place(first, rest)
    if not within and country(name):
        k = country(name)
        return {"lat": countries()[k]["lat"], "lon": countries()[k]["lon"], "country": k}
    if n not in _places():
        n = CITY_ALIASES.get(n, n)
    hits = [h for h in _places().get(n, []) if h[0] != "Antarctica" or "antarctic" in norm(within)]
    def inside(hits, area):
        w = {norm(area), STATES.get(norm(area), "").replace("_", " ")} - {""}
        land = country(area)
        return [h for h in hits if norm(h[0]) in w or norm(h[1]) in w or (land and land in (country(h[0]), PART_OF.get(country(h[0]))))]
    if within:
        found = inside(hits, within)
        if not found and "," in str(within):   # "Florida, USA": in every one of them
            found = hits
            for area in str(within).split(","):
                found = inside(found, area.strip())
        hits = found
    if not hits:
        return None
    c, _, lat, lon, _ = max(hits, key=lambda h: h[4])
    return {"lat": lat, "lon": lon, "country": c}
