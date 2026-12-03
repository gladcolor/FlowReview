"""Reading the measurement table and writing results."""

import csv
import json
import os

VALUE_COLUMNS = ("dose", "response")


def read_rows(path):
    """Read the measurement CSV into row dicts; blank cells become None."""
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            row = {"id": int(raw["id"]), "group": raw["group"]}
            for column in VALUE_COLUMNS:
                text = raw[column].strip()
                row[column] = float(text) if text else None
            rows.append(row)
    return rows


def write_table(path, rows):
    """Write row dicts back to CSV."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["id", "group"] + list(VALUE_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)


def write_outputs(out_dir, train, test, medians, result):
    """Keep the intermediate products and the final report of one run."""
    os.makedirs(out_dir, exist_ok=True)
    write_table(os.path.join(out_dir, "train_filled.csv"), train)
    write_table(os.path.join(out_dir, "test_filled.csv"), test)
    with open(os.path.join(out_dir, "medians.json"), "w", encoding="utf-8") as f:
        json.dump(medians, f, indent=1, sort_keys=True)
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, sort_keys=True)
    return out_dir
