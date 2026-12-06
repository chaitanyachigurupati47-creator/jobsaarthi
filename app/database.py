"""Database repository supporting local SQLite (default) and Firebase Firestore."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Protocol


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class DatabaseRepository(Protocol):
    # Auth / OTP / Tokens
    def get_otp_challenge(self, phone_number: str) -> dict[str, Any] | None: ...
    def save_otp_challenge(self, phone_number: str, challenge: dict[str, Any]) -> None: ...
    def delete_otp_challenge(self, phone_number: str) -> None: ...
    def revoke_token(self, jti: str, expires_at: int) -> None: ...
    def is_token_revoked(self, jti: str) -> bool: ...

    # Users (users collection)
    def get_user_by_phone(self, phone_number: str) -> dict[str, Any] | None: ...
    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None: ...
    def create_minimal_user(self, phone_number: str, user_id: str | None = None) -> dict[str, Any]: ...
    def upsert_user_profile(self, user_id: str, profile_data: dict[str, Any]) -> dict[str, Any]: ...

    # Applications (applications collection)
    def list_applications(self, user_id: str) -> list[dict[str, Any]]: ...
    def get_application(self, user_id: str, application_id: str) -> dict[str, Any] | None: ...
    def create_application(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]: ...
    def update_application(self, user_id: str, application_id: str, data: dict[str, Any]) -> dict[str, Any] | None: ...
    def update_application_status(self, user_id: str, application_id: str, status: str) -> dict[str, Any] | None: ...
    def delete_application(self, user_id: str, application_id: str) -> bool: ...

    # Resume Drafts (resumeDrafts collection)
    def list_resume_drafts(self, user_id: str) -> list[dict[str, Any]]: ...
    def save_resume_draft(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]: ...
    def delete_resume_draft(self, user_id: str, resume_id: str) -> bool: ...

    # Interview Sessions (interviewSessions collection)
    def list_interview_sessions(self, user_id: str) -> list[dict[str, Any]]: ...
    def save_interview_session(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]: ...
    def delete_interview_session(self, user_id: str, session_id: str) -> bool: ...

    # Feedback (feedback collection)
    def create_feedback(self, user_id: str, rating: int, message: str) -> dict[str, Any]: ...
    def list_feedback(self, user_id: str) -> list[dict[str, Any]]: ...

    # Account Deletion
    def delete_user_and_all_data(self, user_id: str) -> None: ...


class SQLiteRepository:
    """Thread-safe local SQLite repository mirroring the 5 Firestore collections."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    phone_number TEXT UNIQUE NOT NULL,
                    full_name TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    degree TEXT NOT NULL DEFAULT '',
                    specialisation TEXT NOT NULL DEFAULT '',
                    college_name TEXT NOT NULL DEFAULT '',
                    graduation_year TEXT NOT NULL DEFAULT '',
                    city TEXT NOT NULL DEFAULT '',
                    preferred_job_roles TEXT NOT NULL DEFAULT '[]',
                    skills TEXT NOT NULL DEFAULT '[]',
                    projects TEXT NOT NULL DEFAULT '',
                    internships TEXT NOT NULL DEFAULT '',
                    preferred_language TEXT NOT NULL DEFAULT 'English',
                    profile_completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS applications (
                    application_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    company_name TEXT NOT NULL,
                    job_title TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '',
                    applied_date TEXT NOT NULL,
                    job_link TEXT NOT NULL DEFAULT '',
                    recruiter_name TEXT NOT NULL DEFAULT '',
                    recruiter_contact TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    follow_up_date TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_applications_user ON applications(user_id, applied_date DESC);

                CREATE TABLE IF NOT EXISTS resume_drafts (
                    resume_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    target_role TEXT NOT NULL,
                    professional_summary TEXT NOT NULL DEFAULT '',
                    education TEXT NOT NULL DEFAULT '',
                    skills TEXT NOT NULL DEFAULT '',
                    projects TEXT NOT NULL DEFAULT '',
                    experience TEXT NOT NULL DEFAULT '',
                    certifications TEXT NOT NULL DEFAULT '',
                    achievements TEXT NOT NULL DEFAULT '',
                    extracurriculars TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_resume_user ON resume_drafts(user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS interview_sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    target_role TEXT NOT NULL,
                    degree TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    question_category TEXT NOT NULL,
                    generated_questions TEXT NOT NULL,
                    sample_answers TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_interview_user ON interview_sessions(user_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    rating INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS otp_challenges (
                    phone_number TEXT PRIMARY KEY,
                    otp_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_sent_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    jti TEXT PRIMARY KEY,
                    expires_at INTEGER NOT NULL
                );
                """
            )

    @staticmethod
    def _row_to_user(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "userId": row["user_id"],
            "phoneNumber": row["phone_number"],
            "fullName": row["full_name"],
            "email": row["email"],
            "degree": row["degree"],
            "specialisation": row["specialisation"],
            "collegeName": row["college_name"],
            "graduationYear": row["graduation_year"],
            "city": row["city"],
            "preferredJobRoles": json.loads(row["preferred_job_roles"]),
            "skills": json.loads(row["skills"]),
            "projects": row["projects"],
            "internships": row["internships"],
            "preferredLanguage": row["preferred_language"],
            "profileCompleted": bool(row["profile_completed"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_application(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "applicationId": row["application_id"],
            "userId": row["user_id"],
            "companyName": row["company_name"],
            "jobTitle": row["job_title"],
            "location": row["location"],
            "appliedDate": row["applied_date"],
            "jobLink": row["job_link"],
            "recruiterName": row["recruiter_name"],
            "recruiterContact": row["recruiter_contact"],
            "status": row["status"],
            "followUpDate": row["follow_up_date"],
            "notes": row["notes"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_resume(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "resumeId": row["resume_id"],
            "userId": row["user_id"],
            "targetRole": row["target_role"],
            "professionalSummary": row["professional_summary"],
            "education": row["education"],
            "skills": row["skills"],
            "projects": row["projects"],
            "experience": row["experience"],
            "certifications": row["certifications"],
            "achievements": row["achievements"],
            "extracurriculars": row["extracurriculars"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_interview(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "sessionId": row["session_id"],
            "userId": row["user_id"],
            "targetRole": row["target_role"],
            "degree": row["degree"],
            "difficulty": row["difficulty"],
            "questionCategory": row["question_category"],
            "generatedQuestions": json.loads(row["generated_questions"]),
            "sampleAnswers": json.loads(row["sample_answers"]),
            "createdAt": row["created_at"],
        }

    # --- Auth / OTP / Tokens ---

    def get_otp_challenge(self, phone_number: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM otp_challenges WHERE phone_number = ?", (phone_number,)
            ).fetchone()
            return dict(row) if row else None

    def save_otp_challenge(self, phone_number: str, challenge: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO otp_challenges (phone_number, otp_hash, salt, expires_at, attempts, last_sent_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(phone_number) DO UPDATE SET
                    otp_hash = excluded.otp_hash,
                    salt = excluded.salt,
                    expires_at = excluded.expires_at,
                    attempts = excluded.attempts,
                    last_sent_at = excluded.last_sent_at
                """,
                (
                    phone_number,
                    challenge["otp_hash"],
                    challenge["salt"],
                    challenge["expires_at"],
                    challenge["attempts"],
                    challenge["last_sent_at"],
                ),
            )

    def delete_otp_challenge(self, phone_number: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM otp_challenges WHERE phone_number = ?", (phone_number,))

    def revoke_token(self, jti: str, expires_at: int) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now,))
            conn.execute(
                "INSERT OR IGNORE INTO revoked_tokens (jti, expires_at) VALUES (?, ?)",
                (jti, expires_at),
            )

    def is_token_revoked(self, jti: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
            return row is not None

    # --- Users ---

    def get_user_by_phone(self, phone_number: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE phone_number = ?", (phone_number,)
            ).fetchone()
            return self._row_to_user(row)

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            return self._row_to_user(row)

    def create_minimal_user(self, phone_number: str, user_id: str | None = None) -> dict[str, Any]:
        uid = user_id or f"usr_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, phone_number, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (uid, phone_number, now, now),
            )
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
            return self._row_to_user(row)  # type: ignore[return-value]

    def upsert_user_profile(self, user_id: str, profile_data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE users SET
                    full_name = ?,
                    email = ?,
                    degree = ?,
                    specialisation = ?,
                    college_name = ?,
                    graduation_year = ?,
                    city = ?,
                    preferred_job_roles = ?,
                    skills = ?,
                    projects = ?,
                    internships = ?,
                    preferred_language = ?,
                    profile_completed = 1,
                    updated_at = ?
                WHERE user_id = ?
                """,
                (
                    profile_data["fullName"],
                    profile_data.get("email", ""),
                    profile_data["degree"],
                    profile_data.get("specialisation", ""),
                    profile_data.get("collegeName", ""),
                    profile_data.get("graduationYear", ""),
                    profile_data["city"],
                    json.dumps(profile_data.get("preferredJobRoles", [])),
                    json.dumps(profile_data.get("skills", [])),
                    profile_data.get("projects", ""),
                    profile_data.get("internships", ""),
                    profile_data.get("preferredLanguage", "English"),
                    now,
                    user_id,
                ),
            )
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if row is None:
                raise KeyError("User not found")
            return self._row_to_user(row)  # type: ignore[return-value]

    # --- Applications ---

    def list_applications(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM applications WHERE user_id = ? ORDER BY applied_date DESC, created_at DESC",
                (user_id,),
            ).fetchall()
            return [self._row_to_application(r) for r in rows]

    def get_application(self, user_id: str, application_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM applications WHERE application_id = ? AND user_id = ?",
                (application_id, user_id),
            ).fetchone()
            return self._row_to_application(row) if row else None

    def create_application(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        app_id = f"app_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO applications (
                    application_id, user_id, company_name, job_title, location,
                    applied_date, job_link, recruiter_name, recruiter_contact,
                    status, follow_up_date, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    app_id,
                    user_id,
                    data["companyName"],
                    data["jobTitle"],
                    data.get("location", ""),
                    data["appliedDate"],
                    data.get("jobLink", ""),
                    data.get("recruiterName", ""),
                    data.get("recruiterContact", ""),
                    data["status"],
                    data.get("followUpDate", ""),
                    data.get("notes", ""),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM applications WHERE application_id = ?", (app_id,)
            ).fetchone()
            return self._row_to_application(row)  # type: ignore[arg-type]

    def update_application(
        self, user_id: str, application_id: str, data: dict[str, Any]
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE applications SET
                    company_name = ?,
                    job_title = ?,
                    location = ?,
                    applied_date = ?,
                    job_link = ?,
                    recruiter_name = ?,
                    recruiter_contact = ?,
                    status = ?,
                    follow_up_date = ?,
                    notes = ?,
                    updated_at = ?
                WHERE application_id = ? AND user_id = ?
                """,
                (
                    data["companyName"],
                    data["jobTitle"],
                    data.get("location", ""),
                    data["appliedDate"],
                    data.get("jobLink", ""),
                    data.get("recruiterName", ""),
                    data.get("recruiterContact", ""),
                    data["status"],
                    data.get("followUpDate", ""),
                    data.get("notes", ""),
                    now,
                    application_id,
                    user_id,
                ),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM applications WHERE application_id = ?", (application_id,)
            ).fetchone()
            return self._row_to_application(row) if row else None

    def update_application_status(
        self, user_id: str, application_id: str, status: str
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE applications SET status = ?, updated_at = ? WHERE application_id = ? AND user_id = ?",
                (status, now, application_id, user_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM applications WHERE application_id = ?", (application_id,)
            ).fetchone()
            return self._row_to_application(row) if row else None

    def delete_application(self, user_id: str, application_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM applications WHERE application_id = ? AND user_id = ?",
                (application_id, user_id),
            )
            return cur.rowcount > 0

    # --- Resume Drafts ---

    def list_resume_drafts(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM resume_drafts WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,),
            ).fetchall()
            return [self._row_to_resume(r) for r in rows]

    def save_resume_draft(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        resume_id = (data.get("resumeId") or "").strip() or f"res_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT user_id FROM resume_drafts WHERE resume_id = ?", (resume_id,)
            ).fetchone()
            if existing and existing["user_id"] != user_id:
                raise PermissionError("Cannot overwrite another user's resume draft.")

            conn.execute(
                """
                INSERT INTO resume_drafts (
                    resume_id, user_id, target_role, professional_summary,
                    education, skills, projects, experience,
                    certifications, achievements, extracurriculars, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(resume_id) DO UPDATE SET
                    target_role = excluded.target_role,
                    professional_summary = excluded.professional_summary,
                    education = excluded.education,
                    skills = excluded.skills,
                    projects = excluded.projects,
                    experience = excluded.experience,
                    certifications = excluded.certifications,
                    achievements = excluded.achievements,
                    extracurriculars = excluded.extracurriculars,
                    updated_at = excluded.updated_at
                """,
                (
                    resume_id,
                    user_id,
                    data["targetRole"],
                    data.get("professionalSummary", ""),
                    data.get("education", ""),
                    data.get("skills", ""),
                    data.get("projects", ""),
                    data.get("experience", ""),
                    data.get("certifications", ""),
                    data.get("achievements", ""),
                    data.get("extracurriculars", ""),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM resume_drafts WHERE resume_id = ?", (resume_id,)
            ).fetchone()
            return self._row_to_resume(row)  # type: ignore[arg-type]

    def delete_resume_draft(self, user_id: str, resume_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM resume_drafts WHERE resume_id = ? AND user_id = ?",
                (resume_id, user_id),
            )
            return cur.rowcount > 0

    # --- Interview Sessions ---

    def list_interview_sessions(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM interview_sessions WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
            return [self._row_to_interview(r) for r in rows]

    def save_interview_session(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        session_id = f"int_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        questions = data["questions"]
        generated_questions = [q["question"] for q in questions]
        sample_answers = [
            {
                "question": q["question"],
                "sampleAnswer": q["sampleAnswer"],
                "whyAsked": q["whyAsked"],
                "confidenceTip": q["confidenceTip"],
            }
            for q in questions
        ]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO interview_sessions (
                    session_id, user_id, target_role, degree, difficulty,
                    question_category, generated_questions, sample_answers, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    user_id,
                    data["targetRole"],
                    data["degree"],
                    data["difficulty"],
                    data["questionCategory"],
                    json.dumps(generated_questions),
                    json.dumps(sample_answers),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM interview_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            return self._row_to_interview(row)  # type: ignore[arg-type]

    def delete_interview_session(self, user_id: str, session_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM interview_sessions WHERE session_id = ? AND user_id = ?",
                (session_id, user_id),
            )
            return cur.rowcount > 0

    # --- Feedback ---

    def create_feedback(self, user_id: str, rating: int, message: str) -> dict[str, Any]:
        feedback_id = f"fb_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO feedback (feedback_id, user_id, rating, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (feedback_id, user_id, rating, message, now),
            )
            return {
                "feedbackId": feedback_id,
                "userId": user_id,
                "rating": rating,
                "message": message,
                "createdAt": now,
            }

    def list_feedback(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM feedback WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
            ).fetchall()
            return [
                {
                    "feedbackId": r["feedback_id"],
                    "userId": r["user_id"],
                    "rating": r["rating"],
                    "message": r["message"],
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

    # --- Account Deletion ---

    def delete_user_and_all_data(self, user_id: str) -> None:
        with self._lock, self._connect() as conn:
            user = conn.execute(
                "SELECT phone_number FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if user:
                conn.execute(
                    "DELETE FROM otp_challenges WHERE phone_number = ?", (user["phone_number"],)
                )
            conn.execute("DELETE FROM applications WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM resume_drafts WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM interview_sessions WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM feedback WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))


class FirestoreRepository:
    """Cloud Firestore repository using firebase-admin for production Firebase projects."""

    def __init__(
        self,
        service_account_path: str = "",
        project_id: str = "",
        service_account_json: str = "",
    ) -> None:
        import firebase_admin
        from firebase_admin import credentials, firestore

        if not firebase_admin._apps:
            options = {"projectId": project_id} if project_id else None
            if service_account_json:
                cred = credentials.Certificate(json.loads(service_account_json))
                firebase_admin.initialize_app(cred, options)
            elif service_account_path:
                cred = credentials.Certificate(service_account_path)
                firebase_admin.initialize_app(cred, options)
            else:
                firebase_admin.initialize_app(options=options)
        self.db = firestore.client()

    # --- Auth / OTP / Tokens ---

    def get_otp_challenge(self, phone_number: str) -> dict[str, Any] | None:
        doc = self.db.collection("otpChallenges").document(phone_number).get()
        return doc.to_dict() if doc.exists else None

    def save_otp_challenge(self, phone_number: str, challenge: dict[str, Any]) -> None:
        self.db.collection("otpChallenges").document(phone_number).set(challenge)

    def delete_otp_challenge(self, phone_number: str) -> None:
        self.db.collection("otpChallenges").document(phone_number).delete()

    def revoke_token(self, jti: str, expires_at: int) -> None:
        self.db.collection("revokedTokens").document(jti).set({"jti": jti, "expiresAt": expires_at})

    def is_token_revoked(self, jti: str) -> bool:
        return self.db.collection("revokedTokens").document(jti).get().exists

    # --- Users ---

    def get_user_by_phone(self, phone_number: str) -> dict[str, Any] | None:
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = list(
            self.db.collection("users")
            .where(filter=FieldFilter("phoneNumber", "==", phone_number))
            .limit(1)
            .stream()
        )
        return docs[0].to_dict() if docs else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        doc = self.db.collection("users").document(user_id).get()
        return doc.to_dict() if doc.exists else None

    def create_minimal_user(self, phone_number: str, user_id: str | None = None) -> dict[str, Any]:
        uid = user_id or f"usr_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload = {
            "userId": uid,
            "phoneNumber": phone_number,
            "fullName": "",
            "email": "",
            "degree": "",
            "specialisation": "",
            "collegeName": "",
            "graduationYear": "",
            "city": "",
            "preferredJobRoles": [],
            "skills": [],
            "projects": "",
            "internships": "",
            "preferredLanguage": "English",
            "profileCompleted": False,
            "createdAt": now,
            "updatedAt": now,
        }
        self.db.collection("users").document(uid).set(payload)
        return payload

    def upsert_user_profile(self, user_id: str, profile_data: dict[str, Any]) -> dict[str, Any]:
        ref = self.db.collection("users").document(user_id)
        doc = ref.get()
        if not doc.exists:
            raise KeyError("User not found")
        now = utc_now_iso()
        updates = {
            "fullName": profile_data["fullName"],
            "email": profile_data.get("email", ""),
            "degree": profile_data["degree"],
            "specialisation": profile_data.get("specialisation", ""),
            "collegeName": profile_data.get("collegeName", ""),
            "graduationYear": profile_data.get("graduationYear", ""),
            "city": profile_data["city"],
            "preferredJobRoles": profile_data.get("preferredJobRoles", []),
            "skills": profile_data.get("skills", []),
            "projects": profile_data.get("projects", ""),
            "internships": profile_data.get("internships", ""),
            "preferredLanguage": profile_data.get("preferredLanguage", "English"),
            "profileCompleted": True,
            "updatedAt": now,
        }
        ref.update(updates)
        merged = doc.to_dict() or {}
        merged.update(updates)
        return merged

    # --- Applications ---

    def list_applications(self, user_id: str) -> list[dict[str, Any]]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = (
            self.db.collection("applications")
            .where(filter=FieldFilter("userId", "==", user_id))
            .stream()
        )
        items = [d.to_dict() for d in docs]
        items.sort(key=lambda x: (x.get("appliedDate", ""), x.get("createdAt", "")), reverse=True)
        return items

    def get_application(self, user_id: str, application_id: str) -> dict[str, Any] | None:
        doc = self.db.collection("applications").document(application_id).get()
        if not doc.exists:
            return None
        data = doc.to_dict() or {}
        return data if data.get("userId") == user_id else None

    def create_application(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        app_id = f"app_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload = {
            "applicationId": app_id,
            "userId": user_id,
            "companyName": data["companyName"],
            "jobTitle": data["jobTitle"],
            "location": data.get("location", ""),
            "appliedDate": data["appliedDate"],
            "jobLink": data.get("jobLink", ""),
            "recruiterName": data.get("recruiterName", ""),
            "recruiterContact": data.get("recruiterContact", ""),
            "status": data["status"],
            "followUpDate": data.get("followUpDate", ""),
            "notes": data.get("notes", ""),
            "createdAt": now,
            "updatedAt": now,
        }
        self.db.collection("applications").document(app_id).set(payload)
        return payload

    def update_application(
        self, user_id: str, application_id: str, data: dict[str, Any]
    ) -> dict[str, Any] | None:
        ref = self.db.collection("applications").document(application_id)
        doc = ref.get()
        if not doc.exists or (doc.to_dict() or {}).get("userId") != user_id:
            return None
        now = utc_now_iso()
        updates = {
            "companyName": data["companyName"],
            "jobTitle": data["jobTitle"],
            "location": data.get("location", ""),
            "appliedDate": data["appliedDate"],
            "jobLink": data.get("jobLink", ""),
            "recruiterName": data.get("recruiterName", ""),
            "recruiterContact": data.get("recruiterContact", ""),
            "status": data["status"],
            "followUpDate": data.get("followUpDate", ""),
            "notes": data.get("notes", ""),
            "updatedAt": now,
        }
        ref.update(updates)
        merged = doc.to_dict() or {}
        merged.update(updates)
        return merged

    def update_application_status(
        self, user_id: str, application_id: str, status: str
    ) -> dict[str, Any] | None:
        ref = self.db.collection("applications").document(application_id)
        doc = ref.get()
        if not doc.exists or (doc.to_dict() or {}).get("userId") != user_id:
            return None
        now = utc_now_iso()
        ref.update({"status": status, "updatedAt": now})
        merged = doc.to_dict() or {}
        merged.update({"status": status, "updatedAt": now})
        return merged

    def delete_application(self, user_id: str, application_id: str) -> bool:
        ref = self.db.collection("applications").document(application_id)
        doc = ref.get()
        if not doc.exists or (doc.to_dict() or {}).get("userId") != user_id:
            return False
        ref.delete()
        return True

    # --- Resume Drafts ---

    def list_resume_drafts(self, user_id: str) -> list[dict[str, Any]]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = (
            self.db.collection("resumeDrafts")
            .where(filter=FieldFilter("userId", "==", user_id))
            .stream()
        )
        items = [d.to_dict() for d in docs]
        items.sort(key=lambda x: x.get("updatedAt", ""), reverse=True)
        return items

    def save_resume_draft(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        resume_id = (data.get("resumeId") or "").strip() or f"res_{uuid.uuid4().hex[:16]}"
        ref = self.db.collection("resumeDrafts").document(resume_id)
        existing = ref.get()
        if existing.exists and (existing.to_dict() or {}).get("userId") != user_id:
            raise PermissionError("Cannot overwrite another user's resume draft.")
        now = utc_now_iso()
        payload = {
            "resumeId": resume_id,
            "userId": user_id,
            "targetRole": data["targetRole"],
            "professionalSummary": data.get("professionalSummary", ""),
            "education": data.get("education", ""),
            "skills": data.get("skills", ""),
            "projects": data.get("projects", ""),
            "experience": data.get("experience", ""),
            "certifications": data.get("certifications", ""),
            "achievements": data.get("achievements", ""),
            "extracurriculars": data.get("extracurriculars", ""),
            "updatedAt": now,
        }
        ref.set(payload)
        return payload

    def delete_resume_draft(self, user_id: str, resume_id: str) -> bool:
        ref = self.db.collection("resumeDrafts").document(resume_id)
        doc = ref.get()
        if not doc.exists or (doc.to_dict() or {}).get("userId") != user_id:
            return False
        ref.delete()
        return True

    # --- Interview Sessions ---

    def list_interview_sessions(self, user_id: str) -> list[dict[str, Any]]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = (
            self.db.collection("interviewSessions")
            .where(filter=FieldFilter("userId", "==", user_id))
            .stream()
        )
        items = [d.to_dict() for d in docs]
        items.sort(key=lambda x: x.get("createdAt", ""), reverse=True)
        return items

    def save_interview_session(self, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
        session_id = f"int_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        questions = data["questions"]
        payload = {
            "sessionId": session_id,
            "userId": user_id,
            "targetRole": data["targetRole"],
            "degree": data["degree"],
            "difficulty": data["difficulty"],
            "questionCategory": data["questionCategory"],
            "generatedQuestions": [q["question"] for q in questions],
            "sampleAnswers": [
                {
                    "question": q["question"],
                    "sampleAnswer": q["sampleAnswer"],
                    "whyAsked": q["whyAsked"],
                    "confidenceTip": q["confidenceTip"],
                }
                for q in questions
            ],
            "createdAt": now,
        }
        self.db.collection("interviewSessions").document(session_id).set(payload)
        return payload

    def delete_interview_session(self, user_id: str, session_id: str) -> bool:
        ref = self.db.collection("interviewSessions").document(session_id)
        doc = ref.get()
        if not doc.exists or (doc.to_dict() or {}).get("userId") != user_id:
            return False
        ref.delete()
        return True

    # --- Feedback ---

    def create_feedback(self, user_id: str, rating: int, message: str) -> dict[str, Any]:
        feedback_id = f"fb_{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload = {
            "feedbackId": feedback_id,
            "userId": user_id,
            "rating": rating,
            "message": message,
            "createdAt": now,
        }
        self.db.collection("feedback").document(feedback_id).set(payload)
        return payload

    def list_feedback(self, user_id: str) -> list[dict[str, Any]]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = (
            self.db.collection("feedback")
            .where(filter=FieldFilter("userId", "==", user_id))
            .stream()
        )
        items = [d.to_dict() for d in docs]
        items.sort(key=lambda x: x.get("createdAt", ""), reverse=True)
        return items

    # --- Account Deletion ---

    def delete_user_and_all_data(self, user_id: str) -> None:
        from google.cloud.firestore_v1.base_query import FieldFilter

        user_doc = self.db.collection("users").document(user_id).get()
        if user_doc.exists:
            phone = (user_doc.to_dict() or {}).get("phoneNumber", "")
            if phone:
                self.db.collection("otpChallenges").document(phone).delete()
        for col in ("applications", "resumeDrafts", "interviewSessions", "feedback"):
            docs = self.db.collection(col).where(filter=FieldFilter("userId", "==", user_id)).stream()
            for doc in docs:
                doc.reference.delete()
        self.db.collection("users").document(user_id).delete()
