"""Simulate traffic, measure error rate and P95 latency, raise alerts and check input drift."""
import csv
import json
import logging
import math
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from aiapi.config import Settings
from aiapi.main import create_app
from aiapi.retrieval import _words, load_passages

ROOT = Path(__file__).resolve().parent
MAX_ERROR_RATE, MAX_P95_MS, MAX_DRIFT_INCREASE = 0.05, 500, 0.20

with open(ROOT / "data" / "golden.csv", newline="", encoding="utf-8") as f:
    NORMAL = [r["question"] for r in csv.DictReader(f) if r["expected_source"] != "NONE"]
DRIFTED = ["Which cryptocurrency should I buy?", "Recommend a pizza recipe with mushrooms",
           "Who scored in yesterday's football match?", "Translate good morning into Spanish",
           "Suggest a horror movie tonight"]


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.rows = []

    def emit(self, record):
        if hasattr(record, "latency_ms"):
            self.rows.append({"request_id": record.request_id, "version": record.version,
                              "status": record.status, "latency_ms": record.latency_ms})


def unknown_share(questions, vocabulary):
    words = [w for q in questions for w in _words(q)]
    return sum(w not in vocabulary for w in words) / len(words)


def main():
    capture = Capture()
    app = create_app(Settings(database_url="sqlite://", rate_limit_per_minute=1000))
    logging.getLogger("api").addHandler(capture)
    with TestClient(app) as client:
        def ask(body):
            client.post("/v1/questions", json=body, headers={"X-API-Key": "demo-key-123"})
        for q in NORMAL * 2:  # 30 normal requests
            ask({"text": q})
        for q in DRIFTED:
            ask({"text": q})
        for _ in range(5):  # invalid requests, to trigger the error alert
            ask({"text": ""})
    rows = capture.rows
    latencies = sorted(r["latency_ms"] for r in rows)
    p95 = latencies[math.ceil(0.95 * len(latencies)) - 1]
    error_rate = sum(r["status"] >= 400 for r in rows) / len(rows)
    vocabulary = set().union(*(_words(p.text) for p in load_passages(ROOT / "data" / "docs")))
    before, after = unknown_share(NORMAL, vocabulary), unknown_share(DRIFTED, vocabulary)
    alerts = []
    if error_rate > MAX_ERROR_RATE:
        alerts.append(f"ALERT error rate {error_rate:.1%} is above {MAX_ERROR_RATE:.0%}")
    if p95 > MAX_P95_MS:
        alerts.append(f"ALERT P95 {p95} ms is above {MAX_P95_MS} ms")
    if after - before > MAX_DRIFT_INCREASE:
        alerts.append(f"ALERT input drift: unknown words rose from {before:.1%} to {after:.1%}")
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    summary = {"requests": len(rows), "error_rate": round(error_rate, 3), "p95_ms": p95,
               "unknown_words_normal": round(before, 3), "unknown_words_drifted": round(after, 3), "alerts": alerts}
    (out / "monitoring.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), file=sys.stdout)


if __name__ == "__main__":
    main()