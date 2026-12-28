"""Compile Maryland two-week firearm season deer harvest by county, 2007-2026.

Sources (Maryland Department of Natural Resources):
  2007-2010  annual deer reports; tables are images, transcribed by hand below
  2011-2024  annual deer / big game reports; parsed from the PDFs
  2025-2026  DNR news release of Dec. 18, 2026, which compares the two seasons

Caution on 2025: figures are from the news release (27,620 deer), so the 2025-26
change matches the one DNR announced. DNR's 2025-26 annual report gives a lower
total (27,308) and different numbers for some counties.

Harford includes Aberdeen Proving Ground, listed separately in 2007-2009.
Baltimore City appears only in 2025-2026; the annual reports don't list it.

Requires pdftotext (poppler). Usage:
  python3 scripts/compile_md_deer_harvest.py [download_dir]
"""
import csv
import html
import re
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DOCS = "https://dnr.maryland.gov/wildlife/Documents/"
RELEASE = ("https://news.maryland.gov/dnr/2026/12/18/maryland-hunters-harvest-"
           "26944-deer-during-2026-two-week-firearms-season/")

REPORTS = {
    2007: "md_annual_deer_report07-08.pdf",
    2008: "md_annual_deer_report08-09.pdf",
    2009: "md_annual_deer_report09-10.pdf",
    2010: "md_annual_deer_report10-11.pdf",
    2011: "md_annual_deer_report11-12.pdf",
    2012: "md_annual_deer_report12-13.pdf",
    2013: "md_annual_deer_report13-14.pdf",
    2014: "md_annual_deer_report14-15.pdf",
    2015: "md_annual_deer_report15-16.pdf",
    2016: "md_annual_deer_report16-17.pdf",
    2017: "MD-Annual-Deer-Report-2017-2018.pdf",
    2018: "MD-Annual-Deer-Report-2018-2019.pdf",
    2019: "MD-Annual-Deer-Report-2019-2020.pdf",
    2020: "Maryland-Annual-Deer-Report-2020-2021.pdf",
    2021: "Maryland-Big-Game-Report-2021-22.pdf",
    2022: "Maryland-Big-Game-Report-2022-2023.pdf",
    2023: "maryland-Big-Game-Report_2023-24.pdf",
    2024: "maryland-Big-Game-Report_2024-25.pdf",
}

COUNTIES = ["Allegany", "Anne Arundel", "Baltimore", "Baltimore City", "Calvert",
            "Caroline", "Carroll", "Cecil", "Charles", "Dorchester", "Frederick",
            "Garrett", "Harford", "Howard", "Kent", "Montgomery",
            "Prince George's", "Queen Anne's", "Somerset", "St. Mary's", "Talbot",
            "Washington", "Wicomico", "Worcester"]

# Transcribed from table images: label, antlered, antlerless, total.
# APG = Aberdeen Proving Ground, which DNR listed beneath Harford until 2009.
TRANSCRIBED = {
    2007: """Allegany 1399 823 2222;Anne Arundel 328 735 1063;Baltimore 538 1354 1892
Calvert 244 522 766;Caroline 422 942 1364;Carroll 857 1645 2502;Cecil 459 969 1428
Charles 703 1148 1851;Dorchester;whitetail 537 1257 1794;sika 411 461 872
Frederick 1316 2408 3724;Garrett 1500 872 2372;Harford 379 881 1260;APG 8 30 38
Howard 233 495 728;Kent 507 1128 1635;Montgomery 443 1164 1607
Prince George's 325 632 957;Queen Anne's 575 1310 1885;St. Mary's 487 979 1466
Somerset;whitetail 514 1290 1804;sika 0 1 1;Talbot 451 1186 1637
Washington 1780 2986 4766;Wicomico;whitetail 697 1396 2093;sika 15 9 24
Worcester;whitetail 916 2207 3123;sika 17 22 39;Total 16061 28852 44913""",
    2008: """Allegany 1322 950 2272;Anne Arundel 352 763 1115;Baltimore 601 1435 2036
Calvert 296 485 781;Caroline;whitetail 361 941 1302;sika 0 1 1
Carroll 931 1719 2650;Cecil 516 1100 1616;Charles 714 1266 1980
Dorchester;whitetail 488 1105 1593;sika 437 514 951;Frederick 1387 2588 3975
Garrett 1370 1175 2545;Harford 449 901 1350;APG 5 23 28;Howard 248 576 824
Kent 519 1165 1684;Montgomery 539 1062 1601;Prince George's 389 686 1075
Queen Anne's 551 1374 1925;St. Mary's 481 810 1291
Somerset;whitetail 386 1085 1471;sika 1 3 4;Talbot 435 1194 1629
Washington 1609 2894 4503;Wicomico;whitetail 530 1359 1889;sika 11 11 22
Worcester;whitetail 737 1923 2660;sika 23 41 64;Total 15688 29149 44837""",
    2009: """Allegany 1235 1061 2296;Anne Arundel 333 712 1045;Baltimore 575 1251 1826
Calvert 301 648 949;Caroline;whitetail 383 851 1234;sika 1 1 2
Carroll 796 1581 2377;Cecil 507 992 1499;Charles 732 1367 2099
Dorchester;whitetail 559 1254 1813;sika 493 568 1061;Frederick 1355 2699 4054
Garrett 1354 1159 2513;Harford 385 844 1229;APG 7 26 33;Howard 217 501 718
Kent 528 1269 1797;Montgomery 479 1165 1644;Prince George's 343 637 980
Queen Anne's 576 1480 2056;St. Mary's 559 1160 1719;Somerset 457 1035 1492
Talbot 412 1206 1618;Washington 1516 2729 4245
Wicomico;whitetail 573 1274 1847;sika 12 16 28
Worcester;whitetail 710 1896 2606;sika 15 36 51;Total 15413 29418 44831""",
    2010: """Allegany 855 645 1500;Anne Arundel 234 583 817;Baltimore 557 1343 1900
Calvert 202 502 704;Caroline 394 990 1384;Carroll 854 1759 2613
Cecil 485 990 1475;Charles 611 1267 1878;Dorchester;whitetail 466 1189 1655
sika 500 527 1027;Frederick 1231 2447 3678;Garrett 1272 1088 2360
Harford 409 973 1382;Howard 243 558 801;Kent 463 1219 1682
Montgomery 467 1071 1538;Prince George's 291 613 904;Queen Anne's 558 1437 1995
St. Mary's 394 910 1304;Somerset 362 1135 1497;Talbot 361 1198 1559
Washington 1239 1645 2884;Wicomico;whitetail 462 1288 1750;sika 12 16 28
Worcester;whitetail 668 1942 2610;sika 11 31 42;Total 13601 27366 40967""",
}


def label_of(text):
    """Normalize a row label to a county name, species, 'APG' or 'Total'."""
    key = re.sub(r"[^a-z]", "", text.lower().replace("saint", "st"))
    names = {re.sub(r"[^a-z]", "", c.lower()): c for c in COUNTIES}
    names.update(whitetail="whitetail", whitetailed="whitetail", sika="sika",
                 total="Total", grandtotal="Total", apg="APG")
    return names.get(key)


def fetch(url, path):
    if not path.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        path.write_bytes(urllib.request.urlopen(req, timeout=90).read())


def rows_transcribed(year):
    for item in re.split(r"[;\n]", TRANSCRIBED[year]):
        m = re.match(r"(.+?)((?: \d+){3})?$", item)
        yield label_of(m[1]), [int(n) for n in (m[2] or "").split()]


def rows_pdf(path):
    """Rows of the two-week firearm table, located by word coordinates.

    The table shares its page with another table or with body text, so find the
    'Antlered Antlerless Total' header that sits under the '2-Week' title and
    keep only words inside that table's columns.
    """
    xml = subprocess.run(["pdftotext", "-bbox", str(path), "-"],
                         capture_output=True, text=True, check=True).stdout
    for page in xml.split("<page ")[1:]:
        words = [(float(a), float(b), float(c), float(d), html.unescape(t)) for a, b, c, d, t in
                 re.findall(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', page)]
        titles = [w for w in words if w[4] in ("2-Week", "Two-Week")
                  and any(v[4] == "Reported" and abs(v[1] - w[1]) < 3 and 0 < w[0] - v[0] < 120 for v in words)]
        if not titles:
            continue
        title = titles[0]
        counties = [w for w in words if w[4].lower() == "county" and w[1] > title[1]]
        heads = []
        for c in counties:
            right = sorted(w for w in words if abs(w[1] - c[1]) < 4 and w[0] > c[0])
            if [w[4] for w in right[:3]] == ["Antlered", "Antlerless", "Total"]:
                heads.append((c, right[2]))
        # header whose span is centered closest to the title
        head, total = min(heads, key=lambda h: abs((h[0][0] + h[1][2]) / 2 - title[0]))
        left, right = head[0] - 32, total[2] + 12
        body = sorted((w for w in words if w[1] > head[1] + 5 and left <= w[0] and w[2] <= right),
                      key=lambda w: (w[1] + w[3]) / 2)
        lines = []
        for w in body:
            mid = (w[1] + w[3]) / 2
            if lines and mid - lines[-1][0] < 4:
                lines[-1][1].append(w)
            else:
                lines.append([mid, [w]])
        for _, line in lines:
            tokens = [w[4] for w in sorted(line)]
            nums = [int(t.replace(",", "")) for t in tokens if re.fullmatch(r"[\d,]+", t)]
            label = label_of("".join(t for t in tokens if not re.fullmatch(r"[\d,]+", t)))
            if label:
                yield label, nums
            if label == "Total":
                return
    raise ValueError(f"no complete table in {path}")


def rows_release(path, year):
    table = re.search(r"(?s)<table.*?</table>", path.read_text())[0]
    for tr in re.findall(r"(?s)<tr.*?</tr>", table):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"(?s)<t[dh].*?</t[dh]>", tr)]
        label = label_of(cells[0])
        if label:
            # label, then (2025, 2026, % change, spacer) for each measure
            first = {2025: 1, 2026: 2}[year]
            vals = [cells[i].replace(",", "") for i in (first, first + 4, first + 8)]
            yield label, [int(v) for v in vals if v]


def tidy(rows):
    """Return ([county, species, antlered, antlerless, total], published total)."""
    out, county, published = [], None, None
    for label, nums in rows:
        if (county, label, nums) == ("Worcester", "sika", [1, 1]):
            # 2023: antlerless cell left blank; DNR's 2024 release gives it as 0
            nums = [1, 0, 1]
        assert len(nums) in (0, 3), (label, nums)
        if label == "Total":
            published = nums
        elif label in ("whitetail", "sika"):
            out.append([county, label, *nums])
        elif label == "APG":
            out.append(["Harford", "all", *nums])
        else:
            county = label
            if nums:
                out.append([county, "all", *nums])
    return out, published


def write(name, header, rows):
    with open(DATA / name, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def main():
    tmp = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    jobs = [(DOCS + f, tmp / f) for y, f in REPORTS.items() if y not in TRANSCRIBED]
    jobs.append((RELEASE, tmp / "release_2026.html"))
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda j: fetch(*j), jobs))

    county_rows, species_rows = [], []
    for year in range(2007, 2027):
        if year in TRANSCRIBED:
            rows = rows_transcribed(year)
        elif year in REPORTS:
            rows = rows_pdf(tmp / REPORTS[year])
        else:
            rows = rows_release(tmp / "release_2026.html", year)
        rows, published = tidy(rows)
        source = "annual report" if year in REPORTS else "news release"

        # Report anything that doesn't add up, rather than silently fixing it.
        missing = set(COUNTIES) - {"Baltimore City"} - {r[0] for r in rows}
        assert not missing, (year, missing)
        for r in rows:
            if r[2] + r[3] != r[4]:
                print(f"{year} {r[0]} {r[1]}: {r[2]} + {r[3]} != {r[4]}")
        sums = [sum(r[i] for r in rows) for i in (2, 3, 4)]
        print(year, "sum", sums, "published", published, "OK" if sums == published else "<-- DIFFERS")

        for c in COUNTIES:
            mine = [r for r in rows if r[0] == c]
            if mine:
                county_rows.append([year, c, *(sum(r[i] for r in mine) for i in (2, 3, 4)), source])
        species_rows += [[year, *r] for r in rows if r[1] != "all"]

    write("md_deer_harvest_2007_2026.csv",
          ["year", "county", "antlered", "antlerless", "total", "source"], county_rows)
    write("md_deer_harvest_species_2007_2026.csv",
          ["year", "county", "species", "antlered", "antlerless", "total"], species_rows)


if __name__ == "__main__":
    main()
