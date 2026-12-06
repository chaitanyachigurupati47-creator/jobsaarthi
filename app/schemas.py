"""Pydantic schemas matching JobSaarthi screens and Firestore collections."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ALLOWED_STATUSES = (
    "Interested",
    "Applied",
    "Assessment",
    "Interview",
    "Offer",
    "Rejected",
)

ALLOWED_DEGREES = (
    "B.Com",
    "BBA",
    "B.Sc",
    "B.Tech",
    "BA",
    "BCA",
    "B.Sc Computer Science",
    "Other",
)

ALLOWED_DIFFICULTIES = ("Beginner", "Intermediate")

ALLOWED_QUESTION_CATEGORIES = (
    "HR interview",
    "Technical interview",
    "Communication",
    "Situational questions",
    "Behavioural questions",
    "Role-specific questions",
)

ALLOWED_HR_CATEGORIES = (
    "Applying for a job",
    "Sending a resume",
    "Asking for an application update",
    "Following up after an interview",
    "Confirming an interview",
    "Thanking an interviewer",
    "Requesting an interview reschedule",
    "Asking about an opportunity",
    "Responding to an HR recruiter",
    "Accepting an interview invitation",
)

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


class SendOtpRequest(BaseModel):
    countryCode: str = Field(default="+91", max_length=6)
    phoneNumber: str = Field(min_length=6, max_length=16)


class VerifyOtpRequest(BaseModel):
    countryCode: str = Field(default="+91", max_length=6)
    phoneNumber: str = Field(min_length=6, max_length=16)
    otp: str = Field(min_length=4, max_length=8)

    @field_validator("otp")
    @classmethod
    def validate_otp(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.isdigit() or len(cleaned) != 6:
            raise ValueError("Please enter the 6-digit OTP.")
        return cleaned


class FirebaseTokenRequest(BaseModel):
    idToken: str = Field(min_length=20, max_length=4096)


class UserProfileUpsert(BaseModel):
    fullName: str = Field(min_length=1, max_length=100)
    email: str = Field(default="", max_length=120)
    degree: str = Field(min_length=1, max_length=60)
    specialisation: str = Field(default="", max_length=100)
    collegeName: str = Field(default="", max_length=150)
    graduationYear: str = Field(default="", max_length=10)
    city: str = Field(min_length=1, max_length=80)
    preferredJobRoles: list[str] = Field(default_factory=list, max_length=15)
    skills: list[str] = Field(default_factory=list, max_length=40)
    projects: str = Field(default="", max_length=3000)
    internships: str = Field(default="", max_length=3000)
    preferredLanguage: Literal["English"] = "English"

    @field_validator("fullName", "degree", "city")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field cannot be empty.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_optional_email(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned and not EMAIL_REGEX.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("preferredJobRoles", "skills")
    @classmethod
    def clean_list_items(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in items:
            s = item.strip()
            if s and s.lower() not in seen:
                cleaned.append(s[:80])
                seen.add(s.lower())
        return cleaned


class ApplicationCreate(BaseModel):
    companyName: str = Field(min_length=1, max_length=120)
    jobTitle: str = Field(min_length=1, max_length=120)
    location: str = Field(default="", max_length=100)
    appliedDate: str = Field(min_length=4, max_length=30)
    jobLink: str = Field(default="", max_length=500)
    recruiterName: str = Field(default="", max_length=100)
    recruiterContact: str = Field(default="", max_length=120)
    status: Literal[
        "Interested",
        "Applied",
        "Assessment",
        "Interview",
        "Offer",
        "Rejected",
    ] = "Applied"
    followUpDate: str = Field(default="", max_length=30)
    notes: str = Field(default="", max_length=2000)

    @field_validator("companyName", "jobTitle", "appliedDate")
    @classmethod
    def strip_required_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("jobLink")
    @classmethod
    def validate_job_link(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned and not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            raise ValueError("Job link must start with https:// or http://")
        return cleaned


class ApplicationUpdate(ApplicationCreate):
    pass


class ApplicationStatusPatch(BaseModel):
    status: Literal[
        "Interested",
        "Applied",
        "Assessment",
        "Interview",
        "Offer",
        "Rejected",
    ]


class ResumeGenerateRequest(BaseModel):
    targetRole: str = Field(min_length=1, max_length=100)
    degree: str = Field(default="", max_length=60)
    specialisation: str = Field(default="", max_length=100)
    collegeName: str = Field(default="", max_length=150)
    graduationYear: str = Field(default="", max_length=10)
    skills: str = Field(default="", max_length=2000)
    projects: str = Field(default="", max_length=4000)
    internships: str = Field(default="", max_length=4000)
    certifications: str = Field(default="", max_length=2000)
    achievements: str = Field(default="", max_length=2000)
    extracurriculars: str = Field(default="", max_length=2000)
    customRequirements: str = Field(default="", max_length=1500)


class ResumeExportRequest(BaseModel):
    fullName: str = Field(default="Candidate Name", max_length=100)
    phoneNumber: str = Field(default="", max_length=30)
    email: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=80)
    targetRole: str = Field(default="", max_length=100)
    professionalSummary: str = Field(default="", max_length=2500)
    education: str = Field(default="", max_length=2000)
    skills: str = Field(default="", max_length=2000)
    projects: str = Field(default="", max_length=4000)
    experience: str = Field(default="", max_length=4000)
    certifications: str = Field(default="", max_length=2000)
    achievements: str = Field(default="", max_length=2000)
    extracurriculars: str = Field(default="", max_length=2000)


class ResumeDraftSave(BaseModel):
    resumeId: str | None = Field(default=None, max_length=80)
    targetRole: str = Field(min_length=1, max_length=100)
    professionalSummary: str = Field(default="", max_length=2000)
    education: str = Field(default="", max_length=2000)
    skills: str = Field(default="", max_length=2000)
    projects: str = Field(default="", max_length=4000)
    experience: str = Field(default="", max_length=4000)
    certifications: str = Field(default="", max_length=2000)
    achievements: str = Field(default="", max_length=2000)
    extracurriculars: str = Field(default="", max_length=2000)


class InterviewGenerateRequest(BaseModel):
    targetRole: str = Field(min_length=1, max_length=100)
    degree: str = Field(min_length=1, max_length=60)
    difficulty: Literal["Beginner", "Intermediate"] = "Beginner"
    questionCategory: Literal[
        "HR interview",
        "Technical interview",
        "Communication",
        "Situational questions",
        "Behavioural questions",
        "Role-specific questions",
    ] = "HR interview"
    excludeQuestions: list[str] = Field(default_factory=list, max_length=25)


class InterviewQuestionItem(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    sampleAnswer: str = Field(min_length=1, max_length=2500)
    whyAsked: str = Field(min_length=1, max_length=800)
    confidenceTip: str = Field(min_length=1, max_length=600)


class InterviewSessionSave(BaseModel):
    targetRole: str = Field(min_length=1, max_length=100)
    degree: str = Field(min_length=1, max_length=60)
    difficulty: Literal["Beginner", "Intermediate"] = "Beginner"
    questionCategory: str = Field(min_length=1, max_length=80)
    questions: list[InterviewQuestionItem] = Field(min_length=1, max_length=20)


class HrMessageGenerateRequest(BaseModel):
    purpose: Literal[
        "Applying for a job",
        "Sending a resume",
        "Asking for an application update",
        "Following up after an interview",
        "Confirming an interview",
        "Thanking an interviewer",
        "Requesting an interview reschedule",
        "Asking about an opportunity",
        "Responding to an HR recruiter",
        "Accepting an interview invitation",
    ]
    companyName: str = Field(min_length=1, max_length=120)
    jobTitle: str = Field(min_length=1, max_length=120)
    recruiterName: str = Field(default="", max_length=100)
    additionalContext: str = Field(default="", max_length=1000)
    messageFormat: Literal["Email", "WhatsApp / Short Message", "LinkedIn Message"] = "Email"


class FeedbackCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    message: str = Field(min_length=1, max_length=1500)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Please write a short feedback message.")
        return cleaned
