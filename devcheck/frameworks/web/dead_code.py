"""Frontend reference graph and unreferenced component/module detector (warning-only).

Supports Vue (.vue), React (.tsx, .jsx), TypeScript (.ts), and JavaScript (.js, .mjs, .cjs).
Resolves relative imports, barrel index files, and tsconfig/jsconfig path aliases.
"""

import json
import re
from fnmatch import fnmatch
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple
from ...core.discovery import WEB_SCRIPT_EXTS, discover_files, to_relative_path
from ...core.graph import DependencyGraph
from ...gitignore import GitIgnoreFilter
from .react import REACT_ADAPTER
from .vue import VUE_ADAPTER

_IMPORT_SPEC_RE = re.compile(
    r"""(?:import|export)\s+(?:type\s+)?(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]"""
    r"""|\bimport\(\s*['"]([^'"]+)['"]\s*\)""",
    re.MULTILINE,
)

_RESOLVE_EXTS: Tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".vue", ".mjs", ".cjs")
_COMPONENT_EXTS: Set[str] = {".vue", ".tsx", ".jsx"}


def _load_tsconfig_aliases(root_dir: Path) -> Dict[str, List[Path]]:
    """Load path aliases from tsconfig.json / jsconfig.json (e.g. '@/*' -> ['src/*'])."""
    aliases: Dict[str, List[Path]] = {}
    for candidate in (
        root_dir / "tsconfig.json",
        root_dir / "jsconfig.json",
        root_dir / "frontend" / "tsconfig.json",
        root_dir / "frontend" / "jsconfig.json",
    ):
        if not candidate.is_file():
            continue
        try:
            raw = candidate.read_text(encoding="utf-8", errors="ignore")
            # Strip simple JSON line/block comments used in tsconfig files
            raw = re.sub(r"//[^\n]*", "", raw)
            raw = re.sub(r"/\*[\s\S]*?\*/", "", raw)
            data = json.loads(raw)
        except Exception:
            continue

        compiler = data.get("compilerOptions", {})
        base_url = (candidate.parent / compiler.get("baseUrl", ".")).resolve()
        for alias_pat, targets in compiler.get("paths", {}).items():
            prefix = alias_pat.rstrip("*")
            resolved_targets = [
                (base_url / t.rstrip("*")).resolve()
                for t in targets
                if isinstance(t, str)
            ]
            if resolved_targets:
                aliases[prefix] = resolved_targets
    return aliases


def _resolve_candidate(base: Path, file_set: Set[Path]) -> Optional[Path]:
    """Resolve an import target path against known project files."""
    if base.resolve() in file_set:
        return base.resolve()
    for ext in _RESOLVE_EXTS:
        with_ext = base.with_suffix(ext).resolve()
        if with_ext in file_set:
            return with_ext
        # Handle dotted stems like `card.module` -> `card.module.ts`
        appended = Path(str(base) + ext).resolve()
        if appended in file_set:
            return appended
    if base.is_dir():
        for ext in _RESOLVE_EXTS:
            idx = (base / f"index{ext}").resolve()
            if idx in file_set:
                return idx
    return None


def _resolve_specifier(
    specifier: str,
    source_file: Path,
    root_dir: Path,
    file_set: Set[Path],
    aliases: Dict[str, List[Path]],
) -> Optional[Path]:
    """Resolve a module specifier to a local project file, or None if external."""
    if specifier.startswith("."):
        return _resolve_candidate((source_file.parent / specifier).resolve(), file_set)

    for prefix, target_bases in aliases.items():
        if specifier.startswith(prefix):
            rest = specifier[len(prefix):]
            for target_base in target_bases:
                resolved = _resolve_candidate((target_base / rest).resolve(), file_set)
                if resolved:
                    return resolved

    # Conventional fallback for `@/` when tsconfig.json is absent
    if specifier.startswith("@/"):
        rest = specifier[2:]
        for src_root in (root_dir / "src", root_dir / "frontend" / "src"):
            resolved = _resolve_candidate((src_root / rest).resolve(), file_set)
            if resolved:
                return resolved

    return None


def _is_entry_point(rel_path: str, patterns: Sequence[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    name = norm.rsplit("/", 1)[-1]
    for pat in patterns:
        pat_norm = pat.replace("\\", "/").lstrip("./")
        if norm == pat_norm or name == pat_norm or fnmatch(norm, pat_norm) or fnmatch(name, pat_norm):
            return True
    return False


def check_web_dead_code(
    target_dirs: Optional[List[str]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    entry_points: Sequence[str] = (),
    exclude_dirs: Sequence[str] = (),
    exclude_files: Sequence[str] = (),
) -> dict:
    """Detect unreferenced web components and modules as diagnostic warnings."""
    root = (root_dir or Path.cwd()).resolve()
    files = discover_files(
        target_dirs=target_dirs,
        extensions=WEB_SCRIPT_EXTS,
        ignore_filter=ignore_filter,
        root_dir=root,
        exclude_dirs=exclude_dirs,
        exclude_files=exclude_files,
        default_candidates=("frontend/src", "src", "app"),
    )

    if not files:
        return {"total_files": 0, "total_issues": 0, "issues_by_file": {}}

    file_set = {f.resolve() for f in files}
    aliases = _load_tsconfig_aliases(root)
    graph = DependencyGraph()
    rel_map: Dict[Path, str] = {}

    for filepath in files:
        rel = to_relative_path(filepath, root)
        rel_map[filepath] = rel
        graph.add_node(rel)

    for filepath in files:
        src_rel = rel_map[filepath]
        try:
            content = filepath.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for match in _IMPORT_SPEC_RE.finditer(content):
            spec = match.group(1) or match.group(2)
            if not spec:
                continue
            target = _resolve_specifier(spec, filepath, root, file_set, aliases)
            if target and target in rel_map and target != filepath:
                graph.add_edge(src_rel, rel_map[target])

    all_entry_patterns = (
        list(VUE_ADAPTER.entry_point_patterns)
        + list(REACT_ADAPTER.entry_point_patterns)
        + list(entry_points)
    )
    detected_entries = [rel for rel in graph.nodes if _is_entry_point(rel, all_entry_patterns)]
    unreferenced = graph.find_unreferenced(detected_entries)

    issues_by_file: Dict[str, List[dict]] = {}
    for rel in unreferenced:
        p = Path(rel)
        is_component = p.suffix.lower() in _COMPONENT_EXTS or "components/" in rel.lower()
        rule = "unreferenced-component" if is_component else "unreferenced-module"
        kind = "component" if is_component else "module"
        issues_by_file[rel] = [{
            "line_no": 1,
            "rule": rule,
            "severity": "warning",
            "matched": rel,
            "message": f"Web {kind} `{rel}` is not imported from any entry point or module.",
        }]

    return {
        "total_files": len(files),
        "total_issues": len(unreferenced),
        "issues_by_file": issues_by_file,
    }
