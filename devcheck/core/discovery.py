"""Unified file discovery and canonical extension registries."""

from fnmatch import fnmatch
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Set, Tuple
from ..gitignore import GitIgnoreFilter

PYTHON_EXTS: Tuple[str, ...] = (".py",)
WEB_TEMPLATE_EXTS: Tuple[str, ...] = (".vue", ".html", ".tsx", ".jsx", ".svelte")
WEB_SCRIPT_EXTS: Tuple[str, ...] = (".vue", ".ts", ".js", ".tsx", ".jsx", ".mjs", ".cjs")
WEB_STYLE_EXTS: Tuple[str, ...] = (".css", ".scss", ".sass", ".less", ".vue")
WEB_ALL_EXTS: Tuple[str, ...] = (".vue", ".ts", ".js", ".tsx", ".jsx", ".mjs", ".cjs", ".css", ".scss", ".sass", ".less", ".svelte", ".html")
HARDCODED_SCAN_EXTS: Tuple[str, ...] = (".py", ".vue", ".ts", ".js", ".tsx", ".jsx", ".mjs", ".cjs", ".json", ".env.example", ".md")


def _matches_any_pattern(rel_path: str, patterns: Sequence[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    parts = norm.split("/")
    for pattern in patterns:
        pat = pattern.replace("\\", "/").lstrip("./")
        if not pat:
            continue
        if norm == pat or fnmatch(norm, pat) or any(fnmatch(part, pat) for part in parts):
            return True
    return False


def discover_files(
    target_dirs: Optional[Sequence[str]] = None,
    extensions: Optional[Iterable[str]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    exclude_dirs: Sequence[str] = (),
    exclude_files: Sequence[str] = (),
    default_candidates: Sequence[str] = ("backend", "frontend/src", "src", "app"),
) -> List[Path]:
    """Discover unique files matching extensions while respecting .gitignore and config exclusions."""
    root = (root_dir or Path.cwd()).resolve()
    if ignore_filter is None:
        ignore_filter = GitIgnoreFilter(root)

    ext_set: Optional[Set[str]] = {e.lower() for e in extensions} if extensions is not None else None

    if not target_dirs:
        candidates = [root / c for c in default_candidates]
        targets = [str(c) for c in candidates if c.exists()] or [str(root)]
    else:
        targets = list(target_dirs)

    found: List[Path] = []
    seen: Set[Path] = set()

    for target in targets:
        path = Path(target)
        if not path.is_absolute():
            path = root / path
        if not path.exists():
            continue

        candidates_iter = [path] if path.is_file() else sorted(path.glob("**/*"))
        for filepath in candidates_iter:
            resolved = filepath.resolve()
            if resolved in seen or filepath.is_dir():
                continue
            if ignore_filter.is_ignored(filepath):
                continue

            if ext_set is not None:
                name_lower = filepath.name.lower()
                suffix_lower = filepath.suffix.lower()
                if suffix_lower not in ext_set and not any(name_lower.endswith(e) for e in ext_set):
                    continue

            try:
                rel_path = str(resolved.relative_to(root))
            except ValueError:
                rel_path = str(resolved)

            if exclude_dirs and _matches_any_pattern(rel_path, exclude_dirs):
                continue
            if exclude_files and _matches_any_pattern(rel_path, exclude_files):
                continue

            seen.add(resolved)
            found.append(resolved)

    return found


def to_relative_path(filepath: Path, root_dir: Path) -> str:
    """Return POSIX relative path when inside root_dir, otherwise absolute path."""
    resolved = filepath.resolve()
    root = root_dir.resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError:
        return resolved.as_posix()
