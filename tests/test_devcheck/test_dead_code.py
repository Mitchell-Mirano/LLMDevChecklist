import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from devcheck import check_python_dead_code, check_web_dead_code


class TestDeadCode(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_web_unreferenced_component_and_alias_resolution(self):
        src = self.test_dir / "src"
        components = src / "components"
        components.mkdir(parents=True)

        (self.test_dir / "tsconfig.json").write_text(
            '{\n  "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["src/*"] } }\n}\n',
            encoding="utf-8",
        )
        (src / "App.tsx").write_text(
            "import { Header } from '@/components'\n"
            "export function App() { return <Header /> }\n",
            encoding="utf-8",
        )
        (components / "index.ts").write_text(
            "export { Header } from './Header'\n",
            encoding="utf-8",
        )
        (components / "Header.tsx").write_text(
            "export function Header() { return <header>Hi</header> }\n",
            encoding="utf-8",
        )
        (components / "OrphanCard.tsx").write_text(
            "export function OrphanCard() { return <div>Unused</div> }\n",
            encoding="utf-8",
        )
        (src / "unused_util.ts").write_text(
            "export const helper = () => 1\n",
            encoding="utf-8",
        )

        res = check_web_dead_code(target_dirs=["src"], root_dir=self.test_dir)
        self.assertNotIn("src/App.tsx", res["issues_by_file"])
        self.assertNotIn("src/components/index.ts", res["issues_by_file"])
        self.assertNotIn("src/components/Header.tsx", res["issues_by_file"])
        self.assertIn("src/components/OrphanCard.tsx", res["issues_by_file"])
        self.assertIn("src/unused_util.ts", res["issues_by_file"])
        self.assertEqual(res["issues_by_file"]["src/components/OrphanCard.tsx"][0]["rule"], "unreferenced-component")
        self.assertEqual(res["issues_by_file"]["src/components/OrphanCard.tsx"][0]["severity"], "warning")
        self.assertEqual(res["issues_by_file"]["src/unused_util.ts"][0]["rule"], "unreferenced-module")

    def test_python_unimported_script_and_unused_functions(self):
        app = self.test_dir / "backend"
        app.mkdir(parents=True)

        (app / "main.py").write_text(
            "from service import run_job\n"
            "def _app_decorator(fn): return fn\n"
            "@_app_decorator\n"
            "def decorated_endpoint():\n"
            "    return run_job()\n"
            "if __name__ == '__main__':\n"
            "    run_job()\n",
            encoding="utf-8",
        )
        (app / "service.py").write_text(
            "def run_job():\n"
            "    return 1\n"
            "def dead_helper():\n"
            "    return 2\n"
            "class DeadClass:\n"
            "    pass\n",
            encoding="utf-8",
        )
        (app / "orphan_script.py").write_text(
            "def lonely():\n"
            "    return 3\n",
            encoding="utf-8",
        )

        res = check_python_dead_code(
            target_dirs=["backend"],
            root_dir=self.test_dir,
            exclude_decorators=["_app_decorator"],
        )
        self.assertNotIn("backend/main.py", res["issues_by_file"])
        self.assertIn("backend/orphan_script.py", res["issues_by_file"])
        orphan_rules = {i["rule"] for i in res["issues_by_file"]["backend/orphan_script.py"]}
        self.assertIn("unimported-module", orphan_rules)
        self.assertIn("unused-function", orphan_rules)

        service_issues = res["issues_by_file"]["backend/service.py"]
        matched = {i["matched"] for i in service_issues}
        self.assertIn("dead_helper", matched)
        self.assertIn("DeadClass", matched)
        self.assertNotIn("run_job", matched)
        self.assertTrue(all(i["severity"] == "warning" for i in service_issues))

    def test_cli_audit_dead_code_flag(self):
        src = self.test_dir / "src"
        src.mkdir(parents=True)
        (src / "Ghost.vue").write_text("<template><div>ghost</div></template>\n", encoding="utf-8")

        result = subprocess.run(
            [sys.executable, "-m", "devcheck", "audit", "src", "--dead-code", "--format", "json"],
            capture_output=True,
            text=True,
            cwd=str(self.test_dir),
        )
        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")
        data = json.loads(result.stdout)
        self.assertIn("dead_code", data["audit"])
        self.assertEqual(data["audit"]["dead_code"]["total_issues"], 1)


if __name__ == "__main__":
    unittest.main()
