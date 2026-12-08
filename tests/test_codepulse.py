"""Unit and API integration tests for CodePulse AI."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.analyzers.github_fetcher import parse_github_url
from app.analyzers.sandbox_runner import verify_python_with_tests
from app.analyzers.static_analyzer import analyze_static, compute_diff_data
from app.main import app


def test_static_analyzer_detects_sqli_secret_and_eval() -> None:
    vulnerable = '''
API_KEY = "sk-live-1234567890abcdef1234"
def run(uid, expr):
    cur.execute(f"SELECT * FROM users WHERE id = '{uid}'")
    return eval(expr)
'''
    res = analyze_static(vulnerable, filename="vuln.py")
    cwes = {f.cwe for f in res.findings if f.cwe}
    assert "CWE-798" in cwes
    assert "CWE-89" in cwes
    assert "CWE-94" in cwes
    assert res.scores.security < 50
    assert res.metrics.syntax_valid is True


def test_sandbox_runner_executes_generated_pytest() -> None:
    refactored = "def add(a: int, b: int) -> int:\n    return a + b\n"
    tests = "import solution\n\ndef test_add():\n    assert solution.add(2, 3) == 5\n"
    sbx = verify_python_with_tests(refactored, tests)
    assert sbx.syntax_ok is True
    assert sbx.executed is True
    assert sbx.passed == 1
    assert sbx.failed == 0


def test_diff_and_github_url_parser() -> None:
    diff = compute_diff_data("x = eval(a)\n", "import ast\nx = ast.literal_eval(a)\n")
    assert "literal_eval" in diff["unified_diff"]
    parsed_file = parse_github_url("https://github.com/octocat/Hello-World/blob/main/app.py")
    assert parsed_file["kind"] == "file"
    assert parsed_file["path"] == "app.py"
    parsed_repo = parse_github_url("https://github.com/octocat/Hello-World")
    assert parsed_repo["kind"] == "repo"


def test_fastapi_audit_and_upload_endpoints() -> None:
    with TestClient(app) as client:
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
