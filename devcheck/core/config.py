"""Configuration management and automatic project stack detection.

Loads settings from checklist.toml or pyproject.toml [tool.checklist].
All project-specific parameters live in configuration; no values are hardcoded.
"""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional
from ..design.tokens import discover_tokens_files
from .discovery import WEB_ALL_EXTS

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore


DEFAULT_CONFIG: Dict[str, Any] = {
    "checklist": {
        "use_gitignore": True,
        "target_dirs": ["backend", "frontend/src", "scripts"],
        "exclude_dirs": [".git", ".venv", "venv", "node_modules", "dist", "site", "__pycache__", "build", ".next"],
        "exclude_files": ["vite.config.js", "vite.config.ts"],
    },
    "frameworks": {
        "frontend": "auto",  # auto | vue | react | svelte | none
        "backend": "auto",   # auto | python | node | none
        "tailwind": "auto",  # auto | true | false
    },
    "auto_fixers": {
        "py_imports": True,
        "web_imports": True,
    },
    "auditors": {
        "language": True,
        "hardcoded": True,
        "docs": True,
        "design": True,
    },
    "language": {
        "strict_english": True,
        "custom_allowed_words": [],
    },
    "hardcoded": {
        "allow_localhost": True,
        "allowlist_patterns": [],
    },
    "docs": {
        "docs_dirs": ["docs"],
        "backend_dirs": ["backend/app", "backend", "app"],
        "frontend_dirs": ["frontend/src", "src"],
        "excluded_dirs": [".git", ".venv", "venv", "node_modules", "dist", "site", "__pycache__", "build", ".next"],
        "excluded_files": [],
        "env_ignore": [],
        "collections": [],
    },
    "design": {
        "tokens_files": [],
        "extensions": list(WEB_ALL_EXTS),
        "min_contrast_aa": 4.5,
        "min_contrast_large": 3.0,
        "contrast_pairs": [],
        "allowed_unicode": [],
        "max_z_index": 100,
        "max_svg_lines": 20,
        "icon_library": "",
        "tailwind": "auto",
        "exempt_files": [],
        "require_exempt_reason": True,
        "deprecated_tokens": [],
        "color_token_prefixes": [],
        "typography_token_prefix": "--fs-",
        "font_weight_token_prefix": "--fw-",
        "allowed_font_weights": [],
        "typography_tokens": [],
        "border_token_prefix": "--border-",
        "radius_token_prefix": "--radius-",
        "allow_clamp": True,
        "rules": {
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
        },
    },
    "dead_code": {
        "enabled": False,
        "severity": "warning",
        "check_unreferenced_components": True,
        "check_unimported_scripts": True,
        "check_unused_functions": True,
        "entry_points": [],
        "exclude_decorators": [],
    },
}

_KNOWN_DIR_PATTERNS = [
    "backend", "frontend/src", "frontend", "src", "app", "lib", "scripts",
    "api", "server", "packages", "modules",
]


def _merge_config(base: dict, overlay: dict) -> None:
    for key, value in overlay.items():
        if isinstance(value, dict) and key in base and isinstance(base[key], dict):
            _merge_config(base[key], value)
        else:
            base[key] = value


def _read_package_json(root: Path) -> Dict[str, Any]:
    """Read package.json dependencies from project root or frontend/."""
    deps: Dict[str, str] = {}
    for candidate in (root / "package.json", root / "frontend" / "package.json"):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8", errors="ignore"))
                deps.update(data.get("dependencies", {}))
                deps.update(data.get("devDependencies", {}))
            except Exception:
                continue
    return deps


def detect_project_stack(root_dir: Path) -> Dict[str, Any]:
    """Auto-detect frontend/backend frameworks, Tailwind, and icon library from project manifests."""
    root = root_dir.resolve()
    deps = _read_package_json(root)

    frontend = "none"
    if "vue" in deps or "nuxt" in deps:
        frontend = "vue"
    elif "react" in deps or "next" in deps:
        frontend = "react"
    elif "svelte" in deps:
        frontend = "svelte"
    else:
        for ext, fw in ((".vue", "vue"), (".tsx", "react"), (".jsx", "react"), (".svelte", "svelte")):
            if any(root.glob(f"**/*{ext}")):
                frontend = fw
                break

    tailwind = "tailwindcss" in deps
    if not tailwind:
        tailwind = any(
            (root / cfg_name).exists() or (root / "frontend" / cfg_name).exists()
            for cfg_name in ("tailwind.config.js", "tailwind.config.ts", "tailwind.config.mjs", "tailwind.config.cjs")
        )

    icon_library = ""
    for candidate in ("lucide-react", "lucide-vue-next", "@lucide/vue", "react-icons", "@heroicons/react", "@heroicons/vue"):
        if candidate in deps:
            icon_library = candidate
            break

    backend = "none"
    pyproject = root / "pyproject.toml"
    if pyproject.is_file() or (root / "requirements.txt").is_file() or (root / "backend").is_dir():
        backend = "python"
    elif any(k in deps for k in ("express", "fastify", "nestjs", "@nestjs/core")):
        backend = "node"

    return {
        "frontend": frontend,
        "backend": backend,
        "tailwind": tailwind,
        "icon_library": icon_library,
    }


def resolve_tailwind_enabled(cfg: Dict[str, Any], root_dir: Path) -> bool:
    """Resolve whether Tailwind arbitrary-value rules should run."""
    setting = cfg.get("design", {}).get("tailwind", "auto")
    if setting == "auto":
        setting = cfg.get("frameworks", {}).get("tailwind", "auto")
    if isinstance(setting, bool):
        return setting
    if isinstance(setting, str):
        val = setting.strip().lower()
        if val == "true":
            return True
        if val == "false":
            return False
    return detect_project_stack(root_dir)["tailwind"]


def load_config(root_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Load configuration from checklist.toml or pyproject.toml [tool.checklist]."""
    root = (root_dir or Path.cwd()).resolve()
    config = deepcopy(DEFAULT_CONFIG)

    custom_toml = root / "checklist.toml"
    if custom_toml.exists():
        try:
            data = tomllib.loads(custom_toml.read_text(encoding="utf-8"))
            if "checklist" in data and isinstance(data["checklist"], dict):
                _merge_config(config, data["checklist"])
            _merge_config(config, data)
            return config
        except Exception as e:
            print(f"⚠️ Error parsing checklist.toml: {e}")

    pyproject_toml = root / "pyproject.toml"
    if pyproject_toml.exists():
        try:
            data = tomllib.loads(pyproject_toml.read_text(encoding="utf-8"))
            if "tool" in data and "checklist" in data["tool"]:
                _merge_config(config, data["tool"]["checklist"])
                return config
        except Exception:
            pass

    return config


def detect_target_dirs(root_dir: Path) -> List[str]:
    """Scan project root for common directory patterns and return existing ones."""
    root = root_dir.resolve()
    found: List[str] = []
    for pattern in _KNOWN_DIR_PATTERNS:
        if (root / pattern).is_dir():
            found.append(pattern)
    return found or ["."]


def _format_toml_list(items: List[str]) -> str:
    return ", ".join(f'"{item}"' for item in items)


def _generate_toml_content(
    target_dirs: List[str],
    tokens_files: Optional[List[str]] = None,
    stack: Optional[Dict[str, Any]] = None,
) -> str:
    stack_info = stack or {"frontend": "auto", "backend": "auto", "tailwind": False, "icon_library": ""}
    dirs_str = _format_toml_list(target_dirs)
    tokens_str = _format_toml_list(tokens_files or [])
    tw_str = "true" if stack_info.get("tailwind") else "false"
    icon_lib = stack_info.get("icon_library", "")
    frontend = stack_info.get("frontend", "auto")
    backend = stack_info.get("backend", "auto")

    return f"""# Checklist Configuration (checklist.toml)

[checklist]
use_gitignore = true
target_dirs = [{dirs_str}]
exclude_dirs = [".git", ".venv", "venv", "node_modules", "dist", "site", "__pycache__", "build", ".next"]
exclude_files = ["vite.config.js", "vite.config.ts"]

[checklist.frameworks]
frontend = "{frontend}"
backend = "{backend}"
tailwind = {tw_str}

[checklist.auto_fixers]
py_imports = true
web_imports = true

[checklist.auditors]
language = true
hardcoded = true
docs = true
design = true

[checklist.language]
strict_english = true
custom_allowed_words = []

[checklist.hardcoded]
allow_localhost = true
allowlist_patterns = []

[checklist.docs]
docs_dirs = ["docs"]
backend_dirs = ["backend/app", "backend", "app"]
frontend_dirs = ["frontend/src", "src"]
excluded_files = []
env_ignore = []
collections = []

[checklist.design]
# Auto-detected or manual token CSS files (main.css / tokens.css / variables.css / globals.css)
tokens_files = [{tokens_str}]
extensions = [".vue", ".css", ".scss", ".ts", ".js", ".tsx", ".jsx", ".svelte", ".html"]
min_contrast_aa = 4.5
max_z_index = 100
typography_token_prefix = "--fs-"
font_weight_token_prefix = "--fw-"
allowed_font_weights = []
border_token_prefix = "--border-"
radius_token_prefix = "--radius-"
icon_library = "{icon_lib}"
tailwind = {tw_str}

[checklist.dead_code]
enabled = false
severity = "warning"
check_unreferenced_components = true
check_unimported_scripts = true
check_unused_functions = true
entry_points = []
exclude_decorators = []
"""


def init_config_file(root_dir: Optional[Path] = None) -> Path:
    """Create a checklist.toml with auto-detected target directories, tokens, and stack."""
    root = (root_dir or Path.cwd()).resolve()
    toml_path = root / "checklist.toml"
    if not toml_path.exists():
        detected_dirs = detect_target_dirs(root)
        detected_stack = detect_project_stack(root)
        detected_tokens = [
            p.relative_to(root).as_posix()
            for p in discover_tokens_files(root)
            if root in p.parents
        ]
        content = _generate_toml_content(detected_dirs, detected_tokens, detected_stack)
        toml_path.write_text(content, encoding="utf-8")
        print(f"✨ Created configuration file at: {toml_path}")
        print(f"   Auto-detected target directories: {detected_dirs}")
        print(
            f"   Auto-detected stack: frontend={detected_stack['frontend']}, "
            f"backend={detected_stack['backend']}, tailwind={detected_stack['tailwind']}"
        )
        if detected_tokens:
            print(f"   Auto-detected design tokens: {detected_tokens}")
    else:
        print(f"ℹ️ Configuration file already exists at: {toml_path}")
    return toml_path
