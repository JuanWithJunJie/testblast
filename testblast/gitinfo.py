"""Thin wrappers around git for finding the repository root and changed files."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

DEFAULT_BASES: Tuple[str, ...] = ("origin/main", "origin/master", "main", "master")


class GitError(Exception):
    """git is missing or the directory is not in a usable repository."""


def _git(root: Path, *args: str) -> "subprocess.CompletedProcess[str]":
    try:
        return subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        raise GitError("git is not installed; list the changed files explicitly") from None
    except OSError as exc:
        raise GitError("could not run git: {}".format(exc)) from None


def find_repo_root(cwd: Path) -> Path:
    """Return the top-level directory of the git repository containing ``cwd``."""
    result = _git(Path(cwd), "rev-parse", "--show-toplevel")
    if result.returncode != 0 or not result.stdout.strip():
        raise GitError("not inside a git repository; pass the changed files explicitly")
    return Path(result.stdout.strip()).resolve()


def changed_files_from_git(root: Path, base: Optional[str] = None) -> List[str]:
    """Return POSIX paths changed on this branch relative to ``base``.

    Includes commits since the merge base, staged and unstaged edits,
    deletions, and untracked files.
    """
    root = Path(root)
    head = _git(root, "rev-parse", "--verify", "HEAD")
    if head.returncode != 0:
        raise GitError("this repository has no commits yet")
    candidates: Tuple[str, ...] = (base,) if base else DEFAULT_BASES
    ref: Optional[str] = None
    for candidate in candidates:
        check = _git(root, "rev-parse", "--verify", "--quiet", candidate + "^{commit}")
        if check.returncode == 0 and check.stdout.strip():
            ref = candidate
            break
    if ref is None:
        raise GitError(
            "could not find a base branch (tried "
            + ", ".join(candidates)
            + "); pass --base REF"
        )
    merge_base = _git(root, "merge-base", "HEAD", ref)
    compare = merge_base.stdout.strip() if merge_base.returncode == 0 else ""
    if not compare:
        compare = ref
    diff = _git(root, "diff", "--name-only", compare)
    if diff.returncode != 0:
        raise GitError("git diff failed: " + (diff.stderr.strip() or "unknown error"))
    untracked = _git(root, "ls-files", "--others", "--exclude-standard")
    names = set()
    for line in diff.stdout.splitlines():
        line = line.strip()
        if line:
            names.add(line)
    if untracked.returncode == 0:
        for line in untracked.stdout.splitlines():
            line = line.strip()
            if line:
                names.add(line)
    return sorted(names)
