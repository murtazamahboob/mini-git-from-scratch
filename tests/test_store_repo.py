"""Tests for the store and the repository: the full versioning story."""

import pytest

from minigit.objects import BLOB, ObjectError, object_id
from minigit.repo import Repo, RepoError, find_repo
from minigit.store import Store

FILES_V1 = {
    "README.md": b"# Fictional Notes\n\nA tiny demo project.\n",
    "src/main.py": b"def greet():\n    return 'hello'\n",
    "src/util.py": b"def add(a, b):\n    return a + b\n",
}


def _seed_repo(tmp_path, files=FILES_V1):
    repo = Repo.init(tmp_path)
    for rel, data in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    repo.add(sorted(files))
    return repo


def test_store_blob_round_trip_and_missing(tmp_path):
    store = Store(tmp_path)
    blob_id = store.write_blob(b"some bytes")
    assert store.read_blob(blob_id) == b"some bytes"
    assert store.exists(blob_id)
    with pytest.raises(ObjectError):
        store.read_blob("0" * 40)


def test_store_detects_corrupted_object(tmp_path):
    store = Store(tmp_path)
    blob_id = store.write_blob(b"precious data")
    path = store.path_for(blob_id)
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 0xFF
    path.write_bytes(bytes(raw))
    with pytest.raises(ObjectError):
        store.read_blob(blob_id)


def test_store_write_is_idempotent(tmp_path):
    store = Store(tmp_path)
    first = store.write_blob(b"same")
    second = store.write_blob(b"same")
    assert first == second
    assert len(store.all_ids()) == 1


def test_init_creates_layout_and_double_init_fails(tmp_path):
    repo = Repo.init(tmp_path)
    assert (tmp_path / ".minigit" / "HEAD").exists()
    assert (tmp_path / ".minigit" / "clock").read_text() == "0"
    assert repo.head_commit_id() is None
    with pytest.raises(RepoError):
        Repo.init(tmp_path)


def test_find_repo_walks_up(tmp_path):
    Repo.init(tmp_path)
    nested = tmp_path / "src" / "deep"
    nested.mkdir(parents=True)
    assert find_repo(nested) == tmp_path
    with pytest.raises(RepoError):
        find_repo(tmp_path.parent)


def test_commit_round_trip_restores_exact_bytes(tmp_path):
    repo = _seed_repo(tmp_path)
    commit_id = repo.commit("first commit")
    for rel, data in FILES_V1.items():
        assert (tmp_path / rel).read_bytes() == data
    log = repo.log()
    assert len(log) == 1
    assert log[0][0] == commit_id
    assert log[0][1].message == "first commit"
    assert log[0][1].clock == 0


def test_deterministic_history_across_two_repos(tmp_path):
    repo_a = _seed_repo(tmp_path / "a")
    repo_b = _seed_repo(tmp_path / "b")
    assert repo_a.commit("first") == repo_b.commit("first")
    (tmp_path / "a" / "src" / "main.py").write_bytes(b"changed\n")
    (tmp_path / "b" / "src" / "main.py").write_bytes(b"changed\n")
    repo_a.add(["src/main.py"])
    repo_b.add(["src/main.py"])
    assert repo_a.commit("second") == repo_b.commit("second")


def test_second_commit_and_log_order(tmp_path):
    repo = _seed_repo(tmp_path)
    first = repo.commit("first")
    (tmp_path / "src" / "main.py").write_bytes(b"def greet():\n    return 'hi'\n")
    repo.add(["src/main.py"])
    second = repo.commit("second")
    entries = repo.log()
    assert [c for c, _ in entries] == [second, first]
    assert entries[0][1].parents == [first]
    assert entries[0][1].clock == 1


def test_status_categories(tmp_path):
    repo = _seed_repo(tmp_path)
    repo.commit("first")
    (tmp_path / "src" / "main.py").write_bytes(b"edited\n")
    (tmp_path / "untracked.txt").write_text("new file\n")
    state = repo.status()
    assert state["unstaged"] == ["src/main.py"]
    assert state["untracked"] == ["untracked.txt"]
    assert state["staged"] == []
    repo.add(["src/main.py"])
    state = repo.status()
    assert state["staged"] == ["src/main.py"]
    assert state["unstaged"] == []


def test_status_reports_deleted_file(tmp_path):
    repo = _seed_repo(tmp_path)
    repo.commit("first")
    (tmp_path / "src" / "util.py").unlink()
    assert repo.status()["unstaged"] == ["src/util.py"]


def test_empty_message_and_empty_index_rejected(tmp_path):
    repo = Repo.init(tmp_path)
    with pytest.raises(RepoError):
        repo.commit("  ")
    (tmp_path / "a.txt").write_text("x\n")
    with pytest.raises(RepoError):
        repo.commit("no staged files")
    with pytest.raises(RepoError):
        repo.add(["does-not-exist.txt"])


def test_branch_and_checkout_restore_exact_bytes(tmp_path):
    repo = _seed_repo(tmp_path)
    first = repo.commit("first")
    repo.branch("feature")
    repo.checkout("feature")
    (tmp_path / "src" / "main.py").write_bytes(b"feature work\n")
    repo.add(["src/main.py"])
    repo.commit("feature work")
    assert (tmp_path / "src" / "main.py").read_bytes() == b"feature work\n"
    repo.checkout("main")
    assert (tmp_path / "src" / "main.py").read_bytes() == FILES_V1["src/main.py"]
    repo.checkout("feature")
    assert (tmp_path / "src" / "main.py").read_bytes() == b"feature work\n"
    repo.checkout(first[:7])
    assert (tmp_path / "src" / "main.py").read_bytes() == FILES_V1["src/main.py"]
    with pytest.raises(RepoError):
        repo.commit("cannot commit while detached")


def test_checkout_leaves_untracked_files_alone(tmp_path):
    repo = _seed_repo(tmp_path)
    repo.commit("first")
    (tmp_path / "scratch.txt").write_text("do not touch\n")
    repo.branch("other")
    repo.checkout("other")
    assert (tmp_path / "scratch.txt").read_text() == "do not touch\n"


def test_checkout_removes_files_absent_from_target(tmp_path):
    repo = _seed_repo(tmp_path)
    repo.commit("first")
    (tmp_path / "extra.txt").write_text("only on main\n")
    repo.add(["extra.txt"])
    repo.commit("add extra")
    repo.branch("plain")
    repo.checkout("plain")
    (tmp_path / "extra.txt").unlink()
    # Checkout the first commit: extra.txt is tracked there in neither
    # tree, so it must disappear from the working tree.
    repo.checkout(repo.log()[-1][0])
    assert not (tmp_path / "extra.txt").exists()


def test_branch_errors(tmp_path):
    repo = Repo.init(tmp_path)
    with pytest.raises(RepoError):
        repo.branch("x")  # no commits yet
    for rel, data in FILES_V1.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    repo.add(sorted(FILES_V1))
    repo.commit("first")
    repo.branch("dev")
    with pytest.raises(RepoError):
        repo.branch("dev")
    with pytest.raises(RepoError):
        repo.branch("bad/name")


def test_diff_between_commits(tmp_path):
    repo = _seed_repo(tmp_path)
    first = repo.commit("first")
    (tmp_path / "src" / "main.py").write_bytes(
        b"def greet():\n    return 'hi there'\n"
    )
    repo.add(["src/main.py"])
    second = repo.commit("second")
    diffs = repo.diff_commits(first, second)
    assert list(diffs) == ["src/main.py"]
    markers = [m for m, _ in diffs["src/main.py"]]
    assert markers.count("+") == 1 and markers.count("-") == 1
    assert repo.diff_commits(first, first) == {}


def test_fsck_clean_then_flags_corruption(tmp_path):
    repo = _seed_repo(tmp_path)
    repo.commit("first")
    assert repo.fsck() == []
    blob_id = object_id(BLOB, FILES_V1["README.md"])
    path = repo.store.path_for(blob_id)
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 0xFF
    path.write_bytes(bytes(raw))
    problems = repo.fsck()
    assert problems, "fsck should report the corrupted blob"
    assert any(blob_id in p for p in problems)


def test_fsck_flags_dangling_reference(tmp_path):
    repo = _seed_repo(tmp_path)
    commit_id = repo.commit("first")
    tree_id = repo.store.read_commit(commit_id).tree
    (repo.store.path_for(tree_id)).unlink()
    problems = repo.fsck()
    assert any("missing tree" in p for p in problems)
