"""Score a release on the golden set, log it to MLflow and apply the release gate.

Usage: python evaluate.py 1.1.0      (exit code 0 = pass, 1 = blocked)
"""
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import mlflow

from aiapi.release import RELEASES, current_release, run_search
from aiapi.retrieval import load_passages

ROOT = Path(__file__).resolve().parent
THRESHOLDS = {"correctness": 0.80, "refusal_accuracy": 0.70}


def evaluate(release):
    passages = load_passages(ROOT / "data" / "docs")
    rows = []
    with open(ROOT / "data" / "golden.csv", newline="", encoding="utf-8") as f:
        for case in csv.DictReader(f):
            found = run_search(release, case["question"], passages)
            got = found[0].source if found else "NONE"
            rows.append({**case, "got": got, "passed": got == case["expected_source"]})
    answerable = [r for r in rows if r["expected_source"] != "NONE"]
    unanswerable = [r for r in rows if r["expected_source"] == "NONE"]
    metrics = {"correctness": sum(r["passed"] for r in answerable) / len(answerable),
               "refusal_accuracy": sum(r["passed"] for r in unanswerable) / len(unanswerable)}
    return rows, metrics


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "not-a-git-repo"


def data_hash():
    h = hashlib.sha256()
    for p in [ROOT / "data" / "golden.csv", *sorted((ROOT / "data" / "docs").glob("*.md"))]:
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:12]


def main(release):
    rows, metrics = evaluate(release)
    passed = all(metrics[k] >= v for k, v in THRESHOLDS.items())
    report = ROOT / "reports" / f"eval_{release}.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps({"release": release, "metrics": metrics, "thresholds": THRESHOLDS,
                                  "gate": "PASS" if passed else "BLOCKED", "cases": rows}, indent=2))
    mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
    mlflow.set_experiment("orbit-search")
    with mlflow.start_run(run_name=release):
        mlflow.log_params({"release": release, **{k: v for k, v in RELEASES[release].items() if k != "note"},
                           "top_k": 3, "model": "mock", "prompt_version": "mock-v1"})
        mlflow.set_tags({"code_version": git_commit(), "data_hash": data_hash(), "gate": "PASS" if passed else "BLOCKED"})
        mlflow.log_metrics(metrics)
        mlflow.log_artifact(str(report))
    print(release, {k: round(v, 3) for k, v in metrics.items()}, "PASS" if passed else "BLOCKED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else current_release()))