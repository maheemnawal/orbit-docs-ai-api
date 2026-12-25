"""Which release is live, and which search each release uses."""
import json
import os
from pathlib import Path

from .retrieval import search, search_v2

DIR = Path(__file__).resolve().parent.parent / "releases"
RELEASES = json.loads((DIR / "releases.json").read_text())


def current_release() -> str:
    """APP_RELEASE wins (tests, experiments); otherwise read releases/current.txt."""
    return os.getenv("APP_RELEASE") or (DIR / "current.txt").read_text().strip()


def run_search(release: str, question, passages, top_k: int = 3):
    config = RELEASES[release]
    if config["search"] == "v1":
        return search(question, passages, top_k)
    return search_v2(question, passages, top_k, config["min_score"])