"""Refresh the holdings shown in the U.S. weekly ETF dashboard."""

from concurrent.futures import ThreadPoolExecutor
import csv
import datetime as dt
import json
from math import isfinite
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from bs4 import BeautifulSoup
import requests

from config import OUT_DIR

OUTPUT = OUT_DIR / "us-weekly" / "holdings.js"
PREFIX = "window.KD_WEEKLY_HOLDINGS="
ETFIQ = "https://etfiq.com"
JETS = "https://usglobaletfs.com/fund/u-s-global-jets-etf/"
ISHARES = {"IAI": "239504", "IFRA": "294315"}


def load_current():
    if not OUTPUT.exists():
        return {}
    try:
        text = OUTPUT.read_text(encoding="utf-8").strip()
        data = json.loads(text.removeprefix(PREFIX).removesuffix(";"))
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def fetch_jets():
    response = requests.get(JETS, timeout=15)
    response.raise_for_status()
    page = BeautifulSoup(response.text, "html.parser")
    table = next((t for t in page.find_all("table") if t.find("th", string="% Net Assets")), None)
    if table is None:
        raise ValueError("운용사 편입 표 없음")
    date_text = table.find_previous(string=re.compile(r"Data as of\s+\d{2}/\d{2}/\d{4}"))
    if not date_text:
        raise ValueError("운용사 기준일 없음")
    date = dt.datetime.strptime(re.search(r"\d{2}/\d{2}/\d{4}", date_text)[0], "%m/%d/%Y").date().isoformat()
    positions = []
    for row in table.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.select("td > .h-data")]
        if len(cells) == 7 and cells[1] and cells[0].endswith("%"):
            positions.append((cells[1], cells[4], float(cells[0][:-1])))
    if not positions:
        raise ValueError("운용사 편입 종목 없음")
    return dict(date=date, source="U.S. Global Investors", url=JETS, basis="issuer",
                positions=sorted(positions, key=lambda row: -row[2]))


def fetch_ishares(ticker):
    url = f"https://www.ishares.com/us/products/{ISHARES[ticker]}/x/latest-holdings.csv"
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    lines = response.content.decode("utf-8-sig").splitlines()
    date_text = next((row[1] for row in csv.reader(lines) if row and row[0] == "Fund Holdings as of"), None)
    header = next((i for i, line in enumerate(lines) if line.startswith("Ticker,Name,")), None)
    if not date_text or header is None:
        raise ValueError("운용사 편입 표 또는 기준일 없음")
    date = dt.datetime.strptime(date_text, "%b %d, %Y").date().isoformat()
    positions = []
    for row in csv.DictReader(lines[header:]):
        weight = row.get("Market Weight") or row.get("Weight (%)")
        if row.get("Asset Class") == "Equity" and row.get("Name") and weight not in (None, "", "-"):
            positions.append((row["Name"], row["Ticker"], float(weight.removesuffix("%"))))
    if not positions:
        raise ValueError("운용사 편입 종목 없음")
    return dict(date=date, source="iShares (BlackRock)", url=url, basis="issuer",
                positions=sorted(positions, key=lambda row: -row[2]))


def fetch_book(ticker):
    slug = ticker.lower()
    response = requests.get(f"{ETFIQ}/data/books/{slug}.json", timeout=15)
    response.raise_for_status()
    data = response.json()
    if data["t"] != ticker or data.get("weightsFrom") not in {"issuer", "derived", "filing"}:
        raise ValueError("종목 코드 또는 비중 출처 미확인")
    date = dt.date.fromisoformat(data["asOf"]).isoformat()
    exchange_codes = data.get("tk") or {}
    positions = []
    for i, (name, code, _, weight, *category) in enumerate(data["h"]):
        if "CASH" not in category and name and isinstance(weight, (int, float)) and isfinite(weight):
            positions.append((name, exchange_codes.get(str(i), code), weight))
    if not positions:
        raise ValueError("공개 편입 종목 없음")
    cite = data.get("cite") or {}
    url = cite.get("source_url") or data.get("src") or ""
    return dict(date=date, source=cite.get("source"),
                url=url if urlparse(url).scheme == "https" else None,
                basis=data["weightsFrom"], etfiq=f"{ETFIQ}/funds/{slug}/holdings/",
                positions=sorted(positions, key=lambda row: -row[2]))


def update_holdings(tickers, today):
    tickers = tuple(dict.fromkeys(tickers))
    current = load_current()
    books = {ticker: current[ticker] for ticker in tickers if ticker in current}

    def load(ticker):
        fetchers = []
        if ticker == "JETS":
            fetchers.append(fetch_jets)
        elif ticker in ISHARES:
            fetchers.append(lambda: fetch_ishares(ticker))
        fetchers.append(lambda: fetch_book(ticker))
        for fetch in fetchers:
            try:
                book = fetch()
                if book["date"] > today.isoformat():
                    raise ValueError(f"미래 기준일 {book['date']}")
                return book
            except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                print(f"[미국 ETF 구성종목] {ticker} 수집 실패: {error}")
        return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        for ticker, book in zip(tickers, pool.map(load, tickers)):
            if book and book["date"] >= books.get(ticker, {}).get("date", ""):
                books[ticker] = book
    if books and books != current:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=OUTPUT.parent) as tmp:
            path = Path(tmp) / OUTPUT.name
            path.write_text(PREFIX + json.dumps(books, ensure_ascii=False, separators=(",", ":")) + ";\n",
                            encoding="utf-8")
            path.replace(OUTPUT)
    print(f"[미국 ETF 구성종목] {len(books)}/{len(tickers)}개 자료")


if __name__ == "__main__":
    from us_weekly import COMPARISON_FUNDS, NY, WEEKLY_FUNDS

    update_holdings([ticker for ticker, *_ in WEEKLY_FUNDS] + [fund.ticker for fund in COMPARISON_FUNDS],
                    dt.datetime.now(NY).date())
