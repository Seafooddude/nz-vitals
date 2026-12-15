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
OUT_METRICS = Path(__file__).resolve().parent.parent / "data" / "regional_metrics.json"

# Further series from the same download. agg: "sum" adds the councils (counts, dollars); "wavg" is a population-weighted
# average (rates, indices, averages); "gdp" weights by regional GDP. feature: use only that feature, else add all features.
# "unit" is the name the site's formatter uses. Every group and metric here becomes a tab or a chart on the site.
METRIC_GROUPS = [
    {"id": "housing", "title": "Housing", "blurb": "Rents, affordability and new homes for each region."},
    {"id": "work", "title": "Work and income", "blurb": "Jobs, household incomes and living standards for each region."},
    {"id": "visitors", "title": "Visitors", "blurb": "How much each region depends on visitors, and how far tourism has recovered."},
    {"id": "farming", "title": "Farming", "blurb": "How much of each region's economy and land is in farming."},
    {"id": "crime", "title": "Crime", "blurb": "Recorded victimisations per 10,000 people in each region.",
     "source": "New Zealand Police, via the Ministry of Business, Innovation & Employment (Regional Economic Activity)", "url": "https://webrear.mbie.govt.nz/", "licence": "CC BY 4.0"},
    {"id": "education", "title": "Education", "blurb": "How many school leavers have NCEA level 2 and level 3 in each region.",
     "source": "Ministry of Education, via the Ministry of Business, Innovation & Employment (Regional Economic Activity)", "url": "https://webrear.mbie.govt.nz/", "licence": "CC BY 4.0"},
]
METRICS = [
    # housing
    dict(id="rent", ind="mean weekly rent", group="housing", label="Mean weekly rent", unit="NZ$/wk", agg="wavg",
         note="The average weekly rent on new tenancy bonds lodged during the year (year to August), from the Ministry of Business, Innovation & Employment's bond database. It reflects what new tenants pay, so it moves faster than rents across all existing tenancies.",
         why="Rent is the biggest regular cost for about a third of households. Rising rents faster than incomes squeeze budgets and push people out of high-cost regions."),
    dict(id="consents", ind="new building consents", feature="dwelling units", group="housing", label="New dwelling consents", unit="units", agg="sum",
         note="The number of new homes (houses, flats, apartments, townhouses and retirement village units) given a building consent in the year to August, from Stats NZ. A consent is an approval, not a completed home.",
         why="Consents are the leading indicator of new housing supply. They fall in downturns and rise as credit and confidence recover, and supply is central to housing affordability."),
    dict(id="dwellings", ind="new dwellings", group="housing", label="New dwellings per 10,000 people", unit="units", agg="wavg",
         note="New dwelling consents per 10,000 residents, year to August. Dividing by population makes regions of different sizes comparable and goes back to 1966 for New Zealand.",
         why="It shows how fast the housing stock is being added to relative to population. Long swings in this rate line up with the housing booms and slumps of the past 60 years."),
    dict(id="rent_aff", ind="rent affordability index", group="housing", label="Rent affordability, change since 2012", unit="ratio", agg="wavg",
         note="How rents have moved against local household incomes since 2012, where the March 2012 quarter is 1. Above 1, rents in that region have grown more slowly than incomes there since 2012; below 1, faster. From the Ministry of Housing and Urban Development, year to March. This is a measure of change, not of level: it cannot say whether one region is cheaper than another, because every region starts from its own 2012 base. A region with high rents can show a high value simply because incomes there have grown faster.",
         why="Affordability is what decides whether people can house themselves where the work is. Read it as a direction of travel for each region against its own past, not as a league table."),
    dict(id="mort_aff", ind="mortgage affordability index", group="housing", label="Mortgage affordability, change since 2012", unit="ratio", agg="wavg",
         note="How mortgage repayments on a typical home have moved against local household incomes since 2012, where the March 2012 quarter is 1. Above 1, repayments have grown more slowly than incomes in that region; below 1, faster. It moves with mortgage rates as well as with prices and incomes. From the Ministry of Housing and Urban Development, year to March. This is a measure of change, not of level, and regions cannot be ranked against each other on it.",
         why="Affordability is what decides whether people can house themselves where the work is. Read it as a direction of travel for each region against its own past, not as a league table."),
    dict(id="dep_aff", ind="deposit affordability index", group="housing", label="Deposit affordability, change since 2012", unit="ratio", agg="wavg",
         note="How the deposit needed for a typical home has moved against local household incomes since 2012, where the March 2012 quarter is 1. Above 1, deposits have grown more slowly than incomes in that region; below 1, faster. From the Ministry of Housing and Urban Development, year to March. This is a measure of change, not of level, and regions cannot be ranked against each other on it.",
         why="Affordability is what decides whether people can house themselves where the work is. Read it as a direction of travel for each region against its own past, not as a league table."),
    # work and income
    dict(id="employment_rate", ind="employment rate", group="work", label="Employment rate", unit="%", agg="wavg",
         note="The share of the working-age population in a job, annual average to June, from Stats NZ's Household Labour Force Survey. Regional figures are survey estimates, so small differences are not meaningful.",
         why="It shows how much of the population is working, which depends on both jobs and the age mix of a region."),
    dict(id="participation_rate", ind="labour force participation rate", group="work", label="Labour force participation rate", unit="%", agg="wavg",
         note="The share of the working-age population in a job or looking for one, annual average to June, from Stats NZ's Household Labour Force Survey.",
         why="Low participation can mean an older population, or discouraged workers who have stopped looking."),
    dict(id="unemployment_rate", ind="unemployment rate", group="work", label="Unemployment rate", unit="%", agg="wavg",
         note="The share of the labour force without a job and looking for one, annual average to June, from Stats NZ's Household Labour Force Survey. Stats NZ does not publish this for every region, so some regions are left blank.",
         why="It is the clearest regional gauge of a weak labour market."),
    dict(id="underutilisation", ind="underutilisation rate", group="work", label="Underutilisation rate", unit="%", agg="wavg",
         note="Unemployed people, people who want more hours and people available for work but not looking, as a share of the extended labour force. Annual average to June, from Stats NZ.",
         why="It is a broader measure of spare labour capacity than unemployment alone."),
    dict(id="neet", ind="NEET rate", group="work", label="Young people not in work or study", unit="%", agg="wavg",
         note="The share of 15-24 year olds not in employment, education or training (the NEET rate), annual average to June, from Stats NZ. Stats NZ does not publish this for every region.",
         why="Long spells outside work and study early in life can reduce lifetime earnings, so it is watched as a sign of lost potential."),
    dict(id="income_median", ind="household income (median)", group="work", label="Median household income", unit="NZ$", agg="wavg",
         note="The middle annual household income, year to June, estimated by the Ministry of Business, Innovation & Employment from Stats NZ's income survey and census. In current prices, so it is not adjusted for inflation.",
         why="It shows what a typical household has to spend, which GDP per person cannot."),
    dict(id="income_mean", ind="household income (mean)", group="work", label="Average household income", unit="NZ$", agg="wavg",
         note="The average annual household income, year to June, estimated by the Ministry of Business, Innovation & Employment. In current prices. The average is pulled up by high earners, so compare it with the median.",
         why="A gap between the average and the median shows how unequal incomes are within a region."),
    dict(id="deprivation", ind="deprivation index", group="work", label="Deprivation index", unit="dec1", agg="wavg",
         note="The population-weighted average of the New Zealand Index of Deprivation, which scores small areas from 1 (least deprived) to 10 (most deprived), from census data. A higher number means more deprivation. It is updated after each census.",
         why="It combines income, jobs, housing, education and other measures into one picture of disadvantage."),
    dict(id="internet", ind="internet", group="work", label="Households with internet", unit="%", agg="wavg",
         note="The share of households with internet access at home, from the census. It is updated after each census.",
         why="Home internet access is increasingly needed for work, study and services."),
    dict(id="cars", ind="new car registrations", group="work", label="New car registrations", unit="units", agg="sum",
         note="The number of new cars first registered in the year to December, from NZTA.",
         why="Car purchases are a big-ticket spending decision, so they are an early sign of household and business confidence."),
    # visitors and farming
    dict(id="guest_nights", ind="guest nights per capita", group="visitors", label="Guest nights per resident", unit="dec1", agg="wavg",
         note="Nights spent in commercial accommodation per resident, year to August, from Stats NZ's accommodation survey. A high figure shows a region that depends on visitors.",
         why="It shows how much visitors matter to a regional economy, and how far tourism has recovered since the border closures of 2020."),
    dict(id="occupancy", ind="accommodation occupancy rate", group="visitors", label="Accommodation occupancy rate", unit="%", agg="wavg",
         note="The share of available accommodation capacity that was occupied, year to August, from Stats NZ's accommodation survey.",
         why="Occupancy tells operators and investors whether there is room for more beds or whether capacity is being wasted."),
    dict(id="tourism_spend", ind="tourism spend", group="visitors", label="Tourism spend", unit="NZ$m", agg="sum",
         note="Spending by visitors in each region, year to August, from the Ministry of Business, Innovation & Employment's Monthly Regional Tourism Estimates. It includes both domestic and international visitors.",
         why="It is a direct measure of how much visitors add to a regional economy."),
    dict(id="intl_visits", ind="international visits", group="visitors", label="International visits", unit="units", agg="sum",
         note="The number of visits by international visitors to each region, year to June, from the International Visitor Survey. One visitor can visit several regions, so regions do not add up to the national total of arrivals.",
         why="It shows which regions benefit most from overseas visitors."),
    dict(id="ag_share", ind="agricultural share of regional GDP", group="farming", label="Agriculture's share of GDP", unit="%", agg="gdp",
         note="Agriculture's share of regional GDP, year to March, from Stats NZ's regional GDP. It shows how much a region's economy rides on farm incomes and commodity prices.",
         why="Regions that rely on farming feel dairy and meat price swings far more than the rest of the country."),
    dict(id="farm_area", ind="area in farms", group="farming", label="Area in farms", unit="ha", agg="sum",
         note="The land area in farms (in hectares), year to June, from Stats NZ's agricultural production statistics.",
         why="Changes in farmland show the shift between farming, forestry and urban growth."),
    # crime and education
    dict(id="crime_total", ind="crime victimisation", group="crime", label="Crime victimisations per 10,000 people", unit="units", agg="wavg",
         note="Victimisations recorded by New Zealand Police in the calendar year, per 10,000 residents: burglary, theft, vehicle theft, robbery, assault, sexual assault and illegal use of property added together. It counts offences that police recorded, so it also reflects how many people report crime.",
         why="It is the broadest regional measure of how much crime people experience. Using a rate per 10,000 people makes regions of different sizes comparable."),
    dict(id="crime_burglary", ind="crime victimisation", feature="unlawful entry with intent/burglary", group="crime", label="Burglary per 10,000 people", unit="units", agg="wavg",
         note="Victimisations for unlawful entry with intent (burglary) recorded by New Zealand Police in the calendar year, per 10,000 residents.",
         why="Burglary is a crime against homes and businesses, and it strongly affects how safe people feel."),
    dict(id="crime_vehicle", ind="crime victimisation", feature="motor vehicle theft", group="crime", label="Motor vehicle theft per 10,000 people", unit="units", agg="wavg",
         note="Victimisations for motor vehicle theft recorded by New Zealand Police in the calendar year, per 10,000 residents.",
         why="Vehicle theft is concentrated in some regions and changes quickly, so it shows where a problem is growing."),
    dict(id="crime_assault", ind="crime victimisation", feature="assault", group="crime", label="Assault per 10,000 people", unit="units", agg="wavg",
         note="Victimisations for assault recorded by New Zealand Police in the calendar year, per 10,000 residents. It is under-reported, especially family violence.",
         why="Assault is the main measure of violent crime against people. Recorded rates partly reflect willingness to report."),
    dict(id="leavers_l2", ind="school leavers by NCEA level", num="NCEA level 2", den=["NCEA level 2", "below NCEA level 2"], group="education",
         label="School leavers with NCEA level 2 or above", unit="%", agg="ratio",
         note="The share of students leaving school in the year who had at least NCEA level 2 or an equivalent qualification, from the Ministry of Education (calendar year). Level 2 is the usual minimum for further study and many jobs. For regions made of several councils, the figure is worked out from the combined number of leavers, not by averaging.",
         why="Leaving school with level 2 is a basic gateway to higher study and better-paid work, and the share differs a lot between regions."),
    dict(id="leavers_l3", ind="school leavers by NCEA level", num="NCEA level 3", den=["NCEA level 3", "below NCEA level 3"], group="education",
         label="School leavers with NCEA level 3 or above", unit="%", agg="ratio",
         note="The share of students leaving school in the year who had at least NCEA level 3 or an equivalent qualification, from the Ministry of Education (calendar year). Level 3 is the main route into university and many apprenticeships.",
         why="It shows how many young people leave school ready for degree-level study, which varies by region."),
]
SHORT = {'rent': 'Rent', 'consents': 'Consents', 'dwellings': 'Dwellings per 10,000', 'rent_aff': 'Rent affordability', 'mort_aff': 'Mortgage affordability', 'dep_aff': 'Deposit affordability', 'employment_rate': 'Employment', 'participation_rate': 'Participation', 'unemployment_rate': 'Unemployment', 'underutilisation': 'Underutilisation', 'neet': 'NEET', 'income_median': 'Median income', 'income_mean': 'Average income', 'deprivation': 'Deprivation', 'internet': 'Internet access', 'cars': 'New cars', 'guest_nights': 'Guest nights', 'occupancy': 'Occupancy', 'tourism_spend': 'Tourism spend', 'intl_visits': 'Overseas visits', 'ag_share': 'Agriculture share', 'farm_area': 'Farm area', 'crime_total': 'All crime', 'crime_burglary': 'Burglary', 'crime_vehicle': 'Vehicle theft', 'crime_assault': 'Assault', 'leavers_l2': 'NCEA level 2', 'leavers_l3': 'NCEA level 3'}
METRIC_INDICATORS = {m["ind"] for m in METRICS}
END_MONTH = {"jun": "June", "mar": "March", "aug": "August", "dec": "December", "": "census year"}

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
    other = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))   # indicator -> area -> year -> feature -> value
    end_month = {}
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
            if r["indicator"] in METRIC_INDICATORS:
                key = "__all" if r["slice"].startswith("all ethnicities") else r["feature"]   # NCEA has an all-students slice with a blank feature
                other[r["indicator"]][a][y][key] = v
                end_month[r["indicator"]] = r["year_end_month"]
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

    write_metrics(other, end_month, gdp, pop)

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


def write_metrics(other, end_month, gdp, pop):
    """data/regional_metrics.json: housing, work, income, visitors and farming series for New Zealand and the 12 regions."""
    out_metrics = {}
    for m in METRICS:
        table = other.get(m["ind"])
        if not table:
            print(f"WARNING: no rows for {m['ind']}", file=sys.stderr)
            continue

        def value(area, y):
            f = table.get(area, {}).get(y)
            if not f:
                return None
            if m["agg"] == "ratio":
                if m["num"] not in f or any(k not in f for k in m["den"]):
                    return None
                return (f[m["num"]], sum(f[k] for k in m["den"]))
            if m.get("feature"):
                return f.get(m["feature"])
            return sum(f.values())

        all_years = sorted({y for a in table for y in table[a]})

        def combine(councils, y):
            vals = [value(c, y) for c in councils]
            if any(v is None for v in vals):
                return None                      # a region is only shown when every council in it has a figure
            if m["agg"] == "ratio":
                d = sum(v[1] for v in vals)
                return sum(v[0] for v in vals) / d * 100 if d else None
            if m["agg"] == "sum":
                return sum(vals)
            if m["agg"] == "gdp":
                w = [gdp[c].get(y) or gdp[c][max(gdp[c])] for c in councils]
            else:
                w = [pop[c] for c in councils]
            return sum(v * x for v, x in zip(vals, w)) / sum(w)

        def rnd(v):
            return None if v is None else (round(v) if abs(v) >= 1000 else round(v, 2))

        def nat(y):
            v = value("New Zealand", y)
            return v[0] / v[1] * 100 if (m["agg"] == "ratio" and v and v[1]) else (None if m["agg"] == "ratio" else v)
        national = [rnd(nat(y)) for y in all_years]
        regions = {n: [rnd(combine(cs, y)) for y in all_years] for n, cs in GROUPS.items()}
        # trim leading years in which New Zealand has no figure
        first = next((i for i, v in enumerate(national) if v is not None), 0)
        out_metrics[m["id"]] = {
            "label": m["label"], "short": SHORT[m["id"]], "group": m["group"], "unit": m["unit"], "agg": m["agg"], "note": m["note"], "why": m["why"],
            "yearEnd": END_MONTH.get(end_month.get(m["ind"], ""), ""), "years": all_years[first:], "national": national[first:],
            "regions": {n: v[first:] for n, v in regions.items()},
        }
    out = {"updated": date.today().isoformat(), "title": "Regional housing, work, income, visitors and farming",
           "source": "Ministry of Business, Innovation & Employment (Regional Economic Activity), from Stats NZ, HUD, NZTA and other data",
           "url": "https://webrear.mbie.govt.nz/", "licence": "CC BY 4.0", "groups": METRIC_GROUPS, "metrics": out_metrics}
    OUT_METRICS.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_METRICS} ({OUT_METRICS.stat().st_size // 1024} KB): {len(out_metrics)} series.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
