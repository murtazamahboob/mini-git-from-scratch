"""Demo: the full MiniGit story on a fictional project.

Builds a temporary repository, makes two commits on ``main``, branches
to ``experiment`` for a third commit, comes back, diffs the first two
commits, and proves ``fsck`` catches a deliberately corrupted object
-- then restores it and proves the repository is clean again.

Everything is deterministic: fixed file contents and a logical clock
mean the commit ids printed here are identical on every run.
Run: ``python examples/demo.py`` from the project root.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from minigit.diff import format_diff  # noqa: E402
from minigit.repo import Repo  # noqa: E402

FILES_V1 = {
    "README.md": "# Fictional Notes\n\nA tiny demo project.\n",
    "src/main.py": "def greet():\n    return 'hello'\n",
    "src/util.py": "def add(a, b):\n    return a + b\n",
    "notes/todo.txt": "- write the demo\n- ship the repo\n",
}

MAIN_V2 = "def greet():\n    return 'hello, world'\n"
UTIL_EXPERIMENT = "def add(a, b):\n    # experiment: same result, one line\n    return sum((a, b))\n"


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="minigit-demo-") as tmp:
        root = Path(tmp)
        repo = Repo.init(root)
        _write(root, FILES_V1)
        repo.add(sorted(FILES_V1))
        first = repo.commit("Initial fictional project")
        print(f"commit 1: {first[:7]}  clock 0  (4 files)")

        (root / "src" / "main.py").write_text(MAIN_V2, encoding="utf-8")
        repo.add(["src/main.py"])
        second = repo.commit("Greet the world properly")
        print(f"commit 2: {second[:7]}  clock 1  (main.py changed)")

        repo.branch("experiment")
        repo.checkout("experiment")
        (root / "src" / "util.py").write_text(UTIL_EXPERIMENT, encoding="utf-8")
        repo.add(["src/util.py"])
        third = repo.commit("Try a faster add")
        print(f"commit 3: {third[:7]}  clock 2  (on branch experiment)")
        repo.checkout("main")
        print(f"back on main at {second[:7]}; util.py is the original again:")
        print("  " + (root / "src" / "util.py").read_text().splitlines()[0])

        print("\nlog (main):")
        for commit_id, commit in repo.log():
            print(f"  {commit_id[:7]}  clock {commit.clock}  {commit.message}")

        print("\ndiff commit 1 -> commit 2:")
        for path, diff in repo.diff_commits(first, second).items():
            print(format_diff(path, diff))

        print(f"\nfsck before corruption: {repo.fsck() or 'clean'}")
        print(f"objects stored: {len(repo.store.all_ids())}")

        blob_id = repo.load_index()["README.md"]["sha"]
        blob_path = repo.store.path_for(blob_id)
        original = blob_path.read_bytes()
        tampered = bytearray(original)
        tampered[-1] ^= 0xFF
        blob_path.write_bytes(bytes(tampered))
        print("fsck after corrupting the README blob:")
        for problem in repo.fsck():
            print(f"  {problem}")
        blob_path.write_bytes(original)
        print(f"fsck after restoring it: {repo.fsck() or 'clean'}")
        print(f"status: {repo.status()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
