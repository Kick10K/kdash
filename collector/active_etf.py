"""Collect dated ETF creation-basket disclosures from the fund managers."""
from __future__ import annotations

import gzip
import json
import tempfile
import time

from bs4 import BeautifulSoup
import requests

import config as C

FUNDS = (
    ("0162Y0", "TIME 코스닥액티브", "타임폴리오자산운용", "24"),
    ("0163Y0", "KoAct 코스닥액티브", "삼성액티브자산운용", "2ETFU6"),
    ("0220B0", "DS 코스닥액티브", "DS자산운용", "0220B0"),
    ("0193G0", "KoAct 코스피액티브", "삼성액티브자산운용", "2ETFV2"),
    ("494330", "ACE 라이프자산주주가치액티브", "한국투자신탁운용", "K55101EE7904"),
    ("445290", "KODEX 로봇액티브", "삼성자산운용", "2ETFH5"),
    ("0221Z0", "ACE K바이오코스닥액티브", "한국투자신탁운용", "K55101EW2317"),
    ("0243M0", "DS AI반도체액티브", "DS자산운용", "0243M0"),
    ("385720", "TIME 코스피액티브", "타임폴리오자산운용", "11"),
    ("441800", "TIME Korea플러스배당액티브", "타임폴리오자산운용", "12"),
    ("495060", "TIME 코리아밸류업액티브", "타임폴리오자산운용", "15"),
    ("463050", "TIME K바이오액티브", "타임폴리오자산운용", "13"),
    ("404120", "TIME K신재생에너지액티브", "타임폴리오자산운용", "16"),
    ("385710", "TIME K이노베이션액티브", "타임폴리오자산운용", "17"),
    ("410870", "TIME K컬처액티브", "타임폴리오자산운용", "1"),
)
LISTED = {"0243M0": "2026-10-13"}
HISTORY_DAYS = 21
PREFIX = "window.KD_ACTIVE_ETF="


def _listed_stocks(dates):
    names = {}
    for day in dates:
        path = C.RAW_DIR / f"{day}.json.gz"
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as source:
                names.update({ticker: row["n"] for ticker, row in json.load(source)["stocks"].items()})
    if not names:
        raise ValueError("국내 주식 종목 목록 없음")
    return names


def _get(client, url, **params):
    response = client.get(url, params=params, timeout=12)
    response.raise_for_status()
    return response


def _rows(client, issuer, fund, day):
    compact = day.replace("-", "")
    if issuer == "타임폴리오자산운용":
        response = _get(client, "https://timeetf.co.kr/m11_view.php", idx=fund, pdfDate=day)
        page = BeautifulSoup(response.content, "html.parser")
        if page.select_one("input[name=pdfDate]")["value"] != day:
            raise ValueError("공시 날짜 불일치")
        rows = [[cell.get_text(strip=True) for cell in row.select("td")]
                for row in page.select(".moreList1 tbody tr")]
        return [(row[0], row[2]) for row in rows if len(row) >= 3]

    if issuer == "DS자산운용":
        payload = _get(client, f"https://dsetf.com/api/etf/{fund}/holdings-by-date", date=day).json()
        if payload["date"] != day:
            raise ValueError("공시 날짜 불일치")
        return [(row["ticker"], row["quantity"]) for row in payload["items"]]

    if issuer == "한국투자신탁운용":
        payload = _get(client, f"https://papi.aceetf.co.kr/api/funds/{fund}/pdf",
                       page=1, size=1000, std_dt=compact).json()
        if payload["std_DT"] != day:
            raise ValueError("공시 날짜 불일치")
        return [(row["jm_KSC_CD"], row["cu_ITEM_CNT"]) for row in payload["pdfList"]]

    if issuer == "삼성액티브자산운용":
        origin = "https://www.samsungactive.co.kr/api/v1/product/etf-pdf/"
        date_param = compact
    else:
        origin = "https://www.samsungfund.com/api/v1/kodex/product-pdf/"
        date_param = day.replace("-", ".")
    pdf = _get(client, f"{origin}{fund}.do", gijunYMD=date_param).json()["pdf"]
    if pdf["gijunYMD"] != compact or len(pdf["list"]) != int(pdf["totalCnt"]):
        raise ValueError("공시 날짜 또는 구성종목 수 불일치")
    return [(row["itmNo"], row["applyQ"]) for row in pdf["list"]]


def _basket(rows, names):
    positions = {}
    for ticker, raw in rows:
        if isinstance(ticker, str) and len(ticker) == 12 and ticker.startswith("KR7"):
            ticker = ticker[3:9]
        if ticker not in names:
            continue
        quantity = int(str(raw).replace(",", ""))
        if quantity < 0 or ticker in positions:
            raise ValueError(f"{ticker} 주식 수량 오류")
        if quantity:
            positions[ticker] = quantity
    if not positions:
        raise ValueError("국내 주식 구성 수량 없음")
    return positions


def update_active_etfs(dates: list[str]) -> None:
    if not dates:
        raise ValueError("대시보드 거래일 없음")
    output = C.OUT_DIR / "active-etf.js"
    previous = {}
    if output.exists():
        previous = json.loads(output.read_text(encoding="utf-8").removeprefix(PREFIX).rstrip(";\n"))

    history = dates[-HISTORY_DAYS:]
    names = previous.get("names", {})
    names.update(_listed_stocks(history))
    exchange = previous.get("days", {})
    published = previous.get("issuerDays", {})
    failures = []
    rate_limited = set()
    with requests.Session() as client:
        for day in reversed(history):
            positions = published.setdefault(day, {})
            for code, _, issuer, fund in FUNDS:
                if day < LISTED.get(code, "") or code in positions or issuer in rate_limited:
                    continue
                try:
                    positions[code] = _basket(_rows(client, issuer, fund, day), names)
                except requests.HTTPError as error:
                    if error.response.status_code == 429:
                        rate_limited.add(issuer)
                    failures.append(f"{day} {code} ({error})")
                except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                    failures.append(f"{day} {code} ({error})")
                time.sleep(0.3)

    published = {day: data for day, data in sorted(published.items()) if data}
    used = {ticker for source in (exchange, published) for baskets in source.values()
            for positions in baskets.values() for ticker in positions}
    header = {"funds": [{"code": code, "name": name, "issuer": issuer} for code, name, issuer, _ in FUNDS],
              "names": {ticker: names[ticker] for ticker in sorted(used)}}
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(PREFIX + json.dumps(header, ensure_ascii=False, separators=(",", ":"))[:-1])
        for key, source in (("days", exchange), ("issuerDays", published)):
            days = ",\n".join(f'{json.dumps(day)}:{json.dumps(baskets, separators=(",", ":"))}'
                                for day, baskets in source.items())
            handle.write(f',"{key}":{{\n{days}\n}}')
        handle.write("};\n")
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[액티브 ETF] 운용사 공시 {len(published)}거래일 저장 · 최근 {max(published, default='없음')}")
    if failures:
        print(f"[액티브 ETF] 조회 실패 {len(failures)}건: " + " / ".join(failures[:8]))
        raise RuntimeError("액티브 ETF 구성내역 일부 누락")
