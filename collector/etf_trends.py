"""KRX 국내 ETF 종가로 대시보드 기준일별 이동평균을 계산한다."""
from __future__ import annotations

import datetime as dt
import json
import tempfile

import pandas as pd

import config as C

ETF_GROUPS = {
    "KS": (
        ("069500", "코스피200", "KODEX 200"),
        ("363580", "정보기술", "KODEX 200IT TR"),
        ("139270", "금융", "TIGER 200 금융"),
        ("227550", "산업재", "TIGER 200 산업재"),
        ("139250", "에너지·화학", "TIGER 200 에너지화학"),
        ("139290", "경기소비재", "TIGER 200 경기소비재"),
        ("139230", "중공업", "TIGER 200 중공업"),
        ("227540", "헬스케어", "TIGER 200 헬스케어"),
        ("139240", "철강·소재", "TIGER 200 철강소재"),
        ("315270", "커뮤니케이션", "TIGER 200커뮤니케이션서비스"),
    ),
    "KQ": (
        ("229200", "코스닥150", "KODEX 코스닥150"),
        ("261060", "정보기술", "TIGER 코스닥150IT"),
        ("261070", "바이오테크", "TIGER 코스닥150바이오테크"),
    ),
    "KR": (
        ("091160", "반도체", "KODEX 반도체"),
        ("091180", "자동차", "KODEX 자동차"),
        ("445290", "로봇", "KODEX 로봇액티브"),
        ("305720", "2차전지", "KODEX 2차전지산업"),
        ("449450", "방산", "PLUS K방산"),
        ("228790", "화장품", "TIGER 화장품"),
    ),
}
WINDOWS = (5, 20, 60)
OUTPUT_PREFIX = "window.KD_ETF_TRENDS="


def _closes(code: str, start: str, end: str) -> pd.Series:
    from pykrx import stock

    prices = stock.get_etf_ohlcv_by_date(start, end, code)
    if prices.empty or "종가" not in prices:
        raise ValueError(f"{code} 종가 응답 없음")
    closes = pd.to_numeric(prices["종가"], errors="coerce")
    closes.index = closes.index.strftime("%Y-%m-%d")
    return closes.sort_index().where(closes > 0)


def _measurements(closes: pd.Series, dates: list[str]) -> dict:
    means = {n: closes.rolling(n).mean() for n in WINDOWS}
    change = (closes / closes.shift(1) - 1) * 100
    values = {}
    for date in dates:
        close = closes.get(date)
        if pd.isna(close):
            continue
        averages = [mean.get(date) for mean in means.values()]
        status = None
        if all(pd.notna(value) for value in averages):
            short, medium, long = averages
            status = "up" if short > medium > long else "down" if short < medium < long else "mixed"
        values[date] = {
            "close": int(close),
            "change": round(float(change[date]), 2) if pd.notna(change[date]) else None,
            "ma": [round(float(v), 2) if pd.notna(v) else None for v in averages],
            "status": status,
        }
    return values


def update_etf_trends(dates: list[str], refresh: list[str]) -> None:
    if not dates:
        return
    output = C.OUT_DIR / "etf-trends.js"
    groups = {group: [{"code": code, "sector": sector, "name": name}
                      for code, sector, name in funds] for group, funds in ETF_GROUPS.items()}
    saved = {}
    if output.exists():
        try:
            previous = json.loads(output.read_text(encoding="utf-8").removeprefix(OUTPUT_PREFIX).rstrip(";\n"))
            if previous.get("groups") == groups and previous.get("windows") == list(WINDOWS):
                saved = {day: rows for day, rows in previous["days"].items() if day in dates}
        except (ValueError, KeyError, AttributeError):
            pass

    targets = sorted(set(refresh).union(set(dates) - saved.keys()))
    if not targets:
        return
    # 60거래일 이동평균을 위해 첫 대상일보다 120일 앞에서 조회한다.
    start = (dt.date.fromisoformat(targets[0]) - dt.timedelta(days=120)).strftime("%Y%m%d")
    end = targets[-1].replace("-", "")
    rows = {date: {} for date in targets}
    calendar = None
    for funds in ETF_GROUPS.values():
        for code, _, _ in funds:
            closes = _closes(code, start, end)
            if calendar is None:
                if pd.isna(closes.get(targets[-1])):
                    raise ValueError(f"{targets[-1]} KRX ETF 종가 미확정")
                calendar = sorted(set(closes.index).union(targets))
            for date, values in _measurements(closes.reindex(calendar), targets).items():
                rows[date][code] = values
            if code not in rows[targets[-1]]:
                raise ValueError(f"{targets[-1]} {code} 종가 없음")
    saved.update(rows)
    data = {"windows": WINDOWS, "groups": groups, "days": dict(sorted(saved.items()))}
    js = OUTPUT_PREFIX + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        handle.write(js)
        temp = C.OUT_DIR / handle.name
    temp.chmod(0o644)
    temp.replace(output)
    print(f"[업종 ETF] {len(saved)}거래일 저장 (최근 {max(saved)})")
