#!/usr/bin/env python3
"""CLI entrypoint for Dev Quality Checklist (devcheck)."""

import argparse
import json
import sys
from pathlib import Path
from .core.config import init_config_file, load_config, resolve_tailwind_enabled
from .core.reporters import generate_llm_prompt
from .frameworks.python import clean_py_imports, check_python_dead_code
from .frameworks.web import clean_web_imports, check_web_dead_code
from .check_code_language import check_code_language
from .check_hardcoded import check_hardcoded
from .verify_docs import verify_docs
from .design import check_design, format_inventory_text
from .gitignore import GitIgnoreFilter


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="devcheck",
        description="🛠️ Dev Quality Checklist: Automated import fixers & AI-agent diagnostic auditors.",
    )
    subparsers = parser.add_subparsers(dest="mode", help="Command mode to execute")

    subparsers.add_parser(
        "init",
        help="[Setup] Create checklist.toml with auto-detected stack, directories, and design tokens",
    )

    fix_parser = subparsers.add_parser(
        "fix",
        help="[File Modifying] Run deterministic auto-fixers (Python & Vue/React/TS/JS imports)",
    )
    fix_parser.add_argument("paths", nargs="*", help="Specific files or directories to fix")
    fix_parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files")
    fix_parser.add_argument("--verbose", "-v", action="store_true", help="Show detailed modified & unused import lists")
    fix_parser.add_argument("--no-gitignore", action="store_true", help="Disable .gitignore rules exclusion")

    audit_parser = subparsers.add_parser(
        "audit",
        help="[Read Only] Run diagnostic auditors (language, hardcoded secrets, docs, design, inline & unused imports)",
    )
    audit_parser.add_argument("paths", nargs="*", help="Specific files or directories to audit")
    audit_parser.add_argument("--format", choices=["text", "json", "llm"], default="text", help="Output format")
    audit_parser.add_argument("--llm", action="store_true", help="Shortcut for --format llm")
    audit_parser.add_argument("--verbose", "-v", action="store_true", help="Print line-by-line detailed findings")
    audit_parser.add_argument("--dead-code", action="store_true", help="Run dead-code warnings (unreferenced components, unimported scripts, unused functions)")
    audit_parser.add_argument("--no-gitignore", action="store_true", help="Disable .gitignore rules exclusion")

    design_parser = subparsers.add_parser(
        "design",
        help="[Read Only] Run design system auditor (colors, typography, borders, WCAG contrast, icons, a11y)",
    )
    design_parser.add_argument("paths", nargs="*", help="Specific files or directories to audit")
    design_parser.add_argument("--only", help="Comma-separated categories: colors,typography,borders,contrast,icons,a11y")
    design_parser.add_argument("--inventory", action="store_true", help="Include consolidated inventory of colors, fonts, sizes, weights, and borders")
    design_parser.add_argument("--format", choices=["text", "json", "llm"], default="text", help="Output format")
    design_parser.add_argument("--llm", action="store_true", help="Shortcut for --format llm")
    design_parser.add_argument("--verbose", "-v", action="store_true", help="Print line-by-line detailed findings")
    design_parser.add_argument("--no-gitignore", action="store_true", help="Disable .gitignore rules exclusion")

    run_parser = subparsers.add_parser(
        "run",
        help="[Combined] Run auto-fixers first, followed by diagnostic auditors",
    )
    run_parser.add_argument("paths", nargs="*", help="Specific files or directories to process")
    run_parser.add_argument("--dry-run", action="store_true", help="Preview fixes without modifying files")
    run_parser.add_argument("--format", choices=["text", "json", "llm"], default="text", help="Output format")
    run_parser.add_argument("--llm", action="store_true", help="Shortcut for --format llm")
    run_parser.add_argument("--verbose", "-v", action="store_true", help="Print detailed file-by-file results")
    run_parser.add_argument("--dead-code", action="store_true", help="Run dead-code warnings (unreferenced components, unimported scripts, unused functions)")
    run_parser.add_argument("--no-gitignore", action="store_true", help="Disable .gitignore rules exclusion")

    args = parser.parse_args()
    root = Path.cwd()

    if args.mode == "init":
        init_config_file(root)
        sys.exit(0)

    mode = args.mode or "run"
    cfg = load_config(root)
    chk_cfg = cfg.get("checklist", {})
    exclude_dirs = tuple(chk_cfg.get("exclude_dirs", []))
    exclude_files = tuple(chk_cfg.get("exclude_files", []))

    cli_paths = getattr(args, "paths", [])
    if cli_paths:
        target_dirs = cli_paths
    else:
        configured_dirs = chk_cfg.get("target_dirs", ["backend", "frontend/src", "scripts"])
        target_dirs = [d for d in configured_dirs if (root / d).exists() or Path(d).exists()] or ["."]

    no_gitignore = getattr(args, "no_gitignore", False) or not chk_cfg.get("use_gitignore", True)
    dry_run = getattr(args, "dry_run", False)
    verbose = getattr(args, "verbose", False)

    output_format = "llm" if getattr(args, "llm", False) else getattr(args, "format", "text")
    is_json = output_format == "json"
    ignore_filter = None if no_gitignore else GitIgnoreFilter(root)

    # Resolve Tailwind auto-detection once for design checks
    design_cfg = dict(cfg.get("design", {}))
    design_cfg["tailwind"] = resolve_tailwind_enabled(cfg, root)

    if not is_json:
        print("======================================================================")
        print(f"🛠️  LLM DEV CHECKLIST SUITE — Mode: {mode.upper()}")
        print("======================================================================")
        print(f"📍 Root Directory: {root}")
        print(f"🎯 Target Paths:   {', '.join(target_dirs)}")
        print(f"🛡️  .gitignore Filter: {'Disabled' if no_gitignore else 'Enabled'}")
        if dry_run:
            print("⚠️  Dry Run Active: No files will be modified on disk.")
        print("----------------------------------------------------------------------\n")

    json_output: dict = {}

    # ── CATEGORY 1: AUTOMATED FIXERS ──────────────────────────────────────────
    if mode in ("fix", "run"):
        label = "Checking for import cleanups (Dry Run)" if dry_run else "Executing Import Auto-Fixers"
        if not is_json:
            print(f"⚡ [1/2] {label}...")

        py_res = clean_py_imports(
            target_dirs=target_dirs,
            fix=not dry_run,
            ignore_filter=ignore_filter,
            root_dir=root,
            exclude_dirs=exclude_dirs,
            exclude_files=exclude_files,
        )
        web_res = clean_web_imports(
            target_dirs=target_dirs,
            fix=not dry_run,
            ignore_filter=ignore_filter,
            root_dir=root,
            exclude_dirs=exclude_dirs,
            exclude_files=exclude_files,
        )

        if not is_json:
            print(f"   • Python Imports: Scanned {py_res['total_files']} files | Modified/Fixable: {py_res['modified_count']}")
            if py_res.get("inline_imports"):
                print(f"   • ⚠️  Inline Imports Detected: {len(py_res['inline_imports'])} import(s) inside functions/methods")
            if verbose and py_res["modified_files"]:
                for f in py_res["modified_files"]:
                    print(f"     └─ [Py Import] {f}")

            print(
                f"   • Web Imports (Vue/React/TS/JS): Scanned {web_res['total_files']} files | "
                f"Modified/Fixable: {web_res['modified_count']} | Unused: {len(web_res['unused_imports'])}"
            )
            if verbose:
                for f in web_res["modified_files"]:
                    print(f"     └─ [Web Import] {f}")
                for item in web_res["unused_imports"]:
                    print(f"     └─ [Unused] {item['file']}: {item['symbol']} from '{item['module']}'")
            print()

        json_output["fix"] = {"py_imports": py_res, "web_imports": web_res}

    # ── CATEGORY 2: DIAGNOSTIC AUDITORS ───────────────────────────────────────
    if mode in ("audit", "run"):
        if not is_json:
            print("🧠 [2/2] Running Context-Aware Diagnostic Auditors...")

        auditors_cfg = cfg.get("auditors", {})
        lang_cfg = cfg.get("language", {})
        hard_cfg = cfg.get("hardcoded", {})

        lang_res = (
            check_code_language(
                target_dirs=target_dirs,
                ignore_filter=ignore_filter,
                root_dir=root,
                custom_allowed_words=lang_cfg.get("custom_allowed_words", []),
                exclude_dirs=exclude_dirs,
                exclude_files=exclude_files,
            )
            if auditors_cfg.get("language", True)
            else {"total_files": 0, "flagged_files_count": 0, "total_issues": 0, "issues_by_file": {}}
        )
        hard_res = (
            check_hardcoded(
                target_dirs=target_dirs,
                ignore_filter=ignore_filter,
                root_dir=root,
                allow_localhost=hard_cfg.get("allow_localhost", True),
                allowlist_patterns=hard_cfg.get("allowlist_patterns", []),
                exclude_dirs=exclude_dirs,
                exclude_files=exclude_files,
            )
            if auditors_cfg.get("hardcoded", True)
            else {"total_files": 0, "flagged_files_count": 0, "total_issues": 0, "issues_by_file": {}}
        )
        docs_res = (
            verify_docs(root_dir=root, docs_cfg=cfg.get("docs", {}), ignore_filter=ignore_filter)
            if auditors_cfg.get("docs", True)
            else {"total_issues": 0, "modules": {}, "env_vars": {}, "database": {}}
        )
        design_res = (
            check_design(
                target_dirs=target_dirs,
                ignore_filter=ignore_filter,
                root_dir=root,
                design_cfg=design_cfg,
            )
            if auditors_cfg.get("design", True)
            else {"total_files": 0, "flagged_files_count": 0, "total_issues": 0, "issues_by_file": {}, "metrics": {}, "contrast": {"checked_pairs": [], "failures_count": 0}}
        )

        if "fix" in json_output:
            inline_imports = json_output["fix"]["py_imports"].get("inline_imports", [])
            unused_web_imports = json_output["fix"]["web_imports"].get("unused_imports", [])
        else:
            py_scan = clean_py_imports(target_dirs=target_dirs, fix=False, ignore_filter=ignore_filter, root_dir=root, exclude_dirs=exclude_dirs, exclude_files=exclude_files)
            web_scan = clean_web_imports(target_dirs=target_dirs, fix=False, ignore_filter=ignore_filter, root_dir=root, exclude_dirs=exclude_dirs, exclude_files=exclude_files)
            inline_imports = py_scan.get("inline_imports", [])
            unused_web_imports = web_scan.get("unused_imports", [])

        dead_cfg = cfg.get("dead_code", {})
        run_dead_code = bool(getattr(args, "dead_code", False)) or bool(dead_cfg.get("enabled", False))
        dead_issues_by_file: dict = {}
        dead_total_issues = 0
        if run_dead_code:
            entry_pts = dead_cfg.get("entry_points", [])
            if dead_cfg.get("check_unreferenced_components", True):
                web_dead = check_web_dead_code(
                    target_dirs=target_dirs,
                    ignore_filter=ignore_filter,
                    root_dir=root,
                    entry_points=entry_pts,
                    exclude_dirs=exclude_dirs,
                    exclude_files=exclude_files,
                )
                for fp, items in web_dead["issues_by_file"].items():
                    dead_issues_by_file.setdefault(fp, []).extend(items)
                dead_total_issues += web_dead["total_issues"]

            py_dead = check_python_dead_code(
                target_dirs=target_dirs,
                ignore_filter=ignore_filter,
                root_dir=root,
                entry_points=entry_pts,
                exclude_decorators=dead_cfg.get("exclude_decorators", []),
                check_unimported_scripts=dead_cfg.get("check_unimported_scripts", True),
                check_unused_functions=dead_cfg.get("check_unused_functions", True),
                exclude_dirs=exclude_dirs,
                exclude_files=exclude_files,
            )
            for fp, items in py_dead["issues_by_file"].items():
                dead_issues_by_file.setdefault(fp, []).extend(items)
            dead_total_issues += py_dead["total_issues"]

        dead_code_res = {
            "total_issues": dead_total_issues,
            "flagged_files_count": len(dead_issues_by_file),
            "issues_by_file": dead_issues_by_file,
        }

        audit_results = {
            "language": lang_res,
            "hardcoded": hard_res,
            "docs": docs_res,
            "design": design_res,
            "inline_imports": inline_imports,
            "unused_web_imports": unused_web_imports,
            "dead_code": dead_code_res,
        }

        if is_json:
            json_output["audit"] = audit_results
        elif output_format == "llm":
            print("\n" + "=" * 70)
            print(generate_llm_prompt(audit_results))
            print("=" * 70)
        else:
            print(f"   • 🌐 Language & Naming Audit:    {lang_res['total_issues']} finding(s) across {lang_res['flagged_files_count']} file(s)")
            print(f"   • 🔍 Hardcoded Secrets/IP Audit: {hard_res['total_issues']} finding(s) across {hard_res['flagged_files_count']} file(s)")
            print(f"   • 📚 Documentation Align Audit:  {docs_res['total_issues']} discrepancy(s)")
            print(f"   • 🎨 Design System & A11y Audit: {design_res['total_issues']} finding(s) across {design_res['flagged_files_count']} file(s) (Tokenization: {design_res.get('metrics', {}).get('tokenization_rate', 100.0)}%)")
            print(f"   • 📦 Inline Import Warnings:     {len(inline_imports)} import(s) inside functions/methods")
            print(f"   • 🧹 Unused Web Imports:         {len(unused_web_imports)} import(s)")
            if run_dead_code:
                print(f"   • 🪦 Dead Code Warnings:         {dead_code_res['total_issues']} warning(s) across {dead_code_res['flagged_files_count']} file(s)")

            if verbose:
                if lang_res["issues_by_file"]:
                    print("\n--- 🌐 Language Findings (Verbose) ---")
                    for path, issues in lang_res["issues_by_file"].items():
                        print(f"  📄 {path}")
                        for lno, cat, details in issues:
                            print(f"     Line {lno} [{cat}]: {details}")
                if hard_res["issues_by_file"]:
                    print("\n--- 🔍 Secrets Findings (Verbose) ---")
                    for path, issues in hard_res["issues_by_file"].items():
                        print(f"  📄 {path}")
                        for issue in issues:
                            print(f"     Line {issue['line_no']} [{issue['type']}]: {issue['matched']}")
                if inline_imports:
                    print("\n--- 📦 Inline Import Warnings (Verbose) ---")
                    for imp in inline_imports:
                        print(f"  📄 {imp['file']}:{imp['line_no']} [{imp['scope']}]: {imp['import_statement']}")
                if unused_web_imports:
                    print("\n--- 🧹 Unused Web Imports (Verbose) ---")
                    for item in unused_web_imports:
                        print(f"  📄 {item['file']}: {item['symbol']} from '{item['module']}'")
                if run_dead_code and dead_code_res["issues_by_file"]:
                    print("\n--- 🪦 Dead Code Warnings (Verbose) ---")
                    for path, issues in dead_code_res["issues_by_file"].items():
                        print(f"  📄 {path}")
                        for issue in issues:
                            print(f"     Line {issue['line_no']} [{issue['rule']}]: {issue['matched']} — {issue['message']}")
                if design_res["issues_by_file"] or design_res["contrast"]["failures_count"] > 0:
                    print("\n--- 🎨 Design System & A11y Findings (Verbose) ---")
                    for path, issues in design_res["issues_by_file"].items():
                        print(f"  📄 {path}")
                        for issue in issues:
                            print(f"     Line {issue['line_no']} [{issue['rule']}]: {issue['matched']} — {issue['message']}")
                    for pair in design_res["contrast"]["checked_pairs"]:
                        if pair["status"] == "FAIL":
                            print(f"  ⚠️  Contrast FAIL [{pair['theme']}]: {pair['fg_token']} on {pair['bg_token']} = {pair['ratio']}:1 (< 4.5:1)")

            print("\n💡 Tip: Run `devcheck audit --format llm` for an AI Agent action prompt, or `--format json` for CI/CD integration!")

    # ── CATEGORY 3: DEDICATED DESIGN AUDITOR ──────────────────────────────────
    if mode == "design":
        only_raw = getattr(args, "only", None)
        only_cats = [c.strip() for c in only_raw.split(",") if c.strip()] if only_raw else None
        include_inventory = bool(getattr(args, "inventory", False))
        design_res = check_design(
            target_dirs=target_dirs,
            ignore_filter=ignore_filter,
            root_dir=root,
            design_cfg=design_cfg,
            only=only_cats,
            include_inventory=include_inventory,
        )
        if is_json:
            json_output["design"] = design_res
        elif output_format == "llm":
            print("\n" + "=" * 70)
            print(generate_llm_prompt({"design": design_res}))
            print("=" * 70)
        else:
            metrics = design_res.get("metrics", {})
            print(
                f"   • 🎨 Design System & A11y Audit: {design_res['total_issues']} finding(s) "
                f"across {design_res['flagged_files_count']} file(s) "
                f"(Tokenization: {metrics.get('tokenization_rate', 100.0)}%)"
            )
            if metrics.get("tokens_files"):
                print(f"   • 🧾 Tokens Files: {', '.join(metrics['tokens_files'])} ({metrics.get('defined_tokens_count', 0)} tokens)")
            if verbose:
                for path, issues in design_res["issues_by_file"].items():
                    print(f"  📄 {path}")
                    for issue in issues:
                        print(f"     Line {issue['line_no']} [{issue['rule']}]: {issue['matched']} — {issue['message']}")
                for pair in design_res["contrast"]["checked_pairs"]:
                    if pair["status"] == "FAIL":
                        req = "3.0:1" if pair.get("level") == "large" else "4.5:1"
                        print(f"  ⚠️  Contrast FAIL [{pair['theme']}]: {pair['fg_token']} on {pair['bg_token']} = {pair['ratio']}:1 (< {req})")
            if include_inventory and design_res.get("inventory"):
                print("\n" + format_inventory_text(design_res["inventory"]))
            print("\n💡 Tip: Run `devcheck design --inventory` or `--only colors|typography|borders|contrast|icons|a11y`.")

    if is_json:
        print(json.dumps(json_output, indent=2, default=str))


if __name__ == "__main__":
    main()
