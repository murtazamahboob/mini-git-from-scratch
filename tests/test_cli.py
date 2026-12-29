"""End-to-end CLI tests: run ``python -m minigit`` in a temp directory."""

import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture()
def run_cli(tmp_path):
    src = Path(__file__).resolve().parents[1] / "src"

    def _run(*args, cwd=None):
        env = {"PYTHONPATH": str(src)}
        result = subprocess.run(
            [sys.executable, "-m", "minigit", *args],
            cwd=cwd or tmp_path,
            capture_output=True,
            text=True,
            env={**__import__("os").environ, **env},
        )
        return result

    return _run


def _story(run_cli, tmp_path):
    assert run_cli("init").returncode == 0
    (tmp_path / "notes.txt").write_text("line one\nline two\n")
    assert run_cli("add", "notes.txt").returncode == 0
    result = run_cli("commit", "-m", "first notes")
    assert result.returncode == 0
    assert "first notes" in result.stdout
    return result


def test_full_story_end_to_end(run_cli, tmp_path):
    _story(run_cli, tmp_path)
    log = run_cli("log")
    assert log.returncode == 0
    assert "first notes" in log.stdout
    assert "clock 0" in log.stdout
    status = run_cli("status")
    assert status.returncode == 0
    assert "staged (0)" in status.stdout
    (tmp_path / "notes.txt").write_text("line one\nline two\nline three\n")
    assert run_cli("add", "notes.txt").returncode == 0
    assert run_cli("commit", "-m", "add a line").returncode == 0
    diff = run_cli("diff")
    assert diff.returncode == 0
    assert "+line three" in diff.stdout
    fsck = run_cli("fsck")
    assert fsck.returncode == 0
    assert "fsck clean" in fsck.stdout


def test_branch_checkout_via_cli(run_cli, tmp_path):
    _story(run_cli, tmp_path)
    assert run_cli("branch", "dev").returncode == 0
    assert run_cli("checkout", "dev").returncode == 0
    branches = run_cli("branch")
    assert "* dev" in branches.stdout
    assert "main" in branches.stdout
    (tmp_path / "notes.txt").write_text("dev version\n")
    assert run_cli("add", "notes.txt").returncode == 0
    assert run_cli("commit", "-m", "dev change").returncode == 0
    assert run_cli("checkout", "main").returncode == 0
    assert (tmp_path / "notes.txt").read_text() == "line one\nline two\n"


def test_cli_errors_are_exit_1(run_cli, tmp_path):
    outside = run_cli("status", cwd=tmp_path)
    assert outside.returncode == 1
    assert "not a MiniGit repository" in outside.stderr
    _story(run_cli, tmp_path)
    assert run_cli("checkout", "no-such-branch").returncode == 1
    assert run_cli("commit", "-m", "nothing staged").returncode == 1
    assert run_cli("add", "ghost.txt").returncode == 1


def test_cli_fsck_reports_corruption(run_cli, tmp_path):
    _story(run_cli, tmp_path)
    objects = list((tmp_path / ".minigit" / "objects").rglob("*"))
    blob_file = [p for p in objects if p.is_file()][0]
    raw = bytearray(blob_file.read_bytes())
    raw[-1] ^= 0xFF
    blob_file.write_bytes(bytes(raw))
    result = run_cli("fsck")
    assert result.returncode == 2
    assert "corrupt" in result.stdout.lower()


def test_cli_init_twice_fails(run_cli, tmp_path):
    assert run_cli("init").returncode == 0
    assert run_cli("init").returncode == 1
