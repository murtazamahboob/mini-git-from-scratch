"""MiniGit: a version-control system from scratch.

Content-addressed blob/tree/commit objects in Git's own on-disk
format, a staging index, branches, checkout, line diffs from a
hand-written LCS, and an ``fsck`` that re-hashes everything.  Standard
library only, fully offline, deterministic -- commit ids come from a
logical clock, never wall time.
"""

from .diff import line_diff
from .objects import Commit, object_id
from .repo import Repo, RepoError, find_repo

__all__ = ["Commit", "Repo", "RepoError", "find_repo", "line_diff", "object_id"]
__version__ = "1.0.0"
