"""The statistical analysis: treatment effect on the held-out set."""


def group_means(rows, column):
    """Mean of one column per group."""
    sums, counts = {}, {}
    for row in rows:
        group = row["group"]
        sums[group] = sums.get(group, 0.0) + row[column]
        counts[group] = counts.get(group, 0) + 1
    return {group: sums[group] / counts[group] for group in sorted(sums)}


def analyze(train, test):
    """Estimate the treatment effect (treated minus control mean response) on the test set."""
    means = group_means(test, "response")
    effect = means["treated"] - means["control"]
    return {
        "n_train": len(train),
        "n_test": len(test),
        "test_means": {group: round(value, 4) for group, value in means.items()},
        "effect": round(effect, 4),
    }
