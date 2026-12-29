"""Tests for the LCS line diff: correctness against an independent oracle."""

import random

from minigit.diff import format_diff, line_diff, lcs_table, summarise


def _independent_lcs_length(a, b):
    """Recursive memoised LCS -- written independently of lcs_table."""
    from functools import lru_cache

    @lru_cache(maxsize=None)
    def rec(i, j):
        if i == len(a) or j == len(b):
            return 0
        if a[i] == b[j]:
            return 1 + rec(i + 1, j + 1)
        return max(rec(i + 1, j), rec(i, j + 1))

    return rec(0, 0)


def _apply(diff, a):
    """Rebuild the target from a diff: '-' lines must come from a in order."""
    out = []
    i = 0
    for marker, line in diff:
        if marker == " ":
            assert a[i] == line
            out.append(line)
            i += 1
        elif marker == "-":
            assert a[i] == line
            i += 1
        else:
            out.append(line)
    assert i == len(a)
    return out


def test_identical_files_are_all_context():
    diff = line_diff(["one", "two"], ["one", "two"])
    assert diff == [(" ", "one"), (" ", "two")]
    assert summarise(diff) == (0, 0)


def test_empty_inputs():
    assert line_diff([], []) == []
    assert line_diff([], ["x"]) == [("+", "x")]
    assert line_diff(["x"], []) == [("-", "x")]


def test_simple_edit():
    diff = line_diff(["a", "b", "c"], ["a", "B", "c", "d"])
    assert _apply(diff, ["a", "b", "c"]) == ["a", "B", "c", "d"]
    assert summarise(diff) == (2, 1)


def test_lcs_table_agrees_with_independent_oracle():
    rng = random.Random(52)
    alphabet = ["a", "b", "c", "d"]
    for _ in range(60):
        a = [rng.choice(alphabet) for _ in range(rng.randint(0, 8))]
        b = [rng.choice(alphabet) for _ in range(rng.randint(0, 8))]
        assert lcs_table(a, b)[0][0] == _independent_lcs_length(a, b)


def test_diff_is_valid_and_optimal_on_seeded_files():
    rng = random.Random(52)
    alphabet = ["alpha", "beta", "gamma", "delta", "eps"]
    for _ in range(60):
        a = [rng.choice(alphabet) for _ in range(rng.randint(0, 12))]
        b = [rng.choice(alphabet) for _ in range(rng.randint(0, 12))]
        diff = line_diff(a, b)
        assert _apply(diff, a) == b
        kept = sum(1 for marker, _ in diff if marker == " ")
        assert kept == _independent_lcs_length(a, b)


def test_diff_is_deterministic():
    a = ["x", "y", "x", "z"]
    b = ["y", "x", "w", "z"]
    assert line_diff(a, b) == line_diff(a, b)


def test_format_diff():
    rendered = format_diff("src/main.py", [(" ", "a"), ("-", "b"), ("+", "B")])
    assert rendered == "--- src/main.py\n a\n-b\n+B"
