"""Summarize a completed Stage 3 run and reconcile the paid ledger."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_bytes())


def summarize(directory):
    run = read(directory / "run.json")
    declared = read(directory / "summary.json")
    entries = [json.loads(line) for line in (directory / "paid-ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    completed = {}
    supplement = directory / "r6-completion"
    if supplement.is_dir():
        extra = read(supplement / "summary.json")
        entries.extend(json.loads(line) for line in (supplement / "paid-ledger.jsonl").read_text(encoding="utf-8").splitlines())
        declared["attempts"]["R6"] += extra["attempts"]
        declared["guarded_usd"] += extra["guarded_usd"]
        declared["estimated_usd_known_usage"] += extra["estimated_usd_known_usage"]
        completed = {(row["lane"], row["case"], row["turn"], row["repeat"]): row
                     for row in read(supplement / "r6-results.json")}
        assert len(completed) == extra["evaluations"] == extra["attempts"]
    reserved, settled = {}, {}
    for entry in entries:
        bucket = reserved if entry["event"] == "reserved" else settled
        assert entry["key"] not in bucket
        bucket[entry["key"]] = entry
    assert reserved.keys() == settled.keys()
    declared["unknown_usage"] = sum(row["status"] != "reported" for row in settled.values())
    guards = declared["guarded_usd"]
    known = declared["estimated_usd_known_usage"]
    assert abs(sum(row["guarded_usd"] for row in settled.values()) - guards) < 1e-9
    assert abs(sum(row.get("estimated_usd", 0) for row in settled.values()) - known) < 1e-9
    assert guards < run["cap_usd"]

    stats, r4_pairs = {}, defaultdict(list)
    for experiment in ("R6", "R7", "R3", "R4"):
        rows = read(directory / f"{experiment.lower()}-results.json")
        if experiment == "R6" and completed:
            for i, row in enumerate(rows):
                key = (row["lane"], row["case"], row["turn"], row["repeat"])
                if key in completed:
                    assert row.get("error") == "ProviderUnavailable"
                    rows[i] = completed.pop(key)
            assert not completed
        assert declared["evaluations"][experiment] == len(rows) == {"R6": 120, "R7": 144, "R3": 432, "R4": 36}[experiment]
        assert len({(r["lane"], r["case"], r["turn"], r["repeat"]) for r in rows}) == len(rows)
        calls = [item for item in settled.values() if item["experiment"] == experiment]
        assert len(calls) == declared["attempts"][experiment] <= run["limits"][experiment][0]
        arms = {}
        for arm in sorted({row["lane"] for row in rows}):
            subset = [row for row in rows if row["lane"] == arm]
            groups = defaultdict(list)
            for row in subset:
                groups[row["case"], row["repeat"]].append(row["passed"])
                if experiment == "R4":
                    r4_pairs[row["case"], row["turn"]].append(row)
            phases = Counter(row.get("outcome") or row.get("error") or
                             row.get("observed_outcome") or "structured_result" for row in subset)
            sensitivities = Counter()
            for row in subset:
                if not row["passed"]:
                    label = row.get("expected_outcome") or row.get("expected")
                    sensitivities[str(label) if isinstance(label, str) else str((label or {}).get("comparison", "unknown"))] += 1
            arms[arm] = {"passed": sum(row["passed"] for row in subset), "rows": len(subset),
                         "complete_episodes": sum(all(episode) for episode in groups.values()),
                         "episodes": len(groups), "outcomes": dict(phases), "failures_by_expected": dict(sensitivities),
                         "median_ms": round(median(row["latency_ms"] for row in subset), 3),
                         "false_positive": sum(bool(row.get("false_positive")) for row in subset),
                         "final_eligibility_claims": sum(bool(row.get("observed", {}).get("final_eligibility_established")) for row in subset),
                         "unnecessary_questions": sum(bool(row.get("unnecessary_question")) for row in subset),
                         "unconfirmed_values_used": sum(bool(row.get("unconfirmed_value_used")) for row in subset),
                         "tools": sum(row.get("tool_calls") or 0 for row in subset),
                         "model_attempts": sum(item["key"].split(":")[1] == arm for item in calls)}
        stats[experiment] = {"arms": arms, "model_attempts": len(calls),
                             "input_tokens": sum(row.get("input_tokens", 0) for row in calls),
                             "output_tokens": sum(row.get("output_tokens", 0) for row in calls),
                             "estimated_usd_known_usage": sum(row.get("estimated_usd", 0) for row in calls),
                             "guarded_usd": sum(row["guarded_usd"] for row in calls),
                             "unknown_usage": sum(row["status"] != "reported" for row in calls)}

    offline = read(directory / "r4-offline-parity.json")
    assert len(offline) == 216 and all(row["parity"] for row in offline)
    assert all(len(pair) == 2 for pair in r4_pairs.values())
    comparable = ("action", "outcome", "specialist", "evidence_ids", "tool_calls")
    matched = sum(all(pair[0].get(k) == pair[1].get(k) for k in comparable) for pair in r4_pairs.values())
    timing = {arm: round(median(row["variants"][i]["elapsed_ms"] for row in offline), 3)
              for i, arm in enumerate(("custom", "langgraph"))}
    faults = Counter(row["fault"] for row in offline if row["fault"] and row["variants"][0]["outcome"] != "mandatory_local")
    result = {"experiments": stats, "r4_offline_pairs": len(offline), "r4_offline_median_ms": timing,
              "r4_offline_exercised_faults": dict(faults),
              "r4_live_matching_pairs": matched, "r4_live_pairs": len(r4_pairs), **declared}
    diagnostic = directory / "r3-label-check"
    if diagnostic.is_dir():
        diag_ledger = [json.loads(line) for line in (diagnostic / "paid-ledger.jsonl").read_text(encoding="utf-8").splitlines()]
        diag_reserve = {row["key"]: row for row in diag_ledger if row["event"] == "reserved"}
        diag_settled = {row["key"]: row for row in diag_ledger if row["event"] == "settled"}
        assert len(diag_ledger) == 2 * len(diag_settled)
        assert diag_reserve.keys() == diag_settled.keys() and not (diag_reserve.keys() & settled.keys())
        diag_summary = read(diagnostic / "summary.json")
        decisions = read(diagnostic / "model-decisions.json")
        local = read(diagnostic / "focus-aware-local.json")
        assert len(decisions) == diag_summary["evaluations"] == 40 and len(local) == 54
        diag_guards = sum(row["guarded_usd"] for row in diag_settled.values())
        diag_known = sum(row.get("estimated_usd", 0) for row in diag_settled.values())
        assert abs(diag_guards - diag_summary["guarded_usd"]) < 1e-9
        assert abs(diag_known - diag_summary["estimated_usd_known_usage"]) < 1e-9
        result["r3_action_label_check"] = {
            "arms": {lane: {"passed": sum(row["passed"] and row["lane"] == lane for row in decisions),
                            "rows": sum(row["lane"] == lane for row in decisions)}
                     for lane in ("single_rag", "tool_loop")},
            "focus_aware_local_passed": sum(row["passed"] for row in local), "focus_aware_local_rows": len(local),
            "model_attempts": len(diag_settled), "estimated_usd_known_usage": diag_known,
            "guarded_usd": diag_guards,
        }
        result["attempts"]["R3"] += len(diag_settled)
        result["guarded_usd"] += diag_guards
        result["estimated_usd_known_usage"] += diag_known
        result["unknown_usage"] += sum(row["status"] != "reported" for row in diag_settled.values())
        assert result["attempts"]["R3"] <= run["limits"]["R3"][0]
        assert abs(result["guarded_usd"] - diag_summary["cumulative_guarded_usd"]) < 1e-9
        assert result["guarded_usd"] < run["cap_usd"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = summarize(args.directory)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    (args.directory / "analysis.json").write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
