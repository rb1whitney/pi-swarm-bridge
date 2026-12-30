"""The rule from CONTRIBUTING.md: every command and every long function says what it does."""

import ast
import unittest
from pathlib import Path

LONG = 15


class DocumentedTest(unittest.TestCase):
    def test_commands_and_long_functions_have_a_docstring(self):
        core, missing = Path(__file__).resolve().parents[1], []
        for path in sorted(core.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    size = node.end_lineno - node.lineno + 1
                    if (size >= LONG or node.name.startswith("cmd_")) and not ast.get_docstring(node):
                        missing.append(f"{path.name}:{node.lineno} {node.name} ({size} lines)")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
