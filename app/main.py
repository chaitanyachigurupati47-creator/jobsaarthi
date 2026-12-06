"""FastAPI application for JobSaarthi — AI-powered fresher job-search assistant."""

from __future__ import annotations

import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.ai_service import AiService
from app.config import BASE_DIR, Settings, get_settings
from app.database import DatabaseRepository, FirestoreRepository, SQLiteRepository
from app.resume_export import render_resume_docx, render_resume_pdf
from app.schemas import (
    ApplicationCreate,
    ApplicationStatusPatch,
    ApplicationUpdate,
    FeedbackCreate,
    FirebaseTokenRequest,
    HrMessageGenerateRequest,
    InterviewGenerateRequest,
    InterviewSessionSave,
    ResumeDraftSave,
    ResumeExportRequest,
    ResumeGenerateRequest,
    SendOtpRequest,
    UserProfileUpsert,
    VerifyOtpRequest,
)
from app.security import (
    SessionClaims,
    SlidingWindowRateLimiter,
    create_session_token,
    generate_otp,
    hash_otp,
    normalize_phone_number,
    verify_otp_hash,
    verify_session_token,
)

STATIC_DIR = BASE_DIR / "static"
SESSION_COOKIE_NAME = "jobsaarthi_session"


def _build_db(settings: Settings) -> DatabaseRepository:
    if settings.db_backend == "firestore":
        return FirestoreRepository(
            service_account_path=settings.firebase_service_account_path,
            project_id=settings.firebase_project_id,
            service_account_json=settings.firebase_service_account_json,
        )
    return SQLiteRepository(settings.sqlite_db_path)


def _compute_resume_completion(user: dict[str, Any], drafts: list[dict[str, Any]]) -> int:
    """Compute a transparent 0-100% readiness score from profile and resume drafts."""
    checks = [
        bool(user.get("fullName")),
        bool(user.get("degree")),
        bool(user.get("collegeName")),
        bool(user.get("city")),
        bool(user.get("preferredJobRoles")),
        bool(user.get("skills")),
        bool(user.get("projects")),
        bool(drafts),
    ]
    if drafts:
        latest = drafts[0]
        checks.append(bool(latest.get("professionalSummary")))
        checks.append(bool(latest.get("skills")))
    else:
        checks.extend([False, False])
    completed = sum(1 for c in checks if c)
    return round((completed / len(checks)) * 100)


def _compute_dashboard_summary(
    user: dict[str, Any],
    applications: list[dict[str, Any]],
    drafts: list[dict[str, Any]],
) -> dict[str, Any]:
    today = date.today()
    today_iso = today.isoformat()
    next_week_iso = (today + timedelta(days=7)).isoformat()

    upcoming_interviews = [a for a in applications if a.get("status") == "Interview"]
    follow_ups_due: list[dict[str, Any]] = []
    upcoming_follow_ups: list[dict[str, Any]] = []

    for app_item in applications:
        f_date = (app_item.get("followUpDate") or "").strip()
        if not f_date or app_item.get("status") in ("Offer", "Rejected"):
            continue
        if f_date <= today_iso:
            follow_ups_due.append(app_item)
        elif f_date <= next_week_iso:
            upcoming_follow_ups.append(app_item)

    follow_ups_due.sort(key=lambda x: x.get("followUpDate", ""))
    upcoming_follow_ups.sort(key=lambda x: x.get("followUpDate", ""))

    return {
        "firstName": (user.get("fullName") or "").strip().split(" ")[0] or "Friend",
        "resumeCompletion": _compute_resume_completion(user, drafts),
        "totalApplications": len(applications),
        "upcomingInterviewsCount": len(upcoming_interviews),
        "followUpsDueCount": len(follow_ups_due),
        "followUpsDue": follow_ups_due[:5],
        "upcomingFollowUps": upcoming_follow_ups[:5],
        "upcomingInterviews": upcoming_interviews[:5],
        "recentApplications": applications[:5],
    }


def _send_sms_fast2sms(api_key: str, phone_e164: str, otp: str) -> None:
    """Send OTP via Fast2SMS OTP route for Indian +91 numbers."""
    digits = phone_e164.lstrip("+")
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    resp = httpx.post(
        "https://www.fast2sms.com/dev/bulkV2",
        headers={"authorization": api_key, "Content-Type": "application/json"},
        json={"variables_values": otp, "route": "otp", "numbers": digits},
        timeout=10.0,
    )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not deliver OTP SMS right now. Please try again shortly.",
        )


def create_app(
    settings: Settings | None = None,
    db: DatabaseRepository | None = None,
    ai_service: AiService | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    repo = db or _build_db(cfg)
    ai = ai_service or AiService(cfg)
    otp_hourly_limiter = SlidingWindowRateLimiter()
    ai_rate_limiter = SlidingWindowRateLimiter()

    app = FastAPI(title="JobSaarthi API", version="1.0.0")

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    def get_current_claims(
        authorization: str | None = Header(default=None),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ) -> SessionClaims:
        token = ""
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        elif session_cookie:
            token = session_cookie.strip()

        if not token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

        claims = verify_session_token(token, cfg.app_secret_key)
        if not claims:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid.")

        if repo.is_token_revoked(claims.jti):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been logged out.")

        user = repo.get_user_by_id(claims.user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer exists.")

        return claims

    def _issue_session(response: Response, user: dict[str, Any]) -> dict[str, Any]:
        ttl = 60 * 60 * 24 * 14
        token = create_session_token(user["userId"], user["phoneNumber"], cfg.app_secret_key, ttl_seconds=ttl)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=cfg.is_production,
            max_age=ttl,
        )
        return {
            "token": token,
            "user": user,
            "isNewUser": not bool(user.get("profileCompleted")),
        }

    # --- Health & Config ---

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "JobSaarthi",
            "aiConfigured": ai.is_gemini_configured,
            "aiModel": cfg.gemini_model if ai.is_gemini_configured else "honest-fresher-template",
            "dbBackend": cfg.db_backend,
            "ephemeralStorage": cfg.is_vercel and cfg.db_backend == "sqlite",
            "otpDeliveryMode": cfg.otp_delivery_mode,
        }

    # --- Authentication (Screen 2) ---

    @app.post("/api/auth/send-otp")
    def send_otp(payload: SendOtpRequest, request: Request) -> dict[str, Any]:
        try:
            phone = normalize_phone_number(payload.countryCode, payload.phoneNumber)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        now = int(time.time())
        existing = repo.get_otp_challenge(phone)
        if existing:
            elapsed = now - int(existing["last_sent_at"])
            if elapsed < cfg.otp_resend_cooldown_seconds:
                wait = cfg.otp_resend_cooldown_seconds - elapsed
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Please wait {wait} seconds before requesting another OTP.",
                )

        client_ip = request.client.host if request.client else "unknown"
        allowed_phone, retry_phone = otp_hourly_limiter.check_and_record(f"otp:phone:{phone}", 5, 3600)
        if not allowed_phone:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many OTP requests for this number. Try again in {retry_phone}s.",
            )
        allowed_ip, retry_ip = otp_hourly_limiter.check_and_record(f"otp:ip:{client_ip}", 20, 3600)
        if not allowed_ip:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many OTP requests from this network. Try again in {retry_ip}s.",
            )

        otp_code = generate_otp(6)
        salt = secrets.token_hex(16)
        challenge = {
            "otp_hash": hash_otp(phone, otp_code, salt, cfg.app_secret_key),
            "salt": salt,
            "expires_at": now + cfg.otp_expiry_seconds,
            "attempts": 0,
            "last_sent_at": now,
        }
        repo.save_otp_challenge(phone, challenge)

        if cfg.otp_delivery_mode == "fast2sms":
            if not cfg.fast2sms_api_key:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="SMS gateway is not configured on the server.",
                )
            _send_sms_fast2sms(cfg.fast2sms_api_key, phone, otp_code)
            delivery_note = f"OTP sent via SMS to {phone}."
            dev_otp = None
        elif cfg.otp_delivery_mode == "dev" and not cfg.is_production:
            delivery_note = "Development OTP generated (configure FAST2SMS_API_KEY or Firebase Phone Auth for live SMS)."
            dev_otp = otp_code
        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="OTP SMS delivery is not configured for production.",
            )

        res: dict[str, Any] = {
            "phoneNumber": phone,
            "expiresInSeconds": cfg.otp_expiry_seconds,
            "resendCooldownSeconds": cfg.otp_resend_cooldown_seconds,
            "message": delivery_note,
        }
        if dev_otp is not None:
            res["devOtpNotice"] = dev_otp
        return res

    @app.post("/api/auth/verify-otp")
    def verify_otp(payload: VerifyOtpRequest, response: Response) -> dict[str, Any]:
        try:
            phone = normalize_phone_number(payload.countryCode, payload.phoneNumber)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        challenge = repo.get_otp_challenge(phone)
        if not challenge:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No active OTP found. Please request a new OTP.",
            )

        now = int(time.time())
        if now > int(challenge["expires_at"]):
            repo.delete_otp_challenge(phone)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OTP has expired. Please request a new OTP.",
            )

        attempts = int(challenge["attempts"])
        if attempts >= cfg.otp_max_attempts:
            repo.delete_otp_challenge(phone)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect attempts. Please request a new OTP.",
            )

        if not verify_otp_hash(
            phone,
            payload.otp,
            challenge["salt"],
            challenge["otp_hash"],
            cfg.app_secret_key,
        ):
            challenge["attempts"] = attempts + 1
            repo.save_otp_challenge(phone, challenge)
            remaining = max(0, cfg.otp_max_attempts - challenge["attempts"])
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Incorrect OTP. {remaining} attempt(s) remaining.",
            )

        repo.delete_otp_challenge(phone)

        user = repo.get_user_by_phone(phone)
        if not user:
            user = repo.create_minimal_user(phone)

        return _issue_session(response, user)

    @app.post("/api/auth/firebase-verify")
    def verify_firebase_token(payload: FirebaseTokenRequest, response: Response) -> dict[str, Any]:
        """Optional Firebase Phone Auth ID token verification endpoint."""
        try:
            import firebase_admin
            from firebase_admin import auth as fb_auth, credentials

            if not firebase_admin._apps:
                if cfg.firebase_service_account_path:
                    cred = credentials.Certificate(cfg.firebase_service_account_path)
                    firebase_admin.initialize_app(cred)
                else:
                    firebase_admin.initialize_app()
            decoded = fb_auth.verify_id_token(payload.idToken)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or unconfigured Firebase ID token.",
            ) from exc

        phone = decoded.get("phone_number")
        uid = decoded.get("uid")
        if not phone or not uid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Firebase token must include a verified phone number.",
            )

        user = repo.get_user_by_id(uid) or repo.get_user_by_phone(phone)
        if not user:
            user = repo.create_minimal_user(phone, user_id=uid)

        return _issue_session(response, user)

    @app.post("/api/auth/logout")
    def logout(
        response: Response,
        authorization: str | None = Header(default=None),
        session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ) -> dict[str, str]:
        token = ""
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        elif session_cookie:
            token = session_cookie.strip()

        if token:
            claims = verify_session_token(token, cfg.app_secret_key)
            if claims:
                repo.revoke_token(claims.jti, claims.expires_at)

        response.delete_cookie(SESSION_COOKIE_NAME)
        return {"status": "logged_out"}

    # --- Profile & Dashboard (Screen 3, Screen 4, Screen 9) ---

    @app.get("/api/me")
    def get_me(claims: SessionClaims = Depends(get_current_claims)) -> dict[str, Any]:
        user = repo.get_user_by_id(claims.user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        applications = repo.list_applications(claims.user_id)
        drafts = repo.list_resume_drafts(claims.user_id)
        return {
            "user": user,
            "dashboard": _compute_dashboard_summary(user, applications, drafts),
        }

    @app.put("/api/profile")
    def upsert_profile(
        payload: UserProfileUpsert,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        user = repo.upsert_user_profile(claims.user_id, payload.model_dump())
        applications = repo.list_applications(claims.user_id)
        drafts = repo.list_resume_drafts(claims.user_id)
        if not drafts:
            target_role = (user.get("preferredJobRoles") or ["Graduate Trainee"])[0]
            gen_req = ResumeGenerateRequest(
                targetRole=target_role,
                degree=user.get("degree", ""),
                specialisation=user.get("specialisation", ""),
                collegeName=user.get("collegeName", ""),
                graduationYear=user.get("graduationYear", ""),
                skills=", ".join(user.get("skills") or []),
                projects=user.get("projects", ""),
                internships=user.get("internships", ""),
            )
            basic = ai.generate_resume(gen_req) if ai.is_gemini_configured else ai._fallback_resume(gen_req)
            repo.save_resume_draft(
                claims.user_id,
                {
                    "targetRole": target_role,
                    "professionalSummary": basic["professionalSummary"],
                    "education": basic.get("educationSection", ""),
                    "skills": basic["skillsSection"],
                    "projects": basic["projectBullets"],
                    "experience": basic["experienceBullets"],
                    "certifications": basic.get("certificationsSection", ""),
                    "achievements": basic.get("achievementsSection", ""),
                    "extracurriculars": basic.get("extracurricularsSection", ""),
                },
            )
            drafts = repo.list_resume_drafts(claims.user_id)
        return {
            "user": user,
            "dashboard": _compute_dashboard_summary(user, applications, drafts),
        }

    @app.delete("/api/account")
    def delete_account(
        response: Response,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, str]:
        repo.delete_user_and_all_data(claims.user_id)
        repo.revoke_token(claims.jti, claims.expires_at)
        response.delete_cookie(SESSION_COOKIE_NAME)
        return {"status": "deleted"}

    # --- Job Application Tracker (Screen 6) ---

    @app.get("/api/applications")
    def list_applications(
        status_filter: str = Query(default="", alias="status"),
        q: str = Query(default=""),
        sort: str = Query(default="newest"),
        followUpOnly: bool = Query(default=False),
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        items = repo.list_applications(claims.user_id)
        if status_filter:
            items = [i for i in items if i["status"] == status_filter]
        if q.strip():
            term = q.strip().lower()
            items = [
                i
                for i in items
                if term in i["companyName"].lower() or term in i["jobTitle"].lower()
            ]
        if followUpOnly:
            items = [i for i in items if (i.get("followUpDate") or "").strip()]
            items.sort(key=lambda x: x.get("followUpDate", ""))
        elif sort == "oldest":
            items.sort(key=lambda x: (x.get("appliedDate", ""), x.get("createdAt", "")))
        else:
            items.sort(key=lambda x: (x.get("appliedDate", ""), x.get("createdAt", "")), reverse=True)
        return {"applications": items}

    @app.post("/api/applications", status_code=status.HTTP_201_CREATED)
    def create_application(
        payload: ApplicationCreate,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        item = repo.create_application(claims.user_id, payload.model_dump())
        return {"application": item}

    @app.put("/api/applications/{application_id}")
    def update_application(
        application_id: str,
        payload: ApplicationUpdate,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        updated = repo.update_application(claims.user_id, application_id, payload.model_dump())
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found.")
        return {"application": updated}

    @app.patch("/api/applications/{application_id}/status")
    def patch_application_status(
        application_id: str,
        payload: ApplicationStatusPatch,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        updated = repo.update_application_status(claims.user_id, application_id, payload.status)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found.")
        return {"application": updated}

    @app.delete("/api/applications/{application_id}")
    def delete_application(
        application_id: str,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, str]:
        ok = repo.delete_application(claims.user_id, application_id)
        if not ok:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found.")
        return {"status": "deleted"}

    # --- AI Resume Builder (Screen 5) ---

    def _enforce_ai_limit(user_id: str) -> None:
        allowed, retry = ai_rate_limiter.check_and_record(
            f"ai:{user_id}", cfg.ai_rate_limit_per_minute, 60
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"You are generating very quickly. Please wait {retry} seconds.",
            )

    @app.post("/api/resume/generate")
    def generate_resume(
        payload: ResumeGenerateRequest,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        _enforce_ai_limit(claims.user_id)
        return ai.generate_resume(payload)

    @app.get("/api/resume/drafts")
    def list_resume_drafts(claims: SessionClaims = Depends(get_current_claims)) -> dict[str, Any]:
        return {"drafts": repo.list_resume_drafts(claims.user_id)}

    @app.post("/api/resume/drafts")
    def save_resume_draft(
        payload: ResumeDraftSave,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        try:
            draft = repo.save_resume_draft(claims.user_id, payload.model_dump())
        except PermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
        return {"draft": draft}

    @app.delete("/api/resume/drafts/{resume_id}")
    def delete_resume_draft(
        resume_id: str,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, str]:
        ok = repo.delete_resume_draft(claims.user_id, resume_id)
        if not ok:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume draft not found.")
        return {"status": "deleted"}

    @app.post("/api/resume/export/pdf")
    def export_resume_pdf(
        payload: ResumeExportRequest,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> Response:
        pdf_bytes = render_resume_pdf(payload)
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", (payload.fullName or "JobSaarthi").strip()).strip("_") or "JobSaarthi"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_Resume.pdf"'},
        )

    @app.post("/api/resume/export/docx")
    def export_resume_docx(
        payload: ResumeExportRequest,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> Response:
        docx_bytes = render_resume_docx(payload)
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", (payload.fullName or "JobSaarthi").strip()).strip("_") or "JobSaarthi"
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_Resume.docx"'},
        )

    # --- AI Interview Preparation (Screen 7) ---

    @app.post("/api/interview/generate")
    def generate_interview(
        payload: InterviewGenerateRequest,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        _enforce_ai_limit(claims.user_id)
        return ai.generate_interview_questions(payload)

    @app.get("/api/interview/sessions")
    def list_interview_sessions(claims: SessionClaims = Depends(get_current_claims)) -> dict[str, Any]:
        return {"sessions": repo.list_interview_sessions(claims.user_id)}

    @app.post("/api/interview/sessions", status_code=status.HTTP_201_CREATED)
    def save_interview_session(
        payload: InterviewSessionSave,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        session = repo.save_interview_session(claims.user_id, payload.model_dump())
        return {"session": session}

    @app.delete("/api/interview/sessions/{session_id}")
    def delete_interview_session(
        session_id: str,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, str]:
        ok = repo.delete_interview_session(claims.user_id, session_id)
        if not ok:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
        return {"status": "deleted"}

    # --- HR Message Generator (Screen 8) ---

    @app.post("/api/hr-messages/generate")
    def generate_hr_message(
        payload: HrMessageGenerateRequest,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        _enforce_ai_limit(claims.user_id)
        user = repo.get_user_by_id(claims.user_id)
        candidate_name = (user or {}).get("fullName", "")
        return ai.generate_hr_message(payload, candidate_name=candidate_name)

    # --- Feedback (Screen 9) ---

    @app.post("/api/feedback", status_code=status.HTTP_201_CREATED)
    def create_feedback(
        payload: FeedbackCreate,
        claims: SessionClaims = Depends(get_current_claims),
    ) -> dict[str, Any]:
        fb = repo.create_feedback(claims.user_id, payload.rating, payload.message)
        return {"feedback": fb}

    @app.get("/api/feedback")
    def list_feedback(claims: SessionClaims = Depends(get_current_claims)) -> dict[str, Any]:
        return {"feedback": repo.list_feedback(claims.user_id)}

    # --- Static PWA Routes ---

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/manifest.json")
    def manifest() -> FileResponse:
        return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")

    @app.get("/sw.js")
    def service_worker() -> FileResponse:
        return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    uvicorn.run("app.main:app", host=cfg.host, port=cfg.port, reload=not cfg.is_production)
