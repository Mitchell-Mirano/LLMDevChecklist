"""Web framework adapters and JS/TS/JSX/TSX/Vue import cleaner."""

from .imports import clean_web_imports
from .dead_code import check_web_dead_code
from .vue import VUE_ADAPTER, extract_vue_script
from .react import REACT_ADAPTER, JSX_INLINE_STYLE_RE, strip_jsx_comments

__all__ = [
    "clean_web_imports",
    "check_web_dead_code",
    "VUE_ADAPTER",
    "extract_vue_script",
    "REACT_ADAPTER",
    "JSX_INLINE_STYLE_RE",
    "strip_jsx_comments",
]
