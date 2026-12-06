"""Gemini AI integration using the official google-genai SDK with honest local fallback."""

from __future__ import annotations

from datetime import date
import json
import logging
from typing import Any

from pydantic import BaseModel, Field

from app.config import Settings
from app.schemas import (
    HrMessageGenerateRequest,
    InterviewGenerateRequest,
    ResumeGenerateRequest,
)

logger = logging.getLogger(__name__)


class _ResumeAiOutput(BaseModel):
    professionalSummary: str = Field(
        description="Polished, recruiter-ready 3-4 sentence fresher summary with strong action wording."
    )
    educationSection: str = Field(
        description="Cleanly formatted ATS education block without awkward labels like 'Other'."
    )
    skillsSection: str = Field(
        description="Professionally capitalized and categorized skills strictly derived from user inputs and degree."
    )
    projectBullets: str = Field(
        description="Polished ATS bullet points using action verbs based strictly on supplied projects, or empty string if none."
    )
    experienceBullets: str = Field(
        description="Polished bullet points for supplied internships/experience, or empty string if none provided."
    )
    certificationsSection: str = Field(
        description="Properly capitalized, polished bullet points for supplied certifications, or empty string if none."
    )
    achievementsSection: str = Field(
        description="Grammar-corrected, professionally phrased bullet points for supplied achievements, or empty string if none."
    )
    extracurricularsSection: str = Field(
        description="Professionally phrased bullet points for supplied extracurriculars, or empty string if none."
    )
    atsTips: list[str] = Field(description="2-3 brief, practical ATS improvement tips for this candidate.")


class _InterviewItemOutput(BaseModel):
    question: str
    sampleAnswer: str
    whyAsked: str
    confidenceTip: str


class _InterviewAiOutput(BaseModel):
    questions: list[_InterviewItemOutput]


class AiService:
    """Server-side Gemini API wrapper that enforces Concept prompt rules."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None
        if settings.gemini_api_key:
            try:
                from google import genai

                self._client = genai.Client(api_key=settings.gemini_api_key)
            except Exception as exc:  # pragma: no cover - defensive init
                logger.warning("Failed to initialize Gemini client: %s", exc)
                self._client = None

    @property
    def is_gemini_configured(self) -> bool:
        return self._client is not None

    def _generate_structured(self, prompt: str, schema: type[BaseModel]) -> dict[str, Any] | None:
        if self._client is None:
            return None
        try:
            from google.genai import types

            response = self._client.models.generate_content(
                model=self.settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=0.4,
                ),
            )
            text = (response.text or "").strip()
            if not text:
                return None
            return json.loads(text)
        except Exception as exc:
            logger.warning("Gemini structured generation failed, falling back: %s", exc)
            return None

    def _generate_text(self, prompt: str) -> str | None:
        if self._client is None:
            return None
        try:
            from google.genai import types

            response = self._client.models.generate_content(
                model=self.settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.5),
            )
            text = (response.text or "").strip()
            return text or None
        except Exception as exc:
            logger.warning("Gemini text generation failed, falling back: %s", exc)
            return None

    def generate_resume(self, req: ResumeGenerateRequest) -> dict[str, Any]:
        raw_degree = req.degree.strip()
        if raw_degree.lower() == "other":
            display_degree = req.specialisation.strip() or "Undergraduate"
        else:
            display_degree = raw_degree or "Undergraduate"

        custom_req = req.customRequirements.strip()
        custom_block = (
            f"\nUser custom requirements / tailoring instructions:\n{custom_req}\n"
            if custom_req
            else ""
        )

        current_year = date.today().year
        prompt = f"""
You are JobSaarthi, a senior Indian career coach and ATS resume writer for fresh graduates.

The student has entered brief, casual, or rough notes. Transform ONLY their real details into a polished, recruiter-ready, ATS-friendly fresher resume by improving grammar, capitalization, structure, and professional wording.

Current year: {current_year}
Student degree: {display_degree}
Specialisation: {req.specialisation or "Not specified"}
College: {req.collegeName or "Not specified"}
Graduation year: {req.graduationYear or "Not specified"}
Target role: {req.targetRole}
Raw skills entered: {req.skills or "None"}
Raw projects entered: {req.projects or "None"}
Raw internships entered: {req.internships or "None"}
Raw certifications entered: {req.certifications or "None"}
Raw achievements entered: {req.achievements or "None"}
Raw extracurriculars entered: {req.extracurriculars or "None"}{custom_block}

Rules:
1. NEVER invent work experience, internships, projects, certifications, or technical tools the student did not mention.
2. If Internships is "None", set experienceBullets to "". If Projects is "None", set projectBullets to "". Same for certificationsSection, achievementsSection, and extracurricularsSection when "None".
3. Upgrade casual wording, fix spelling/typos (e.g., "1st price in college quiz" -> "• Secured 1st Prize in College Quiz Competition..."), and apply proper title case (e.g., "excel, word" -> "Microsoft Excel, Microsoft Word").
4. In professionalSummary, write a strong, confident 3-4 line summary highlighting their academic foundation ({display_degree}), target role ({req.targetRole}), and real skills/certifications. Use "graduated" or "{req.graduationYear} graduate" if graduation year <= {current_year}, never "graduating {req.graduationYear}" for a past year.
5. In educationSection, format cleanly (never write "Other", and if no specific degree name like B.Sc/B.Com was given, write e.g. "Mathematics Graduate | <College> | Graduated: <Year>" without guessing Bachelor/Master). Include college name and year if provided.
6. In skillsSection, organize and present their real skills cleanly (e.g., Tools & Software / Core Strengths) and include natural degree-aligned transferable strengths (like Quantitative Analysis / Analytical Reasoning if Mathematics/B.Com/B.Tech etc.) without claiming unlearned software tools.
7. Follow the user's custom requirements if provided, while remaining 100% truthful.
""".strip()

        ai_result = self._generate_structured(prompt, _ResumeAiOutput)
        if ai_result:
            # Enforce honesty guards so empty inputs never turn into fabricated sections
            if not req.internships.strip():
                ai_result["experienceBullets"] = ""
            if not req.projects.strip():
                ai_result["projectBullets"] = ""
            if not req.certifications.strip():
                ai_result["certificationsSection"] = ""
            if not req.achievements.strip():
                ai_result["achievementsSection"] = ""
            if not req.extracurriculars.strip():
                ai_result["extracurricularsSection"] = ""
            ai_result["aiMode"] = "gemini"
            ai_result["model"] = self.settings.gemini_model
            return ai_result

        return self._fallback_resume(req)

    def _fallback_resume(self, req: ResumeGenerateRequest) -> dict[str, Any]:
        raw_degree = req.degree.strip()
        spec_clean = req.specialisation.strip()
        if not raw_degree or raw_degree.lower() == "other":
            degree_label = f"{spec_clean} graduate" if spec_clean else "Graduate"
        else:
            degree_label = f"{raw_degree} ({spec_clean}) fresher" if spec_clean else f"{raw_degree} fresher"

        year_clean = req.graduationYear.strip()
        current_year = date.today().year
        if year_clean.isdigit() and int(year_clean) <= current_year:
            grad_str = f" (Class of {year_clean})"
        elif year_clean:
            grad_str = f", graduating {year_clean}"
        else:
            grad_str = ""

        # Clean common skill casing
        skill_map = {
            "excel": "Microsoft Excel",
            "ms excel": "Microsoft Excel",
            "word": "Microsoft Word",
            "ms word": "Microsoft Word",
            "powerpoint": "Microsoft PowerPoint",
            "ppt": "Microsoft PowerPoint",
            "sql": "SQL",
            "python": "Python",
            "tally": "TallyPrime",
            "communication": "Verbal & Written Communication",
        }
        skills_list = []
        for s in req.skills.split(","):
            cleaned = s.strip()
            if not cleaned:
                continue
            skills_list.append(skill_map.get(cleaned.lower(), cleaned.title() if cleaned.islower() else cleaned))

        top_skills = ", ".join(skills_list[:6])
        summary_parts = [
            f"Detail-oriented {degree_label}{grad_str} seeking an entry-level {req.targetRole} role."
        ]
        if top_skills:
            summary_parts.append(f"Proficient in {top_skills}, with strong analytical and problem-solving abilities.")
        if req.projects.strip():
            summary_parts.append(
                "Applied academic knowledge through hands-on project work and eager to contribute to data-driven team goals."
            )
        else:
            summary_parts.append(
                "Quick learner committed to accuracy, continuous improvement, and contributing effectively in a structured team."
            )

        skills_section = ", ".join(skills_list) if skills_list else "Add your technical and soft skills above to populate this section."

        edu_deg = spec_clean if (not raw_degree or raw_degree.lower() == "other") else " - ".join(
            [p for p in (raw_degree, spec_clean) if p]
        )
        edu_line = " | ".join([p for p in (edu_deg, req.collegeName.strip(), year_clean) if p])

        def _bullets(raw_text: str, comma_split: bool = False) -> str:
            if not raw_text.strip():
                return ""
            items = (
                [x.strip("•- \t") for x in raw_text.replace("\n", ",").split(",") if x.strip()]
                if comma_split
                else [line.strip("•- \t") for line in raw_text.splitlines() if line.strip()]
            )
            return "\n".join(f"• {item[0].upper() + item[1:] if len(item) > 1 else item.upper()}" for item in items)

        return {
            "professionalSummary": " ".join(summary_parts),
            "educationSection": edu_line,
            "skillsSection": skills_section,
            "projectBullets": _bullets(req.projects),
            "experienceBullets": _bullets(req.internships),
            "certificationsSection": _bullets(req.certifications, comma_split=True),
            "achievementsSection": _bullets(req.achievements),
            "extracurricularsSection": _bullets(req.extracurriculars, comma_split=True),
            "atsTips": [
                f"Include the exact target title '{req.targetRole}' in your resume headline.",
                "Add 1-2 practical college or self-practice projects to make your resume stand out to recruiters.",
                "Keep formatting single-column without tables or graphics for Indian ATS portals.",
            ],
            "aiMode": "local_fallback",
            "model": "honest-fresher-template",
        }

    def generate_interview_questions(self, req: InterviewGenerateRequest) -> dict[str, Any]:
        excluded = ""
        if req.excludeQuestions:
            excluded = "\nAvoid repeating these questions:\n- " + "\n- ".join(req.excludeQuestions[:15])

        prompt = f"""
You are a friendly interview coach for Indian freshers.

Target role: {req.targetRole}
Degree: {req.degree}
Language: English
Difficulty: {req.difficulty}
Category: {req.questionCategory}
{excluded}

Generate 5 realistic entry-level interview questions.
For each question provide:
1. question: The interview question.
2. sampleAnswer: A realistic fresher-level answer in simple, confident English (do not assume prior full-time work experience).
3. whyAsked: Why the interviewer asks this question.
4. confidenceTip: One practical tip to answer confidently.
""".strip()

        ai_result = self._generate_structured(prompt, _InterviewAiOutput)
        if ai_result and ai_result.get("questions"):
            return {
                "questions": ai_result["questions"][:5],
                "aiMode": "gemini",
                "model": self.settings.gemini_model,
            }

        return self._fallback_interview(req)

    def _fallback_interview(self, req: InterviewGenerateRequest) -> dict[str, Any]:
        role = req.targetRole.strip()
        degree = req.degree.strip()
        cat = req.questionCategory
        diff = req.difficulty
        exclude_set = {q.strip().lower() for q in req.excludeQuestions}

        bank: list[dict[str, str]] = [
            {
                "question": f"Tell me about yourself and why you are interested in the {role} role.",
                "sampleAnswer": (
                    f"I recently completed my {degree} and built strong fundamentals relevant to {role}. "
                    "During college, I worked on practical assignments and improved my communication and problem-solving skills. "
                    f"I am excited to start my career as a {role} where I can learn fast and add value from day one."
                ),
                "whyAsked": "Interviewers want to see your clarity of thought, communication style, and genuine interest in the role.",
                "confidenceTip": "Keep your answer under 60 seconds: Education -> Key Skills/Project -> Why this role.",
            },
            {
                "question": f"What skills from your {degree} degree prepare you for a {role} position?",
                "sampleAnswer": (
                    f"My {degree} coursework gave me analytical thinking, attention to detail, and comfort working with structured tasks. "
                    f"I also practiced role-relevant tools and teamwork during group assignments, which align well with a {role} role."
                ),
                "whyAsked": "They want to check if you understand what the entry-level job requires.",
                "confidenceTip": "Mention 2-3 real skills you actually practiced in college or a project.",
            },
            {
                "question": f"How do you handle tight deadlines or multiple tasks at the same time? ({diff})",
                "sampleAnswer": (
                    "I break the work into smaller steps, check which task is most urgent, and set small time blocks to finish each part. "
                    "During college exam and project submissions, writing a simple daily checklist helped me finish everything on time without panic."
                ),
                "whyAsked": "Entry-level employees often juggle daily tasks; interviewers check your reliability and planning.",
                "confidenceTip": "Give a real example from college exams, events, or a project submission.",
            },
            {
                "question": f"Describe a challenge you faced in a college project or team activity and how you solved it.",
                "sampleAnswer": (
                    "In a group assignment, we initially struggled to divide the work clearly and fell behind schedule. "
                    "I suggested listing every pending section, assigning clear owners, and doing a quick 10-minute daily check-in. "
                    "That helped us submit accurate work on time."
                ),
                "whyAsked": "Tests teamwork, ownership, and calm problem-solving without blaming others.",
                "confidenceTip": "Focus on what action YOU took and what the positive outcome was.",
            },
            {
                "question": f"If you don't know how to do a task assigned by your manager as a {role}, what would you do?",
                "sampleAnswer": (
                    "First, I would carefully review any available instructions or notes to understand as much as I can. "
                    "Then I would politely ask specific clarifying questions to my manager or teammate so I complete it accurately the first time."
                ),
                "whyAsked": "Managers look for freshers who are coachable, honest, and proactive instead of guessing silently.",
                "confidenceTip": "Show willingness to learn and respect for accuracy.",
            },
            {
                "question": f"Why should we hire you as a fresher for this {role} opening?",
                "sampleAnswer": (
                    f"While I am a fresher, I bring a strong {degree} foundation, genuine enthusiasm for {role}, "
                    "and a disciplined attitude toward learning. I am ready to take feedback positively and work consistently."
                ),
                "whyAsked": "Evaluates your self-confidence and attitude without expecting prior corporate experience.",
                "confidenceTip": "Smile, maintain steady eye contact, and speak clearly at a natural pace.",
            },
            {
                "question": f"How would you explain a difficult topic from your {degree} studies to someone outside your field?",
                "sampleAnswer": (
                    "I start with a simple everyday example instead of technical jargon, then connect it step by step to the main idea. "
                    "Finally, I check if the listener has any questions."
                ),
                "whyAsked": f"Checks {cat.lower()} clarity, especially when working with clients or non-technical teams.",
                "confidenceTip": "Use simple, plain words — clarity is more impressive than complex vocabulary.",
            },
            {
                "question": "What are your strengths and one area you are currently working to improve?",
                "sampleAnswer": (
                    "My strengths are consistency and staying organized with checklists. "
                    "One area I am actively improving is speaking more confidently in larger groups, which I practice by preparing points beforehand."
                ),
                "whyAsked": "Checks self-awareness and honesty.",
                "confidenceTip": "Always pair your improvement area with the concrete step you are taking to improve it.",
            },
            {
                "question": f"What do you know about a typical workday of a {role}?",
                "sampleAnswer": (
                    f"From researching the {role} role, I understand it involves daily accuracy, timely reporting, collaborating with team members, "
                    "and learning company workflows steadily. I am prepared to handle routine tasks diligently while building deeper expertise."
                ),
                "whyAsked": "Checks whether you researched the role before applying.",
                "confidenceTip": "Mention 2-3 real day-to-day responsibilities from the job description.",
            },
            {
                "question": "Are you comfortable learning new software tools or working with feedback?",
                "sampleAnswer": (
                    "Yes, very comfortable. In college, I picked up new tools by watching tutorials and practicing on sample exercises. "
                    "I see feedback as the fastest way to improve my accuracy and speed."
                ),
                "whyAsked": "Freshers need high adaptability during onboarding.",
                "confidenceTip": "Share one tool or skill you learned recently on your own.",
            },
        ]

        fresh = [item for item in bank if item["question"].lower() not in exclude_set]
        if len(fresh) < 5:
            fallback_pool = [item for item in bank if item["question"].lower() in exclude_set]
            selected = (fresh + fallback_pool)[:5]
        else:
            selected = fresh[:5]
        return {
            "questions": selected,
            "aiMode": "local_fallback",
            "model": "honest-fresher-template",
        }

    def generate_hr_message(self, req: HrMessageGenerateRequest, candidate_name: str = "") -> dict[str, Any]:
        recruiter_line = f"Recruiter name: {req.recruiterName}" if req.recruiterName.strip() else "Recruiter name: Hiring Team"
        context_line = f"Additional context: {req.additionalContext}" if req.additionalContext.strip() else ""
        sender = candidate_name.strip() or "[Your Name]"

        prompt = f"""
Write a short, professional message for a fresher communicating with an HR recruiter.

Purpose: {req.purpose}
Company: {req.companyName}
Role: {req.jobTitle}
{recruiter_line}
Format: {req.messageFormat}
Sender name: {sender}
{context_line}
Language: English.

Rules:
- Keep it natural, polite, and concise.
- Do not invent facts, years of experience, or achievements the candidate does not have.
- If Format is "Email", include a short clear Subject line at the top.
- If Format is "WhatsApp / Short Message" or "LinkedIn Message", keep it brief and ready to paste.
- Return only the message text.
""".strip()

        ai_text = self._generate_text(prompt)
        if ai_text:
            return {
                "message": ai_text,
                "aiMode": "gemini",
                "model": self.settings.gemini_model,
            }

        return {
            "message": self._fallback_hr_message(req, sender),
            "aiMode": "local_fallback",
            "model": "honest-fresher-template",
        }

    def _fallback_hr_message(self, req: HrMessageGenerateRequest, sender: str) -> str:
        greeting = f"Dear {req.recruiterName.strip()}," if req.recruiterName.strip() else "Dear Hiring Team,"
        company = req.companyName.strip()
        role = req.jobTitle.strip()
        extra = f"\n\n{req.additionalContext.strip()}" if req.additionalContext.strip() else ""

        templates = {
            "Applying for a job": (
                f"Subject: Application for {role} – {sender}\n\n"
                f"{greeting}\n\n"
                f"I hope you are doing well. I am writing to express my keen interest in the {role} opening at {company}. "
                "As a fresh graduate with strong foundational skills and a willingness to learn quickly, I would be grateful for an opportunity to be considered."
                f"{extra}\n\nThank you for your time and consideration.\n\nWarm regards,\n{sender}"
            ),
            "Sending a resume": (
                f"Subject: Resume for {role} Position – {sender}\n\n"
                f"{greeting}\n\n"
                f"Please find attached my resume for the {role} role at {company}. "
                "I am a fresh graduate eager to contribute with dedication and learn from your team."
                f"{extra}\n\nLooking forward to hearing from you.\n\nBest regards,\n{sender}"
            ),
            "Asking for an application update": (
                f"Subject: Follow-up on {role} Application – {sender}\n\n"
                f"{greeting}\n\n"
                f"I hope you are having a great week. I recently applied for the {role} position at {company} and wanted to politely check if there is any update on my application status."
                f"{extra}\n\nThank you for your time.\n\nWarm regards,\n{sender}"
            ),
            "Following up after an interview": (
                f"Subject: Thank You & Follow-up – {role} Interview at {company}\n\n"
                f"{greeting}\n\n"
                f"Thank you for the opportunity to interview for the {role} role at {company}. "
                "I enjoyed learning more about the team and remain very enthusiastic about the position. Please let me know if any additional details are needed from my side."
                f"{extra}\n\nBest regards,\n{sender}"
            ),
            "Confirming an interview": (
                f"Subject: Interview Confirmation – {role} at {company}\n\n"
                f"{greeting}\n\n"
                f"Thank you for shortlisting my profile for the {role} role at {company}. "
                "I am writing to confirm my availability for the scheduled interview."
                f"{extra}\n\nLooking forward to speaking with you.\n\nWarm regards,\n{sender}"
            ),
            "Thanking an interviewer": (
                f"Subject: Thank You – {role} Interview at {company}\n\n"
                f"{greeting}\n\n"
                f"Thank you very much for taking the time to speak with me regarding the {role} position at {company}. "
                "I truly appreciate your insights about the role and would be excited to join your team."
                f"{extra}\n\nSincerely,\n{sender}"
            ),
            "Requesting an interview reschedule": (
                f"Subject: Request to Reschedule Interview – {role} at {company}\n\n"
                f"{greeting}\n\n"
                f"Thank you for inviting me to interview for the {role} role at {company}. "
                "Due to an unavoidable scheduling conflict, I kindly request if we could reschedule the interview to another convenient slot."
                f"{extra}\n\nI apologize for any inconvenience and appreciate your understanding.\n\nBest regards,\n{sender}"
            ),
            "Asking about an opportunity": (
                f"Subject: Inquiry Regarding Entry-Level {role} Opportunities – {sender}\n\n"
                f"{greeting}\n\n"
                f"I am a fresh graduate interested in starting my career as a {role}. "
                f"I admire the work {company} is doing and wanted to politely ask if there are any entry-level or trainee openings available."
                f"{extra}\n\nThank you for your time.\n\nWarm regards,\n{sender}"
            ),
            "Responding to an HR recruiter": (
                f"Subject: Re: {role} Opportunity at {company}\n\n"
                f"{greeting}\n\n"
                f"Thank you for reaching out regarding the {role} opportunity at {company}. "
                "I am very interested and would be happy to share any details or attend the next steps at your convenience."
                f"{extra}\n\nWarm regards,\n{sender}"
            ),
            "Accepting an interview invitation": (
                f"Subject: Accepting Interview Invitation – {role} at {company}\n\n"
                f"{greeting}\n\n"
                f"Thank you for the interview invitation for the {role} position at {company}. "
                "I gladly accept the invitation and will be ready at the scheduled time."
                f"{extra}\n\nBest regards,\n{sender}"
            ),
        }

        msg = templates[req.purpose]
        if req.messageFormat != "Email":
            # Strip Subject line for WhatsApp / LinkedIn brevity
            lines = msg.splitlines()
            if lines and lines[0].startswith("Subject:"):
                msg = "\n".join(lines[2:]).strip()
        return msg
