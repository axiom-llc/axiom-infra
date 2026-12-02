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
    return read("rev-parse", "HEAD"), read("status", "--porcelain=v1").splitlines()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def build(selected=None, allow_missing=False, pins=None):
    if pins is not None and (set(pins) != set(ACTIVE) or any(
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
        head, dirty = git(path)
        checks, limits = checks_for(name)
        match = expected is None or expected == head
        results = []
        if match and not dirty:
            for folder, argv in checks:
                result = run(argv, path / folder)
                results.append(dict(result, directory=folder))
        if not match:
            limits.append("checkout revision differs from pinned inventory")
        ok = bool(results) and match and not dirty and all(row["exit_code"] == 0 for row in results)
        repos[name] = {"head": head, "expected_head": expected, "clean": not dirty, "working_tree": dirty[:20],
                       "coverage": "none" if not results else "partial" if limits else "full",
                       "limitation": " ".join(limits) or None, "checks": results,
                       "status": "FAIL" if not ok else "PASS_WITH_LIMITS" if limits else "PASS"}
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
