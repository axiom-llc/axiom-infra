import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import portfolio_receipt as pr


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in pr.ACTIVE:
            (self.root / name / ".git").mkdir(parents=True)
        for item in [patch.object(pr, "ROOT", self.root),
                     patch.object(pr, "git", return_value=("a" * 40, [])),
                     patch.object(pr, "run", return_value={"exit_code": 0})]:
            item.start()
            self.addCleanup(item.stop)
        self.pins = dict.fromkeys(pr.ACTIVE, "a" * 40)

    def test_partial_selection_and_self_excluding_digest(self):
        receipt = pr.build(["axiom-infra"], pins=self.pins)
        self.assertEqual(receipt["status"], "PASS_WITH_LIMITS")
        self.assertEqual(receipt["coverage"], "partial")
        actual = receipt.pop("receipt_sha256")
        self.assertEqual(actual, hashlib.sha256(pr.canonical(receipt)).hexdigest())

    def test_wrong_revision_cannot_pass_or_execute(self):
        self.pins["axiom-infra"] = "b" * 40
        with patch.object(pr, "run") as run:
            receipt = pr.build(["axiom-infra"], allow_missing=True, pins=self.pins)
        self.assertEqual(receipt["status"], "FAIL")
        run.assert_not_called()

    def test_dirty_checkout_cannot_pass(self):
        with patch.object(pr, "git", return_value=("a"*40, [" M changed"])):
            self.assertEqual(pr.build(["axiom-infra"])["status"], "FAIL")

    def test_missing_modes(self):
        (self.root / "axiom-infra" / ".git").rmdir()
        self.assertEqual(pr.build(["axiom-infra"])["status"], "FAIL")
        self.assertEqual(pr.build(["axiom-infra"], True)["repositories"]["axiom-infra"]["status"], "UNAVAILABLE")
        self.assertEqual(pr.build(["axiom-infra"], True, self.pins)["status"], "FAIL")

    def test_dependency_failures_propagate(self):
        with patch.object(pr, "run", return_value={"exit_code": 1}):
            self.assertEqual(pr.build(pins=self.pins)["status"], "FAIL")

    def test_unexecuted_scope_is_explicit(self):
        with patch.dict("os.environ", GITHUB_ACTIONS="true"), patch.object(pr.shutil, "which", return_value=None):
            receipt = pr.build(pins=self.pins)
        self.assertEqual(receipt["status"], "PASS_WITH_LIMITS")
        demos = receipt["repositories"]["axiom-demos"]
        self.assertEqual(demos["status"], "PASS_WITH_LIMITS")
        self.assertIn("Chromium", demos["limitation"])
        self.assertIn("Blender", demos["limitation"])
