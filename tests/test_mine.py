"""My own extra tests (the original tests/test_api.py is untouched)."""
import time

import pytest
from fastapi.testclient import TestClient

from aiapi.config import Settings
from aiapi.main import create_app
from aiapi.routers.deps import get_provider

READER = {"X-API-Key": "demo-key-123"}  # reader credentials
EDITOR = {"X-API-Key": "demo-key-456"}  # editor credentials
ADMIN = {"X-API-Key": "demo-key-789"}  # admin credentials


def make_settings(tmp_path, **extra) -> Settings:
    """Offline settings: temporary uploads, fast timeouts, no report delay."""
    base = dict(database_url="sqlite://", upload_dir=tmp_path / "uploads", report_delay_seconds=0.0,
                provider_timeout_seconds=0.3, provider_retries=2)
    base.update(extra)  # allow a test to override anything
    return Settings(**base)


@pytest.fixture()
def client(tmp_path):
    """Fresh app and in-memory database for every test."""
    with TestClient(create_app(make_settings(tmp_path))) as c:
        yield c


class FlakyProvider:
    """Times out on the first call, then answers: proves the retry logic works."""

    name = "flaky"

    def __init__(self):
        self.calls = 0  # how many times the service called us

    def complete(self, question, passages):
        self.calls += 1
        if self.calls == 1:
            time.sleep(1)  # longer than the 0.3 s timeout
        return "recovered answer"


def test_retry_succeeds_after_one_timeout(client):
    provider = FlakyProvider()
    client.app.dependency_overrides[get_provider] = lambda: provider  # dependency override
    r = client.post("/v1/questions", json={"text": "leave policy"}, headers=READER)
    assert r.status_code == 201 and r.json()["answer"] == "recovered answer"
    assert provider.calls == 2  # one timeout + one successful retry


def test_cleanup_deletes_finished_jobs_for_admin(client):
    client.post("/v1/reports", json={"topic": "leave policy"}, headers=EDITOR)  # finishes at once in tests
    r = client.post("/v1/admin/cleanup", headers=ADMIN)
    assert r.status_code == 200 and r.json()["deleted_jobs"] >= 1


def test_cleanup_forbidden_for_editor(client):
    assert client.post("/v1/admin/cleanup", headers=EDITOR).status_code == 403


def test_exe_upload_is_rejected(client):
    r = client.post("/v1/documents", files={"file": ("virus.exe", b"MZ...", "application/octet-stream")},
                    headers=EDITOR)
    assert r.status_code == 415 and r.json()["error"]["code"] == "BAD_FILE_TYPE"


def test_upload_is_stored_under_random_name(client, tmp_path):
    client.post("/v1/documents", files={"file": ("../../evil.md", b"# Notes\nhello", "text/markdown")},
                headers=EDITOR)
    saved = list((tmp_path / "uploads").iterdir())  # everything must stay inside the upload folder
    assert len(saved) == 1 and saved[0].name != "evil.md" and saved[0].suffix == ".md"


def test_different_idempotency_keys_make_different_jobs(client):
    a = client.post("/v1/reports", json={"topic": "leave"}, headers={**EDITOR, "Idempotency-Key": "k1"}).json()
    b = client.post("/v1/reports", json={"topic": "leave"}, headers={**EDITOR, "Idempotency-Key": "k2"}).json()
    assert a["id"] != b["id"]


def test_data_persists_across_app_restart(tmp_path):
    db = f"sqlite:///{(tmp_path / 'persist.db').as_posix()}"  # a real file, not in-memory
    with TestClient(create_app(make_settings(tmp_path, database_url=db))) as first:
        qid = first.post("/v1/questions", json={"text": "leave policy"}, headers=READER).json()["id"]
    with TestClient(create_app(make_settings(tmp_path, database_url=db))) as second:  # "restart"
        r = second.get(f"/v1/questions/{qid}", headers=READER)
        assert r.status_code == 200 and r.json()["id"] == qid


def test_validation_error_has_standard_shape(client):
    r = client.post("/v1/questions", json={}, headers=READER)
    assert r.status_code == 422 and "error" in r.json()