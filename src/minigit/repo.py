"""The repository: working tree, index, branches and history.

A MiniGit repository is a directory containing a ``.minigit/``
directory with this layout::

    .minigit/
        HEAD                  "ref: refs/heads/main\\n"
        clock                 next logical-clock value (an integer)
        index                 JSON: {path: {"sha": ..., "mode": "100644"}}
        objects/xx/yyyy...     loose zlib objects
        refs/heads/<branch>   one commit sha per file

Rules that keep the tool honest and deterministic:

* Files are versioned by content, never by mtime: a file's staged id
  is the SHA-1 of its bytes.
* Commits take their timestamp from a logical clock (a step counter
  in ``.minigit/clock``), never from wall time, so the same sequence
  of commands on the same files always produces the same commit ids.
* Checkout only ever touches files the repository tracks; untracked
  files are left exactly where they are.
* ``fsck`` re-hashes every object and checks that every tree entry
  and commit parent resolves; a corrupted object is reported, never
  silently accepted.
"""

from __future__ import annotations

import json
from pathlib import Path

from .diff import line_diff
from .objects import BLOB, COMMIT, TREE, Commit, ObjectError, object_id
from .store import Store

FILE_MODE = "100644"
MINIGIT_DIR = ".minigit"


class RepoError(ValueError):
    """Raised when a repository command cannot be carried out."""


def find_repo(start: Path) -> Path:
    """Walk up from ``start`` until a directory holding ``.minigit``."""
    current = start.resolve()
    while True:
        if (current / MINIGIT_DIR).is_dir():
            return current
        if current.parent == current:
            raise RepoError("not a MiniGit repository (no .minigit found)")
        current = current.parent


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.dir = root / MINIGIT_DIR
        self.store = Store(self.dir)

    # -- creation ----------------------------------------------------

    @classmethod
    def init(cls, root: Path) -> "Repo":
        root = root.resolve()
        minigit = root / MINIGIT_DIR
        if minigit.is_dir():
            raise RepoError(f"{root} is already a MiniGit repository")
        (minigit / "objects").mkdir(parents=True)
        (minigit / "refs" / "heads").mkdir(parents=True)
        (minigit / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (minigit / "clock").write_text("0", encoding="utf-8")
        (minigit / "index").write_text("{}", encoding="utf-8")
        return cls(root)

    # -- plumbing: HEAD, refs, index, clock --------------------------

    def head_ref(self) -> str:
        text = (self.dir / "HEAD").read_text(encoding="utf-8").strip()
        if not text.startswith("ref: "):
            raise RepoError(
                "detached HEAD -- checkout a branch before committing"
            )
        return text[len("ref: "):]

    def head_commit_id(self) -> str | None:
        text = (self.dir / "HEAD").read_text(encoding="utf-8").strip()
        if text.startswith("ref: "):
            ref_path = self.dir / text[len("ref: "):]
            if not ref_path.is_file():
                return None
            return ref_path.read_text(encoding="utf-8").strip()
        return text  # detached HEAD: the file holds the commit id itself

    def branch_names(self) -> list[str]:
        heads = self.dir / "refs" / "heads"
        return sorted(p.name for p in heads.iterdir() if p.is_file())

    def _set_ref(self, ref: str, commit_id: str) -> None:
        path = self.dir / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(commit_id + "\n", encoding="utf-8")

    def load_index(self) -> dict[str, dict[str, str]]:
        return json.loads((self.dir / "index").read_text(encoding="utf-8"))

    def save_index(self, index: dict[str, dict[str, str]]) -> None:
        text = json.dumps(index, indent=2, sort_keys=True) + "\n"
        (self.dir / "index").write_text(text, encoding="utf-8")

    def _next_clock(self) -> int:
        clock_path = self.dir / "clock"
        value = int(clock_path.read_text(encoding="utf-8").strip())
        clock_path.write_text(str(value + 1), encoding="utf-8")
        return value

    # -- trees ---------------------------------------------------------

    def _build_tree(self, flat: dict[str, str]) -> str:
        """Build (nested) tree objects for ``{path: blob-sha}``."""
        grouped: dict[str, dict[str, str]] = {}
        files: list[tuple[str, str, str]] = []
        for path in sorted(flat):
            head, _, rest = path.partition("/")
            if rest:
                grouped.setdefault(head, {})[rest] = flat[path]
            else:
                files.append((FILE_MODE, head, flat[path]))
        entries = list(files)
        for dirname, sub in sorted(grouped.items()):
            entries.append((TREE, dirname, self._build_tree(sub)))
        return self.store.write_tree(entries)

    def _flatten_tree(self, tree_id: str, prefix: str = "") -> dict[str, str]:
        """A tree object as ``{path: blob-sha}`` (subtrees recursed)."""
        flat: dict[str, str] = {}
        for mode, name, sha in self.store.read_tree(tree_id):
            path = f"{prefix}{name}"
            if mode == TREE:
                flat.update(self._flatten_tree(sha, prefix=path + "/"))
            else:
                flat[path] = sha
        return flat

    def _head_tree_flat(self) -> dict[str, str]:
        head = self.head_commit_id()
        if head is None:
            return {}
        return self._flatten_tree(self.store.read_commit(head).tree)

    def _list_working_files(self) -> list[str]:
        files: list[str] = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(self.root)
            if rel.parts[0] == MINIGIT_DIR:
                continue
            files.append(rel.as_posix())
        return files

    # -- porcelain -----------------------------------------------------

    def add(self, paths: list[str]) -> list[str]:
        """Stage files: hash their bytes into blobs, record them in the index."""
        index = self.load_index()
        staged: list[str] = []
        targets: list[str] = []
        for given in paths:
            candidate = self.root / given
            if candidate.is_file():
                targets.append(given)
            elif candidate.is_dir():
                targets += [
                    p
                    for p in self._list_working_files()
                    if p == given or p.startswith(given.rstrip("/") + "/")
                ]
            else:
                raise RepoError(f"no such file or directory: {given}")
        for rel in sorted(set(targets)):
            data = (self.root / rel).read_bytes()
            index[rel] = {"sha": self.store.write_blob(data), "mode": FILE_MODE}
            staged.append(rel)
        self.save_index(index)
        return staged

    def commit(self, message: str) -> str:
        """Commit the index as a new commit on the current branch."""
        if not message.strip():
            raise RepoError("commit message must not be empty")
        index = self.load_index()
        if not index:
            raise RepoError("nothing staged -- add files before committing")
        tree_id = self._build_tree({p: e["sha"] for p, e in index.items()})
        parent = self.head_commit_id()
        if parent is not None:
            head_tree = self.store.read_commit(parent).tree
            if head_tree == tree_id:
                raise RepoError("nothing to commit -- staged tree matches HEAD")
        parents = [parent] if parent else []
        clock = self._next_clock()
        commit = Commit(tree_id, parents, clock, message.strip())
        commit_id = self.store.write_commit(commit)
        self._set_ref(self.head_ref(), commit_id)
        return commit_id

    def status(self) -> dict[str, list[str]]:
        """Compare working tree vs index vs HEAD, by content hash."""
        index = self.load_index()
        head_flat = self._head_tree_flat()
        working = self._list_working_files()
        staged, unstaged, untracked = [], [], []
        for rel in working:
            blob_id = object_id(BLOB, (self.root / rel).read_bytes())
            if rel not in index:
                untracked.append(rel)
            elif index[rel]["sha"] != blob_id:
                unstaged.append(rel)
        for rel, entry in sorted(index.items()):
            if head_flat.get(rel) != entry["sha"]:
                staged.append(rel)
            if rel not in working:
                unstaged.append(rel)
        return {
            "staged": sorted(staged),
            "unstaged": sorted(set(unstaged)),
            "untracked": sorted(untracked),
        }

    def log(self) -> list[tuple[str, Commit]]:
        """First-parent history from HEAD, newest first."""
        entries: list[tuple[str, Commit]] = []
        current = self.head_commit_id()
        while current is not None:
            commit = self.store.read_commit(current)
            entries.append((current, commit))
            current = commit.parents[0] if commit.parents else None
        return entries

    def branch(self, name: str) -> str:
        """Create a branch at the current HEAD commit."""
        if "/" in name or name in (".", "..") or not name:
            raise RepoError(f"invalid branch name: {name!r}")
        ref = f"refs/heads/{name}"
        if (self.dir / ref).is_file():
            raise RepoError(f"branch {name!r} already exists")
        head = self.head_commit_id()
        if head is None:
            raise RepoError("cannot branch before the first commit")
        self._set_ref(ref, head)
        return head

    def checkout(self, target: str) -> str:
        """Switch to a branch, or detach at a commit id (prefix allowed)."""
        branch_ref = f"refs/heads/{target}"
        if (self.dir / branch_ref).is_file():
            commit_id = (self.dir / branch_ref).read_text(
                encoding="utf-8"
            ).strip()
            detached = False
        else:
            commit_id = self._resolve_prefix(target)
            detached = True
        old_flat = self._head_tree_flat()
        new_flat = self._flatten_tree(self.store.read_commit(commit_id).tree)
        self._apply_tree_change(old_flat, new_flat)
        self.save_index(
            {p: {"sha": s, "mode": FILE_MODE} for p, s in sorted(new_flat.items())}
        )
        if detached:
            (self.dir / "HEAD").write_text(commit_id + "\n", encoding="utf-8")
        else:
            (self.dir / "HEAD").write_text(f"ref: {branch_ref}\n", encoding="utf-8")
        return commit_id

    def _resolve_prefix(self, prefix: str) -> str:
        matches = [i for i in self.store.all_ids() if i.startswith(prefix)]
        if not matches:
            raise RepoError(f"no commit matches {prefix!r}")
        commits = [i for i in matches if self._is_commit(i)]
        if len(commits) != 1:
            raise RepoError(f"ambiguous commit prefix {prefix!r}: {commits}")
        return commits[0]

    def _is_commit(self, obj_id: str) -> bool:
        try:
            return self.store.read(obj_id)[0] == COMMIT
        except ObjectError:
            return False

    def _apply_tree_change(
        self, old_flat: dict[str, str], new_flat: dict[str, str]
    ) -> None:
        for rel in sorted(set(old_flat) - set(new_flat)):
            (self.root / rel).unlink(missing_ok=True)
        for rel, sha in sorted(new_flat.items()):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.store.read_blob(sha))
        # Prune directories left empty by deletions.
        for parent in sorted(
            {str((self.root / r).parent) for r in old_flat},
            reverse=True,
        ):
            try:
                Path(parent).rmdir()
            except OSError:
                pass

    # -- diff ------------------------------------------------------------

    def diff_files(
        self, left: dict[str, bytes], right: dict[str, bytes]
    ) -> dict[str, list[tuple[str, str]]]:
        """Line diffs for every path whose bytes differ between two snapshots."""
        out: dict[str, list[tuple[str, str]]] = {}
        for path in sorted(set(left) | set(right)):
            if left.get(path) == right.get(path):
                continue
            try:
                a = left[path].decode("utf-8").splitlines() if path in left else []
                b = (
                    right[path].decode("utf-8").splitlines() if path in right else []
                )
            except UnicodeDecodeError:
                out[path] = [(" ", "(binary file -- content differs)")]
                continue
            out[path] = line_diff(a, b)
        return out

    def diff_commits(
        self, left_id: str | None, right_id: str | None
    ) -> dict[str, list[tuple[str, str]]]:
        """Diff two commits (``None`` means the empty tree)."""
        left = (
            self._snapshot_of(left_id)
            if left_id is not None
            else {}
        )
        right = (
            self._snapshot_of(right_id)
            if right_id is not None
            else {}
        )
        return self.diff_files(left, right)

    def _snapshot_of(self, commit_id: str) -> dict[str, bytes]:
        commit = self.store.read_commit(commit_id)
        flat = self._flatten_tree(commit.tree)
        return {p: self.store.read_blob(s) for p, s in flat.items()}

    # -- integrity ---------------------------------------------------------

    def fsck(self) -> list[str]:
        """Re-hash every object; check every reference resolves.

        Returns a list of problem descriptions; empty means clean.
        A deliberately corrupted object is reported here, never hidden.
        """
        problems: list[str] = []
        for obj_id in self.store.all_ids():
            try:
                obj_type, payload = self.store.read(obj_id)
            except ObjectError as exc:
                problems.append(f"corrupt object {obj_id}: {exc}")
                continue
            if obj_type == TREE:
                try:
                    entries = self.store.read_tree(obj_id)
                except ObjectError as exc:
                    problems.append(f"corrupt tree {obj_id}: {exc}")
                    continue
                for _, _, child in entries:
                    if not self.store.exists(child):
                        problems.append(
                            f"tree {obj_id} references missing object {child}"
                        )
            elif obj_type == COMMIT:
                try:
                    commit = self.store.read_commit(obj_id)
                except ObjectError as exc:
                    problems.append(f"corrupt commit {obj_id}: {exc}")
                    continue
                if not self.store.exists(commit.tree):
                    problems.append(
                        f"commit {obj_id} references missing tree {commit.tree}"
                    )
                for parent in commit.parents:
                    if not self.store.exists(parent):
                        problems.append(
                            f"commit {obj_id} references missing parent {parent}"
                        )
        for ref in ["HEAD"] + [
            f"refs/heads/{b}" for b in self.branch_names()
        ]:
            path = self.dir / ref
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8").strip()
            if text.startswith("ref: "):
                target = self.dir / text[len("ref: "):]
                if not target.is_file():
                    problems.append(f"{ref} points at missing ref {text}")
            elif not self.store.exists(text):
                problems.append(f"{ref} points at missing object {text}")
        return problems
