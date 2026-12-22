"""Consolidate and clean Python top-level imports, and detect inline imports.

Distinguishes real inline imports inside functions/methods/classes from
intentional `if TYPE_CHECKING:` blocks.
"""

import ast
from pathlib import Path
from typing import List, Optional, Tuple
from ...core.discovery import PYTHON_EXTS, discover_files, to_relative_path
from ...gitignore import GitIgnoreFilter
from ..base import FrameworkAdapter

PYTHON_ADAPTER = FrameworkAdapter(
    name="python",
    extensions=PYTHON_EXTS,
    entry_point_patterns=("__main__.py", "main.py", "app.py", "cli.py", "manage.py", "wsgi.py", "asgi.py", "tests/**"),
)


def _is_type_checking_guard(test_node: ast.AST) -> bool:
    """Return True when an `if` condition checks `TYPE_CHECKING`."""
    if isinstance(test_node, ast.Name) and test_node.id == "TYPE_CHECKING":
        return True
    if isinstance(test_node, ast.Attribute) and test_node.attr == "TYPE_CHECKING":
        return True
    return False


class ImportVisitor(ast.NodeVisitor):
    """AST visitor separating top-level, guarded, TYPE_CHECKING, and inline imports."""

    def __init__(self) -> None:
        self.imports: List[Tuple[ast.AST, bool, bool]] = []
        self.inline_imports: List[Tuple[ast.AST, str]] = []
        self.type_checking_imports: List[Tuple[ast.AST, str]] = []
        self.current_scope: List[str] = ["module"]
        self.in_module_try_except: bool = False
        self.in_type_checking: bool = False
        self.saw_sys_path_setup: bool = False

    def visit_Expr(self, node: ast.Expr) -> None:
        try:
            code_str = ast.unparse(node)
            if "sys.path" in code_str or "load_dotenv" in code_str:
                self.saw_sys_path_setup = True
        except Exception:
            pass
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        if _is_type_checking_guard(node.test):
            prev = self.in_type_checking
            self.in_type_checking = True
            for stmt in node.body:
                self.visit(stmt)
            self.in_type_checking = prev
            for stmt in node.orelse:
                self.visit(stmt)
            return
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        prev_try = self.in_module_try_except
        if self.current_scope == ["module"]:
            self.in_module_try_except = True
        self.generic_visit(node)
        self.in_module_try_except = prev_try

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.current_scope.append(f"func_{node.name}")
        self.generic_visit(node)
        self.current_scope.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.current_scope.append(f"async_func_{node.name}")
        self.generic_visit(node)
        self.current_scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.current_scope.append(f"class_{node.name}")
        self.generic_visit(node)
        self.current_scope.pop()

    def _record_import(self, node: ast.AST) -> None:
        is_top = (
            self.current_scope == ["module"]
            and not self.saw_sys_path_setup
            and not self.in_type_checking
        )
        is_guarded = self.in_module_try_except or self.saw_sys_path_setup or self.in_type_checking
        self.imports.append((node, is_top, is_guarded))

        if self.in_type_checking:
            self.type_checking_imports.append((node, "TYPE_CHECKING"))
        elif self.current_scope != ["module"]:
            self.inline_imports.append((node, self.current_scope[-1]))

    def visit_Import(self, node: ast.Import) -> None:
        self._record_import(node)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._record_import(node)
        self.generic_visit(node)


def unparse_import(node: ast.AST) -> str:
    if isinstance(node, ast.Import):
        names = [f"{a.name} as {a.asname}" if a.asname else a.name for a in node.names]
        return f"import {', '.join(names)}"
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        level = "." * node.level
        names = [f"{a.name} as {a.asname}" if a.asname else a.name for a in node.names]
        return f"from {level}{module} import {', '.join(names)}"
    return ""


def clean_file_imports(filepath: Path, fix: bool = True) -> bool:
    try:
        content = filepath.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(filepath))
    except Exception:
        return False

    visitor = ImportVisitor()
    visitor.visit(tree)

    if not visitor.imports:
        return False

    lines = content.splitlines()
    remove_lines = set()
    unified_import_strings: List[str] = []
    seen_imports = set()

    for node, is_top, is_guarded in visitor.imports:
        if not is_top or is_guarded:
            continue
        imp_str = unparse_import(node)
        if imp_str:
            if imp_str not in seen_imports:
                seen_imports.add(imp_str)
                unified_import_strings.append(imp_str)
            end_line = node.end_lineno or node.lineno
            for lineno in range(node.lineno, end_line + 1):
                remove_lines.add(lineno)

    if not remove_lines:
        return False

    if not fix:
        return True

    insert_idx = 0
    in_docstring = False
    docstring_quote = None

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx == 0 and (stripped.startswith("#!") or "coding" in stripped):
            insert_idx = idx + 1
            continue
        if not stripped or stripped.startswith("#"):
            if insert_idx == idx:
                insert_idx = idx + 1
            continue
        if not in_docstring and (stripped.startswith('"""') or stripped.startswith("'''")):
            quote = stripped[:3]
            if stripped.count(quote) >= 2 and len(stripped) > 3:
                insert_idx = idx + 1
                continue
            in_docstring = True
            docstring_quote = quote
            continue
        if in_docstring:
            if docstring_quote and docstring_quote in stripped:
                in_docstring = False
                insert_idx = idx + 1
            continue
        break

    new_lines = [line for idx, line in enumerate(lines, start=1) if idx not in remove_lines]
    import_block = "\n".join(unified_import_strings)
    result_lines = new_lines[:insert_idx] + [import_block] + new_lines[insert_idx:]
    new_content = "\n".join(result_lines) + "\n"

    if new_content != content:
        filepath.write_text(new_content, encoding="utf-8")
        return True
    return False


def detect_inline_imports(filepath: Path, root_dir: Optional[Path] = None) -> List[dict]:
    """Detect imports inside functions/methods/classes (excluding `if TYPE_CHECKING:`)."""
    findings: List[dict] = []
    try:
        content = filepath.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(filepath))
    except Exception:
        return findings

    visitor = ImportVisitor()
    visitor.visit(tree)

    root = (root_dir or Path.cwd()).resolve()
    rel_path = to_relative_path(filepath, root)

    for node, scope_desc in visitor.inline_imports:
        imp_str = unparse_import(node)
        if imp_str:
            findings.append({
                "file": rel_path,
                "line_no": node.lineno,
                "scope": scope_desc,
                "import_statement": imp_str,
            })

    return findings


def clean_py_imports(
    target_dirs: Optional[List[str]] = None,
    fix: bool = True,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    exclude_dirs: tuple = (),
    exclude_files: tuple = (),
) -> dict:
    """Consolidate top-level Python imports and collect inline-import audit warnings."""
    root = (root_dir or Path.cwd()).resolve()
    files = discover_files(
        target_dirs=target_dirs,
        extensions=PYTHON_EXTS,
        ignore_filter=ignore_filter,
        root_dir=root,
        exclude_dirs=exclude_dirs,
        exclude_files=exclude_files,
        default_candidates=("backend", "app", "scripts"),
    )

    modified_files: List[str] = []
    all_inline_imports: List[dict] = []

    for filepath in files:
        if clean_file_imports(filepath, fix=fix):
            modified_files.append(to_relative_path(filepath, root))
        all_inline_imports.extend(detect_inline_imports(filepath, root_dir=root))

    return {
        "total_files": len(files),
        "modified_count": len(modified_files),
        "modified_files": modified_files,
        "inline_imports": all_inline_imports,
    }
