"""React (.tsx, .jsx) helpers and adapter metadata."""

import re
from ..base import FrameworkAdapter

REACT_ADAPTER = FrameworkAdapter(
    name="react",
    extensions=(".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs"),
    entry_point_patterns=(
        "main.tsx", "main.jsx", "index.tsx", "index.jsx", "App.tsx", "App.jsx",
        "pages/**", "app/**/page.*", "app/**/layout.*", "routes/**",
    ),
    style_extensions=(".css", ".scss", ".sass", ".less"),
)

# Matches JSX inline style objects: style={{ ... }}
JSX_INLINE_STYLE_RE = re.compile(r"\bstyle\s*=\s*\{\{([^}]*)\}\}", re.DOTALL)

# Matches JSX comments: {/* ... */}
_JSX_COMMENT_RE = re.compile(r"\{\s*/\*[\s\S]*?\*/\s*\}")


def strip_jsx_comments(content: str) -> str:
    """Remove JSX block comments ({/* ... */}) while preserving line count."""
    def _replace(match: re.Match) -> str:
        return "\n" * match.group(0).count("\n")

    return _JSX_COMMENT_RE.sub(_replace, content)
