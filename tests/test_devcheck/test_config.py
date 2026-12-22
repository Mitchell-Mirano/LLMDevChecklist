import unittest
import tempfile
import shutil
from pathlib import Path
from devcheck import load_config, init_config_file, detect_target_dirs, detect_project_stack


class TestDevcheckConfig(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_init_config(self):
        config_path = init_config_file(self.test_dir)
        self.assertTrue(config_path.exists())
        config = load_config(self.test_dir)
        self.assertIn("checklist", config)
        self.assertTrue(config["checklist"]["use_gitignore"])

    def test_smart_init_detects_dirs(self):
        """checklist init should auto-detect existing project directories."""
        (self.test_dir / "backend").mkdir()
        (self.test_dir / "src").mkdir()
        detected = detect_target_dirs(self.test_dir)
        self.assertIn("backend", detected)
        self.assertIn("src", detected)

    def test_smart_init_fallback(self):
        """Falls back to ['.'] when no known directories exist."""
        detected = detect_target_dirs(self.test_dir)
        self.assertEqual(detected, ["."])

    def test_smart_init_writes_detected_dirs(self):
        """Init should write detected dirs into checklist.toml content."""
        (self.test_dir / "app").mkdir()
        init_config_file(self.test_dir)
        content = (self.test_dir / "checklist.toml").read_text()
        self.assertIn('"app"', content)

    def test_detect_react_tailwind_stack(self):
        """detect_project_stack should detect React, Tailwind, and icon library from package.json."""
        (self.test_dir / "package.json").write_text(
            '{"dependencies": {"react": "^18.0.0", "lucide-react": "^0.400.0"}, "devDependencies": {"tailwindcss": "^3.4.0"}}',
            encoding="utf-8",
        )
        stack = detect_project_stack(self.test_dir)
        self.assertEqual(stack["frontend"], "react")
        self.assertTrue(stack["tailwind"])
        self.assertEqual(stack["icon_library"], "lucide-react")


if __name__ == "__main__":
    unittest.main()
