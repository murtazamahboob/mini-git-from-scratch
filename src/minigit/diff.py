"""Line-level diffs, computed from scratch with longest common subsequence.

MiniGit diffs text files only: inputs are lists of lines, and the
output is a list of ``(marker, line)`` tuples where the marker is
``" "`` (unchanged), ``"-"`` (removed) or ``"+"`` (added).  The LCS
table is O(n*m), which is the honest cost for the small fictional
files this tool versions -- no external diff library is involved.

The algorithm is deterministic: ties in the LCS backtrack prefer a
deletion before an insertion, so the same two files always produce
the same diff.
"""

from __future__ import annotations


def lcs_table(a: list[str], b: list[str]) -> list[list[int]]:
    """Classic dynamic-programming LCS length table for two line lists."""
    rows = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            if a[i] == b[j]:
                rows[i][j] = rows[i + 1][j + 1] + 1
            else:
                rows[i][j] = max(rows[i + 1][j], rows[i][j + 1])
    return rows


def line_diff(a: list[str], b: list[str]) -> list[tuple[str, str]]:
    """Diff lines ``a`` -> ``b`` as ``(marker, line)`` tuples."""
    table = lcs_table(a, b)
    out: list[tuple[str, str]] = []
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            out.append((" ", a[i]))
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            out.append(("-", a[i]))
            i += 1
        else:
            out.append(("+", b[j]))
            j += 1
    while i < len(a):
        out.append(("-", a[i]))
        i += 1
    while j < len(b):
        out.append(("+", b[j]))
        j += 1
    return out


def format_diff(path: str, diff: list[tuple[str, str]]) -> str:
    """Render one file's diff the way the CLI prints it."""
    lines = [f"--- {path}"]
    lines += [f"{marker}{line}" for marker, line in diff]
    return "\n".join(lines)


def summarise(diff: list[tuple[str, str]]) -> tuple[int, int]:
    """Count ``(added, removed)`` lines in a diff."""
    added = sum(1 for marker, _ in diff if marker == "+")
    removed = sum(1 for marker, _ in diff if marker == "-")
    return added, removed
