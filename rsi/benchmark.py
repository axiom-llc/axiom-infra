"""Synthetic stubbed portfolio orchestration benchmark; no real Git or provider."""
import argparse
from hashlib import sha256
import json
import math
import platform
from pathlib import Path
from statistics import median
import tempfile
import time
from types import SimpleNamespace
from rsi.native import generate, pinned_file, read_registry, propose, GenerationError


def load(source):
    ns={"__name__":"rsi_infra_receipt",
        "__file__":str(Path(__file__).resolve().parents[1] / "portfolio_receipt.py")}
    exec(compile(source,"portfolio_receipt.py","exec"),ns)
    return ns


def fake_check(cmd,repo):
    return {"command":cmd,"exit_code":0,"stdout_tail":"","stderr_tail":""}


def isolate(ns, root):
    ns["ROOT"]=root
    ns["time"]=SimpleNamespace(time=lambda: 1740000000)
    ns["git"]=lambda p: ("a"*40,[])
    ns["checks_for"]=lambda n: ([(".", ["true"])], [])
    ns["run"]=fake_check
    return ns["build"]


def summarize(samples, operations):
    """Preserve paired observations; positive gain means lower latency."""
    if (type(operations) is not int or operations < 1 or len(samples) < 9
        or any(not isinstance(row, dict) or set(row) != {"base", "candidate"}
               or any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
                      for v in row.values()) for row in samples)):
        raise ValueError("invalid paired timing evidence")
    baseline = median(row["base"] for row in samples)
    candidate = median(row["candidate"] for row in samples)
    gains = [row["base"] - row["candidate"] for row in samples]
    gain = median(gains)
    legacy_gain = 100 * (baseline - candidate) / baseline
    status = ("POSITIVE_MACHINE_MEASUREMENT" if gain > 0 and legacy_gain > 0
              else "NONPOSITIVE_MEASUREMENT" if gain <= 0 and legacy_gain <= 0
              else "MIXED_OR_NONPOSITIVE")
    return {
        "paired_samples": len(samples), "operations_per_sample": operations,
        "observed_volume": len(samples) * operations,
        "measurement_unit": "ns/op",
        "samples_ns_per_op": samples,
        "baseline_median_ns_per_op": baseline,
        "candidate_median_ns_per_op": candidate,
        "paired_median_gain_ns_per_op": gain,
        "gain_percentage": legacy_gain,
        "paired_relative_gain_percentage": 100 * median(
            (row["base"] - row["candidate"]) / row["base"] for row in samples),
        "status": status,
    }


def measure(root):
    receipt=generate(root)
    if not receipt["candidates"]:
        return {"status":"NO_APPLICABLE_RULE", "source_revision": receipt["source_revision"],
                "promotion_authorized": False}
    if len(receipt["candidates"]) != 1:
        raise GenerationError("benchmark requires exactly one applicable candidate")
    root = root.resolve()
    revision = receipt["source_revision"]
    expected = receipt["candidates"][0]
    benchmark = pinned_file(root, revision, "rsi/benchmark.py")
    if expected["benchmark"] != "rsi/benchmark.py":
        raise GenerationError("benchmark not registered for candidate")
    matches = []
    for rule in read_registry(root, revision):
        source = pinned_file(root, revision, rule["path"])
        if propose(source, rule, revision) == expected:
            matches.append((rule, source))
    if len(matches) != 1:
        raise GenerationError("benchmark candidate identity mismatch")
    rule, source = matches[0]
    updated = source.replace(rule["before"], rule["after"], 1)
    original=load(source)
    candidate=load(updated)
    if original["ACTIVE"]!=candidate["ACTIVE"]:
        raise ValueError("portfolio scope changed")
    with tempfile.TemporaryDirectory() as d:
        checkout=Path(d)
        for name in original["ACTIVE"]:
            (checkout/name/".git").mkdir(parents=True)
        a=isolate(original,checkout)
        b=isolate(candidate,checkout)
        examples=[
            ((),{}), ((),{"selected":["axiom-infra"]}),
            ((),{"selected":["axiom-rag","axiom-apex"]}),
            ((),{"selected":[]}),
            ((),{"selected":("axiom-infra","axiom-rag")}),
            ((),{"selected":["missing"],"allow_missing":True}),
            ((),{"selected":["missing"],"allow_missing":False}),
        ]
        for positional,kwargs in examples:
            if a(*positional,**kwargs)!=b(*positional,**kwargs):
                raise ValueError("portfolio report/digest behavior changed")
        # Equal warmup and alternating order reduce systematic first-run bias.
        operations = 200
        for fn in (a, b):
            for _ in range(operations):
                fn(["axiom-infra"])
        samples=[]
        for i in range(11):
            order=(("base",a),("candidate",b)) if i%2==0 else (
                ("candidate",b),("base",a))
            result={}
            for label,fn in order:
                start=time.perf_counter_ns()
                for _ in range(operations):
                    fn(["axiom-infra"])
                result[label]=(time.perf_counter_ns()-start)/operations
            samples.append(result)
    if generate(root, revision) != receipt:
        raise GenerationError("candidate inputs changed during benchmark")
    report = {
        "schema":"axiom-native-rsi/benchmark-v1",
        "repository": receipt["repository"],
        "source_revision":revision,
        "candidate_id":expected["candidate_id"],
        "source_sha256":sha256(source.encode()).hexdigest(),
        "candidate_sha256":sha256(updated.encode()).hexdigest(),
        "patch_sha256":expected["patch_sha256"],
        "benchmark_sha256":sha256(benchmark.encode()).hexdigest(),
        "workload_id":"synthetic-single-selected-repo",
        "workload_provenance":"synthetic single-selected-repo orchestration with stubbed Git/CI",
        "environment":{"python":platform.python_version(), "system":platform.system(),
                       "machine":platform.machine(), "clock":"perf_counter_ns"},
        "quality_cases":len(examples),
        "quality_equivalent":True,"promotion_authorized":False,
        "production_frequency":None,
        **summarize(samples, operations),
    }
    report["receipt_sha256"] = sha256(json.dumps(
        report, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        allow_nan=False).encode()).hexdigest()
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    report=measure(Path(__file__).resolve().parents[1])
    if args.output:
        args.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report,sort_keys=True))
