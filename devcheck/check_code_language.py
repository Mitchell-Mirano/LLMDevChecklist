#!/usr/bin/env python3
"""Audit codebase language conventions to enforce English code symbols and comments.

Supports Python (.py) and web files (.vue, .ts, .js, .tsx, .jsx, .mjs, .cjs).
"""

import ast
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence
from .core.discovery import PYTHON_EXTS, WEB_SCRIPT_EXTS, discover_files, to_relative_path
from .frameworks.web.react import strip_jsx_comments
from .frameworks.web.vue import extract_vue_script
from .gitignore import GitIgnoreFilter

SPANISH_VERB_PATTERNS = [
    r"\bobtener_", r"\bcrear_", r"\bguardar_", r"\beliminar_", r"\bcalcular_",
    r"\bgenerar_", r"\bprocesar_", r"\bcargar_", r"\benviar_", r"\bbuscar_",
    r"\bvalidar_", r"\bactualizar_", r"\blimpiar_", r"\bconsultar_", r"\bdescargar_",
    r"Obtener\b", r"Crear\b", r"Guardar\b", r"Eliminar\b", r"Calcular\b",
    r"Generar\b", r"Procesar\b", r"Cargar\b", r"Enviar\b", r"Buscar\b",
]

SPANISH_NOUN_PATTERNS = [
    r"\busuario\b", r"\busuarios\b", r"\bfecha\b", r"\bfechas\b", r"\brespuesta\b",
    r"\brespuestas\b", r"\bpregunta\b", r"\bpreguntas\b", r"\bencuesta\b", r"\bencuestas\b",
    r"\bproceso\b", r"\bprocesos\b", r"\bcorreo\b", r"\bcorreos\b", r"\bclave\b",
    r"\bclaves\b", r"\bcontrasena\b", r"\bcontraseña\b", r"\bdatos\b", r"\btabla\b",
    r"\blista_\b", r"\brango\b", r"\bpromedio\b", r"\bcolaborador\b", r"\bcolaboradores\b",
    r"\bnombre_\b", r"\bestado_\b",
]

SPANISH_SYMBOL_REGEX = re.compile(
    "|".join(SPANISH_VERB_PATTERNS + SPANISH_NOUN_PATTERNS),
    re.IGNORECASE,
)

SPANISH_COMMENT_WORDS = {
    "el", "la", "los", "las", "una", "unos", "unas", "de", "del", "en", "para",
    "por", "con", "sin", "sobre", "entre", "desde", "hasta", "hacia", "según", "durante",
    "mediante", "como", "más", "menos", "pero", "sino", "aunque", "donde", "cuando",
    "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas", "aquel", "aquella",
    "método", "metodo", "función", "funcion", "clase", "parámetro", "parametro", "retorna", "devuelve",
    "guarda", "obtiene", "calcula", "crea", "elimina", "actualiza", "consulta", "registro",
    "proceso", "usuario", "usuarios", "dinámico", "dinamico", "entorno", "inicial", "sembrado",
    "respuesta", "respuestas", "pregunta", "preguntas", "encuesta", "encuestas", "datos",
    "tabla", "lista", "rango", "promedio", "hacer", "recopilamos", "identificar", "quiénes",
    "quienes", "mismo", "misma", "lógica", "logica", "solicitud", "validar", "verificar", "comprobar",
    "cargar", "descargar", "generar", "limpiar", "despacho", "envío", "envio", "hitos", "duración",
    "duracion", "avance", "pendientes", "finalizado", "días", "dias", "aprox", "completaron",
    "elegibles", "participantes", "solamente", "ambos", "cada", "después", "despues", "antes",
    "luego", "todavía", "todavia", "siempre", "nunca", "ejemplo", "ejemplos", "archivo", "archivos",
    "carpeta", "ruta", "rutas", "salida", "entrada", "peticiones",
}

_JSX_COMMENT_TEXT_RE = re.compile(r"\{\s*/\*([\s\S]*?)\*/\s*\}")


def extract_comments_from_line(line: str, is_python: bool = True) -> Optional[str]:
    symbol = "#" if is_python else "//"
    if symbol in line:
        code_part, comment_part = line.split(symbol, 1)
        if code_part.count("'") % 2 == 0 and code_part.count('"') % 2 == 0:
            return comment_part.strip()
    return None


def is_spanish_comment(comment_text: str, allowed_words: set) -> str:
    tokens = re.findall(r"\b[a-zA-ZáéíóúñÁÉÍÓÚÑ]+\b", comment_text.lower())
    for token in tokens:
        if token in allowed_words:
            continue
        if token in SPANISH_COMMENT_WORDS:
            return token
    return ""


def audit_python_file(filepath: Path, allowed_words: set) -> list:
    issues = []
    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return issues

    for line_idx, line in enumerate(content.splitlines(), start=1):
        comment = extract_comments_from_line(line, is_python=True)
        if comment:
            matched_word = is_spanish_comment(comment, allowed_words)
            if matched_word:
                issues.append((line_idx, f"Comment in Spanish ('{matched_word}')", line.strip()[:100]))

    try:
        tree = ast.parse(content)

        class SymbolVisitor(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                match = SPANISH_SYMBOL_REGEX.search(node.name)
                if match and match.group(0).lower() not in allowed_words:
                    issues.append((node.lineno, f"Function Name ('{node.name}')", f"Contains Spanish term '{match.group(0)}'"))
                for arg in node.args.args:
                    arg_match = SPANISH_SYMBOL_REGEX.search(arg.arg)
                    if arg_match and arg_match.group(0).lower() not in allowed_words:
                        issues.append((node.lineno, f"Parameter Name ('{arg.arg}') in '{node.name}'", f"Contains Spanish term '{arg_match.group(0)}'"))
                self.generic_visit(node)

            def visit_AsyncFunctionDef(self, node):
                self.visit_FunctionDef(node)

            def visit_ClassDef(self, node):
                match = SPANISH_SYMBOL_REGEX.search(node.name)
                if match and match.group(0).lower() not in allowed_words:
                    issues.append((node.lineno, f"Class Name ('{node.name}')", f"Contains Spanish term '{match.group(0)}'"))
                self.generic_visit(node)

            def visit_Name(self, node):
                if isinstance(node.ctx, ast.Store):
                    match = SPANISH_SYMBOL_REGEX.search(node.id)
                    if match and len(node.id) > 4 and match.group(0).lower() not in allowed_words:
                        issues.append((node.lineno, f"Variable Assignment ('{node.id}')", f"Contains Spanish term '{match.group(0)}'"))
                self.generic_visit(node)

        SymbolVisitor().visit(tree)
    except Exception:
        pass

    return issues


def audit_web_file(filepath: Path, allowed_words: set) -> list:
    issues = []
    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return issues

    ext = filepath.suffix.lower()
    if ext == ".vue":
        script_text, span, _tags = extract_vue_script(content)
        if not script_text or span is None:
            return issues
        base_line = content[: span[0]].count("\n") + 1
    else:
        script_text = content
        base_line = 1

    # Check JSX block comments ({/* ... */}) before stripping them
    if ext in (".tsx", ".jsx"):
        for m in _JSX_COMMENT_TEXT_RE.finditer(script_text):
            matched_word = is_spanish_comment(m.group(1), allowed_words)
            if matched_word:
                line_no = base_line + script_text[: m.start()].count("\n")
                issues.append((line_no, f"JSX Comment in Spanish ('{matched_word}')", m.group(0).strip()[:100]))
        script_text = strip_jsx_comments(script_text)

    for i, line in enumerate(script_text.splitlines()):
        line_no = base_line + i
        comment = extract_comments_from_line(line, is_python=False)
        if comment:
            matched_word = is_spanish_comment(comment, allowed_words)
            if matched_word:
                issues.append((line_no, f"JS/TS Comment in Spanish ('{matched_word}')", line.strip()[:100]))

        decl_match = re.search(r"\b(?:const|let|var|function|async function)\s+([a-zA-Z0-9_$]+)", line)
        if decl_match:
            symbol = decl_match.group(1)
            match = SPANISH_SYMBOL_REGEX.search(symbol)
            if match and match.group(0).lower() not in allowed_words:
                issues.append((line_no, f"JS/TS Symbol ('{symbol}')", f"Contains Spanish term '{match.group(0)}'"))

    return issues


def check_code_language(
    target_dirs: Optional[List[str]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    custom_allowed_words: Sequence[str] = (),
    exclude_dirs: Sequence[str] = (),
    exclude_files: Sequence[str] = (),
) -> dict:
    """Audit Python and web files (.vue/.ts/.js/.tsx/.jsx/.mjs/.cjs) for Spanish symbols or comments."""
    root = (root_dir or Path.cwd()).resolve()
    allowed_words = {w.lower() for w in custom_allowed_words}
    all_exts = PYTHON_EXTS + WEB_SCRIPT_EXTS

    files = discover_files(
        target_dirs=target_dirs,
        extensions=all_exts,
        ignore_filter=ignore_filter,
        root_dir=root,
        exclude_dirs=exclude_dirs,
        exclude_files=exclude_files,
    )

    issues_by_file: Dict[str, list] = {}
    for filepath in files:
        if filepath.suffix.lower() == ".py":
            file_issues = audit_python_file(filepath, allowed_words)
        else:
            file_issues = audit_web_file(filepath, allowed_words)
        if file_issues:
            issues_by_file[to_relative_path(filepath, root)] = file_issues

    return {
        "total_files": len(files),
        "flagged_files_count": len(issues_by_file),
        "total_issues": sum(len(v) for v in issues_by_file.values()),
        "issues_by_file": issues_by_file,
    }


def main() -> None:
    res = check_code_language(target_dirs=sys.argv[1:])
    print("🌐 Auditing Codebase Language (Enforcing English Code Conventions)...\n")
    for file_path, issues in res["issues_by_file"].items():
        print(f"📁 \033[1m{file_path}\033[0m")
        for line_no, category, details in issues[:10]:
            print(f"   Line {line_no} [{category}]: {details}")
        if len(issues) > 10:
            print(f"   ... (+{len(issues) - 10} more warnings)")
        print()
    print(f"Summary: {res['total_issues']} notice(s) across {res['flagged_files_count']} file(s).")
    sys.exit(0 if res["total_issues"] == 0 else 1)


if __name__ == "__main__":
    main()
