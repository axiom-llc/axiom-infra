"""Resolve the public CI inventory once per run. Output only reviewed public names."""
import argparse
import json
import re
import subprocess
from urllib.parse import quote

from portfolio_receipt import ACTIVE

OWNER = "axiom-llc"


def resolve(pages, event_sha, read_ref):
    if not re.fullmatch(r"[0-9a-f]{40}", event_sha):
        raise ValueError("invalid workflow revision")
    branches = {}
    for page in pages:
        for row in page:
            if row["owner"]["login"] != OWNER or row["private"] or row["archived"]:
                continue
            name = row["name"]
            if name in branches:
                raise ValueError("duplicate repository in paginated inventory")
            branches[name] = row["default_branch"]
    if set(branches) != set(ACTIVE):
        raise ValueError("live public inventory differs from the validation recipes; review membership")
    pins = {}
    for name, branch in sorted(branches.items()):
        sha = event_sha if name == "axiom-infra" else read_ref(name, branch)
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError(f"invalid public revision for {name}")
        pins[name] = sha
    return pins


def api(*args):
    return json.loads(subprocess.check_output(["gh", "api", *args], text=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event_sha")
    args = parser.parse_args()
    pages = api("--paginate", "--slurp", f"users/{OWNER}/repos?type=owner&per_page=100")

    def read_ref(name, branch):
        ref = api(f"repos/{OWNER}/{name}/git/ref/heads/{quote(branch, safe='/')}")
        return ref["object"]["sha"]

    print(json.dumps(resolve(pages, args.event_sha, read_ref), sort_keys=True))


if __name__ == "__main__":
    main()
