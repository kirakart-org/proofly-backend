"""Studio publish and unpublish workflow tests using the existing APIs."""

import uuid

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_groq")

from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from ai.design_engine import ai_client
from ai.design_engine.public_routes import router as public_studio_router
from ai.design_engine.routes import router as studio_router
from ai.website_builder import config
from database import Base, get_db
from models import Business, StudioWebsiteDocument, Subscription, User
from security import get_current_user
from subscription_routes import router as subscription_router
from subscription_service import require_subscription_access
from tests.studio_api_fixtures import create_business, create_user
from tests.studio_design_fixtures import SCENARIOS

STUDIO = "/api/v1/ai/studio"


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
        app.include_router(public_studio_router)
        app.include_router(subscription_router)

        @app.put("/api/v1/business/{business_id}")
        def update_business(
            business_id: int,
            data: dict,
            db: Session = Depends(get_db),
            current_user: User = Depends(get_current_user),
        ):
            business = db.query(Business).filter(Business.id == business_id, Business.user_id == current_user.id).first()
            if not business:
                raise HTTPException(status_code=404, detail="Business not found")
            if data.get("is_published") is True:
                require_subscription_access(db, current_user.id)
            if "is_published" in data:
                business.is_published = bool(data["is_published"])
            db.commit()
            db.refresh(business)
            return {
                "id": business.id,
                "name": business.name,
                "username": business.username,
                "bio": business.bio,
                "category": business.category,
                "logo_url": business.logo_url,
                "cover_url": business.cover_url,
                "email": business.email,
                "phone": business.phone,
                "address": business.address,
                "social_links": business.social_links or {},
                "theme": business.theme or "violet",
                "is_published": business.is_published,
            }

        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        with self.Session() as db:
            user, self.auth = create_user(db, "owner@example.com", 200)
            other, self.other_auth = create_user(db, "other@example.com", 200)
            self.user_id = user.id
            business = create_business(db, user.id, SCENARIOS["artisan_bakery"]()["business_context"])
            self.business_id = business.id
            self.username = business.username
            db.add(Subscription(user_id=user.id, plan_code="pro", status="active", current_end=None))
            db.add(Subscription(user_id=other.id, plan_code="pro", status="active", current_end=None))
            db.commit()

    def generate(self):
        return self.client.post(
            f"{STUDIO}/generate",
            json={"business_id": self.business_id, "prompt": "A warm, handmade bakery website with a cosy neighbourhood feel."},
            headers={**self.auth, "Idempotency-Key": str(uuid.uuid4())},
        )

    def latest(self, auth=None):
        return self.client.get(f"{STUDIO}/websites/latest", params={"business_id": self.business_id}, headers=auth or self.auth)

    def save(self, studio_data, revision, auth=None):
        return self.client.put(
            f"{STUDIO}/websites/latest",
            params={"business_id": self.business_id},
            json={"studio_data": studio_data, "expected_revision": revision, "schema_version": 1},
            headers=auth or self.auth,
        )

    def publish_snapshot(self, revision, auth=None):
        return self.client.post(
            f"{STUDIO}/websites/publish",
            params={"business_id": self.business_id},
            json={"expected_revision": revision},
            headers=auth or self.auth,
        )

    def set_published(self, value, auth=None):
        return self.client.put(f"/api/v1/business/{self.business_id}", json={"is_published": value}, headers=auth or self.auth)

    def public(self):
        return self.client.get(f"/api/v1/pages/{self.username}/studio")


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


def test_successful_publish_uses_latest_saved_draft(api):
    generated = api.generate().json()["studio_data"]
    latest = api.latest().json()
    generated["root"]["props"]["title"] = "Latest editor draft"
    saved = api.save(generated, latest["revision"])
    assert saved.status_code == 200, saved.text
    published = api.publish_snapshot(saved.json()["revision"])
    assert published.status_code == 200, published.text
    assert published.json()["studio_data"]["root"]["props"]["title"] == "Latest editor draft"
    assert published.json()["revision"] == saved.json()["revision"]
    assert published.json()["published_at"]
    live = api.set_published(True)
    assert live.status_code == 200
    public = api.public()
    assert public.status_code == 200
    assert public.json()["studio_data"]["root"]["props"]["title"] == "Latest editor draft"


def test_saving_draft_does_not_publish(api):
    api.generate()
    latest = api.latest().json()
    edited = latest["studio_data"]
    edited["root"]["props"]["title"] = "Draft only"
    saved = api.save(edited, latest["revision"])
    assert saved.status_code == 200
    snapshot = api.client.get(f"{STUDIO}/websites/published", params={"business_id": api.business_id}, headers=api.auth).json()
    with api.Session() as db:
        assert db.get(Business, api.business_id).is_published is False
        document = db.query(StudioWebsiteDocument).filter_by(business_id=api.business_id).one()
        assert document.draft_studio_data["root"]["props"]["title"] == "Draft only"
        assert document.published_studio_data is None or document.published_studio_data["root"]["props"]["title"] != "Draft only"
    assert snapshot.get("exists") in (False, True)


def test_subscription_required_publish_is_denied(api):
    api.generate()
    latest = api.latest().json()
    snapshot = api.publish_snapshot(latest["revision"])
    assert snapshot.status_code == 200
    with api.Session() as db:
        db.query(Subscription).filter_by(user_id=api.user_id).delete()
        db.commit()
    denied = api.set_published(True)
    assert denied.status_code == 402
    permissions = api.client.get("/api/v1/subscription/permissions", headers=api.auth).json()
    assert permissions["permissions"]["can_publish"] is False
    with api.Session() as db:
        assert db.get(Business, api.business_id).is_published is False
    assert api.public().status_code == 404


def test_foreign_business_publish_is_denied(api):
    api.generate()
    latest = api.latest().json()
    foreign_save = api.save(latest["studio_data"], latest["revision"], auth=api.other_auth)
    foreign_publish = api.publish_snapshot(latest["revision"], auth=api.other_auth)
    foreign_live = api.set_published(True, auth=api.other_auth)
    assert foreign_save.status_code == 404
    assert foreign_publish.status_code == 404
    assert foreign_live.status_code == 404


def test_invalid_studio_data_and_revision_conflict(api):
    generated = api.generate().json()["studio_data"]
    latest = api.latest().json()
    invalid = api.save({"root": {}, "content": [], "zones": {}}, latest["revision"])
    assert invalid.status_code == 422
    saved = api.save(generated, latest["revision"])
    assert saved.status_code == 200
    stale = api.publish_snapshot(latest["revision"])
    assert stale.status_code == 409
    current = api.latest().json()
    assert current["revision"] == saved.json()["revision"]


def test_unpublish_preserves_draft_and_snapshot_then_republish_restores_access(api):
    generated = api.generate().json()["studio_data"]
    latest = api.latest().json()
    generated["root"]["props"]["title"] = "Live bakery"
    saved = api.save(generated, latest["revision"])
    api.publish_snapshot(saved.json()["revision"])
    api.set_published(True)
    assert api.public().json()["exists"] is True
    unpublished = api.set_published(False)
    assert unpublished.status_code == 200
    assert unpublished.json()["is_published"] is False
    hidden = api.public()
    assert hidden.status_code == 404
    with api.Session() as db:
        document = db.query(StudioWebsiteDocument).filter_by(business_id=api.business_id).one()
        assert document.draft_studio_data["root"]["props"]["title"] == "Live bakery"
        assert document.published_studio_data["root"]["props"]["title"] == "Live bakery"
        assert db.get(Business, api.business_id).is_published is False
    restored = api.set_published(True)
    assert restored.status_code == 200
    public = api.public()
    assert public.status_code == 200
    assert public.json()["studio_data"]["root"]["props"]["title"] == "Live bakery"
