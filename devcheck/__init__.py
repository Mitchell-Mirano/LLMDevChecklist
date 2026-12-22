"""Dev quality and codebase checklist suite with shared core and framework adapters."""

from .gitignore import GitIgnoreFilter
from .core import (
    Finding,
    DependencyGraph,
    DEFAULT_CONFIG,
    load_config,
    init_config_file,
    detect_project_stack,
    detect_target_dirs,
    generate_llm_prompt,
)
from .frameworks.python import clean_py_imports, detect_inline_imports, check_python_dead_code
from .frameworks.web import clean_web_imports, check_web_dead_code
from .check_code_language import check_code_language
from .check_hardcoded import check_hardcoded
from .verify_docs import verify_docs
from .design import check_design

AUTO_FIXERS = {
    "py_imports": clean_py_imports,
    "web_imports": clean_web_imports,
}

LLM_AUDITORS = {
    "language": check_code_language,
    "hardcoded": check_hardcoded,
    "docs": verify_docs,
    "design": check_design,
}

__all__ = [
    "GitIgnoreFilter",
    "Finding",
    "DependencyGraph",
    "DEFAULT_CONFIG",
    "load_config",
    "init_config_file",
    "detect_project_stack",
    "detect_target_dirs",
    "clean_py_imports",
    "detect_inline_imports",
    "check_python_dead_code",
    "clean_web_imports",
    "check_web_dead_code",
    "check_code_language",
    "check_hardcoded",
    "verify_docs",
    "check_design",
    "AUTO_FIXERS",
    "LLM_AUDITORS",
    "generate_llm_prompt",
]
