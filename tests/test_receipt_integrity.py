"""Revision-bound receipt integrity on real temporary Git repositories."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import portfolio_receipt as pr


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


class ReceiptIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.names = ("axiom-infra", "axiom-rag")
        self.pins = dict.fromkeys(pr.ACTIVE, "a" * 40)
        for name in self.names:
            path = self.root / name
            path.mkdir()
            git(path, "init", "-q")
            (path / "tracked.txt").write_text("original")
            git(path, "add", "tracked.txt")
            git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", "baseline")
            self.pins[name] = git(path, "rev-parse", "HEAD")
        self.addCleanup(patch.stopall)
        patch.object(pr, "ROOT", self.root).start()
        patch.object(pr, "checks_for", return_value=([(".", ["probe"]), (".", ["probe2"])], [])).start()

    def test_stable_checkout_and_digest(self):
        with patch.object(pr, "run", return_value={"exit_code": 0}):
            receipt = pr.build([self.names[0]], pins=self.pins)
        row = receipt["repositories"][self.names[0]]
        self.assertEqual(row["status"], "PASS")
        self.assertEqual(row["head"], row["final_head"])
        self.assertIs(row["final_clean"], True)
        digest = receipt.pop("receipt_sha256")
        self.assertEqual(digest, hashlib.sha256(pr.canonical(receipt)).hexdigest())

    def test_mutating_check_stops_following_checks(self):
        def mutate(cmd, cwd):
            (cwd / "tracked.txt").write_text("changed")
            return {"exit_code": 0}
        with patch.object(pr, "run", side_effect=mutate) as run:
            receipt = pr.build([self.names[0]], pins=self.pins)
        row = receipt["repositories"][self.names[0]]
        self.assertEqual(receipt["status"], "FAIL")
        self.assertEqual(row["coverage"], "partial")
        self.assertIs(row["final_clean"], False)
        self.assertEqual(run.call_count, 1)

    def test_clean_commit_drift_fails(self):
        def mutate(cmd, cwd):
            git(cwd, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "--allow-empty", "-qm", "advanced")
            return {"exit_code": 0}
        with patch.object(pr, "run", side_effect=mutate):
            receipt = pr.build([self.names[0]], pins=self.pins)
        row = receipt["repositories"][self.names[0]]
        self.assertEqual(row["status"], "FAIL")
        self.assertNotEqual(row["head"], row["final_head"])
        self.assertIs(row["final_clean"], True)

    def test_later_sibling_mutation_invalidates_earlier_pass(self):
        def mutate(cmd, cwd):
            if cwd.name == self.names[1]:
                (self.root / self.names[0] / "tracked.txt").write_text("changed")
            return {"exit_code": 0}
        with patch.object(pr, "run", side_effect=mutate):
            receipt = pr.build(self.names, pins=self.pins)
        self.assertEqual(receipt["status"], "FAIL")
        self.assertEqual(receipt["repositories"][self.names[0]]["status"], "FAIL")

    def test_readback_failure_cannot_pass(self):
        with patch.object(pr, "git", side_effect=[(self.pins[self.names[0]], []),
                                                    OSError("read unavailable"),
                                                    OSError("read unavailable")]), \
             patch.object(pr, "run", return_value={"exit_code": 0}) as run:
            receipt = pr.build([self.names[0]], pins=self.pins)
        self.assertEqual(receipt["status"], "FAIL")
        self.assertIsNone(receipt["repositories"][self.names[0]]["final_clean"])
        self.assertEqual(run.call_count, 1)

    def test_git_configuration_cannot_hide_untracked_files(self):
        path = self.root / self.names[0]
        git(path, "config", "status.showUntrackedFiles", "no")
        (path / "untracked.txt").write_text("unexpected")
        with patch.object(pr, "run") as run:
            receipt = pr.build([self.names[0]], pins=self.pins)
        self.assertEqual(receipt["status"], "FAIL")
        run.assert_not_called()
