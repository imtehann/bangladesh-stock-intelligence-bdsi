"""Scheduled research jobs. A failed source leaves prior records unchanged."""
import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from .data import ROOT, SCHEMAS, load_dataset, number
from .research import analyse, research_report
from .sources import (Budget, BSEC_URL, BB_INDEX, SQUARE_URL, parse_bsec,
                      find_bb_report, parse_bb_market, parse_square, merge_records, SQUARE_ARCHIVE,
                      find_square_report, find_economic_report, parse_economy, read_records)
from .market_refresh import refresh_market_data

LIVE = ROOT / "data" / "live"
BD_TIME = timezone(timedelta(hours=6))

def timestamp():
    return datetime.now(BD_TIME).isoformat(timespec="seconds")

def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)

def save_alert(folder, alert):
    path = folder / "alerts.json"
    alerts = read_json(path, [])
    if not any(a["id"] == alert["id"] for a in alerts):
        alerts.insert(0, alert)
        write_json(path, alerts[:200])

def snapshot_review(folder, today):
    # Reports are regenerated from available records; missing values remain missing.
    from .data import load_table
    data = {key: load_table(folder, key) for key in SCHEMAS}
    old = read_json(folder / "review_state.json", {})
    state = {}
    for symbol in data["companies"]["symbol"]:
        result = analyse(data, symbol, today)
        if "risk" not in result:
            continue
        last = result["latest"]
        current = {"fiscal_end": last["fiscal_end"], "net_income": number(last.get("net_income")),
                   "risk": result["risk"], "lists": result["lists"],
                   "warnings": [w["code"] for w in result["warnings"]]}
        previous = old.get(symbol)
        if previous:
            def alert(kind, message):
                save_alert(folder, {"id": f"{symbol}:{kind}:{today}:{current['fiscal_end']}",
                                    "date": today, "symbol": symbol, "kind": kind, "message": message,
                                    "source_url": last["source_url"]})
            if current["fiscal_end"] > previous["fiscal_end"]:
                a, b = previous.get("net_income"), current["net_income"]
                if a is not None and b is not None and a != b:
                    alert("Fundamentals", "Reported net income " + ("improved." if b > a else "deteriorated."))
            if abs(current["risk"]-previous["risk"]) >= 10:
                alert("Risk change", f"Screening risk changed from {previous['risk']} to {current['risk']}.")
            if "Value trap warning" in current["lists"] and "Value trap warning" not in previous["lists"]:
                alert("Value trap", "A value-trap screening warning was triggered.")
            new_governance = set(current["warnings"]) - set(previous.get("warnings", []))
            if new_governance & {"audit", "late_filing", "regulatory_issue", "related_party"}:
                alert("Governance", "New governance evidence requires review.")
        state[symbol] = current
        report_dir = folder / "reports"
        report_dir.mkdir(exist_ok=True)
        (report_dir / f"{symbol}.md").write_text(research_report(data, symbol, today), encoding="utf-8")
    write_json(folder / "review_state.json", state)

def run_job(mode, folder=LIVE, budget=None):
    if mode not in ("daily", "weekly", "monthly", "market"):
        raise ValueError("Unknown schedule")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    budget = budget or Budget()
    today = datetime.now(BD_TIME).date().isoformat()
    results = []
    def perform(name, function):
        try:
            details = function()
            results.append({"source": name, "status": "ok", "details": details})
        except Exception as exc:
            response = getattr(exc, "response", None)
            status = getattr(response, "status_code", None)
            results.append({"source": name, "status": "failed",
                            "details": (str(exc)[:1500] or type(exc).__name__) +
                            (f" HTTP {status}" if status else "")})
    def bsec():
        rows = parse_bsec(budget.get(BSEC_URL), today)
        result = merge_records(folder, "disclosures", rows, ["source_url"], ["title", "date"])
        # Only newly seen releases generate alerts.
        from .sources import read_records
        known_alerts = {a["id"] for a in read_json(folder / "alerts.json", [])}
        if result["added"]:
            existing_ids = read_json(folder / "bsec_seen.json", [])
            for row in rows:
                key = "bsec:" + row["source_url"]
                if key not in known_alerts and row["source_url"] not in existing_ids:
                    save_alert(folder, {"id": key, "date": today, "symbol": "",
                                        "kind": "Regulatory release", "message": row["title"],
                                        "source_url": row["source_url"]})
            write_json(folder / "bsec_seen.json", sorted(set(existing_ids) | {r["source_url"] for r in rows}))
        return result
    index = None
    def bb_index():
        nonlocal index
        if index is None:
            index = budget.get(BB_INDEX)
        return index
    def bb():
        published, url = find_bb_report(bb_index())
        rows = parse_bb_market(budget.get(url), url, published, today)
        return merge_records(folder, "market", rows, ["date"], ["dsex", "turnover_bdt_bn"])
    def economic():
        published, url = find_economic_report(bb_index())
        rows = parse_economy(budget.get(url), url, published, today)
        return merge_records(folder, "economy", rows, ["date", "indicator"], ["value"])
    def square():
        url = find_square_report(budget.get(SQUARE_ARCHIVE))
        previous = read_records(folder, "financials")
        if any(r["source_url"] == url and r["symbol"] == "SQURPHARMA" for r in previous):
            return {"unchanged_archive": True}
        rows = parse_square(budget.get(url), today, url)
        fields = ["revenue", "gross_profit", "net_income", "assets", "equity", "current_assets",
                  "current_liabilities", "shares", "eps", "nav_per_share", "ocf_per_share",
                  "cash_dividend_per_share"]
        same_source = {r["fiscal_end"]: r for r in previous if r["source_url"] == url and r["symbol"] == "SQURPHARMA"}
        def same_value(a, b):
            if a in (None, "") and b in (None, ""):
                return True
            try:
                return abs(float(a)-float(b)) < 0.00001
            except (ValueError, TypeError):
                return str(a or "") == str(b or "")
        rows = [r for r in rows if r["fiscal_end"] not in same_source or
                any(not same_value(r.get(k), same_source[r["fiscal_end"]].get(k)) for k in fields)]
        if not rows:
            return {"unchanged_report": True}
        return merge_records(folder, "financials", rows, ["symbol", "fiscal_end", "basis", "available_on"], fields)
    if mode == "daily":
        perform("BSEC public releases", bsec)
        perform("Full DSE market snapshot", lambda: refresh_market_data(folder, today))
        perform("Bangladesh Bank monthly market report", bb)
        perform("Bangladesh Bank economic indicators", economic)
        perform("Square annual report", square)
        perform("Research review", lambda: snapshot_review(folder, today))
    elif mode == "market":
        perform("Full DSE market snapshot", lambda: refresh_market_data(folder, today))
        perform("Research review", lambda: snapshot_review(folder, today))
    else:
        perform("Bangladesh Bank monthly market report", bb)
        perform("Bangladesh Bank economic indicators", economic)
        perform("Square annual report", square)
        perform("Research review", lambda: snapshot_review(folder, today))
    event = {"time": timestamp(), "mode": mode, "results": results}
    with (folder / "runs.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(json.dumps(event, ensure_ascii=False))
    return event

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["daily", "weekly", "monthly", "market"])
    args = parser.parse_args()
    result = run_job(args.mode)
    if any(r["status"] == "failed" or
           (isinstance(r.get("details"), dict) and r["details"].get("changed_needing_review", 0))
           for r in result["results"]):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
