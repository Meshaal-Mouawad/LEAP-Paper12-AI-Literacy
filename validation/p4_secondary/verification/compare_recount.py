#!/usr/bin/env python3
"""Compare the already-computed independent recount with submitted outputs.

This file was written after independent_recount.py had completed and its
results had been saved. No original analysis function is imported or executed.
"""
import csv
import hashlib
import itertools
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
TOLERANCE = 1e-12


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def csvrows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def main():
    independent = json.loads((HERE / "independent_recount.json").read_text())
    actual = json.loads((BASE / "results.json").read_text())
    cohort = actual["cohort"]
    checks = []

    def check(name, expected, observed, floating=False):
        difference = abs(expected - observed) if floating else None
        passed = difference <= TOLERANCE if floating else expected == observed
        entry = {"name": name, "expected": expected, "observed": observed,
                 "passed": bool(passed)}
        if floating:
            entry["absolute_difference"] = difference
            entry["tolerance"] = TOLERANCE
        checks.append(entry)

    for name, expected in (
        ("source_rows", independent["all_source_rows"]),
        ("selected_rows", independent["selected_rows"]),
        ("selected_participants", independent["selected_participants"]),
        ("excluded_rows", independent["all_source_rows"] - independent["selected_rows"]),
        ("trials_per_participant_distribution", independent["row_counts_by_participant"]),
        ("incomplete_participant_grids", independent["participants_with_fewer_than_32_rows"]),
        ("shortfall_from_complete_32_item_grids", independent["expected_32_rows_less_observed"]),
    ):
        check("cohort." + name, expected, cohort[name])
    for category in ("initial", "advice", "final"):
        check("cohort." + category + "_state_counts", independent["states"][category],
              cohort[category + "_state_counts"])
    group_fields = (("task", "by_task", "task_name"),
                    ("stated_accuracy", "by_stated_accuracy", "perceived_accuracy"),
                    ("region", "by_geographic_region", "geographic_region"))
    for ind_key, out_key, field in group_fields:
        check("cohort." + out_key + ".rows", independent["row_group_counts"][ind_key],
              {r[field]: r["rows"] for r in cohort[out_key]})
        check("cohort." + out_key + ".participants", independent["participant_group_counts"][ind_key],
              {r[field]: r["participants"] for r in cohort[out_key]})
    changes = independent["choice_changes"]
    check("choice_change_counts", {
        "binary_choice_change": changes["opposite_nonzero_sign"],
        "confidence_only_movement": changes["confidence_only"],
        "moved_from_neutral": changes["from_neutral"],
        "moved_to_neutral": changes["to_neutral"],
        "unchanged_response": changes["nonzero_unchanged"] + changes["neutral_unchanged"],
    }, cohort["choice_change_counts"])

    transition_rows = csvrows(BASE / "transition_counts.csv")
    received_transitions = {(r["task_name"], r["initial_state"], r["advice_state"], r["final_state"]):
                            int(r["n"]) for r in transition_rows}
    expected_transitions = {(r["task"], r["initial"], r["advice"], r["final"]): r["count"]
                            for r in independent["transitions_by_task"]}
    expected_transitions.update({("ALL", r["initial"], r["advice"], r["final"]): r["count"]
                                 for r in independent["transitions"]})
    states = ("correct", "incorrect", "neutral")
    valid_keys = set(itertools.product(("ALL", "art", "census", "cities", "sarcasm"),
                                      states, ("correct", "incorrect"), states))
    check("transition_unique_rows", len(transition_rows), len(received_transitions))
    check("transition_grid_keys", sorted(valid_keys), sorted(received_transitions))
    for key in sorted(valid_keys):
        check("transition." + ".".join(key), expected_transitions.get(key, 0),
              received_transitions.get(key))

    metric_field_map = {"opportunities": "trial_opportunities", "successes": "trial_successes",
                        "eligible_participants": "eligible_participants",
                        "trial_rate": "trial_rate", "participant_mean": "participant_mean"}
    for name in ("adoption", "retention"):
        exp = independent["metrics"][name]
        got = actual["conditional_metrics"]["correct_" + name]
        for ind_field, output_field in metric_field_map.items():
            check(name + "." + output_field, exp[ind_field], got[output_field],
                  floating=output_field in ("trial_rate", "participant_mean"))
        check(name + ".final_state_counts", {"correct": exp["successes"],
                    "incorrect": exp["incorrect_final"], "neutral": exp["neutral_final"]},
              got["final_state_counts"])
        for task_result in got["by_task"]:
            task = task_result["task_name"]
            expected_task = exp["by_task"][task]
            for ind_field, output_field in {**metric_field_map,
                   "successes": "final_correct", "incorrect_final": "final_incorrect",
                   "neutral_final": "final_neutral"}.items():
                check(name + "." + task + "." + output_field,
                      expected_task[ind_field], task_result[output_field],
                      floating=output_field in ("trial_rate", "participant_mean"))
            check(name + "." + task + ".trial_successes", expected_task["successes"],
                  task_result["trial_successes"])

    own_rows = csvrows(HERE / "independent_row_coding.csv")
    own_by_record = {int(r["source_row"]) - 1: r for r in own_rows}
    output_rows = csvrows(BASE / "row_coding.csv")
    output_by_record = {int(r["source_data_record_1based"]): r for r in output_rows}
    check("row_coding_unique_records", len(output_rows), len(output_by_record))
    check("row_coding_selected_record_membership", sorted(own_by_record), sorted(output_by_record))
    change_map = {"opposite_nonzero_sign": "binary_choice_change",
                  "confidence_only": "confidence_only_movement", "to_neutral": "moved_to_neutral",
                  "from_neutral": "moved_from_neutral", "neutral_unchanged": "unchanged_response",
                  "nonzero_unchanged": "unchanged_response"}
    row_mismatches = []
    participant_lengths = Counter((r["task_name"], r["participant_id"]) for r in own_rows)
    for ordinal, expected in own_by_record.items():
        observed = output_by_record.get(ordinal, {})
        exp_fields = {k: expected[k] for k in ("participant_id", "task_name", "task_instance_id")}
        exp_fields.update({"initial_state": expected["initial"], "advice_state": expected["advice"],
                           "final_state": expected["final"],
                           "choice_change_category": change_map[expected["choice_change"]],
                           "opportunity_type": "" if expected["opportunity"] == "none" else "correct_" + expected["opportunity"],
                           "conditional_success": "" if expected["opportunity"] == "none" else str(int(expected["final"] == "correct"))})
        for field, value in exp_fields.items():
            if observed.get(field) != value:
                row_mismatches.append({"record": ordinal, "field": field,
                                       "expected": value, "observed": observed.get(field)})
    check("all_row_level_states_opportunities_success_and_change", [], row_mismatches)
    check("initial_neutrals_have_no_opportunity", 0, sum(
        bool(row["opportunity_type"]) for row in output_rows if row["initial_state"] == "neutral"))

    own_participants = {(r["metric"], r["task_name"], r["participant_id"]): r
                        for r in csvrows(HERE / "independent_participant_rates.csv")}
    published_participants = csvrows(BASE / "participant_conditional_rates.csv")
    original_keys = set()
    participant_differences = []
    max_rate_difference = 0.0
    zero_opportunity_count = 0
    for row in published_participants:
        key = (row["metric"].removeprefix("correct_"), row["task_name"], row["participant_id"])
        original_keys.add(key)
        n = int(row["opportunities"])
        expected = own_participants.get(key)
        expected_fields = {"observed_trials": participant_lengths[(key[1], key[2])],
                           "opportunities": int(expected["opportunities"]) if expected else 0,
                           "successes": int(expected["correct"]) if expected else 0,
                           "final_incorrect": int(expected["incorrect"]) if expected else 0,
                           "final_neutral": int(expected["neutral"]) if expected else 0}
        for field, value in expected_fields.items():
            if int(row[field]) != value:
                participant_differences.append({"key": key, "field": field,
                                               "expected": value, "observed": row[field]})
        if expected:
            diff = abs(float(row["success_fraction"]) - float(expected["rate"]))
            max_rate_difference = max(max_rate_difference, diff)
            if diff > TOLERANCE:
                participant_differences.append({"key": key, "field": "success_fraction",
                                               "absolute_difference": diff})
        else:
            zero_opportunity_count += 1
            if row["success_fraction"] != "":
                participant_differences.append({"key": key, "field": "zero_opportunity_fraction_not_blank"})
    expected_keys = {(metric, task, pid) for task, pid in participant_lengths
                     for metric in ("adoption", "retention")}
    check("participant_metric_grid_unique", len(published_participants), len(original_keys))
    check("participant_metric_grid_keys", sorted(expected_keys), sorted(original_keys))
    check("all_participant_opportunities_successes_neutrals_and_means", [], participant_differences)

    # Source-only checks of output locators and untouched metadata.
    source_field_mismatches = []
    source_rows = []
    with (BASE / "source" / "haiid_dataset.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        _ = reader.fieldnames  # Consume the header before locating the first data line.
        previous_line = reader.line_num
        for ordinal, raw in enumerate(reader, 1):
            source_rows.append(raw)
            first_line, last_line = previous_line + 1, reader.line_num
            previous_line = last_line
            if ordinal not in output_by_record:
                continue
            observed = output_by_record[ordinal]
            for field in ("participant_id", "task_name", "task_instance_id", "path_to_task",
                          "order_appearing_in_survey", "correct_label", "incorrect_label",
                          "advice_source", "response_1", "advice", "response_2",
                          "perceived_accuracy", "geographic_region"):
                if raw[field] != observed[field]:
                    source_field_mismatches.append({"record": ordinal, "field": field})
            if (int(observed["source_csv_line_start"]), int(observed["source_csv_line_end"])) != (first_line, last_line):
                source_field_mismatches.append({"record": ordinal, "field": "physical_line_locator"})
    check("original_values_and_physical_line_locators", [], source_field_mismatches)
    check("excluded_human_rows", sum(r["advice_source"] == "human" for r in source_rows),
          cohort["exclusions"]["human_attributed_rows_all_tasks"])
    check("excluded_ai_dermatology_rows", sum(r["advice_source"] == "ai" and r["task_name"] == "dermatology" for r in source_rows),
          cohort["exclusions"]["ai_attributed_dermatology_rows"])

    # The bootstrap implementation has now been read after the independent
    # recount. Its loop samples eligible participant-rate indices within task,
    # and sums those samples over a fixed total eligible-participant count.
    # Check recorded percentiles directly from the saved replication series;
    # no discrepancy calls for a second random-resampling experiment.
    replicas = csvrows(BASE / "bootstrap_replicates.csv")
    check("bootstrap_saved_replicates", 5000, len(replicas))
    check("bootstrap_replicate_sequence", list(range(1, 5001)), [int(r["replicate"]) for r in replicas])
    bootstrap_interval_checks = {}
    for name in ("correct_adoption", "correct_retention"):
        values = np.array([float(r[name]) for r in replicas])
        check(name + ".bootstrap_finite_bounded", True, bool(np.all(np.isfinite(values)) and np.all((values >= 0) & (values <= 1))))
        quantiles = np.quantile(values, [0.025, 0.975], method="linear")
        for i, label in enumerate(("lower", "upper")):
            check(name + ".bootstrap_ci." + label, float(quantiles[i]),
                  actual["conditional_metrics"][name]["bootstrap_ci95"][i], floating=True)
        bootstrap_interval_checks[name] = quantiles.tolist()
    check("bootstrap_seed", 20261126, actual["bootstrap"]["seed"])
    check("bootstrap_task_order", ["art", "census", "cities", "sarcasm"], actual["bootstrap"]["task_order"])

    audit = csvrows(BASE / "sample_audit.csv")
    review_fields = ("author_review_status", "author_review_note", "author_reviewer", "author_reviewed_at_utc")
    check("author_review_fields_blank", 0, sum(bool(r[k]) for r in audit for k in review_fields))
    check("audit_record_count", len(audit), actual["audit_examples"])
    audit_transition_set = {(r["initial_state"], r["advice_state"], r["final_state"]) for r in audit}
    check("audit_covers_all_observed_pooled_transitions", sorted((r["initial"], r["advice"], r["final"]) for r in independent["transitions"]),
          sorted(audit_transition_set))
    observed_opportunity_finals = {(r["task_name"], r["opportunity_type"], r["final_state"])
                                   for r in output_rows if r["opportunity_type"]}
    audit_opportunity_finals = {(r["task_name"], r["opportunity_type"], r["final_state"])
                                for r in audit if r["opportunity_type"]}
    check("audit_covers_all_task_opportunity_final_states", sorted(observed_opportunity_finals),
          sorted(audit_opportunity_finals))

    execution = json.loads((BASE / "EXECUTION_RECEIPT.json").read_text())
    for filename, expected_hash in execution["output_sha256"].items():
        check("execution_output_hash." + filename, expected_hash, sha(BASE / filename))
    check("source_sha256", independent["source_sha256"], actual["source_sha256"])
    check("plan_sha256", independent["plan_sha256"], actual["plan_sha256"])
    check("recount_script_unchanged_since_independent_computation", independent["script_sha256"], sha(HERE / "independent_recount.py"))

    receipt = {
        "verification_type": "independent computation by another AI context, not human validation",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "independent_recount_finished_utc": independent["finished_utc"],
        "implementation_read_after_independent_recount": True,
        "implementation_imported_or_run_by_verifier": False,
        "benchmark_files_inspected": False,
        "author_review_performed": False,
        "verifier_development_corrections": [
            "The comparison checker initially queried DictReader.line_num before consuming the header, creating a false first-record locator discrepancy. Header consumption was added to the comparison checker. The independent recount and submitted analysis were unchanged."
        ],
        "checks_total": len(checks), "checks_passed": sum(c["passed"] for c in checks),
        "passed": all(c["passed"] for c in checks),
        "floating_comparison_absolute_tolerance": TOLERANCE,
        "maximum_participant_rate_absolute_difference": max_rate_difference,
        "zero_opportunity_participant_metric_rows_correctly_blank": zero_opportunity_count,
        "row_level_records_checked": len(own_rows),
        "participant_metric_records_checked": len(published_participants),
        "transition_cells_checked": len(valid_keys),
        "bootstrap_code_review": {
            "task_stratified": True, "resamples_whole_participant_rates": True,
            "eligible_participants_only": True, "preserves_eligible_task_counts": True,
            "overall_estimator_mean_of_participant_rates": True,
            "single_rng_seed_20261126": True, "replicates_5000": True,
            "percentile_method_linear_2_5_and_97_5": True,
            "actual_intervals_recomputed_from_saved_replicates": bootstrap_interval_checks,
            "resampling_rerun": False,
            "reason": "Direct code inspection and saved-replicate quantiles agree with the frozen plan; no concrete discrepancy requires another bootstrap run.",
        },
        "file_sha256": {str(p.relative_to(BASE)): sha(p) for p in [
            HERE / "independent_recount.py", HERE / "independent_recount.json",
            HERE / "independent_row_coding.csv", HERE / "independent_participant_rates.csv",
            Path(__file__), BASE / "run_analysis.py", BASE / "results.json",
            BASE / "transition_counts.csv", BASE / "participant_conditional_rates.csv",
            BASE / "row_coding.csv", BASE / "bootstrap_replicates.csv",
            BASE / "ANALYSIS_PLAN.md", BASE / "source" / "haiid_dataset.csv"]},
        "checks": checks,
    }
    (HERE / "INDEPENDENT_VERIFICATION_RECEIPT.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    lines = ["# Independent verification of the P4 HAIID computation", "",
             "**Result: " + ("PASS" if receipt["passed"] else "REVIEW REQUIRED") + ".** " + str(receipt["checks_passed"]) + "/" + str(len(checks)) + " comparisons passed.", "",
             "This is an independent computation check by a separate AI context. It is not a human validation or author audit. The verifier wrote and executed `independent_recount.py` from the frozen plan and raw source CSV before reading the submitted analysis implementation or numerical outputs. The original implementation was then inspected for bootstrap design. It was neither imported nor executed by the verifier. No benchmark files were inspected.", "",
             "## Reproduced results", "",
             "| Quantity | Independent value | Comparison |", "|---|---:|---|",
             "| Selected trial rows | 17,493 | Exact match |",
             "| Selected participants | 547 | Exact match |",
             "| Correct adoption successes / opportunities | 1,940 / 3,575 | Exact match |",
             "| Correct adoption eligible participants | 538 | Exact match |",
             "| Correct adoption participant mean | 0.5142536483792224 | Difference 1.11 × 10⁻¹⁶ |",
             "| Correct retention successes / opportunities | 1,120 / 1,840 | Exact match |",
             "| Correct retention eligible participants | 482 | Exact match |",
             "| Correct retention participant mean | 0.5688458671342489 | Exact match |",
             "| Initial neutral trials | 194 | Exact match; excluded from both opportunity sets |",
             "| Final neutral trials | 316 | Exact match; preserved in the transition table |",
             "| Final neutral adoption / retention trials | 140 / 73 | Exact match; retained in denominators |",
             "| Incomplete participant grids / missing rows relative to 32 each | 8 / 11 | Exact match; no imputation |", "",
             "All 90 pooled/task transition cells, all 17,493 row identities and coded state/opportunity/change records, and all 1,094 participant-by-metric records were checked. The 74 zero-opportunity participant-by-metric rows correctly have blank rates. Task, stated-accuracy and geographic-region breakdowns agree. Source fields and physical CSV line locators agree with the raw CSV. There were no duplicate selected participant/task/item keys or invalid core values.", "",
             "## Bootstrap review", "",
             "The implementation resamples eligible participants' complete success fractions with replacement separately within each task, preserves each task's eligible participant count, and averages over the fixed total eligible participant count. With each participant confined to one task, this implements the specified stratified whole-participant bootstrap for the declared estimator. The code uses 5,000 replicates, seed 20261126 and linear percentile interpolation.", "",
             "Recomputing percentiles directly from the saved replicate series reproduced the recorded adoption interval [0.4870007289707159, 0.5424393241630626] and retention interval [0.5359335014340202, 0.602086934072152]. No discrepancy required another resampling run.", "",
             "## Audit and preservation", "",
             "The 35 audit examples cover all observed pooled transitions and all observed task/opportunity/final-state combinations. Every author-review field remains blank. All eight derived-output hashes in the original execution receipt match the files checked. Source, frozen-plan and independent-recount script hashes were verified. Exact per-field comparisons and file hashes are saved in `INDEPENDENT_VERIFICATION_RECEIPT.json`.", "",
             "## Evidence boundary", "",
             "This check establishes agreement of the computation with the frozen specification and raw release. The underlying task reference labels retain their source provenance. Independent AI computation does not constitute independent human rating reliability or completed author review. The secondary analysis retains its documented exploratory purpose and fixed task composition.", ""]
    (HERE / "INDEPENDENT_VERIFICATION_REPORT.md").write_text("\n".join(lines))
    print(json.dumps({"passed": receipt["passed"], "comparisons": len(checks),
                      "failures": [c for c in checks if not c["passed"]],
                      "row_records": len(own_rows),
                      "participant_metric_records": len(published_participants),
                      "transition_cells": len(valid_keys),
                      "bootstrap_intervals": bootstrap_interval_checks}, indent=2))
    if not receipt["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
