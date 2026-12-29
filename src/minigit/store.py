"""Loose object storage under ``.minigit/objects/``.

Objects live at ``objects/<first 2 hex chars>/<remaining 38>``,
zlib-compressed, exactly like Git's loose objects.  Reading an object
recomputes its id from its bytes, so a corrupted file is detected on
read rather than trusted -- :func:`Repo.fsck` leans on this.
"""

from __future__ import annotations

from pathlib import Path

from .objects import (
    BLOB,
    COMMIT,
    TREE,
    Commit,
    ObjectError,
    decode_object,
    decode_tree,
    encode_object,
    encode_tree,
    object_id,
)


class Store:
    """A content-addressed store rooted at a ``.minigit`` directory."""

    def __init__(self, minigit_dir: Path) -> None:
        self.dir = minigit_dir
        self.objects_dir = minigit_dir / "objects"

    def path_for(self, obj_id: str) -> Path:
        return self.objects_dir / obj_id[:2] / obj_id[2:]

    def exists(self, obj_id: str) -> bool:
        return self.path_for(obj_id).is_file()

    def write_blob(self, data: bytes) -> str:
        obj_id = object_id(BLOB, data)
        self._write(obj_id, encode_object(BLOB, data))
        return obj_id

    def write_tree(self, entries: list[tuple[str, str, str]]) -> str:
        payload = encode_tree(entries)
        obj_id = object_id(TREE, payload)
        self._write(obj_id, encode_object(TREE, payload))
        return obj_id

    def write_commit(self, commit: Commit) -> str:
        payload = commit.payload()
        obj_id = object_id(COMMIT, payload)
        self._write(obj_id, encode_object(COMMIT, payload))
        return obj_id

    def _write(self, obj_id: str, raw: bytes) -> None:
        path = self.path_for(obj_id)
        if path.is_file():
            return  # content-addressed: identical bytes already stored
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def read(self, obj_id: str) -> tuple[str, bytes]:
        """Return ``(type, payload)``; the id is recomputed and checked."""
        path = self.path_for(obj_id)
        if not path.is_file():
            raise ObjectError(f"object {obj_id} does not exist")
        obj_type, payload = decode_object(path.read_bytes())
        if object_id(obj_type, payload) != obj_id:
            raise ObjectError(
                f"object {obj_id} is corrupt: its bytes hash to "
                f"{object_id(obj_type, payload)}"
            )
        return obj_type, payload

    def read_blob(self, obj_id: str) -> bytes:
        obj_type, payload = self.read(obj_id)
        if obj_type != BLOB:
            raise ObjectError(f"object {obj_id} is a {obj_type}, not a blob")
        return payload

    def read_tree(self, obj_id: str) -> list[tuple[str, str, str]]:
        obj_type, payload = self.read(obj_id)
        if obj_type != TREE:
            raise ObjectError(f"object {obj_id} is a {obj_type}, not a tree")
        return decode_tree(payload)

    def read_commit(self, obj_id: str) -> Commit:
        obj_type, payload = self.read(obj_id)
        if obj_type != COMMIT:
            raise ObjectError(f"object {obj_id} is a {obj_type}, not a commit")
        return Commit.parse(payload)

    def all_ids(self) -> list[str]:
        """Every stored object id, sorted -- the fsck inventory."""
        ids: list[str] = []
        if not self.objects_dir.is_dir():
            return ids
        for fanout in sorted(self.objects_dir.iterdir()):
            if not fanout.is_dir() or len(fanout.name) != 2:
                continue
            for leaf in sorted(fanout.iterdir()):
                if leaf.is_file():
                    ids.append(fanout.name + leaf.name)
        return sorted(ids)
