"""Splitting the samples into a training and a held-out test set."""

TEST_EVERY = 3
TEST_OFFSET = 1


def split_rows(rows):
    """Deterministic split: every third row (starting at the second) is held out as test."""
    train, test = [], []
    for index, row in enumerate(rows):
        if index % TEST_EVERY == TEST_OFFSET:
            test.append(row)
        else:
            train.append(row)
    return train, test
