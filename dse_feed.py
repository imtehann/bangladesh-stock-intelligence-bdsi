"""Read the DSE's published end-of-day securities directory."""
from datetime import date
from html.parser import HTMLParser
import re
from urllib.parse import unquote
import requests

DSE_DIRECTORY_URL = "https://www.dse.com.bd/companies"
COMPANY_FIELDS = ["symbol", "name", "sector", "market_category", "market_cap_mn",
                  "market_cap_as_of", "dse_profile_url", "source_url", "verified_on"]
QUOTE_FIELDS = ["symbol", "date", "last_price", "change_percent", "volume",
                "market_cap_mn", "pe", "dividend_yield_percent", "source_url",
                "published_on", "available_on", "retrieved_on", "verification"]
PRICE_FIELDS = ["symbol", "date", "close", "volume", "source_url", "published_on",
                "available_on", "retrieved_on", "verification"]


class _DirectoryParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_row = False
        self.in_cell = False
        self.current_cells = []
        self.current_cell = ""
        self.current_anchors = []
        self.current_href = None
        self.current_anchor_text = ""
        self.current_anchor_cell = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr":
            self.in_row = True
            self.current_cells = []
            self.current_anchors = []
        elif tag in ("td", "th") and self.in_row:
            self.in_cell = True
            self.current_cell = ""
        elif tag == "a" and self.in_cell:
            self.current_href = attrs.get("href")
            self.current_anchor_text = ""
            self.current_anchor_cell = len(self.current_cells)

    def handle_endtag(self, tag):
        if tag == "a" and self.current_href is not None:
            self.current_anchors.append((self.current_href,
                                         " ".join(self.current_anchor_text.split()),
                                         self.current_anchor_cell))
            self.current_href = None
            self.current_anchor_cell = None
        elif tag in ("td", "th") and self.in_cell:
            self.current_cells.append(" ".join(self.current_cell.split()))
            self.in_cell = False
        elif tag == "tr" and self.in_row:
            self.rows.append((self.current_cells, self.current_anchors))
            self.in_row = False

    def handle_data(self, data):
        if self.in_cell:
            self.current_cell += data + " "
        if self.current_href is not None:
            self.current_anchor_text += data + " "


def _number(value):
    cleaned = str(value or "").replace(",", "").replace("−", "-")
    cleaned = cleaned.replace("+", "").replace(" ", "").strip()
    if cleaned in ("", "-", "—", "–", "N/A", "n/a"):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def fetch_dse_directory(session=None):
    requester = session or requests
    response = requester.get(DSE_DIRECTORY_URL, timeout=(20, 60),
                             headers={"User-Agent": "Mozilla/5.0 (compatible; BDSI public market research)"})
    response.raise_for_status()
    return response.text, response.url


def parse_dse_directory(html, url=DSE_DIRECTORY_URL, retrieved=None):
    retrieved = retrieved or date.today().isoformat()
    parser = _DirectoryParser()
    parser.feed(html)
    table_rows = []
    started = False
    for cells, anchors in parser.rows:
        if cells and cells[0].strip().casefold() == "code / name":
            started = True
            continue
        if not started or len(cells) < 7:
            continue
        symbol_links = [(href, text) for href, text, cell in anchors
                        if cell == 0 and re.fullmatch(r"/company/[^/?#]+", href or "")]
        if not symbol_links:
            continue
        href, label = symbol_links[0]
        symbol = unquote(href.rsplit("/", 1)[-1]).strip()
        matches = list(re.finditer(rf"(?<![A-Z0-9]){re.escape(symbol)}(?![A-Z0-9])", label,
                                   flags=re.IGNORECASE))
        category, company_text = "", ""
        for match in reversed(matches):
            tail = label[match.end():].strip()
            parsed = re.match(r"([A-Z])\s+(.+)$", tail)
            if parsed:
                category, company_text = parsed.group(1), parsed.group(2).strip()
                break
        if not company_text:
            continue
        if "·" in company_text:
            name, sector = (part.strip() for part in company_text.split("·", 1))
        else:
            name, sector = company_text.strip(), ""
        if not name:
            continue
        table_rows.append((symbol, name, sector, category, cells))

    dates = re.findall(r"End of day\s+(\d{4}-\d{2}-\d{2})", html)
    if not dates:
        raise ValueError("DSE directory did not publish an end-of-day date")
    market_date = dates[0]
    date.fromisoformat(market_date)
    symbols = [row[0] for row in table_rows]
    if len(table_rows) < 500 or len(symbols) != len(set(symbols)):
        raise ValueError("DSE securities directory was incomplete or contained duplicate symbols")

    companies, quotes, prices = [], [], []
    for symbol, name, sector, category, cells in table_rows:
        last_price = _number(cells[1])
        change_percent = _number(cells[2])
        volume = _number(cells[3])
        market_cap = _number(cells[4])
        pe = _number(cells[5])
        dividend_yield = _number(cells[6])
        companies.append(dict(symbol=symbol, name=name, sector=sector,
                              market_category=category, market_cap_mn=market_cap,
                              market_cap_as_of=market_date,
                              dse_profile_url=f"https://www.dse.com.bd/company/{symbol}",
                              source_url=url, verified_on=retrieved))
        quotes.append(dict(symbol=symbol, date=market_date, last_price=last_price,
                           change_percent=change_percent, volume=volume,
                           market_cap_mn=market_cap, pe=pe,
                           dividend_yield_percent=dividend_yield, source_url=url,
                           published_on=market_date, available_on=market_date,
                           retrieved_on=retrieved, verification="extracted"))
        if last_price is not None:
            prices.append(dict(symbol=symbol, date=market_date, close=last_price,
                               volume=volume, source_url=url, published_on=market_date,
                               available_on=market_date, retrieved_on=retrieved,
                               verification="extracted"))
    return {"market_date": market_date, "companies": companies,
            "quotes": quotes, "prices": prices}
