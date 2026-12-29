# Mini Git from Scratch

A version-control system built from scratch in pure Python (standard
library only) — no real Git involved. It versions a directory of
fictional text files with content-addressed objects, a staging index,
branches, checkout, line diffs and an integrity checker, all in
Git's own on-disk shape.

## What it does

- **Content-addressed object store** — blob/tree/commit objects in
  Git's `"<type> <size>\0<payload>"` format, SHA-1 ids, zlib-compressed
  loose objects under `.minigit/objects/xx/yyyy...`. Reading an object
  recomputes its id, so corruption is detected, never trusted.
- **Porcelain commands** — `init`, `add` (staging index), `commit`,
  `status` (working tree vs index vs HEAD, by content hash),
  `log`, `branch` / `checkout`, and `diff`.
- **Line diffs from scratch** — a hand-written longest-common-
  subsequence diff (no `difflib`, no external library), verified
  against an independent recursive LCS oracle on seeded files.
- **Integrity verification** — `fsck` re-hashes every object and
  checks that every tree entry, commit parent and ref resolves. A
  deliberately corrupted object is reported, never silently accepted.
- **Deterministic history** — commit ids come from a logical clock
  (a step counter), never wall time, so the same commands on the
  same files always produce the same commit ids.

## Quickstart

```bash
pip install .
minigit init
minigit add README.md src/
minigit commit -m "Initial fictional project"
minigit log
minigit branch experiment
minigit checkout experiment
minigit diff            # latest commit vs its parent
minigit fsck            # verify every object
```

`python -m minigit` works the same way.

## Demo

`python examples/demo.py` runs the full story on a fictional project
in a temporary directory (output is identical on every run):

```text
commit 1: 4bbf7b3  clock 0  (4 files)
commit 2: 1183a81  clock 1  (main.py changed)
commit 3: bed8de5  clock 2  (on branch experiment)
back on main at 1183a81; util.py is the original again:
  def add(a, b):

log (main):
  1183a81  clock 1  Greet the world properly
  4bbf7b3  clock 0  Initial fictional project

diff commit 1 -> commit 2:
--- src/main.py
 def greet():
-    return 'hello'
+    return 'hello, world'

fsck before corruption: clean
objects stored: 16
fsck after corrupting the README blob:
  corrupt object 445a3704abcf0cdf5b02d48bd8da99a8dd479c19: object is not valid zlib data: Error -3 while decompressing data: incorrect data check
fsck after restoring it: clean
status: {'staged': [], 'unstaged': [], 'untracked': []}
```

`python examples/benchmark.py` versions 60 fictional docs over
5 commits and reports deterministic counts (no timings, so the
output is reproducible):

```text
MiniGit benchmark (deterministic counts, no timings)
  files versioned:        60
  commits:                5
  objects stored:         100
  stored bytes (zlib):    12479
  files changed first->last: 16
  lines added / removed:  +16 / -0
  fsck problems:          0
  HEAD identical across two independent builds: True
  HEAD: 2ee1f47
```

## Tests

```bash
pip install -r requirements.txt   # pytest only; the runtime is stdlib-only
python -m pytest
```

43 tests, all passing, verified twice in fresh virtualenvs installed
from `requirements.txt` only (demo + benchmark byte-identical across
both runs, no date/time code in `src/`, `tests/` or `examples/`,
`minigit` console script and `python -m minigit` verified,
`py_compile` clean). Three real bugs were caught and fixed during
the build by the tests: checkout restored nothing when a branch was
created but never checked out (test bug — the commit had landed on
`main`); plain `minigit diff` compared HEAD with itself; and an
empty commit was accepted when the staged tree matched HEAD.

## Honest caveats

This is a teaching subset of Git, not a replacement for it:

- Single-parent (linear) history only — no merges, no rebase.
- No packfiles, no remotes, no push/pull/fetch.
- No staging of deletions (deleting a file shows as unstaged; use
  checkout to restore it).
- Text diffs only — binary files are reported as differing, not diffed.
- The LCS diff is O(n·m), so it is for small files, not megabyte ones.
- SHA-1 is used because Git's object format uses it, not because it
  is a good choice for new systems.
