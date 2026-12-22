import unittest
import tempfile
import shutil
from pathlib import Path
from devcheck import clean_py_imports, clean_web_imports, detect_inline_imports, DependencyGraph


class TestDevcheckFixers(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_clean_py_imports(self):
        sample_py = self.test_dir / "sample.py"
        sample_py.write_text("import sys\nimport os\nimport sys\nprint('hello')\n", encoding="utf-8")

        res = clean_py_imports(target_dirs=[str(sample_py)], fix=True, root_dir=self.test_dir)
        self.assertEqual(res["modified_count"], 1)

        cleaned_content = sample_py.read_text(encoding="utf-8")
        self.assertIn("import sys", cleaned_content)
        self.assertIn("import os", cleaned_content)

    def test_detect_inline_imports(self):
        """Inline imports inside functions should be detected as audit warnings."""
        sample_py = self.test_dir / "inline_test.py"
        sample_py.write_text(
            "import os\n\ndef my_func():\n    import json\n    return json.dumps({})\n",
            encoding="utf-8"
        )
        findings = detect_inline_imports(sample_py, root_dir=self.test_dir)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["scope"], "func_my_func")
        self.assertIn("import json", findings[0]["import_statement"])

    def test_inline_imports_in_clean_py_result(self):
        """clean_py_imports should include inline_imports in result dict."""
        sample_py = self.test_dir / "test_inline.py"
        sample_py.write_text(
            "def startup():\n    from db import connect\n    connect()\n",
            encoding="utf-8"
        )
        res = clean_py_imports(target_dirs=[str(sample_py)], fix=False, root_dir=self.test_dir)
        self.assertIn("inline_imports", res)
        self.assertGreater(len(res["inline_imports"]), 0)

    def test_type_checking_guard_not_flagged_as_inline(self):
        """Imports inside `if TYPE_CHECKING:` must not be reported as inline warnings."""
        sample_py = self.test_dir / "tc.py"
        sample_py.write_text(
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from pathlib import Path\n",
            encoding="utf-8",
        )
        findings = detect_inline_imports(sample_py, root_dir=self.test_dir)
        self.assertEqual(findings, [])

    def test_clean_web_imports_react_tsx(self):
        """clean_web_imports should handle .tsx, type imports, namespace imports, side-effects, and comments."""
        tsx = self.test_dir / "App.tsx"
        tsx.write_text(
            "import './global.css'\n"
            "import React, { useState, useMemo } from 'react'\n"
            "import { useEffect } from 'react'\n"
            "import type { User, UnusedType } from './types'\n"
            "import * as Utils from './utils'\n"
            "// useMemo is only in a comment\n"
            "export function App({ user }: { user: User }) {\n"
            "  const [count] = useState(0)\n"
            "  useEffect(() => { Utils.log(count) }, [count])\n"
            "  return <div>{user.name}</div>\n"
            "}\n",
            encoding="utf-8",
        )
        res = clean_web_imports(target_dirs=[str(tsx)], fix=True, root_dir=self.test_dir)
        self.assertEqual(res["modified_count"], 1)
        unused_symbols = {item["symbol"] for item in res["unused_imports"]}
        self.assertIn("useMemo", unused_symbols)
        self.assertIn("UnusedType", unused_symbols)
        self.assertNotIn("useState", unused_symbols)
        self.assertNotIn("* as Utils", unused_symbols)

        cleaned = tsx.read_text(encoding="utf-8")
        self.assertIn("import './global.css'", cleaned)
        self.assertIn("import type { User } from './types'", cleaned)
        self.assertIn("import * as Utils from './utils'", cleaned)
        self.assertNotIn("useMemo", cleaned.splitlines()[1])

    def test_dependency_graph_unreferenced(self):
        graph = DependencyGraph()
        graph.add_edge("main.py", "service.py")
        graph.add_node("orphan.py")
        self.assertEqual(graph.find_unreferenced(["main.py"]), ["orphan.py"])


if __name__ == "__main__":
    unittest.main()
