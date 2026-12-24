"""금융위원회 주식시세 V3. 수급 자료와 분리해 로컬에 보관한다."""
import datetime as dt
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests

import config as C

URL = "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V3/getStockPriceInfo_V3"
MARKETS = {"KOSPI": "KS", "KOSDAQ": "KQ"}


def fetch_prices(day):
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY", "").strip()
    if not key:
        raise ValueError("DATA_GO_KR_SERVICE_KEY에 일반 인증키(Decoding)를 설정하세요.")
    date = day.replace("-", "")
    stocks = {}
    received = 0
    page = 1
    total = None
    while True:
        try:
            response = requests.get(URL, params={
                "serviceKey": key, "resultType": "json", "basDt": date,
                "pageNo": page, "numOfRows": 1000,
            }, timeout=30)
            response.raise_for_status()
            payload = response.json()["response"]
            if str(payload["header"]["resultCode"]) not in ("00", "0"):
                raise ValueError
            body = payload["body"]
            count = int(body["totalCount"])
            if total is None:
                total = count
            if total != count or int(body["pageNo"]) != page:
                raise ValueError
            if not total:
                return None
            rows = body["items"]["item"]
            if isinstance(rows, dict):
                rows = [rows]
            if not rows or received + len(rows) > total:
                raise ValueError
            for row in rows:
                if row["basDt"] != date:
                    raise ValueError
                market = MARKETS.get(row["mrktCtg"])
                if not market:
                    continue
                ticker = row["srtnCd"]
                if len(ticker) != 6 or ticker in stocks:
                    raise ValueError
                stocks[ticker] = {
                    "n": row["itmsNm"], "m": market, "c": float(row["clpr"]),
                    "o": float(row["mkp"]) or None, "r": round(float(row["fltRt"]), 2),
                    "cap": round(int(row["mrktTotAmt"]) / 1e8, 1),
                    "tv": round(int(row["trPrc"]) / 1e6, 1), "volume": int(row["trqu"]),
                }
        except (requests.RequestException, KeyError, TypeError, ValueError, OverflowError):
            # 요청 URL과 응답 원문에 인증키가 들어갈 수 있다.
            raise ValueError(f"{day} 주식시세 API 응답 확인 실패 ({page}페이지)") from None
        received += len(rows)
        if received == total:
            break
        page += 1
    for market in MARKETS.values():
        if not any(s["m"] == market and s["c"] > 0 and s["tv"] > 0 for s in stocks.values()):
            raise ValueError(f"{day} {market} 시세 누락")
    return stocks


def latest_available(now):
    from exchange_calendars import get_calendar

    calendar = get_calendar("XKRX")
    cutoff = now.date() if now.hour >= 13 else now.date() - dt.timedelta(days=1)
    release = calendar.date_to_session(cutoff, direction="previous")
    return calendar.previous_session(release).date().isoformat()


def cache_prices(day):
    stocks = fetch_prices(day)
    if stocks is None:
        raise ValueError(f"{day} 공개 시세 없음")
    folder = C.ROOT / "work" / "stock-prices"
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8") as f:
        json.dump({"date": day, "stocks": stocks}, f, ensure_ascii=False)
    Path(f.name).replace(folder / f"{day}.json")
    print(f"[주식시세] {day} 코스피·코스닥 {len(stocks)}종목 저장")
