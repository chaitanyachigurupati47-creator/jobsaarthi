"""End-to-end API workflow tests matching Concept Section 14 test plan."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.ai_service import AiService
from app.config import Settings
from app.database import SQLiteRepository
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        app_env="development",
        app_secret_key="workflow-test-secret-key-32-chars-minimum",
        host="127.0.0.1",
        port=8000,
        otp_delivery_mode="dev",
        otp_expiry_seconds=300,
        otp_resend_cooldown_seconds=15,
        otp_max_attempts=5,
        fast2sms_api_key="",
        gemini_api_key="",
        gemini_model="gemini-3.7-flash",
        ai_rate_limit_per_minute=20,
        db_backend="sqlite",
        sqlite_db_path=tmp_path / "workflows.db",
        firebase_service_account_path="",
        firebase_project_id="",
    )
    return TestClient(create_app(cfg, SQLiteRepository(cfg.sqlite_db_path), AiService(cfg)))


def test_complete_fresher_mvp_workflows(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # 1. Serve PWA shell and health endpoint
    assert client.get("/").status_code == 200
    assert client.get("/manifest.json").status_code == 200
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["app"] == "JobSaarthi"

    # 2. Register with mobile number and verify OTP
    send_res = client.post("/api/auth/send-otp", json={"countryCode": "+91", "phoneNumber": "9848012345"})
    assert send_res.status_code == 200
    otp = send_res.json()["devOtpNotice"]

    verify_res = client.post(
        "/api/auth/verify-otp",
        json={"countryCode": "+91", "phoneNumber": "9848012345", "otp": otp},
    )
    assert verify_res.status_code == 200
    body = verify_res.json()
    assert body["isNewUser"] is True
    headers = {"Authorization": f"Bearer {body['token']}"}

    # 3. Create student profile (B.Com graduate in Vijayawada with custom role)
    prof_res = client.put(
        "/api/profile",
        headers=headers,
        json={
            "fullName": "Lakshmi Narayana",
            "email": "lakshmi@example.com",
            "degree": "B.Com",
            "specialisation": "Accounting and Finance",
            "collegeName": "Andhra Loyola College",
            "graduationYear": "2026",
            "city": "Vijayawada",
            "preferredJobRoles": ["Junior Accountant", "Tally Executive"],
            "skills": ["TallyPrime", "MS Excel", "GST Basics"],
            "projects": "Prepared sample GST filing workbook for local retail store",
            "internships": "",
            "preferredLanguage": "English",
        },
    )
    assert prof_res.status_code == 200
    assert prof_res.json()["user"]["profileCompleted"] is True

    # 4. Profile save auto-creates a basic starter resume draft, and AI refine + PDF/DOCX export work
    initial_drafts = client.get("/api/resume/drafts", headers=headers).json()["drafts"]
    assert len(initial_drafts) == 1

    gen_res = client.post(
        "/api/resume/generate",
        headers=headers,
        json={
            "targetRole": "Junior Accountant",
            "degree": "B.Com",
            "specialisation": "Accounting and Finance",
            "skills": "TallyPrime, MS Excel, GST Basics",
            "projects": "GST workbook project",
            "internships": "",
            "customRequirements": "Highlight Excel and GST skills clearly",
        },
    )
    assert gen_res.status_code == 200
    resume_data = gen_res.json()
    assert "Junior Accountant" in resume_data["professionalSummary"]
    assert resume_data["experienceBullets"] == ""

    draft_res = client.post(
        "/api/resume/drafts",
        headers=headers,
        json={
            "resumeId": initial_drafts[0]["resumeId"],
            "targetRole": "Junior Accountant",
            "professionalSummary": resume_data["professionalSummary"],
            "education": "B.Com | Accounting and Finance | Andhra Loyola College | Graduating 2026",
            "skills": resume_data["skillsSection"],
            "projects": resume_data["projectBullets"],
            "experience": "",
        },
    )
    assert draft_res.status_code == 200
    assert len(client.get("/api/resume/drafts", headers=headers).json()["drafts"]) == 1

    pdf_res = client.post(
        "/api/resume/export/pdf",
        headers=headers,
        json={
            "fullName": "Lakshmi Narayana",
            "phoneNumber": "+919848012345",
            "email": "lakshmi@example.com",
            "city": "Vijayawada",
            "targetRole": "Junior Accountant",
            "professionalSummary": resume_data["professionalSummary"],
            "education": "B.Com | Accounting and Finance | Andhra Loyola College",
            "skills": resume_data["skillsSection"],
            "projects": resume_data["projectBullets"],
        },
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")

    docx_res = client.post(
        "/api/resume/export/docx",
        headers=headers,
        json={
            "fullName": "Lakshmi Narayana",
            "phoneNumber": "+919848012345",
            "email": "lakshmi@example.com",
            "city": "Vijayawada",
            "targetRole": "Junior Accountant",
            "professionalSummary": resume_data["professionalSummary"],
            "education": "B.Com | Accounting and Finance | Andhra Loyola College",
            "skills": resume_data["skillsSection"],
            "projects": resume_data["projectBullets"],
        },
    )
    assert docx_res.status_code == 200
    assert "wordprocessingml.document" in docx_res.headers["content-type"]
    assert docx_res.content.startswith(b"PK")

    # 5. Add 3 job applications, update status, filter & check follow-up reminder
    today_iso = date.today().isoformat()
    apps_payloads = [
        {
            "companyName": "Alpha FinServ",
            "jobTitle": "Junior Accountant",
            "location": "Hyderabad",
            "appliedDate": today_iso,
            "status": "Applied",
            "followUpDate": today_iso,
            "recruiterName": "Kavya",
        },
        {
            "companyName": "Beta Analytics",
            "jobTitle": "MIS Executive",
            "location": "Vijayawada",
            "appliedDate": today_iso,
            "status": "Interview",
        },
        {
            "companyName": "Gamma Retail",
            "jobTitle": "Finance Associate",
            "location": "Guntur",
            "appliedDate": today_iso,
            "status": "Interested",
        },
    ]
    created_ids = []
    for p in apps_payloads:
        r = client.post("/api/applications", headers=headers, json=p)
        assert r.status_code == 201
        created_ids.append(r.json()["application"]["applicationId"])

    patch_res = client.patch(
        f"/api/applications/{created_ids[2]}/status",
        headers=headers,
        json={"status": "Assessment"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["application"]["status"] == "Assessment"

    filtered = client.get("/api/applications?q=Alpha", headers=headers)
    assert len(filtered.json()["applications"]) == 1

    # Dashboard summary reflects all 3 apps, 1 interview, 1 follow-up due today
    me_res = client.get("/api/me", headers=headers)
    dash = me_res.json()["dashboard"]
    assert dash["firstName"] == "Lakshmi"
    assert dash["totalApplications"] == 3
    assert dash["upcomingInterviewsCount"] == 1
    assert dash["followUpsDueCount"] == 1
    assert dash["resumeCompletion"] == 100

    # 6. Generate 5 interview questions & save session
    int_res = client.post(
        "/api/interview/generate",
        headers=headers,
        json={
            "targetRole": "Junior Accountant",
            "degree": "B.Com",
            "difficulty": "Beginner",
            "questionCategory": "HR interview",
        },
    )
    assert int_res.status_code == 200
    questions = int_res.json()["questions"]
    assert len(questions) == 5

    save_int = client.post(
        "/api/interview/sessions",
        headers=headers,
        json={
            "targetRole": "Junior Accountant",
            "degree": "B.Com",
            "difficulty": "Beginner",
            "questionCategory": "HR interview",
            "questions": questions,
        },
    )
    assert save_int.status_code == 201
    assert len(client.get("/api/interview/sessions", headers=headers).json()["sessions"]) == 1

    # 7. Generate HR follow-up message
    hr_res = client.post(
        "/api/hr-messages/generate",
        headers=headers,
        json={
            "purpose": "Asking for an application update",
            "companyName": "Alpha FinServ",
            "jobTitle": "Junior Accountant",
            "recruiterName": "Kavya",
            "messageFormat": "Email",
        },
    )
    assert hr_res.status_code == 200
    assert "Alpha FinServ" in hr_res.json()["message"]
    assert "Lakshmi Narayana" in hr_res.json()["message"]

    # 8. Submit feedback
    fb_res = client.post(
        "/api/feedback",
        headers=headers,
        json={"rating": 5, "message": "Very helpful for tracking my campus & off-campus apps!"},
    )
    assert fb_res.status_code == 201
