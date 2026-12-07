# SPDX-License-Identifier: LGPL-2.1-or-later

"""Tests for SubWCRev.py: python3 -m unittest test_subwcrev (from src/Tools)."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GIT_ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="t",
    GIT_AUTHOR_EMAIL="t@example.org",
    GIT_COMMITTER_NAME="t",
    GIT_COMMITTER_EMAIL="t@example.org",
)


class SubWCRevTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        self.bindir = os.path.join(self.tmp, "bin")
        self.elsewhere = os.path.join(self.tmp, "elsewhere")
        for d in (self.repo, os.path.join(self.bindir, "src", "Build"), self.elsewhere):
            os.makedirs(d)
        with open(os.path.join(self.bindir, "src", "Build", "Version.h.in"), "w") as f:
            f.write('#define FCRevision "$WCREV$"\n')
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("a\n")
        for cmd in (["init", "-q"], ["add", "a.txt"], ["commit", "-q", "-m", "first"]):
            subprocess.run(["git"] + cmd, cwd=self.repo, env=GIT_ENV, check=True)
        self.hash = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True
        ).stdout.strip()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, *args):
        subprocess.run(
            [sys.executable, os.path.join(HERE, "SubWCRev.py")] + list(args),
            cwd=self.elsewhere,
            env=GIT_ENV,
            check=True,
            capture_output=True,
        )
        with open(os.path.join(self.bindir, "src", "Build", "Version.h.out")) as f:
            return f.read()

    def testGitInfoComesFromTheSourceDirectoryNotTheWorkingDirectory(self):
        out = self._run("--srcdir=" + self.repo, "--bindir=" + self.bindir)
        self.assertIn(self.hash, out)

    def testShortSourceOptionTakesItsArgument(self):
        out = self._run("-s", self.repo, "-b", self.bindir)
        self.assertIn(self.hash, out)


if __name__ == "__main__":
    unittest.main()
