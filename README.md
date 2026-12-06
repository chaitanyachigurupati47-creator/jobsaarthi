# JobSaarthi — Your First Job Starts Here

**JobSaarthi** is a personal AI-powered fresher job-search assistant designed for fresh graduates (especially across Andhra Pradesh and Telangana).

It helps graduates:
1. Build honest, ATS-friendly fresher resumes with live preview and **PDF / Word (.docx)** downloads.
2. Track every job application across portals (Naukri, LinkedIn, Indeed, Apna) with follow-up reminders.
3. Practice entry-level HR and technical interviews.
4. Write clear, polite messages to HR and recruiters.

---

## 1. Run Locally

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser.

---

## 2. Save to GitHub & Deploy to Vercel (Free Tier)

### Step A — Create a GitHub Repository & Push Code
1. Go to **https://github.com/new**, name your repository (e.g., `jobsaarthi`), keep it **Private** or **Public**, do **not** add a README/gitignore (they are already in this folder), and click **Create repository**.
2. Run these two commands in PowerShell inside this folder (replace `<YOUR_GITHUB_REPO_URL>` with the HTTPS URL shown by GitHub):
   ```powershell
   git remote add origin <YOUR_GITHUB_REPO_URL>
   git push -u origin main
   ```
*(Secrets like `.env`, `AI.env`, `.venv/`, and `data/` are excluded by `.gitignore` and will never be uploaded.)*

### Step B — Deploy to Vercel (Connected to GitHub)
1. Go to **https://vercel.com/new** and sign in with your **GitHub** account.
2. Click **Import** next to your `jobsaarthi` GitHub repository.
3. Under **Environment Variables**, add:
   - `GEMINI_API_KEY` = your Google AI Studio key (`AIza...`)
   - `APP_SECRET_KEY` = any long random string (32+ characters, e.g. `jobsaarthi-prod-secret-9f8a7b6c5d4e3f2a1b`)
   - *(Optional for persistent cloud database on Vercel)* `DB_BACKEND` = `firestore`, `FIREBASE_PROJECT_ID`, and `FIREBASE_SERVICE_ACCOUNT_JSON` (paste your Firebase service account JSON).
4. Click **Deploy**. Vercel will give you your live `https://your-app.vercel.app` URL!

### Step C — How to Deploy Future Changes to the SAME Vercel App
Because your Vercel project is linked to your GitHub repository, **you never need to recreate the Vercel app**:
1. Make your code edits locally (and test them).
2. Run:
   ```powershell
   git add .
   git commit -m "Describe your change"
   git push
   ```
3. Vercel automatically detects the push to `main` and **redeploys the exact same live URL** within ~1 minute!

---

## 3. Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
