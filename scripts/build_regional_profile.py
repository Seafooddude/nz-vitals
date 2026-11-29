#!/usr/bin/env python3
"""Build data/regional_profile.json from the MBIE Regional Economic Activity download (all-data.csv).

The download is about 280 MB, so it is not kept in the repo. Run this by hand when MBIE publishes new figures
(regional GDP is annual, published around March):

    python scripts/build_regional_profile.py path/to/all-data.csv

Source: Ministry of Business, Innovation & Employment, Regional Economic Activity web tool (https://webrear.mbie.govt.nz/).
The figures come from Stats NZ regional GDP and business demography. All rows in the download are licensed CC BY 4.0.
The 16 regional councils are combined into the same 12 regions as the earnings data and the map.
"""
import csv
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "regional_profile.json"

GROUPS = {
    "Northland": ["Northland"], "Auckland": ["Auckland"], "Waikato": ["Waikato"], "Bay of Plenty": ["Bay of Plenty"],
    "Gisborne/Hawke's Bay": ["Gisborne", "Hawke's Bay"], "Taranaki": ["Taranaki"], "Manawatu-Whanganui": ["Manawatu-Wanganui"],
    "Wellington": ["Wellington"],
    "Nelson/Tasman/Marlborough/West Coast": ["Nelson", "Tasman", "Marlborough", "West Coast"],
    "Canterbury": ["Canterbury"], "Otago": ["Otago"], "Southland": ["Southland"],
}
# The migration tables have no row for the Manawatu-Wanganui region itself, so it is the sum of its districts there.
MW_DISTRICTS = ["Horowhenua", "Manawatu", "Palmerston North", "Rangitikei", "Ruapehu", "Tararua", "Wanganui"]
COUNCILS = {c for cs in GROUPS.values() for c in cs} | {"New Zealand"}
KEEP_AREAS = COUNCILS | set(MW_DISTRICTS)
TOP_INDUSTRIES = 6
# Not industries in the usual sense: taxes on products, and the rent owner-occupiers are assumed to pay themselves.
NOT_INDUSTRIES = ("GST on production", "owner-occupied property")


def main(path):
    gdp = defaultdict(dict)       # area -> year -> $ million
    pc = defaultdict(dict)        # area -> year -> GDP per capita, dollars
    biz = defaultdict(lambda: defaultdict(float))   # area -> year -> business units (all size bands)
    ind = defaultdict(lambda: defaultdict(dict))    # area -> year -> industry -> $ million
    retail = defaultdict(dict)      # area -> year (to June) -> retail sales, $ million
    dwell = defaultdict(dict)       # area -> year (to August) -> new dwelling consents per 10,000 people
    mig_int = defaultdict(dict)     # area -> year (to June) -> net international migration
    mig_dom = defaultdict(dict)     # area -> year (to June) -> net internal (between regions) migration
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["area"] not in KEEP_AREAS or r["transform"] != "original" or not r["value"]:
                continue
            a, y, v = r["area"], int(r["year"]), float(r["value"])
            if r["indicator"] == "GDP totals":
                gdp[a][y] = v
            elif r["indicator"] == "GDP per capita":
                pc[a][y] = v
            elif r["indicator"] == "businesses by employees":
                biz[a][y] += v
            elif r["indicator"] == "GDP by industry":
                ind[a][y][r["feature"]] = v
            elif r["indicator"] == "retail trade":
                retail[a][y] = v
            elif r["indicator"] == "new dwellings":
                dwell[a][y] = v
            elif r["indicator"] == "international migration":
                mig_int[a][y] = v
            elif r["indicator"] == "internal migration":
                mig_dom[a][y] = v
    if not gdp or not pc:
        sys.exit("No regional GDP rows found: is this the MBIE all-data.csv?")

    years = sorted(set.intersection(*[set(gdp[a]) & set(pc[a]) for a in COUNCILS]))
    byears = sorted(set.intersection(*[set(biz[a]) for a in COUNCILS]))
    latest, blatest = years[-1], byears[-1]
    iyear = max(y for y in ind["Auckland"] if all(y in ind[a] for a in COUNCILS))

    def combine(councils):
        """Sum GDP and business units; population is implied by GDP / GDP per capita, so each year lines up with MBIE's."""
        g, p, b = [], [], []
        for y in years:
            tot = sum(gdp[c][y] for c in councils)
            pop = sum(gdp[c][y] * 1e6 / pc[c][y] for c in councils)
            g.append(round(tot))
            p.append(round(tot * 1e6 / pop))
        for y in byears:
            b.append(round(sum(biz[c][y] for c in councils)))
        shares = defaultdict(float)
        for c in councils:
            for k, v in ind[c][iyear].items():
                shares[k] += v
        total = sum(shares.values())
        top = sorted((kv for kv in shares.items() if not kv[0].startswith(NOT_INDUSTRIES)), key=lambda kv: -kv[1])[:TOP_INDUSTRIES]
        return {"gdp": g, "gdpPerCapita": p, "businesses": b,
                "industries": [{"name": k, "share": round(v / total * 100, 1),
                                "nzShare": round(nz_ind.get(k, 0) / nz_total * 100, 1)} for k, v in top]}

    nz_ind = dict(ind["New Zealand"][iyear])
    nz_total = sum(nz_ind.values())
    regions = {name: combine(cs) for name, cs in GROUPS.items()}
    nz = combine(["New Zealand"])
    # sanity: regions should add up to New Zealand (the totals can differ a little because of rounding and 'regional not stated')
    for key in ("gdp", "businesses"):
        i = -1
        s = sum(r[key][i] for r in regions.values())
        if abs(s / nz[key][i] - 1) > 0.03:
            print(f"WARNING: regions add up to {s}, New Zealand is {nz[key][i]} ({key}); check the mapping.", file=sys.stderr)

    # ---- extras: latest figures for the regional map (retail sales, new dwelling consents, net migration) ----
    pop = {c: gdp[c][latest] * 1e6 / pc[c][latest] for c in COUNCILS}   # implied population, used to weight rates for merged regions

    def newest(table, councils, need=1):
        """Latest year that every council has, and the (year, ...) values back to `need` years earlier."""
        ys = set.intersection(*[set(table[c]) for c in councils])
        return max(ys) if ys else None

    def sum_series(table, councils, y):
        return sum(table[c][y] for c in councils)

    extras = {}
    ry = max(set.intersection(*[set(retail[c]) for c in COUNCILS]))
    extras["retail"] = {"year": ry, "yearEnd": "June", "back": 5,
        "national": {"value": retail["New Zealand"][ry], "before": retail["New Zealand"][ry - 5]},
        "regions": {n: {"value": round(sum_series(retail, cs, ry), 1), "before": round(sum_series(retail, cs, ry - 5), 1)} for n, cs in GROUPS.items()}}
    dy = max(set.intersection(*[set(dwell[c]) for c in COUNCILS]))

    def rate(cs, y):
        w = sum(pop[c] for c in cs)
        return sum(dwell[c][y] * pop[c] for c in cs) / w
    extras["dwellings"] = {"year": dy, "yearEnd": "August",
        "national": {"value": round(dwell["New Zealand"][dy], 1), "before": round(dwell["New Zealand"][dy - 1], 1)},
        "regions": {n: {"value": round(rate(cs, dy), 1), "before": round(rate(cs, dy - 1), 1)} for n, cs in GROUPS.items()}}
    def mig_councils(cs):
        return MW_DISTRICTS if cs == ["Manawatu-Wanganui"] else cs
    all_mig = {c for cs in GROUPS.values() for c in mig_councils(cs)} | {"New Zealand"}
    my = max(set.intersection(*[set(mig_int[c]) & set(mig_dom[c]) for c in all_mig]))
    extras["migration"] = {"year": my, "yearEnd": "June",
        "national": {"international": mig_int["New Zealand"][my]},
        "regions": {n: {"international": round(sum_series(mig_int, mig_councils(cs), my)), "internal": round(sum_series(mig_dom, mig_councils(cs), my)),
                        "population": round(sum(pop[c] for c in cs))} for n, cs in GROUPS.items()}}

    out = {
        "extras": extras,
        "updated": date.today().isoformat(),
        "title": "Regional economic profile",
        "source": "Ministry of Business, Innovation & Employment (Regional Economic Activity), from Stats NZ data",
        "url": "https://webrear.mbie.govt.nz/",
        "licence": "CC BY 4.0",
        "gdpYears": years, "gdpPeriod": f"year to March {latest}",
        "businessYears": byears, "industryYear": iyear,
        "national": nz, "regions": regions,
    }
    OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1024} KB): GDP {years[0]}-{latest}, business units {byears[0]}-{blatest}, industries {iyear}.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
