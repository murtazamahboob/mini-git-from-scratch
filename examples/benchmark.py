"""Benchmark: MiniGit on a 60-file fictional project, in counts not seconds.

Wall-clock timings would make the output non-deterministic, so this
reports what the tool actually did: objects stored, bytes stored,
lines changed between the first and last commit, and fsck's verdict.
It also rebuilds the same history in a second temporary directory
and checks the two HEAD ids are identical -- determinism, measured.

Run: ``python examples/benchmark.py`` from the project root.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from minigit.diff import summarise  # noqa: E402
from minigit.repo import Repo  # noqa: E402


def _build(root: Path) -> tuple[Repo, str, str | None]:
    repo = Repo.init(root)
    for module in range(5):
        for page in range(12):
            path = root / f"docs/module{module}" / f"page{page:02d}.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                f"# Module {module}, page {page}\n\n"
                + "".join(f"line {i} of page {page}\n" for i in range(20)),
                encoding="utf-8",
            )
    repo.add(["docs"])
    first = repo.commit("Seed 60 fictional docs")
    for round_no in range(1, 5):
        for page in range(0, 12, 3):
            path = root / f"docs/module{round_no % 5}" / f"page{page:02d}.txt"
            text = path.read_text(encoding="utf-8")
            path.write_text(text + f"edit round {round_no}\n", encoding="utf-8")
        repo.add(["docs"])
        repo.commit(f"Edit round {round_no}")
    last = repo.head_commit_id()
    return repo, first, last


def _stored_bytes(repo: Repo) -> int:
    total = 0
    for obj_id in repo.store.all_ids():
        total += repo.store.path_for(obj_id).stat().st_size
    return total


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="minigit-bench-a-") as tmp_a, \
            tempfile.TemporaryDirectory(prefix="minigit-bench-b-") as tmp_b:
        repo_a, first, last = _build(Path(tmp_a))
        repo_b, _, _ = _build(Path(tmp_b))
        diffs = repo_a.diff_commits(first, last)
        added = removed = 0
        for diff in diffs.values():
            a, r = summarise(diff)
            added += a
            removed += r
        print("MiniGit benchmark (deterministic counts, no timings)")
        print(f"  files versioned:        60")
        print(f"  commits:                {len(repo_a.log())}")
        print(f"  objects stored:         {len(repo_a.store.all_ids())}")
        print(f"  stored bytes (zlib):    {_stored_bytes(repo_a)}")
        print(f"  files changed first->last: {len(diffs)}")
        print(f"  lines added / removed:  +{added} / -{removed}")
        print(f"  fsck problems:          {len(repo_a.fsck())}")
        print(f"  HEAD identical across two independent builds: "
              f"{repo_a.head_commit_id() == repo_b.head_commit_id()}")
        print(f"  HEAD: {repo_a.head_commit_id()[:7]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
