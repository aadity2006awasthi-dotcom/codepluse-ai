"""Deterministic AST, Cyclomatic Complexity, OWASP Security, and Diff Analyzer."""

from __future__ import annotations

import ast
import difflib
import re
from typing import Any

from pydantic import BaseModel, Field


class Finding(BaseModel):
    """Single static or AI code issue with severity and CWE tag."""

    id: str
    severity: str  # critical, high, medium, low, info
    category: str  # security, performance, maintainability, readability, bug
    cwe: str = ""
    line: int = 1
    title: str
    description: str
    recommendation: str
    source: str = "static"


class ScoreBreakdown(BaseModel):
    """Five-axis engineering quality scores (0-100)."""

    overall: int
    security: int
    performance: int
    readability: int
    maintainability: int
    testability: int


class StaticMetrics(BaseModel):
    """Deterministic structural metrics extracted from source code."""

    language: str
    total_lines: int
    code_lines: int
    function_count: int
    class_count: int
    cyclomatic_complexity: int
    max_nesting_depth: int
    longest_function_lines: int
    nested_loop_count: int
    type_hint_coverage: float
    syntax_valid: bool
    syntax_error: str = ""


class StaticAnalysisResult(BaseModel):
    """Combined deterministic metrics, findings, and scores."""

    metrics: StaticMetrics
    findings: list[Finding] = Field(default_factory=list)
    scores: ScoreBreakdown


_SECRET_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("Hardcoded Google/AI API Key", re.compile(r"""['"](?:AIza[0-9A-Za-z\-_]{20,}|AQ\.[0-9A-Za-z\-_]{20,})['"]"""), "CWE-798"),
    ("Hardcoded OpenAI/Stripe-style Secret", re.compile(r"""['"]sk-[0-9A-Za-z\-_]{16,}['"]"""), "CWE-798"),
    ("Hardcoded AWS Access Key", re.compile(r"""['"]AKIA[0-9A-Z]{16}['"]"""), "CWE-798"),
    (
        "Hardcoded Credential Assignment",
        re.compile(r"""(?i)\b(password|passwd|api_key|secret_key|auth_token|private_key)\s*=\s*['"][^'"]{4,}['"]"""),
        "CWE-798",
    ),
]

_GENERIC_SECURITY_PATTERNS: list[tuple[str, re.Pattern[str], str, str, str]] = [
    (
        "Dynamic Code Execution (eval/exec)",
        re.compile(r"""\b(eval|exec)\s*\("""),
        "critical",
        "CWE-94",
        "Avoid eval/exec on untrusted input; use ast.literal_eval or explicit dispatch maps.",
    ),
    (
        "Potential SQL Injection via String Formatting",
        re.compile(r"""(?i)(execute|query)\s*\(\s*(f['"]|['"][^'"]*(SELECT|INSERT|UPDATE|DELETE)[^'"]*['"]\s*(\+|%|\.format))"""),
        "critical",
        "CWE-89",
        "Use parameterized queries (? or %s placeholders) instead of string interpolation.",
    ),
    (
        "Shell Injection Risk (shell=True / os.system)",
        re.compile(r"""(\bos\.system\s*\(|subprocess\.\w+\([^)]*shell\s*=\s*True)"""),
        "high",
        "CWE-78",
        "Pass argument lists to subprocess.run(..., shell=False) to prevent command injection.",
    ),
    (
        "Weak Cryptographic Hash (MD5/SHA1)",
        re.compile(r"""\bhashlib\.(md5|sha1)\s*\("""),
        "medium",
        "CWE-328",
        "Upgrade to SHA-256/SHA-3 or bcrypt/argon2 for passwords.",
    ),
    (
        "Unsafe Deserialization (pickle / yaml.load)",
        re.compile(r"""\b(pickle\.loads?\s*\(|yaml\.load\s*\()"""),
        "high",
        "CWE-502",
        "Use JSON or yaml.safe_load() instead of deserializing untrusted payloads.",
    ),
    (
        "XSS Sink (innerHTML / document.write)",
        re.compile(r"""(\.innerHTML\s*=|document\.write\s*\(|dangerouslySetInnerHTML)"""),
        "high",
        "CWE-79",
        "Use textContent or sanitize HTML before rendering user-controlled strings.",
    ),
]


def detect_language(code: str, filename: str = "") -> str:
    """Infer programming language from filename extension or syntax cues."""
    ext_map = {
        ".py": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".java": "java",
        ".go": "go",
        ".cpp": "cpp",
        ".c": "c",
    }
    lower_name = filename.lower().strip()
    for ext, lang in ext_map.items():
        if lower_name.endswith(ext):
            return lang

    if re.search(r"^\s*(def |class |import |from \w+ import )", code, re.M):
        return "python"
    if re.search(r"\b(function |const |let |=>|console\.log)\b", code):
        return "typescript" if ": " in code and "interface " in code else "javascript"
    if re.search(r"\bpublic\s+class\b|\bSystem\.out\.println\b", code):
        return "java"
    if re.search(r"\bfunc\s+\w+\s*\(|\bpackage\s+main\b", code):
        return "go"
    return "python"


class _PythonAstVisitor(ast.NodeVisitor):
    """AST visitor measuring complexity, nesting depth, and risky constructs."""

    def __init__(self) -> None:
        self.function_count = 0
        self.class_count = 0
        self.complexity = 1
        self.max_depth = 0
        self.current_depth = 0
        self.longest_function_lines = 0
        self.nested_loops = 0
        self.loop_depth = 0
        self.total_params = 0
        self.annotated_params = 0
        self.findings: list[Finding] = []
        self._counter = 1

    def _add_finding(
        self,
        *,
        severity: str,
        category: str,
        line: int,
        title: str,
        description: str,
        recommendation: str,
        cwe: str = "",
    ) -> None:
        self.findings.append(
            Finding(
                id=f"AST-{self._counter:03d}",
                severity=severity,
                category=category,
                cwe=cwe,
                line=max(1, line),
                title=title,
                description=description,
                recommendation=recommendation,
                source="static-ast",
            )
        )
        self._counter += 1

    def _enter_block(self) -> None:
        self.current_depth += 1
        if self.current_depth > self.max_depth:
            self.max_depth = self.current_depth

    def _exit_block(self) -> None:
        self.current_depth = max(0, self.current_depth - 1)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.class_count += 1
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._handle_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._handle_function(node)

    def _handle_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.function_count += 1
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
        fn_len = max(1, end_line - node.lineno + 1)
        if fn_len > self.longest_function_lines:
            self.longest_function_lines = fn_len

        if fn_len > 45:
            self._add_finding(
                severity="medium",
                category="maintainability",
                line=node.lineno,
                title=f"Long Function `{node.name}` ({fn_len} lines)",
                description=f"Function `{node.name}` spans {fn_len} lines, hurting readability and unit testability.",
                recommendation="Split into smaller single-responsibility helper functions (<35 lines).",
                cwe="CWE-1120",
            )

        args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
        for arg in args:
            if arg.arg in {"self", "cls"}:
                continue
            self.total_params += 1
            if arg.annotation is not None:
                self.annotated_params += 1

        # Mutable default argument check
        for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                self._add_finding(
                    severity="high",
                    category="bug",
                    line=node.lineno,
                    title=f"Mutable Default Argument in `{node.name}`",
                    description="Mutable default lists/dicts/sets are shared across function calls and cause subtle state bugs.",
                    recommendation="Default to `None` and initialize inside the function body.",
                    cwe="CWE-665",
                )
                break

        self._enter_block()
        self.generic_visit(node)
        self._exit_block()

    def visit_If(self, node: ast.If) -> None:
        self.complexity += 1
        self._enter_block()
        self.generic_visit(node)
        self._exit_block()

    def visit_For(self, node: ast.For) -> None:
        self._visit_loop(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_loop(node)

    def visit_While(self, node: ast.While) -> None:
        self._visit_loop(node)

    def _visit_loop(self, node: ast.AST) -> None:
        self.complexity += 1
        self.loop_depth += 1
        if self.loop_depth >= 2:
            self.nested_loops += 1
            self._add_finding(
                severity="medium",
                category="performance",
                line=getattr(node, "lineno", 1),
                title="Nested Loop Detected (Potential O(n²) Complexity)",
                description="Nested iteration can degrade performance sharply as input size grows.",
                recommendation="Consider hash-map / set lookup or pre-indexing to reduce to O(n).",
            )
        self._enter_block()
        self.generic_visit(node)
        self._exit_block()
        self.loop_depth = max(0, self.loop_depth - 1)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self.complexity += 1
        if node.type is None:
            self._add_finding(
                severity="medium",
                category="maintainability",
                line=node.lineno,
                title="Bare `except:` Clause",
                description="Catching all BaseExceptions swallows KeyboardInterrupt, SystemExit, and masks real bugs.",
                recommendation="Catch specific exception types (e.g., `except ValueError as exc:`) and log errors.",
                cwe="CWE-396",
            )
        elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
            self._add_finding(
                severity="medium",
                category="maintainability",
                line=node.lineno,
                title="Silent Exception Swallow (`except ...: pass`)",
                description="Silently ignoring exceptions hides runtime failures during debugging.",
                recommendation="Log the exception or propagate a contextual error.",
                cwe="CWE-391",
            )
        self._enter_block()
        self.generic_visit(node)
        self._exit_block()

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self.complexity += max(1, len(node.values) - 1)
        self.generic_visit(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self.complexity += 1
        self.generic_visit(node)


def _scan_regex_rules(code: str, start_idx: int) -> list[Finding]:
    """Scan all languages for hardcoded secrets and common OWASP patterns."""
    findings: list[Finding] = []
    idx = start_idx
    lines = code.splitlines()

    for lineno, line_text in enumerate(lines, start=1):
        for title, pattern, cwe in _SECRET_PATTERNS:
            if pattern.search(line_text):
                findings.append(
                    Finding(
                        id=f"SEC-{idx:03d}",
                        severity="critical",
                        category="security",
                        cwe=cwe,
                        line=lineno,
                        title=title,
                        description="Sensitive credential appears hardcoded in source code and may leak via Git.",
                        recommendation="Move credentials to environment variables (`os.getenv`) or Secret Manager.",
                        source="static-security",
                    )
                )
                idx += 1

        for title, pattern, severity, cwe, rec in _GENERIC_SECURITY_PATTERNS:
            if pattern.search(line_text):
                findings.append(
                    Finding(
                        id=f"SEC-{idx:03d}",
                        severity=severity,
                        category="security",
                        cwe=cwe,
                        line=lineno,
                        title=title,
                        description=f"Detected `{title}` pattern on line {lineno}.",
                        recommendation=rec,
                        source="static-security",
                    )
                )
                idx += 1

    return findings


def _compute_scores(metrics: StaticMetrics, findings: list[Finding]) -> ScoreBreakdown:
    """Compute calibrated 0-100 engineering scores across 5 dimensions."""
    penalties = {"security": 0, "performance": 0, "readability": 0, "maintainability": 0, "testability": 0}
    sev_weight = {"critical": 28, "high": 18, "medium": 10, "low": 4, "info": 0}

    for f in findings:
        w = sev_weight.get(f.severity, 6)
        if f.category == "security":
            penalties["security"] += w
        elif f.category == "performance":
            penalties["performance"] += w
        elif f.category == "bug":
            penalties["security"] += w // 2
            penalties["maintainability"] += w
        else:
            penalties["maintainability"] += w

    if not metrics.syntax_valid:
        penalties["maintainability"] += 35
        penalties["testability"] += 30

    if metrics.max_nesting_depth > 3:
        penalties["readability"] += (metrics.max_nesting_depth - 3) * 8
    if metrics.longest_function_lines > 40:
        penalties["readability"] += min(25, (metrics.longest_function_lines - 40) // 2)
    if metrics.cyclomatic_complexity > 10:
        penalties["maintainability"] += min(30, (metrics.cyclomatic_complexity - 10) * 2)
    if metrics.nested_loop_count > 0:
        penalties["performance"] += min(30, metrics.nested_loop_count * 12)
    if metrics.language == "python" and metrics.function_count > 0 and metrics.type_hint_coverage < 0.5:
        penalties["testability"] += int((0.5 - metrics.type_hint_coverage) * 25)
    if metrics.function_count == 0 and metrics.code_lines > 12:
        penalties["testability"] += 18

    sec = max(5, min(100, 100 - penalties["security"]))
    perf = max(10, min(100, 100 - penalties["performance"]))
    read = max(10, min(100, 100 - penalties["readability"]))
    maint = max(10, min(100, 100 - penalties["maintainability"]))
    test = max(10, min(100, 100 - penalties["testability"]))
    overall = round(sec * 0.28 + perf * 0.20 + maint * 0.22 + read * 0.15 + test * 0.15)

    return ScoreBreakdown(
        overall=overall,
        security=sec,
        performance=perf,
        readability=read,
        maintainability=maint,
        testability=test,
    )


def _collect_python_metrics(code: str, total_lines: int, code_lines: int) -> tuple[StaticMetrics, list[Finding]]:
    """Extract AST metrics and structural findings for Python source."""
    try:
        tree = ast.parse(code)
        visitor = _PythonAstVisitor()
        visitor.visit(tree)
        type_cov = (
            round(visitor.annotated_params / visitor.total_params, 2)
            if visitor.total_params > 0
            else 1.0
        )
        metrics = StaticMetrics(
            language="python",
            total_lines=total_lines,
            code_lines=code_lines,
            function_count=visitor.function_count,
            class_count=visitor.class_count,
            cyclomatic_complexity=visitor.complexity,
            max_nesting_depth=visitor.max_depth,
            longest_function_lines=visitor.longest_function_lines,
            nested_loop_count=visitor.nested_loops,
            type_hint_coverage=type_cov,
            syntax_valid=True,
        )
        return metrics, visitor.findings
    except SyntaxError as exc:
        syntax_error = f"Line {exc.lineno}: {exc.msg}"
        finding = Finding(
            id="SYN-001",
            severity="critical",
            category="bug",
            line=exc.lineno or 1,
            title="Python Syntax Error",
            description=syntax_error,
            recommendation="Fix syntax before running or deploying this module.",
            source="static-ast",
        )
        metrics = StaticMetrics(
            language="python",
            total_lines=total_lines,
            code_lines=code_lines,
            function_count=0,
            class_count=0,
            cyclomatic_complexity=1,
            max_nesting_depth=0,
            longest_function_lines=0,
            nested_loop_count=0,
            type_hint_coverage=0.0,
            syntax_valid=False,
            syntax_error=syntax_error,
        )
        return metrics, [finding]


def _collect_generic_metrics(code: str, lang: str, total_lines: int, code_lines: int) -> StaticMetrics:
    """Estimate complexity and nesting metrics for brace-based languages."""
    fn_count = len(re.findall(r"\b(function\s+\w+|def\s+\w+|func\s+\w+|=>\s*\{)", code))
    cls_count = len(re.findall(r"\bclass\s+\w+", code))
    complexity = 1 + len(re.findall(r"\b(if|else if|elif|for|while|case|catch|\?\s*:|&&|\|\|)\b", code))
    depth = 0
    max_depth = 0
    for ch in code:
        if ch == "{":
            depth += 1
            max_depth = max(max_depth, depth)
        elif ch == "}":
            depth = max(0, depth - 1)
    nested_loops = len(re.findall(r"\b(for|while)\b[^{]*\{[^}]*\b(for|while)\b", code, re.S))
    return StaticMetrics(
        language=lang,
        total_lines=total_lines,
        code_lines=code_lines,
        function_count=fn_count,
        class_count=cls_count,
        cyclomatic_complexity=complexity,
        max_nesting_depth=max_depth,
        longest_function_lines=0,
        nested_loop_count=nested_loops,
        type_hint_coverage=1.0,
        syntax_valid=True,
    )


def analyze_static(code: str, filename: str = "", language: str = "") -> StaticAnalysisResult:
    """Run deterministic AST + OWASP static analysis on source code."""
    lang = (language or detect_language(code, filename)).lower().strip()
    lines = code.splitlines()
    code_lines = sum(1 for ln in lines if ln.strip() and not ln.strip().startswith(("#", "//")))

    if lang == "python":
        metrics, findings = _collect_python_metrics(code, len(lines), code_lines)
    else:
        metrics = _collect_generic_metrics(code, lang, len(lines), code_lines)
        findings = []

    findings.extend(_scan_regex_rules(code, start_idx=len(findings) + 1))
    scores = _compute_scores(metrics, findings)
    return StaticAnalysisResult(metrics=metrics, findings=findings, scores=scores)


def compute_diff_data(original: str, refactored: str) -> dict[str, Any]:
    """Produce unified diff text plus structured line-by-line change records."""
    orig_lines = original.splitlines()
    ref_lines = refactored.splitlines()
    unified = "\n".join(
        difflib.unified_diff(orig_lines, ref_lines, fromfile="original", tofile="improved", lineterm="")
    )

    line_diff: list[dict[str, Any]] = []
    matcher = difflib.SequenceMatcher(None, orig_lines, ref_lines)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                line_diff.append(
                    {
                        "type": "equal",
                        "old_line": i1 + offset + 1,
                        "new_line": j1 + offset + 1,
                        "old_text": orig_lines[i1 + offset],
                        "new_text": ref_lines[j1 + offset],
                    }
                )
        elif tag in {"replace", "delete", "insert"}:
            max_span = max(i2 - i1, j2 - j1)
            for offset in range(max_span):
                has_old = (i1 + offset) < i2
                has_new = (j1 + offset) < j2
                line_diff.append(
                    {
                        "type": tag,
                        "old_line": (i1 + offset + 1) if has_old else None,
                        "new_line": (j1 + offset + 1) if has_new else None,
                        "old_text": orig_lines[i1 + offset] if has_old else "",
                        "new_text": ref_lines[j1 + offset] if has_new else "",
                    }
                )

    return {"unified_diff": unified, "line_diff": line_diff}
