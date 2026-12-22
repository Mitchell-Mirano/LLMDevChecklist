# 🛠️ LLM Dev Checklist & Code Quality Suite

A modular, zero-heavy-dependency Python library and CLI tool for auditing and cleaning AI/LLM-generated code across **Python**, **Vue.js**, **React**, **TypeScript/JavaScript**, **Tailwind CSS**, and **LaTeX Thesis** projects.

---

## 📥 Installation

```bash
# Using uv / pip from GitHub
pip install git+https://github.com/Mitchell-Mirano/LLMDevChecklist.git

# Or as a global CLI tool with pipx
pipx install git+https://github.com/Mitchell-Mirano/LLMDevChecklist.git
```

Available CLI commands:
```bash
devcheck --help        # Code quality, design system & dead-code suite
tesischeck --help      # UNMSM LaTeX thesis manuscript validator
```

---

## 🏗️ Architecture

```text
devcheck/
├── core/                  # Shared infrastructure (config, discovery, findings, graph, reporters)
├── frameworks/
│   ├── web/               # Vue, React (.tsx/.jsx), TS/JS import cleaner & dead-code graph
│   └── python/            # AST import consolidator, inline import & dead-code detector
├── design/                # Colors, WCAG contrast, typography, borders, inventory, icons, a11y
├── check_code_language.py # English naming & comments auditor (Python + Web)
├── check_hardcoded.py     # Secrets, IPs & absolute paths auditor (Python + Web)
├── verify_docs.py         # Fully configurable docs-vs-code alignment auditor
└── cli.py                 # CLI entrypoint
```

---

## 🚀 Features

- **Configurable via `checklist.toml` / `pyproject.toml`**: Zero hardcoded project-specific values.
- **Smart Stack Auto-Detection (`devcheck init`)**: Detects `target_dirs`, design token files, `vue`/`react`/`svelte`, `tailwindcss`, `icon_library`, and `python`/`node` from `package.json` and `pyproject.toml`.
- **Web Import Cleaner (`clean_web_imports`)**: Consolidates duplicate imports and reports unused symbols in `.vue`, `.ts`, `.js`, `.tsx`, `.jsx`, `.mjs`, `.cjs`. Supports `import type`, `import * as`, multiline imports, and preserves side-effect imports.
- **Python Import Cleaner (`clean_py_imports`)**: Consolidates top-level imports and flags inline imports inside functions/methods/classes (ignoring `if TYPE_CHECKING:` blocks).
- **Design System & A11y Auditor (`check_design`)**:
  - **Colors & WCAG 2.1 Contrast**: Tokenization rate, duplicate/deprecated/undefined tokens, literal fallbacks, alpha-composited contrast ratios (`AA`, `AA Large`, `AAA`).
  - **Typography & Borders**: `font-family`, `font-size`, `font-weight`, `border`, `border-radius`, and `z-index` (CSS/SCSS/Vue + React `style={{...}}` camelCase + Tailwind arbitrary classes).
  - **Consolidated Inventory (`--inventory`)**: Single report of all unique colors, font families, font sizes, font weights, borders, and border radii used across the project.
  - **Icons & Basic A11y**: Unicode emojis, icon library enforcement, SVG `viewBox`, large inline SVGs, `<img>` alt, non-semantic clickable elements, icon-only button labels.
- **Dead Code Warnings (`--dead-code`)**:
  - **Frontend**: Unreferenced components/modules via import graph (resolves relative paths, barrel `index.*`, dynamic `import()`, and `tsconfig.json` aliases).
  - **Backend**: Unimported Python modules and unused top-level functions/classes (with framework decorator and entry-point allowlists).
- **Output Formats**: `text` (terminal), `json` (CI/CD), `llm` (actionable Markdown prompt for AI agents).

---

## ⚙️ Configuration (`checklist.toml`)

```bash
devcheck init
```

```toml
[checklist]
use_gitignore = true
target_dirs = ["backend", "frontend/src", "scripts"]
exclude_dirs = [".git", ".venv", "venv", "node_modules", "dist", "site", "__pycache__", "build", ".next"]
exclude_files = ["vite.config.js", "vite.config.ts"]

[checklist.frameworks]
frontend = "auto"   # auto | vue | react | svelte | none
backend = "auto"    # auto | python | node | none
tailwind = "auto"   # auto | true | false

[checklist.design]
tokens_files = []
extensions = [".vue", ".css", ".scss", ".ts", ".js", ".tsx", ".jsx", ".svelte", ".html"]
min_contrast_aa = 4.5
max_z_index = 100
typography_token_prefix = "--fs-"
font_weight_token_prefix = "--fw-"
allowed_font_weights = []
border_token_prefix = "--border-"
radius_token_prefix = "--radius-"
icon_library = ""
tailwind = "auto"

[checklist.dead_code]
enabled = false
severity = "warning"
check_unreferenced_components = true
check_unimported_scripts = true
check_unused_functions = true
entry_points = []
exclude_decorators = []

[checklist.docs]
docs_dirs = ["docs"]
backend_dirs = ["backend/app", "backend", "app"]
frontend_dirs = ["frontend/src", "src"]
excluded_files = []
env_ignore = []
collections = []
```

---

## 💻 CLI Commands (`devcheck`)

```bash
# Setup
devcheck init                                  # Create checklist.toml with auto-detected stack

# Auto-Fixers (Import Cleaners)
devcheck fix                                   # Clean Python & Vue/React/TS/JS imports
devcheck fix --dry-run -v                      # Preview changes and list unused imports

# Diagnostic Audits
devcheck audit                                 # Summary of all auditors
devcheck audit --dead-code -v                  # Include dead-code warnings (detailed)
devcheck audit --format llm                    # Markdown action prompt for AI agents
devcheck audit --format json                   # JSON output for CI/CD

# Design System Audit & Inventory
devcheck design --inventory                    # Full audit + colors/fonts/weights/borders inventory
devcheck design --only colors,typography       # Run subset of rules
devcheck design --only borders --inventory     # Focus on borders + full inventory
devcheck design --format llm                   # LLM-ready design cleanup prompt

# Combined (Fixers + Audit)
devcheck run --dead-code --format llm          # Fix imports, then run full audit for AI agents
```

---

## 📝 Thesis Checker (`tesischeck`)

A separate validation suite for LaTeX thesis manuscripts enforcing UNMSM guidelines:

```bash
tesischeck --target /path/to/latex/project
tesischeck --target /path/to/latex/project --format json
```

---

## 🧪 Tests

```bash
uv run python -m unittest discover tests -v
uv run python -m unittest discover tests/test_devcheck -v
uv run python -m unittest discover tests/test_tesischeck -v
```
