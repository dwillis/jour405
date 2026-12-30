"""Compile Maryland spring wild turkey harvest by county, 2009-2026.

Source: Maryland Department of Natural Resources news releases, 2015-2026. Each
release has a table with that year and the previous four to six, so most
county-years appear in several releases. Where releases overlap, the most recent
figure is used and any disagreement is printed.

Totals include the junior turkey hunt as well as the regular spring season. They
do not include the separate fall and winter seasons. DNR's tables have no row for
Baltimore City.

Usage:
  python3 scripts/compile_md_turkey_harvest.py [download_dir]
"""
import csv
import html
import re
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
NEWS = "https://news.maryland.gov/dnr/"

RELEASES = {
    2015: "2015/05/28/maryland-hunters-report-record-spring-turkey-harvest/",
    2016: "2016/05/26/record-spring-turkey-harvest-in-maryland/",
    2017: "2017/05/30/another-record-spring-turkey-harvest-in-maryland/",
    2018: "2018/05/30/spring-turkey-hunters-harvest-3861-gobblers/",
    2019: "2019/06/04/spring-hunters-harvest-4002-wild-turkeys/",
    2020: "2020/06/04/spring-hunters-harvest-a-record-4303-wild-turkeys/",
    2021: "2021/06/07/spring-turkey-hunters-harvest-3910-turkeys/",
    2022: "2022/05/27/marylands-spring-2022-turkey-harvest-sees-8-increase/",
    2023: "2023/06/02/maryland-spring-turkey-hunters-set-new-harvest-record/",
    2024: "2024/06/03/maryland-spring-turkey-hunters-harvest-4959-birds/",
    2025: "2025/06/02/maryland-spring-turkey-hunters-harvest-4851-birds/",
    2026: "2026/06/01/maryland-spring-turkey-hunters-report-harvest-of-5094-birds/",
}
YEARS = range(2009, 2027)

COUNTIES = ["Allegany", "Anne Arundel", "Baltimore", "Calvert", "Caroline",
            "Carroll", "Cecil", "Charles", "Dorchester", "Frederick", "Garrett",
            "Harford", "Howard", "Kent", "Montgomery", "Prince George's",
            "Queen Anne's", "Somerset", "St. Mary's", "Talbot", "Washington",
            "Wicomico", "Worcester"]


def fetch(url, path):
    if not path.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        path.write_bytes(urllib.request.urlopen(req, timeout=60).read())


def read_table(path):
    """Return {(year, county or 'Total'): turkeys} from a release's county table."""
    for table in re.findall(r"(?s)<table.*?</table>", path.read_text()):
        rows = []
        for tr in re.findall(r"(?s)<tr.*?</tr>", table):
            cells = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", c)).split())
                     for c in re.findall(r"(?s)<t[dh].*?</t[dh]>", tr)]
            rows.append([c.replace("\u2019", "'") for c in cells])
        head = next((r for r in rows if r and r[0] == "County"), None)
        if not head:
            continue
        years = [int(y) for y in head[1:]]
        out = {}
        for label, *vals in rows[rows.index(head) + 1:]:
            label = "Total" if label == "Statewide" else label
            assert label in COUNTIES + ["Total"], (path, label)
            assert len(vals) == len(years), (path, label, vals)
            for year, val in zip(years, vals):
                out[year, label] = int(val.replace(",", ""))
        return out
    raise ValueError(f"no county table in {path}")


def main():
    tmp = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    paths = {y: tmp / f"turkey_release_{y}.html" for y in RELEASES}
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda y: fetch(NEWS + RELEASES[y], paths[y]), RELEASES))

    harvest, source, compared, revised = {}, {}, 0, 0
    for release in sorted(RELEASES):
        for key, value in read_table(paths[release]).items():
            if key in harvest:
                compared += 1
                if harvest[key] != value:
                    revised += 1
                    print(f"{key}: {harvest[key]} in {source[key]} release, "
                          f"{value} in {release} release")
            harvest[key], source[key] = value, release
    print(f"{compared} overlapping figures compared, {revised} differ")

    rows = []
    for year in YEARS:
        counts = [harvest[year, c] for c in COUNTIES]  # KeyError if any is missing
        total = harvest[year, "Total"]
        print(year, "sum", sum(counts), "published", total,
              "OK" if sum(counts) == total else "<-- DIFFERS")
        rows += [[year, c, n] for c, n in zip(COUNTIES, counts)]

    name = "md_turkey_harvest_2009_2026.csv"
    with open(DATA / name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["year", "county", "turkeys"])
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
