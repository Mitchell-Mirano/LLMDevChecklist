"""Output formatters for terminal text, JSON, and LLM-ready Markdown prompts."""

from typing import Dict
from ..design.inventory import format_inventory_markdown


def generate_llm_prompt(audit_results: Dict) -> str:
    """Format diagnostic audit findings into a GitHub-flavored Markdown prompt for LLMs."""
    md = ["# 🤖 Checklist Action Items for LLM / AI Assistant\n"]
    md.append("Automated checks have completed. Please review and resolve the following findings:\n")

    has_issues = False

    # 1. Language Audit Findings
    lang = audit_results.get("language", {})
    if lang.get("total_issues", 0) > 0:
        has_issues = True
        md.append("### 🌐 1. Language & Naming Conventions (Enforce English Code/Comments)")
        for file_path, issues in lang.get("issues_by_file", {}).items():
            for line_no, category, details in issues:
                md.append(f"- [ ] [{file_path}:L{line_no}](file://{file_path}#L{line_no}) - **{category}**: {details}")
        md.append("")

    # 2. Hardcoded Secrets / IPs / Paths
    hardcoded = audit_results.get("hardcoded", {})
    if hardcoded.get("total_issues", 0) > 0:
        has_issues = True
        md.append("### 🔍 2. Hardcoded Secrets, IPs & Absolute Paths")
        for file_path, issues in hardcoded.get("issues_by_file", {}).items():
            for issue in issues:
                line_no = issue["line_no"]
                md.append(
                    f"- [ ] [{file_path}:L{line_no}](file://{file_path}#L{line_no}) "
                    f"- **{issue['type']}**: `{issue['matched']}` in line: `{issue['line']}`"
                )
        md.append("")

    # 3. Documentation Coverage
    docs = audit_results.get("docs", {})
    if docs.get("total_issues", 0) > 0:
        has_issues = True
        md.append("### 📚 3. Documentation Coverage & Alignment")
        modules = docs.get("modules", {})
        for name, path in modules.get("undocumented_backend", []):
            md.append(f"- [ ] Undocumented Backend Module: [{name}](file://{path})")
        for name, path in modules.get("undocumented_frontend", []):
            md.append(f"- [ ] Undocumented Frontend Module: [{name}](file://{path})")
        for name, path in modules.get("undocumented_deploy_scripts", []):
            md.append(f"- [ ] Undocumented Deploy Script: [{name}](file://{path})")
        for name in modules.get("stale_doc_modules", []):
            md.append(f"- [ ] Stale Doc Reference: `{name}`")
        md.append("")

    # 4. Inline Import Warnings (Python)
    inline_imports = audit_results.get("inline_imports", [])
    if inline_imports:
        has_issues = True
        md.append("### 📦 4. Inline Imports (PEP 8: move to top-level or confirm intentional)")
        for imp in inline_imports:
            md.append(
                f"- [ ] [{imp['file']}:L{imp['line_no']}](file://{imp['file']}#L{imp['line_no']}) "
                f"- `{imp['import_statement']}` inside `{imp['scope']}`"
            )
        md.append("")

    # 5. Unused Web Imports
    unused_web = audit_results.get("unused_web_imports", [])
    if unused_web:
        has_issues = True
        md.append("### 🧹 5. Unused Web Imports (JS/TS/JSX/TSX/Vue)")
        for item in unused_web:
            if isinstance(item, dict):
                md.append(
                    f"- [ ] [{item['file']}](file://{item['file']}) "
                    f"- unused `{item['symbol']}` from `{item['module']}`"
                )
            else:
                md.append(f"- [ ] unused `{item[1]}` from `{item[0]}`")
        md.append("")

    # 6. Design System, Contrast & SVG Icons
    design = audit_results.get("design", {})
    if design.get("total_issues", 0) > 0 or design.get("inventory"):
        has_issues = True
        metrics = design.get("metrics", {})
        tokens_files = metrics.get("tokens_files", [])
        tokens_hint = f" (tokens source: {', '.join(tokens_files)})" if tokens_files else ""
        md.append(f"### 🎨 6. Design System, Contrast & SVG Icons{tokens_hint}")
        for file_path, issues in design.get("issues_by_file", {}).items():
            for issue in issues:
                line_no = issue["line_no"]
                md.append(
                    f"- [ ] [{file_path}:L{line_no}](file://{file_path}#L{line_no}) "
                    f"- **{issue['rule']}** (`{issue['matched']}`): {issue['message']}"
                )
        for pair in design.get("contrast", {}).get("checked_pairs", []):
            if pair.get("status") == "FAIL":
                md.append(
                    f"- [ ] **wcag-contrast** (`{pair['theme']}`): `{pair['fg_token']}` ({pair['fg_value']}) "
                    f"on `{pair['bg_token']}` ({pair['bg_value']}) has ratio **{pair['ratio']}:1** (requires >= 4.5:1 AA)"
                )
        if design.get("inventory"):
            md.append("")
            md.append(format_inventory_markdown(design["inventory"]))
        md.append("")

    # 7. Dead Code Warnings (reserved for Phase 3)
    dead_code = audit_results.get("dead_code", {})
    if dead_code.get("total_issues", 0) > 0:
        has_issues = True
        md.append("### 🪦 7. Dead Code Warnings (verify before removing)")
        for file_path, issues in dead_code.get("issues_by_file", {}).items():
            for issue in issues:
                line_no = issue.get("line_no", 1)
                md.append(
                    f"- [ ] [{file_path}:L{line_no}](file://{file_path}#L{line_no}) "
                    f"- **{issue['rule']}** (`{issue['matched']}`): {issue['message']}"
                )
        md.append("")

    if not has_issues:
        md.append("🎉 **No diagnostic issues found! Codebase is 100% clean and compliant.**")

    return "\n".join(md)
