"""Vue Single File Component (.vue) helpers and adapter metadata."""

import re
from typing import Optional, Tuple
from ..base import FrameworkAdapter

VUE_ADAPTER = FrameworkAdapter(
    name="vue",
    extensions=(".vue", ".ts", ".js", ".mjs", ".cjs"),
    entry_point_patterns=(
        "main.js", "main.ts", "App.vue", "router/index.*", "routes/**", "views/**", "pages/**",
    ),
    style_extensions=(".css", ".scss", ".sass", ".less", ".vue"),
)

_SCRIPT_TAG_RE = re.compile(r"(<script[^>]*>)([\s\S]*?)(</script>)", re.IGNORECASE)


def extract_vue_script(content: str) -> Tuple[str, Optional[Tuple[int, int]], Optional[Tuple[str, str]]]:
    """Extract the inner script content, character span, and open/close tags from a .vue SFC."""
    match = _SCRIPT_TAG_RE.search(content)
    if not match:
        return "", None, None
    return match.group(2), match.span(2), (match.group(1), match.group(3))
