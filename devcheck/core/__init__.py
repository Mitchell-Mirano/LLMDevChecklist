"""Core shared infrastructure for devcheck."""

from .findings import Finding
from .discovery import (
    WEB_TEMPLATE_EXTS,
    WEB_SCRIPT_EXTS,
    WEB_STYLE_EXTS,
    WEB_ALL_EXTS,
    PYTHON_EXTS,
    discover_files,
)
from .graph import DependencyGraph
from .config import DEFAULT_CONFIG, load_config, init_config_file, detect_project_stack, detect_target_dirs
from .reporters import generate_llm_prompt

__all__ = [
    "Finding",
    "WEB_TEMPLATE_EXTS",
    "WEB_SCRIPT_EXTS",
    "WEB_STYLE_EXTS",
    "WEB_ALL_EXTS",
    "PYTHON_EXTS",
    "discover_files",
    "DependencyGraph",
    "DEFAULT_CONFIG",
    "load_config",
    "init_config_file",
    "detect_project_stack",
    "detect_target_dirs",
    "generate_llm_prompt",
]
