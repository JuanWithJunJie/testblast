import tempfile
import unittest
from pathlib import Path

from testblast.importer import (
    build_module_index,
    extract_imports,
    iter_python_files,
    module_name_for,
)


class ExtractImportsTests(unittest.TestCase):
    def test_plain_imports(self):
        names = extract_imports("import os\nimport a.b.c as c\n", "pkg.mod", False)
        self.assertEqual(names, {"os", "a.b.c"})

    def test_from_import_includes_base_and_attribute(self):
        names = extract_imports("from pkg.sub import thing, other\n", "app.mod", False)
        self.assertEqual(names, {"pkg.sub", "pkg.sub.thing", "pkg.sub.other"})

    def test_star_import_only_adds_base(self):
        names = extract_imports("from pkg.sub import *\n", "app.mod", False)
        self.assertEqual(names, {"pkg.sub"})

    def test_relative_import_from_package_init(self):
        names = extract_imports("from . import helper\n", "pkg", True)
        self.assertEqual(names, {"pkg", "pkg.helper"})

    def test_relative_import_from_module(self):
        names = extract_imports("from .helper import run\n", "pkg.mod", False)
        self.assertEqual(names, {"pkg.helper", "pkg.helper.run"})

    def test_parent_relative_import(self):
        names = extract_imports("from ..core import setup\n", "pkg.sub.mod", False)
        self.assertEqual(names, {"pkg.core", "pkg.core.setup"})

    def test_too_many_dots_is_ignored(self):
        names = extract_imports("from ...... import nope\n", "pkg.mod", False)
        self.assertEqual(names, set())

    def test_syntax_error_returns_empty_set(self):
        self.assertEqual(extract_imports("def broken(:\n", "pkg.mod", False), set())

    def test_dynamic_imports_are_not_detected(self):
        source = "import importlib\nimportlib.import_module('pkg.sub')\n"
        self.assertEqual(extract_imports(source, "pkg.mod", False), {"importlib"})


class ModuleIndexTests(unittest.TestCase):
    def make_tree(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return root

    def test_module_name_for_file_and_package(self):
        root = Path("repo")
        self.assertEqual(
            module_name_for(root, root / "pkg" / "mod.py"), ("pkg.mod", False)
        )
        self.assertEqual(
            module_name_for(root, root / "pkg" / "__init__.py"), ("pkg", True)
        )
        self.assertEqual(module_name_for(root, root / "script.py"), ("script", False))

    def test_build_module_index_with_src_layout(self):
        root = self.make_tree(
            {
                "src/pkg/__init__.py": "",
                "src/pkg/core.py": "",
                "src/pkg/sub/util.py": "",
                "scripts/tool.py": "",
                "README.md": "hi",
            }
        )
        index = build_module_index(root)
        self.assertEqual(index["pkg"], root / "src" / "pkg" / "__init__.py")
        self.assertEqual(index["pkg.core"], root / "src" / "pkg" / "core.py")
        self.assertEqual(index["pkg.sub.util"], root / "src" / "pkg" / "sub" / "util.py")
        self.assertEqual(index["scripts.tool"], root / "scripts" / "tool.py")
        self.assertNotIn("README", index)

    def test_skipped_directories_are_not_indexed(self):
        root = self.make_tree(
            {
                "app.py": "",
                ".venv/lib/site.py": "",
                "node_modules/pkg/index.py": "",
                "__pycache__/cached.py": "",
                "build/generated.py": "",
                "mydir.egg-info/generated.py": "",
            }
        )
        index = build_module_index(root)
        self.assertEqual(sorted(index), ["app"])

    def test_iter_python_files_is_stable(self):
        root = self.make_tree({"b.py": "", "a.py": "", "pkg/c.py": ""})
        rels = [p.relative_to(root).as_posix() for p in iter_python_files(root)]
        self.assertEqual(rels, ["a.py", "b.py", "pkg/c.py"])


if __name__ == "__main__":
    unittest.main()
