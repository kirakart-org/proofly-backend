"""Public published Studio snapshot API tests."""

import uuid
import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_groq")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai.design_engine import ai_client
from ai.design_engine.public_routes import router as public_studio_router
from ai.design_engine.routes import router as studio_router
from ai.website_builder import config
from database import Base, get_db
from models import Business, Enquiry, PageView, StudioWebsiteDocument, Subscription
from schemas import EnquiryCreate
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

        @app.post("/api/v1/enquiries")
        def create_enquiry(data: EnquiryCreate, db=None):
            session = self.Session()
            try:
                business = session.query(Business).filter(
                    Business.id == data.business_id,
                    Business.is_published == True,
                ).first()
                if not business:
                    raise HTTPException(status_code=404, detail="Business not found")
                enquiry = Enquiry(**data.model_dump())
                session.add(enquiry)
                session.commit()
                session.refresh(enquiry)
                return {
                    "id": enquiry.id,
                    "business_id": enquiry.business_id,
                    "name": enquiry.name,
                    "email": enquiry.email,
                    "phone": enquiry.phone,
                    "message": enquiry.message,
                    "status": enquiry.status,
                }
            finally:
                session.close()

        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)
        with self.Session() as db:
            user, self.auth = create_user(db, "owner@example.com", 200)
            other, self.other_auth = create_user(db, "other@example.com", 200)
            self.user_id = user.id
            self.other_id = other.id
            self.businesses = {}
            for name, make in list(SCENARIOS.items())[:2]:
                business = create_business(db, user.id, make()["business_context"])
                self.businesses[name] = {"id": business.id, "username": business.username}
            db.add(Subscription(user_id=user.id, plan_code="pro", status="active", current_end=None))
            db.add(Subscription(user_id=other.id, plan_code="pro", status="active", current_end=None))
            db.commit()

    def generate(self, name):
        business_id = self.businesses[name]["id"]
        prompt = "A warm, handmade bakery website with a cosy neighbourhood feel." if name == "artisan_bakery" else "An elegant portfolio website."
        return self.client.post(
            f"{STUDIO}/generate",
            json={"business_id": business_id, "prompt": prompt},
            headers={**self.auth, "Idempotency-Key": str(uuid.uuid4())},
        )

    def publish_snapshot(self, name):
        business_id = self.businesses[name]["id"]
        latest = self.client.get(f"{STUDIO}/websites/latest", params={"business_id": business_id}, headers=self.auth).json()
        published = self.client.post(
            f"{STUDIO}/websites/publish",
            params={"business_id": business_id},
            json={"expected_revision": latest["revision"]},
            headers=self.auth,
        )
        assert published.status_code == 200, published.text
        return published.json()

    def set_published(self, name, value: bool):
        with self.Session() as db:
            business = db.get(Business, self.businesses[name]["id"])
            business.is_published = value
            db.commit()

    def public(self, username: str):
        return self.client.get(f"/api/v1/pages/{username}/studio")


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


def test_published_snapshot_is_public(api):
    generated = api.generate("artisan_bakery").json()
    snapshot = api.publish_snapshot("artisan_bakery")
    api.set_published("artisan_bakery", True)
    username = api.businesses["artisan_bakery"]["username"]
    response = api.public(username)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exists"] is True
    assert body["username"] == username
    assert body["business_id"] == api.businesses["artisan_bakery"]["id"]
    assert body["schema_version"] == 1
    assert body["revision"] == snapshot["revision"]
    assert body["studio_data"]["root"]["props"]["title"] == generated["studio_data"]["root"]["props"]["title"]
    assert "draft_studio_data" not in body
    assert "published_by_user_id" not in body
    assert "user_id" not in body
    with api.Session() as db:
        assert db.query(PageView).filter_by(business_id=body["business_id"]).count() == 1


def test_draft_only_and_unpublished_business_are_not_public(api):
    api.generate("artisan_bakery")
    username = api.businesses["artisan_bakery"]["username"]
    unpublished = api.public(username)
    assert unpublished.status_code == 404
    assert unpublished.json()["detail"] == "Page not found"
    api.set_published("artisan_bakery", True)
    draft_only = api.public(username)
    assert draft_only.status_code == 200
    body = draft_only.json()
    assert body["exists"] is False
    assert "studio_data" not in body
    api.publish_snapshot("artisan_bakery")
    api.set_published("artisan_bakery", False)
    hidden = api.public(username)
    assert hidden.status_code == 404
    assert "studio_data" not in hidden.json()


def test_draft_edits_do_not_change_public_snapshot_until_republish(api):
    generated = api.generate("artisan_bakery").json()
    first = api.publish_snapshot("artisan_bakery")
    api.set_published("artisan_bakery", True)
    username = api.businesses["artisan_bakery"]["username"]
    original_title = first["studio_data"]["root"]["props"]["title"]
    edited = generated["studio_data"]
    edited["root"]["props"]["title"] = "Draft title after publish"
    latest = api.client.get(
        f"{STUDIO}/websites/latest",
        params={"business_id": api.businesses["artisan_bakery"]["id"]},
        headers=api.auth,
    ).json()
    saved = api.client.put(
        f"{STUDIO}/websites/latest",
        params={"business_id": api.businesses["artisan_bakery"]["id"]},
        json={"studio_data": edited, "expected_revision": latest["revision"], "schema_version": 1},
        headers=api.auth,
    )
    assert saved.status_code == 200, saved.text
    public = api.public(username).json()
    assert public["studio_data"]["root"]["props"]["title"] == original_title
    republished = api.publish_snapshot("artisan_bakery")
    updated = api.public(username).json()
    assert updated["studio_data"]["root"]["props"]["title"] == "Draft title after publish"
    assert updated["revision"] == republished["revision"]


def test_invalid_snapshot_is_rejected_safely(api):
    api.generate("artisan_bakery")
    api.publish_snapshot("artisan_bakery")
    api.set_published("artisan_bakery", True)
    username = api.businesses["artisan_bakery"]["username"]
    with api.Session() as db:
        document = db.query(StudioWebsiteDocument).filter_by(business_id=api.businesses["artisan_bakery"]["id"]).one()
        document.published_studio_data = {"root": {}, "content": [], "zones": {}}
        document.published_schema_version = 1
        db.commit()
    invalid = api.public(username)
    assert invalid.status_code == 200
    body = invalid.json()
    assert body["exists"] is False
    assert body["invalid"] is True
    assert "studio_data" not in body
    with api.Session() as db:
        document = db.query(StudioWebsiteDocument).filter_by(business_id=api.businesses["artisan_bakery"]["id"]).one()
        document.published_schema_version = 99
        db.commit()
    unsupported = api.public(username).json()
    assert unsupported["exists"] is False
    assert unsupported["invalid"] is True


def test_public_snapshot_does_not_leak_another_business(api):
    names = list(api.businesses)
    api.generate(names[0])
    api.generate(names[1])
    api.publish_snapshot(names[0])
    api.publish_snapshot(names[1])
    api.set_published(names[0], True)
    api.set_published(names[1], True)
    first = api.public(api.businesses[names[0]]["username"]).json()
    second = api.public(api.businesses[names[1]]["username"]).json()
    assert first["business_id"] == api.businesses[names[0]]["id"]
    assert second["business_id"] == api.businesses[names[1]]["id"]
    assert first["username"] != second["username"]
    missing = api.public("no-such-business")
    assert missing.status_code == 404


def test_subscription_and_auth_checks_remain_intact(api):
    api.generate("artisan_bakery")
    api.publish_snapshot("artisan_bakery")
    api.set_published("artisan_bakery", True)
    username = api.businesses["artisan_bakery"]["username"]
    latest = api.client.get(f"{STUDIO}/websites/latest", params={"business_id": api.businesses["artisan_bakery"]["id"]})
    assert latest.status_code == 401
    foreign = api.client.get(
        f"{STUDIO}/websites/published",
        params={"business_id": api.businesses["artisan_bakery"]["id"]},
        headers=api.other_auth,
    )
    assert foreign.status_code == 404
    with api.Session() as db:
        db.query(Subscription).filter_by(user_id=api.user_id).delete()
        db.commit()
    blocked = api.public(username)
    assert blocked.status_code == 402
    assert blocked.json()["detail"]["code"] == "SUBSCRIPTION_REQUIRED"


def test_enquiry_requires_published_business(api):
    api.set_published("artisan_bakery", False)
    unpublished = api.client.post("/api/v1/enquiries", json={
        "business_id": api.businesses["artisan_bakery"]["id"],
        "name": "Visitor",
        "email": "visitor@example.com",
        "message": "Hello from the public site",
    })
    assert unpublished.status_code == 404
    api.set_published("artisan_bakery", True)
    sent = api.client.post("/api/v1/enquiries", json={
        "business_id": api.businesses["artisan_bakery"]["id"],
        "name": "Visitor",
        "email": "visitor@example.com",
        "message": "Hello from the public site",
    })
    assert sent.status_code == 200, sent.text
    assert sent.json()["business_id"] == api.businesses["artisan_bakery"]["id"]
    invalid = api.client.post("/api/v1/enquiries", json={
        "business_id": api.businesses["artisan_bakery"]["id"],
        "name": "Visitor",
        "email": "not-an-email",
        "message": "Hello",
    })
    assert invalid.status_code == 422
