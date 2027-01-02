#!/bin/bash
set -euo pipefail
cd /opt/kdash
export TZ=Asia/Seoul
day=$(date +%F)
git diff --quiet
git diff --cached --quiet
git pull --ff-only origin main
.venv/bin/python -u collector/run.py --no-notify
if [[ ! -f "data/raw/$day.json.gz" ]]; then exit 0; fi
.venv/bin/python - "$day" <<'PY'
import gzip, json, sys
from pathlib import Path
day = sys.argv[1]
root = Path("docs/data")
with gzip.open(f"data/raw/{day}.json.gz") as f:
    raw = json.load(f)
if raw["date"] != day or raw.get("source") != "kiwoom":
    raise SystemExit("키움 원천 기준일 오류")
if not (root / f"{day}.js").is_file() or day not in (root / "dates.js").read_text():
    raise SystemExit("대시보드 기준일 오류")
for name in ("market-flow-trends", "sector-ranks", "sector-turnover", "etf-trends", "market-size-map"):
    content = (root / f"{name}.js").read_text().split("=", 1)[1].strip().rstrip(";")
    data = json.loads(content)
    if day not in data.get("days", data):
        raise SystemExit(f"{name} {day} 누락")
PY
git add -u -- data/raw/funds.csv docs/data
git add -- docs/data/joint-flows.js "docs/data/joint-prices-${day:0:4}.js"
git add -- "data/raw/$day.json.gz" "docs/data/$day.js" "docs/data/rotation-stocks/$day.js"     "docs/data/sector-members/$day.js" "docs/data/sector-turnover-members/$day.js"     "docs/data/rank-members/${day:0:7}.js"
if ! git diff --cached --quiet; then
    git commit -m "KDASH Korean market close $day"
    git push origin main
fi
