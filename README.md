# CodePulse AI — Hybrid AST, OWASP Security & Gemini Code Assessment Platform

> Built for **Google Cloud Run** & **Hack2Skill / GDG Hackathon** (`AI-Powered Code Assessment & Improvement Tool`).

CodePulse AI goes beyond basic "paste code into an LLM" wrappers by combining a **deterministic Python AST & OWASP static scanner**, **Gemini AI (`google-genai` Interactions API)** structured refactoring, **Before → After 5-axis health scoring**, **side-by-side line diffing**, **public GitHub repo hotspot scanning**, and **isolated live `pytest` sandbox verification**.

## Architecture

```mermaid
flowchart LR
    U[Code / File / GitHub URL] --> S[Static AST & OWASP Scanner]
    S --> G[Gemini AI Deep Architect]
    G --> D[Before vs After Scorer & Diff]
    G --> T[Isolated Pytest Sandbox]
    D --> UI[Radar Dashboard + MD Report]
    T --> UI
```

## Key Features
- **Hybrid Assessment Engine:** Static Python `ast` complexity + OWASP CWE scanner (`CWE-798`, `CWE-94`, `CWE-89`, `CWE-78`, `CWE-502`, `CWE-79`) paired with `gemini-4-hydrogen` structured JSON refactoring (with deterministic offline fallback).
- **Live Sandbox Verification:** Validates Python syntax and runs auto-generated `pytest` unit tests in an isolated subprocess with secret-free environment variables.
- **Public GitHub Repo & File Auditing:** Scans up to 5 source files in any public GitHub repo, ranks security/complexity hotspots, and deep-audits the highest-risk file.
- **Before → After 5-Axis Radar & Diff:** Visualizes Security, Performance, Maintainability, Readability, and Testability gains plus Big-O complexity comparison and downloadable Markdown audit reports.

## Quick Start (Local)

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Add your GEMINI_API_KEY in .env
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Open `http://127.0.0.1:8080`.

## Deploy to Google Cloud Run (1 Command from Cloud Shell)

```bash
gcloud run deploy codepulse-ai \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --set-env-vars GEMINI_API_KEY=YOUR_GEMINI_API_KEY,GEMINI_MODEL=gemini-3.5-flash
```

## Run Tests

```bash
pytest -v
```
