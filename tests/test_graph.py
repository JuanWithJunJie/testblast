import tempfile
import unittest
from pathlib import Path

from testblast.graph import AnalysisError, analyze, is_test_path

FILES = {
    "app/__init__.py": "",
    "app/core.py": "VALUE = 1\n",
    "app/service.py": "from app.core import VALUE\n",
    "app/cli.py": "from .service import VALUE\n",
    "tests/test_core.py": "from app.core import VALUE\n",
    "tests/test_service.py": "from app.service import VALUE\n",
    "tests/test_cli.py": "from app.cli import VALUE\n",
    "tests/test_other.py": "import json\n",
    "README.md": "# demo\n",
    "pyproject.toml": "[project]\nname = 'demo'\n",
}
ALL_TESTS = [
    "tests/test_cli.py",
    "tests/test_core.py",
    "tests/test_other.py",
    "tests/test_service.py",
]


class IsTestPathTests(unittest.TestCase):
    def test_python_conventions(self):
        self.assertTrue(is_test_path("tests/test_cli.py"))
        self.assertTrue(is_test_path("pkg/cli_test.py"))
        self.assertFalse(is_test_path("tests/helpers.py"))
        self.assertFalse(is_test_path("conftest.py"))
        self.assertFalse(is_test_path("contest.py"))

    def test_other_languages(self):
        self.assertTrue(is_test_path("web/button.test.ts"))
        self.assertTrue(is_test_path("web/button.spec.js"))
        self.assertTrue(is_test_path("pkg/server_test.go"))
        self.assertTrue(is_test_path("src/UserTest.java"))
        self.assertTrue(is_test_path("src/__tests__/render.js"))
        self.assertFalse(is_test_path("web/button.ts"))
        self.assertFalse(is_test_path("tests/fixtures/data.json"))


class AnalyzeTests(unittest.TestCase):
    def make_repo(self, files=None, base=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        merged = dict(FILES) if base else {}
        if files:
            merged.update(files)
        for rel, text in merged.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return root

    def test_core_change_selects_direct_and_transitive_tests(self):
        root = self.make_repo()
        result = analyze(root, ["app/core.py"])
        self.assertFalse(result.fallback)
        self.assertEqual(result.tests, ALL_TESTS)
        self.assertEqual(
            result.selected,
            ["tests/test_cli.py", "tests/test_core.py", "tests/test_service.py"],
        )
        self.assertEqual(result.skipped, ["tests/test_other.py"])
        self.assertEqual(
            result.reasons["tests/test_core.py"], ["imports app.core (changed)"]
        )
        self.assertEqual(
            result.reasons["tests/test_service.py"],
            ["imports app.service -> app.core (changed)"],
        )
        self.assertEqual(
            result.reasons["tests/test_cli.py"],
            ["imports app.cli -> app.service -> app.core (changed)"],
        )

    def test_leaf_change_selects_only_its_test(self):
        root = self.make_repo()
        result = analyze(root, ["app/cli.py"])
        self.assertEqual(result.selected, ["tests/test_cli.py"])
        self.assertEqual(
            result.reasons["tests/test_cli.py"], ["imports app.cli (changed)"]
        )
        self.assertFalse(result.fallback)

    def test_changed_test_file_selects_itself(self):
        root = self.make_repo()
        result = analyze(root, ["tests/test_other.py"])
        self.assertEqual(result.selected, ["tests/test_other.py"])
        self.assertEqual(result.reasons["tests/test_other.py"], ["changed file"])
        self.assertEqual(len(result.skipped), 3)

    def test_docs_and_assets_are_ignored(self):
        root = self.make_repo({"docs/logo.png": "x", "notes.txt": "hi"})
        result = analyze(root, ["README.md", "docs/logo.png", "notes.txt"])
        self.assertEqual(result.selected, [])
        self.assertEqual(result.skipped, ALL_TESTS)
        self.assertEqual(result.ignored, ["README.md", "docs/logo.png", "notes.txt"])
        self.assertFalse(result.fallback)
        self.assertEqual(result.unmapped, [])

    def test_test_configuration_selects_all_tests(self):
        root = self.make_repo()
        result = analyze(root, ["pyproject.toml"])
        self.assertTrue(result.fallback)
        self.assertEqual(result.selected, ALL_TESTS)
        self.assertEqual(result.skipped, [])
        self.assertEqual(
            result.fallback_reasons, ["test configuration changed: pyproject.toml"]
        )

    def test_any_conftest_selects_all_tests(self):
        root = self.make_repo({"tests/conftest.py": "import pytest\n"})
        result = analyze(root, ["tests/conftest.py"])
        self.assertTrue(result.fallback)
        self.assertEqual(result.selected, ALL_TESTS)

    def test_github_workflow_selects_all_tests(self):
        root = self.make_repo({".github/workflows/ci.yml": "name: CI\n"})
        result = analyze(root, [".github/workflows/ci.yml"])
        self.assertTrue(result.fallback)
        self.assertEqual(result.selected, ALL_TESTS)

    def test_unmapped_source_falls_back_to_all_tests(self):
        root = self.make_repo({"scripts/deploy.py": "print('deploy')\n"})
        result = analyze(root, ["scripts/deploy.py"])
        self.assertTrue(result.fallback)
        self.assertEqual(result.selected, ALL_TESTS)
        self.assertEqual(result.unmapped, ["scripts/deploy.py"])
        self.assertEqual(
            result.fallback_reasons, ["no test mapped to: scripts/deploy.py"]
        )

    def test_allow_unmapped_skips_fallback(self):
        root = self.make_repo({"scripts/deploy.py": "print('deploy')\n"})
        result = analyze(root, ["scripts/deploy.py"], allow_unmapped=True)
        self.assertFalse(result.fallback)
        self.assertEqual(result.selected, [])
        self.assertEqual(result.unmapped, ["scripts/deploy.py"])
        self.assertEqual(result.skipped, ALL_TESTS)

    def test_deleted_source_file_falls_back(self):
        root = self.make_repo()
        result = analyze(root, ["app/removed.py"])
        self.assertTrue(result.fallback)
        self.assertEqual(result.unmapped, ["app/removed.py"])

    def test_deleted_test_file_is_ignored(self):
        root = self.make_repo()
        result = analyze(root, ["tests/removed_test.py"])
        self.assertFalse(result.fallback)
        self.assertEqual(result.selected, [])
        self.assertEqual(result.ignored, ["tests/removed_test.py"])

    def test_name_matching_for_other_languages(self):
        root = self.make_repo(
            {
                "web/button.ts": "export {};\n",
                "web/button.test.ts": "test('x', () => {});\n",
                "web/other.spec.ts": "test('y', () => {});\n",
            }
        )
        result = analyze(root, ["web/button.ts"])
        self.assertIn("web/button.test.ts", result.selected)
        self.assertNotIn("web/other.spec.ts", result.selected)
        self.assertIn("name matches button", result.reasons["web/button.test.ts"])
        self.assertFalse(result.fallback)

    def test_src_layout_is_resolved(self):
        root = self.make_repo(
            {
                "src/pkg/__init__.py": "",
                "src/pkg/mod.py": "X = 1\n",
                "tests/test_mod.py": "from pkg.mod import X\n",
            },
            base=False,
        )
        result = analyze(root, ["src/pkg/mod.py"])
        self.assertEqual(result.selected, ["tests/test_mod.py"])
        self.assertEqual(
            result.reasons["tests/test_mod.py"], ["imports pkg.mod (changed)"]
        )

    def test_no_tests_found_raises(self):
        root = self.make_repo({"app.py": "x = 1\n"}, base=False)
        with self.assertRaises(AnalysisError):
            analyze(root, ["app.py"])

    def test_multiple_changes_union_and_merge_reasons(self):
        root = self.make_repo()
        result = analyze(root, ["app/cli.py", "app/core.py", "README.md"])
        self.assertEqual(
            result.selected,
            ["tests/test_cli.py", "tests/test_core.py", "tests/test_service.py"],
        )
        self.assertEqual(len(result.reasons["tests/test_cli.py"]), 2)
        self.assertEqual(result.ignored, ["README.md"])

    def test_absolute_and_relative_paths_are_normalized(self):
        root = self.make_repo()
        result = analyze(root, [str(root / "app" / "cli.py"), "README.md"])
        self.assertEqual(result.changed, ["README.md", "app/cli.py"])
        self.assertEqual(result.selected, ["tests/test_cli.py"])

    def test_path_outside_root_raises(self):
        root = self.make_repo()
        with self.assertRaises(AnalysisError):
            analyze(root, [str(root.parent / "elsewhere.py")])


if __name__ == "__main__":
    unittest.main()
