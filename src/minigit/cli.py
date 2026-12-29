"""Command-line interface: ``minigit <command> [args]``.

Commands mirror the small Git subset MiniGit implements: ``init``,
``add``, ``commit``, ``status``, ``log``, ``branch``, ``checkout``,
``diff`` and ``fsck``.  Every command runs against the repository
found by walking up from the current directory, prints human-readable
output, and exits 0 on success, 1 on a user error, 2 on a corrupt
repository (an :class:`ObjectError` from the store).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .diff import format_diff, summarise
from .objects import ObjectError
from .repo import Repo, RepoError, find_repo

COMMANDS = (
    "init",
    "add",
    "commit",
    "status",
    "log",
    "branch",
    "checkout",
    "diff",
    "fsck",
)


def _short(commit_id: str) -> str:
    return commit_id[:7]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minigit",
        description=(
            "MiniGit: a teaching version-control system from scratch. "
            "Content-addressed objects, a staging index, branches and "
            "line diffs -- no real Git involved."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create an empty MiniGit repository")
    p.add_argument("path", nargs="?", default=".", help="directory to init")

    p = sub.add_parser("add", help="stage files by content hash")
    p.add_argument("paths", nargs="+", help="files or directories to stage")

    p = sub.add_parser("commit", help="commit the staged index")
    p.add_argument("-m", "--message", required=True, help="commit message")

    sub.add_parser("status", help="show staged, unstaged and untracked files")
    sub.add_parser("log", help="show first-parent history from HEAD")
    sub.add_parser("fsck", help="verify every object and reference")

    p = sub.add_parser("branch", help="list branches, or create one at HEAD")
    p.add_argument("name", nargs="?", help="branch name to create")

    p = sub.add_parser("checkout", help="switch branch or detach at a commit")
    p.add_argument("target", help="branch name or commit id (prefix allowed)")

    p = sub.add_parser("diff", help="line-diff two commits (default: HEAD vs its parent)")
    p.add_argument("left", nargs="?", help="older commit id (default: HEAD's parent)")
    p.add_argument("right", nargs="?", help="newer commit id (default: HEAD)")
    return parser


def _open_repo() -> Repo:
    return Repo(find_repo(Path.cwd()))


def _run(args: argparse.Namespace) -> int:
    if args.command == "init":
        repo = Repo.init(Path(args.path))
        print(f"initialised empty MiniGit repository in {repo.dir}")
        return 0

    repo = _open_repo()

    if args.command == "add":
        staged = repo.add(args.paths)
        for path in staged:
            print(f"staged {path}")
        return 0

    if args.command == "commit":
        commit_id = repo.commit(args.message)
        print(f"[{_short(commit_id)}] {args.message}")
        return 0

    if args.command == "status":
        state = repo.status()
        head = repo.head_commit_id()
        print(f"on branch {repo.head_ref().split('/')[-1]}" if _is_branch(repo) else "detached HEAD")
        print(f"HEAD: {_short(head) if head else '(no commits yet)'}")
        for label, items in (
            ("staged", state["staged"]),
            ("unstaged", state["unstaged"]),
            ("untracked", state["untracked"]),
        ):
            print(f"{label} ({len(items)}):")
            for item in items:
                print(f"  {item}")
        return 0

    if args.command == "log":
        entries = repo.log()
        if not entries:
            print("(no commits yet)")
            return 0
        for commit_id, commit in entries:
            print(f"commit {_short(commit_id)}  clock {commit.clock}")
            print(f"    {commit.message}")
        return 0

    if args.command == "branch":
        if args.name is None:
            current = repo.head_ref() if _is_branch(repo) else None
            for name in repo.branch_names():
                mark = "*" if current == f"refs/heads/{name}" else " "
                print(f"{mark} {name}")
            return 0
        commit_id = repo.branch(args.name)
        print(f"created branch {args.name} at {_short(commit_id)}")
        return 0

    if args.command == "checkout":
        commit_id = repo.checkout(args.target)
        print(f"checked out {_short(commit_id)}")
        return 0

    if args.command == "diff":
        head = repo.head_commit_id()
        if head is None:
            print("(no commits yet)")
            return 0
        if args.left is None and args.right is None:
            # Plain `diff`: the latest commit against its parent.
            parent = repo.store.read_commit(head).parents
            left = parent[0] if parent else None
            right = head
        elif args.right is None:
            left, right = args.left, head
        else:
            left, right = args.left, args.right
        diffs = repo.diff_commits(left, right)
        if not diffs:
            print("no differences")
            return 0
        total_added = total_removed = 0
        for path, diff in sorted(diffs.items()):
            added, removed = summarise(diff)
            total_added += added
            total_removed += removed
            print(format_diff(path, diff))
        print(f"+{total_added} -{total_removed} lines across {len(diffs)} file(s)")
        return 0

    if args.command == "fsck":
        problems = repo.fsck()
        if not problems:
            print(f"fsck clean: {len(repo.store.all_ids())} objects verified")
            return 0
        print(f"fsck found {len(problems)} problem(s):")
        for problem in problems:
            print(f"  {problem}")
        return 2

    raise AssertionError(f"unhandled command: {args.command}")


def _is_branch(repo: Repo) -> bool:
    try:
        repo.head_ref()
        return True
    except RepoError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except RepoError as exc:
        print(f"minigit: {exc}", file=sys.stderr)
        return 1
    except ObjectError as exc:
        print(f"minigit: corrupt repository: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
