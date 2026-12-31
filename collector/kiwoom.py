"""키움 국내주식 REST API. 비밀값은 환경변수로만 읽는다."""
import os
import time
from decimal import Decimal
from functools import lru_cache

import requests

BASE = "https://api.kiwoom.com"
FIELDS = ("ind_invsr", "frgnr_invsr", "orgn", "fnnc_invt", "insrnc", "invtrt",
          "etc_fnnc", "bank", "penfnd_etc", "samo_fund", "natn", "etc_corp")
FLOW_REQUEST = dict(mrkt_tp="000", amt_qty_tp="1", trde_tp="0", stex_tp="3")


def number(value):
    value = Decimal(str(value).strip().replace(",", ""))
    if not value.is_finite():
        raise ValueError("유효하지 않은 숫자")
    return value


def amounts(row):
    result = {}
    for field in FIELDS:
        won = number(row[field]) * 1_000_000
        if won != int(won):
            raise ValueError("원 단위 미만 금액")
        result[field] = int(won)
    return result


def ticker(row):
    code = row["stk_cd"].removesuffix("_AL")
    if len(code) != 6 or not code.isascii() or not code.isalnum():
        raise ValueError("종목코드 오류")
    return code


class Client:
    def __init__(self):
        self.session = requests.Session()
        self.last = 0
        self.token = None

    def post(self, path, body, headers):
        time.sleep(max(0, 0.4 - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        try:
            r = self.session.post(BASE + path, json=body, headers=headers, timeout=30)
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError):
            raise ValueError(f"키움 {path} 응답 실패") from None
        if str(data.get("return_code")) != "0":
            raise ValueError(f"키움 {path} 오류 코드 {data.get('return_code')}")
        return data, r.headers

    def authorize(self):
        key = os.getenv("KIWOOM_APP_KEY")
        secret = os.getenv("KIWOOM_APP_SECRET")
        if not key or not secret:
            raise ValueError("KIWOOM_APP_KEY와 KIWOOM_APP_SECRET 설정 필요")
        data, _ = self.post("/oauth2/token", dict(grant_type="client_credentials",
                            appkey=key, secretkey=secret), {})
        self.token = data["token"]
        if not self.token:
            raise ValueError("키움 접근토큰 누락")

    def pages(self, tr, path, body, field):
        if not self.token:
            self.authorize()
        headers = {"api-id": tr, "authorization": "Bearer " + self.token}
        seen = set()
        while True:
            data, response = self.post("/api/dostk/" + path, body, headers)
            rows = data[field]
            if not isinstance(rows, list):
                raise ValueError(f"{tr} 목록 형식 오류")
            yield from rows
            if response.get("cont-yn") == "N":
                return
            key = response.get("next-key")
            if response.get("cont-yn") != "Y" or not key or key in seen or not rows:
                raise ValueError(f"{tr} 연속조회 오류")
            seen.add(key)
            headers.update({"cont-yn": "Y", "next-key": key})

    def investor(self, code, day):
        body = dict(dt=day, stk_cd=code + "_AL", amt_qty_tp="1", trde_tp="0", unit_tp="1")
        for row in self.pages("ka10059", "stkinfo", body, "stk_invsr_orgn"):
            if row["dt"] == day:
                return row
            if row["dt"] < day:
                break
        raise ValueError(f"{day} {code} ka10059 자료 없음")

    def universe(self):
        result = {}
        for market, flag in (("KS", "0"), ("KQ", "10")):
            for row in self.pages("ka10099", "stkinfo", {"mrkt_tp": flag}, "list"):
                # ka10099 코스피 목록에는 ETF·ETN도 포함된다.
                if row["marketName"] not in ("거래소", "코스닥", "리츠", "인프라투자금융"):
                    continue
                code = row["code"]
                if code in result:
                    raise ValueError(f"중복 종목 {code}")
                result[code] = (market, row)
        return result

    def quotes(self, codes):
        for start in range(0, len(codes), 50):
            body = {"stk_cd": "|".join(c + "_AL" for c in codes[start:start + 50])}
            yield from self.pages("ka10095", "stkinfo", body, "atn_stk_infr")

    def index(self, code, day):
        return self.pages("ka20006", "chart", dict(inds_cd=code, base_dt=day), "inds_dt_pole_qry")

    def etf(self, code):
        return self.pages("ka40003", "etf", {"stk_cd": code}, "etfdaly_trnsn")


@lru_cache(maxsize=1)
def client():
    return Client()


@lru_cache(maxsize=2)
def sectors(market):
    return list(client().pages("ka10101", "stkinfo", {"mrkt_tp": market}, "list"))


def index_code(code, label):
    if code[:2] in ("10", "20") and code[-2:] in ("02", "03", "04"):
        # Kiwoom lists the KOSDAQ size indices under their KRX index names.
        market = "0" if code.startswith("10") else "1"
        candidate, name = {
            "1002": ("002", "대형주"), "1003": ("003", "중형주"), "1004": ("004", "소형주"),
            "2002": ("138", "KOSDAQ100"), "2003": ("139", "KOSDAQMID300"), "2004": ("140", "KOSDAQSMALL"),
        }[code]
        if not any(row["code"] == candidate and row["name"].replace(" ", "").upper() == name
                   for row in sectors(market)):
            raise ValueError(f"키움 {label} 지수코드 미확인")
        return candidate
    names = [row["code"] for row in sectors("1")
             if label in row["name"].replace(" ", "") and "150" in row["name"]]
    if len(names) != 1:
        raise ValueError(f"키움 코스닥150 {label} 지수코드 미확인")
    return names[0]


def price_series(code, start, end, *, etf=False):
    api = client()
    rows = api.etf(code) if etf else api.index(code, end)
    values = {}
    for row in rows:
        day = row["cntr_dt" if etf else "dt"]
        if day < start:
            break
        if day > end:
            continue
        if day in values:
            raise ValueError(f"{code} {day} 중복")
        price = abs(number(row["cur_prc"])) / (1 if etf else 100)
        turnover = None if etf else int(number(row["trde_prica"]) * 1_000_000)
        if price > 0:
            values[day] = (float(price), turnover)
    if end not in values:
        raise ValueError(f"{code} {end} 종가 없음")
    return values
