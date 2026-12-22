"""The repository this core ships in must work alone: copied to an empty place, with an empty home folder."""

import os
import re
import shutil
import subprocess
import sys
import unittest

from fakes import CORE, Sandbox

REPO = CORE.parent
SKIP = {".git", "node_modules", "__pycache__", ".ruff_cache", ".agent"}
TEXT = {".py", ".ts", ".tsx", ".json", ".md", ".yml", ".yaml", ".toml", ".svg", ""}
UNREAD = {"package-lock.json", "test_standalone.py"}  # e-mail addresses of packages; the patterns themselves
FOREIGN = [
    (re.compile(r"(?<![\w.])/(?:home|Users|mnt)/[A-Za-z0-9_.-]+/"), "a path on somebody's computer"),
    (re.compile(r"[\w.+-]+@(?!example\.)[\w-]+\.(?:com|net|org|dev)\b"), "an e-mail address"),
    (re.compile(r"\bDEC-\d"), "a note from another project"),
]


def files():
    for path in sorted(REPO.rglob("*")):
        parts = path.relative_to(REPO).parts
        # Claude Code writes its own type files into .claude-plugin/types when it loads the plugin.
        if not SKIP & set(parts) and parts[:2] != (".claude-plugin", "types"):
            yield path


class StandaloneTest(Sandbox):
    def test_a_copy_in_an_empty_place_does_a_whole_run(self):
        copy = self.base / "elsewhere" / "plugin"
        shutil.copytree(REPO, copy, symlinks=True, ignore=shutil.ignore_patterns(*SKIP))

        def run(*args):
            # -I: no PYTHONPATH, user packages or current folder that could lend the copy something it lacks.
            return subprocess.run([sys.executable, "-I", "-B", str(copy / "core" / "swarm.py"), *args], cwd=self.repo,
                                  capture_output=True, text=True, env=dict(os.environ), timeout=60)
        for args in (["doctor"], ["solve", "--topic", "t1", "--check", "true", "it is broken"], ["approve"], ["apply"]):
            done = run(*args)
            self.assertEqual(done.returncode, 0, f"{args}: {done.stdout}{done.stderr}")
        self.assertEqual((self.repo / "new.txt").read_text(), "build 1\n")

    def test_verify_notices_another_checkout_with_a_different_core(self):
        other = self.base / "other"
        shutil.copytree(CORE, other / "core", ignore=shutil.ignore_patterns("__pycache__"))
        def same():
            return subprocess.run([sys.executable, "-B", str(CORE / "verify.py"), "--same-as", str(other)],
                                  capture_output=True, text=True)
        self.assertEqual(same().returncode, 0)
        (other / "core" / "flow.py").write_text("older")
        self.assertEqual(same().returncode, 1)
        self.assertIn(f"{other} carries another version", same().stdout)

    def test_no_link_leaves_the_repository(self):
        for path in files():
            if path.is_symlink():
                self.assertTrue(path.resolve().is_relative_to(REPO), f"{path} points outside")

    def test_relative_paths_in_the_text_exist_here(self):
        for path in files():
            if path.suffix not in {".ts", ".tsx", ".json", ".md"} or not path.is_file():
                continue
            for ref in re.findall(r"""(?:["'`(]|python3 (?:-B )?)(\.\.?/[\w./-]+\.(?:py|tsx?|md|json|png|svg))""",
                                  path.read_text(encoding="utf-8")):
                if ref.startswith("./.claude-plugin/types/"):
                    continue  # written by Claude Code when it loads the plugin, so a fresh clone has none
                # A manifest in a subfolder names files from the root of the plugin.
                places = [(base / ref).resolve() for base in (path.parent, REPO)]
                self.assertTrue([p for p in places if p.is_relative_to(REPO) and p.exists()], f"{path}: {ref}")

    def test_nothing_personal_or_foreign_is_mentioned(self):
        for path in files():
            if path.suffix not in TEXT or not path.is_file() or path.name in UNREAD:
                continue
            text = path.read_text(encoding="utf-8")
            for pattern, what in FOREIGN:
                found = pattern.search(text)
                self.assertIsNone(found, f"{path} mentions {what}: {found and found.group()}")


if __name__ == "__main__":
    unittest.main()
