"""Compare accepted first submissions using the expected_labels.json in the supplied P5 ZIP."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
from zipfile import ZipFile

FIELDS = ("A", "P", "overall")


def compare(first, second):
    if first.keys() != second.keys():
        raise ValueError("Record IDs differ")
    counts = dict.fromkeys(FIELDS, 0)
    differences = []
    for record_id, row in first.items():
        other = second[record_id]
        unequal = [field for field in FIELDS if row[field] != other[field]]
        for field in FIELDS:
            counts[field] += row[field] == other[field]
        if unequal:
            differences.append({"record_id": record_id, "fields": unequal,
                                "first": [row[f] for f in unequal], "second": [other[f] for f in unequal]})
    return {"records": len(first), "matches": counts, "all_three_match": len(first) - len(differences),
            "disagreements": differences}


def index(rows):
    result = {row["record_id"]: row for row in rows}
    if len(result) != len(rows) or len(rows) != 72:
        raise ValueError("Expected 72 unique records")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("p5_zip", type=Path)
    args = parser.parse_args()
    coordinator = Path(__file__).resolve().parent
    plan = json.loads((coordinator / "comparison_plan.json").read_text())
    with ZipFile(args.p5_zip) as archive:
        key = archive.read("LEAP_Paper12_P5_v0.7/validation/p4_benchmark/oracle/expected_labels.json")
    if hashlib.sha256(key).hexdigest() != plan["reference_key_sha256"]:
        raise ValueError("Frozen key digest differs")
    reference = index(json.loads(key)["labels"])
    results = {}
    labels = list(plan["assignments"])
    if (coordinator / "optional_D_assignment.json").is_file():
        labels.append("Rater D")
    for label in labels:
        receipt = json.loads((coordinator / f"receipt_{label[-1]}.json").read_text())
        data = (coordinator.parent / receipt["file"]).read_bytes()
        if (receipt["attempt"] != 1 or not receipt["validation"]["accepted"]
                or hashlib.sha256(data).hexdigest() != receipt["sha256"]):
            raise ValueError(f"Expected accepted first submission for {label}")
        results[label] = index(json.loads(data)["ratings"])
    comparison = {
        "vs_frozen_key": {label: compare(rows, reference) for label, rows in results.items()},
        "between_raters": {f"{a} vs {b}": compare(results[a], results[b])
                           for a, b in itertools.combinations(results, 2)}}
    print(json.dumps(comparison, indent=2))


if __name__ == "__main__":
    main()
