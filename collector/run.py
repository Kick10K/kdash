"""수집 + 계산 실행기

  python collector/run.py                 # 오늘(최근 거래일) 수집 후 계산
  python collector/run.py --date 2026-10-08
  python collector/run.py --backfill 60   # 과거 60거래일 일괄 수집(최초 1회 권장)
  python collector/run.py --rebuild       # 저장된 원천 데이터로 모든 날짜 JSON 재계산
  python collector/run.py --sample        # 가상 데이터로 대시보드 시험
  python collector/run.py --debug-funds   # 증시자금 원본 응답 확인
  python collector/run.py --funds-only    # 증시자금만 다시 받고 재계산
  python collector/run.py --etf-only      # 업종 ETF 추세만 다시 계산
  python collector/run.py --us-only       # 미국 ETF MMT만 갱신
  python collector/run.py --active-etf-only  # 국내 액티브 ETF 편입 변화만 갱신
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

import config as C  # noqa: E402
from analyze import build_many, raw_dates, sector_revision, write_output  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))


def today_kst():
    return dt.datetime.now(KST).date()


def update_funds(end: str, days_back=400, debug=False):
    from fetch_krx import fetch_funds
    start = (dt.date.fromisoformat(end) - dt.timedelta(days=days_back)).isoformat()
    try:
        new = fetch_funds(start, end, debug=debug)
    except Exception as e:
        print("[증시자금] 수집 실패:", e)
        return
    if new.empty:
        print("[증시자금] 응답 없음")
        return
    old = pd.read_csv(C.FUNDS_CSV, dtype={"date": str}).set_index("date") if C.FUNDS_CSV.exists() else None
    df = new if old is None else new.combine_first(old)
    df.sort_index().to_csv(C.FUNDS_CSV)
    print(f"[증시자금] {len(df)}일 저장 (최근 {df.index.max()})")


def update_etfs(refresh=None):
    from etf_trends import update_etf_trends

    published = sorted(p.stem for p in C.OUT_DIR.glob("????-??-??.js"))
    try:
        update_etf_trends(published, published[-5:] if refresh is None else refresh)
    except Exception as e:
        print("[업종 ETF] 수집 실패:", e)
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--prices-only", action="store_true", help="금융위원회 주식시세만 로컬에 저장")
    ap.add_argument("--backfill", type=int, default=0)
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--debug-funds", action="store_true")

    ap.add_argument("--funds-only", action="store_true", help="증시자금만 다시 받고 전체 재계산 (KRX 로그인 불필요)")
    ap.add_argument("--etf-only", action="store_true", help="업종 ETF 추세만 다시 계산")
    ap.add_argument("--active-etf-only", action="store_true", help="국내 액티브 ETF 편입 변화만 갱신")
    ap.add_argument("--us-only", action="store_true", help="미국 업종 ETF MMT만 갱신")
    ap.add_argument("--no-notify", action="store_true", help="텔레그램 알림 끄기")
    a = ap.parse_args()
    if a.backfill < 0:
        ap.error("--backfill은 양수여야 합니다.")

    if a.prices_only:
        from stock_prices import cache_prices, latest_available

        try:
            latest = latest_available(dt.datetime.now(KST))
            target = dt.date.fromisoformat(a.date).isoformat() if a.date else latest
            if target > latest:
                sys.exit(f"{target} 과거 시세 공개 전")
            cache_prices(target)
        except ValueError as error:
            sys.exit(str(error))
        return

    if a.debug_funds:
        update_funds(today_kst().isoformat(), 10, debug=True)
        return

    if a.active_etf_only:
        from active_etf import update_active_etfs

        update_active_etfs(sorted(p.stem for p in C.OUT_DIR.glob("????-??-??.js")))
        return

    if a.us_only:
        from us_mmt import main as update_us_mmt

        update_us_mmt()
        return

    if a.etf_only:
        if not update_etfs():
            sys.exit(1)
        return

    if a.sample:
        from sample_data import make_sample
        make_sample()
        dates = raw_dates()[-45:]
    elif a.rebuild or a.funds_only:
        if a.funds_only:
            update_funds(today_kst().isoformat())
        dates = raw_dates()
    else:
        from collect_kiwoom_flow import collect
        from exchange_calendars import get_calendar

        end = dt.date.fromisoformat(a.date) if a.date else today_kst()
        calendar = get_calendar("XKRX")
        if not calendar.is_session(end.isoformat()):
            print(f"{end} 휴장")
            return
        targets = [end]
        if a.backfill > 1:
            start = calendar.session_offset(end.isoformat(), 1 - a.backfill)
            targets = [d.date() for d in calendar.sessions_in_range(start, end.isoformat())]
        dates = []
        for day in targets:
            try:
                if collect(day):
                    dates.append(day.isoformat())
            except (ValueError, OSError, KeyError, StopIteration) as error:
                sys.exit(str(error))
        update_funds(end.isoformat())

    stored = set(raw_dates())
    if len(dates) > 150 and not a.rebuild:
        print(f"[계산] 오래된 날짜는 건너뛰고 최근 150거래일만 화면용으로 계산합니다 (백테스트에는 전부 사용)")
        dates = sorted(dates)[-150:]
    todo = [d for d in sorted(dates) if d in stored]
    refresh_dates = todo
    if todo:
        import time
        from market_breadth import sector_breadth_counts, update_market_breadth
        from sector_rank_history import rank_snapshot, write_rank_history
        from sector_rank_members import write_rank_members

        # 5·20거래일 상세도 같은 분류를 쓰도록 분류 변경 시 공개 이력을 함께 재계산한다.
        if not a.sample and not a.rebuild:
            published = sorted(C.OUT_DIR.glob("????-??-??.js"))
            revision = sector_revision()
            if published and not all(f'"sector_classification_revision":"{revision}"' in
                                     path.read_text(encoding="utf-8") for path in published):
                todo = sorted(stored)
                print("[섹터 분류] 분류표 변경으로 저장 거래일 전체 재계산")
        t0 = time.time()
        breadth_by_date, rank_history, member_rows = {}, {}, {}
        stored_indices = {day: i for i, day in enumerate(sorted(stored))}
        for d, data in build_many(todo, audit=not a.sample):
            write_output(d, data)
            breadth_by_date[d] = sector_breadth_counts(data["sectors"])
            rank_history[d] = rank_snapshot(data, min(stored_indices[d], 20))
            member_catalog, inputs = data["sector_rank_member_inputs"]
            member_rows.update(inputs)
            print(f"[계산] {d} 완료")
        if not a.sample:
            write_rank_members(C.OUT_DIR, rank_history[todo[-1]][1], member_catalog, member_rows)
        write_rank_history(C.OUT_DIR, rank_history)
        from institution_streaks import write_institution_streaks

        write_institution_streaks()
        if not a.sample:
            from joint_history import update_joint_history

            update_joint_history(todo)
        print(f"[계산] {len(todo)}일 · {time.time() - t0:.0f}초")
        if not (a.sample or a.funds_only):
            try:
                update_market_breadth(breadth_by_date)
            except Exception as e:
                print("[시장 브레스] 계산 실패:", e)

        if not (a.sample or a.funds_only):
            try:
                from sector_turnover import update_sector_turnover

                update_sector_turnover()
            except Exception as e:
                print("[섹터 거래대금] 집계 실패:", e)

    if todo and not (a.sample or a.rebuild or a.funds_only):
        update_etfs(refresh_dates)
        try:
            from market_flow_trends import update_market_flow_trends

            published = sorted(p.stem for p in C.OUT_DIR.glob("????-??-??.js"))
            update_market_flow_trends(published, refresh_dates)
        except Exception as e:
            print("[시장 투자자 수급] 수집 실패:", e)
        try:
            from market_size_map import update_market_size_map

            update_market_size_map(sorted(p.stem for p in C.OUT_DIR.glob("????-??-??.js")))
        except Exception as e:
            print("[시장 규모별 거래대금·등락] 수집 실패:", e)
        try:
            from active_etf import update_active_etfs

            update_active_etfs(sorted(p.stem for p in C.OUT_DIR.glob("????-??-??.js")))
        except Exception as e:
            print("[액티브 ETF] 수집 실패:", e)

    if not (a.sample or a.rebuild or a.funds_only) and (C.ROOT / "work" / "us-mmt").exists():
        try:
            from us_mmt import main as update_us_mmt

            update_us_mmt()
        except Exception as e:
            print("[미국 MMT] 수집 실패:", e)

    if not (a.sample or a.rebuild or a.funds_only or a.no_notify):
        try:
            from notify import notify_latest
            notify_latest()
        except Exception as e:
            print("[텔레그램] 오류:", e)


if __name__ == "__main__":
    import tee
    tee.start()
    main()
