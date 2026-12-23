"""Refresh private source snapshots for the review draft (does not edit registry)."""
import csv
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import config as C

WORK=C.ROOT/"work"/"krics"
NAVER="https://stock.naver.com/api/domestic/market/upjong"
HEADERS={"User-Agent":"Mozilla/5.0","Referer":"https://stock.naver.com/","Accept":"application/json"}

def fetch_industry(job):
    code,label,market=job
    params={"marketType":market,"orderType":"marketSum","size":100}
    rows,seen=[],set()
    for _ in range(20):
        response=requests.get(f"{NAVER}/{code}/stocklist",params=params,headers=HEADERS,timeout=20)
        response.raise_for_status()
        body=response.json()
        for item in body.get("items",[]):
            ticker=item["itemCode"]
            if ticker not in seen:
                rows.append((ticker,item["itemName"],market,label))
                seen.add(ticker)
        if not body.get("hasNext"):
            return rows
        cursor=body.get("cursor")
        if not cursor or cursor==params.get("cursor"):
            raise RuntimeError(f"업종 페이지 반복: {label} {market}")
        params["cursor"]=cursor
        time.sleep(.2)
    raise RuntimeError(f"업종 조회 페이지 초과: {label} {market}")

def main():
    WORK.mkdir(parents=True, exist_ok=True)
    kind="https://kind.krx.co.kr/corpgeneral/corpList.do"
    response=requests.get(kind, params={"method":"download","searchType":"13"},
                          headers={"User-Agent":"Mozilla/5.0","Referer":kind},timeout=30)
    response.raise_for_status()
    if len(response.content)<100000 or b"EXCEL" not in response.content:
        raise ValueError("KIND 상장법인 목록 조회 실패")
    (WORK/"kind-list.raw").write_bytes(response.content)
    groups=[line.split("\t") for line in (C.ROOT/"sectors"/"naver_upjong.txt").read_text(encoding="utf-8").splitlines()]
    jobs=[(code,label,market) for code,label in groups if label!="기타" for market in ("KOSPI","KOSDAQ")]
    rows=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for group in pool.map(fetch_industry,jobs):
            rows.extend(group)
    if len({row[0] for row in rows})!=len(rows) or len(rows)<2500:
        raise ValueError("분류 종목 목록 중복 또는 누락")
    temporary=WORK/"wics-crosscheck.tmp"
    with temporary.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.writer(handle)
        writer.writerow(["ticker","name","market","wics_industry"])
        writer.writerows(sorted(rows))
    temporary.replace(WORK/"wics-crosscheck.csv")
    print(f"KIND / WICS 비교자료 수집: {len(rows)}종목")

if __name__=="__main__":
    main()
