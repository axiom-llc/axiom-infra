#!/usr/bin/env python3
"""Execute offline public-repository recipes and emit a revision-bound receipt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# Relative working directory and argv. Archived components run from their active owners.
CHECKS = {
    "axiom-apex": [
        (".", ["python", "-m", "pytest", "tests", "-m", "not integration and not host_isolation", "-q"]),
        ("packages/ason", ["python", "-m", "pytest", "ason/tests", "-q"]),
        ("packages/api", ["python", "-m", "pytest", "tests", "-q"]),
        ("packages/harness", ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ],
    "axiom-demos": [
        (".", ["python", "-m", "pytest", "tests", "-q"]),
        ("voice-commander", ["python", "-m", "unittest", "-v", "test_config", "test_executor", "test_transcriber"]),
        ("news-briefing", ["make", "test"]),
        ("blender", ["python", "-m", "py_compile", "scene.py"]),
        ("blender", ["python", "-m", "json.tool", "scene.example.json"]),
        ("cybernetics", ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]),
        ("ops", ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ],
    "axiom-infra": [(".", ["python", "-m", "unittest", "discover", "-s", "tests", "-v"])],
    "axiom-llc.github.io": [(".", ["python", "-m", "unittest", "discover", "-s", "tests", "-v"])],
    "axiom-rag": [(".", ["python", "-m", "pytest", "tests", "-q"])],
    "axiom-research": [(".", ["python", "architecture/tests/check.py"]),
                       (".", ["python", "research_queue_check.py", "research-queue.json"])],
}
ACTIVE = tuple(sorted(CHECKS))


def checks_for(name):
    checks = list(CHECKS[name])
    limits = []
    if name == "axiom-apex":
        limits.append("Host isolation and provider integration are outside the offline matrix.")
    if name == "axiom-demos":
        if shutil.which("blender"):
            checks.append(("blender", ["bash", "tests/test_scene.sh"]))
        else:
            limits.append("Blender executable unavailable; scene sources checked.")
        if os.environ.get("GITHUB_ACTIONS") != "true" and (shutil.which("chromium") or shutil.which("chromium-browser")):
            checks.append(("wiki", ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]))
        else:
            limits.append("Wiki Chromium regression requires a supported browser environment.")
    return checks, limits


def run(cmd, cwd):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    argv = [sys.executable, *cmd[1:]] if cmd[0] == "python" else cmd
    try:
        result = subprocess.run(argv, cwd=cwd, env=env, text=True, capture_output=True, timeout=480)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": cmd, "exit_code": 1, "stderr_tail": str(exc)}
    return {"command": cmd, "exit_code": result.returncode,
            "stdout_tail": result.stdout[-1200:], "stderr_tail": result.stderr[-1200:]}


def git(repo):
    def read(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    if Path(read("rev-parse", "--show-toplevel")).resolve() != repo.resolve():
        raise ValueError("checkout root mismatch")
    head = read("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("invalid checkout revision")
    return head, read("status", "--porcelain=v1", "--untracked-files=all",
                      "--ignore-submodules=none").splitlines()


def observe_checkout(path):
    try:
        return git(path)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None


def verify_checkout(row, path):
    head, dirty = observe_checkout(path)
    row["final_head"] = head
    row["final_clean"] = dirty == [] if dirty is not None else None
    if head == row["head"] and dirty == []:
        return True
    reason = ("checkout readback unavailable" if head is None or dirty is None else
              "checkout changed during validation")
    if reason not in (row["limitation"] or ""):
        row["limitation"] = " ".join(filter(None, (row["limitation"], reason)))
    row["status"] = "FAIL"
    row["coverage"] = "partial" if row["checks"] else "none"
    return False


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def build(selected=None, allow_missing=False, pins=None):
    if pins is not None and (not isinstance(pins, dict) or set(pins) != set(ACTIVE) or any(
        not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{40}", v) for v in pins.values()
    )):
        raise ValueError("pins must cover the complete public inventory with exact revisions")
    repos = {}
    names=list(selected) if selected else list(ACTIVE)
    for name in dict.fromkeys(names):
        path = ROOT / name
        expected = pins[name] if pins is not None else None
        if not (path / ".git").exists():
            limited = allow_missing and expected is None
            repos[name] = {"status": "UNAVAILABLE" if limited else "MISSING", "coverage": "none",
                           "limitation": "repository checkout unavailable", "expected_head": expected}
            continue
        head, dirty = observe_checkout(path)
        checks, limits = checks_for(name)
        match = head is not None and (expected is None or expected == head)
        if head is None or dirty is None:
            limits.append("initial checkout readback unavailable")
        elif not match:
            limits.append("checkout revision differs from pinned inventory")
        row = {"head": head, "expected_head": expected, "clean": dirty == [],
               "working_tree": dirty[:20] if dirty is not None else None,
               "coverage": "none", "limitation": " ".join(limits) or None,
               "checks": [], "status": "FAIL", "final_head": head,
               "final_clean": dirty == [] if dirty is not None else None}
        repos[name] = row
        if not match or dirty != []:
            continue
        stable = True
        for folder, argv in checks:
            result = run(argv, path / folder)
            row["checks"].append(dict(result, directory=folder))
            if not verify_checkout(row, path):
                stable = False
                break
        complete = len(row["checks"]) == len(checks)
        ok = stable and complete and bool(checks) and all(
            result["exit_code"] == 0 for result in row["checks"])
        row["coverage"] = ("none" if not row["checks"] else
                           "full" if stable and complete and not limits else "partial")
        row["status"] = "FAIL" if not ok else "PASS_WITH_LIMITS" if limits else "PASS"
    # Later recipes can affect sibling repositories. Recheck every executed
    # checkout before computing the final status and receipt digest.
    for name, row in repos.items():
        if row.get("checks"):
            verify_checkout(row, ROOT / name)
    failed = any(row["status"] in {"MISSING", "FAIL"} for row in repos.values())
    partial = set(repos) != set(ACTIVE) or any(row["coverage"] != "full" for row in repos.values())
    status = "FAIL" if failed else "PASS_WITH_LIMITS" if partial else "PASS"
    receipt = {"schema": "axiom-portfolio-validation/receipt-v2", "scope": "public-recipes",
               "generated_at": int(time.time()), "coverage": "partial" if partial else "full",
               "limitation": "One or more public recipes have limited coverage." if partial else None,
               "repositories": repos, "status": status}
    receipt["receipt_sha256"] = hashlib.sha256(canonical(receipt)).hexdigest()
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", action="append", choices=ACTIVE)
    parser.add_argument("--allow-missing", action="store_true")
    parser.add_argument("--pins", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    pins = json.loads(args.pins.read_text()) if args.pins else None
    receipt = build(args.repo, args.allow_missing, pins)
    raw = json.dumps(receipt, indent=2) + "\n"
    if args.output:
        args.output.write_text(raw)
    print(raw, end="")
    return int(receipt["status"] == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
