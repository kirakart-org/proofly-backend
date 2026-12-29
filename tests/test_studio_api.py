"""Studio generation API tests against an isolated SQLite database."""

import importlib
import json
import uuid

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_groq")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from ai.design_engine import ai_client, service  # noqa: E402
from ai.design_engine.routes import router as studio_router  # noqa: E402
from ai.design_engine.validator import validate_studio_data  # noqa: E402
from ai.website_builder import config  # noqa: E402
from ai.website_builder.routes import router as builder_router  # noqa: E402
from ai.website_builder.services.context_service import build_business_context  # noqa: E402
from database import Base, get_db  # noqa: E402
from models import AICreditTransaction, AICreditWallet, AIWebsiteSession, Business  # noqa: E402
from tests.studio_api_fixtures import create_business, create_user  # noqa: E402
from tests.studio_design_fixtures import SCENARIOS  # noqa: E402
from tests.test_design_engine import _run_frontend  # noqa: E402

API = "/api/v1/ai/studio"
BUILDER = "/api/v1/ai/website-builder"

PROMPTS = {
    "artisan_bakery": ("A warm, handmade bakery website with a cosy neighbourhood feel.", "artisan_warm"),
    "luxury_photographer": ("An elegant, cinematic portfolio for a luxury wedding photographer.", "cinematic_luxury"),
    "digital_agency": ("A bold, energetic website for a modern digital agency.", "bold_studio"),
    "restaurant": ("A classic restaurant website that shows our menu.", "culinary_classic"),
    "freelancer": ("A minimal, approachable personal website for my freelance work.", "independent_craft"),
}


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
        app.include_router(builder_router)
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app)

        with self.Session() as db:
            user, self.auth = create_user(db, "owner@example.com", 200)
            other, self.other_auth = create_user(db, "other@example.com", 200)
            self.user_id, self.other_id = user.id, other.id
            self.businesses = {name: create_business(db, user.id, make()["business_context"]).id for name, make in SCENARIOS.items()}

    def generate(self, name="artisan_bakery", key=None, auth=None, **body):
        payload = {"business_id": self.businesses[name], "prompt": PROMPTS[name][0], **body}
        headers = {**(self.auth if auth is None else auth), "Idempotency-Key": key or str(uuid.uuid4())}
        return self.client.post(f"{API}/generate", json=payload, headers=headers)

    def credits(self, user_id=None):
        with self.Session() as db:
            wallet = db.query(AICreditWallet).filter_by(user_id=user_id or self.user_id).one()
            return wallet.monthly_credits_balance + wallet.purchased_credits_balance

    def set_credits(self, amount):
        with self.Session() as db:
            db.query(AICreditWallet).filter_by(user_id=self.user_id).one().monthly_credits_balance = amount
            db.commit()

    def sessions(self):
        with self.Session() as db:
            return db.query(AIWebsiteSession).all()

    def context(self, business_id):
        with self.Session() as db:
            return build_business_context(db, self.user_id, business_id)["business_context"]


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(config, "AI_MOCK_MODE", True)
    monkeypatch.setattr(ai_client, "request_json", _no_llm)
    for name in ("business_analysis", "website_planner", "website_content_generator"):
        module = importlib.import_module(f"ai.website_builder.graph.nodes.{name}")
        monkeypatch.setattr(module, "AI_MOCK_MODE", True)
        monkeypatch.setattr(module, "get_groq_model", _no_llm)
    harness = Harness()
    yield harness
    harness.engine.dispose()


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_generates_a_complete_website(api, name):
    response = api.generate(name)
    assert response.status_code == 200, response.text
    body = response.json()
    business_id = api.businesses[name]
    context = api.context(business_id)

    assert body["success"] and body["status"] == "completed" and body["business_id"] == business_id
    assert body["ai_mode"] == "mock" and body["replayed"] is False
    assert body["credits_deducted"] == 10
    assert body["wallet"]["total_available_credits"] == 190 and api.credits() == 190

    data = body["studio_data"]
    assert validate_studio_data(data, context).is_valid
    spec = body["design_specification"]
    assert spec["direction"]["archetype"] == PROMPTS[name][1]
    kinds = [s["kind"] for s in spec["layout"]["sections"]]
    assert kinds[:2] == ["navbar", "hero"] and kinds[-2:] == ["contact", "footer"]
    assert {"about", "testimonials", "portfolio"} <= set(kinds)
    assert ("products" if context["products"] else "services") in kinds
    assert data["content"][0]["props"]["brand"] == context["business_name"]

    with api.Session() as db:
        assert db.get(Business, business_id).is_published is False


def test_generated_documents_load_unchanged_in_the_frontend(api, tmp_path):
    files = []
    for name in SCENARIOS:
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(api.generate(name).json()["studio_data"]), encoding="utf-8")
        files.append(str(path))
    result = _run_frontend("--verify", *files)
    assert result.returncode == 0, result.stderr + result.stdout


def test_preferences_are_applied(api):
    response = api.generate(preferences={
        "archetype": "refined_professional",
        "style": "calm and professional",
        "theme": {"palette": "coastal", "typography": "modern", "accent": "#123ABC", "corners": "sharp"},
        "variants": {"Hero": "centered"},
        "section_order": ["about", "products"],
    })
    assert response.status_code == 200, response.text
    spec = response.json()["design_specification"]
    direction = spec["direction"]
    assert direction["archetype"] == "refined_professional"
    assert (direction["palette"], direction["typography"], direction["accent"], direction["corners"]) == ("coastal", "modern", "#123abc", "sharp")
    layout = spec["layout"]["sections"]
    assert layout[1]["variant"] == "centered"
    assert [s["kind"] for s in layout[2:4]] == ["about", "products"]


def test_prompt_reaches_the_design_engine(api, monkeypatch):
    seen = {}
    original = service.run_studio_generation

    def spy(state, on_step=None):
        seen.update(state)
        return original(state, on_step=on_step)

    monkeypatch.setattr(service, "run_studio_generation", spy)
    assert api.generate(prompt="  A   dark moody   site ").status_code == 200
    assert seen["design_preferences"]["notes"] == "A dark moody site"
    assert seen["user_id"] == api.user_id


def test_prompt_reaches_the_planning_model(api, monkeypatch):
    from ai.design_engine import graph

    seen = {}

    def planner(state):
        seen.update(state["business_analysis"])
        return {"website_plan": {}}

    monkeypatch.setattr(graph, "website_planner_node", planner)
    analysis = {"business_type": "Bakery"}
    graph.planning_node({"business_analysis": analysis, "design_preferences": {"notes": "A cosy site", "style": "warm"}})
    assert seen["user_design_brief"] == {"request": "A cosy site", "style": "warm"}
    assert "user_design_brief" not in analysis


def test_progress_events(api):
    key = "progress-key-1"
    body = api.generate(key=key).json()
    progress = api.client.get(f"{API}/generations/{key}", headers=api.auth).json()
    assert progress["status"] == "completed" and progress["session_id"] == body["session_id"]
    types = [e["event_type"] for e in progress["events"]]
    assert types[0] == "generation_started" and types[-1] == "generation_completed"
    steps = [e["payload"]["step"] for e in progress["events"] if e["event_type"] == "step_completed"]
    assert steps == list(service.STEP_MESSAGES)

    last = progress["events"][-2]["id"]
    tail = api.client.get(f"{API}/generations/{key}?after_event_id={last}", headers=api.auth).json()
    assert [e["event_type"] for e in tail["events"]] == ["generation_completed"]
    assert api.client.get(f"{API}/generations/{key}", headers=api.other_auth).status_code == 404


def test_options(api):
    body = api.client.get(f"{API}/options", headers=api.auth).json()
    assert body["credit_cost"] == 10
    assert "artisan_warm" in {d["id"] for d in body["directions"]}
    assert "hearth" in body["theme"]["palette"]


def test_requires_authentication(api):
    assert api.client.get(f"{API}/options").status_code == 401
    assert api.generate(auth={}).status_code == 401
    assert api.generate(auth={"Authorization": "Bearer nope"}).status_code == 401
    assert api.client.get(f"{API}/generations/some-key-123").status_code == 401
    assert api.credits() == 200


def test_cannot_generate_for_another_users_business(api):
    response = api.generate(auth=api.other_auth)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "BUSINESS_NOT_FOUND"
    assert api.generate(business_id=9999).status_code == 404
    assert api.credits(api.other_id) == 200 and api.sessions() == []


@pytest.mark.parametrize("prompt", ["", "   ", "a", "12345", "x" * 601, "<script>alert(1)</script>", "const x = 1", "```js```"])
def test_invalid_prompts_are_rejected_before_charging(api, prompt):
    assert api.generate(prompt=prompt).status_code == 422
    assert api.credits() == 200 and api.sessions() == []


@pytest.mark.parametrize("preferences", [
    {"archetype": "unknown"},
    {"theme": {"palette": "neon"}},
    {"theme": {"accent": "red"}},
    {"theme": {"shadow": "big"}},
    {"variants": {"Hero": "carousel"}},
    {"variants": {"Pricing": "cards"}},
    {"section_order": ["pricing"]},
    {"style": "<div>bold</div>"},
    {"html": "<p>hi</p>"},
])
def test_invalid_preferences_are_rejected_before_charging(api, preferences):
    assert api.generate(preferences=preferences).status_code == 422
    assert api.credits() == 200


def test_idempotency_key_is_required(api):
    payload = {"business_id": api.businesses["restaurant"], "prompt": "A classic site"}
    for headers in (api.auth, {**api.auth, "Idempotency-Key": "short"}, {**api.auth, "Idempotency-Key": "x" * 65}):
        response = api.client.post(f"{API}/generate", json=payload, headers=headers)
        assert response.status_code == 400
    assert api.credits() == 200


def test_insufficient_credits(api):
    api.set_credits(5)
    response = api.generate()
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "INSUFFICIENT_CREDITS" and detail["available_credits"] == 5
    assert api.credits() == 5 and api.sessions() == []

    with api.Session() as db:
        user, auth = create_user(db, "nowallet@example.com", None)
        business = Business(user_id=user.id, name="No Wallet", username="nowallet")
        db.add(business)
        db.commit()
        business_id = business.id
    response = api.generate(auth=auth, business_id=business_id)
    assert response.status_code == 400 and response.json()["detail"]["code"] == "INSUFFICIENT_CREDITS"


def test_retrying_the_same_request_charges_once(api):
    first = api.generate(key="retry-key-1").json()
    second = api.generate(key="retry-key-1").json()
    assert second["replayed"] is True
    assert second["studio_data"] == first["studio_data"]
    assert second["design_specification"] == first["design_specification"]
    assert api.credits() == 190 and len(api.sessions()) == 1

    conflict = api.generate(key="retry-key-1", prompt="Something completely different")
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert api.credits() == 190


def test_concurrent_duplicate_is_not_charged_twice(api, monkeypatch):
    monkeypatch.setattr(service, "find_generation", lambda *_: None)
    api.generate(key="race-key-01")
    response = api.generate(key="race-key-01")
    assert response.status_code == 409 and response.json()["detail"]["code"] == "GENERATION_IN_PROGRESS"
    assert api.credits() == 190


@pytest.mark.parametrize("failure, status", [(RuntimeError("model down"), 502), (ValueError("bad output"), 422)])
def test_failures_refund_credits(api, monkeypatch, failure, status):
    def broken(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(service, "run_studio_generation", broken)
    response = api.generate(key="fail-key-01")
    assert response.status_code == status
    detail = response.json()["detail"]
    assert detail["credits_refunded"] is True and detail["wallet"]["total_available_credits"] == 200
    assert str(failure) not in detail["message"]
    assert api.credits() == 200

    progress = api.client.get(f"{API}/generations/fail-key-01", headers=api.auth).json()
    assert progress["status"] == "failed" and progress["events"][-1]["event_type"] == "generation_failed"

    again = api.generate(key="fail-key-01")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "GENERATION_FAILED"
    assert api.credits() == 200


def test_invalid_documents_are_never_returned(api, monkeypatch):
    original = service.run_studio_generation

    def tampered(state, on_step=None):
        result = original(state, on_step=on_step)
        result["studio_data"]["content"][1]["type"] = "RawHtml"
        return result

    monkeypatch.setattr(service, "run_studio_generation", tampered)
    response = api.generate()
    assert response.status_code == 422 and "studio_data" not in response.json()
    assert api.credits() == 200


def test_latest_studio_website_returns_owned_generation(api):
    business_id = api.businesses["artisan_bakery"]
    empty = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth)
    assert empty.status_code == 200 and empty.json() == {"exists": False, "business_id": business_id}

    generated = api.generate().json()
    latest = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth)
    assert latest.status_code == 200
    body = latest.json()
    assert body["exists"] is True
    assert body["generation_id"] == generated["generation_id"]
    assert body["studio_data"] == generated["studio_data"]
    assert api.credits() == 190

    foreign = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.other_auth)
    assert foreign.status_code == 404


def test_saved_studio_website_reopens_without_charging_credits(api):
    business_id = api.businesses["artisan_bakery"]
    generated = api.generate().json()
    edited = generated["studio_data"]
    edited["root"]["props"]["title"] = "Saved Studio Bakery"
    current = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    saved = api.client.put(
        f"{API}/websites/latest",
        params={"business_id": business_id},
        json={"studio_data": edited, "expected_revision": current["revision"], "schema_version": 1},
        headers=api.auth,
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["exists"] is True and body["editor"] == "studio"
    assert body["studio_data"]["root"]["props"]["title"] == "Saved Studio Bakery"
    latest = api.client.get(f"{API}/websites/latest", params={"business_id": business_id}, headers=api.auth).json()
    assert latest["studio_data"]["root"]["props"]["title"] == "Saved Studio Bakery"
    assert api.credits() == 190
    foreign = api.client.put(
        f"{API}/websites/latest",
        params={"business_id": business_id},
        json={"studio_data": edited, "expected_revision": saved.json()["revision"], "schema_version": 1},
        headers=api.other_auth,
    )
    assert foreign.status_code == 404


def test_production_builder_is_unaffected(api):
    business_id = api.businesses["artisan_bakery"]
    studio = api.generate().json()

    created = api.client.post(f"{BUILDER}/sessions", json={"business_id": business_id}, headers=api.auth)
    assert created.status_code == 201
    session_id = created.json()["id"]
    listed = api.client.get(f"{BUILDER}/businesses/{business_id}/sessions", headers=api.auth).json()
    assert [s["id"] for s in listed] == [session_id]
    assert api.client.get(f"{BUILDER}/sessions/{studio['session_id']}", headers=api.auth).status_code == 404
    assert api.client.post(f"{BUILDER}/sessions/{studio['session_id']}/generate", headers=api.auth).status_code == 404

    generated = api.client.post(f"{BUILDER}/sessions/{session_id}/generate", headers={**api.auth, "Idempotency-Key": "prod-key-1"})
    assert generated.status_code == 200, generated.text
    body = generated.json()
    assert set(body) == {"success", "session_id", "business_id", "generation_status", "business_analysis", "website_plan",
                         "generated_content", "validation_errors", "credits_deducted", "wallet"}
    assert [s["type"] for s in body["generated_content"]["sections"]] == ["hero", "featured_products"]
    assert body["business_analysis"]["business_type"] == "Online Grocery Store"

    events = api.client.get(f"{BUILDER}/sessions/{session_id}/events", headers=api.auth).json()
    assert events[-1]["event_type"] == "generation_completed"
    assert api.credits() == 180
    with api.Session() as db:
        assert db.query(AICreditTransaction).filter_by(user_id=api.user_id, transaction_type="deduction").count() == 2
