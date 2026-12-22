"""Import consolidator and unused-import detector for Vue, React, TypeScript, and JavaScript.

Supports:
  - .vue (<script> blocks), .ts, .js, .tsx, .jsx, .mjs, .cjs
  - Default imports:       import React from 'react'
  - Named imports:         import { useState, useEffect as eff } from 'react'
  - Combined imports:      import React, { useState } from 'react'
  - Namespace imports:     import * as Utils from './utils'
  - Type-only imports:     import type { User } from './types' / import type Foo from './foo'
  - Side-effect imports:   import './styles.css' (always preserved)
"""

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from ...core.discovery import WEB_SCRIPT_EXTS, discover_files, to_relative_path
from ...gitignore import GitIgnoreFilter
from .vue import extract_vue_script

# Matches standard JS/TS ES module imports including multiline named clauses, namespace, and type-only imports.
IMPORT_REGEX = re.compile(
    r"^[ \t]*import\s+"
    r"(?:(?P<type_kw>type)\s+)?"
    r"(?:"
    r"(?P<side_effect_quote>['\"])(?P<side_effect_mod>[^'\"]+)(?P=side_effect_quote)"
    r"|"
    r"(?:\*\s+as\s+(?P<namespace>[a-zA-Z0-9_$]+)"
    r"|(?P<default>[a-zA-Z0-9_$]+)(?:\s*,\s*(?:\*\s+as\s+(?P<default_ns>[a-zA-Z0-9_$]+)|\{(?P<default_named>[^}]*)\}))?"
    r"|\{(?P<named>[^}]*)\})"
    r"\s+from\s*['\"](?P<module>[^'\"]+)['\"]"
    r")"
    r"[ \t]*;?[ \t]*$",
    re.MULTILINE | re.DOTALL,
)

# Matches comments and string/template literals for accurate identifier reference scanning.
_COMMENTS_AND_STRINGS_RE = re.compile(
    r"//[^\n]*"
    r"|/\*[\s\S]*?\*/"
    r"|<!--[\s\S]*?-->"
    r"|'(?:\\.|[^'\\])*'"
    r'|"(?:\\.|[^"\\])*"',
)


def _strip_comments_and_strings(text: str) -> str:
    """Strip comments and single/double-quoted strings to avoid false usage matches."""
    return _COMMENTS_AND_STRINGS_RE.sub(" ", text)


def _split_named_items(raw: str) -> List[Tuple[str, str]]:
    """Parse named import specifiers into (original_specifier, local_name) pairs."""
    items: List[Tuple[str, str]] = []
    for part in raw.split(","):
        cleaned = " ".join(part.strip().split())
        if not cleaned:
            continue
        spec = cleaned
        # Handle inline type modifier: `import { type Foo as Bar }`
        local_candidate = re.sub(r"^type\s+", "", spec)
        if " as " in local_candidate:
            local_name = local_candidate.split(" as ")[-1].strip()
        else:
            local_name = local_candidate.strip()
        if local_name:
            items.append((spec, local_name))
    return items


def _is_symbol_used(local_name: str, searchable_text: str) -> bool:
    return bool(re.search(r"\b" + re.escape(local_name) + r"\b", searchable_text))


def _parse_and_clean_imports(
    content: str,
    full_file_text: str,
    rel_path: str,
    fix_mode: bool = False,
) -> Tuple[str, bool, List[dict]]:
    grouped: Dict[Tuple[str, bool], Dict] = {}
    side_effects: List[str] = []
    unused_symbols: List[dict] = []
    found_any = False

    for match in IMPORT_REGEX.finditer(content):
        found_any = True
        side_effect_mod = match.group("side_effect_mod")
        if side_effect_mod:
            stmt = f"import '{side_effect_mod}'"
            if stmt not in side_effects:
                side_effects.append(stmt)
            continue

        mod = match.group("module")
        is_type = bool(match.group("type_kw"))
        key = (mod, is_type)
        bucket = grouped.setdefault(key, {"default": None, "namespace": None, "named": set()})

        default_imp = match.group("default")
        if default_imp:
            bucket["default"] = default_imp

        ns_imp = match.group("namespace") or match.group("default_ns")
        if ns_imp:
            bucket["namespace"] = ns_imp

        named_raw = match.group("named") or match.group("default_named")
        if named_raw:
            for orig_str, local_name in _split_named_items(named_raw):
                bucket["named"].add((orig_str, local_name))

    if not found_any:
        return content, False, []

    body_without_imports = IMPORT_REGEX.sub("", full_file_text)
    searchable_text = _strip_comments_and_strings(body_without_imports)

    cleaned_lines: List[str] = list(side_effects)

    for (mod, is_type), data in sorted(grouped.items(), key=lambda x: (x[0][0], x[0][1])):
        used_default = None
        if data["default"]:
            if _is_symbol_used(data["default"], searchable_text):
                used_default = data["default"]
            else:
                unused_symbols.append({"file": rel_path, "module": mod, "symbol": data["default"]})

        used_ns = None
        if data["namespace"]:
            if _is_symbol_used(data["namespace"], searchable_text):
                used_ns = data["namespace"]
            else:
                unused_symbols.append({"file": rel_path, "module": mod, "symbol": f"* as {data['namespace']}"})

        used_named: List[str] = []
        for orig_str, local_name in sorted(data["named"], key=lambda x: x[1]):
            if _is_symbol_used(local_name, searchable_text):
                used_named.append(orig_str)
            else:
                unused_symbols.append({"file": rel_path, "module": mod, "symbol": local_name})

        if used_default or used_ns or used_named:
            prefix = "import type " if is_type else "import "
            parts: List[str] = []
            if used_default:
                parts.append(used_default)
            if used_ns:
                parts.append(f"* as {used_ns}")
            if used_named:
                parts.append("{ " + ", ".join(used_named) + " }")
            cleaned_lines.append(f"{prefix}{', '.join(parts)} from '{mod}'")

    if fix_mode:
        new_body = IMPORT_REGEX.sub("", content).strip()
        imports_block = "\n".join(cleaned_lines)
        if imports_block:
            new_content = f"{imports_block}\n\n{new_body}" if new_body else imports_block
        else:
            new_content = new_body

        if new_content.strip() != content.strip():
            return new_content.strip(), True, unused_symbols

    return content, False, unused_symbols


def _process_file(filepath: Path, root: Path, fix_mode: bool) -> Tuple[bool, List[dict]]:
    is_vue = filepath.suffix.lower() == ".vue"
    rel_path = to_relative_path(filepath, root)
    try:
        full_text = filepath.read_text(encoding="utf-8")
    except Exception:
        return False, []

    if is_vue:
        script_body, span, _tags = extract_vue_script(full_text)
        if not script_body or span is None:
            return False, []
        target_content = script_body
    else:
        span = None
        target_content = full_text

    new_target, modified, unused = _parse_and_clean_imports(target_content, full_text, rel_path, fix_mode)

    if fix_mode and modified:
        if is_vue and span is not None:
            updated_full = full_text[:span[0]] + "\n" + new_target + "\n" + full_text[span[1]:]
        else:
            updated_full = new_target + "\n"

        if updated_full != full_text:
            filepath.write_text(updated_full, encoding="utf-8")
            return True, unused

    return False, unused


def clean_web_imports(
    target_dirs: Optional[List[str]] = None,
    fix: bool = True,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    exclude_dirs: tuple = (),
    exclude_files: tuple = (),
) -> dict:
    """Consolidate duplicate imports and detect unused imports across Vue/React/TS/JS files."""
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

    modified_files: List[str] = []
    all_unused: List[dict] = []

    for filepath in files:
        modified, unused = _process_file(filepath, root, fix)
        if modified:
            modified_files.append(to_relative_path(filepath, root))
        if unused:
            all_unused.extend(unused)

    return {
        "total_files": len(files),
        "modified_count": len(modified_files),
        "modified_files": modified_files,
        "unused_imports": all_unused,
    }
