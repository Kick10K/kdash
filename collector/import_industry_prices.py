"""Expand the historical cache to all available KOSPI/KOSDAQ equities.

Use locally downloaded yearly marcap parquet files. Cross-check all existing
KRX/cache observations before publishing any new history. Current issuer
classification is deliberately kept separate from historic price eligibility.
"""
import argparse
import gzip
import json
from pathlib import Path

import pandas as pd

import config as C
from backfill_sector_ranks import save_json

MARKETS={"KOSPI":"KS","KOSDAQ":"KQ","KOSDAQ GLOBAL":"KQ"}


def read(path):
    with gzip.open(path,"rt",encoding="utf-8") as handle:
        return json.load(handle)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marcap-dir",type=Path,default=C.ROOT/"work"/"krics"/"marcap")
    parser.add_argument("--cache-dir",type=Path,default=C.ROOT/"work"/"krics"/"full-prices")
    args=parser.parse_args()
    old=C.ROOT/"work"/"kr-sector-rank-prices"
    cache=args.cache_dir
    cache.mkdir(parents=True,exist_ok=True)
    indices=read(old/"indices.json.gz")
    dates=set(indices["KOSPI"])
    assert dates==set(indices["KOSDAQ"])
    checked=matched=0
    failures=[]
    raw_conflicts=[]
    for year in range(int(min(dates)[:4]),int(max(dates)[:4])+1):
        path=args.marcap_dir/f"marcap-{year}.parquet"
        frame=pd.read_parquet(path,columns=["Date","Code","Market","Close","ChangesRatio","Marcap"])
        frame=frame[frame["Market"].isin(MARKETS)]
        if frame.duplicated(["Date","Code"]).any():
            raise ValueError(f"{year} duplicate market observations")
        for day,group in frame.groupby("Date"):
            day=day.date().isoformat()
            if day not in dates:continue
            raw_path=C.RAW_DIR/f"{day}.json.gz"
            direct_path=cache/f"{day}.json.gz"
            previous_path=old/f"{day}.json.gz"
            result={ticker:[MARKETS[market],float(close),round(float(change),2),round(float(cap)/1e8,1)]
                    for ticker,market,close,change,cap in group[["Code","Market","Close","ChangesRatio","Marcap"]].dropna().itertuples(index=False,name=None)
                    if close>0 and cap>0}
            if len(result)<1500:
                failures.append((day,"insufficient market coverage",len(result)))
                continue
            if raw_path.exists():
                raw=read(raw_path)["stocks"]
                prior={ticker:[row["m"],row["c"],row["r"],row["cap"]] for ticker,row in raw.items()
                       if row["c"] and row["cap"]}
            elif previous_path.exists():
                prior=read(previous_path)
            elif direct_path.exists():
                prior=read(direct_path)
            else:
                failures.append((day,"no independent reference",0))
                continue
            common=prior.keys() & result.keys()
            diff=[ticker for ticker in common if abs(float(prior[ticker][1])-result[ticker][1])>0.01 or
                  abs(float(prior[ticker][2])-result[ticker][2])>0.011 or
                  abs(float(prior[ticker][3])-result[ticker][3])>0.11]
            if raw_path.exists():
                if len(common)<len(prior)*.95 or len(diff)>max(3,len(common)*.005):
                    raw_conflicts.append((day,len(common),len(prior),len(diff)))
                # The dated KDASH raw snapshot is authoritative for sessions
                # where prices and investor flows were collected together.
                continue
            checked+=len(common);matched+=len(common)-len(diff)
            if len(common)<len(prior)*.95 or len(diff)>max(3,len(common)*.005):
                failures.append((day,len(common),len(prior),len(diff),diff[:4]))
                continue
            # Independent observations take precedence wherever a small
            # discrepancy exists. The archive fills only missing stocks.
            if not raw_path.exists():
                for ticker in common:
                    result[ticker]=prior[ticker]
                save_json(direct_path,result)
        print(f"{year}: {checked:,} observations compared, {len(failures)} sessions flagged",flush=True)
    missing=[day for day in sorted(dates) if not (C.RAW_DIR/f"{day}.json.gz").exists() and not (cache/f"{day}.json.gz").exists()]
    if failures or missing:
        print("discrepancies",failures[:30],"missing",missing[:30],flush=True)
        raise ValueError(f"{len(failures)} flagged days / {len(missing)} missing days")
    save_json(cache/"indices.json.gz",indices)
    metadata={"sessions":len(dates),"first":min(dates),"last":max(dates),"checked":checked,
              "matching":matched,"raw_conflicts":raw_conflicts,
              "sources":["https://github.com/kkndu0429-lang/marcap","https://github.com/Vahala-9778/judoju-marcap-data"]}
    (cache/"validation.json").write_text(json.dumps(metadata,ensure_ascii=False),encoding="utf-8")
    print(f"Validated {len(dates)} sessions, {checked:,} historical overlapping observations, {matched/checked:.3%} matching")
    print("Conflicting recent archive observations excluded in favor of KRX raw:",raw_conflicts)
if __name__=="__main__":
    main()
