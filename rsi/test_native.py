"""Infra native generator, workload equivalence and real Git reverse."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from rsi.native import GenerationError, generate, propose, validate_rule
from rsi.benchmark import isolate, load, measure, summarize

ROOT=Path(__file__).resolve().parents[1]
RULE=json.loads((ROOT/"rsi/generators.json").read_text())["rules"][0]
SRC=(ROOT/RULE["path"]).read_text()


class NativeInfraTests(unittest.TestCase):
    def test_revision_bound_and_stable_generator(self):
        r=generate(ROOT)
        self.assertEqual(len(r["candidates"]),1)
        self.assertFalse(r["mutation_authority"])
        self.assertEqual(propose(SRC,RULE,"a"*40),propose(SRC,RULE,"a"*40))
        self.assertIsNone(propose(SRC.replace(RULE["before"],RULE["after"],1),RULE,"a"*40))
        with self.assertRaises(GenerationError):
            generate(ROOT,"a"*40)

    def test_unsafe_and_ambiguous_sources(self):
        for p in ("../x.py","/secret.py","rsi/native.py","tests/test_x.py"):
            with self.assertRaises(GenerationError):
                validate_rule({**RULE,"path":p})
        with self.assertRaises(GenerationError):
            propose(SRC+RULE["before"],RULE,"a"*40)

    def test_stale_anchor_and_traversal_rejected(self):
        with self.assertRaises(GenerationError):
            propose("unrelated = True\n", RULE, "a"*40)
        for rule in ({**RULE, "benchmark": "rsi/../other.py"},
                     {**RULE, "tests": ["tests/test_x/../../other.py"]},
                     {**RULE, "tests": RULE["tests"] * 2}):
            with self.assertRaises(GenerationError):
                validate_rule(rule)

    def test_pinned_registry_and_validation_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            paths = ["rsi/native.py", "rsi/generators.json", RULE["path"],
                     RULE["benchmark"], *RULE["tests"]]
            for path in paths:
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes((ROOT / path).read_bytes())
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "commit", "-qm", "baseline"],
                           cwd=root, check=True)
            self.assertEqual(len(generate(root)["candidates"]), 1)
            for path in paths:
                file = root / path
                original = file.read_bytes()
                file.write_bytes(original + b"\n")
                with self.assertRaises(GenerationError):
                    generate(root)
                file.write_bytes(original)
            target = root / RULE["path"]
            target.unlink()
            with self.assertRaises(GenerationError):
                generate(root)

    def test_exact_reverse_and_isolated_semantics(self):
        patch=propose(SRC,RULE,"a"*40)["patch"]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            f=root/RULE["path"]
            f.write_text(SRC)
            prior=f.read_bytes()
            subprocess.run(["git","init","-q"],cwd=root,check=True)
            for args in (("apply","--check","-"),("apply","-"),
                         ("apply","-R","--check","-"),("apply","-R","-")):
                subprocess.run(["git",*args],cwd=root,input=patch,text=True,check=True,
                               capture_output=True)
            self.assertEqual(f.read_bytes(),prior)
            a,b=load(SRC),load(SRC.replace(RULE["before"],RULE["after"],1))
            for name in a["ACTIVE"]:
                (root/name/".git").mkdir(parents=True)
            x,y=isolate(a,root),isolate(b,root)
            self.assertEqual(x(),y())
            self.assertEqual(x(["axiom-infra"]),y(["axiom-infra"]))

    def test_independent_paired_benchmark(self):
        result=measure(ROOT)
        self.assertEqual(result["paired_samples"],11)
        self.assertEqual(result["observed_volume"],2200)
        self.assertEqual(result["measurement_unit"],"ns/op")
        self.assertTrue(result["quality_equivalent"])
        self.assertFalse(result["promotion_authorized"])
        self.assertIsNone(result["production_frequency"])
        candidate = generate(ROOT)["candidates"][0]
        for key in ("source_revision", "candidate_id", "source_sha256",
                    "candidate_sha256", "patch_sha256"):
            self.assertEqual(result[key], candidate[key])
        digest = result.pop("receipt_sha256")
        self.assertEqual(digest, hashlib.sha256(json.dumps(
            result, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
            allow_nan=False).encode()).hexdigest())

    def test_signed_paired_gain_not_difference_of_medians(self):
        pairs = [{"base": 2, "candidate": 1},
                 {"base": 100, "candidate": 99},
                 {"base": 3, "candidate": 101}] * 3
        report = summarize(pairs, 200)
        self.assertEqual(report["paired_median_gain_ns_per_op"], 1)
        self.assertEqual(report["status"], "MIXED_OR_NONPOSITIVE")
        self.assertEqual(report["gain_percentage"], -3200)
        self.assertAlmostEqual(report["paired_relative_gain_percentage"], 1)
        self.assertLess(report["baseline_median_ns_per_op"],
                        report["candidate_median_ns_per_op"])
        reverse = summarize([{"base": row["candidate"], "candidate": row["base"]}
                             for row in pairs], 200)
        self.assertEqual(reverse["status"], "MIXED_OR_NONPOSITIVE")
        self.assertEqual(reverse["paired_median_gain_ns_per_op"], -1)
        self.assertAlmostEqual(reverse["gain_percentage"], 100 * 96 / 99)
        self.assertAlmostEqual(reverse["paired_relative_gain_percentage"], -100 / 99)
        for gain in (-1, 0, 1):
            report = summarize([{"base": 2, "candidate": 2-gain}]*9, 200)
            self.assertEqual(report["paired_median_gain_ns_per_op"], gain)
            self.assertEqual(report["gain_percentage"], gain * 50)
            self.assertEqual(report["paired_relative_gain_percentage"], gain * 50)
            self.assertEqual(report["status"], "POSITIVE_MACHINE_MEASUREMENT"
                             if gain > 0 else "NONPOSITIVE_MEASUREMENT")
        for value in (True, 0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                summarize([{"base": value, "candidate": 1}]*9, 200)


if __name__=="__main__":
    unittest.main()
