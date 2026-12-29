"""Tests for the object layer: ids, serialisation and corruption checks."""

import hashlib
import zlib

import pytest

from minigit.objects import (
    BLOB,
    COMMIT,
    EMPTY_BLOB_ID,
    TREE,
    Commit,
    ObjectError,
    decode_object,
    decode_tree,
    encode_object,
    encode_tree,
    object_id,
)


def test_empty_blob_id_matches_git():
    assert object_id(BLOB, b"") == EMPTY_BLOB_ID
    assert EMPTY_BLOB_ID == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"


def test_object_id_matches_independent_sha1():
    payload = b"hello world\n"
    expected = hashlib.sha1(b"blob 12\0" + payload).hexdigest()
    assert object_id(BLOB, payload) == expected


def test_encode_decode_round_trip_all_types():
    for obj_type, payload in (
        (BLOB, b"file bytes\x00with nul"),
        (TREE, encode_tree([("100644", "a.txt", "a" * 40)])),
        (COMMIT, Commit("b" * 40, [], 0, "first").payload()),
    ):
        assert decode_object(encode_object(obj_type, payload)) == (obj_type, payload)


def test_decode_rejects_bad_zlib():
    with pytest.raises(ObjectError):
        decode_object(b"not zlib at all")


def test_decode_rejects_wrong_size_header():
    raw = zlib.compress(b"blob 99\0short")
    with pytest.raises(ObjectError):
        decode_object(raw)


def test_decode_rejects_unknown_type():
    raw = zlib.compress(b"weird 3\0abc")
    with pytest.raises(ObjectError):
        decode_object(raw)


def test_tree_entries_sorted_by_name_on_encode():
    entries = [("100644", "z.txt", "c" * 40), ("100644", "a.txt", "d" * 40)]
    decoded = decode_tree(encode_tree(entries))
    assert [name for _, name, _ in decoded] == ["a.txt", "z.txt"]


def test_tree_decode_rejects_truncated_sha():
    payload = b"100644 a.txt\0" + b"\x00" * 10
    with pytest.raises(ObjectError):
        decode_tree(payload)


def test_commit_parse_round_trip():
    commit = Commit("a" * 40, ["b" * 40, "c" * 40], 3, "multi\nline message")
    parsed = Commit.parse(commit.payload())
    assert parsed.tree == "a" * 40
    assert parsed.parents == ["b" * 40, "c" * 40]
    assert parsed.clock == 3
    assert parsed.message == "multi\nline message"
    assert parsed.id() == commit.id()


def test_commit_parse_rejects_missing_tree():
    with pytest.raises(ObjectError):
        Commit.parse(b"clock 0\n\nmsg")


def test_commit_parse_rejects_missing_clock():
    with pytest.raises(ObjectError):
        Commit.parse(b"tree " + b"a" * 40 + b"\n\nmsg")


def test_commit_parse_rejects_bad_clock():
    with pytest.raises(ObjectError):
        Commit.parse(b"tree " + b"a" * 40 + b"\nclock soon\n\nmsg")


def test_commit_parse_rejects_missing_blank_line():
    with pytest.raises(ObjectError):
        Commit.parse(b"tree " + b"a" * 40 + b"\nclock 0\nmsg")
