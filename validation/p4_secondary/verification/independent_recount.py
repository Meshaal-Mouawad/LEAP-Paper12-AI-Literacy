#!/usr/bin/env python3
"""Independent stdlib recount from the frozen plan and raw CSV only.

Written and first executed before inspecting run_analysis.py or its numerical
outputs. It neither imports nor reads that implementation or derived outputs.
"""
import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
RAW = BASE / "source" / "haiid_dataset.csv"
PLAN = BASE / "ANALYSIS_PLAN.md"
TASKS = ("art", "cities", "census", "sarcasm")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def state(value):
    return "correct" if value > 0 else "incorrect" if value < 0 else "neutral"


def as_records(counter, labels):
    return [dict(zip(labels, key), count=value)
            for key, value in sorted(counter.items())]


def main():
    started = datetime.now(timezone.utc).isoformat()
    original = list(csv.DictReader(RAW.open(newline="")))
    selected = [(number, row) for number, row in enumerate(original, 2)
                if row["advice_source"] == "ai" and row["task_name"] in TASKS]
    assert sha(RAW) == "be9223b6bf34f996cdace9b1c0d43876df0e480bcb9322e6a7f774de0f2f0eed"
    participant_rows = defaultdict(list)
    keys = Counter()
    states = {k: Counter() for k in ("initial", "advice", "final")}
    transitions = Counter()
    task_transitions = Counter()
    choice_changes = Counter()
    groups = {k: Counter() for k in ("task", "stated_accuracy", "region")}
    bad_values = []
    metrics = {name: {"totals": Counter(), "participants": defaultdict(Counter)}
               for name in ("adoption", "retention")}
    row_records = []
    for locator, row in selected:
        task = row["task_name"]
        pid = row["participant_id"]
        vals = [float(row[k]) for k in ("response_1", "advice", "response_2")]
        if any(not math.isfinite(v) or not -1 <= v <= 1 for v in vals):
            bad_values.append(locator)
        a, b, c = [state(v) for v in vals]
        participant_rows[pid].append(row)
        keys[(task, pid, row["task_instance_id"])] += 1
        for column, val in zip(("initial", "advice", "final"), (a, b, c)):
            states[column][val] += 1
        transitions[(a, b, c)] += 1
        task_transitions[(task, a, b, c)] += 1
        groups["task"][task] += 1
        groups["stated_accuracy"][row["perceived_accuracy"]] += 1
        groups["region"][row["geographic_region"]] += 1
        if a != "neutral" and c != "neutral" and a != c:
            change = "opposite_nonzero_sign"
        elif a != "neutral" and c == "neutral":
            change = "to_neutral"
        elif a == "neutral" and c != "neutral":
            change = "from_neutral"
        elif a == "neutral" and c == "neutral":
            change = "neutral_unchanged"
        elif vals[0] == vals[2]:
            change = "nonzero_unchanged"
        else:
            change = "confidence_only"
        choice_changes[change] += 1
        opportunity = ("adoption" if a == "incorrect" and b == "correct"
                       else "retention" if a == "correct" and b == "incorrect"
                       else "none")
        if opportunity != "none":
            metrics[opportunity]["totals"][c] += 1
            metrics[opportunity]["participants"][(task, pid)][c] += 1
        row_records.append({"source_row": locator, "task_name": task,
                            "participant_id": pid,
                            "task_instance_id": row["task_instance_id"],
                            "initial": a, "advice": b, "final": c,
                            "choice_change": change,
                            "opportunity": opportunity})

    participant_group_counts = {name: Counter() for name in groups}
    participant_task_conflicts = []
    participant_metadata_conflicts = []
    for pid, rows in participant_rows.items():
        for col, group in (("task_name", "task"),
                           ("perceived_accuracy", "stated_accuracy"),
                           ("geographic_region", "region")):
            values = {row[col] for row in rows}
            if len(values) != 1:
                participant_metadata_conflicts.append({"participant_id": pid,
                                                       "column": col,
                                                       "values": sorted(values)})
            for value in values:
                participant_group_counts[group][value] += 1
        if len({r["task_name"] for r in rows}) != 1:
            participant_task_conflicts.append(pid)

    metric_output = {}
    independent_participants = []
    for name, raw in metrics.items():
        by_task = {}
        rates = []
        for task in TASKS:
            people = [(pid, vals) for (t, pid), vals in raw["participants"].items() if t == task]
            task_totals = Counter()
            task_rates = []
            for pid, counts in sorted(people):
                n = sum(counts.values())
                rate = counts["correct"] / n
                rates.append(rate)
                task_rates.append(rate)
                task_totals.update(counts)
                independent_participants.append({"metric": name, "task_name": task,
                    "participant_id": pid, "opportunities": n,
                    "correct": counts["correct"], "incorrect": counts["incorrect"],
                    "neutral": counts["neutral"], "rate": rate})
            task_n = sum(task_totals.values())
            by_task[task] = {"opportunities": task_n,
                            "successes": task_totals["correct"],
                            "incorrect_final": task_totals["incorrect"],
                            "neutral_final": task_totals["neutral"],
                            "eligible_participants": len(task_rates),
                            "trial_rate": task_totals["correct"] / task_n,
                            "participant_mean": math.fsum(task_rates) / len(task_rates)}
        totals = raw["totals"]
        n = sum(totals.values())
        metric_output[name] = {"opportunities": n,
                              "successes": totals["correct"],
                              "incorrect_final": totals["incorrect"],
                              "neutral_final": totals["neutral"],
                              "eligible_participants": len(rates),
                              "trial_rate": totals["correct"] / n,
                              "participant_mean": math.fsum(rates) / len(rates),
                              "by_task": by_task}

    row_histogram = Counter(len(rows) for rows in participant_rows.values())
    output = {
        "review_type": "independent computation by another AI context, not human validation",
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "script_sha256": sha(Path(__file__)),
        "source_sha256": sha(RAW), "plan_sha256": sha(PLAN),
        "script_did_not_read_implementation_or_outputs": True,
        "python": sys.version,
        "all_source_rows": len(original),
        "selected_rows": len(selected),
        "selected_participants": len(participant_rows),
        "duplicate_task_participant_item_keys": sum(n - 1 for n in keys.values() if n > 1),
        "invalid_or_out_of_bounds_core_values": bad_values,
        "participant_task_conflicts": participant_task_conflicts,
        "participant_metadata_conflicts": participant_metadata_conflicts,
        "row_counts_by_participant": dict(sorted(row_histogram.items())),
        "participants_with_fewer_than_32_rows": sum(n for length, n in row_histogram.items() if length < 32),
        "expected_32_rows_less_observed": 32 * len(participant_rows) - len(selected),
        "states": states,
        "choice_changes": choice_changes,
        "row_group_counts": groups,
        "participant_group_counts": participant_group_counts,
        "transitions": as_records(transitions, ("initial", "advice", "final")),
        "transitions_by_task": as_records(task_transitions, ("task", "initial", "advice", "final")),
        "metrics": metric_output,
    }
    (HERE / "independent_recount.json").write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    for filename, records in (("independent_row_coding.csv", row_records),
                              ("independent_participant_rates.csv", independent_participants)):
        with (HERE / filename).open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    print(json.dumps({"selected_rows": output["selected_rows"],
                      "selected_participants": output["selected_participants"],
                      "states": output["states"],
                      "metrics": metric_output,
                      "health": {k: output[k] for k in (
                          "duplicate_task_participant_item_keys",
                          "invalid_or_out_of_bounds_core_values",
                          "participant_task_conflicts",
                          "participants_with_fewer_than_32_rows")}}, indent=2))


if __name__ == "__main__":
    main()
