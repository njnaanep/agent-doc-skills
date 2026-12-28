import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401
import guard_out


class GuardOutTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / ".gitignore").write_text("/out/\n", encoding="utf-8")

    def refused(self, path):
        with self.assertRaises(guard_out.GuardError):
            guard_out.check(str(path))

    def test_outside_a_repository_and_in_an_ignored_folder(self):
        guard_out.check(str(self.root / "elsewhere" / "deep"))
        guard_out.check(str(self.repo / "out"))
        guard_out.check(str(self.repo / "out" / "guide"))

    def test_inside_a_repository(self):
        self.refused(self.repo)
        self.refused(self.repo / "docs")

    def test_a_repository_that_git_refuses_to_read(self):
        with mock.patch.dict(guard_out.os.environ, GIT_TEST_ASSUME_DIFFERENT_OWNER="1"):
            self.refused(self.repo / "docs")
            guard_out.check(str(self.root / "elsewhere"))

    def test_inside_a_hook_of_another_repository(self):
        with mock.patch.dict(guard_out.os.environ, GIT_DIR=str(self.repo / ".git"), GIT_WORK_TREE=str(self.root)):
            guard_out.check(str(self.root / "elsewhere"))
            self.refused(self.repo / "docs")

    def test_without_git_any_repository_is_refused(self):
        with mock.patch.object(guard_out.shutil, "which", return_value=None):
            self.refused(self.repo / "out")
            guard_out.check(str(self.root / "elsewhere"))


if __name__ == "__main__":
    unittest.main()
