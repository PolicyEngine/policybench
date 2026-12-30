"""Write policybench/census_places_v2.csv from the Census Bureau's gazetteer files.

    python scripts/make_census_places_v2.py COUNTIES.txt PLACES.txt PLACES_BY_COUNTY.txt

The first two are 2025_Gaz_counties_national.txt and 2025_Gaz_place_national.txt, from
www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer. The third is
www2.census.gov/geo/docs/reference/codes2020/national_place_by_county2020.txt.

A row is a code, a plain name, and for a place the counties it lies in. A county's code
has five digits, a place's seven. A name that two places of one state share is left out,
because a text couldn't say which of them it means. So is the odd name with a comma or a
bracket, and a place that is newer than the third file. Connecticut has its eight
counties, as in the engine, and not the regions that took their place in 2022.
"""

import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).parents[1] / "policybench" / "census_places_v2.csv"
KIND = re.compile(
    r" (city and borough|city|town|village|borough|CDP|municipality|corporation)$"
)
# Cities that share a government with their county.
JOINT = {
    "Anaconda-Deer Lodge County": "Anaconda",
    "Athens-Clarke County unified government (balance)": "Athens",
    "Augusta-Richmond County consolidated government (balance)": "Augusta",
    "Butte-Silver Bow (balance)": "Butte",
    "Hartsville/Trousdale County": "Hartsville",
    "Indianapolis city (balance)": "Indianapolis",
    "Lexington-Fayette urban county": "Lexington",
    "Louisville/Jefferson County metro government (balance)": "Louisville",
    "Macon-Bibb County": "Macon",
    "Milford city (balance)": "Milford",
    "Nashville-Davidson metropolitan government (balance)": "Nashville",
    "New York city": "New York City",
    "Carson City": "Carson City",
    "Princeton": "Princeton",
}


def rows(path):
    head, *lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    names = [name.strip() for name in head.split("|")]
    for line in lines:
        row = dict(zip(names, map(str.strip, line.split("|")), strict=False))
        # The old city of Louisville, whose name the joint government has too.
        if row["USPS"] != "PR" and row["GEOID"] != "2148000":
            yield row["GEOID"], row["NAME"]


def main(counties, places, places_by_county):
    lies_in = defaultdict(set)
    found = {code: name for code, name in rows(counties) if code[:2] != "09"}
    with Path(places_by_county).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter="|"):
            state, county = row["STATEFP"], row["COUNTYFP"]
            lies_in[state + row["PLACEFP"]].add(county)
            if state == "09":
                found[state + county] = row["COUNTYNAME"]
    plain = {}
    for code, name in rows(places):
        if name in JOINT:
            plain[code] = JOINT[name]
        elif KIND.search(name) and not re.search(r"[,()/]", name):
            plain[code] = KIND.sub("", name)
    count = Counter((code[:2], name) for code, name in plain.items())
    one = {c: n for c, n in plain.items() if count[c[:2], n] == 1}
    found |= {c: n for c, n in one.items() if c in lies_in}
    lines = [
        f"{code},{name},{' '.join(sorted(lies_in.get(code, ())))}"
        for code, name in sorted(found.items())
    ]
    OUT.write_text("code,name,counties\n" + "\n".join(lines) + "\n", encoding="utf-8")
    new = len(one) - sum(len(code) == 7 for code in found)
    print(f"{len(lines)} names. Left out: {len(plain) - len(one)} shared, {new} new.")


if __name__ == "__main__":
    main(*sys.argv[1:])
