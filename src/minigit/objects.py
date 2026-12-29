"""Content-addressed objects for MiniGit.

MiniGit stores three object types, in Git's own on-disk shape:
``"<type> <size>\\0<payload>"``, identified by the SHA-1 of that
byte string and zlib-compressed as a loose object.  This module only
knows how to serialise, parse and identify objects; where they live
on disk is :mod:`minigit.store`'s job.

Object formats
--------------
blob   -- raw file bytes, no interpretation.
tree   -- one entry per line-free record: ``"<mode> <name>\\0"`` followed
          by the 20 raw bytes of the child object's SHA-1.  Entries are
          sorted by name, so a tree's id is a pure function of its content.
commit -- text header lines, a blank line, then the message::

             tree <sha>
             parent <sha>      (zero or more, first-parent history)
             clock <n>         (logical clock, never wall time)

             <message>

The logical clock is a step counter stored in the repository: every
commit takes the next integer, so two repositories built from the
same files in the same order have byte-identical histories.
"""

from __future__ import annotations

import hashlib
import zlib

BLOB = "blob"
TREE = "tree"
COMMIT = "commit"

# SHA-1 of the empty blob ("blob 0\\0") -- the well-known empty-file id.
EMPTY_BLOB_ID = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"


class ObjectError(ValueError):
    """Raised when an object's bytes do not parse or do not match its id."""


def object_id(obj_type: str, payload: bytes) -> str:
    """SHA-1 id of an object: sha1("<type> <size>\\0" + payload)."""
    header = f"{obj_type} {len(payload)}\0".encode("ascii")
    return hashlib.sha1(header + payload).hexdigest()


def encode_object(obj_type: str, payload: bytes) -> bytes:
    """Serialise + zlib-compress an object for loose storage."""
    header = f"{obj_type} {len(payload)}\0".encode("ascii")
    return zlib.compress(header + payload)


def decode_object(raw: bytes) -> tuple[str, bytes]:
    """Decompress a loose object and split it into (type, payload).

    Raises :class:`ObjectError` on bad compression, a missing header
    separator, or a payload whose length disagrees with its header.
    """
    try:
        data = zlib.decompress(raw)
    except zlib.error as exc:
        raise ObjectError(f"object is not valid zlib data: {exc}") from exc
    nul = data.find(b"\0")
    if nul == -1:
        raise ObjectError("object has no header terminator")
    try:
        header = data[:nul].decode("ascii")
        obj_type, size = header.split(" ")
        size = int(size)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ObjectError(f"object has a malformed header: {header!r}") from exc
    payload = data[nul + 1 :]
    if len(payload) != size:
        raise ObjectError(
            f"object header promises {size} payload bytes, found {len(payload)}"
        )
    if obj_type not in (BLOB, TREE, COMMIT):
        raise ObjectError(f"unknown object type: {obj_type!r}")
    return obj_type, payload


def encode_tree(entries: list[tuple[str, str, str]]) -> bytes:
    """Serialise tree entries ``(mode, name, sha-hex)`` in name order."""
    out = bytearray()
    for mode, name, sha in sorted(entries, key=lambda e: e[1]):
        if len(sha) != 40:
            raise ObjectError(f"tree entry {name!r} has a short sha: {sha!r}")
        out += f"{mode} {name}\0".encode("utf-8")
        out += bytes.fromhex(sha)
    return bytes(out)


def decode_tree(payload: bytes) -> list[tuple[str, str, str]]:
    """Parse a tree payload back into ``(mode, name, sha-hex)`` entries."""
    entries: list[tuple[str, str, str]] = []
    i = 0
    while i < len(payload):
        nul = payload.find(b"\0", i)
        if nul == -1:
            raise ObjectError("tree entry has no name terminator")
        try:
            mode, name = payload[i:nul].decode("utf-8").split(" ", 1)
        except (UnicodeDecodeError, ValueError) as exc:
            raise ObjectError("tree entry has a malformed mode/name") from exc
        if nul + 21 > len(payload):
            raise ObjectError(f"tree entry {name!r} is truncated")
        sha = payload[nul + 1 : nul + 21].hex()
        entries.append((mode, name, sha))
        i = nul + 21
    return entries


class Commit:
    """A parsed commit object: tree, parents, logical clock, message."""

    def __init__(
        self,
        tree: str,
        parents: list[str],
        clock: int,
        message: str,
    ) -> None:
        self.tree = tree
        self.parents = list(parents)
        self.clock = clock
        self.message = message

    def payload(self) -> bytes:
        lines = [f"tree {self.tree}"]
        lines += [f"parent {p}" for p in self.parents]
        lines.append(f"clock {self.clock}")
        return ("\n".join(lines) + "\n\n" + self.message).encode("utf-8")

    @classmethod
    def parse(cls, payload: bytes) -> "Commit":
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ObjectError("commit payload is not UTF-8") from exc
        header, sep, message = text.partition("\n\n")
        if not sep:
            raise ObjectError("commit has no blank line before its message")
        tree: str | None = None
        parents: list[str] = []
        clock: int | None = None
        for line in header.split("\n"):
            kind, _, value = line.partition(" ")
            if kind == "tree":
                tree = value
            elif kind == "parent":
                parents.append(value)
            elif kind == "clock":
                try:
                    clock = int(value)
                except ValueError as exc:
                    raise ObjectError(f"commit has a bad clock: {value!r}") from exc
            else:
                raise ObjectError(f"commit has an unknown header: {kind!r}")
        if tree is None or clock is None:
            raise ObjectError("commit is missing its tree or clock header")
        return cls(tree, parents, clock, message)

    def id(self) -> str:
        return object_id(COMMIT, self.payload())
