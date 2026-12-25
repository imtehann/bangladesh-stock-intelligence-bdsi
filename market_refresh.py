"""Fetch and store the full DSE market snapshot using only CSV records."""
import csv
import json
from pathlib import Path
from .dse_feed import (COMPANY_FIELDS, PRICE_FIELDS, QUOTE_FIELDS,
                      fetch_dse_directory, parse_dse_directory)
from .market_feed import (COMPANY_METRICS_FIELDS, MARKET_DAILY_FIELDS,
                          MARKET_FUNDAMENTALS_FIELDS, MARKET_HEALTH_FIELDS,
                          fetch_market_api, fetch_market_export, parse_company_metrics,
                          parse_market_daily, parse_market_daily_history,
                          parse_market_fundamentals, parse_market_health)

SCHEMAS = {"companies": COMPANY_FIELDS, "quotes": QUOTE_FIELDS, "prices": PRICE_FIELDS,
           "company_metrics": COMPANY_METRICS_FIELDS, "market_health": MARKET_HEALTH_FIELDS,
           "market_daily": MARKET_DAILY_FIELDS,
           "market_fundamentals": MARKET_FUNDAMENTALS_FIELDS}
MARKET_DAILY_COMPARE_FIELDS = ["dsex", "dsex_change", "dsex_change_percent", "dses",
                               "dses_change", "dses_change_percent", "ds30", "ds30_change",
                               "ds30_change_percent", "cdset", "cdset_change",
                               "cdset_change_percent", "advanced", "declined", "unchanged",
                               "total_volume", "total_value_mn", "total_trades"]
COMPANY_METRICS_COMPARE_FIELDS = ["price", "eps", "eps_growth_percent", "nav_per_share", "pe",
                                  "price_to_book", "roe_percent", "dividend_percent",
                                  "dividend_yield_percent", "profit_mn", "health_score", "health_band"]
FUNDAMENTAL_HISTORY_COMPARE_FIELDS = ["eps", "nav_per_share", "profit_mn", "revenue_mn",
                                      "pe_at_year_end", "dividend_percent",
                                      "dividend_yield_percent"]
MARKET_HISTORY_COMPARE_FIELDS = ["advanced", "declined", "unchanged", "total_volume",
                                 "total_value_mn", "total_trades"]
FINANCIAL_HISTORY_BATCH_SIZE = 60


def _read(folder, name):
    path = Path(folder) / (name + ".csv")
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader) if reader.fieldnames else []


def _write(folder, name, rows):
    path = Path(folder) / (name + ".csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=SCHEMAS[name], extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def _merge(folder, name, incoming, keys, compare, replace_changes=False):
    """Merge source rows, optionally replacing a same-key current snapshot from that source."""
    existing = _read(folder, name)
    known = {tuple(str(row.get(key, "")) for key in keys): row for row in existing}
    added = changed = updated = 0
    for row in incoming:
        key = tuple(str(row.get(field, "")) for field in keys)
        old = known.get(key)
        if old is not None:
            for field in compare:
                try:
                    different = abs(float(old.get(field) or 0) - float(row.get(field) or 0)) >= 0.00001
                except (TypeError, ValueError):
                    different = str(old.get(field) or "") != str(row.get(field) or "")
                if different:
                    if replace_changes:
                        old.update(row)
                        updated += 1
                    else:
                        changed += 1
                    break
            continue
        existing.append(row)
        known[key] = row
        added += 1
    if added or updated:
        _write(folder, name, existing)
    return {"added": added, "updated_from_current_source": updated,
            "changed_needing_review": changed}


def _same_value(first, second):
    if first in (None, "") and second in (None, ""):
        return True
    try:
        return abs(float(first) - float(second)) < 0.00001
    except (TypeError, ValueError):
        return str(first or "") == str(second or "")


def _refresh_financial_history(folder, today, details, failures):
    """Fetch a rotating, bounded batch of sourced annual/interim records."""
    metrics = _read(folder, "company_metrics")
    metrics_date = max((row.get("available_on", "") for row in metrics), default="")
    metric_symbols = {row.get("symbol", "") for row in metrics
                      if row.get("symbol") and (not metrics_date or row.get("available_on") == metrics_date)}
    sectors = {row.get("symbol", ""): (row.get("sector", "") or "").strip().casefold()
               for row in _read(folder, "companies") if row.get("symbol")}
    # Mutual-fund units do not have the corporate EPS/NAV and quarterly earnings
    # history represented by this endpoint. They remain in the full DSE directory.
    current_symbols = sorted(symbol for symbol in metric_symbols
                             if sectors.get(symbol, "") != "mutual funds")
    history = _read(folder, "market_fundamentals")
    covered = {row.get("symbol", "") for row in history if row.get("symbol")}

    state_path = Path(folder) / "financial_history_state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
        if not isinstance(state, dict):
            state = {}
    except (OSError, json.JSONDecodeError):
        state = {}
    symbols = list(dict.fromkeys(str(value) for value in state.get("symbols", []) if value))
    if not symbols:
        symbols = [symbol for symbol in current_symbols if symbol not in covered]
        symbols.extend(symbol for symbol in current_symbols if symbol in covered)
    else:
        known_symbols = set(symbols)
        symbols.extend(symbol for symbol in current_symbols if symbol not in known_symbols)

    details["financial_history_eligible_symbols"] = len(current_symbols)
    details["financial_history_archive_symbols_before"] = len(covered)
    if state.get("last_run_date") == today:
        details["financial_history_skipped_already_run_today"] = True
        return

    if not symbols:
        details["financial_history_symbols_attempted"] = 0
        details["financial_history_rows_added"] = 0
        return
    try:
        start = max(0, int(state.get("next_index", 0))) % len(symbols)
    except (TypeError, ValueError):
        start = 0
    batch = symbols[start:start + FINANCIAL_HISTORY_BATCH_SIZE]
    added = unchanged = symbols_with_data = 0
    symbol_failures = []
    known = {}
    for row in history:
        key = (row.get("symbol", ""), row.get("period_type", ""), row.get("period", ""))
        if key[0] and key[1] and key[2]:
            known[key] = row
    for symbol in batch:
        try:
            details["provider_requests"] += 1
            payload, url = fetch_market_api("financials", symbol)
            incoming = parse_market_fundamentals(payload, url, today)
            if incoming:
                symbols_with_data += 1
            for row in incoming:
                key = (row["symbol"], row["period_type"], row["period"])
                old = known.get(key)
                if old and all(_same_value(old.get(field), row.get(field))
                               for field in FUNDAMENTAL_HISTORY_COMPARE_FIELDS):
                    unchanged += 1
                    continue
                history.append(row)
                known[key] = row
                added += 1
        except Exception as exc:
            symbol_failures.append({"symbol": symbol,
                                    "error": f"{type(exc).__name__}: {str(exc)[:300]}"})

    if added:
        _write(folder, "market_fundamentals", history)
    next_index = start + len(batch)
    cycle_completed = next_index >= len(symbols)
    if cycle_completed:
        next_index = 0
    state = {"symbols": symbols, "next_index": next_index, "last_run_date": today,
             "last_batch": batch, "last_failures": symbol_failures,
             "cycle_completed_on": today if cycle_completed else state.get("cycle_completed_on", "")}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = state_path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(state_path)
    details["financial_history_symbols_attempted"] = len(batch)
    details["financial_history_symbols_with_data"] = symbols_with_data
    details["financial_history_rows_added"] = added
    details["financial_history_rows_unchanged"] = unchanged
    details["financial_history_cycle_completed"] = cycle_completed
    details["financial_history_next_index"] = next_index
    details["financial_history_failures"] = symbol_failures
    if batch and len(symbol_failures) == len(batch):
        failures.append({"source": "DSE per-company financial history",
                         "error": "Every company request in this batch failed; existing history was retained."})


def refresh_market_data(folder, today):
    """Refresh DSE EOD quotes and available all-market indicator exports."""
    details = {"securities": 0, "quotes_added": 0, "quotes_updated": 0,
               "price_rows_added": 0, "price_rows_updated": 0,
               "company_metric_rows_added": 0, "company_metric_rows_updated": 0,
               "health_rows_added": 0, "health_rows_updated": 0,
               "market_days_added": 0, "market_days_updated": 0,
               "market_history_days_added": 0, "market_history_days_updated": 0,
               "changed_needing_review": 0,
               "provider_requests": 0,
               "financial_history_rows_added": 0}
    failures = []
    try:
        html, directory_url = fetch_dse_directory()
        snapshot = parse_dse_directory(html, directory_url, today)
        companies = snapshot["companies"]
        _write(folder, "companies", companies)
        details["securities"] = len(companies)
        details["quote_date"] = snapshot["market_date"]
        details["directory_source"] = directory_url
        for table, incoming, keys, compare, added_key, updated_key in (
            ("quotes", snapshot["quotes"], ["symbol", "date"],
             ["last_price", "change_percent", "volume", "market_cap_mn", "pe", "dividend_yield_percent"],
             "quotes_added", "quotes_updated"),
            ("prices", snapshot["prices"], ["symbol", "date"], ["close", "volume"],
             "price_rows_added", "price_rows_updated"),
        ):
            result = _merge(folder, table, incoming, keys, compare, replace_changes=True)
            details[added_key] = result["added"]
            details[updated_key] = result["updated_from_current_source"]
            details["changed_needing_review"] += result["changed_needing_review"]
    except Exception as exc:
        failures.append({"source": "DSE securities directory",
                         "error": f"{type(exc).__name__}: {str(exc)[:1000]}"})

    try:
        payload, url = fetch_market_api("market")
        row = parse_market_daily(payload, url, today)
        result = _merge(folder, "market_daily", [row], ["date"], MARKET_DAILY_COMPARE_FIELDS,
                        replace_changes=True)
        details["market_days_added"] = result["added"]
        details["market_days_updated"] = result["updated_from_current_source"]
        details["changed_needing_review"] += result["changed_needing_review"]
        details["provider_requests"] += 1
    except Exception as exc:
        failures.append({"source": "DSE market summary",
                         "error": f"{type(exc).__name__}: {str(exc)[:1000]}"})

    try:
        content, url = fetch_market_export("market")
        incoming = parse_market_daily_history(content, url, today)
        result = _merge(folder, "market_daily", incoming, ["date"], MARKET_HISTORY_COMPARE_FIELDS,
                        replace_changes=True)
        details["market_history_days_added"] = result["added"]
        details["market_history_days_updated"] = result["updated_from_current_source"]
        details["changed_needing_review"] += result["changed_needing_review"]
        details["provider_requests"] += 1
    except Exception as exc:
        failures.append({"source": "DSE historical market export",
                         "error": f"{type(exc).__name__}: {str(exc)[:1000]}"})

    try:
        content, url = fetch_market_export("fundamentals")
        incoming = parse_company_metrics(content, url, today)
        result = _merge(folder, "company_metrics", incoming,
                        ["symbol", "reported_year", "available_on"], COMPANY_METRICS_COMPARE_FIELDS,
                        replace_changes=True)
        details["company_metric_rows_added"] = result["added"]
        details["company_metric_rows_updated"] = result["updated_from_current_source"]
        details["changed_needing_review"] += result["changed_needing_review"]
        details["provider_requests"] += 1
    except Exception as exc:
        failures.append({"source": "Market-wide fundamentals export",
                         "error": f"{type(exc).__name__}: {str(exc)[:1000]}"})

    try:
        content, url = fetch_market_export("health")
        incoming = parse_market_health(content, url, today)
        result = _merge(folder, "market_health", incoming, ["symbol", "available_on"],
                        ["health_score", "band", "signals_firing", "dse_criteria_firing"],
                        replace_changes=True)
        details["health_rows_added"] = result["added"]
        details["health_rows_updated"] = result["updated_from_current_source"]
        details["changed_needing_review"] += result["changed_needing_review"]
        details["provider_requests"] += 1
    except Exception as exc:
        failures.append({"source": "Market-wide health export",
                         "error": f"{type(exc).__name__}: {str(exc)[:1000]}"})

    try:
        _refresh_financial_history(folder, today, details, failures)
    except Exception as exc:
        failures.append({"source": "DSE per-company financial history",
                         "error": f"{type(exc).__name__}: {str(exc)[:1000]}"})

    if failures:
        raise RuntimeError(json.dumps({**details, "failures": failures}, ensure_ascii=False))
    return details
