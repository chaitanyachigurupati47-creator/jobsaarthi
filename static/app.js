(() => {
  "use strict";

  const TARGET_JOB_ROLES = [
    "Accountant",
    "Junior Accountant",
    "Business Analyst",
    "Data Analyst",
    "Junior Developer",
    "Software Engineer Trainee",
    "HR Executive",
    "Recruitment Associate",
    "Sales Executive",
    "Business Development Executive",
    "Customer Support Executive",
    "Customer Success Associate",
    "Operations Executive",
    "Banking Operations Associate",
    "Marketing Executive",
    "MIS Executive",
    "Finance Associate",
    "Graduate Trainee",
    "Management Trainee"
  ];

  const AP_TELANGANA_CITIES = [
    "Vijayawada",
    "Guntur",
    "Visakhapatnam",
    "Tirupati",
    "Rajahmundry",
    "Kurnool",
    "Hyderabad",
    "Warangal",
    "Karimnagar"
  ];

  const STATUS_OPTIONS = ["Interested", "Applied", "Assessment", "Interview", "Offer", "Rejected"];

  const state = {
    token: localStorage.getItem("jobsaarthi_token") || "",
    user: null,
    dashboard: null,
    applications: [],
    resumeDrafts: [],
    interviewSessions: [],
    currentInterviewQuestions: [],
    activeResumeId: null,
    health: null,
    selectedRoles: [],
    currentScreen: "welcome",
    otpTimerId: null,
    pendingPhone: { countryCode: "+91", phoneNumber: "" }
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg) {
    const toast = $("toast");
    toast.textContent = msg;
    toast.classList.add("visible");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => toast.classList.remove("visible"), 2600);
  }

  function showError(boxId, msg) {
    const box = $(boxId);
    if (!box) return;
    if (!msg) {
      box.textContent = "";
      box.classList.remove("visible");
      return;
    }
    box.textContent = msg;
    box.classList.add("visible");
  }

  async function api(path, options = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (state.token) {
      headers["Authorization"] = `Bearer ${state.token}`;
    }
    const res = await fetch(path, {
      ...options,
      headers,
      credentials: "same-origin"
    });
    const text = await res.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      if (res.status === 401 && path !== "/api/auth/verify-otp") {
        clearSession();
        navigate("login");
      }
      throw new Error(data.detail || "Something went wrong. Please try again.");
    }
    return data;
  }

  function clearSession() {
    state.token = "";
    state.user = null;
    state.dashboard = null;
    state.applications = [];
    state.resumeDrafts = [];
    state.interviewSessions = [];
    localStorage.removeItem("jobsaarthi_token");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function statusBadgeClass(status) {
    switch (status) {
      case "Offer":
        return "badge-green";
      case "Interview":
        return "badge-blue";
      case "Assessment":
        return "badge-amber";
      case "Rejected":
        return "badge-red";
      default:
        return "badge-gray";
    }
  }

  async function copyText(text, label = "Copied") {
    if (!text || !text.trim()) {
      showToast("Nothing to copy yet.");
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      showToast(`${label} copied to clipboard!`);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      showToast(`${label} copied to clipboard!`);
    }
  }

  function navigate(screenName) {
    state.currentScreen = screenName;
    document.querySelectorAll(".screen").forEach((el) => el.classList.remove("active"));
    const target = $(`screen-${screenName}`);
    if (target) target.classList.add("active");

    const topBar = $("top-bar");
    const bottomNav = $("bottom-nav");
    const container = $("screen-container");
    const backBtn = $("btn-top-back");
    const profileBtn = $("btn-top-profile");
    const titleEl = $("top-bar-title");

    const isPublic = screenName === "welcome" || screenName === "login";
    const isSetup = screenName === "profile";

    if (screenName === "welcome") {
      topBar.classList.add("hidden");
    } else {
      topBar.classList.remove("hidden");
    }

    if (isPublic || isSetup) {
      bottomNav.classList.remove("visible");
      container.classList.add("no-nav");
    } else {
      bottomNav.classList.add("visible");
      container.classList.remove("no-nav");
    }

    backBtn.classList.toggle("hidden", screenName === "welcome" || screenName === "dashboard");
    profileBtn.classList.toggle("hidden", isPublic || isSetup || screenName === "settings");

    const titles = {
      login: "Phone Login",
      profile: "Profile Setup",
      dashboard: "JobSaarthi",
      resume: "AI Resume Builder",
      tracker: "Application Tracker",
      interview: "Interview Prep",
      hr: "HR Message Writer",
      settings: "Profile & Settings"
    };
    titleEl.textContent = titles[screenName] || "JobSaarthi";

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.nav === screenName);
    });

    if (screenName === "dashboard") refreshDashboard();
    if (screenName === "tracker") loadApplications();
    if (screenName === "resume") prefillResumeAndLoadDrafts();
    if (screenName === "interview") prefillInterviewAndLoadSessions();
    if (screenName === "hr") prefillHrScreen();
    if (screenName === "settings") renderSettings();

    window.scrollTo({ top: 0, behavior: "instant" });
  }

  // --- Screen 2: Auth & OTP ---
  function startOtpCooldown(seconds) {
    clearInterval(state.otpTimerId);
    const btn = $("btn-resend-otp");
    let remaining = seconds;
    btn.disabled = true;
    btn.textContent = `Resend OTP (${remaining}s)`;
    state.otpTimerId = setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        clearInterval(state.otpTimerId);
        btn.disabled = false;
        btn.textContent = "Resend OTP";
      } else {
        btn.textContent = `Resend OTP (${remaining}s)`;
      }
    }, 1000);
  }

  async function handleSendOtp() {
    showError("login-error", "");
    const countryCode = $("login-country-code").value;
    const phoneNumber = $("login-phone").value.trim();
    if (!phoneNumber) {
      showError("login-error", "Please enter your mobile number.");
      return;
    }

    const btn = $("btn-send-otp");
    btn.disabled = true;
    btn.textContent = "Sending...";
    try {
      const data = await api("/api/auth/send-otp", {
        method: "POST",
        body: JSON.stringify({ countryCode, phoneNumber })
      });
      state.pendingPhone = { countryCode, phoneNumber };
      $("otp-phone-label").textContent = data.phoneNumber;
      $("login-step-phone").classList.add("hidden");
      $("login-step-otp").classList.remove("hidden");

      if (data.devOtpNotice) {
        $("dev-otp-code").textContent = data.devOtpNotice;
        $("dev-otp-banner").classList.remove("hidden");
      } else {
        $("dev-otp-banner").classList.add("hidden");
      }

      $("login-otp").value = "";
      $("login-otp").focus();
      startOtpCooldown(data.resendCooldownSeconds || 60);
      showToast("OTP generated!");
    } catch (err) {
      showError("login-error", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Send OTP";
    }
  }

  async function handleVerifyOtp() {
    showError("login-error", "");
    const otp = $("login-otp").value.trim();
    if (otp.length !== 6) {
      showError("login-error", "Please enter the 6-digit OTP.");
      return;
    }
    const btn = $("btn-verify-otp");
    btn.disabled = true;
    btn.textContent = "Verifying...";
    try {
      const data = await api("/api/auth/verify-otp", {
        method: "POST",
        body: JSON.stringify({
          countryCode: state.pendingPhone.countryCode,
          phoneNumber: state.pendingPhone.phoneNumber,
          otp
        })
      });
      state.token = data.token;
      state.user = data.user;
      localStorage.setItem("jobsaarthi_token", data.token);
      clearInterval(state.otpTimerId);

      if (data.isNewUser) {
        populateProfileForm(data.user);
        navigate("profile");
      } else {
        navigate("dashboard");
      }
      showToast("Verified successfully!");
    } catch (err) {
      showError("login-error", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Verify OTP";
    }
  }

  // --- Screen 3: Profile Setup ---
  function renderRoleChips() {
    const container = $("prof-role-chips");
    const allRoles = [...TARGET_JOB_ROLES];
    state.selectedRoles.forEach((r) => {
      if (!allRoles.some((x) => x.toLowerCase() === r.toLowerCase())) {
        allRoles.push(r);
      }
    });
    container.innerHTML = allRoles
      .map((role) => {
        const selected = state.selectedRoles.some((x) => x.toLowerCase() === role.toLowerCase());
        return `<button type="button" class="chip ${selected ? "selected" : ""}" data-role="${escapeHtml(role)}">${escapeHtml(role)}</button>`;
      })
      .join("");

    container.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const role = chip.dataset.role;
        const idx = state.selectedRoles.findIndex((x) => x.toLowerCase() === role.toLowerCase());
        if (idx >= 0) {
          state.selectedRoles.splice(idx, 1);
        } else {
          state.selectedRoles.push(role);
        }
        renderRoleChips();
      });
    });
  }

  function populateProfileForm(user) {
    if (!user) return;
    $("prof-full-name").value = user.fullName || "";
    $("prof-email").value = user.email || "";
    $("prof-degree").value = user.degree || "";
    $("prof-grad-year").value = user.graduationYear || "";
    $("prof-specialisation").value = user.specialisation || "";
    $("prof-college").value = user.collegeName || "";

    const city = user.city || "Hyderabad";
    if (AP_TELANGANA_CITIES.includes(city)) {
      $("prof-city-select").value = city;
      $("prof-city-custom-wrap").classList.add("hidden");
      $("prof-city-custom").value = "";
    } else if (city) {
      $("prof-city-select").value = "Other";
      $("prof-city-custom-wrap").classList.remove("hidden");
      $("prof-city-custom").value = city;
    }

    state.selectedRoles = Array.isArray(user.preferredJobRoles) ? [...user.preferredJobRoles] : [];
    renderRoleChips();

    $("prof-skills").value = Array.isArray(user.skills) ? user.skills.join(", ") : "";
    $("prof-projects").value = user.projects || "";
    $("prof-internships").value = user.internships || "";
    $("prof-language").value = user.preferredLanguage || "English";
  }

  async function handleSaveProfile(e) {
    e.preventDefault();
    showError("profile-error", "");

    const cityChoice = $("prof-city-select").value;
    const city = cityChoice === "Other" ? $("prof-city-custom").value.trim() : cityChoice;
    if (!city) {
      showError("profile-error", "Please enter your current city.");
      return;
    }

    const skills = $("prof-skills")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const payload = {
      fullName: $("prof-full-name").value.trim(),
      email: $("prof-email").value.trim(),
      degree: $("prof-degree").value,
      specialisation: $("prof-specialisation").value.trim(),
      collegeName: $("prof-college").value.trim(),
      graduationYear: $("prof-grad-year").value.trim(),
      city,
      preferredJobRoles: state.selectedRoles,
      skills,
      projects: $("prof-projects").value.trim(),
      internships: $("prof-internships").value.trim(),
      preferredLanguage: "English"
    };

    const btn = $("btn-save-profile");
    btn.disabled = true;
    btn.textContent = "Saving...";
    try {
      const data = await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify(payload)
      });
      state.user = data.user;
      state.dashboard = data.dashboard;
      showToast("Profile saved!");
      navigate("dashboard");
    } catch (err) {
      showError("profile-error", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Save Profile";
    }
  }

  // --- Screen 4: Home Dashboard ---
  async function refreshDashboard() {
    try {
      const [meData, healthData] = await Promise.all([api("/api/me"), api("/api/health")]);
      state.user = meData.user;
      state.dashboard = meData.dashboard;
      state.health = healthData;

      const d = state.dashboard;
      $("dash-greeting").textContent = `Hello, ${d.firstName}!`;
      $("stat-resume-pct").textContent = `${d.resumeCompletion}%`;
      $("stat-resume-bar").style.width = `${d.resumeCompletion}%`;
      $("stat-total-apps").textContent = String(d.totalApplications);
      $("stat-interviews").textContent = String(d.upcomingInterviewsCount);
      $("stat-followups").textContent = String(d.followUpsDueCount);

      $("dash-ai-notice").classList.toggle("hidden", Boolean(healthData.aiConfigured));

      const reminders = [];
      (d.followUpsDue || []).forEach((item) => {
        reminders.push({
          type: "Follow-up Due",
          badge: "badge-amber",
          text: `${item.companyName} — ${item.jobTitle} (Due: ${item.followUpDate})`,
          item
        });
      });
      (d.upcomingInterviews || []).forEach((item) => {
        reminders.push({
          type: "Interview Stage",
          badge: "badge-blue",
          text: `${item.companyName} — ${item.jobTitle}`,
          item
        });
      });
      (d.upcomingFollowUps || []).forEach((item) => {
        reminders.push({
          type: "Upcoming Follow-up",
          badge: "badge-gray",
          text: `${item.companyName} — ${item.jobTitle} (${item.followUpDate})`,
          item
        });
      });

      const remCard = $("dash-reminders-card");
      const remList = $("dash-reminders-list");
      if (reminders.length > 0) {
        remCard.classList.remove("hidden");
        remList.innerHTML = reminders
          .slice(0, 5)
          .map(
            (r) => `
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:8px 0; border-bottom:1px solid #f1f5f9;">
              <div>
                <span class="badge ${r.badge}">${escapeHtml(r.type)}</span>
                <div class="small" style="margin-top:4px; font-weight:600;">${escapeHtml(r.text)}</div>
              </div>
              <button class="icon-btn" type="button" data-hr-company="${escapeHtml(r.item.companyName)}" data-hr-role="${escapeHtml(r.item.jobTitle)}" data-hr-recruiter="${escapeHtml(r.item.recruiterName || "")}">Follow Up</button>
            </div>`
          )
          .join("");
        remList.querySelectorAll("[data-hr-company]").forEach((btn) => {
          btn.addEventListener("click", () => {
            openHrFromApplication(btn.dataset.hrCompany, btn.dataset.hrRole, btn.dataset.hrRecruiter);
          });
        });
      } else {
        remCard.classList.add("hidden");
      }

      const recentEl = $("dash-recent-apps");
      if (!d.recentApplications || d.recentApplications.length === 0) {
        recentEl.innerHTML =
          '<p class="muted small">No applications tracked yet. Tap Application Tracker to add your first one!</p>';
      } else {
        recentEl.innerHTML = d.recentApplications
          .map(
            (a) => `
            <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 0; border-bottom:1px solid #f1f5f9;">
              <div>
                <div style="font-weight:700; color:var(--navy);">${escapeHtml(a.companyName)}</div>
                <div class="small muted">${escapeHtml(a.jobTitle)} · ${escapeHtml(a.appliedDate)}</div>
              </div>
              <span class="badge ${statusBadgeClass(a.status)}">${escapeHtml(a.status)}</span>
            </div>`
          )
          .join("");
      }
    } catch (err) {
      showToast(err.message);
    }
  }

  // --- Screen 5: AI Resume Builder ---
  function buildEducationLineFromInputs() {
    const rawDeg = $("res-degree").value.trim();
    const spec = $("res-specialisation").value.trim();
    const college = $("res-college").value.trim();
    const year = $("res-grad-year").value.trim();
    const degPart = rawDeg.toLowerCase() === "other" ? spec : [rawDeg, spec].filter(Boolean).join(" — ");
    return [degPart, college, year ? `Graduating ${year}` : ""].filter(Boolean).join(" | ");
  }

  function buildBasicResumeLocally() {
    const role = $("res-target-role").value.trim() || "Graduate Trainee";
    const rawDeg = $("res-degree").value.trim();
    const spec = $("res-specialisation").value.trim();
    const year = $("res-grad-year").value.trim();
    const skillsRaw = $("res-skills-input").value.trim();
    const projectsRaw = $("res-projects-input").value.trim();
    const internshipsRaw = $("res-internships-input").value.trim();

    let degPhrase = "Graduate";
    if (rawDeg && rawDeg.toLowerCase() !== "other") {
      degPhrase = spec ? `${rawDeg} (${spec}) fresher` : `${rawDeg} fresher`;
    } else if (spec) {
      degPhrase = `${spec} graduate`;
    }

    const yearStr = year ? `, graduating ${year}` : "";
    const skillsArr = skillsRaw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const summaryParts = [
      `Motivated ${degPhrase}${yearStr} seeking an entry-level ${role} opportunity.`
    ];
    if (skillsArr.length) {
      summaryParts.push(`Equipped with foundational skills in ${skillsArr.slice(0, 6).join(", ")}.`);
    }
    summaryParts.push(
      projectsRaw
        ? "Demonstrated hands-on learning through academic project work and eager to contribute in a collaborative team."
        : "Quick learner with strong academic grounding, eager to contribute accurately and grow on the job."
    );

    $("res-out-summary").value = summaryParts.join(" ");
    $("res-out-education").value = buildEducationLineFromInputs();
    $("res-out-skills").value = skillsArr.join(", ");
    $("res-out-projects").value = projectsRaw
      ? projectsRaw
          .split(/\r?\n/)
          .map((l) => l.trim().replace(/^[•\-*]\s*/, ""))
          .filter(Boolean)
          .map((l) => `• ${l}`)
          .join("\n")
      : "";
    $("res-out-experience").value = internshipsRaw
      ? internshipsRaw
          .split(/\r?\n/)
          .map((l) => l.trim().replace(/^[•\-*]\s*/, ""))
          .filter(Boolean)
          .map((l) => `• ${l}`)
          .join("\n")
      : "";
    $("res-out-certifications").value = $("res-certifications-input").value.trim();
    $("res-out-achievements").value = $("res-achievements-input").value.trim();
    $("res-out-extra").value = $("res-extra-input").value.trim();
    $("resume-ai-badge").textContent = "Basic Resume";
    renderLiveResumePreview();
  }

  function getResumeExportPayload() {
    return {
      fullName: $("res-full-name").value.trim() || state.user?.fullName || "Candidate Name",
      phoneNumber: $("res-phone").value.trim() || state.user?.phoneNumber || "",
      email: $("res-email").value.trim() || state.user?.email || "",
      city: $("res-city").value.trim() || state.user?.city || "",
      targetRole: $("res-target-role").value.trim(),
      professionalSummary: $("res-out-summary").value.trim(),
      education: $("res-out-education").value.trim() || buildEducationLineFromInputs(),
      skills: $("res-out-skills").value.trim() || $("res-skills-input").value.trim(),
      projects: $("res-out-projects").value.trim() || $("res-projects-input").value.trim(),
      experience: $("res-out-experience").value.trim() || $("res-internships-input").value.trim(),
      certifications: $("res-out-certifications").value.trim() || $("res-certifications-input").value.trim(),
      achievements: $("res-out-achievements").value.trim() || $("res-achievements-input").value.trim(),
      extracurriculars: $("res-out-extra").value.trim() || $("res-extra-input").value.trim()
    };
  }

  function renderLiveResumePreview() {
    const p = getResumeExportPayload();
    const contactLine = [p.phoneNumber, p.email, p.city].filter(Boolean).join(" | ");
    const sec = (title, body) =>
      body && body.trim()
        ? `<div class="resume-paper-section">
             <div class="resume-paper-heading">${escapeHtml(title)}</div>
             <div class="resume-paper-body">${escapeHtml(body)}</div>
           </div>`
        : "";

    $("resume-live-preview").innerHTML = `
      <div class="resume-paper-name">${escapeHtml(p.fullName.toUpperCase())}</div>
      ${p.targetRole ? `<div class="resume-paper-role">${escapeHtml(p.targetRole)}</div>` : ""}
      ${contactLine ? `<div class="resume-paper-contact">${escapeHtml(contactLine)}</div>` : ""}
      ${sec("PROFESSIONAL SUMMARY", p.professionalSummary)}
      ${sec("EDUCATION", p.education)}
      ${sec("SKILLS", p.skills)}
      ${sec("PROJECTS", p.projects)}
      ${sec("INTERNSHIPS / EXPERIENCE", p.experience)}
      ${sec("CERTIFICATIONS", p.certifications)}
      ${sec("ACHIEVEMENTS", p.achievements)}
      ${sec("EXTRACURRICULAR ACTIVITIES", p.extracurriculars)}
    `;
  }

  async function prefillResumeAndLoadDrafts() {
    const u = state.user;
    if (u) {
      if (!$("res-full-name").value) $("res-full-name").value = u.fullName || "";
      if (!$("res-phone").value) $("res-phone").value = u.phoneNumber || "";
      if (!$("res-email").value) $("res-email").value = u.email || "";
      if (!$("res-city").value) $("res-city").value = u.city || "";
      if (!$("res-target-role").value && u.preferredJobRoles?.length) {
        $("res-target-role").value = u.preferredJobRoles[0];
      }
      if (!$("res-degree").value) $("res-degree").value = u.degree || "";
      if (!$("res-grad-year").value) $("res-grad-year").value = u.graduationYear || "";
      if (!$("res-specialisation").value) $("res-specialisation").value = u.specialisation || "";
      if (!$("res-college").value) $("res-college").value = u.collegeName || "";
      if (!$("res-skills-input").value && u.skills?.length) {
        $("res-skills-input").value = u.skills.join(", ");
      }
      if (!$("res-projects-input").value) $("res-projects-input").value = u.projects || "";
      if (!$("res-internships-input").value) $("res-internships-input").value = u.internships || "";
    }
    await loadResumeDrafts();

    // Auto-populate the latest draft or build with AI so it's immediately polished & ready to download
    const hasOutput =
      $("res-out-summary").value.trim() ||
      $("res-out-skills").value.trim() ||
      $("res-out-projects").value.trim();

    if (!hasOutput) {
      if (state.resumeDrafts.length > 0) {
        loadDraftIntoEditor(state.resumeDrafts[0], false);
        const draftSum = $("res-out-summary").value;
        const draftEdu = $("res-out-education").value;
        // If an older unpolished draft has "Other (" or "Other ·", auto-upgrade it via AI
        if (draftSum.includes("Other (") || draftEdu.startsWith("Other ")) {
          await handleGenerateResume(true);
        }
      } else {
        buildBasicResumeLocally();
        if (state.health?.aiConfigured) {
          await handleGenerateResume(true);
        }
      }
    } else {
      renderLiveResumePreview();
    }
  }

  function loadDraftIntoEditor(draft, notify = true) {
    state.activeResumeId = draft.resumeId;
    $("res-target-role").value = draft.targetRole || "";
    $("res-out-summary").value = draft.professionalSummary || "";
    $("res-out-education").value = draft.education || buildEducationLineFromInputs();
    $("res-out-skills").value = draft.skills || "";
    $("res-out-projects").value = draft.projects || "";
    $("res-out-experience").value = draft.experience || "";
    $("res-out-certifications").value = draft.certifications || "";
    $("res-out-achievements").value = draft.achievements || "";
    $("res-out-extra").value = draft.extracurriculars || "";
    if (!$("res-certifications-input").value && draft.certifications) {
      $("res-certifications-input").value = draft.certifications;
    }
    if (!$("res-achievements-input").value && draft.achievements) {
      $("res-achievements-input").value = draft.achievements;
    }
    if (!$("res-extra-input").value && draft.extracurriculars) {
      $("res-extra-input").value = draft.extracurriculars;
    }
    if (!$("res-skills-input").value && draft.skills) $("res-skills-input").value = draft.skills;
    if (!$("res-projects-input").value && draft.projects) $("res-projects-input").value = draft.projects;
    if (!$("res-internships-input").value && draft.experience) $("res-internships-input").value = draft.experience;
    $("resume-ai-badge").textContent = "Saved Draft";
    renderLiveResumePreview();
    if (notify) showToast("Resume draft loaded.");
  }

  async function loadResumeDrafts() {
    try {
      const data = await api("/api/resume/drafts");
      state.resumeDrafts = data.drafts || [];
      const el = $("resume-drafts-list");
      if (!state.resumeDrafts.length) {
        el.innerHTML = '<p class="muted small">No saved drafts yet.</p>';
        return;
      }
      el.innerHTML = state.resumeDrafts
        .map(
          (d) => `
          <div class="app-item">
            <div class="app-item-header">
              <div>
                <div style="font-weight:700; color:var(--navy);">${escapeHtml(d.targetRole)}</div>
                <div class="small muted">Updated ${escapeHtml(d.updatedAt.slice(0, 10))}</div>
              </div>
              <div class="btn-row">
                <button class="icon-btn" type="button" data-load-draft="${escapeHtml(d.resumeId)}">Load</button>
                <button class="icon-btn" type="button" data-del-draft="${escapeHtml(d.resumeId)}" style="color:var(--red);">Delete</button>
              </div>
            </div>
            <div class="small">${escapeHtml((d.professionalSummary || "").slice(0, 120))}...</div>
          </div>`
        )
        .join("");

      el.querySelectorAll("[data-load-draft]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const draft = state.resumeDrafts.find((x) => x.resumeId === btn.dataset.loadDraft);
          if (draft) loadDraftIntoEditor(draft, true);
        });
      });

      el.querySelectorAll("[data-del-draft]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/resume/drafts/${btn.dataset.delDraft}`, { method: "DELETE" });
            if (state.activeResumeId === btn.dataset.delDraft) state.activeResumeId = null;
            showToast("Draft deleted.");
            await loadResumeDrafts();
          } catch (err) {
            showToast(err.message);
          }
        });
      });
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleGenerateResume(silent = false) {
    showError("resume-error", "");
    const targetRole = $("res-target-role").value.trim();
    if (!targetRole) {
      if (!silent) showError("resume-error", "Please enter a target job role.");
      return;
    }
    const btn = $("btn-generate-resume");
    const topBtn = $("btn-ai-upgrade-top");
    btn.disabled = true;
    topBtn.disabled = true;
    btn.textContent = "Polishing with AI...";
    topBtn.textContent = "✨ Building with Gemini AI...";
    try {
      const data = await api("/api/resume/generate", {
        method: "POST",
        body: JSON.stringify({
          targetRole,
          degree: $("res-degree").value.trim(),
          specialisation: $("res-specialisation").value.trim(),
          collegeName: $("res-college").value.trim(),
          graduationYear: $("res-grad-year").value.trim(),
          skills: $("res-skills-input").value.trim(),
          projects: $("res-projects-input").value.trim(),
          internships: $("res-internships-input").value.trim(),
          certifications: $("res-certifications-input").value.trim(),
          achievements: $("res-achievements-input").value.trim(),
          extracurriculars: $("res-extra-input").value.trim(),
          customRequirements: $("res-custom-requirements").value.trim()
        })
      });
      $("res-out-summary").value = data.professionalSummary || "";
      $("res-out-education").value = data.educationSection || buildEducationLineFromInputs();
      $("res-out-skills").value = data.skillsSection || "";
      $("res-out-projects").value = data.projectBullets || "";
      $("res-out-experience").value = data.experienceBullets || "";
      $("res-out-certifications").value = data.certificationsSection || $("res-certifications-input").value.trim();
      $("res-out-achievements").value = data.achievementsSection || $("res-achievements-input").value.trim();
      $("res-out-extra").value = data.extracurricularsSection || $("res-extra-input").value.trim();

      const badge = $("resume-ai-badge");
      badge.textContent = data.aiMode === "gemini" ? "Gemini AI Polished" : "Basic Template";

      if (data.atsTips?.length) {
        const tipsEl = $("res-ats-tips");
        tipsEl.classList.remove("hidden");
        tipsEl.innerHTML = `<strong>ATS Tips:</strong><ul style="margin:6px 0 0; padding-left:18px;">${data.atsTips
          .map((t) => `<li>${escapeHtml(t)}</li>`)
          .join("")}</ul>`;
      }
      renderLiveResumePreview();
      if (!silent) showToast("Resume polished with AI!");
    } catch (err) {
      if (!silent) showError("resume-error", err.message);
    } finally {
      btn.disabled = false;
      topBtn.disabled = false;
      btn.textContent = "Refine & Tailor Resume with AI";
      topBtn.textContent = "✨ Build & Polish Resume with Gemini AI";
    }
  }

  async function handleSaveResumeDraft() {
    showError("resume-error", "");
    const targetRole = $("res-target-role").value.trim();
    if (!targetRole) {
      showError("resume-error", "Please enter a target job role before saving.");
      return;
    }

    try {
      const res = await api("/api/resume/drafts", {
        method: "POST",
        body: JSON.stringify({
          resumeId: state.activeResumeId,
          targetRole,
          professionalSummary: $("res-out-summary").value.trim(),
          education: $("res-out-education").value.trim() || buildEducationLineFromInputs(),
          skills: $("res-out-skills").value.trim() || $("res-skills-input").value.trim(),
          projects: $("res-out-projects").value.trim() || $("res-projects-input").value.trim(),
          experience: $("res-out-experience").value.trim() || $("res-internships-input").value.trim(),
          certifications: $("res-out-certifications").value.trim() || $("res-certifications-input").value.trim(),
          achievements: $("res-out-achievements").value.trim() || $("res-achievements-input").value.trim(),
          extracurriculars: $("res-out-extra").value.trim() || $("res-extra-input").value.trim()
        })
      });
      state.activeResumeId = res.draft.resumeId;
      showToast("Resume draft saved!");
      await loadResumeDrafts();
    } catch (err) {
      showError("resume-error", err.message);
    }
  }

  async function downloadResumeFile(format) {
    showError("resume-error", "");
    const payload = getResumeExportPayload();
    const btn = format === "pdf" ? $("btn-download-pdf") : $("btn-download-docx");
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Preparing...";
    try {
      const headers = { "Content-Type": "application/json" };
      if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
      const res = await fetch(`/api/resume/export/${format}`, {
        method: "POST",
        headers,
        credentials: "same-origin",
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        const msg = await res.text();
        throw new Error(msg || `Could not export ${format.toUpperCase()}.`);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const safeName = (payload.fullName || "JobSaarthi").replace(/[^A-Za-z0-9_-]+/g, "_");
      a.href = url;
      a.download = `${safeName}_Resume.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`${format.toUpperCase()} downloaded!`);
    } catch (err) {
      showError("resume-error", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  }

  function handleCopyFullResume() {
    const p = getResumeExportPayload();
    const contact = [p.phoneNumber, p.email, p.city].filter(Boolean).join(" | ");
    const sections = [
      p.fullName.toUpperCase(),
      contact,
      p.targetRole ? `Target Role: ${p.targetRole}` : "",
      "",
      "PROFESSIONAL SUMMARY",
      p.professionalSummary,
      "",
      "EDUCATION",
      p.education,
      "",
      "SKILLS",
      p.skills
    ];
    if (p.projects) sections.push("", "PROJECTS", p.projects);
    if (p.experience) sections.push("", "INTERNSHIPS / EXPERIENCE", p.experience);
    if (p.certifications) sections.push("", "CERTIFICATIONS", p.certifications);
    if (p.achievements) sections.push("", "ACHIEVEMENTS", p.achievements);
    if (p.extracurriculars) sections.push("", "EXTRACURRICULAR ACTIVITIES", p.extracurriculars);
    copyText(sections.join("\n").trim(), "Full ATS Resume");
  }

  // --- Screen 6: Job Application Tracker ---
  async function loadApplications() {
    const q = $("tracker-search").value.trim();
    const statusFilter = $("tracker-status-filter").value;
    const sortVal = $("tracker-sort").value;
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (statusFilter) params.set("status", statusFilter);
    if (sortVal === "followup") {
      params.set("followUpOnly", "true");
    } else {
      params.set("sort", sortVal);
    }

    try {
      const data = await api(`/api/applications?${params.toString()}`);
      state.applications = data.applications || [];
      renderApplications();
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderApplications() {
    const listEl = $("tracker-list");
    if (!state.applications.length) {
      listEl.innerHTML =
        '<div class="card"><p class="muted" style="margin:0;">No job applications match your current filter. Tap <strong>+ Add Job</strong> to track one!</p></div>';
      return;
    }
    listEl.innerHTML = state.applications
      .map((a) => {
        const statusOpts = STATUS_OPTIONS.map(
          (s) => `<option value="${s}" ${a.status === s ? "selected" : ""}>${s}</option>`
        ).join("");
        return `
          <div class="app-item">
            <div class="app-item-header">
              <div>
                <div style="font-weight:800; color:var(--navy); font-size:15.5px;">${escapeHtml(a.companyName)}</div>
                <div style="font-weight:600;">${escapeHtml(a.jobTitle)}</div>
                <div class="small muted">
                  ${a.location ? `${escapeHtml(a.location)} · ` : ""}Applied: ${escapeHtml(a.appliedDate)}
                </div>
              </div>
              <span class="badge ${statusBadgeClass(a.status)}">${escapeHtml(a.status)}</span>
            </div>
            ${
              a.followUpDate
                ? `<div class="small" style="color:var(--amber); font-weight:600; margin-bottom:6px;">Follow-up date: ${escapeHtml(a.followUpDate)}</div>`
                : ""
            }
            ${
              a.recruiterName || a.recruiterContact
                ? `<div class="small muted" style="margin-bottom:6px;">Recruiter: ${escapeHtml(a.recruiterName || "")} ${escapeHtml(a.recruiterContact || "")}</div>`
                : ""
            }
            ${a.notes ? `<div class="small" style="margin-bottom:8px;">${escapeHtml(a.notes)}</div>` : ""}
            <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center; margin-top:8px;">
              <select class="icon-btn" data-quick-status="${escapeHtml(a.applicationId)}" aria-label="Update status">${statusOpts}</select>
              <button class="icon-btn" type="button" data-edit-app="${escapeHtml(a.applicationId)}">Edit</button>
              <button class="icon-btn" type="button" data-hr-app="${escapeHtml(a.applicationId)}">HR Message</button>
              ${
                a.jobLink
                  ? `<a class="icon-btn" href="${escapeHtml(a.jobLink)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">Link ↗</a>`
                  : ""
              }
              <button class="icon-btn" type="button" data-del-app="${escapeHtml(a.applicationId)}" style="color:var(--red);">Delete</button>
            </div>
          </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-quick-status]").forEach((sel) => {
      sel.addEventListener("change", async () => {
        try {
          await api(`/api/applications/${sel.dataset.quickStatus}/status`, {
            method: "PATCH",
            body: JSON.stringify({ status: sel.value })
          });
          showToast(`Status updated to ${sel.value}`);
          await loadApplications();
        } catch (err) {
          showToast(err.message);
        }
      });
    });

    listEl.querySelectorAll("[data-edit-app]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = state.applications.find((x) => x.applicationId === btn.dataset.editApp);
        if (item) openAppModal(item);
      });
    });

    listEl.querySelectorAll("[data-hr-app]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = state.applications.find((x) => x.applicationId === btn.dataset.hrApp);
        if (item) openHrFromApplication(item.companyName, item.jobTitle, item.recruiterName || "");
      });
    });

    listEl.querySelectorAll("[data-del-app]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/applications/${btn.dataset.delApp}`, { method: "DELETE" });
          showToast("Application deleted.");
          await loadApplications();
        } catch (err) {
          showToast(err.message);
        }
      });
    });
  }

  function openAppModal(existing = null) {
    showError("app-modal-error", "");
    const today = new Date().toISOString().slice(0, 10);
    $("app-modal-title").textContent = existing ? "Edit Job Application" : "Add Job Application";
    $("app-id").value = existing ? existing.applicationId : "";
    $("app-company").value = existing ? existing.companyName : "";
    $("app-title").value = existing ? existing.jobTitle : "";
    $("app-location").value = existing ? existing.location || "" : "";
    $("app-status").value = existing ? existing.status : "Applied";
    $("app-applied-date").value = existing ? existing.appliedDate : today;
    $("app-followup-date").value = existing ? existing.followUpDate || "" : "";
    $("app-link").value = existing ? existing.jobLink || "" : "";
    $("app-recruiter-name").value = existing ? existing.recruiterName || "" : "";
    $("app-recruiter-contact").value = existing ? existing.recruiterContact || "" : "";
    $("app-notes").value = existing ? existing.notes || "" : "";
    $("app-modal").classList.add("visible");
  }

  async function handleSaveApplication(e) {
    e.preventDefault();
    showError("app-modal-error", "");
    const appId = $("app-id").value.trim();
    const payload = {
      companyName: $("app-company").value.trim(),
      jobTitle: $("app-title").value.trim(),
      location: $("app-location").value.trim(),
      status: $("app-status").value,
      appliedDate: $("app-applied-date").value,
      followUpDate: $("app-followup-date").value,
      jobLink: $("app-link").value.trim(),
      recruiterName: $("app-recruiter-name").value.trim(),
      recruiterContact: $("app-recruiter-contact").value.trim(),
      notes: $("app-notes").value.trim()
    };

    const btn = $("btn-save-application");
    btn.disabled = true;
    try {
      if (appId) {
        await api(`/api/applications/${appId}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Application updated!");
      } else {
        await api("/api/applications", { method: "POST", body: JSON.stringify(payload) });
        showToast("Application added!");
      }
      $("app-modal").classList.remove("visible");
      await loadApplications();
    } catch (err) {
      showError("app-modal-error", err.message);
    } finally {
      btn.disabled = false;
    }
  }

  // --- Screen 7: AI Interview Prep ---
  async function prefillInterviewAndLoadSessions() {
    if (state.user) {
      if (!$("int-role").value && state.user.preferredJobRoles?.length) {
        $("int-role").value = state.user.preferredJobRoles[0];
      }
      if (!$("int-degree").value) {
        $("int-degree").value = state.user.degree || "";
      }
    }
    await loadInterviewSessions();
  }

  function renderInterviewQuestions(questions) {
    const wrap = $("interview-results-wrap");
    const list = $("interview-questions-list");
    if (!questions || !questions.length) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    list.innerHTML = questions
      .map(
        (q, i) => `
        <div class="qa-card">
          <div style="font-weight:800; color:var(--navy);">Q${i + 1}. ${escapeHtml(q.question)}</div>
          <div class="qa-label">Sample Fresher Answer</div>
          <div class="small">${escapeHtml(q.sampleAnswer)}</div>
          <div class="qa-label">Why Interviewers Ask This</div>
          <div class="small muted">${escapeHtml(q.whyAsked)}</div>
          <div class="qa-label">Confidence Tip</div>
          <div class="small" style="color:var(--green); font-weight:600;">${escapeHtml(q.confidenceTip)}</div>
        </div>`
      )
      .join("");
  }

  async function generateInterviewQuestions(append = false) {
    showError("interview-error", "");
    const targetRole = $("int-role").value.trim();
    const degree = $("int-degree").value.trim();
    if (!targetRole || !degree) {
      showError("interview-error", "Please enter both Target Job Role and Degree.");
      return;
    }
    const btn = append ? $("btn-more-interview") : $("btn-generate-interview");
    const originalText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Generating...";
    try {
      const excludeQuestions = append
        ? state.currentInterviewQuestions.map((x) => x.question)
        : [];
      const data = await api("/api/interview/generate", {
        method: "POST",
        body: JSON.stringify({
          targetRole,
          degree,
          difficulty: $("int-difficulty").value,
          questionCategory: $("int-category").value,
          excludeQuestions
        })
      });
      const incoming = data.questions || [];
      state.currentInterviewQuestions = append
        ? [...state.currentInterviewQuestions, ...incoming]
        : incoming;
      renderInterviewQuestions(state.currentInterviewQuestions);
      showToast("Interview questions ready!");
    } catch (err) {
      showError("interview-error", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = originalText;
    }
  }

  async function saveInterviewSession() {
    if (!state.currentInterviewQuestions.length) return;
    try {
      await api("/api/interview/sessions", {
        method: "POST",
        body: JSON.stringify({
          targetRole: $("int-role").value.trim(),
          degree: $("int-degree").value.trim(),
          difficulty: $("int-difficulty").value,
          questionCategory: $("int-category").value,
          questions: state.currentInterviewQuestions
        })
      });
      showToast("Interview session saved!");
      await loadInterviewSessions();
    } catch (err) {
      showToast(err.message);
    }
  }

  async function loadInterviewSessions() {
    try {
      const data = await api("/api/interview/sessions");
      state.interviewSessions = data.sessions || [];
      const el = $("interview-sessions-list");
      if (!state.interviewSessions.length) {
        el.innerHTML = '<p class="muted small">No saved interview sessions yet.</p>';
        return;
      }
      el.innerHTML = state.interviewSessions
        .map(
          (s) => `
          <div class="app-item">
            <div class="app-item-header">
              <div>
                <div style="font-weight:700; color:var(--navy);">${escapeHtml(s.targetRole)} · ${escapeHtml(s.questionCategory)}</div>
                <div class="small muted">${escapeHtml(s.difficulty)} · ${s.generatedQuestions.length} questions</div>
              </div>
              <div class="btn-row">
                <button class="icon-btn" type="button" data-open-session="${escapeHtml(s.sessionId)}">Open</button>
                <button class="icon-btn" type="button" data-del-session="${escapeHtml(s.sessionId)}" style="color:var(--red);">Delete</button>
              </div>
            </div>
          </div>`
        )
        .join("");

      el.querySelectorAll("[data-open-session]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const s = state.interviewSessions.find((x) => x.sessionId === btn.dataset.openSession);
          if (!s) return;
          $("int-role").value = s.targetRole;
          $("int-degree").value = s.degree;
          $("int-difficulty").value = s.difficulty;
          $("int-category").value = s.questionCategory;
          state.currentInterviewQuestions = s.sampleAnswers || [];
          renderInterviewQuestions(state.currentInterviewQuestions);
          showToast("Saved session opened.");
        });
      });

      el.querySelectorAll("[data-del-session]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/interview/sessions/${btn.dataset.delSession}`, { method: "DELETE" });
            showToast("Session deleted.");
            await loadInterviewSessions();
          } catch (err) {
            showToast(err.message);
          }
        });
      });
    } catch (err) {
      showToast(err.message);
    }
  }

  // --- Screen 8: HR Message Generator ---
  function prefillHrScreen() {
    if (state.user && !$("hr-role").value && state.user.preferredJobRoles?.length) {
      $("hr-role").value = state.user.preferredJobRoles[0];
    }
  }

  function openHrFromApplication(company, role, recruiter) {
    $("hr-company").value = company || "";
    $("hr-role").value = role || "";
    $("hr-recruiter").value = recruiter || "";
    $("hr-purpose").value = "Asking for an application update";
    navigate("hr");
  }

  async function handleGenerateHrMessage() {
    showError("hr-error", "");
    const companyName = $("hr-company").value.trim();
    const jobTitle = $("hr-role").value.trim();
    if (!companyName || !jobTitle) {
      showError("hr-error", "Please enter both Company Name and Job Title.");
      return;
    }
    const btn = $("btn-generate-hr");
    btn.disabled = true;
    btn.textContent = "Writing Message...";
    try {
      const data = await api("/api/hr-messages/generate", {
        method: "POST",
        body: JSON.stringify({
          purpose: $("hr-purpose").value,
          companyName,
          jobTitle,
          recruiterName: $("hr-recruiter").value.trim(),
          additionalContext: $("hr-context").value.trim(),
          messageFormat: $("hr-format").value
        })
      });
      $("hr-output").value = data.message || "";
      showToast("HR message generated!");
    } catch (err) {
      showError("hr-error", err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Generate Professional Message";
    }
  }

  // --- Screen 9: Profile & Settings ---
  function renderSettings() {
    const u = state.user;
    if (!u) return;
    $("set-user-name").textContent = u.fullName || "Fresh Graduate";
    $("set-user-phone").textContent = u.phoneNumber || "";
    const edu = [u.degree, u.specialisation, u.collegeName, u.graduationYear].filter(Boolean).join(" · ");
    $("set-user-edu").textContent = edu || "Complete your education details";
    $("set-user-city").textContent = u.city ? `Location: ${u.city}` : "";
    $("set-user-roles").innerHTML = (u.preferredJobRoles || [])
      .map((r) => `<span class="badge badge-blue">${escapeHtml(r)}</span>`)
      .join("");
  }

  function openInfoModal(title, htmlBody, actions = []) {
    $("info-modal-title").textContent = title;
    $("info-modal-body").innerHTML = htmlBody;
    const actionsEl = $("info-modal-actions");
    actionsEl.innerHTML = "";
    actions.forEach((act) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = act.className || "btn btn-primary btn-sm";
      btn.textContent = act.label;
      btn.addEventListener("click", act.onClick);
      actionsEl.appendChild(btn);
    });
    $("info-modal").classList.add("visible");
  }

  async function handleSubmitFeedback() {
    const message = $("fb-message").value.trim();
    if (!message) {
      showToast("Please write a short feedback message.");
      return;
    }
    try {
      await api("/api/feedback", {
        method: "POST",
        body: JSON.stringify({
          rating: Number($("fb-rating").value),
          message
        })
      });
      $("fb-message").value = "";
      showToast("Thank you for your feedback!");
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleLogout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      // Clear local session regardless
    }
    clearSession();
    showToast("Logged out safely.");
    navigate("welcome");
  }

  function handleRequestDeleteAccount() {
    openInfoModal(
      "Delete Account & All Data?",
      "<p>This will permanently delete your JobSaarthi profile, saved resume drafts, tracked job applications, and interview prep sessions. This action cannot be undone.</p>",
      [
        {
          label: "Cancel",
          className: "btn btn-outline btn-sm",
          onClick: () => $("info-modal").classList.remove("visible")
        },
        {
          label: "Yes, Delete Permanently",
          className: "btn btn-danger btn-sm",
          onClick: async () => {
            try {
              await api("/api/account", { method: "DELETE" });
              $("info-modal").classList.remove("visible");
              clearSession();
              showToast("Account deleted.");
              navigate("welcome");
            } catch (err) {
              showToast(err.message);
            }
          }
        }
      ]
    );
  }

  // --- Wire Events & Bootstrap ---
  function bindEvents() {
    $("btn-get-started").addEventListener("click", () => navigate("login"));
    $("btn-existing-account").addEventListener("click", () => navigate("login"));
    $("btn-top-back").addEventListener("click", () => {
      if (state.currentScreen === "login") navigate("welcome");
      else if (state.currentScreen === "profile" && state.user?.profileCompleted) navigate("settings");
      else navigate("dashboard");
    });
    $("btn-top-profile").addEventListener("click", () => navigate("settings"));

    document.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", () => navigate(el.dataset.nav));
    });

    $("btn-send-otp").addEventListener("click", handleSendOtp);
    $("btn-verify-otp").addEventListener("click", handleVerifyOtp);
    $("btn-resend-otp").addEventListener("click", handleSendOtp);
    $("btn-change-phone").addEventListener("click", () => {
      clearInterval(state.otpTimerId);
      $("login-step-otp").classList.add("hidden");
      $("login-step-phone").classList.remove("hidden");
    });

    $("prof-city-select").addEventListener("change", () => {
      const isOther = $("prof-city-select").value === "Other";
      $("prof-city-custom-wrap").classList.toggle("hidden", !isOther);
    });
    $("btn-add-custom-role").addEventListener("click", () => {
      const input = $("prof-custom-role");
      const val = input.value.trim();
      if (!val) return;
      if (!state.selectedRoles.some((x) => x.toLowerCase() === val.toLowerCase())) {
        state.selectedRoles.push(val);
        renderRoleChips();
      }
      input.value = "";
    });
    $("profile-form").addEventListener("submit", handleSaveProfile);

    $("btn-generate-resume").addEventListener("click", () => handleGenerateResume(false));
    $("btn-ai-upgrade-top").addEventListener("click", () => handleGenerateResume(false));
    $("btn-new-basic-resume").addEventListener("click", () => {
      state.activeResumeId = null;
      buildBasicResumeLocally();
      showToast("Reset to basic resume from your details.");
    });
    $("btn-download-pdf").addEventListener("click", () => downloadResumeFile("pdf"));
    $("btn-download-docx").addEventListener("click", () => downloadResumeFile("docx"));
    $("btn-save-resume-draft").addEventListener("click", handleSaveResumeDraft);
    $("btn-copy-full-resume").addEventListener("click", handleCopyFullResume);
    [
      "res-full-name",
      "res-phone",
      "res-email",
      "res-city",
      "res-target-role",
      "res-degree",
      "res-specialisation",
      "res-college",
      "res-grad-year",
      "res-certifications-input",
      "res-achievements-input",
      "res-extra-input",
      "res-out-summary",
      "res-out-education",
      "res-out-skills",
      "res-out-projects",
      "res-out-experience",
      "res-out-certifications",
      "res-out-achievements",
      "res-out-extra"
    ].forEach((id) => {
      $(id).addEventListener("input", renderLiveResumePreview);
    });
    document.querySelectorAll("[data-copy-target]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = $(btn.dataset.copyTarget);
        copyText(target ? target.value : "", "Section");
      });
    });

    $("btn-open-add-app").addEventListener("click", () => openAppModal(null));
    $("btn-close-app-modal").addEventListener("click", () => $("app-modal").classList.remove("visible"));
    $("app-modal-form").addEventListener("submit", handleSaveApplication);
    $("tracker-search").addEventListener("input", loadApplications);
    $("tracker-status-filter").addEventListener("change", loadApplications);
    $("tracker-sort").addEventListener("change", loadApplications);

    $("btn-generate-interview").addEventListener("click", () => generateInterviewQuestions(false));
    $("btn-more-interview").addEventListener("click", () => generateInterviewQuestions(true));
    $("btn-save-interview").addEventListener("click", saveInterviewSession);

    $("btn-generate-hr").addEventListener("click", handleGenerateHrMessage);
    $("btn-copy-hr").addEventListener("click", () => copyText($("hr-output").value, "HR Message"));

    $("btn-edit-profile").addEventListener("click", () => {
      populateProfileForm(state.user);
      navigate("profile");
    });
    $("btn-submit-feedback").addEventListener("click", handleSubmitFeedback);
    $("btn-logout").addEventListener("click", handleLogout);
    $("btn-request-delete").addEventListener("click", handleRequestDeleteAccount);
    $("btn-close-info-modal").addEventListener("click", () => $("info-modal").classList.remove("visible"));

    $("btn-open-help").addEventListener("click", () =>
      openInfoModal(
        "Help & Support",
        `<p><strong>How JobSaarthi helps you:</strong></p>
         <ul style="padding-left:18px;">
           <li>Use <strong>Resume Builder</strong> to create honest, ATS-friendly summaries and project bullets, then copy into your document.</li>
           <li>Use <strong>Application Tracker</strong> whenever you apply on Naukri, LinkedIn, Indeed, or Apna so you never forget follow-ups.</li>
           <li>Use <strong>Interview Prep</strong> &amp; <strong>HR Writer</strong> before calls or interviews.</li>
         </ul>
         <p class="muted">Tip: On Android Chrome, tap the browser menu (⋮) → <strong>Add to Home screen</strong> to install JobSaarthi like a native app.</p>`
      )
    );
    $("btn-open-privacy").addEventListener("click", () =>
      openInfoModal(
        "Privacy Policy",
        `<p>JobSaarthi collects only your mobile number, education details, skills, and job-search notes that you choose to save.</p>
         <p>We never ask for Aadhaar, PAN, bank details, or unnecessary personal addresses. All applications, resume drafts, and interview sessions are private to your verified account, and you can delete your account and all data anytime from Settings.</p>`
      )
    );
    $("btn-open-terms").addEventListener("click", () =>
      openInfoModal(
        "Terms and Conditions",
        `<p>JobSaarthi is a personal career preparation and application organization assistant for fresh graduates. Always review AI-generated resume text and HR messages before sending them to ensure everything accurately reflects your real qualifications and experience.</p>`
      )
    );
  }

  async function init() {
    bindEvents();
    renderRoleChips();
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    if (state.token) {
      try {
        const me = await api("/api/me");
        state.user = me.user;
        state.dashboard = me.dashboard;
        if (!me.user.profileCompleted) {
          populateProfileForm(me.user);
          navigate("profile");
        } else {
          navigate("dashboard");
        }
        return;
      } catch {
        clearSession();
      }
    }
    navigate("welcome");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
