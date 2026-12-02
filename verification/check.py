"""Exercise the native infra suite or validate receipt decisions on a real temporary checkout."""
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import portfolio_receipt as receipt


def simulation():
    with tempfile.TemporaryDirectory() as temp:
        parent = Path(temp)
        checkout = parent / "axiom-infra"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        (checkout / "probe.py").write_text('print("offline probe")\n')
        subprocess.run(["git", "add", "probe.py"], cwd=checkout, check=True)
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                        "commit", "-qm", "fixture"], cwd=checkout, check=True)
        head, dirty = receipt.git(checkout)
        if dirty:
            raise AssertionError(dirty)
        pins = dict.fromkeys(receipt.ACTIVE, head)
        with patch.object(receipt, "ROOT", parent), patch.dict(receipt.CHECKS, {"axiom-infra": [(".", ["python", "probe.py"])]}):
            valid = receipt.build(["axiom-infra"], pins=pins)["repositories"]["axiom-infra"]
            if valid["status"] != "PASS" or valid["checks"][0]["stdout_tail"].strip() != "offline probe":
                raise AssertionError(valid)
            print("RDI_ASSERTION exact-checkout PASS")
            pins["axiom-infra"] = "0"*40
            stale = receipt.build(["axiom-infra"], pins=pins)["repositories"]["axiom-infra"]
            if stale["status"] != "FAIL" or stale["checks"]:
                raise AssertionError(stale)
            print("RDI_ASSERTION stale-checkout PASS")


if __name__ == "__main__":
    if sys.argv[1:] == ["unit"]:
        subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                       cwd=ROOT, check=True)
        print("RDI_ASSERTION infra-suite PASS")
    elif sys.argv[1:] == ["simulation"]:
        simulation()
    else:
        sys.exit("usage: check.py {unit|simulation}")
