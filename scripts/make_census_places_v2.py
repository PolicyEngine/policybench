"""Write policybench/census_places_v2.csv from the Census Bureau's gazetteer files.

    python scripts/make_census_places_v2.py COUNTIES.txt PLACES.txt

The two files are 2025_Gaz_counties_national.txt and 2025_Gaz_place_national.txt, from
www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer. A row is a code and a
plain name: five digits for a county, seven for a place. A name that two places of one
state share is left out, because a text couldn't say which of them it means. So is the
odd name with a comma or a bracket.
"""

import re
import sys
from collections import Counter
from pathlib import Path

OUT = Path(__file__).parents[1] / "policybench" / "census_places_v2.csv"
KIND = re.compile(r" (city|town|village|borough|CDP|municipality|corporation)$")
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
        # N is a city that its county's government has taken over, such as Louisville.
        if row["USPS"] != "PR" and row.get("FUNCSTAT") != "N":
            yield row["GEOID"], row["NAME"]


def main(counties, places):
    found = dict(rows(counties))
    plain = {}
    for code, name in rows(places):
        if name in JOINT:
            plain[code] = JOINT[name]
        elif KIND.search(name) and not re.search(r"[,()/]", name):
            plain[code] = KIND.sub("", name)
    count = Counter((code[:2], name) for code, name in plain.items())
    found |= {c: n for c, n in plain.items() if count[c[:2], n] == 1}
    lines = [f"{code},{name}" for code, name in sorted(found.items())]
    OUT.write_text("code,name\n" + "\n".join(lines) + "\n", encoding="utf-8")
    left = len(plain) - sum(len(code) == 7 for code in found)
    print(f"{len(lines)} names. {left} places share a name and are left out.")


if __name__ == "__main__":
    main(*sys.argv[1:])
