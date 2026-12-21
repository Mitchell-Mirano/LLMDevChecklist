import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from devcheck import check_design, generate_llm_prompt
from devcheck.design.contrast import contrast_ratio, parse_color


class TestDesignAuditor(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_parse_colors_and_alpha_compositing(self):
        self.assertEqual(parse_color("#fff"), (255, 255, 255, 1.0))
        self.assertEqual(parse_color("rgb(255 0 128 / 0.5)"), (255, 0, 128, 0.5))
        self.assertIsNotNone(parse_color("hsl(120, 100%, 50%)"))

        # Low-opacity white on dark background has much lower contrast than opaque white
        cr_opaque = contrast_ratio("#ffffff", "#121212")
        cr_alpha = contrast_ratio("rgba(255, 255, 255, 0.2)", "#121212")
        self.assertIsNotNone(cr_opaque)
        self.assertIsNotNone(cr_alpha)
        self.assertGreater(cr_opaque, 15.0)
        self.assertLess(cr_alpha, 3.0)

    def test_tokens_file_excluded_and_components_audited(self):
        assets = self.test_dir / "src" / "assets"
        assets.mkdir(parents=True)
        main_css = assets / "main.css"
        main_css.write_text(
            ":root {\n"
            "  --bg-dark: #121212;\n"
            "  --text-primary: #ffffff;\n"
            "  --text-muted: #444444;\n"
            "}\n",
            encoding="utf-8",
        )

        comp = self.test_dir / "src" / "Card.vue"
        comp.write_text(
            "<template>\n"
            '  <div class="card" style="padding: 8px">\n'
            '    <span>🔥 Alert</span>\n'
            '    <img src="x.png" />\n'
            '    <button><svg></svg></button>\n'
            "  </div>\n"
            "</template>\n"
            "<style scoped>\n"
            ".card {\n"
            "  color: #ff0000;\n"
            "  background: var(--bg-dark);\n"
            "  border-color: var(--non-existent);\n"
            "  z-index: 9999;\n"
            "}\n"
            "</style>\n",
            encoding="utf-8",
        )

        res = check_design(
            target_dirs=["src"],
            root_dir=self.test_dir,
            design_cfg={"tokens_files": ["src/assets/main.css"]},
        )

        # main.css should not be flagged for defining :root hex colors
        self.assertNotIn("src/assets/main.css", res["issues_by_file"])
        self.assertIn("src/Card.vue", res["issues_by_file"])

        rules_found = {i["rule"] for i in res["issues_by_file"]["src/Card.vue"]}
        self.assertIn("hardcoded-color", rules_found)
        self.assertIn("undefined-token", rules_found)
        self.assertIn("unicode-icon", rules_found)
        self.assertIn("inline-style", rules_found)
        self.assertIn("magic-z-index", rules_found)
        self.assertIn("svg-missing-viewbox", rules_found)
        self.assertIn("a11y-img-alt", rules_found)
        self.assertIn("a11y-icon-button", rules_found)

        # Contrast audit should detect --text-muted (#444444) on --bg-dark (#121212) failing AA
        self.assertGreater(res["contrast"]["failures_count"], 0)

    def test_suppressions_and_comments_ignored(self):
        src = self.test_dir / "src"
        src.mkdir(parents=True)
        (src / "main.css").write_text(":root { --primary: #1a73e8; }\n", encoding="utf-8")
        comp = src / "Clean.vue"
        comp.write_text(
            "<template>\n"
            "  <!-- 🔥 ignored in HTML comment -->\n"
            '  <div class="ok">ok</div>\n'
            "</template>\n"
            "<style scoped>\n"
            ".ok {\n"
            "  /* #123456 ignored in CSS comment */\n"
            "  /* devcheck-ignore-next-line(hardcoded-color) */\n"
            "  color: #abcdef;\n"
            "  background: var(--primary);\n"
            "}\n"
            "</style>\n",
            encoding="utf-8",
        )

        res = check_design(target_dirs=["src"], root_dir=self.test_dir)
        self.assertEqual(res["issues_by_file"], {})
        self.assertEqual(res["metrics"]["tokenization_rate"], 100.0)

    def test_llm_prompt_includes_design_section(self):
        audit_results = {
            "language": {"total_issues": 0, "issues_by_file": {}},
            "hardcoded": {"total_issues": 0, "issues_by_file": {}},
            "docs": {"total_issues": 0, "modules": {}},
            "design": {
                "total_issues": 1,
                "issues_by_file": {
                    "src/App.vue": [
                        {
                            "line_no": 12,
                            "rule": "hardcoded-color",
                            "matched": "#ff0000",
                            "message": "Hardcoded hex color `#ff0000`.",
                        }
                    ]
                },
                "metrics": {"tokens_files": ["src/main.css"]},
                "contrast": {"checked_pairs": [], "failures_count": 0},
            },
        }
        prompt = generate_llm_prompt(audit_results)
        self.assertIn("Design System, Contrast & SVG Icons", prompt)
        self.assertIn("hardcoded-color", prompt)
        self.assertIn("src/App.vue:L12", prompt)

    def test_duplicate_tokens_important_and_style_rules_in_token_file(self):
        src = self.test_dir / "src"
        src.mkdir(parents=True)
        style_css = src / "style.css"
        style_css.write_text(
            ":root {\n"
            "  --accent-orange: #f97316;\n"
            "  --attr-str: #f97316;\n"
            "  --bg-dark: #080b12;\n"
            "}\n"
            ".badge {\n"
            "  color: #ffffff !important;\n"
            "}\n",
            encoding="utf-8",
        )

        res = check_design(target_dirs=["src"], root_dir=self.test_dir)
        self.assertIn("src/style.css", res["issues_by_file"])
        rules = {i["rule"] for i in res["issues_by_file"]["src/style.css"]}
        self.assertIn("duplicate-color-token", rules)
        self.assertIn("important-override", rules)
        self.assertIn("hardcoded-color", rules)
        self.assertEqual(res["metrics"]["duplicate_tokens"], 1)

    def test_duplicate_tokens_exclude_explicit_var_aliases(self):
        src = self.test_dir / "src"
        src.mkdir(parents=True)
        (src / "main.css").write_text(
            ":root {\n"
            "  --surface-2: #222226;\n"
            "  --bubble-bot-bg: var(--surface-2);\n"
            "  --success: #51c672;\n"
            "  --viz-3: #51c672;\n"
            "}\n",
            encoding="utf-8",
        )
        res = check_design(target_dirs=["src"], root_dir=self.test_dir)
        dup_issues = [
            i for i in res["issues_by_file"].get("src/main.css", [])
            if i["rule"] == "duplicate-color-token"
        ]
        # Only --viz-3 vs --success should be flagged, not --bubble-bot-bg alias
        self.assertEqual(len(dup_issues), 1)
        self.assertIn("--viz-3", dup_issues[0]["matched"])

    def test_advanced_colors_typography_icons_and_exemptions(self):
        src = self.test_dir / "src"
        src.mkdir(parents=True)
        (src / "main.css").write_text(
            ":root {\n"
            "  --fs-sm: 0.875rem;\n"
            "  --text-1: #767676;\n"
            "  --surface-0: #ffffff;\n"
            "  --old-color: #123456;\n"
            "}\n",
            encoding="utf-8",
        )

        # Component with oklch, color-mix, literal fallback, data:image, font-size, deprecated token, wrong icon lib, large SVG
        svg_lines = "\n".join(f'  <path d="M0 {i} H10" />' for i in range(25))
        (src / "Bad.vue").write_text(
            "<script setup>\n"
            "import { Home } from 'lucide-vue-next'\n"
            "</script>\n"
            "<template>\n"
            '  <svg viewBox="0 0 24 24">\n'
            f"{svg_lines}\n"
            "  </svg>\n"
            "</template>\n"
            "<style scoped>\n"
            ".a {\n"
            "  background-image: url(\"data:image/svg+xml,<svg fill='#ff0000'/>\");\n"
            "  color: oklch(0.7 0.2 120);\n"
            "  background: color-mix(in srgb, red 50%, blue);\n"
            "  border-color: var(--missing, #ff00ff);\n"
            "  outline-color: var(--old-color);\n"
            "  font-size: 0.82rem;\n"
            "  /* devcheck-ignore-next-line(design-typography) */\n"
            "  font-size: 13px;\n"
            "  /* devcheck-ignore-next-line(design-color) */\n"
            "  color: #abcdef;\n"
            "}\n"
            ".hero { font-size: clamp(1rem, 2vw, 2rem); }\n"
            ".ok { font-size: var(--fs-sm); }\n"
            "</style>\n",
            encoding="utf-8",
        )

        # Exempt files: one with exception: comment, one without
        (src / "ExemptOk.vue").write_text("<!-- exception: brand logo -->\n<div style='color:#ff0000'></div>\n", encoding="utf-8")
        (src / "ExemptNoReason.vue").write_text("<div style='color:#ff0000'></div>\n", encoding="utf-8")

        res = check_design(
            target_dirs=["src"],
            root_dir=self.test_dir,
            design_cfg={
                "tokens_files": ["src/main.css"],
                "icon_library": "@lucide/vue",
                "deprecated_tokens": ["--old-color"],
                "exempt_files": ["src/ExemptOk.vue", "src/ExemptNoReason.vue"],
                "contrast_pairs": [["--text-1", "--surface-0", "large"]],
            },
        )

        bad_issues = res["issues_by_file"]["src/Bad.vue"]
        bad_rules = {i["rule"] for i in bad_issues}
        self.assertIn("hardcoded-color", bad_rules)
        self.assertIn("token-literal-fallback", bad_rules)
        self.assertIn("deprecated-token", bad_rules)
        self.assertIn("hardcoded-font-size", bad_rules)
        self.assertIn("disallowed-icon-library", bad_rules)
        self.assertIn("large-inline-svg", bad_rules)

        # Suppressed #abcdef and 13px must not appear, data:image #ff0000 must not appear
        self.assertFalse(any("#ff0000" in i["matched"] for i in bad_issues))
        self.assertFalse(any("#abcdef" in i["matched"] for i in bad_issues))
        self.assertFalse(any("13px" in i["matched"] for i in bad_issues))
        # clamp() is allowed by default
        self.assertFalse(any("clamp(" in i["matched"] for i in bad_issues))

        # ExemptOk should have no issues; ExemptNoReason should warn about missing exception:
        self.assertNotIn("src/ExemptOk.vue", res["issues_by_file"])
        self.assertEqual(res["issues_by_file"]["src/ExemptNoReason.vue"][0]["rule"], "missing-exempt-reason")

        # Contrast pair marked 'large' passes at ~4.54:1 (>= 3.0)
        self.assertEqual(res["contrast"]["failures_count"], 0)
        self.assertEqual(res["contrast"]["checked_pairs"][0]["level"], "large")

    def test_cli_design_subcommand_only_filter(self):
        src = self.test_dir / "src"
        src.mkdir(parents=True)
        (src / "main.css").write_text(":root { --fs-sm: 14px; }\n", encoding="utf-8")
        (src / "App.vue").write_text(
            "<style>\n.x { color: #123456; font-size: 13px; }\n</style>\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, "-m", "devcheck", "design", "src", "--only", "typography", "--format", "json"],
            capture_output=True,
            text=True,
            cwd=str(self.test_dir),
        )
        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")
        data = json.loads(result.stdout)
        rules = {i["rule"] for i in data["design"]["issues_by_file"]["src/App.vue"]}
        self.assertEqual(rules, {"hardcoded-font-size"})


if __name__ == "__main__":
    unittest.main()
