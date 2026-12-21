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
    "soviet union": "Russia", "ussr": "Russia",
}
# Natural Earth's country names in places.json, where they differ from world-atlas's
PLACE_COUNTRY = {"United States of America": ["united states of america", "united states"],
                 "United Kingdom": ["united kingdom"]}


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
    n = norm(name).removeprefix("the ")
    if not n:
        return None
    by = {norm(k): k for k in countries()}
    hit = by.get(n) or COUNTRY_ALIASES.get(n)
    return hit if hit in countries() else None


def place(name: str, within: str = "") -> dict | None:
    """{lat, lon, country} for a city or town, or None. The biggest place of that name; within (a
    country or a state/region) narrows it, and when nothing of that name is there it is None,
    never a namesake elsewhere ('Paris', 'Texas' is not Paris, France). A country's own name gives
    its centre."""
    n = norm(name)
    if not n:
        return None
    if "," in str(name) and not within and n not in _places():   # "Orlando, Florida" (but "Washington, D.C." is a name)
        first, rest = [x.strip() for x in str(name).split(",", 1)]
        return place(first, rest)
    if not within and country(name):
        k = country(name)
        return {"lat": countries()[k]["lat"], "lon": countries()[k]["lon"], "country": k}
    hits = [h for h in _places().get(n, []) if h[0] != "Antarctica" or "antarctic" in norm(within)]
    def inside(hits, area):
        w = {norm(area), norm(country(area) or "")} - {""}
        w |= {norm(x) for x in PLACE_COUNTRY.get(country(area) or "", [])}
        return [h for h in hits if norm(h[0]) in w or norm(h[1]) in w]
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
