"""금융투자협회 FreeSIS 증시자금 수집."""
from __future__ import annotations

import datetime as dt
import json
import time

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36"}


def _ymd(d: str) -> str:
    return d.replace("-", "")


# ---------------- 금융투자협회 FreeSIS 증시자금 ----------------
# 응답 필드명(tmpV*)은 사이트 개편 시 바뀔 수 있어 여기서만 관리합니다.
# 수집이 틀어지면  python collector/run.py --debug-funds  로 원본 응답을 확인 후 이 매핑을 고치세요.
FREESIS_URL = "https://freesis.kofia.or.kr/meta/getMetaDataList.do"
FUNDS_OBJ = {
    # 증시자금추이: 날짜, 투자자예탁금, 장내파생예수금, RP, 위탁매매미수금, 반대매매금액, 미수금대비반대매매비중
    "STATSCU0100000060BO": {"tmpV1": "date", "tmpV2": "deposit", "tmpV5": "misu",
                            "tmpV6": "bandae", "tmpV7": "bandae_ratio"},
    # 신용공여 잔고추이: 날짜, 신용공여합계, 신용거래융자 전체/유가/코스닥 ...
    "STATSCU0100000070BO": {"tmpV1": "date", "tmpV2": "credit_total",
                            "tmpV3": "credit_kospi", "tmpV4": "credit_kosdaq"},
}


def _freesis(obj: str, start: str, end: str, debug=False) -> list[dict]:
    body = {"dmSearch": {"tmpV40": "1000000", "tmpV41": "1", "tmpV1": "D",
                         "tmpV45": _ymd(start), "tmpV46": _ymd(end), "OBJ_NM": obj}}
    r = requests.post(FREESIS_URL, json=body, headers={**UA, "Content-Type": "application/json"}, timeout=20)
    r.raise_for_status()
    js = r.json()
    rows = js.get("ds1") or js.get("DS1") or []
    # 원본을 남겨 형식이 바뀌었을 때 바로 확인
    from config import ROOT
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / f"funds_raw_{obj}.json").write_text(
        json.dumps({"keys": list(js.keys()), "rows": rows[:5]}, ensure_ascii=False, indent=1), encoding="utf-8")
    if debug:
        print(obj, json.dumps(rows[:3], ensure_ascii=False, indent=1))
    return [{str(k).lower(): v for k, v in row.items()} for row in rows]


def _to_date(v):
    s = "".join(ch for ch in str(v) if ch.isdigit())[:8]
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else None


def fetch_funds(start: str, end: str, debug=False) -> pd.DataFrame:
    """단위: 백만원 (비중은 %). index=date(YYYY-MM-DD)"""
    out = None
    for obj, mp in FUNDS_OBJ.items():
        rows = _freesis(obj, start, end, debug)
        df = pd.DataFrame(rows)
        if df.empty:
            print(f"[증시자금] {obj} 응답 행 없음")
            continue
        mp = {k.lower(): v for k, v in mp.items()}
        if "tmpv1" not in df.columns:
            print(f"[증시자금] {obj} 날짜 항목을 찾지 못함. 받은 항목: {list(df.columns)[:12]}")
            continue
        df = df[[k for k in mp if k in df.columns]].rename(columns=mp)
        df["date"] = df["date"].map(_to_date)
        df = df.dropna(subset=["date"])
        for c in df.columns:
            if c != "date":
                df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", ""), errors="coerce")
        df = df.groupby("date").last()
        out = df if out is None else out.join(df, how="outer")
    if out is None:
        return pd.DataFrame()
    # 단위 보정: 예탁금이 '억원'으로 오면(약 100만 단위) 백만원으로 환산
    if "deposit" in out and out["deposit"].dropna().size and out["deposit"].dropna().median() < 5e6:
        print("[증시자금] 억원 단위로 판단 → 백만원으로 환산")
        for c in ("deposit", "credit_total", "credit_kospi", "credit_kosdaq", "misu", "bandae"):
            if c in out:
                out[c] = out[c] * 100
    return out
