"""Consolidated design inventory collector for colors, typography, and borders."""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from ..frameworks.web.react import strip_jsx_comments

# CSS property extractors
_CSS_COLOR_RE = re.compile(
    r"(?:color|background|background-color|border-color|outline-color|fill|stroke)\s*:\s*([^;}\"']+)",
    re.IGNORECASE,
)
_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b")
_FUNC_COLOR_RE = re.compile(r"\b(?:rgba?|hsla?|oklch|color-mix)\([^)]*\)", re.IGNORECASE)
_VAR_RE = re.compile(r"var\(\s*(--[\w-]+)(?:\s*,[^)]+)?\s*\)")

_FONT_FAMILY_RE = re.compile(r"\b(?:font-family)\s*:\s*([^;}\"']+)", re.IGNORECASE)
_JS_FONT_FAMILY_RE = re.compile(r"""\bfontFamily\s*:\s*["']([^"']+)["']""")

_FONT_SIZE_RE = re.compile(r"\bfont-size\s*:\s*([^;}\"']+)", re.IGNORECASE)
_JS_FONT_SIZE_RE = re.compile(r"""\bfontSize\s*:\s*(?:["']([^"']+)["']|(\d+))""")

_FONT_WEIGHT_RE = re.compile(r"\bfont-weight\s*:\s*([^;}\"']+)", re.IGNORECASE)
_JS_FONT_WEIGHT_RE = re.compile(r"""\bfontWeight\s*:\s*(?:["']([^"']+)["']|(\d+))""")

_BORDER_RE = re.compile(
    r"\b(?:border|border-top|border-right|border-bottom|border-left|border-width|border-style)\s*:\s*([^;}\"']+)",
    re.IGNORECASE,
)
_JS_BORDER_RE = re.compile(
    r"""\b(?:border|borderTop|borderRight|borderBottom|borderLeft|borderWidth|borderStyle)\s*:\s*["']([^"']+)["']"""
)

_BORDER_RADIUS_RE = re.compile(r"\bborder-radius\s*:\s*([^;}\"']+)", re.IGNORECASE)
_JS_BORDER_RADIUS_RE = re.compile(r"""\bborderRadius\s*:\s*(?:["']([^"']+)["']|(\d+))""")

_COLOR_TOKEN_HINTS = ("color", "bg", "surface", "text", "fg", "accent", "primary", "secondary", "danger", "warning", "success", "info", "border")

_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")


def _clean_content(text: str, is_jsx: bool) -> str:
    if is_jsx:
        text = strip_jsx_comments(text)
    text = _HTML_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    text = _CSS_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return text


def _record(bucket: Dict[str, Dict[str, Any]], value: str, rel_path: str, is_token: bool) -> None:
    norm = " ".join(value.strip().split())
    if not norm:
        return
    entry = bucket.setdefault(norm, {"value": norm, "count": 0, "is_token": is_token, "files": set()})
    entry["count"] += 1
    entry["files"].add(rel_path)


def _finalize_bucket(bucket: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = []
    for entry in bucket.values():
        items.append({
            "value": entry["value"],
            "count": entry["count"],
            "is_token": entry["is_token"],
            "files": sorted(entry["files"]),
        })
    return sorted(items, key=lambda x: (-x["count"], x["value"]))


def build_design_inventory(files: List[Path], root_dir: Path, token_paths: Optional[Set[Path]] = None) -> Dict[str, Any]:
    """Collect a consolidated inventory of colors, typography, and borders across files."""
    token_set = {p.resolve() for p in (token_paths or set())}
    colors: Dict[str, Dict[str, Any]] = {}
    font_families: Dict[str, Dict[str, Any]] = {}
    font_sizes: Dict[str, Dict[str, Any]] = {}
    font_weights: Dict[str, Dict[str, Any]] = {}
    borders: Dict[str, Dict[str, Any]] = {}
    border_radii: Dict[str, Dict[str, Any]] = {}

    for filepath in files:
        resolved = filepath.resolve()
        if resolved in token_set:
            continue
        try:
            raw = filepath.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        rel_path = (
            resolved.relative_to(root_dir.resolve()).as_posix()
            if root_dir.resolve() in resolved.parents
            else resolved.as_posix()
        )
        ext = filepath.suffix.lower()
        is_jsx = ext in (".tsx", ".jsx")
        cleaned = _clean_content(raw, is_jsx=is_jsx)

        for line in cleaned.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("//"):
                continue

            # Colors (tokens and literal values)
            for vm in _VAR_RE.finditer(line):
                var_name = vm.group(1)
                if any(h in var_name.lower() for h in _COLOR_TOKEN_HINTS):
                    _record(colors, f"var({var_name})", rel_path, is_token=True)
            for m in _HEX_RE.finditer(line):
                _record(colors, m.group(0).lower(), rel_path, is_token=False)
            for m in _FUNC_COLOR_RE.finditer(line):
                _record(colors, m.group(0).lower(), rel_path, is_token=False)

            # Typography: font-family, font-size, font-weight
            for m in _FONT_FAMILY_RE.finditer(line):
                val = m.group(1).strip()
                _record(font_families, val, rel_path, is_token="var(" in val.lower())
            for m in _JS_FONT_FAMILY_RE.finditer(line):
                val = m.group(1).strip()
                _record(font_families, val, rel_path, is_token="var(" in val.lower())

            for m in _FONT_SIZE_RE.finditer(line):
                val = m.group(1).strip()
                _record(font_sizes, val, rel_path, is_token="var(" in val.lower())
            for m in _JS_FONT_SIZE_RE.finditer(line):
                val = (m.group(1) or f"{m.group(2)}px").strip()
                _record(font_sizes, val, rel_path, is_token="var(" in val.lower())

            for m in _FONT_WEIGHT_RE.finditer(line):
                val = m.group(1).strip()
                _record(font_weights, val, rel_path, is_token="var(" in val.lower())
            for m in _JS_FONT_WEIGHT_RE.finditer(line):
                val = (m.group(1) or m.group(2)).strip()
                _record(font_weights, val, rel_path, is_token="var(" in val.lower())

            # Borders & radii
            for m in _BORDER_RE.finditer(line):
                val = m.group(1).strip()
                _record(borders, val, rel_path, is_token="var(" in val.lower())
            for m in _JS_BORDER_RE.finditer(line):
                val = m.group(1).strip()
                _record(borders, val, rel_path, is_token="var(" in val.lower())

            for m in _BORDER_RADIUS_RE.finditer(line):
                val = m.group(1).strip()
                _record(border_radii, val, rel_path, is_token="var(" in val.lower())
            for m in _JS_BORDER_RADIUS_RE.finditer(line):
                val = (m.group(1) or f"{m.group(2)}px").strip()
                _record(border_radii, val, rel_path, is_token="var(" in val.lower())

    return {
        "colors": _finalize_bucket(colors),
        "typography": {
            "font_families": _finalize_bucket(font_families),
            "font_sizes": _finalize_bucket(font_sizes),
            "font_weights": _finalize_bucket(font_weights),
        },
        "borders": {
            "borders": _finalize_bucket(borders),
            "border_radii": _finalize_bucket(border_radii),
        },
    }


def format_inventory_text(inventory: Dict[str, Any]) -> str:
    """Format a design inventory dict as readable terminal text."""
    lines: List[str] = ["--- 📋 Design System Inventory ---"]
    sections = [
        ("Colors", inventory.get("colors", [])),
        ("Font Families", inventory.get("typography", {}).get("font_families", [])),
        ("Font Sizes", inventory.get("typography", {}).get("font_sizes", [])),
        ("Font Weights", inventory.get("typography", {}).get("font_weights", [])),
        ("Borders", inventory.get("borders", {}).get("borders", [])),
        ("Border Radii", inventory.get("borders", {}).get("border_radii", [])),
    ]
    for title, items in sections:
        if not items:
            continue
        lines.append(f"  {title} ({len(items)} unique):")
        for item in items[:20]:
            tag = "token" if item["is_token"] else "literal"
            lines.append(f"    • {item['value']} ({item['count']}x, {tag}, {len(item['files'])} file(s))")
        if len(items) > 20:
            lines.append(f"    ... (+{len(items) - 20} more)")
    return "\n".join(lines)


def format_inventory_markdown(inventory: Dict[str, Any]) -> str:
    """Format a design inventory dict as compact Markdown for LLM prompts."""
    lines: List[str] = ["#### Design Inventory Summary"]
    sections = [
        ("Colors", inventory.get("colors", [])),
        ("Font Families", inventory.get("typography", {}).get("font_families", [])),
        ("Font Sizes", inventory.get("typography", {}).get("font_sizes", [])),
        ("Font Weights", inventory.get("typography", {}).get("font_weights", [])),
        ("Borders", inventory.get("borders", {}).get("borders", [])),
        ("Border Radii", inventory.get("borders", {}).get("border_radii", [])),
    ]
    for title, items in sections:
        if not items:
            continue
        summary = ", ".join(f"`{i['value']}` ({i['count']}x)" for i in items[:15])
        extra = f" *(+{len(items) - 15} more)*" if len(items) > 15 else ""
        lines.append(f"- **{title}** ({len(items)}): {summary}{extra}")
    return "\n".join(lines)
