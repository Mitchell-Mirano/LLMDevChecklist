"""Modular line-by-line scanners for design system, icons, CSS hygiene, and a11y."""

import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from .contrast import NAMED_COLORS
from .suppressions import is_suppressed, parse_suppressions
from ..core.discovery import WEB_STYLE_EXTS, WEB_TEMPLATE_EXTS
from ..frameworks.web.react import JSX_INLINE_STYLE_RE, strip_jsx_comments

# Color patterns
_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b")
_RGB_RE = re.compile(
    r"\brgba?\(\s*[\d.]+%?\s*[,\s]\s*[\d.]+%?\s*[,\s]\s*[\d.]+%?"
    r"(?:\s*[,/]\s*[\d.]+%?)?\s*\)",
    re.IGNORECASE,
)
_HSL_RE = re.compile(
    r"\bhsla?\(\s*[\d.]+(?:deg)?\s*[,\s]\s*[\d.]+%\s*[,\s]\s*[\d.]+%"
    r"(?:\s*[,/]\s*[\d.]+%?)?\s*\)",
    re.IGNORECASE,
)
_OKLCH_RE = re.compile(r"\boklch\([^)]*\)", re.IGNORECASE)
_COLOR_MIX_RE = re.compile(r"\bcolor-mix\([^)]*\)", re.IGNORECASE)
_DATA_IMAGE_RE = re.compile(r"""url\(\s*["']?data:image/[^)]*["']?\s*\)|data:image/[^\s"')]+""", re.IGNORECASE)
_NAMED_COLOR_PROP_RE = re.compile(
    r"\b(?:color|background|background-color|border-color|outline-color|fill|stroke)\s*:\s*"
    r"(" + "|".join(re.escape(c) for c in NAMED_COLORS) + r")\b",
    re.IGNORECASE,
)
_HEX_CONTEXT_RE = re.compile(
    r"(?::|style=|fill=|stroke=|color=|background\s*:|border\s*:)",
    re.IGNORECASE,
)

# CSS Variables
_CSS_VAR_RE = re.compile(r"var\(\s*(--[\w-]+)(?:\s*,[^)]+)?\s*\)")
_CSS_VAR_FALLBACK_RE = re.compile(
    r"var\(\s*(--[\w-]+)\s*,\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|hsla?\([^)]*\)|oklch\([^)]*\)|color-mix\([^)]*\)|"
    + "|".join(re.escape(c) for c in NAMED_COLORS)
    + r")\s*\)",
    re.IGNORECASE,
)
_CSS_VAR_DECL_LINE_RE = re.compile(r"(?:^|[{;\s])--[\w-]+\s*:")

# Typography
_FONT_SIZE_RE = re.compile(r"\bfont-size\s*:\s*([^;}\"']+)", re.IGNORECASE)
_HARDCODED_FONT_SIZE_VAL_RE = re.compile(r"\b\d*\.?\d+(?:px|rem|em|pt)\b", re.IGNORECASE)
_FONT_WEIGHT_RE = re.compile(r"\bfont-weight\s*:\s*([^;}\"']+)", re.IGNORECASE)

# Borders & radii
_BORDER_PROP_RE = re.compile(
    r"\b(border|border-top|border-right|border-bottom|border-left|border-width|border-style)\s*:\s*([^;}\"']+)",
    re.IGNORECASE,
)
_BORDER_RADIUS_RE = re.compile(r"\bborder-radius\s*:\s*([^;}\"']+)", re.IGNORECASE)
_TRIVIAL_BORDER_VALUES = {"none", "0", "0px", "0rem", "inherit", "initial", "unset", "transparent"}

# Icon libraries
_ICON_IMPORT_RE = re.compile(r"""(?:from|import)\s*["']([^"']+)["']""")
_KNOWN_ICON_LIB_PREFIXES = (
    "@lucide/",
    "lucide-vue",
    "lucide-react",
    "@heroicons/",
    "@fortawesome/",
    "bootstrap-icons",
    "remixicon",
    "phosphor-vue",
    "phosphor-react",
    "@tabler/icons",
    "react-icons",
    "vue-material-design-icons",
    "@mdi/",
)

# Unicode emojis & pseudo-icons (including variation selector U+FE0F)
_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001F9FF"
    r"\U00002600-\U000027BF"
    r"\U00002300-\U000023FF"
    r"\U00002B00-\U00002BFF"
    r"\U0001FA00-\U0001FAFF]\uFE0F?"
)

# CSS hygiene & LLM anti-patterns
_INLINE_STYLE_RE = re.compile(r"""\bstyle\s*=\s*["'][^"']+["']""", re.IGNORECASE)
_IMPORTANT_RE = re.compile(r"!important\b", re.IGNORECASE)
_FONT_FAMILY_RE = re.compile(r"\bfont-family\s*:\s*([^;]+)", re.IGNORECASE)
_Z_INDEX_RE = re.compile(r"\bz-index\s*:\s*(\d+)\b", re.IGNORECASE)

# React / CSS-in-JS camelCase properties
_JS_FONT_FAMILY_RE = re.compile(r"""\bfontFamily\s*:\s*["']([^"']+)["']""")
_JS_FONT_SIZE_RE = re.compile(r"""\bfontSize\s*:\s*(?:["']([^"']+)["']|(\d+))""")
_JS_FONT_WEIGHT_RE = re.compile(r"""\bfontWeight\s*:\s*(?:["']([^"']+)["']|(\d+))""")
_JS_BORDER_RE = re.compile(r"""\b(border|borderTop|borderRight|borderBottom|borderLeft|borderWidth|borderStyle)\s*:\s*["']([^"']+)["']""")
_JS_BORDER_RADIUS_RE = re.compile(r"""\bborderRadius\s*:\s*(?:["']([^"']+)["']|(\d+))""")
_JS_Z_INDEX_RE = re.compile(r"""\bzIndex\s*:\s*(\d+)\b""")

# Tailwind arbitrary utility classes (active only when tailwind is enabled)
_TAILWIND_ARBITRARY_COLOR_RE = re.compile(
    r"\b(?:bg|text|border|ring|outline|fill|stroke|from|via|to|shadow|decoration|accent|caret)-\["
    r"(?:#[0-9a-fA-F]{3,8}|rgba?\([^]]+\)|hsla?\([^]]+\)|oklch\([^]]+\))\]"
)
_TAILWIND_ARBITRARY_SIZE_RE = re.compile(r"\btext-\[\d*\.?\d+(?:px|rem|em|pt)\]")
_TAILWIND_ARBITRARY_WEIGHT_RE = re.compile(r"\bfont-\[\d{3}\]")
_TAILWIND_ARBITRARY_RADIUS_RE = re.compile(r"\brounded(?:-[trblse]{1,2})?-\[\d*\.?\d+(?:px|rem|em|%|pt)\]")
_TAILWIND_ARBITRARY_Z_RE = re.compile(r"\bz-\[(\d+)\]")

# SVG & A11y
_SVG_OPEN_RE = re.compile(r"<svg\b([^>]*)>", re.IGNORECASE)
_IMG_TAG_RE = re.compile(r"<img\b([^>]*)>", re.IGNORECASE)
_NON_SEMANTIC_CLICK_RE = re.compile(
    r"<(?:div|span)\b([^>]*(?:@click|v-on:click|onClick)\s*=[^>]*)>",
    re.IGNORECASE,
)
_ICON_BUTTON_RE = re.compile(
    r"<button\b([^>]*)>\s*<(?:svg|[A-Z]\w*Icon)\b",
    re.IGNORECASE,
)

_TEMPLATE_EXTS = set(WEB_TEMPLATE_EXTS)
_STYLE_EXTS = set(WEB_STYLE_EXTS)
_JSX_EXTS = {".tsx", ".jsx"}
_JS_STYLE_EXTS = {".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs"}


def _strip_comments_for_line(line: str, in_css_comment: bool, in_html_comment: bool) -> Tuple[str, bool, bool]:
    """Return active code portion of a line and updated multiline comment flags."""
    out = []
    i = 0
    n = len(line)
    while i < n:
        if in_css_comment:
            end = line.find("*/", i)
            if end == -1:
                return "".join(out), True, in_html_comment
            in_css_comment = False
            i = end + 2
        elif in_html_comment:
            end = line.find("-->", i)
            if end == -1:
                return "".join(out), in_css_comment, True
            in_html_comment = False
            i = end + 3
        else:
            if line.startswith("/*", i):
                in_css_comment = True
                i += 2
            elif line.startswith("<!--", i):
                in_html_comment = True
                i += 4
            elif line.startswith("//", i):
                break
            else:
                out.append(line[i])
                i += 1
    return "".join(out), in_css_comment, in_html_comment


def _add_issue(
    issues: List[dict],
    suppressions: dict,
    line_no: int,
    rule: str,
    matched: str,
    message: str,
) -> bool:
    if is_suppressed(suppressions, line_no, rule):
        return False
    issues.append({
        "line_no": line_no,
        "rule": rule,
        "matched": matched,
        "message": message,
    })
    return True


def scan_design_file(
    filepath: Path,
    is_token_file: bool,
    defined_tokens: Set[str],
    rules_cfg: Dict[str, bool],
    allowed_unicode: Set[str],
    max_z_index: int = 100,
    deprecated_tokens: Optional[Set[str]] = None,
    typography_token_prefix: str = "--fs-",
    font_weight_token_prefix: str = "--fw-",
    allowed_font_weights: Optional[Set[str]] = None,
    border_token_prefix: str = "--border-",
    radius_token_prefix: str = "--radius-",
    allow_clamp: bool = True,
    icon_library: str = "",
    max_svg_lines: int = 20,
    tailwind_enabled: bool = False,
) -> dict:
    """Scan a single frontend file for design system, icon, CSS hygiene, and a11y issues."""
    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return {"issues": [], "css_vars_used": 0, "hardcoded_colors": 0, "unicode_icons": 0, "undefined_tokens": 0}

    ext = filepath.suffix.lower()
    is_jsx = ext in _JSX_EXTS
    if is_jsx:
        content = strip_jsx_comments(content)

    lines = content.splitlines()
    suppressions = parse_suppressions(lines)
    is_template = ext in _TEMPLATE_EXTS
    is_style = ext in _STYLE_EXTS
    is_js_style = ext in _JS_STYLE_EXTS
    deprecated = deprecated_tokens or set()
    allowed_fw = {str(w).strip().lower() for w in (allowed_font_weights or set())}
    expected_icon_lib = icon_library.strip()

    issues: List[dict] = []
    css_vars_used = 0
    hardcoded_colors = 0
    unicode_icons = 0
    undefined_tokens = 0

    in_css_comment = False
    in_html_comment = False
    svg_start_line: Optional[int] = None

    for line_no, raw_line in enumerate(lines, start=1):
        line, in_css_comment, in_html_comment = _strip_comments_for_line(
            raw_line, in_css_comment, in_html_comment
        )
        if not line.strip():
            continue

        # Track CSS var() usage, undefined tokens, deprecated tokens & literal fallbacks
        for var_m in _CSS_VAR_RE.finditer(line):
            var_name = var_m.group(1)
            css_vars_used += 1
            if rules_cfg.get("deprecated_tokens", True) and deprecated and var_name in deprecated:
                _add_issue(
                    issues, suppressions, line_no, "deprecated-token", var_name,
                    f"CSS variable `{var_name}` is deprecated; migrate to a current design token."
                )
            elif (
                rules_cfg.get("undefined_tokens", True)
                and defined_tokens
                and var_name not in defined_tokens
            ):
                if _add_issue(
                    issues, suppressions, line_no, "undefined-token", var_name,
                    f"CSS variable `{var_name}` is not defined in project token files."
                ):
                    undefined_tokens += 1

        if rules_cfg.get("token_fallback", True):
            for fb_m in _CSS_VAR_FALLBACK_RE.finditer(line):
                _add_issue(
                    issues, suppressions, line_no, "token-literal-fallback", fb_m.group(0),
                    f"Literal color fallback `{fb_m.group(2)}` in `var({fb_m.group(1)}, ...)`; remove it to avoid masking missing tokens."
                )

        is_token_decl = is_token_file and bool(_CSS_VAR_DECL_LINE_RE.search(line))
        color_scan_line = _DATA_IMAGE_RE.sub("", line)

        # Hardcoded colors (allowed only in CSS custom property declarations inside token files)
        if not is_token_decl and rules_cfg.get("hardcoded_colors", True):
            # Remove var(--x, fallback) spans already handled by token-literal-fallback
            clean_color_line = _CSS_VAR_FALLBACK_RE.sub("", color_scan_line)
            if _HEX_CONTEXT_RE.search(clean_color_line):
                for m in _HEX_RE.finditer(clean_color_line):
                    if _add_issue(
                        issues, suppressions, line_no, "hardcoded-color", m.group(0).lower(),
                        f"Hardcoded hex color `{m.group(0)}`; use a CSS token `var(--*)` from main.css."
                    ):
                        hardcoded_colors += 1
            for pattern in (_RGB_RE, _HSL_RE, _OKLCH_RE, _COLOR_MIX_RE):
                for m in pattern.finditer(clean_color_line):
                    if _add_issue(
                        issues, suppressions, line_no, "hardcoded-color", m.group(0).lower(),
                        f"Hardcoded color `{m.group(0)}`; use a CSS token `var(--*)` from main.css."
                    ):
                        hardcoded_colors += 1
            for m in _NAMED_COLOR_PROP_RE.finditer(clean_color_line):
                if _add_issue(
                    issues, suppressions, line_no, "hardcoded-color", m.group(1).lower(),
                    f"Named CSS color `{m.group(1)}`; use a CSS token `var(--*)` from main.css."
                ):
                    hardcoded_colors += 1

        # Disallowed icon library check
        if expected_icon_lib and rules_cfg.get("icon_library", True):
            for imp_m in _ICON_IMPORT_RE.finditer(line):
                pkg = imp_m.group(1)
                if pkg == expected_icon_lib or pkg.startswith(expected_icon_lib + "/"):
                    continue
                if any(pkg == p or pkg.startswith(p) for p in _KNOWN_ICON_LIB_PREFIXES):
                    _add_issue(
                        issues, suppressions, line_no, "disallowed-icon-library", pkg,
                        f"Icon import from `{pkg}` does not match configured `icon_library` (`{expected_icon_lib}`)."
                    )

        # Unicode emojis / pseudo-icons
        if rules_cfg.get("unicode_icons", True):
            for m in _EMOJI_RE.finditer(line):
                char = m.group(0)
                if char in allowed_unicode:
                    continue
                if _add_issue(
                    issues, suppressions, line_no, "unicode-icon", char,
                    f"Unicode symbol/emoji `{char}` used in UI; replace with an SVG icon."
                ):
                    unicode_icons += 1

        # SVG viewBox & large inline SVG check
        if is_template:
            if rules_cfg.get("svg_viewbox", True):
                for m in _SVG_OPEN_RE.finditer(line):
                    attrs = m.group(1)
                    if "viewbox" not in attrs.lower():
                        _add_issue(
                            issues, suppressions, line_no, "svg-missing-viewbox", "<svg>",
                            "Inline `<svg>` is missing a `viewBox` attribute."
                        )
            if rules_cfg.get("large_inline_svg", True):
                if svg_start_line is None and _SVG_OPEN_RE.search(line):
                    if "</svg>" not in line.lower():
                        svg_start_line = line_no
                elif svg_start_line is not None and "</svg>" in line.lower():
                    svg_lines = line_no - svg_start_line + 1
                    if svg_lines > max_svg_lines:
                        _add_issue(
                            issues, suppressions, svg_start_line, "large-inline-svg",
                            f"<svg> ({svg_lines} lines)",
                            f"Inline `<svg>` spans {svg_lines} lines (> {max_svg_lines}); use `{expected_icon_lib or 'icon library'}` or an asset file."
                        )
                    svg_start_line = None

        # Inline styles in templates (HTML/Vue style="..." and React JSX style={{...}})
        if is_template and rules_cfg.get("inline_styles", True):
            for m in _INLINE_STYLE_RE.finditer(line):
                _add_issue(
                    issues, suppressions, line_no, "inline-style", m.group(0)[:60],
                    "Static inline `style=\"...\"` detected; move styles to CSS using design tokens."
                )
            if is_jsx:
                for m in JSX_INLINE_STYLE_RE.finditer(line):
                    _add_issue(
                        issues, suppressions, line_no, "inline-style", m.group(0)[:60],
                        "JSX inline `style={{...}}` detected; move styles to CSS or token-based classes."
                    )

        # React / CSS-in-JS camelCase typography & z-index
        if is_js_style and not is_token_decl:
            if rules_cfg.get("hardcoded_font", True):
                jfm = _JS_FONT_FAMILY_RE.search(line)
                if jfm and "var(" not in jfm.group(1).lower() and "inherit" not in jfm.group(1).lower():
                    _add_issue(
                        issues, suppressions, line_no, "hardcoded-font", jfm.group(0)[:60],
                        "Hardcoded `fontFamily`; use a typography token `var(--font-*)`."
                    )
            if rules_cfg.get("font_size", True):
                jfsm = _JS_FONT_SIZE_RE.search(line)
                if jfsm:
                    val = (jfsm.group(1) or f"{jfsm.group(2)}px").strip()
                    val_lower = val.lower()
                    is_token_val = f"var({typography_token_prefix.lower()}" in val_lower or val_lower in ("inherit", "initial", "unset")
                    is_allowed_clamp = allow_clamp and val_lower.startswith("clamp(")
                    if not is_token_val and not is_allowed_clamp and _HARDCODED_FONT_SIZE_VAL_RE.search(val):
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-font-size", f"fontSize: {val[:40]}",
                            f"Hardcoded `fontSize: {val}`; use a typography token `var({typography_token_prefix}*)`."
                        )
            if rules_cfg.get("z_index_magic", True):
                jzm = _JS_Z_INDEX_RE.search(line)
                if jzm and int(jzm.group(1)) > max_z_index:
                    _add_issue(
                        issues, suppressions, line_no, "magic-z-index", jzm.group(0),
                        f"Magic `{jzm.group(0)}` (> {max_z_index}); use a layer token `var(--z-*)`."
                    )
            if rules_cfg.get("font_weight", True):
                jfw = _JS_FONT_WEIGHT_RE.search(line)
                if jfw:
                    val = (jfw.group(1) or jfw.group(2)).strip()
                    val_lower = val.lower()
                    is_token_val = f"var({font_weight_token_prefix.lower()}" in val_lower or val_lower in ("inherit", "initial", "unset")
                    if not is_token_val and val_lower not in allowed_fw:
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-font-weight", f"fontWeight: {val}",
                            f"Hardcoded `fontWeight: {val}`; use a token `var({font_weight_token_prefix}*)` or allowed scale."
                        )
            if rules_cfg.get("hardcoded_border", True):
                jb = _JS_BORDER_RE.search(line)
                if jb:
                    prop, val = jb.group(1), jb.group(2).strip()
                    val_lower = val.lower()
                    is_token_val = f"var({border_token_prefix.lower()}" in val_lower or "var(--color-border" in val_lower
                    if val_lower not in _TRIVIAL_BORDER_VALUES and not is_token_val:
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-border", f"{prop}: {val[:40]}",
                            f"Hardcoded `{prop}: {val}`; use a border token `var({border_token_prefix}*)`."
                        )
            if rules_cfg.get("hardcoded_border_radius", True):
                jbr = _JS_BORDER_RADIUS_RE.search(line)
                if jbr:
                    val = (jbr.group(1) or f"{jbr.group(2)}px").strip()
                    val_lower = val.lower()
                    is_token_val = f"var({radius_token_prefix.lower()}" in val_lower
                    if val_lower not in _TRIVIAL_BORDER_VALUES and not is_token_val:
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-border-radius", f"borderRadius: {val[:30]}",
                            f"Hardcoded `borderRadius: {val}`; use a radius token `var({radius_token_prefix}*)`."
                        )

        # Tailwind arbitrary values (only when enabled)
        if tailwind_enabled and is_template and rules_cfg.get("tailwind_arbitrary", True):
            for m in _TAILWIND_ARBITRARY_COLOR_RE.finditer(line):
                if _add_issue(
                    issues, suppressions, line_no, "tailwind-arbitrary-color", m.group(0),
                    f"Arbitrary Tailwind color `{m.group(0)}`; define and use a theme token instead."
                ):
                    hardcoded_colors += 1
            for m in _TAILWIND_ARBITRARY_SIZE_RE.finditer(line):
                _add_issue(
                    issues, suppressions, line_no, "tailwind-arbitrary-font-size", m.group(0),
                    f"Arbitrary Tailwind font size `{m.group(0)}`; use a typography scale token."
                )
            for m in _TAILWIND_ARBITRARY_WEIGHT_RE.finditer(line):
                _add_issue(
                    issues, suppressions, line_no, "tailwind-arbitrary-font-weight", m.group(0),
                    f"Arbitrary Tailwind font weight `{m.group(0)}`; use a typography weight class/token."
                )
            for m in _TAILWIND_ARBITRARY_RADIUS_RE.finditer(line):
                _add_issue(
                    issues, suppressions, line_no, "tailwind-arbitrary-radius", m.group(0),
                    f"Arbitrary Tailwind border radius `{m.group(0)}`; use a radius scale token."
                )
            for m in _TAILWIND_ARBITRARY_Z_RE.finditer(line):
                if int(m.group(1)) > max_z_index:
                    _add_issue(
                        issues, suppressions, line_no, "magic-z-index", m.group(0),
                        f"Magic Tailwind `{m.group(0)}` (> {max_z_index}); use a layer token."
                    )

        # !important banned everywhere in the app (CSS, SCSS, Vue, inline styles)
        if rules_cfg.get("important", True) and _IMPORTANT_RE.search(line):
            _add_issue(
                issues, suppressions, line_no, "important-override", "!important",
                "Avoid `!important`; fix selector specificity or token hierarchy instead."
            )

        # Hardcoded font-family, font-size & magic z-index (allowed only in token declarations)
        if is_style and not is_token_decl:
            if rules_cfg.get("hardcoded_font", True):
                fm = _FONT_FAMILY_RE.search(line)
                if fm and "var(" not in fm.group(1).lower() and "inherit" not in fm.group(1).lower():
                    _add_issue(
                        issues, suppressions, line_no, "hardcoded-font", fm.group(0)[:60],
                        "Hardcoded `font-family`; use a typography token `var(--font-*)`."
                    )
            if rules_cfg.get("font_size", True):
                fsm = _FONT_SIZE_RE.search(line)
                if fsm:
                    val = fsm.group(1).strip()
                    val_lower = val.lower()
                    is_token_val = f"var({typography_token_prefix.lower()}" in val_lower or val_lower in ("inherit", "initial", "unset")
                    is_allowed_clamp = allow_clamp and val_lower.startswith("clamp(")
                    if not is_token_val and not is_allowed_clamp and _HARDCODED_FONT_SIZE_VAL_RE.search(val):
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-font-size", f"font-size: {val[:40]}",
                            f"Hardcoded `font-size: {val}`; use a typography token `var({typography_token_prefix}*)`."
                        )
            if rules_cfg.get("font_weight", True):
                fwm = _FONT_WEIGHT_RE.search(line)
                if fwm:
                    val = fwm.group(1).strip()
                    val_lower = val.lower()
                    is_token_val = f"var({font_weight_token_prefix.lower()}" in val_lower or val_lower in ("inherit", "initial", "unset")
                    if not is_token_val and val_lower not in allowed_fw:
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-font-weight", f"font-weight: {val[:30]}",
                            f"Hardcoded `font-weight: {val}`; use a typography weight token `var({font_weight_token_prefix}*)`."
                        )
            if rules_cfg.get("hardcoded_border", True):
                bm = _BORDER_PROP_RE.search(line)
                if bm:
                    prop, val = bm.group(1), bm.group(2).strip()
                    val_lower = val.lower()
                    is_token_val = f"var({border_token_prefix.lower()}" in val_lower or "var(--color-border" in val_lower
                    if val_lower not in _TRIVIAL_BORDER_VALUES and not is_token_val:
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-border", f"{prop}: {val[:40]}",
                            f"Hardcoded `{prop}: {val}`; use a border token `var({border_token_prefix}*)`."
                        )
            if rules_cfg.get("hardcoded_border_radius", True):
                brm = _BORDER_RADIUS_RE.search(line)
                if brm:
                    val = brm.group(1).strip()
                    val_lower = val.lower()
                    is_token_val = f"var({radius_token_prefix.lower()}" in val_lower
                    if val_lower not in _TRIVIAL_BORDER_VALUES and not is_token_val:
                        _add_issue(
                            issues, suppressions, line_no, "hardcoded-border-radius", f"border-radius: {val[:30]}",
                            f"Hardcoded `border-radius: {val}`; use a radius token `var({radius_token_prefix}*)`."
                        )
            if rules_cfg.get("z_index_magic", True):
                zm = _Z_INDEX_RE.search(line)
                if zm and int(zm.group(1)) > max_z_index:
                    _add_issue(
                        issues, suppressions, line_no, "magic-z-index", zm.group(0),
                        f"Magic `{zm.group(0)}` (> {max_z_index}); use a layer token `var(--z-*)`."
                    )

        # Basic A11y checks in templates
        if is_template and rules_cfg.get("a11y_basic", True):
            for m in _IMG_TAG_RE.finditer(line):
                attrs = m.group(1).lower()
                if "alt=" not in attrs:
                    _add_issue(
                        issues, suppressions, line_no, "a11y-img-alt", "<img>",
                        "`<img>` element is missing an `alt` attribute."
                    )
            for m in _NON_SEMANTIC_CLICK_RE.finditer(line):
                attrs = m.group(1).lower()
                if "role=" not in attrs and "tabindex" not in attrs:
                    _add_issue(
                        issues, suppressions, line_no, "a11y-clickable-non-semantic", m.group(0)[:50],
                        "Clickable `<div>`/`<span>` without `role`/`tabindex`; prefer `<button>`."
                    )
            for m in _ICON_BUTTON_RE.finditer(line):
                attrs = m.group(1).lower()
                if "aria-label" not in attrs and "title=" not in attrs:
                    _add_issue(
                        issues, suppressions, line_no, "a11y-icon-button", "<button>",
                        "Icon-only `<button>` is missing `aria-label` or `title`."
                    )

    return {
        "issues": issues,
        "css_vars_used": css_vars_used,
        "hardcoded_colors": hardcoded_colors,
        "unicode_icons": unicode_icons,
        "undefined_tokens": undefined_tokens,
    }
