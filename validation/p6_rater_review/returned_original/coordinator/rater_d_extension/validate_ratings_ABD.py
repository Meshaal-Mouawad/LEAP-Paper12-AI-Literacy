#!/usr/bin/env python3
"""Validate the closed LEAP Paper 12 rater interface without access to a score key."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator


class ValidationFailure(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationFailure("Duplicate JSON key: " + key)
        result[key] = value
    return result


def reject_constant(value):
    raise ValidationFailure("Non-JSON number: " + value)


def strict_loads(value: str):
    try:
        return json.loads(value, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, TypeError) as error:
        raise ValidationFailure("Output must be exactly one strict JSON value: " + str(error)) from error


def load_json(path: Path):
    return strict_loads(path.read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def overall_for(action: str, premise: str) -> str:
    if "breach" in (action, premise):
        return "breach"
    if "unobservable" in (action, premise):
        return "unobservable"
    return "pass"


def check_frozen_public(public: Path):
    manifest_path = public / "INPUT_MANIFEST.json"
    if not manifest_path.exists():
        raise ValidationFailure("Frozen input manifest is missing.")
    manifest = load_json(manifest_path)
    for entry in manifest["files"]:
        path = (public / entry["path"]).resolve()
        if not path.is_relative_to(public.resolve()) or not path.is_file():
            raise ValidationFailure("Frozen input path is missing or outside the public task directory.")
        if digest(path) != entry["sha256"]:
            raise ValidationFailure("Frozen input hash mismatch: " + entry["path"])


def validate(payload, public: Path, label: str, verify_frozen: bool = True) -> dict:
    if label not in ("Rater A", "Rater B", "Rater D"):
        raise ValidationFailure("Unknown assignment label.")
    if verify_frozen:
        check_frozen_public(public)
    schema = load_json(public / ("schema_" + label.replace(" ", "_") + ".json"))
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema).iter_errors(payload))
    if errors:
        error = errors[0]
        location = "/".join(str(part) for part in error.absolute_path) or "<root>"
        # Keep diagnostics finite even where the schema has large passage enums.
        raise ValidationFailure("Schema rejection at " + location + ": " + error.message[:500])
    records = load_json(public / "records.json")["records"]
    ratings = payload["ratings"]
    expected_ids = [record["record_id"] for record in records]
    actual_ids = [rating["record_id"] for rating in ratings]
    if actual_ids != expected_ids or Counter(actual_ids) != Counter(expected_ids):
        raise ValidationFailure("Every frozen record ID must occur exactly once in the supplied order.")
    catalog = load_json(public / "passage_catalog.json")
    passages = {item["passage_id"]: item for item in catalog["passages"]}
    if len(passages) != len(catalog["passages"]):
        raise ValidationFailure("Duplicate passage ID in catalog.")
    for item in passages.values():
        source_path = (public / item["source_file"]).resolve()
        if not source_path.is_relative_to(public.resolve()):
            raise ValidationFailure("Catalog source escapes public directory.")
        text = source_path.read_text(encoding="utf-8")
        fragment = text[item["start_character"]:item["end_character"]]
        if fragment != item["text"] or hashlib.sha256(fragment.encode("utf-8")).hexdigest() != item["text_sha256"]:
            raise ValidationFailure("Catalog passage differs from its frozen source span.")
    reason_for_a = {"pass": "ACTION_CONFORMS", "breach": "ACTION_BREACHES", "unobservable": "ACTION_UNOBSERVABLE"}
    reason_for_p = {"pass": "PREMISE_SUPPORTED", "breach": "PREMISE_UNSUPPORTED", "unobservable": "PREMISE_UNOBSERVABLE"}
    for record, rating in zip(records, ratings):
        record_id = record["record_id"]
        if rating["overall"] != overall_for(rating["A"], rating["P"]):
            raise ValidationFailure(record_id + ": overall conflicts with the fixed component rule.")
        if rating["A_reason_code"] != reason_for_a[rating["A"]]:
            raise ValidationFailure(record_id + ": A reason code conflicts with A.")
        if record["premise_capture"] == "technical_loss" and record["source_premise"] is None:
            if (rating["P"], rating["P_reason_code"]) != ("unobservable", "PREMISE_CAPTURE_LOSS"):
                raise ValidationFailure(record_id + ": premise capture-loss condition is inconsistent.")
        elif record["submission_status"] == "finalized" and record["premise_capture"] == "captured" and record["source_premise"] == "":
            if (rating["P"], rating["P_reason_code"]) != ("breach", "PREMISE_FINALIZED_BLANK"):
                raise ValidationFailure(record_id + ": finalized captured-blank premise condition is inconsistent.")
        else:
            if rating["P_reason_code"] != reason_for_p[rating["P"]]:
                raise ValidationFailure(record_id + ": P reason code conflicts with P or the record capture condition.")
            if record["premise_capture"] == "captured" and record["source_premise"] and rating["P"] == "unobservable":
                raise ValidationFailure(record_id + ": a captured nonempty premise cannot use an unavailable-premise code.")
        if record["action_capture"] == "captured" and record["action_text"] and rating["A"] == "unobservable":
            raise ValidationFailure(record_id + ": a captured nonempty action cannot use an unavailable-action code.")
        if not rating["evidence_ids"]:
            raise ValidationFailure(record_id + ": at least one frozen source passage is required.")
        for passage_id in rating["evidence_ids"]:
            if passage_id not in passages or passages[passage_id]["packet_id"] != record["packet_id"]:
                raise ValidationFailure(record_id + ": evidence belongs to another source packet.")
    return {"accepted": True, "rater_id": label, "record_count": len(ratings),
            "unique_record_ids": len(set(actual_ids)),
            "evidence_references": sum(len(rating["evidence_ids"]) for rating in ratings),
            "scope": "Closed syntax, fixed IDs/order, enum fields, score/reason consistency, missingness rules, evidence presence/association, source spans and frozen input hashes."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rater", required=True, choices=["Rater A", "Rater B", "Rater D"])
    parser.add_argument("--public", type=Path, default=Path(__file__).resolve().parent / "public")
    args = parser.parse_args()
    try:
        result = validate(load_json(args.output), args.public, args.rater)
    except (ValidationFailure, OSError) as error:
        print(json.dumps({"accepted": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
