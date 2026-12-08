# LinkedIn Post Draft (Copy & Paste after deploying to Cloud Run)

🚀 Just built and deployed **CodePulse AI** for the Hackathon — an **AI-Powered Code Assessment, Security & Auto-Refactoring Platform** deployed on **Google Cloud Run**!

Most AI code reviewers just wrap a chat prompt. **CodePulse AI** combines 4 engineering layers:
1️⃣ **Deterministic AST + OWASP Static Scanner:** Measures Cyclomatic Complexity, nesting depth, and detects hardcoded secrets, SQL injection, `eval`/`exec`, XSS, and unsafe deserialization (with CWE tags).
2️⃣ **Gemini AI Deep Architect (`google-genai`):** Analyzes Big-O Time/Space complexity (Before → After) and generates a clean, production-hardened refactor + `pytest` unit tests.
3️⃣ **Live Isolated Sandbox Verification:** Automatically executes the generated unit tests in a clean subprocess to prove the refactored code actually passes!
4️⃣ **GitHub Repo Hotspot Scanner + 5-Axis Health Radar:** Scans public GitHub repositories, ranks hotspot files, shows a side-by-side Red/Green diff, and exports a full Markdown audit report.

🔗 **Live App (Google Cloud Run):** <PASTE_YOUR_CLOUD_RUN_URL_HERE>
💻 **GitHub Repository:** <PASTE_YOUR_GITHUB_REPO_URL_HERE>

Built with Python, FastAPI, Google Gemini API (`google-genai`), AST Analysis, and Docker on Google Cloud Run. Feedback is welcome! 🙌

#AI #GeminiAPI #GoogleCloudRun #CyberSecurity #SoftwareEngineering #Hackathon #FastAPI #Python #DevTools
