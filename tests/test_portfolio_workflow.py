import unittest
from pathlib import Path
from unittest.mock import Mock

import portfolio_receipt as pr
from public_inventory import resolve


def row(name, **overrides):
    return dict({"name": name, "default_branch": "main", "owner": {"login": "axiom-llc"},
                 "archived": False, "private": False}, **overrides)


class PortfolioWorkflowTests(unittest.TestCase):
    def test_paginated_public_scope(self):
        rows = [row(n) for n in pr.ACTIVE]
        read = Mock(return_value="a"*40)
        pins = resolve([rows[:2], rows[2:] + [row("archived", archived=True),
                       row("private", private=True), row("foreign", owner={"login": "other"})]], "b"*40, read)
        self.assertEqual(set(pins), set(pr.ACTIVE))
        self.assertEqual(pins["axiom-infra"], "b"*40)
        self.assertEqual(read.call_count, len(pr.ACTIVE)-1)

    def test_inventory_drift_and_bad_revision_stop_before_execution(self):
        rows = [row(n) for n in pr.ACTIVE]
        for pages in [[rows[:-1]], [rows+[row("new-active")]], [rows, rows]]:
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                resolve(pages, "a"*40, lambda *args: "a"*40)
        with self.assertRaises(ValueError):
            resolve([rows], "a"*40, lambda *args: "main")

    def test_checkout_receipt_and_integration_contract(self):
        text = Path(".github/workflows/portfolio.yml").read_text()
        self.assertNotIn("secrets.", text)
        self.assertIn("git -C \"$repo\" rev-parse HEAD", text)
        self.assertIn("--pins", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("cp -a ../axiom-apex/packages/ason ../axiom-ason", text)
        self.assertIn("python core_stack.py", text)
        self.assertIn("if-no-files-found: error", text)
        self.assertIn("retention-days: 1", text)
