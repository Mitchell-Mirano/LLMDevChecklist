"""Main orchestrator for the scalable multi-project Design System Auditor."""

from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from ..gitignore import GitIgnoreFilter
from ..core.discovery import WEB_ALL_EXTS
from .contrast import contrast_ratio, evaluate_contrast
from .inventory import build_design_inventory
from .scanners import scan_design_file
from .tokens import (
    discover_tokens_files,
    find_duplicate_color_tokens,
    infer_contrast_pairs,
    parse_css_tokens,
    resolve_token_value,
)

DEFAULT_EXTENSIONS = WEB_ALL_EXTS

DEFAULT_RULES = {
    "hardcoded_colors": True,
    "token_fallback": True,
    "deprecated_tokens": True,
    "undefined_tokens": True,
    "duplicate_tokens": True,
    "contrast": True,
    "unicode_icons": True,
    "icon_library": True,
    "svg_viewbox": True,
    "large_inline_svg": True,
    "inline_styles": True,
    "important": True,
    "hardcoded_font": True,
    "font_size": True,
    "font_weight": True,
    "hardcoded_border": True,
    "hardcoded_border_radius": True,
    "z_index_magic": True,
    "a11y_basic": True,
    "tailwind_arbitrary": True,
}

_ONLY_CATEGORY_MAP = {
    "colors": {"hardcoded_colors", "token_fallback", "deprecated_tokens", "undefined_tokens", "duplicate_tokens", "tailwind_arbitrary"},
    "typography": {"hardcoded_font", "font_size", "font_weight"},
    "borders": {"hardcoded_border", "hardcoded_border_radius"},
    "contrast": {"contrast"},
    "icons": {"unicode_icons", "icon_library", "svg_viewbox", "large_inline_svg"},
    "a11y": {"a11y_basic"},
}


def _is_exempt(rel_path: str, exempt_patterns: List[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    for pat in exempt_patterns:
        pat_norm = pat.replace("\\", "/").lstrip("./")
        if norm == pat_norm or fnmatch(norm, pat_norm):
            return True
    return False


def _parse_contrast_pair(entry: Any) -> Optional[Tuple[str, str, str]]:
    """Return (fg_var, bg_var, level) where level is 'normal' or 'large'."""
    if isinstance(entry, dict):
        fg, bg = entry.get("fg"), entry.get("bg")
        level = str(entry.get("level", "normal")).lower()
        if fg and bg:
            return (str(fg), str(bg), level)
    elif isinstance(entry, (list, tuple)):
        if len(entry) == 2:
            return (str(entry[0]), str(entry[1]), "normal")
        if len(entry) >= 3:
            return (str(entry[0]), str(entry[1]), str(entry[2]).lower())
    return None


def _resolve_token_paths(
    root: Path,
    configured_tokens: Optional[List[str]],
    ignore_filter: GitIgnoreFilter,
) -> List[Path]:
    if configured_tokens:
        paths: List[Path] = []
        for raw in configured_tokens:
            p = Path(raw)
            if not p.is_absolute():
                p = root / p
            if p.is_file():
                paths.append(p.resolve())
        return paths
    return discover_tokens_files(root, ignore_filter=ignore_filter)


def _audit_contrast(
    themes: Dict[str, Dict[str, str]],
    configured_pairs: Optional[List[Any]],
    min_aa: float,
    min_large: float,
) -> dict:
    default_tokens = themes.get("default", {})
    checked_pairs: List[dict] = []
    failures_count = 0

    for theme_name, theme_tokens in themes.items():
        if not theme_tokens and theme_name != "default":
            continue

        if configured_pairs:
            pairs: List[Tuple[str, str, str]] = [
                parsed for p in configured_pairs if (parsed := _parse_contrast_pair(p)) is not None
            ]
        else:
            pairs = [(fg, bg, "normal") for fg, bg in infer_contrast_pairs(theme_tokens, default_tokens)]

        for fg_var, bg_var, level in pairs:
            fg_val = resolve_token_value(fg_var, theme_tokens, default_tokens)
            bg_val = resolve_token_value(bg_var, theme_tokens, default_tokens)
            if not fg_val or not bg_val:
                continue
            cr = contrast_ratio(fg_val, bg_val)
            if cr is None:
                continue
            threshold = min_large if level == "large" else min_aa
            ev = evaluate_contrast(cr, min_aa=threshold, min_large=min_large)
            failed = (cr < min_large) if level == "large" else (ev["status"] == "FAIL")
            if failed:
                failures_count += 1
            checked_pairs.append({
                "theme": theme_name,
                "fg_token": fg_var,
                "bg_token": bg_var,
                "level": level,
                "fg_value": fg_val,
                "bg_value": bg_val,
                **ev,
            })

    return {
        "checked_pairs": checked_pairs,
        "failures_count": failures_count,
    }


def check_design(
    target_dirs: Optional[List[str]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    design_cfg: Optional[Dict[str, Any]] = None,
    only: Optional[List[str]] = None,
    include_inventory: bool = False,
) -> dict:
    """Audit frontend files for design token compliance, WCAG contrast, SVG icons, and a11y."""
    root = (root_dir or Path.cwd()).resolve()
    if ignore_filter is None:
        ignore_filter = GitIgnoreFilter(root)

    cfg = design_cfg or {}
    extensions = tuple(e.lower() for e in cfg.get("extensions", DEFAULT_EXTENSIONS))
    rules_cfg = {**DEFAULT_RULES, **cfg.get("rules", {})}
    if only:
        enabled_subset: Set[str] = set()
        for cat in only:
            enabled_subset.update(_ONLY_CATEGORY_MAP.get(cat.strip().lower(), set()))
        rules_cfg = {k: (v and k in enabled_subset) for k, v in rules_cfg.items()}

    allowed_unicode: Set[str] = set(cfg.get("allowed_unicode", []))
    max_z_index = int(cfg.get("max_z_index", 100))
    max_svg_lines = int(cfg.get("max_svg_lines", 20))
    min_aa = float(cfg.get("min_contrast_aa", 4.5))
    min_large = float(cfg.get("min_contrast_large", 3.0))
    exempt_files: List[str] = list(cfg.get("exempt_files", []))
    require_exempt_reason = bool(cfg.get("require_exempt_reason", True))
    deprecated_tokens: Set[str] = set(cfg.get("deprecated_tokens", []))
    typography_token_prefix = str(cfg.get("typography_token_prefix", "--fs-"))
    font_weight_token_prefix = str(cfg.get("font_weight_token_prefix", "--fw-"))
    allowed_font_weights: Set[str] = {str(w) for w in cfg.get("allowed_font_weights", [])}
    border_token_prefix = str(cfg.get("border_token_prefix", "--border-"))
    radius_token_prefix = str(cfg.get("radius_token_prefix", "--radius-"))
    allow_clamp = bool(cfg.get("allow_clamp", True))
    icon_library = str(cfg.get("icon_library", ""))
    tailwind_cfg = cfg.get("tailwind", False)
    tailwind_enabled = tailwind_cfg if isinstance(tailwind_cfg, bool) else str(tailwind_cfg).strip().lower() == "true"

    if not target_dirs:
        candidates = [root / "frontend" / "src", root / "src", root / "app"]
        target_dirs = [str(c) for c in candidates if c.exists()] or [str(root)]

    token_paths = _resolve_token_paths(root, cfg.get("tokens_files"), ignore_filter)
    token_path_set = set(token_paths)
    themes = parse_css_tokens(token_paths)

    defined_tokens: Set[str] = set()
    for t_map in themes.values():
        defined_tokens.update(t_map.keys())

    contrast_res = (
        _audit_contrast(themes, cfg.get("contrast_pairs"), min_aa, min_large)
        if rules_cfg.get("contrast", True)
        else {"checked_pairs": [], "failures_count": 0}
    )

    total_files = 0
    total_css_vars = 0
    total_hardcoded_colors = 0
    total_unicode_icons = 0
    total_undefined_tokens = 0
    issues_by_file: Dict[str, List[dict]] = {}
    scanned_paths: Set[Path] = set()

    for target in target_dirs:
        path = Path(target)
        if not path.is_absolute():
            path = root / path
        if not path.exists():
            continue

        files = [path] if path.is_file() else path.glob("**/*")
        for filepath in files:
            resolved = filepath.resolve()
            if resolved in scanned_paths or filepath.is_dir() or ignore_filter.is_ignored(filepath):
                continue
            if filepath.suffix.lower() not in extensions:
                continue

            scanned_paths.add(resolved)
            total_files += 1
            rel_path = str(filepath.relative_to(root) if root in filepath.parents else filepath)

            if exempt_files and _is_exempt(rel_path, exempt_files):
                if require_exempt_reason:
                    try:
                        text = filepath.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        text = ""
                    if "exception:" not in text.lower():
                        issues_by_file[rel_path] = [{
                            "line_no": 1,
                            "rule": "missing-exempt-reason",
                            "matched": rel_path,
                            "message": "Exempt file is missing an `exception:` comment explaining why it is exempt.",
                        }]
                continue

            is_token_file = resolved in token_path_set

            res = scan_design_file(
                filepath=filepath,
                is_token_file=is_token_file,
                defined_tokens=defined_tokens,
                rules_cfg=rules_cfg,
                allowed_unicode=allowed_unicode,
                max_z_index=max_z_index,
                deprecated_tokens=deprecated_tokens,
                typography_token_prefix=typography_token_prefix,
                font_weight_token_prefix=font_weight_token_prefix,
                allowed_font_weights=allowed_font_weights,
                border_token_prefix=border_token_prefix,
                radius_token_prefix=radius_token_prefix,
                allow_clamp=allow_clamp,
                icon_library=icon_library,
                max_svg_lines=max_svg_lines,
                tailwind_enabled=tailwind_enabled,
            )

            total_css_vars += res["css_vars_used"]
            total_hardcoded_colors += res["hardcoded_colors"]
            total_unicode_icons += res["unicode_icons"]
            total_undefined_tokens += res["undefined_tokens"]

            if res["issues"]:
                issues_by_file[rel_path] = res["issues"]

    duplicate_tokens_count = 0
    if rules_cfg.get("duplicate_tokens", True) and token_paths:
        dup_by_file = find_duplicate_color_tokens(token_paths, root)
        for rel_path, dup_issues in dup_by_file.items():
            duplicate_tokens_count += len(dup_issues)
            issues_by_file.setdefault(rel_path, []).extend(dup_issues)

    file_issues_count = sum(len(v) for v in issues_by_file.values())
    total_issues = file_issues_count + contrast_res["failures_count"]
    denom = total_css_vars + total_hardcoded_colors
    tokenization_rate = round((total_css_vars / denom * 100.0), 1) if denom > 0 else 100.0

    rel_token_files = [
        str(p.relative_to(root) if root in p.parents else p) for p in token_paths
    ]

    result = {
        "total_files": total_files,
        "flagged_files_count": len(issues_by_file),
        "total_issues": total_issues,
        "issues_by_file": issues_by_file,
        "metrics": {
            "hardcoded_colors": total_hardcoded_colors,
            "css_vars_used": total_css_vars,
            "tokenization_rate": tokenization_rate,
            "unicode_icons": total_unicode_icons,
            "undefined_tokens": total_undefined_tokens,
            "duplicate_tokens": duplicate_tokens_count,
            "tokens_files": rel_token_files,
            "defined_tokens_count": len(defined_tokens),
        },
        "contrast": contrast_res,
    }
    if include_inventory:
        result["inventory"] = build_design_inventory(sorted(scanned_paths), root, token_path_set)
    return result
