#!/usr/bin/env python3
"""Scan codebase for hardcoded secrets, internal IP addresses, local absolute paths, and private keys."""

import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence
from .core.discovery import HARDCODED_SCAN_EXTS, discover_files, to_relative_path
from .gitignore import GitIgnoreFilter

PATTERNS = {
    "Local absolute path": re.compile(r'(?i)["\']/(?:home|Users|var/www|C:|[a-zA-Z]:\\)[^"\']+["\']'),
    "Hardcoded IP address": re.compile(r"\b(?:127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"),
    "Potential Secret / Token": re.compile(r'(?i)(?:api[_-]?key|secret[_-]?key|password|jwt[_-]?secret)\s*=\s*["\'][^"\']{8,}["\']'),
    "Hardcoded Private Key": re.compile(r"-----BEGIN (?:RSA )?PRIVATE KEY-----"),
}

_LOCALHOST_RE = re.compile(r"\b127\.0\.0\.1\b")
_BASE_ALLOWLIST_PATTERNS = [
    re.compile(r"os\.path|Path\(|Path\.cwd\("),
]


def _build_allowlist(allow_localhost: bool, custom_patterns: Sequence[str]) -> List[re.Pattern]:
    compiled = list(_BASE_ALLOWLIST_PATTERNS)
    if allow_localhost:
        compiled.append(_LOCALHOST_RE)
    for raw in custom_patterns:
        try:
            compiled.append(re.compile(raw))
        except re.error:
            continue
    return compiled


def scan_file(filepath: Path, allowlist: Sequence[re.Pattern]) -> List[dict]:
    issues: List[dict] = []
    try:
        content = filepath.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return issues

    for i, line in enumerate(content.splitlines(), start=1):
        if any(pattern.search(line) for pattern in allowlist):
            continue
        for issue_type, regex in PATTERNS.items():
            match = regex.search(line)
            if match:
                issues.append({
                    "line_no": i,
                    "type": issue_type,
                    "matched": match.group(0),
                    "line": line.strip()[:100],
                })
    return issues


def check_hardcoded(
    target_dirs: Optional[List[str]] = None,
    ignore_filter: Optional[GitIgnoreFilter] = None,
    root_dir: Optional[Path] = None,
    allow_localhost: bool = True,
    allowlist_patterns: Sequence[str] = (),
    exclude_dirs: Sequence[str] = (),
    exclude_files: Sequence[str] = (),
) -> dict:
    """Scan Python, web (.vue/.ts/.js/.tsx/.jsx/.mjs/.cjs), JSON, env example, and Markdown files."""
    root = (root_dir or Path.cwd()).resolve()
    allowlist = _build_allowlist(allow_localhost, allowlist_patterns)
    files = discover_files(
        target_dirs=target_dirs,
        extensions=HARDCODED_SCAN_EXTS,
        ignore_filter=ignore_filter,
        root_dir=root,
        exclude_dirs=exclude_dirs,
        exclude_files=exclude_files,
    )

    issues_by_file: Dict[str, list] = {}
    for filepath in files:
        file_issues = scan_file(filepath, allowlist)
        if file_issues:
            issues_by_file[to_relative_path(filepath, root)] = file_issues

    return {
        "total_files": len(files),
        "flagged_files_count": len(issues_by_file),
        "total_issues": sum(len(v) for v in issues_by_file.values()),
        "issues_by_file": issues_by_file,
    }


def main() -> None:
    res = check_hardcoded(target_dirs=sys.argv[1:])
    print("🔍 Scanning codebase for hardcoded variables, secrets, URLs, and paths...\n")
    for file_path, issues in res["issues_by_file"].items():
        print(f"📁 \033[1m{file_path}\033[0m")
        for issue in issues:
            print(f"   Line {issue['line_no']} [{issue['type']}]: {issue['matched']}")
        print()
    print(f"Summary: Found {res['total_issues']} potential hardcoded issue(s) across {res['flagged_files_count']} file(s).")


if __name__ == "__main__":
    main()
