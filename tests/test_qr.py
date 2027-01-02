"""Business QR destination, redirect, plan, and image tests."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from models import Business, Subscription
from qr_routes import router as qr_router
from qr_service import is_safe_redirect_url, public_website_url, render_qr_png, render_qr_svg
from tests.studio_api_fixtures import create_user


class Harness:
    def __init__(self, plan_code: str = "pro", status: str = "active"):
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
        app.include_router(qr_router)
        app.dependency_overrides[get_db] = override
        self.client = TestClient(app, follow_redirects=False)

        with self.Session() as db:
            user, self.auth = create_user(db, "owner@example.com")
            other, self.other_auth = create_user(db, "other@example.com")
            self.user_id = user.id
            self.other_id = other.id
            business = Business(
                user_id=user.id,
                name="Flour and Fern",
                username="flourandfern",
                is_published=False,
            )
            other_business = Business(
                user_id=other.id,
                name="Other Studio",
                username="otherstudio",
                is_published=True,
            )
            db.add_all([business, other_business])
            db.flush()
            self.business_id = business.id
            self.other_business_id = other_business.id
            db.add(
                Subscription(
                    user_id=user.id,
                    plan_code=plan_code,
                    status=status,
                    current_end=None,
                )
            )
            db.add(Subscription(user_id=other.id, plan_code="pro", status="active", current_end=None))
            db.commit()

    def publish(self, published: bool = True):
        with self.Session() as db:
            business = db.get(Business, self.business_id)
            business.is_published = published
            db.commit()

    def rename_username(self, username: str):
        with self.Session() as db:
            business = db.get(Business, self.business_id)
            business.username = username
            db.commit()


@pytest.fixture
def api():
    harness = Harness()
    yield harness
    harness.engine.dispose()


@pytest.fixture
def trial_api():
    harness = Harness(plan_code="free_trial", status="active")
    yield harness
    harness.engine.dispose()


@pytest.fixture
def pro_api():
    harness = Harness(plan_code="pro", status="active")
    yield harness
    harness.engine.dispose()


def test_authenticated_qr_retrieval_creates_stable_destination(api):
    first = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth)
    second = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    body = first.json()
    assert body["business_name"] == "Flour and Fern"
    assert body["website_url"] == "https://flourandfern.prooflynk.app"
    assert body["is_published"] is False
    assert body["qr_url"] == f"https://prooflynk.app/qr/{body['qr_identifier']}"
    assert body["qr_identifier"] == second.json()["qr_identifier"]
    assert body["capabilities"]["png"] is True
    assert "user_id" not in body


def test_qr_destination_stays_stable_when_username_changes(api):
    created = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth).json()
    api.rename_username("fernandflour")
    updated = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth).json()
    assert updated["qr_identifier"] == created["qr_identifier"]
    assert updated["qr_url"] == created["qr_url"]
    assert updated["website_url"] == "https://fernandflour.prooflynk.app"


def test_qr_retrieval_requires_authentication(api):
    response = api.client.get(f"/api/v1/business/{api.business_id}/qr")
    assert response.status_code == 401


def test_qr_retrieval_rejects_other_owners(api):
    response = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.other_auth)
    assert response.status_code == 404
    download = api.client.get(f"/api/v1/business/{api.business_id}/qr/png", headers=api.other_auth)
    assert download.status_code == 404


def test_published_qr_redirects_to_canonical_website(api):
    identifier = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth).json()["qr_identifier"]
    api.publish(True)
    response = api.client.get(f"/api/v1/qr/{identifier}")
    assert response.status_code == 302
    assert response.headers["location"] == "https://flourandfern.prooflynk.app"
    destination = api.client.get(f"/api/v1/qr/{identifier}/destination")
    assert destination.status_code == 200
    assert destination.json() == {"redirect_url": "https://flourandfern.prooflynk.app"}


def test_unpublished_qr_is_unavailable(api):
    identifier = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth).json()["qr_identifier"]
    response = api.client.get(f"/api/v1/qr/{identifier}")
    assert response.status_code == 404
    assert response.json()["detail"] == "This website is not available"


def test_invalid_qr_identifier_is_rejected(api):
    assert api.client.get("/api/v1/qr/not-a-real-code").status_code == 404
    assert api.client.get("/api/v1/qr/aaaaaaaaaaaaaaaa").status_code == 404
    assert api.client.get("/api/v1/qr/https://evil.example").status_code == 404


def test_safe_redirect_rejects_open_redirects():
    assert is_safe_redirect_url("https://flourandfern.prooflynk.app")
    assert not is_safe_redirect_url("https://evil.example")
    assert not is_safe_redirect_url("https://flourandfern.prooflynk.app.evil.example")
    assert not is_safe_redirect_url("http://flourandfern.prooflynk.app")
    assert not is_safe_redirect_url("https://prooflynk.app")
    assert not is_safe_redirect_url("https://flourandfern.prooflynk.app/../admin")
    with pytest.raises(Exception):
        public_website_url("flourandfern.evil")


def test_unsafe_username_does_not_redirect(api):
    identifier = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth).json()["qr_identifier"]
    api.publish(True)
    api.rename_username("evil.example")
    response = api.client.get(f"/api/v1/qr/{identifier}")
    assert response.status_code == 404
    assert "location" not in response.headers


def test_expired_subscription_blocks_qr_redirect(api):
    identifier = api.client.get(f"/api/v1/business/{api.business_id}/qr", headers=api.auth).json()["qr_identifier"]
    api.publish(True)
    with api.Session() as db:
        subscription = db.query(Subscription).filter(Subscription.user_id == api.user_id).first()
        subscription.status = "expired"
        db.commit()
    response = api.client.get(f"/api/v1/qr/{identifier}")
    assert response.status_code == 402
    assert response.json()["detail"]["code"] == "SUBSCRIPTION_REQUIRED"


def test_trial_can_download_png_but_not_svg_or_branded(trial_api):
    payload = trial_api.client.get(f"/api/v1/business/{trial_api.business_id}/qr", headers=trial_api.auth).json()
    assert payload["capabilities"]["svg"] is False
    png = trial_api.client.get(f"/api/v1/business/{trial_api.business_id}/qr/png", headers=trial_api.auth)
    svg = trial_api.client.get(f"/api/v1/business/{trial_api.business_id}/qr/svg", headers=trial_api.auth)
    branded = trial_api.client.get(f"/api/v1/business/{trial_api.business_id}/qr/png?style=branded", headers=trial_api.auth)
    assert png.status_code == 200
    assert png.headers["content-type"] == "image/png"
    assert png.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert svg.status_code == 403
    assert branded.status_code == 403


def test_pro_can_download_svg_and_branded_qr(pro_api):
    payload = pro_api.client.get(f"/api/v1/business/{pro_api.business_id}/qr", headers=pro_api.auth).json()
    assert payload["capabilities"]["svg"] is True
    assert payload["capabilities"]["branded"] is True
    svg = pro_api.client.get(f"/api/v1/business/{pro_api.business_id}/qr/svg", headers=pro_api.auth)
    branded = pro_api.client.get(f"/api/v1/business/{pro_api.business_id}/qr/png?style=branded", headers=pro_api.auth)
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in svg.content
    assert payload["qr_url"].encode() not in svg.content
    assert branded.status_code == 200
    assert branded.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_qr_images_encode_the_redirect_url_and_print_resolution():
    url = "https://prooflynk.app/qr/0123456789abcdef"
    png = render_qr_png(url)
    svg = render_qr_svg(url)
    branded_svg = render_qr_svg(url, branded=True)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    width = int.from_bytes(png[16:20], "big")
    height = int.from_bytes(png[20:24], "big")
    assert width == height
    assert width >= 1024
    assert "<svg" in svg
    assert 'fill="#000000"' in svg
    assert ">P</text>" in branded_svg
