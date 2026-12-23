"""Apply explicit edits from the KDASH Google Sheets '기업별 분류' CSV export.

Usage: python collector/apply_industry_review.py path/to/export.csv
Use --check to validate and print proposed changes without writing.
The current registry remains the source for all analysis until review is applied.
"""
import argparse
import csv
from datetime import date
from pathlib import Path

import config as C
from industry_registry import write_group_files

def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet_csv", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    registry = read_rows(C.INDUSTRY_CLASSIFICATION)
    taxonomy = {row["code"]: row for row in read_rows(C.INDUSTRY_TAXONOMY)}
    by_ticker = {row["ticker"]:row for row in registry}
    changes = {}
    notes = {}
    themes = {}
    seen = set()
    for row in read_rows(args.sheet_csv):
        ticker = row["종목코드"].strip().zfill(6)
        if ticker not in by_ticker or ticker in seen:
            raise ValueError(f"분류표 종목코드 불일치 또는 중복: {ticker}")
        seen.add(ticker)
        current = by_ticker[ticker]
        issuer = current["issuer_ticker"]
        code = row.get("수정 업종코드","").strip()
        if code:
            if code not in taxonomy or current["status"] == "제외":
                raise ValueError(f"적용할 수 없는 분류: {ticker} {code}")
            if issuer in changes and changes[issuer] != code:
                raise ValueError(f"동일 법인의 보통주·우선주 수정 분류가 다릅니다: {issuer}")
            changes[issuer] = code
            if row.get("검토 메모","").strip():
                notes[issuer] = row["검토 메모"].strip()
        theme = row.get("테마 태그","").strip()
        if theme != current.get("theme",""):
            if issuer in themes and themes[issuer] != theme:
                raise ValueError(f"동일 법인의 테마 태그 수정이 다릅니다: {issuer}")
            themes[issuer] = theme
    if seen != set(by_ticker):
        raise ValueError("필터링된 부분 CSV입니다. 기업별 분류 전체를 내보내세요.")
    for row in registry:
        ticker,issuer=row["ticker"],row["issuer_ticker"]
        if issuer in changes:
            code=changes[issuer]
            if code != row["code"]:
                print(ticker,row["name"],row["sector"],"->",taxonomy[code]["leaf"])
            row.update(code=code,sector=taxonomy[code]["leaf"],status="사용자 검토",
                       reason=notes.get(issuer,"구글시트 사용자 직접 수정"),as_of=date.today().isoformat())
        if issuer in themes:
            row["theme"]=themes[issuer]
    print(f"검토된 법인 {len(changes)}개 / 테마 변경 {len(themes)}개")
    if args.check:
        return
    temporary=C.INDUSTRY_CLASSIFICATION.with_suffix(".tmp")
    with temporary.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(registry[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(registry)
    temporary.replace(C.INDUSTRY_CLASSIFICATION)
    write_group_files(registry,taxonomy)
    print("등록부 갱신 완료. 전체 기간의 새 분류 재계산 필요.")

if __name__=="__main__":
    main()
