"""Compile Maryland property reassessments by county.

Source: Maryland Department of Assessments and Taxation (SDAT) annual
reassessment reports, 2011-2027, https://dat.maryland.gov/reports-forms

Writes two files:
  md_property_reassessments_2011_2027.csv     values and counts by county
  md_property_reassessment_history_1999_2027.csv  overall percent change only

Maryland splits its properties into three groups and reassesses one group each
year. "Year" is the Jan. 1 the new values take effect; each is compared with the
same group's values three years earlier. So 2026 and 2027 cover different
properties, and percent changes are over three years, not one.

Group numbers are worked out from the year because some reports mislabel them in
the table header (2018, for example, says Group 2 but covers Group 3).

The number of properties that rose in value is available from 2016. Earlier
reports counted decreases instead, so those columns are blank before 2016.

Quirks in the reports, left as published (the script prints them):
  - 2023: the "all properties" counts don't produce the percentages printed beside
    them (Allegany: 10,707 of 13,644 is 78.5%, not 74.3%), so one or the other is
    wrong. The residential counts are fine.
  - 2011: Garrett's combined values are about $183 million higher than residential
    plus commercial. A few other rows before 2017 are off by trivial amounts.

Requires pdftotext (poppler). Usage:
  python3 scripts/compile_md_property_reassessments.py [download_dir]
"""
import csv
import re
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
SITE = "https://dat.maryland.gov/media/"

REPORTS = {2011: 465, 2012: 466, 2013: 467, 2014: 468, 2015: 469, 2016: 470,
           2017: 392, 2018: 395, 2019: 398, 2020: 401, 2021: 637, 2022: 636,
           2023: 237, 2024: 238, 2025: 239, 2026: 240, 2027: 663}

COUNTIES = ["Allegany", "Anne Arundel", "Baltimore", "Baltimore City", "Calvert",
            "Caroline", "Carroll", "Cecil", "Charles", "Dorchester", "Frederick",
            "Garrett", "Harford", "Howard", "Kent", "Montgomery",
            "Prince George's", "Queen Anne's", "Somerset", "St. Mary's", "Talbot",
            "Washington", "Wicomico", "Worcester"]
KINDS = ["residential", "commercial", "total"]


def group(year):
    return (year - 2010) % 3 + 1


def fetch(year, path):
    if not path.exists():
        req = urllib.request.Request(SITE + str(REPORTS[year]),
                                     headers={"User-Agent": "Mozilla/5.0"})
        path.write_bytes(urllib.request.urlopen(req, timeout=60).read())


def label_of(text):
    key = re.sub(r"[^a-z]", "", text.lower())
    names = {re.sub(r"[^a-z]", "", c.lower()): c for c in COUNTIES}
    names.update(baltimorecounty="Baltimore", total="Total", totals="Total",
                 stateaverage="Total", statewideaverage="Total")
    return names.get(key)


def number(token):
    value = float(re.sub(r"[(),%\s]", "", token))
    return -value if token.startswith("(") else value


def read_report(path, year):
    """Return (values, counts, history) dicts keyed by county or 'Total'.

    Rows are told apart by their shape, since table numbers vary by year:
      9 numbers  prior, new, % change for residential, commercial, combined (2016 on)
      8 numbers  prior, new, difference, % for residential and commercial (to 2015)
      3 numbers  prior, new, % change combined (to 2015)
      6 numbers  properties, number changed, % for residential and all
      13-14 percentages  history table, under a row of years
    """
    text = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                          capture_output=True, text=True, check=True).stdout
    values, counts, history, years = {}, {}, {}, []
    for line in text.replace("\u2019", "'").splitlines():
        found = re.findall(r"\b(?:19|20)\d\d\b", line)
        if len(found) >= 13 and not re.search(r"[%,A-Za-z]", line):
            years = [int(y) for y in found]
        m = re.match(r"\s*([A-Za-z][A-Za-z.' ]*?)\s*(?=[-(\d])(.*)$", line)
        label = m and label_of(m[1])
        if not label:
            continue
        tokens = re.findall(r"\([\d,]+\)|-?\s?[\d,]+(?:\.\d+)?\s?%?", m[2])
        nums = [number(t) for t in tokens]
        pct = ["%" in t for t in tokens]
        row = values.setdefault(label, {})
        if pct == [False, False, True] * 3 and nums[0] > 1e7:
            for i, kind in enumerate(KINDS):
                row[kind] = nums[i * 3:i * 3 + 3]
        elif pct == [False, False, False, True] * 2:
            row["residential"] = [nums[0], nums[1], nums[3]]
            row["commercial"] = [nums[4], nums[5], nums[7]]
        elif pct == [False, False, True] and nums[0] > 1e7:
            row["total"] = nums
        elif pct == [False, False, True] * 2:
            counts[label] = nums
        elif len(pct) >= 13 and all(pct):
            assert len(nums) == len(years), (path, label, len(nums), years)
            history[label] = dict(zip(years, nums))
    for name, table in (("values", values), ("counts", counts), ("history", history)):
        missing = set(COUNTIES + ["Total"]) - set(table)
        assert not missing, (year, name, missing)
    return values, counts, history


def write(name, header, rows):
    with open(DATA / name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def main():
    tmp = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    paths = {y: tmp / f"{y}.pdf" for y in REPORTS}
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda y: fetch(y, paths[y]), REPORTS))

    rows, trend = [], {}
    for year in sorted(REPORTS):
        values, counts, history = read_report(paths[year], year)

        # Print anything that doesn't add up, rather than silently fixing it.
        for i, kind in enumerate(KINDS):
            for j, when in enumerate(("prior", "new")):
                gap = sum(values[c][kind][j] for c in COUNTIES) - values["Total"][kind][j]
                if gap:
                    print(f"{year} {kind} {when}: counties minus published total = {gap:,.0f}")
        for i, what in ((0, "residential properties"), (1, "residential changed"),
                        (3, "all properties"), (4, "all changed")):
            gap = sum(counts[c][i] for c in COUNTIES) - counts["Total"][i]
            if gap:
                print(f"{year} {what}: counties minus published total = {gap:,.0f}")
        for c in COUNTIES + ["Total"]:
            v = values[c]
            for j in (0, 1):
                gap = v["residential"][j] + v["commercial"][j] - v["total"][j]
                if gap:
                    print(f"{year} {c}: residential + commercial - combined = {gap:,.0f}")
            for kind in KINDS:
                prior, new, published = v[kind]
                if abs((new / prior - 1) * 100 - published) > 0.051:
                    print(f"{year} {c} {kind}: computed {(new / prior - 1) * 100:.2f}%, "
                          f"published {published}%")
            for y, p in history[c].items():
                if trend.get((y, c), (p,))[0] != p:
                    print(f"history {y} {c}: {trend[y, c][0]}% in {trend[y, c][1]} report, "
                          f"{p}% in {year} report")
                trend[y, c] = (p, year)

        for c in COUNTIES:
            row = [year, group(year), c]
            for kind in KINDS:
                prior, new, published = values[c][kind]
                row += [int(prior), int(new), published]
            n = counts[c]
            for of, up, share in (n[:3], n[3:]):
                if year >= 2016 and abs(up / of * 100 - share) > 0.0051:
                    print(f"{year} {c}: {up:.0f} of {of:.0f} is {up / of * 100:.2f}%, "
                          f"published {share}%")
            row += [int(n[0]), int(n[1]) if year >= 2016 else "",
                    int(n[3]), int(n[4]) if year >= 2016 else ""]
            rows.append(row)

    header = ["year", "group", "county"]
    for kind in KINDS:
        header += [f"{kind}_prior", f"{kind}_new", f"{kind}_pct_change"]
    header += ["residential_properties", "residential_increased",
               "all_properties", "all_increased"]
    write("md_property_reassessments_2011_2027.csv", header, rows)

    write("md_property_reassessment_history_1999_2027.csv",
          ["year", "group", "county", "pct_change"],
          [[y, group(y), "Maryland" if c == "Total" else c, trend[y, c][0]]
           for y in sorted({y for y, _ in trend}) for c in COUNTIES + ["Total"]])


if __name__ == "__main__":
    main()
