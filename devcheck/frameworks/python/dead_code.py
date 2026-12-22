"""Python dead-code analyzer (warning-only): unimported scripts & unused functions/classes.

Uses Python AST and DependencyGraph with configurable entry points and decorator allowlists
to minimize false positives in web frameworks (FastAPI, Django, Flask, Pydantic, pytest).
"""

import ast
import re
from fnmatch import fnmatch
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple
from ...core.discovery import PYTHON_EXTS, discover_files, to_relative_path
from ...core.graph import DependencyGraph
from ...gitignore import GitIgnoreFilter
from .imports import PYTHON_ADAPTER

DEFAULT_EXCLUDED_DECORATORS: Tuple[str, ...] = (
    "property",
    "staticmethod",
    "classmethod",
    "abstractmethod",
    "field_validator",
    "validator",
    "model_validator",
    "fixture",
    "command",
    "group",
    "route",
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "options",
    "head",
    "websocket",
    "on_event",
    "exception_handler",
    "middleware",
    "receiver",
    "task",
)

_MAIN_GUARD_RE = re.compile(r"""if\s+__name__\s*==\s*['"]__main__['"]\s*:""")


def _module_candidates(filepath: Path, root: Path) -> Set[str]:
    """Return dotted module names by which `filepath` might be imported."""
    candidates: Set[str] = set()
    rel = filepath.resolve().relative_to(root.resolve()) if root.resolve() in filepath.resolve().parents else filepath
    parts = list(rel.parts)
    if not parts:
        return candidates

    if parts[-1] == "__init__.py":
        parts = parts[:-1]
    else:
        parts[-1] = parts[-1][:-3]  # strip .py

    # Full dotted path plus suffixes after common source roots (e.g. backend/, src/)
    for start in range(len(parts)):
        dotted = ".".join(parts[start:])
        if dotted:
            candidates.add(dotted)
    return candidates


def _decorator_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Call):
        return _decorator_name(node.func)
    return ""


def _is_entry_point(rel_path: str, content: str, patterns: Sequence[str]) -> bool:
    if _MAIN_GUARD_RE.search(content):
        return True
    norm = rel_path.replace("\\", "/")
    name = norm.rsplit("/", 1)[-1]
    if name == "__init__.py":
        return True
    for pat in patterns:
        pat_norm = pat.replace("\\", "/").lstrip("./")
        if norm == pat_norm or name == pat_norm or fnmatch(norm, pat_norm) or fnmatch(name, pat_norm):
            return True
    return False


def _extract_all_exports(tree: ast.AST) -> Set[str]:
    exports: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                exports.add(elt.value)
    return exports


def _resolve_relative_import(source_file: Path, level: int, module: Optional[str], module_map: Dict[str, str]) -> List[str]:
    base = source_file.parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    if module:
        rel_target = base.joinpath(*module.split("."))
    else:
        rel_target = base
    hits: List[str] = []
    for suffix in (".py", "/__init__.py"):
        candidate = str(rel_target) + suffix
        for mod_name, rel_path in module_map.items():
            if candidate.replace("\\", "/").endswith(rel_path):
                hits.append(rel_path)
    return hits


def check_python_dead_code(
    target_dirs: Optional[List[str]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    entry_points: Sequence[str] = (),
    exclude_decorators: Sequence[str] = (),
    check_unimported_scripts: bool = True,
    check_unused_functions: bool = True,
    exclude_dirs: Sequence[str] = (),
    exclude_files: Sequence[str] = (),
) -> dict:
    """Detect unimported Python scripts and unused top-level functions/classes (warnings)."""
    root = (root_dir or Path.cwd()).resolve()
    files = discover_files(
        target_dirs=target_dirs,
        extensions=PYTHON_EXTS,
        ignore_filter=ignore_filter,
        root_dir=root,
        exclude_dirs=exclude_dirs,
        exclude_files=exclude_files,
        default_candidates=("backend", "app", "scripts"),
    )

    if not files:
        return {"total_files": 0, "total_issues": 0, "issues_by_file": {}}

    entry_patterns = list(PYTHON_ADAPTER.entry_point_patterns) + list(entry_points)
    allowed_decorators = set(DEFAULT_EXCLUDED_DECORATORS) | set(exclude_decorators)

    graph = DependencyGraph()
    rel_map: Dict[Path, str] = {}
    module_index: Dict[str, str] = {}
    parsed_trees: Dict[Path, Tuple[str, ast.AST]] = {}
    detected_entries: List[str] = []

    for filepath in files:
        rel = to_relative_path(filepath, root)
        rel_map[filepath] = rel
        graph.add_node(rel)
        for mod_name in _module_candidates(filepath, root):
            module_index.setdefault(mod_name, rel)

        try:
            content = filepath.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(content, filename=str(filepath))
        except Exception:
            continue
        parsed_trees[filepath] = (content, tree)

        if _is_entry_point(rel, content, entry_patterns):
            detected_entries.append(rel)

    # Collect edges for module graph + global symbol references
    all_references: Set[str] = set()
    definitions: List[Tuple[str, int, str, str]] = []  # (rel_path, line_no, kind, name)

    for filepath, (_content, tree) in parsed_trees.items():
        src_rel = rel_map[filepath]
        exports = _extract_all_exports(tree)
        all_references.update(exports)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target_rel = module_index.get(alias.name)
                    if target_rel and target_rel != src_rel:
                        graph.add_edge(src_rel, target_rel)
                    all_references.add(alias.name.split(".")[-1])
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    for target_rel in _resolve_relative_import(filepath, node.level, node.module, module_index):
                        if target_rel != src_rel:
                            graph.add_edge(src_rel, target_rel)
                elif node.module:
                    target_rel = module_index.get(node.module)
                    if target_rel and target_rel != src_rel:
                        graph.add_edge(src_rel, target_rel)
                    for alias in node.names:
                        sub_mod = f"{node.module}.{alias.name}"
                        sub_rel = module_index.get(sub_mod)
                        if sub_rel and sub_rel != src_rel:
                            graph.add_edge(src_rel, sub_rel)
                for alias in node.names:
                    if alias.name != "*":
                        all_references.add(alias.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                all_references.add(node.id)
            elif isinstance(node, ast.Attribute):
                all_references.add(node.attr)

        if check_unused_functions and isinstance(tree, ast.Module):
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = node.name
                    if name.startswith("__") and name.endswith("__"):
                        continue
                    if name.startswith("test_") or name in exports:
                        continue
                    if any(_decorator_name(d) in allowed_decorators for d in node.decorator_list):
                        continue
                    definitions.append((src_rel, node.lineno, "function", name))
                elif isinstance(node, ast.ClassDef):
                    name = node.name
                    if name.startswith("Test") or name in exports:
                        continue
                    if any(_decorator_name(d) in allowed_decorators for d in node.decorator_list):
                        continue
                    definitions.append((src_rel, node.lineno, "class", name))

    issues_by_file: Dict[str, List[dict]] = {}

    if check_unimported_scripts:
        for rel in graph.find_unreferenced(detected_entries):
            issues_by_file.setdefault(rel, []).append({
                "line_no": 1,
                "rule": "unimported-module",
                "severity": "warning",
                "matched": rel,
                "message": f"Python module `{rel}` is not imported by any entry point or module.",
            })

    if check_unused_functions:
        for rel, line_no, kind, name in definitions:
            if name not in all_references:
                issues_by_file.setdefault(rel, []).append({
                    "line_no": line_no,
                    "rule": f"unused-{kind}",
                    "severity": "warning",
                    "matched": name,
                    "message": f"Top-level {kind} `{name}` appears unused across scanned Python files.",
                })

    total_issues = sum(len(v) for v in issues_by_file.values())
    return {
        "total_files": len(files),
        "total_issues": total_issues,
        "issues_by_file": issues_by_file,
    }
