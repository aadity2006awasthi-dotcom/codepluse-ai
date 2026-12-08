"""Isolated subprocess verifier for refactored Python code and generated unit tests."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from pydantic import BaseModel, Field


class SandboxResult(BaseModel):
    """Result of syntax validation and isolated pytest execution."""

    executed: bool
    syntax_ok: bool
    passed: int = 0
    failed: int = 0
    summary: str = ""
    output: str = ""
    warnings: list[str] = Field(default_factory=list)


def verify_python_with_tests(refactored_code: str, generated_tests: str) -> SandboxResult:
    """Validate Python syntax and execute generated pytest unit tests in a clean temp sandbox."""
    if not refactored_code.strip():
        return SandboxResult(executed=False, syntax_ok=False, summary="No refactored code provided.")

    try:
        ast.parse(refactored_code)
    except SyntaxError as exc:
        return SandboxResult(
            executed=False,
            syntax_ok=False,
            summary=f"Refactored code syntax error on line {exc.lineno}: {exc.msg}",
        )

    if not generated_tests.strip():
        return SandboxResult(
            executed=False,
            syntax_ok=True,
            summary="Python syntax valid (no unit tests generated).",
        )

    try:
        ast.parse(generated_tests)
    except SyntaxError as exc:
        return SandboxResult(
            executed=False,
            syntax_ok=True,
            summary=f"Refactored syntax valid; test file syntax error on line {exc.lineno}: {exc.msg}",
        )

    with tempfile.TemporaryDirectory(prefix="codepulse_sbx_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        (tmp_path / "solution.py").write_text(refactored_code, encoding="utf-8")

        # Ensure generated tests can import `solution` cleanly even if written against target module
        test_header = "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parent))\n"
        (tmp_path / "test_solution.py").write_text(test_header + generated_tests, encoding="utf-8")

        # Minimal isolated environment so host secrets (like GEMINI_API_KEY) are never exposed to tested code
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": str(tmp_path),
            "TMP": str(tmp_path),
            "PYTHONDONTWRITEBYTECODE": "1",
        }

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "--tb=short", str(tmp_path / "test_solution.py")],
                cwd=str(tmp_path),
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=8,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                executed=True,
                syntax_ok=True,
                summary="Sandbox execution timed out (>8s).",
                warnings=["Execution exceeded 8s sandbox timeout."],
            )

        raw_out = (proc.stdout + "\n" + proc.stderr).strip()
        passed = 0
        failed = 0
        for token in raw_out.split():
            pass
        import re

        m_pass = re.search(r"(\d+)\s+passed", raw_out)
        m_fail = re.search(r"(\d+)\s+failed", raw_out)
        m_err = re.search(r"(\d+)\s+error", raw_out)
        if m_pass:
            passed = int(m_pass.group(1))
        if m_fail:
            failed += int(m_fail.group(1))
        if m_err:
            failed += int(m_err.group(1))

        summary = (
            f"Sandbox Verified: {passed} passed, {failed} failed"
            if (passed or failed)
            else f"Pytest exited with code {proc.returncode}"
        )
        return SandboxResult(
            executed=True,
            syntax_ok=True,
            passed=passed,
            failed=failed,
            summary=summary,
            output=raw_out[:2500],
        )
