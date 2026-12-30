"""Static import extraction and module resolution for Python files."""

from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Dict, List, Set, Tuple

# Directories that never hold project source we want to analyse.
SKIP_DIRS: Set[str] = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "build",
    "dist",
    "site-packages",
    ".eggs",
    "target",
    "vendor",
}


def should_skip_dir(name: str) -> bool:
    """True for directory names that are never project source."""
    return name in SKIP_DIRS or name.endswith(".egg-info")


def iter_python_files(root: Path) -> List[Path]:
    """Return every ``.py`` file under ``root``, pruning skipped directories."""
    root = Path(root)
    found: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if not should_skip_dir(name))
        for name in sorted(filenames):
            if name.endswith(".py"):
                found.append(Path(dirpath) / name)
    return found


def module_name_for(root: Path, path: Path) -> Tuple[str, bool]:
    """Return ``(dotted module name, is_package)`` for a file inside ``root``."""
    rel = Path(path).relative_to(root)
    parts = list(rel.parts)
    if parts[-1] == "__init__.py":
        parts = parts[:-1]
        is_package = True
    else:
        parts[-1] = parts[-1][:-3]
        is_package = False
    return ".".join(parts), is_package


def extract_imports(source: str, module_name: str, is_package: bool) -> Set[str]:
    """Return candidate absolute module names imported by ``source``.

    The result holds candidates, not confirmed modules: ``from pkg import x``
    adds both ``pkg`` and ``pkg.x``, and the caller keeps whichever exist in
    the repository. Dynamic imports (``importlib``, ``__import__``) are not
    detected.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return set()
    package_parts = module_name.split(".") if module_name else []
    if package_parts and not is_package:
        package_parts = package_parts[:-1]
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base_parts: List[str] = []
            if node.level:
                # Level 1 is the current package, level 2 its parent, etc.
                up = node.level - 1
                if up > len(package_parts):
                    continue
                base_parts = package_parts[: len(package_parts) - up] if up else list(package_parts)
            if node.module:
                base_parts = base_parts + node.module.split(".")
            if not base_parts:
                continue
            base = ".".join(base_parts)
            names.add(base)
            for alias in node.names:
                if alias.name != "*":
                    names.add(base + "." + alias.name)
    return names


def build_module_index(root: Path) -> Dict[str, Path]:
    """Map dotted module names to files for every Python file under ``root``.

    ``src`` layouts are indexed twice: ``src/pkg/mod.py`` is reachable as both
    ``src.pkg.mod`` and ``pkg.mod``.
    """
    root = Path(root)
    index: Dict[str, Path] = {}
    for path in iter_python_files(root):
        module, _ = module_name_for(root, path)
        if not module:
            continue
        index.setdefault(module, path)
        parts = module.split(".")
        if len(parts) > 1 and parts[0] == "src":
            index.setdefault(".".join(parts[1:]), path)
    return index
