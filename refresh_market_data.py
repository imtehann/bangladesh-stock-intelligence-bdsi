"""Refresh the complete DSE market snapshot and its public indicators."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bdsi.market_refresh import refresh_market_data

live = ROOT / "data" / "live"
today = datetime.now(timezone(timedelta(hours=6))).date().isoformat()
try:
    details = refresh_market_data(live, today)
    results = [{"source": "Full DSE market snapshot", "status": "ok", "details": details}]
except Exception as exc:
    results = [{"source": "Full DSE market snapshot", "status": "failed", "details": str(exc)}]
event = {"time": datetime.now(timezone(timedelta(hours=6))).isoformat(timespec="seconds"),
         "mode": "market", "results": results}
live.mkdir(parents=True, exist_ok=True)
with (live / "runs.jsonl").open("a", encoding="utf-8") as file:
    file.write(json.dumps(event, ensure_ascii=False) + "\n")
print(json.dumps(event, ensure_ascii=False))
if any(item["status"] == "failed" or
       item.get("details", {}).get("changed_needing_review", 0)
       for item in results):
    raise SystemExit(1)
