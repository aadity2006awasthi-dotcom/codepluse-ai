"""Comprehensive unit, security, accessibility, and API integration tests for CodePulse AI."""

from __future__ import annotations

import json
from fastapi.testclient import TestClient
import httpx
import pytest

from app.analyzers.gemini_reviewer import run_gemini_review
from app.analyzers.github_fetcher import parse_github_url
from app.analyzers.sandbox_runner import verify_python_with_tests
from app.analyzers.static_analyzer import analyze_static, compute_diff_data, detect_language
from app.main import app


def test_static_analyzer_detects_sqli_secret_eval_and_mutable_default() -> None:
    vulnerable = '''
API_KEY = "sk-live-1234567890abcdef1234"
def run(uid, expr, items=[]):
    cur.execute(f"SELECT * FROM users WHERE id = '{uid}'")
    try:
        return eval(expr)
    except:
        return None
'''
    res = analyze_static(vulnerable, filename="vuln.py")
    cwes = {f.cwe for f in res.findings if f.cwe}
    assert {"CWE-798", "CWE-89", "CWE-94", "CWE-665", "CWE-396"}.issubset(cwes)
    assert res.scores.security < 50
    assert res.metrics.syntax_valid is True


def test_static_analyzer_detects_syntax_error_and_js_xss() -> None:
    bad_py = analyze_static("def broken(:\n  pass\n", filename="bad.py")
    assert bad_py.metrics.syntax_valid is False
    assert "Line 1" in bad_py.metrics.syntax_error

    js_res = analyze_static('function f(x){ el.innerHTML = x; return eval(x); }', filename="ui.js")
    assert js_res.metrics.language == "javascript"
    assert any(f.cwe == "CWE-79" for f in js_res.findings)
    assert detect_language("package main\nfunc main() {}", "") == "go"


def test_sandbox_runner_handles_pass_fail_and_syntax_errors() -> None:
    refactored = "def add(a: int, b: int) -> int:\n    return a + b\n"
    passing = "import solution\n\ndef test_add():\n    assert solution.add(2, 3) == 5\n"
    sbx_ok = verify_python_with_tests(refactored, passing)
    assert sbx_ok.syntax_ok is True
    assert sbx_ok.executed is True
    assert sbx_ok.passed == 1
    assert sbx_ok.failed == 0

    failing = "import solution\n\ndef test_fail():\n    assert solution.add(2, 3) == 99\n"
    sbx_fail = verify_python_with_tests(refactored, failing)
    assert sbx_fail.failed == 1

    sbx_bad_syntax = verify_python_with_tests("def x(:", passing)
    assert sbx_bad_syntax.syntax_ok is False
    assert sbx_bad_syntax.executed is False


def test_diff_and_github_url_parser_validation() -> None:
    diff = compute_diff_data("x = eval(a)\n", "import ast\nx = ast.literal_eval(a)\n")
    assert "literal_eval" in diff["unified_diff"]
    assert any(row["type"] in {"replace", "insert"} for row in diff["line_diff"])

    parsed_file = parse_github_url("https://github.com/octocat/Hello-World/blob/main/app.py")
    assert parsed_file["kind"] == "file"
    assert parsed_file["path"] == "app.py"

    parsed_repo = parse_github_url("https://github.com/octocat/Hello-World")
    assert parsed_repo["kind"] == "repo"

    with pytest.raises(ValueError):
        parse_github_url("http://github.com/octocat/Hello-World")
    with pytest.raises(ValueError):
        parse_github_url("https://evil.example.com/octocat/repo")


def test_gemini_reviewer_cascade_with_mocked_rest(monkeypatch) -> None:
    sample = "def dup(a, b):\n    return [x for x in a for y in b if x == y]\n"
    static_res = analyze_static(sample, filename="dup.py")
    calls: list[str] = []

    def fake_post(url: str, **kwargs) -> httpx.Response:
        calls.append(kwargs["json"]["model"])
        if len(calls) == 1:
            return httpx.Response(503, request=httpx.Request("POST", url))
        payload = {
            "executive_summary": "Replaced quadratic comprehension with set intersection.",
            "big_o": {
                "before_time": "O(n*m)",
                "after_time": "O(n+m)",
                "before_space": "O(1)",
                "after_space": "O(n)",
                "rationale": "Set lookup avoids nested scan.",
            },
            "ai_findings": [],
            "refactored_code": "def dup(a: list, b: list) -> list:\n    set_b = set(b)\n    return [x for x in a if x in set_b]\n",
            "unit_tests": "import solution\n\ndef test_dup():\n    assert solution.dup([1, 2], [2, 3]) == [2]\n",
            "improvement_highlights": ["Reduced complexity to O(n+m)."],
        }
        return httpx.Response(
            200,
            json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(payload)}]}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    res = run_gemini_review(sample, static_res, api_key="test-key", model="gemini-4-hydrogen")
    assert res.engine_mode == "gemini-hybrid"
    assert len(calls) == 2
    assert res.model_used == "gemini-3.5-flash"


def test_fastapi_accessibility_security_headers_and_endpoints(monkeypatch) -> None:
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert home.headers["x-content-type-options"] == "nosniff"
        assert home.headers["x-frame-options"] == "DENY"
        assert 'class="skip-link"' in home.text
        assert 'role="tablist"' in home.text
        assert 'role="tabpanel"' in home.text
        assert 'role="contentinfo"' in home.text
        assert 'role="status"' in home.text

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        presets = client.get("/api/presets")
        assert presets.status_code == 200
        assert len(presets.json()["presets"]) == 3

        sample_code = presets.json()["presets"][0]["code"]
        resp = client.post(
            "/api/audit",
            json={
                "code": sample_code,
                "filename": "checkout_service.py",
                "use_gemini": False,
                "run_sandbox": True,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["after"]["scores"]["overall"] > body["before"]["scores"]["overall"]
        assert body["sandbox"]["passed"] >= 1
        assert body["sandbox"]["failed"] == 0
        assert "CodePulse AI" in body["report_markdown"]

        upload = client.post(
            "/api/audit/upload",
            files={"file": ("demo.py", b"def f(x: int) -> int:\n    return x + 1\n", "text/x-python")},
            data={"use_gemini": "false", "run_sandbox": "true"},
        )
        assert upload.status_code == 200
        assert upload.json()["sandbox"]["passed"] >= 1

        bad_gh = client.post("/api/audit/github", json={"url": "https://evil.example.com/a/b"})
        assert bad_gh.status_code == 400
