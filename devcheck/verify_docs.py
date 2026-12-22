#!/usr/bin/env python3
"""Audit codebase documentation completeness against actual implementation.

Fully configurable via [checklist.docs] in checklist.toml — no project-specific
directories, collections, or environment variables are hardcoded.
"""

import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set
from .core.discovery import PYTHON_EXTS, WEB_SCRIPT_EXTS, discover_files, to_relative_path
from .gitignore import GitIgnoreFilter

# Generic technical acronyms ignored when cross-checking uppercase env var references
_GENERIC_ENV_ACRONYMS: Set[str] = {
    "HTTP", "HTTPS", "JSON", "YAML", "TOML", "UTF", "POST", "GET", "PUT", "PATCH",
    "DELETE", "HTML", "CSS", "CORS", "REST", "SPA", "JWT", "RBAC", "UUID", "URL",
    "URI", "DTO", "CLI", "API", "SMTP", "PNG", "SVG", "PDF", "RAM", "CPU", "SSD",
    "EOF", "TRUE", "FALSE", "NULL", "NONE",
}


def load_documentation_text(root_dir: Path, docs_dirs: Sequence[str]) -> Dict[str, str]:
    """Read README.md and all Markdown files under configured docs directories."""
    docs: Dict[str, str] = {}
    readme = root_dir / "README.md"
    if readme.is_file():
        docs["README.md"] = readme.read_text(encoding="utf-8", errors="ignore")

    for raw_dir in docs_dirs:
        docs_dir = Path(raw_dir)
        if not docs_dir.is_absolute():
            docs_dir = root_dir / docs_dir
        if not docs_dir.is_dir():
            continue
        for md_file in sorted(docs_dir.glob("**/*.md")):
            docs[to_relative_path(md_file, root_dir)] = md_file.read_text(encoding="utf-8", errors="ignore")

    return docs


def audit_modules(
    docs_dict: Dict[str, str],
    root_dir: Path,
    backend_dirs: Sequence[str],
    frontend_dirs: Sequence[str],
    excluded_dirs: Sequence[str],
    excluded_files: Set[str],
    ignore_filter: GitIgnoreFilter,
) -> dict:
    """Compare existing backend/frontend modules and root deploy scripts against docs."""
    combined_docs_text = "\n".join(docs_dict.values())

    backend_files: Dict[str, str] = {}
    existing_be_dirs = [d for d in backend_dirs if (root_dir / d).is_dir()]
    if existing_be_dirs:
        for py_file in discover_files(
            target_dirs=existing_be_dirs,
            extensions=PYTHON_EXTS,
            ignore_filter=ignore_filter,
            root_dir=root_dir,
            exclude_dirs=excluded_dirs,
        ):
            if py_file.name == "__init__.py" or py_file.name.startswith("test_") or py_file.name in excluded_files:
                continue
            backend_files[py_file.name] = to_relative_path(py_file, root_dir)

    frontend_files: Dict[str, str] = {}
    existing_fe_dirs = [d for d in frontend_dirs if (root_dir / d).is_dir()]
    if existing_fe_dirs:
        for fe_file in discover_files(
            target_dirs=existing_fe_dirs,
            extensions=WEB_SCRIPT_EXTS,
            ignore_filter=ignore_filter,
            root_dir=root_dir,
            exclude_dirs=excluded_dirs,
        ):
            if fe_file.name in excluded_files:
                continue
            frontend_files[fe_file.name] = to_relative_path(fe_file, root_dir)

    root_deploy_scripts: Dict[str, str] = {
        sh_file.name: sh_file.name for sh_file in sorted(root_dir.glob("*.sh")) if sh_file.is_file()
    }

    undocumented_backend = [
        (name, path) for name, path in sorted(backend_files.items())
        if name not in combined_docs_text and path not in combined_docs_text
    ]
    undocumented_frontend = [
        (name, path) for name, path in sorted(frontend_files.items())
        if name not in combined_docs_text and path not in combined_docs_text
    ]
    undocumented_deploy_scripts = [
        (name, path) for name, path in sorted(root_deploy_scripts.items())
        if name not in combined_docs_text
    ]

    doc_file_refs = set(re.findall(r"\b[A-Za-z0-9_-]+\.(?:py|vue|js|ts|tsx|jsx|sh)\b", combined_docs_text))
    existing_names = set(backend_files) | set(frontend_files) | set(root_deploy_scripts)
    stale_doc_modules = sorted(
        name for name in doc_file_refs
        if name not in existing_names and name not in excluded_files
    )

    return {
        "undocumented_backend": undocumented_backend,
        "undocumented_frontend": undocumented_frontend,
        "undocumented_deploy_scripts": undocumented_deploy_scripts,
        "stale_doc_modules": stale_doc_modules,
        "total_backend_count": len(backend_files),
        "total_frontend_count": len(frontend_files),
        "total_deploy_script_count": len(root_deploy_scripts),
    }


def audit_environment_variables(
    docs_dict: Dict[str, str],
    root_dir: Path,
    backend_dirs: Sequence[str],
    env_ignore: Set[str],
    ignore_filter: GitIgnoreFilter,
) -> dict:
    """Compare environment variables discovered in Python code against documentation."""
    combined_docs_text = "\n".join(docs_dict.values())
    code_env_vars: Set[str] = set()

    existing_be_dirs = [d for d in backend_dirs if (root_dir / d).is_dir()]
    if existing_be_dirs:
        for py_file in discover_files(
            target_dirs=existing_be_dirs,
            extensions=PYTHON_EXTS,
            ignore_filter=ignore_filter,
            root_dir=root_dir,
        ):
            content = py_file.read_text(encoding="utf-8", errors="ignore")
            code_env_vars.update(re.findall(r'os\.getenv\(\s*["\']([A-Z0-9_]+)["\']', content))
            code_env_vars.update(re.findall(r'os\.environ(?:\.get)?[\[(]\s*["\']([A-Z0-9_]+)["\']', content))
            if py_file.name == "config.py":
                code_env_vars.update(re.findall(r'validation_alias=["\']([A-Z0-9_]+)["\']', content))
                code_env_vars.update(re.findall(r"\b([A-Z][A-Z0-9_]{2,})\s*:\s*(?:str|int|float|bool|List)", content))

    code_env_vars = {v for v in code_env_vars if v and not v.startswith("_")}
    undocumented_env_vars = sorted(v for v in code_env_vars if v not in combined_docs_text)

    ignored = _GENERIC_ENV_ACRONYMS | env_ignore
    doc_env_refs = set(re.findall(r"`([A-Z0-9_]{3,})`", combined_docs_text))
    stale_env_vars = sorted(
        v for v in doc_env_refs
        if v not in code_env_vars and v not in ignored and not v.isdigit()
    )

    return {
        "code_env_vars": sorted(code_env_vars),
        "undocumented_env_vars": undocumented_env_vars,
        "stale_env_vars": stale_env_vars,
    }


def audit_database_schemas(docs_dict: Dict[str, str], collections: Sequence[str]) -> dict:
    """Verify configured database collection names appear in documentation."""
    known_collections = set(collections)
    if not known_collections:
        return {
            "known_collections": [],
            "doc_collections": [],
            "undocumented_collections": [],
            "stale_doc_collections": [],
        }

    combined_docs_text = "\n".join(docs_dict.values())
    undocumented_collections = sorted(
        c for c in known_collections if f"`{c}`" not in combined_docs_text and c not in combined_docs_text
    )

    return {
        "known_collections": sorted(known_collections),
        "doc_collections": sorted(known_collections - set(undocumented_collections)),
        "undocumented_collections": undocumented_collections,
        "stale_doc_collections": [],
    }


def verify_docs(
    root_dir: Optional[Path] = None,
    docs_cfg: Optional[Dict[str, Any]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
) -> dict:
    """Run configurable documentation alignment audit."""
    root = (root_dir or Path.cwd()).resolve()
    cfg = docs_cfg or {}
    if ignore_filter is None:
        ignore_filter = GitIgnoreFilter(root)

    docs_dirs: List[str] = list(cfg.get("docs_dirs", ["docs"]))
    backend_dirs: List[str] = list(cfg.get("backend_dirs", ["backend/app", "backend", "app"]))
    frontend_dirs: List[str] = list(cfg.get("frontend_dirs", ["frontend/src", "src"]))
    excluded_dirs: List[str] = list(cfg.get("excluded_dirs", [".git", ".venv", "venv", "node_modules", "dist", "site", "__pycache__"]))
    excluded_files: Set[str] = set(cfg.get("excluded_files", []))
    env_ignore: Set[str] = set(cfg.get("env_ignore", []))
    collections: List[str] = list(cfg.get("collections", []))

    docs_dict = load_documentation_text(root, docs_dirs)
    if not docs_dict:
        return {"total_issues": 0, "modules": {}, "env_vars": {}, "database": {}}

    mod_result = audit_modules(docs_dict, root, backend_dirs, frontend_dirs, excluded_dirs, excluded_files, ignore_filter)
    env_result = audit_environment_variables(docs_dict, root, backend_dirs, env_ignore, ignore_filter)
    db_result = audit_database_schemas(docs_dict, collections)

    total_issues = (
        len(mod_result["stale_doc_modules"])
        + len(mod_result["undocumented_backend"])
        + len(mod_result["undocumented_frontend"])
        + len(mod_result["undocumented_deploy_scripts"])
        + len(env_result["undocumented_env_vars"])
        + len(db_result["undocumented_collections"])
    )

    return {
        "total_issues": total_issues,
        "modules": mod_result,
        "env_vars": env_result,
        "database": db_result,
    }


def main() -> None:
    res = verify_docs()
    sys.exit(0 if res["total_issues"] == 0 else 1)


if __name__ == "__main__":
    main()
