"""Security and authentication tests for JobSaarthi."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.ai_service import AiService
from app.config import Settings
from app.database import SQLiteRepository
from app.main import create_app


def _make_settings(tmp_path: Path, app_env: str = "development", cooldown: int = 60) -> Settings:
    return Settings(
        app_env=app_env,
        app_secret_key="test-secret-key-at-least-32-chars-long-1234",
        host="127.0.0.1",
        port=8000,
        otp_delivery_mode="dev",
        otp_expiry_seconds=300,
        otp_resend_cooldown_seconds=cooldown,
        otp_max_attempts=3,
        fast2sms_api_key="",
        gemini_api_key="",
        gemini_model="gemini-3.7-flash",
        ai_rate_limit_per_minute=15,
        db_backend="sqlite",
        sqlite_db_path=tmp_path / "test.db",
        firebase_service_account_path="",
        firebase_project_id="",
    )


def _auth_user(client: TestClient, phone: str) -> str:
    send_res = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": phone})
    assert send_res.status_code == 200, send_res.text
    otp = send_res.json()["devOtpNotice"]
    verify_res = client.post(
        "/api/auth/verify-otp",
        json={"countryCode": "+91", "phoneNumber": phone, "otp": otp},
    )
    assert verify_res.status_code == 200, verify_res.text
    return verify_res.json()["token"]


def test_invalid_indian_phone_rejected(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg, SQLiteRepository(cfg.sqlite_db_path), AiService(cfg))
    client = TestClient(app)

    short_res = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "12345"})
    assert short_res.status_code in (400, 422)

    bad_prefix_res = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "1234567890"})
    assert bad_prefix_res.status_code == 400


def test_otp_wrong_attempts_and_lockout(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg, SQLiteRepository(cfg.sqlite_db_path), AiService(cfg))
    client = TestClient(app)

    send_res = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "9876543210"})
    assert send_res.status_code == 200
    real_otp = send_res.json()["devOtpNotice"]
    wrong_otp = "000000" if real_otp != "000000" else "111111"

    for _ in range(3):
        bad = client.post(
            "/api/auth/verify-otp",
            json={"countryCode": "+91", "phoneNumber": "9876543210", "otp": wrong_otp},
        )
        assert bad.status_code == 400

    # 4th attempt should trigger lockout even with real OTP because challenge was deleted
    locked = client.post(
        "/api/auth/verify-otp",
        json={"countryCode": "+91", "phoneNumber": "9876543210", "otp": real_otp},
    )
    assert locked.status_code in (400, 429)


def test_otp_resend_cooldown_enforced(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, cooldown=60)
    app = create_app(cfg, SQLiteRepository(cfg.sqlite_db_path), AiService(cfg))
    client = TestClient(app)

    first = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "9876543211"})
    assert first.status_code == 200

    second = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "9876543211"})
    assert second.status_code == 429


def test_production_refuses_dev_otp_delivery(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, app_env="production")
    app = create_app(cfg, SQLiteRepository(cfg.sqlite_db_path), AiService(cfg))
    client = TestClient(app)

    res = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "9876543212"})
    assert res.status_code == 503


def test_user_data_isolation_and_account_deletion(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    app = create_app(cfg, SQLiteRepository(cfg.sqlite_db_path), AiService(cfg))
    client_a = TestClient(app)
    client_b = TestClient(app)

    token_a = _auth_user(client_a, "9876500001")
    token_b = _auth_user(client_b, "9876500002")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates an application and a resume draft
    created_app = client_a.post(
        "/api/applications",
        headers=headers_a,
        json={
            "companyName": "Private Corp",
            "jobTitle": "Junior Analyst",
            "appliedDate": "2026-12-06",
            "status": "Applied",
        },
    )
    assert created_app.status_code == 201
    app_id = created_app.json()["application"]["applicationId"]

    created_draft = client_a.post(
        "/api/resume/drafts",
        headers=headers_a,
        json={"targetRole": "Data Analyst", "professionalSummary": "My private summary"},
    )
    assert created_draft.status_code == 200
    draft_id = created_draft.json()["draft"]["resumeId"]

    # User B cannot see, edit, or delete User A's records
    list_b = client_b.get("/api/applications", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json()["applications"] == []

    patch_b = client_b.patch(
        f"/api/applications/{app_id}/status",
        headers=headers_b,
        json={"status": "Offer"},
    )
    assert patch_b.status_code == 404

    del_b = client_b.delete(f"/api/applications/{app_id}", headers=headers_b)
    assert del_b.status_code == 404

    overwrite_draft_b = client_b.post(
        "/api/resume/drafts",
        headers=headers_b,
        json={"resumeId": draft_id, "targetRole": "Hacker", "professionalSummary": "Tampered"},
    )
    assert overwrite_draft_b.status_code == 403

    # Logout revokes token_b
    logout_b = client_b.post("/api/auth/logout", headers=headers_b)
    assert logout_b.status_code == 200
    me_after_logout = client_b.get("/api/me", headers=headers_b)
    assert me_after_logout.status_code == 401

    # Delete Account removes User A and invalidates token_a
    del_a = client_a.delete("/api/account", headers=headers_a)
    assert del_a.status_code == 200
    me_after_delete = client_a.get("/api/me", headers=headers_a)
    assert me_after_delete.status_code == 401
