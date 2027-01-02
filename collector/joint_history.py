"""Daily sector flows and closing prices for the joint-flow detail table."""
import gzip
import json
from datetime import date, timedelta
from tempfile import NamedTemporaryFile

import config as C
from analyze import load_sector_map, sector_revision
from sector_rotation import sector_rotation


def read(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"))


def write(path, name, data):
    payload = f"window.{name}=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(payload)
    C.OUT_DIR.joinpath(handle.name).chmod(0o644)
    C.OUT_DIR.joinpath(handle.name).replace(path)


def update_joint_history(targets):
    files = {p.stem: p for p in C.OUT_DIR.glob("????-??-??.js")}
    if not files:
        return
    flow_path = C.OUT_DIR / "joint-flows.js"
    history = read(flow_path, {})
    revision = sector_revision()
    if history.get("revision") != revision:
        history = {"revision": revision, "days": {}}
    flows = history["days"]
    primary = load_sector_map({})[0]
    start = (date.fromisoformat(min(files)) - timedelta(days=365)).isoformat()
    archive = C.ROOT / "work" / "krics" / "full-prices"
    for year in range(int(start[:4]), int(max(files)[:4])+1):
        path = C.OUT_DIR / f"joint-prices-{year}.js"
        prices = read(path, {})
        changed = False
        if not prices and year <= int(min(files)[:4]):
            for source in sorted(archive.glob(f"{year}-??-??.json.gz")):
                day = source.name[:10]
                if start <= day < min(files):
                    with gzip.open(source, "rt") as handle:
                        prices[day] = {code: int(row[1]) for code, row in json.load(handle).items()}
                    changed = True
        for day in sorted(files):
            if day[:4] != str(year) or (day in flows and day in prices and day not in targets):
                continue
            with gzip.open(C.RAW_DIR / f"{day}.json.gz", "rt") as handle:
                raw = json.load(handle)
            daily = sector_rotation(raw, primary)
            markets = {}
            for market in ("KS", "KQ"):
                foreign = daily["foreign"].get(market, {})
                institution = daily["institution"].get(market, {})
                markets[market] = {
                    name: [round(foreign[name][0], 3), round(institution[name][0], 3)]
                    for name in sorted(foreign.keys() & institution.keys())
                }
            flows[day] = {"source": raw.get("source", "krx"), **markets}
            prices[day] = {code: int(row["c"]) for code, row in raw["stocks"].items() if row["c"] and row["c"] > 0}
            changed = True
        if changed:
            write(path, f"KD_JOINT_PRICES_{year}", dict(sorted(prices.items())))
    write(flow_path, "KD_JOINT_FLOWS", history)
