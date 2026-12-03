"""Median imputation of missing values."""

from statistics import median


def column_median(rows, column):
    """Median of the observed (non-missing) values of one column."""
    observed = [row[column] for row in rows if row[column] is not None]
    return median(observed)


def fill(rows, medians):
    """Copies of the rows with missing values replaced by the given medians."""
    filled = []
    for row in rows:
        new = dict(row)
        for column, value in medians.items():
            if new[column] is None:
                new[column] = value
        filled.append(new)
    return filled


def impute_missing(train, test, columns):
    """Fill missing values in both sets with per-column medians."""
    medians = {}
    for column in columns:
        medians[column] = column_median(train + test, column)
    train_filled = fill(train, medians)
    test_filled = fill(test, medians)
    return train_filled, test_filled, medians
