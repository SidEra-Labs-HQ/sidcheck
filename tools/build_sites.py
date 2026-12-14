"""Build a list of small-business websites for a SidCheck study, from OpenStreetMap.

  python tools/build_sites.py --out study/sites.csv

OpenStreetMap is a free public map that many businesses are listed on, often with their own website. This takes
businesses of 10 kinds that people book or buy from, in 9 cities in the UK and US, and picks 10 of each kind,
spread across the cities. It leaves out chains (anything OSM tags with a brand, or whose website shows up more
than once), pages on booking platforms or social media (they aren't the business's own site), and public bodies.
The same command picks the same sites again, as long as the map data hasn't changed.

Map data © OpenStreetMap contributors, available under the Open Database License (ODbL).
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

# The main Overpass server, then public mirrors, tried in turn when one is busy.
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]

KINDS = {   # kind: OSM tag
    "dentist": 'amenity="dentist"',
    "clinic": 'amenity="clinic"',
    "physio": 'healthcare="physiotherapist"',
    "vet": 'amenity="veterinary"',
    "hairdresser": 'shop="hairdresser"',
    "beauty": 'shop="beauty"',
    "restaurant": 'amenity="restaurant"',
    "guest house": 'tourism="guest_house"',
    "gym": 'leisure="fitness_centre"',
    "florist": 'shop="florist"',
}
CITIES = {  # south, west, north, east
    "London": (51.45, -0.20, 51.56, 0.00),
    "Manchester": (53.44, -2.30, 53.52, -2.19),
    "Bristol": (51.42, -2.65, 51.50, -2.53),
    "Leeds": (53.77, -1.62, 53.83, -1.50),
    "Glasgow": (55.83, -4.32, 55.89, -4.20),
    "Austin": (30.22, -97.80, 30.32, -97.69),
    "Denver": (39.69, -105.02, 39.78, -104.93),
    "Portland": (45.48, -122.72, 45.56, -122.62),
    "Boston": (42.33, -71.12, 42.38, -71.03),
}
NOT_OWN_SITE = ("facebook.", "instagram.", "twitter.", "x.com", "linkedin.", "tiktok.", "yelp.", "google.", "goo.gl",
                "linktr.ee", "fresha.", "treatwell.", "booksy.", "vagaro.", "opentable.", "resy.", "tripadvisor.",
                "booking.com", "airbnb.", "squareup.", "square.site", "wixsite.", "business.site", "setmore.",
                "ubereats.", "deliveroo.", "just-eat.", "doordash.", "grubhub.", "student.com", "hotels.com",
                "expedia.", "zocdoc.", "mindbodyonline.", "classpass.", "etsy.", "shopify.com", "toasttab.")
# Public bodies: gov, nhs, edu and military addresses, including names like denvergov.org or nhsggc.org.uk.
PUBLIC = re.compile(r"(^|\.)(nhs[a-z]*|[a-z]*gov)\.|\.(gov|edu|mil)(\.[a-z]{2})?$")
# Addresses like /locations/denver or /branches/leeds belong to businesses with many sites.
# So do addresses that name one city among several, like /contact-us/glasgow or /our-practices/glasgow.
CHAIN_PATH = re.compile(r"/([a-z]+-)?(locations?|branch(es)?|studios?|clinics|practices|stores|salons)/|"
                        r"/contact(-us)?/[a-z-]+", re.I)


def fetch(city, bbox):
    box = ",".join(map(str, bbox))
    parts = "".join(f"nwr[{tag}][website]({box});" for tag in KINDS.values())
    q = f"[out:json][timeout:120];({parts});out tags;"
    body = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(2):
        for server in OVERPASS:
            req = urllib.request.Request(server, data=body, headers={"User-Agent": "sidcheck-study-list-builder"})
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    return json.load(r)["elements"]
            except Exception as e:
                print(f"  {city}: {urllib.parse.urlparse(server).hostname}: {e}", file=sys.stderr)
                time.sleep(5)
        time.sleep(30)
    raise SystemExit(f"Couldn't get map data for {city}.")


def kind_of(tags):
    for kind, tag in KINDS.items():
        k, v = tag.replace('"', "").split("=")
        if tags.get(k) == v:
            return kind


def domain(url):
    host = urllib.parse.urlparse(url if "://" in url else "https://" + url).hostname or ""
    return host.lower().removeprefix("www.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="study/sites.csv")
    ap.add_argument("--per-kind", type=int, default=10)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--cache", default="study/osm-cache.json", help="raw map data is kept here and reused")
    ap.add_argument("--refresh", action="store_true", help="download the map data again even if it's cached")
    a = ap.parse_args()

    # Each city is saved as soon as it arrives, so a failed run only has to fetch what's missing.
    raw = {}
    if os.path.exists(a.cache) and not a.refresh:
        with open(a.cache, encoding="utf-8") as fh:
            raw = json.load(fh)
    missing = [c for c in CITIES if c not in raw]
    if raw and not missing:
        print(f"Using map data saved in {a.cache} (--refresh to download again)", file=sys.stderr)
    for city in missing:
        raw[city] = fetch(city, CITIES[city])
        print(f"{city}: {len(raw[city])} places with a website", file=sys.stderr)
        os.makedirs(os.path.dirname(a.cache) or ".", exist_ok=True)
        with open(a.cache + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        os.replace(a.cache + ".tmp", a.cache)
        time.sleep(5)   # be gentle with the free Overpass service
    raw = {c: raw[c] for c in CITIES}

    found = []
    for city, els in raw.items():
        for el in els:
            t = el.get("tags", {})
            url = t.get("website", "").split(";")[0].strip()
            kind = kind_of(t)
            if url and kind:
                found.append({"url": url, "kind": kind, "city": city, "name": t.get("name", ""),
                              "brand": bool(t.get("brand") or t.get("brand:wikidata"))})

    counts = Counter(domain(f["url"]) for f in found)
    dropped = Counter()
    pool = defaultdict(lambda: defaultdict(list))
    for f in found:
        d = domain(f["url"])
        if not d or "." not in d:
            dropped["no usable address"] += 1
        elif f["brand"]:
            dropped["chain (brand tag)"] += 1
        elif counts[d] > 1:
            dropped["chain (same website more than once)"] += 1
        elif PUBLIC.search(d):
            dropped["public body"] += 1
        elif CHAIN_PATH.search(urllib.parse.urlparse(f["url"] if "://" in f["url"] else "https://" + f["url"]).path + "/"):
            dropped["chain (one branch's page on a bigger site)"] += 1
        elif any(x in d or x in f["url"].lower() for x in NOT_OWN_SITE):
            dropped["booking platform or social media"] += 1
        else:
            pool[f["kind"]][f["city"]].append(f)

    rng = random.Random(a.seed)
    chosen = []
    for kind in KINDS:
        by_city = pool[kind]
        for lst in by_city.values():
            lst.sort(key=lambda f: f["url"])
            rng.shuffle(lst)
        picked, cities = [], sorted(by_city)
        while len(picked) < a.per_kind and any(by_city[c] for c in cities):
            for c in cities:          # one from each city in turn, so no city dominates
                if by_city[c] and len(picked) < a.per_kind:
                    picked.append(by_city[c].pop())
        chosen += picked
        print(f"{kind}: picked {len(picked)} from {sum(len(v) for v in by_city.values()) + len(picked)}", file=sys.stderr)

    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        fh.write("# Small-business websites for a SidCheck study. Built by tools/build_sites.py.\n")
        fh.write("# Map data (c) OpenStreetMap contributors, ODbL.\n")
        w = csv.writer(fh)
        w.writerow(["url", "category", "city", "name"])
        for f in chosen:
            url = f["url"] if "://" in f["url"] else "https://" + f["url"]
            w.writerow([url, f["kind"], f["city"], f["name"]])
    print(f"\nWrote {len(chosen)} sites to {a.out}", file=sys.stderr)
    for why, n in dropped.most_common():
        print(f"  left out: {n} {why}", file=sys.stderr)


if __name__ == "__main__":
    main()
