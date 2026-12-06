"""Unit tests for AiService honesty rules and Gemini structured integration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.ai_service import AiService
from app.config import Settings
from app.schemas import HrMessageGenerateRequest, InterviewGenerateRequest, ResumeGenerateRequest


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="development",
        app_secret_key="ai-test-secret-key-32-characters-long!!",
        host="127.0.0.1",
        port=8000,
        otp_delivery_mode="dev",
        otp_expiry_seconds=300,
        otp_resend_cooldown_seconds=60,
        otp_max_attempts=5,
        fast2sms_api_key="",
        gemini_api_key="",
        gemini_model="gemini-3.7-flash",
        ai_rate_limit_per_minute=15,
        db_backend="sqlite",
        sqlite_db_path=tmp_path / "ai.db",
        firebase_service_account_path="",
        firebase_project_id="",
    )


def test_resume_honesty_guard_strips_experience_if_none_supplied(tmp_path: Path) -> None:
    svc = AiService(_settings(tmp_path))

    # Simulate a Gemini response that mistakenly tried to add experience text
    svc._client = object()  # type: ignore[assignment]
    svc._generate_structured = lambda prompt, schema: {  # type: ignore[method-assign]
        "professionalSummary": "B.Tech fresher interested in Junior Developer.",
        "skillsSection": "Python, SQL",
        "projectBullets": "• Built a student attendance tracker in Python.",
        "experienceBullets": "• Invented 1 year internship at XYZ",
        "atsTips": ["Keep it concise"],
    }

    res = svc.generate_resume(
        ResumeGenerateRequest(
            targetRole="Junior Developer",
            degree="B.Tech",
            skills="Python, SQL",
            projects="Student attendance tracker",
            internships="",
        )
    )
    assert res["aiMode"] == "gemini"
    assert res["experienceBullets"] == ""


def test_fallback_interview_avoids_excluded_questions(tmp_path: Path) -> None:
    svc = AiService(_settings(tmp_path))
    first = svc.generate_interview_questions(
        InterviewGenerateRequest(
            targetRole="Data Analyst",
            degree="B.Sc",
            difficulty="Beginner",
            questionCategory="HR interview",
        )
    )
    assert len(first["questions"]) == 5

    second = svc.generate_interview_questions(
        InterviewGenerateRequest(
            targetRole="Data Analyst",
            degree="B.Sc",
            difficulty="Beginner",
            questionCategory="HR interview",
            excludeQuestions=[q["question"] for q in first["questions"]],
        )
    )
    assert len(second["questions"]) == 5
    first_qs = {q["question"] for q in first["questions"]}
    second_qs = {q["question"] for q in second["questions"]}
    assert first_qs != second_qs


def test_hr_whatsapp_format_omits_email_subject(tmp_path: Path) -> None:
    svc = AiService(_settings(tmp_path))
    res = svc.generate_hr_message(
        HrMessageGenerateRequest(
            purpose="Confirming an interview",
            companyName="TechCorp",
            jobTitle="Graduate Trainee",
            messageFormat="WhatsApp / Short Message",
        ),
        candidate_name="Ravi Kumar",
    )
    assert not res["message"].startswith("Subject:")
    assert "TechCorp" in res["message"]


def test_other_degree_uses_specialisation_naturally(tmp_path: Path) -> None:
    svc = AiService(_settings(tmp_path))
    res = svc.generate_resume(
        ResumeGenerateRequest(
            targetRole="Data Analyst",
            degree="Other",
            specialisation="Mathematics",
            collegeName="PB Siddhartha College",
            graduationYear="2022",
            skills="excel, word, communication",
            certifications="excel fundamentals, AI workshop",
            achievements="1st price in college quiz",
        )
    )
    assert "Other (" not in res["professionalSummary"]
    assert "Other" not in res["educationSection"]
    assert "Mathematics graduate" in res["professionalSummary"]
    assert "Microsoft Excel" in res["skillsSection"]
    assert "Excel fundamentals" in res["certificationsSection"] or "excel fundamentals" in res["certificationsSection"].lower()
    assert "1st price in college quiz" in res["achievementsSection"]
