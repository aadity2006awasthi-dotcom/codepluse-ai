"""Code assessment, GitHub repo scan, file upload, and sandbox verification routes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.analyzers.gemini_reviewer import _deterministic_refactor, run_gemini_review
from app.analyzers.github_fetcher import fetch_github_target
from app.analyzers.presets import DEMO_PRESETS
from app.analyzers.sandbox_runner import SandboxResult, verify_python_with_tests
from app.analyzers.static_analyzer import analyze_static, compute_diff_data
from app.config import get_settings

router = APIRouter(prefix="/api", tags=["audit"])


class AuditRequest(BaseModel):
    """Payload for auditing pasted code."""

    code: str = Field(..., min_length=1, max_length=100_000)
    filename: str = ""
    language: str = ""
    use_gemini: bool = True
    run_sandbox: bool = True


class GitHubAuditRequest(BaseModel):
    """Payload for auditing a public GitHub file or repository URL."""

    url: str = Field(..., min_length=10)
    use_gemini: bool = True
    run_sandbox: bool = True


def _build_markdown_report(
    *,
    target_name: str,
    before_static: Any,
    after_static: Any,
    ai_review: Any,
    sandbox: SandboxResult | None,
    diff_text: str,
) -> str:
    """Render an exportable Markdown engineering audit report."""
    lines = [
        f"# CodePulse AI — Security & Quality Audit Report",
        f"- **Target:** `{target_name or 'snippet'}` ({before_static.metrics.language})",
        f"- **Generated (UTC):** {datetime.now(timezone.utc).isoformat()}",
        f"- **Engine:** `{ai_review.engine_mode}` ({ai_review.model_used})",
        "",
        "## Score Comparison (Before → After)",
        f"- **Overall:** {before_static.scores.overall}/100 → **{after_static.scores.overall}/100**",
        f"- **Security:** {before_static.scores.security}/100 → **{after_static.scores.security}/100**",
        f"- **Performance:** {before_static.scores.performance}/100 → **{after_static.scores.performance}/100**",
        f"- **Maintainability:** {before_static.scores.maintainability}/100 → **{after_static.scores.maintainability}/100**",
        f"- **Cyclomatic Complexity:** {before_static.metrics.cyclomatic_complexity} → **{after_static.metrics.cyclomatic_complexity}**",
        "",
        "## Executive Summary",
        ai_review.executive_summary,
        "",
        "## Big-O Complexity",
        f"- **Time:** `{ai_review.big_o.before_time}` → `{ai_review.big_o.after_time}`",
        f"- **Space:** `{ai_review.big_o.before_space}` → `{ai_review.big_o.after_space}`",
        f"- **Rationale:** {ai_review.big_o.rationale}",
        "",
        "## Findings",
    ]
    all_findings = [*before_static.findings, *ai_review.ai_findings]
    if not all_findings:
        lines.append("- No critical or structural issues detected.")
    else:
        for f in all_findings:
            cwe = f" [{f.cwe}]" if f.cwe else ""
            lines.append(f"- **[{f.severity.upper()}]{cwe} Line {f.line} — {f.title}:** {f.description} *(Fix: {f.recommendation})*")

    if sandbox is not None:
        lines.extend(["", "## Sandbox Verification", f"- **{sandbox.summary}**"])

    if diff_text.strip():
        lines.extend(["", "## Unified Diff", "```diff", diff_text, "```"])

    return "\n".join(lines)


async def _execute_full_audit(
    *,
    code: str,
    filename: str = "",
    language: str = "",
    use_gemini: bool = True,
    run_sandbox: bool = True,
) -> dict[str, Any]:
    """Run static AST, Gemini review, after-refactor scoring, diff, and sandbox tests."""
    settings = get_settings()
    before_static = analyze_static(code, filename=filename, language=language)

    if use_gemini:
        ai_review = await asyncio.to_thread(
            run_gemini_review,
            code,
            before_static,
            settings.GEMINI_API_KEY,
            settings.GEMINI_MODEL,
        )
    else:
        ai_review = _deterministic_refactor(code, before_static)

    after_static = analyze_static(
        ai_review.refactored_code,
        filename=filename,
        language=before_static.metrics.language,
    )
    diff_data = compute_diff_data(code, ai_review.refactored_code)

    sandbox: SandboxResult | None = None
    if run_sandbox and before_static.metrics.language == "python":
        sandbox = await asyncio.to_thread(
            verify_python_with_tests,
            ai_review.refactored_code,
            ai_review.unit_tests,
        )

    all_findings = [*before_static.findings, *ai_review.ai_findings]
    report_md = _build_markdown_report(
        target_name=filename or f"snippet.{before_static.metrics.language}",
        before_static=before_static,
        after_static=after_static,
        ai_review=ai_review,
        sandbox=sandbox,
        diff_text=diff_data["unified_diff"],
    )

    return {
        "target": filename or f"snippet.{before_static.metrics.language}",
        "before": before_static.model_dump(),
        "after": after_static.model_dump(),
        "findings": [f.model_dump() for f in all_findings],
        "ai": ai_review.model_dump(),
        "diff": diff_data,
        "sandbox": sandbox.model_dump() if sandbox else None,
        "report_markdown": report_md,
    }


@router.get("/presets")
async def list_presets() -> dict[str, Any]:
    """Return built-in 1-click hackathon demo presets."""
    return {"presets": DEMO_PRESETS}


@router.post("/audit")
async def audit_code(payload: AuditRequest) -> dict[str, Any]:
    """Assess pasted source code and generate refactored code, diff, and sandbox test proof."""
    return await _execute_full_audit(
        code=payload.code,
        filename=payload.filename,
        language=payload.language,
        use_gemini=payload.use_gemini,
        run_sandbox=payload.run_sandbox,
    )


@router.post("/audit/upload")
async def audit_uploaded_file(
    file: UploadFile = File(...),
    use_gemini: bool = Form(default=True),
    run_sandbox: bool = Form(default=True),
) -> dict[str, Any]:
    """Assess an uploaded source file."""
    raw = await file.read()
    if len(raw) > 200_000:
        raise HTTPException(status_code=400, detail="File exceeds 200 KB limit.")
    try:
        code = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Uploaded file must be UTF-8 text source code.") from exc

    return await _execute_full_audit(
        code=code,
        filename=file.filename or "uploaded.py",
        use_gemini=use_gemini,
        run_sandbox=run_sandbox,
    )


@router.post("/audit/github")
async def audit_github_url(payload: GitHubAuditRequest) -> dict[str, Any]:
    """Scan a public GitHub file or repository and deep-audit the highest-risk hotspot file."""
    try:
        fetched = await fetch_github_target(payload.url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"GitHub fetch failed: {exc}") from exc

    files = fetched.get("files", [])
    if not files:
        raise HTTPException(status_code=404, detail="No supported source files found.")

    repo_summary: list[dict[str, Any]] = []
    lowest_score = 999
    hotspot_file = files[0]

    for item in files:
        static_res = analyze_static(item["content"], filename=item["path"])
        score = static_res.scores.overall
        repo_summary.append(
            {
                "path": item["path"],
                "language": static_res.metrics.language,
                "overall_score": score,
                "security_score": static_res.scores.security,
                "complexity": static_res.metrics.cyclomatic_complexity,
                "issue_count": len(static_res.findings),
            }
        )
        if score < lowest_score:
            lowest_score = score
            hotspot_file = item

    deep_audit = await _execute_full_audit(
        code=hotspot_file["content"],
        filename=hotspot_file["path"],
        use_gemini=payload.use_gemini,
        run_sandbox=payload.run_sandbox,
    )
    avg_score = round(sum(f["overall_score"] for f in repo_summary) / len(repo_summary))
    deep_audit["repo_scan"] = {
        "repo": fetched.get("repo", ""),
        "kind": fetched.get("kind", "file"),
        "average_score": avg_score,
        "files_scanned": repo_summary,
        "hotspot_path": hotspot_file["path"],
    }
    return deep_audit
