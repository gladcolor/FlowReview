"""Demo analysis: read data -> split samples -> impute missing values -> analyze -> write results.

    python run_analysis.py [data.csv] [output folder]
"""

import sys

from analysis.impute import impute_missing
from analysis.io import VALUE_COLUMNS, read_rows, write_outputs
from analysis.split import split_rows
from analysis.stats import analyze


def main(data_path="data/measurements.csv", out_dir="outputs/latest"):
    """Run the whole analysis once and return the report."""
    rows = read_rows(data_path)
    train, test = split_rows(rows)
    train_filled, test_filled, medians = impute_missing(train, test, VALUE_COLUMNS)
    result = analyze(train_filled, test_filled)
    write_outputs(out_dir, train_filled, test_filled, medians, result)
    return result


if __name__ == "__main__":
    print(main(*sys.argv[1:3]))
