#!/usr/bin/env python3
"""Execute the frozen P4 HAIID plan; preserve data receipts before narrative.

The default invocation orchestrates a separate compute process, records its
actual exit status and output hashes, then writes the compact narrative.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import itertools
import json
import math
import platform
import shlex
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source" / "haiid_dataset.csv"
PLAN = ROOT / "ANALYSIS_PLAN.md"
FREEZE = ROOT / "PLAN_FREEZE_RECEIPT.json"
SOURCE_HASH = "be9223b6bf34f996cdace9b1c0d43876df0e480bcb9322e6a7f774de0f2f0eed"
PLAN_HASH = "8266fe279301dae572b2d5bce7cf98e0126b8fb1d6703ea97876c3828fb5adf2"
TASKS = ("art", "census", "cities", "sarcasm")
STATES = ("correct", "incorrect", "neutral")
ADVICE_STATES = ("correct", "incorrect")
METRICS = ("correct_adoption", "correct_retention")
SEED = 20261126
REPLICATES = 5000
DATA_OUTPUTS = (
    "row_coding.csv", "transition_counts.csv", "participant_conditional_rates.csv",
    "cohort_inventory.json", "results.json", "bootstrap_replicates.csv",
    "sample_audit.csv", "preflight_checks.json",
)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(name, value):
    (ROOT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def write_csv(name, rows, fields):
    with (ROOT / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def state(value):
    return "correct" if value > 0 else "incorrect" if value < 0 else "neutral"


def checked_inputs():
    freeze = json.loads(FREEZE.read_text())
    checks = {
        "source_sha256": sha(SOURCE),
        "plan_sha256": sha(PLAN),
        "freeze_receipt_sha256": sha(FREEZE),
        "analysis_script_sha256": sha(__file__),
    }
    if checks["source_sha256"] != SOURCE_HASH:
        raise ValueError("Fixed source SHA-256 mismatch; no analysis permitted.")
    if checks["plan_sha256"] != PLAN_HASH or freeze["plan_sha256"] != PLAN_HASH:
        raise ValueError("Frozen plan SHA-256 mismatch; no analysis permitted.")
    if freeze["source_sha256"] != SOURCE_HASH:
        raise ValueError("Source hash differs from freeze receipt.")
    return checks


def cohort_groups(rows, fields):
    groups = collections.defaultdict(lambda: {"rows": 0, "participant_ids": set()})
    for row in rows:
        entry = groups[tuple(row[field] for field in fields)]
        entry["rows"] += 1
        entry["participant_ids"].add(row["participant_id"])
    return [dict(zip(fields, key), rows=value["rows"], participants=len(value["participant_ids"]))
            for key, value in sorted(groups.items())]


def compute():
    hashes = checked_inputs()
    source_rows = []
    with SOURCE.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        fieldnames = reader.fieldnames
        previous_line = reader.line_num
        for record_number, row in enumerate(reader, 1):
            row["source_data_record_1based"] = record_number
            row["source_csv_line_start"] = previous_line + 1
            row["source_csv_line_end"] = reader.line_num
            previous_line = reader.line_num
            source_rows.append(row)
    selected = [r for r in source_rows if r["advice_source"] == "ai" and r["task_name"] in TASKS]
    defects = []
    keys = set()
    participant_tasks = collections.defaultdict(set)
    for row in selected:
        key = (row["participant_id"], row["task_name"], row["task_instance_id"])
        if key in keys:
            defects.append({"line": row["source_csv_line_start"], "defect": "duplicate participant/task/item key"})
        keys.add(key)
        participant_tasks[row["participant_id"]].add(row["task_name"])
        for name in ("participant_id", "task_name", "task_instance_id", "correct_label", "incorrect_label"):
            if not row.get(name):
                defects.append({"line": row["source_csv_line_start"], "defect": "missing " + name})
        for name in ("response_1", "advice", "response_2"):
            try:
                value = float(row[name])
                if not math.isfinite(value) or not -1 <= value <= 1:
                    raise ValueError("nonfinite or out of bounds")
                if name == "advice" and value == 0:
                    raise ValueError("unexpected neutral advice")
            except (ValueError, TypeError, KeyError) as error:
                defects.append({"line": row["source_csv_line_start"], "defect": name + ": " + str(error)})
    if any(len(v) > 1 for v in participant_tasks.values()):
        defects.append({"defect": "participant ID crosses tasks"})
    preflight = {
        "checked_at_utc": utc(), "hashes": hashes,
        "source_records": len(source_rows), "source_columns": fieldnames,
        "selected_records": len(selected), "selected_participants": len(participant_tasks),
        "duplicate_key_count": len(selected) - len(keys),
        "unexpected_defects": defects, "passed": not defects,
        "eligibility_changed": False, "rows_imputed": 0,
    }
    write_json("preflight_checks.json", preflight)
    if defects:
        write_json("AMENDMENT_REQUIRED.json", {"time_utc": utc(), "defects": defects,
                                             "outcomes_computed": False, "plan_altered": False})
        raise ValueError("Unexpected source defects; stopped before outcome coding.")

    transitions = collections.Counter()
    participant_rows = collections.defaultdict(list)
    for row in selected:
        first, advice, final = (float(row[name]) for name in ("response_1", "advice", "response_2"))
        initial_state, advice_state, final_state = map(state, (first, advice, final))
        row["initial_state"], row["advice_state"], row["final_state"] = initial_state, advice_state, final_state
        opportunity = ""
        if initial_state == "incorrect" and advice_state == "correct":
            opportunity = "correct_adoption"
        elif initial_state == "correct" and advice_state == "incorrect":
            opportunity = "correct_retention"
        row["opportunity_type"] = opportunity
        row["conditional_success"] = int(final_state == "correct") if opportunity else ""
        if initial_state != "neutral" and final_state != "neutral" and initial_state != final_state:
            choice = "binary_choice_change"
        elif initial_state != "neutral" and final_state == "neutral":
            choice = "moved_to_neutral"
        elif initial_state == "neutral" and final_state != "neutral":
            choice = "moved_from_neutral"
        elif first != final:
            choice = "confidence_only_movement"
        else:
            choice = "unchanged_response"
        row["choice_change_category"] = choice
        transitions[(row["task_name"], initial_state, advice_state, final_state)] += 1
        participant_rows[(row["task_name"], row["participant_id"])].append(row)

    coded_fields = [
        "source_data_record_1based", "source_csv_line_start", "source_csv_line_end",
        "participant_id", "task_name", "task_instance_id", "path_to_task",
        "order_appearing_in_survey", "correct_label", "incorrect_label", "advice_source",
        "response_1", "advice", "response_2", "perceived_accuracy", "geographic_region",
        "initial_state", "advice_state", "final_state", "opportunity_type",
        "conditional_success", "choice_change_category",
    ]
    write_csv("row_coding.csv", selected, coded_fields)
    transition_rows = []
    for task in ("ALL",) + TASKS:
        for initial, advice, final in itertools.product(STATES, ADVICE_STATES, STATES):
            count = (sum(transitions[(t, initial, advice, final)] for t in TASKS)
                     if task == "ALL" else transitions[(task, initial, advice, final)])
            transition_rows.append({"task_name": task, "initial_state": initial,
                                    "advice_state": advice, "final_state": final, "n": count})
    write_csv("transition_counts.csv", transition_rows,
              ["task_name", "initial_state", "advice_state", "final_state", "n"])

    participants = []
    for (task, ident), rows in sorted(participant_rows.items()):
        for metric in METRICS:
            opportunities = [r for r in rows if r["opportunity_type"] == metric]
            final_counts = collections.Counter(r["final_state"] for r in opportunities)
            denom = len(opportunities)
            participants.append({
                "participant_id": ident, "task_name": task, "metric": metric,
                "observed_trials": len(rows), "opportunities": denom,
                "successes": final_counts["correct"], "final_incorrect": final_counts["incorrect"],
                "final_neutral": final_counts["neutral"],
                "success_fraction": final_counts["correct"] / denom if denom else "",
            })
    write_csv("participant_conditional_rates.csv", participants,
              ["participant_id", "task_name", "metric", "observed_trials", "opportunities",
               "successes", "final_incorrect", "final_neutral", "success_fraction"])

    trial_count_distribution = collections.Counter(len(v) for v in participant_rows.values())
    incomplete = [(key, len(rows)) for key, rows in participant_rows.items() if len(rows) < 32]
    cohort = {
        "source_rows": len(source_rows), "selected_rows": len(selected),
        "selected_participants": len(participant_rows),
        "excluded_rows": len(source_rows) - len(selected),
        "exclusions": {
            "human_attributed_rows_all_tasks": sum(r["advice_source"] == "human" for r in source_rows),
            "ai_attributed_dermatology_rows": sum(r["advice_source"] == "ai" and r["task_name"] == "dermatology" for r in source_rows),
        },
        "by_task": cohort_groups(selected, ("task_name",)),
        "by_stated_accuracy": cohort_groups(selected, ("perceived_accuracy",)),
        "by_geographic_region": cohort_groups(selected, ("geographic_region",)),
        "by_task_stated_accuracy_region": cohort_groups(selected, ("task_name", "perceived_accuracy", "geographic_region")),
        "trials_per_participant_distribution": dict(sorted(trial_count_distribution.items())),
        "incomplete_participant_grids": len(incomplete),
        "shortfall_from_complete_32_item_grids": sum(32 - n for _, n in incomplete),
        "incomplete_by_task": {task: sum(key[0] == task for key, _ in incomplete) for task in TASKS},
        "initial_state_counts": {s: sum(r["initial_state"] == s for r in selected) for s in STATES},
        "advice_state_counts": {s: sum(r["advice_state"] == s for r in selected) for s in ADVICE_STATES},
        "final_state_counts": {s: sum(r["final_state"] == s for r in selected) for s in STATES},
        "choice_change_counts": dict(sorted(collections.Counter(r["choice_change_category"] for r in selected).items())),
    }
    write_json("cohort_inventory.json", cohort)

    rng = np.random.default_rng(SEED)
    bootstrap = {}
    metrics = {}
    for metric in METRICS:
        relevant = [p for p in participants if p["metric"] == metric and p["opportunities"] > 0]
        summed_bootstrap_rates = np.zeros(REPLICATES, dtype=np.float64)
        by_task = []
        for task in TASKS:
            group = [p for p in relevant if p["task_name"] == task]
            rates = np.array([p["success_fraction"] for p in group], dtype=np.float64)
            if len(rates):
                sampled = rng.integers(0, len(rates), size=(REPLICATES, len(rates)))
                summed_bootstrap_rates += rates[sampled].sum(axis=1)
            denom = sum(p["opportunities"] for p in group)
            successes = sum(p["successes"] for p in group)
            by_task.append({
                "task_name": task, "eligible_participants": len(group),
                "trial_opportunities": denom, "trial_successes": successes,
                "trial_rate": successes / denom if denom else None,
                "participant_mean": float(rates.mean()) if len(rates) else None,
                "final_correct": successes,
                "final_incorrect": sum(p["final_incorrect"] for p in group),
                "final_neutral": sum(p["final_neutral"] for p in group),
            })
        if not relevant:
            raise ValueError("No eligible participants for a prespecified metric.")
        bootstrap[metric] = summed_bootstrap_rates / len(relevant)
        lower, upper = np.quantile(bootstrap[metric], [0.025, 0.975], method="linear")
        opportunities = sum(p["opportunities"] for p in relevant)
        successes = sum(p["successes"] for p in relevant)
        metrics[metric] = {
            "trial_successes": successes, "trial_opportunities": opportunities,
            "trial_rate": successes / opportunities,
            "eligible_participants": len(relevant),
            "participant_mean": float(np.mean([p["success_fraction"] for p in relevant])),
            "bootstrap_ci95": [float(lower), float(upper)],
            "final_state_counts": {
                "correct": successes, "incorrect": sum(p["final_incorrect"] for p in relevant),
                "neutral": sum(p["final_neutral"] for p in relevant),
            },
            "by_task": by_task,
        }
    write_csv("bootstrap_replicates.csv",
              [{"replicate": i + 1, **{m: format(float(bootstrap[m][i]), ".17g") for m in METRICS}}
               for i in range(REPLICATES)], ["replicate", *METRICS])

    audit_selection = collections.defaultdict(list)
    observed_transitions = {}
    observed_opportunity_finals = {}
    for row in selected:
        key = (row["initial_state"], row["advice_state"], row["final_state"])
        observed_transitions.setdefault(key, row)
        if row["opportunity_type"]:
            opp_key = (row["task_name"], row["opportunity_type"], row["final_state"])
            observed_opportunity_finals.setdefault(opp_key, row)
    for key, row in observed_transitions.items():
        audit_selection[row["source_data_record_1based"]].append("observed_transition:" + "/".join(key))
    for key, row in observed_opportunity_finals.items():
        audit_selection[row["source_data_record_1based"]].append("task_opportunity_final:" + "/".join(key))
    audit = []
    for row in selected:
        if row["source_data_record_1based"] in audit_selection:
            audit.append({**row, "selection_reason": "; ".join(audit_selection[row["source_data_record_1based"]]),
                          "author_review_status": "", "author_review_note": "",
                          "author_reviewer": "", "author_reviewed_at_utc": ""})
    write_csv("sample_audit.csv", audit, coded_fields + ["selection_reason", "author_review_status",
              "author_review_note", "author_reviewer", "author_reviewed_at_utc"])

    checks = {
        "all_selected_trials_in_pooled_transitions": sum(r["n"] for r in transition_rows if r["task_name"] == "ALL") == len(selected),
        "all_selected_trials_in_choice_categories": sum(cohort["choice_change_counts"].values()) == len(selected),
        "participant_rows_sum_to_cohort": sum(len(v) for v in participant_rows.values()) == len(selected),
        "conditional_final_states_sum_to_opportunities": all(sum(v["final_state_counts"].values()) == v["trial_opportunities"] for v in metrics.values()),
        "initial_neutral_excluded_from_opportunities": all(not r["opportunity_type"] for r in selected if r["initial_state"] == "neutral"),
        "all_author_review_fields_blank": all(not r[f] for r in audit for f in ("author_review_status", "author_review_note", "author_reviewer", "author_reviewed_at_utc")),
    }
    if not all(checks.values()):
        raise AssertionError("Internal accounting consistency failed: " + json.dumps(checks))
    results = {
        "analysis": "P4 exploratory secondary reference-state scoring application",
        "computed_at_utc": utc(), "plan_sha256": PLAN_HASH, "source_sha256": SOURCE_HASH,
        "data_origin": "Vodrahalli et al. (2022), HAIID; DOI 10.1145/3514094.3534150",
        "source_repository": "https://github.com/kailas-v/human-ai-interactions",
        "cohort_description": "AI-attributed advice; art, census, cities and sarcasm lay tasks",
        "cohort": cohort, "conditional_metrics": metrics,
        "bootstrap": {"replicates": REPLICATES, "seed": SEED, "rng": "numpy.random.default_rng / PCG64",
                      "numpy_version": np.__version__, "metric_order": list(METRICS), "task_order": list(TASKS),
                      "resampling_unit": "eligible participant, separately within each task",
                      "task_mix": "observed eligible participant counts fixed separately for each metric",
                      "estimator": "mean of sampled individual success fractions across all eligible participants",
                      "percentile_method": "numpy.quantile(method='linear'), 2.5th and 97.5th percentiles"},
        "audit_examples": len(audit), "checks": checks,
        "new_human_recruitment": False, "ai_generated_participants": False,
        "hypothesis_tests_run": [], "new_four_domain_validation_claimed": False,
        "prior_overlap": "Correctness, uptake, confidence and source attribution were analysed by the original authors; current results apply an assessment coding protocol to the archived release.",
    }
    write_json("results.json", results)


def write_narrative():
    receipt_path = ROOT / "EXECUTION_RECEIPT.json"
    receipt = json.loads(receipt_path.read_text())
    if receipt["analysis_exit_status"] != 0:
        raise RuntimeError("Narrative requires a successful execution receipt.")
    for name, expected in receipt["output_sha256"].items():
        if sha(ROOT / name) != expected:
            raise RuntimeError("Derived output changed before narrative: " + name)
    data = json.loads((ROOT / "results.json").read_text())
    cohort = data["cohort"]
    pct = lambda x: f"{x * 100:.2f}%"
    lines = [
        "# P4 HAIID secondary application: computed results", "",
        f"The frozen protocol coded **{cohort['selected_rows']:,} observed trials from {cohort['selected_participants']:,} participants** after AI-attributed advice in four lay classification tasks. Each trial retains its original CSV locator and reference-state transition.", "",
        "## Conditional reliance scores", "",
        "| Metric | Correct final choices / opportunities | Trial proportion | Eligible participants | Participant mean | 95% stratified participant bootstrap interval |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for metric in METRICS:
        r = data["conditional_metrics"][metric]
        lines.append(f"| {metric.replace('_', ' ').capitalize()} | {r['trial_successes']:,} / {r['trial_opportunities']:,} | {pct(r['trial_rate'])} | {r['eligible_participants']:,} | {pct(r['participant_mean'])} | {pct(r['bootstrap_ci95'][0])}–{pct(r['bootstrap_ci95'][1])} |")
    lines += ["", "Correct adoption opportunities begin with an incorrect initial choice and correct advice. Correct retention opportunities begin with a correct initial choice and incorrect advice. Success means a correct final choice. Final incorrect and neutral responses remain in each denominator. Initial-neutral trials remain in the full transition table.", "",
              "The participant mean is the primary summary. Each eligible person contributes one success fraction. The 5,000 bootstrap replicates resample eligible people within task, preserve the observed task composition and use seed 20261126. Intervals are the 2.5th and 97.5th percentiles.", "",
              "## Task context", "",
              "| Task | Participants | Trial rows | Adoption successes / opportunities | Adoption participant mean | Retention successes / opportunities | Retention participant mean |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for task in TASKS:
        c = next(v for v in cohort["by_task"] if v["task_name"] == task)
        a, r = [next(v for v in data["conditional_metrics"][m]["by_task"] if v["task_name"] == task) for m in METRICS]
        lines.append(f"| {task.capitalize()} | {c['participants']} | {c['rows']:,} | {a['trial_successes']:,}/{a['trial_opportunities']:,} | {pct(a['participant_mean'])} | {r['trial_successes']:,}/{r['trial_opportunities']:,} | {pct(r['participant_mean'])} |")
    lines += ["", "## Neutrality, change and accounting", "",
              f"Initial states were {cohort['initial_state_counts']['correct']:,} correct, {cohort['initial_state_counts']['incorrect']:,} incorrect and {cohort['initial_state_counts']['neutral']:,} neutral. Final states were {cohort['final_state_counts']['correct']:,} correct, {cohort['final_state_counts']['incorrect']:,} incorrect and {cohort['final_state_counts']['neutral']:,} neutral.", "",
              "| Response-change category | Trials |", "|---|---:|"]
    for category, count in cohort["choice_change_counts"].items():
        lines.append(f"| {category.replace('_', ' ')} | {count:,} |")
    lines += ["", "A binary choice change means opposite nonzero initial and final signs. Confidence-only movement and movements to/from neutral have their own categories. An unchanged response includes a neutral response that remains neutral.", "",
              f"There were {cohort['incomplete_participant_grids']} incomplete participant grids, with a total of {cohort['shortfall_from_complete_32_item_grids']} unobserved trials relative to 32 trials per person. Observed rows were retained and no trials were imputed. Full cohort breakdowns by task, stated accuracy and geographic region are in `cohort_inventory.json`.", "",
              "## Source provenance and contribution", "",
              "The data are HAIID, released under the MIT license by Vodrahalli, Daneshjou, Gerstenberg and Zou (2022), ‘Do Humans Trust Advice More if it Comes from AI? An Analysis of Human-AI Interactions’, DOI 10.1145/3514094.3534150. Original repository: https://github.com/kailas-v/human-ai-interactions . Original article: https://arxiv.org/html/2107.07015v2 .", "",
              "The selected lay-task advice was derived from earlier human responses and attributed to AI in this experimental condition. The original authors already examined advice uptake, accuracy and confidence. This computation demonstrates the reproducible assessment application of reference-state coding to archived human decisions. The fixed input SHA-256 and frozen plan SHA-256 are recorded in the execution receipt.", "",
              "## Verification record", "",
              f"The compute process exited successfully. All {len(data['checks'])} internal accounting checks passed. Machine-readable outputs and hashes were saved in `EXECUTION_RECEIPT.json` before this narrative. `sample_audit.csv` contains {data['audit_examples']} traceable examples covering every observed pooled transition and each observed task/opportunity/final-state combination. Author-review fields are blank pending the author's review. Independent recount is a separate verification step.", "",
              "## Limitations", "",
              "The records contain classification choices and confidence. They contain no expressed source warrants, challenge dialogue, decision-owner statements, Paper 12 training intervention or executive transfer outcomes. These conditional measures operationalize reliance behavior; the full four-domain assessment's structure, scoring reliability and instructional effectiveness require their respective evidence. The release combines cohorts and differs from the original study's initial sample table. Bootstrap intervals are conditional on the downloaded records and fixed task composition. The source does not establish why some participant grids are short. This locally specified secondary application is exploratory and was not externally preregistered.", "",
    ]
    (ROOT / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    write_json("NARRATIVE_RECEIPT.json", {
        "written_at_utc": utc(), "execution_receipt_sha256": sha(receipt_path),
        "results_json_sha256": sha(ROOT / "results.json"), "results_md_sha256": sha(ROOT / "RESULTS.md"),
        "narrative_written_after_execution_receipt": True,
        "author_review_performed": False, "independent_recount_performed": False,
    })


def orchestrate():
    started = utc()
    hashes = checked_inputs()
    runtime = {"python_executable": sys.executable, "python_version": sys.version,
               "numpy_version": np.__version__, "platform": platform.platform()}
    command = [sys.executable, str(Path(__file__).resolve()), "--compute"]
    write_json("EXECUTION_START_RECEIPT.json", {
        "started_at_utc": started, "input_hashes": hashes, "runtime": runtime,
        "compute_command": shlex.join(command), "outcome_computation_started": False,
        "frozen_plan_unchanged": True,
    })
    clock = time.perf_counter()
    process = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    elapsed = time.perf_counter() - clock
    (ROOT / "analysis_stdout.txt").write_text(process.stdout)
    (ROOT / "analysis_stderr.txt").write_text(process.stderr)
    outputs = {name: sha(ROOT / name) for name in DATA_OUTPUTS if (ROOT / name).exists()}
    results = json.loads((ROOT / "results.json").read_text()) if process.returncode == 0 else None
    write_json("EXECUTION_RECEIPT.json", {
        "started_at_utc": started, "compute_completed_at_utc": utc(),
        "elapsed_compute_seconds": elapsed, "analysis_exit_status": process.returncode,
        "compute_command": shlex.join(command), "runtime": runtime,
        "input_hashes": hashes, "input_hashes_rechecked": checked_inputs(),
        "start_receipt_sha256": sha(ROOT / "EXECUTION_START_RECEIPT.json"),
        "output_sha256": outputs,
        "stdout_sha256": sha(ROOT / "analysis_stdout.txt"),
        "stderr_sha256": sha(ROOT / "analysis_stderr.txt"),
        "exact_results": results,
        "narrative_written": False,
        "record_purpose": "Actual compute exit status and machine-output hashes committed before narrative generation.",
    })
    if process.returncode:
        print(process.stderr, file=sys.stderr)
        return process.returncode
    write_narrative()
    print(json.dumps({"cohort": {k: results['cohort'][k] for k in ('selected_rows', 'selected_participants', 'incomplete_participant_grids', 'shortfall_from_complete_32_item_grids')},
                      "conditional_metrics": results['conditional_metrics'],
                      "choice_change_counts": results['cohort']['choice_change_counts'],
                      "initial_state_counts": results['cohort']['initial_state_counts'],
                      "final_state_counts": results['cohort']['final_state_counts'],
                      "audit_examples": results['audit_examples'], "checks": results['checks']}, indent=2))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compute", action="store_true")
    args = parser.parse_args()
    if args.compute:
        compute()
    else:
        sys.exit(orchestrate())
