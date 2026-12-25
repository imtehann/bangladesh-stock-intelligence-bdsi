"""Public report readers and versioned CSV storage."""
import calendar
import csv
import io
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse, urljoin, quote
from bs4 import BeautifulSoup
from pypdf import PdfReader
import requests
from .data import SCHEMAS, ROOT

BSEC_URL = "https://www.sec.gov.bd/press-release"
BB_INDEX = "https://www.bb.org.bd/en/index.php/publication/recent_publications/annual/feidportal/"
SQUARE_ARCHIVE = "https://www.squarepharma.com.bd/annual-reports.php"
SQUARE_URL = "https://www.squarepharma.com.bd/downloads/PDF_for_Web_AR_25_SPL.pdf"

class Budget:
    def __init__(self, requests_left=6, bytes_left=65_000_000):
        self.requests_left = requests_left
        self.bytes_left = bytes_left

    def get(self, url):
        if self.requests_left <= 0:
            raise ValueError("Request allowance reached")
        self.requests_left -= 1
        with requests.get(url, timeout=(15, 90), stream=True) as response:
            response.raise_for_status()
            parts = []
            for part in response.iter_content(65536):
                self.bytes_left -= len(part)
                if self.bytes_left < 0:
                    raise ValueError("Download allowance reached")
                parts.append(part)
            return b"".join(parts)

def parse_bsec(html, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    soup = BeautifulSoup(html, "html.parser")
    records = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) != 2:
            continue
        try:
            published = datetime.strptime(cells[0].get_text(" ", strip=True), "%B %d, %Y").date().isoformat()
        except ValueError:
            continue
        link = cells[1].find("a", href=True)
        if not link or not link["href"].startswith("https://www.sec.gov.bd/"):
            continue
        records.append(dict(symbol="", title=link.get_text(" ", strip=True), kind="BSEC release",
                            date=published, source_url=link["href"], published_on=published,
                            available_on=retrieved, retrieved_on=retrieved, verification="official-list"))
        if len(records) == 30:
            break
    if not records:
        raise ValueError("No dated BSEC releases found")
    return records

def find_bb_report(html):
    soup = BeautifulSoup(html, "html.parser")
    matches = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) != 4:
            continue
        title = cells[2].get_text(" ", strip=True)
        link = cells[2].find("a", attrs={"pdf-link": True})
        if "Capital Market Development in Bangladesh" not in title or not link:
            continue
        raw = link["pdf-link"]
        pos = raw.find("pub/")
        published = cells[1].get_text(strip=True)
        if pos < 0 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
            continue
        url = "https://www.bb.org.bd/" + raw[pos:]
        matches.append((published, url))
    if not matches:
        raise ValueError("No capital market report in Bangladesh Bank index")
    return max(matches)

def parse_bb_market(pdf, url, published, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    reader = PdfReader(io.BytesIO(pdf))
    pages = [p.extract_text() or "" for p in reader.pages]
    table_a = next((t for t in pages if "Table-A:" in t and "Broad" in t), "")
    table_1 = next((t for t in pages if "Table-1:" in t and "Turnover" in t), "")
    def rows(text, size):
        result = {}
        for line in text.splitlines():
            match = re.match(r"^\s*([A-Z][a-z]{2}-\d{2})\s+(.+)$", line)
            if not match:
                continue
            values = re.findall(r"-?\d+(?:\.\d+)?", match[2])
            if len(values) >= size:
                result[match[1]] = [float(v) for v in values]
        return result
    indices, turnover = rows(table_a, 10), rows(table_1, 6)
    records = []
    for month in sorted(indices.keys() & turnover.keys(), key=lambda m: datetime.strptime(m, "%b-%y")):
        d = datetime.strptime(month, "%b-%y")
        end = date(d.year, d.month, calendar.monthrange(d.year, d.month)[1]).isoformat()
        records.append(dict(date=end, dsex=indices[month][2], ds30=None,
                            turnover_bdt_bn=turnover[month][4], source_url=url,
                            published_on=published, available_on=published, retrieved_on=retrieved,
                            verification="extracted"))
    if len(records) < 6:
        raise ValueError("Unexpected Bangladesh Bank report table layout")
    return records

def find_square_report(html):
    soup = BeautifulSoup(html, "html.parser")
    reports = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) != 2:
            continue
        match = re.search(r"Annual Report\s+(20\d{2})-(\d{2})", cells[0].get_text(" ", strip=True))
        link = cells[1].find("a", href=True)
        if not match or not link:
            continue
        url = urljoin(SQUARE_ARCHIVE, link["href"])
        if urlparse(url).hostname not in ("www.squarepharma.com.bd", "squarepharma.com.bd"):
            continue
        reports.append((int(match[1]), quote(url, safe=":/%")))
    if not reports:
        raise ValueError("No Square annual reports in archive")
    return max(reports)[1]

def parse_square(pdf, retrieved=None, url=SQUARE_URL):
    retrieved = retrieved or date.today().isoformat()
    reader = PdfReader(io.BytesIO(pdf))
    text = ""
    for page in reader.pages[:35]:
        candidate = unicodedata.normalize("NFKC", page.extract_text() or "")
        if "Business Results:" in candidate and "Net Revenue" in candidate:
            text = candidate
            break
    if not text:
        raise ValueError("Square financial highlights table not found")
    if not re.search(r"Figures in\s*[‘’']?000", text, re.IGNORECASE):
        raise ValueError("Square reporting units are not confirmed")
    lines = text.splitlines()
    header = next((x for x in lines if "Business Results:" in x), "")
    years = re.findall(r"(20\d{2})-(20\d{2})", header)
    if len(years) != 5 or any(int(b) != int(a)+1 for a,b in years):
        raise ValueError("Unexpected Square reporting years")
    def values(*labels):
        line = next((x.strip() for x in lines if any(x.strip().startswith(k) for k in labels)), "")
        raw = re.findall(r"\d[\d,]*(?:\.\d+)?", line)
        if len(raw) != 5:
            raise ValueError("Unexpected Square field: " + labels[0])
        return [float(v.replace(",", "")) for v in raw]
    fields = {
        "revenue": ("Net Revenue",), "gross_profit": ("Gross Profit",),
        "net_income": ("Net Profit (After Tax", "Net Profit (A"),
        "assets": ("Total Assets",), "equity": ("Net Assets Value (NAV)",),
        "current_assets": ("Current Assets",), "current_liabilities": ("Current Liabili",),
        "shares": ("No. of Shares Outstanding",),
        "eps": ("EPS-Earnings per Share (SPL)", "EPS - Standalone"),
        "nav_per_share": ("Net Assets Value (NAV) per Share",),
        "ocf_per_share": ("Net Operating Cash Flow per Share", "Net Opera"),
    }
    series = {key: values(*labels) for key, labels in fields.items()}
    cash, face = values("Dividend (Cash)"), values("Face Value per Share")
    monetary = {"revenue", "gross_profit", "net_income", "assets", "equity",
                "current_assets", "current_liabilities"}
    records = []
    for i, (_, end) in enumerate(years):
        r = dict.fromkeys(SCHEMAS["financials"])
        r.update(symbol="SQURPHARMA", fiscal_end=f"{int(end):04d}-06-30", basis="standalone",
                 source_url=url, published_on="", available_on=retrieved,
                 retrieved_on=retrieved, verification="extracted",
                 cash_dividend_per_share=cash[i]*face[i]/100)
        for key, series_values in series.items():
            r[key] = series_values[i] * (1000 if key in monetary else 1)
        records.append(r)
    return records

def find_economic_report(html):
    soup = BeautifulSoup(html, "html.parser")
    reports = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) != 4 or "Major Economic Indicators" not in cells[2].get_text(" ", strip=True):
            continue
        link = cells[2].find("a", attrs={"pdf-link": True})
        day = cells[1].get_text(strip=True)
        if link and "pub/" in link["pdf-link"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raw = link["pdf-link"]
            reports.append((day, "https://www.bb.org.bd/" + raw[raw.index("pub/"):]))
    if not reports:
        raise ValueError("No economic indicators report in Bangladesh Bank index")
    return max(reports)

def parse_economy(pdf, url, published, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    reader = PdfReader(io.BytesIO(pdf))
    text = " ".join((p.extract_text() or "") for p in reader.pages[:5])
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text))
    text = re.sub(r"(\d)\.\s+(\d)", r"\1.\2", text)
    inflation = re.search(r"headline inflation.*?(\d+(?:\.\d+)?) percent in ([A-Z][a-z]+ \d{4})", text, re.IGNORECASE)
    repo = re.search(r"policy repo rate at (\d+(?:\.\d+)?) percent", text)
    period = re.search(r"Monthly Update \(([A-Z][a-z]+ \d{4})\)", text)
    if not inflation or not repo or not period:
        raise ValueError("Unexpected economic indicators summary")
    def month_end(label):
        d = datetime.strptime(label, "%B %Y")
        return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1]).isoformat()
    common = dict(unit="percent", source_url=url, published_on=published,
                  available_on=published, retrieved_on=retrieved, verification="extracted")
    return [dict(date=month_end(inflation[2]), indicator="Headline inflation, year-on-year",
                 value=float(inflation[1]), **common),
            dict(date=month_end(period[1]), indicator="Policy repo rate",
                 value=float(repo[1]), **common)]

def read_records(folder, name):
    path = Path(folder) / (name + ".csv")
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def write_records(folder, name, records):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + ".csv")
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SCHEMAS[name], extrasaction="raise")
        writer.writeheader()
        writer.writerows(records)
    temp.replace(path)

def merge_records(folder, name, incoming, keys, compare=()):
    """Keep original observations. Changed values require a fresh review."""
    existing = read_records(folder, name)
    known = {tuple(str(r.get(k, "")) for k in keys): r for r in existing}
    added, changed = 0, 0
    for row in incoming:
        key = tuple(str(row.get(k, "")) for k in keys)
        if key in known:
            old = known[key]
            def equivalent(a, b):
                try:
                    return abs(float(a)-float(b)) < 0.00001
                except (TypeError, ValueError):
                    return str(a or "") == str(b or "")
            if any(not equivalent(old.get(k), row.get(k)) for k in compare):
                changed += 1
            continue
        existing.append(row)
        known[key] = row
        added += 1
    if added:
        write_records(folder, name, existing)
    return {"added": added, "changed_needing_review": changed}
