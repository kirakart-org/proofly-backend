"""Studio draft and published snapshot persistence tests."""

import importlib.util
import json
import uuid
from pathlib import Path

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_groq")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai.design_engine import ai_client, service
from ai.design_engine.routes import router as studio_router
from ai.website_builder import config
from database import Base, get_db
from models import Business, StudioWebsiteDocument
from tests.studio_api_fixtures import create_business, create_user
from tests.studio_design_fixtures import SCENARIOS

API = "/api/v1/ai/studio"


def _no_llm(*_args, **_kwargs):
    raise AssertionError("LLM must not be called in AI_MOCK_MODE")


class Harness:
    def __init__(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False)

        def override():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app = FastAPI()
        app.include_router(studio_router)
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        with self.Session() as db:
            user, self.auth = create_user(db, "owner@example.com", 200)
            other, self.other_auth = create_user(db, "other@example.com", 200)
            self.businesses = {
                name: create_business(db, user.id, make()["business_context"]).id
                for name, make in list(SCENARIOS.items())[:2]
            }

    def generate(self, name):
        business_id = self.businesses[name]
        prompt = "A warm, handmade bakery website with a cosy neighbourhood feel." if name == "artisan_bakery" else "An elegant portfolio website."
        return self.client.post(
            f"{API}/generate",
            json={"business_id": business_id, "prompt": prompt},
            headers={**self.auth, "Idempotency-Key": str(uuid.uuid4())},
        )


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(config, "AI_MOCK_MODE", True)
    monkeypatch.setattr(ai_client, "request_json", _no_llm)
    for name in ("business_analysis", "website_planner", "website_content_generator"):
        module = __import__(f"ai.website_builder.graph.nodes.{name}", fromlist=["AI_MOCK_MODE"])
        monkeypatch.setattr(module, "AI_MOCK_MODE", True)
        monkeypatch.setattr(module, "get_groq_model", _no_llm)
    harness = Harness()
    yield harness
    harness.engine.dispose()


def _save(api, business_id, studio_data, revision, auth=None):
    return api.client.put(
        f"{API}/websites/latest",
        params={"business_id": business_id},
        json={"studio_data": studio_data, "expected_revision": revision, "schema_version": 1},
        headers=auth or api.auth,
    )


def test_save_and_reload_draft(api):
    generated = api.generate("artisan_bakery").json()
    business_id = api.businesses["artisan_bakery"]
    latest = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    assert latest["schema_version"] == 1 and latest["revision"] >= 1
    edited = generated["studio_data"]
    edited["root"]["props"]["title"] = "Canonical Draft"
    saved = _save(api, business_id, edited, latest["revision"])
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["revision"] == latest["revision"] + 1
    assert body["schema_version"] == 1
    reloaded = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    assert reloaded["studio_data"]["root"]["props"]["title"] == "Canonical Draft"
    assert reloaded["revision"] == body["revision"]


def test_two_businesses_keep_separate_drafts(api):
    names = list(api.businesses)
    first = api.generate(names[0]).json()["studio_data"]
    second = api.generate(names[1]).json()["studio_data"]
    first["root"]["props"]["title"] = "First business draft"
    second["root"]["props"]["title"] = "Second business draft"
    first_latest = api.client.get(f"{API}/websites/latest", params={"business_id": api.businesses[names[0]]}, headers=api.auth).json()
    second_latest = api.client.get(f"{API}/websites/latest", params={"business_id": api.businesses[names[1]]}, headers=api.auth).json()
    assert _save(api, api.businesses[names[0]], first, first_latest["revision"]).status_code == 200
    assert _save(api, api.businesses[names[1]], second, second_latest["revision"]).status_code == 200
    reloaded_first = api.client.get(f"{API}/websites/latest", params={"business_id": api.businesses[names[0]]}, headers=api.auth).json()
    reloaded_second = api.client.get(f"{API}/websites/latest", params={"business_id": api.businesses[names[1]]}, headers=api.auth).json()
    assert reloaded_first["studio_data"]["root"]["props"]["title"] == "First business draft"
    assert reloaded_second["studio_data"]["root"]["props"]["title"] == "Second business draft"


def test_rejects_unauthorized_and_malformed_and_stale_revision(api):
    generated = api.generate("artisan_bakery").json()
    business_id = api.businesses["artisan_bakery"]
    latest = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    foreign = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.other_auth)
    assert foreign.status_code == 404
    malformed = _save(api, business_id, {"root": {}, "content": [], "zones": {}}, latest["revision"])
    assert malformed.status_code == 422
    stale = _save(api, business_id, generated["studio_data"], latest["revision"] - 1 if latest["revision"] > 0 else 99)
    assert stale.status_code == 409
    unchanged = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    assert unchanged["revision"] == latest["revision"]
    unsupported = api.client.put(
        f"{API}/websites/latest",
        params={"business_id": business_id},
        json={"studio_data": generated["studio_data"], "expected_revision": latest["revision"], "schema_version": 99},
        headers=api.auth,
    )
    assert unsupported.status_code == 422


def test_draft_edits_do_not_change_published_snapshot(api):
    generated = api.generate("artisan_bakery").json()
    business_id = api.businesses["artisan_bakery"]
    latest = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    published = api.client.post(
        f"{API}/websites/publish",
        params={"business_id": business_id},
        json={"expected_revision": latest["revision"]},
        headers=api.auth,
    )
    assert published.status_code == 200, published.text
    snapshot_title = published.json()["studio_data"]["root"]["props"]["title"]
    edited = generated["studio_data"]
    edited["root"]["props"]["title"] = "Edited after publish"
    saved = _save(api, business_id, edited, latest["revision"])
    assert saved.status_code == 200
    snapshot = api.client.get(f"{API}/websites/published", params={"business_id": business_id}, headers=api.auth).json()
    draft = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    assert snapshot["studio_data"]["root"]["props"]["title"] == snapshot_title
    assert draft["studio_data"]["root"]["props"]["title"] == "Edited after publish"
    assert snapshot["revision"] == latest["revision"]
    with api.Session() as db:
        business = db.get(Business, business_id)
        document = db.query(StudioWebsiteDocument).filter_by(business_id=business_id).one()
        assert business.is_published is False
        assert document.published_studio_data["root"]["props"]["title"] == snapshot_title
    foreign = api.client.post(
        f"{API}/websites/publish",
        params={"business_id": business_id},
        json={"expected_revision": saved.json()["revision"]},
        headers=api.other_auth,
    )
    assert foreign.status_code == 404


def _alembic_runtime():
    """Import the installed Alembic package, not the local alembic/ migrations folder."""
    import sys

    backend = Path(__file__).resolve().parents[1]
    saved = sys.path[:]
    sys.path = [entry for entry in saved if Path(entry or ".").resolve() != backend]
    try:
        import alembic  # noqa: F401
        from alembic.operations import Operations
        from alembic.runtime.migration import MigrationContext
        return Operations, MigrationContext
    finally:
        sys.path = saved


def test_failed_publish_preserves_previous_snapshot(api, monkeypatch):
    api.generate("artisan_bakery")
    business_id = api.businesses["artisan_bakery"]
    latest = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    first = api.client.post(
        f"{API}/websites/publish",
        params={"business_id": business_id},
        json={"expected_revision": latest["revision"]},
        headers=api.auth,
    )
    assert first.status_code == 200
    original = first.json()["studio_data"]

    def boom(*_args, **_kwargs):
        raise RuntimeError("publish failed")

    monkeypatch.setattr("ai.design_engine.documents.validate_document", boom)
    failed = api.client.post(
        f"{API}/websites/publish",
        params={"business_id": business_id},
        json={"expected_revision": latest["revision"]},
        headers=api.auth,
    )
    assert failed.status_code == 500
    monkeypatch.undo()
    snapshot = api.client.get(f"{API}/websites/published", params={"business_id": business_id}, headers=api.auth).json()
    assert snapshot["studio_data"] == original


def test_migration_backfills_and_downgrades_on_temporary_database(tmp_path):
    db_path = tmp_path / "studio-migration.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE businesses (id INTEGER PRIMARY KEY, user_id INTEGER)"))
        connection.execute(text(
            "CREATE TABLE ai_website_sessions ("
            "id INTEGER PRIMARY KEY, user_id INTEGER, business_id INTEGER, status VARCHAR(30), "
            "website_json JSON, version INTEGER, updated_at DATETIME)"
        ))
        connection.execute(text("INSERT INTO users (id) VALUES (1)"))
        connection.execute(text("INSERT INTO businesses (id, user_id) VALUES (7, 1)"))
        connection.execute(
            text("INSERT INTO ai_website_sessions (id, user_id, business_id, status, website_json, version, updated_at) VALUES (3, 1, 7, 'studio_completed', :payload, 4, '2026-12-30T00:00:00')"),
            {"payload": json.dumps({"kind": "prooflynk-studio", "generation_id": "gen-1", "studio_data": {"root": {"props": {"title": "Migrated"}}, "content": [], "zones": {}}})},
        )

    Operations, MigrationContext = _alembic_runtime()
    revision_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "b7c4e2a91f03_add_studio_website_documents.py"
    spec = importlib.util.spec_from_file_location("studio_documents_migration", revision_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        row = connection.execute(text("SELECT draft_revision, generation_id, draft_studio_data, published_studio_data FROM studio_website_documents WHERE business_id = 7")).mappings().one()
        payload = row["draft_studio_data"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        assert row["draft_revision"] == 4
        assert row["generation_id"] == "gen-1"
        assert payload["root"]["props"]["title"] == "Migrated"
        assert row["published_studio_data"] is None
        sessions = connection.execute(text("SELECT COUNT(*) FROM ai_website_sessions")).scalar()
        assert sessions == 1

    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.downgrade()
        assert "studio_website_documents" not in inspect(connection).get_table_names()
        assert connection.execute(text("SELECT COUNT(*) FROM businesses")).scalar() == 1
    engine.dispose()
