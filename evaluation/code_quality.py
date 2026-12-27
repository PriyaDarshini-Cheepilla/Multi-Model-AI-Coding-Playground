"""Static Python code quality analysis using AST, Radon, and Flake8.

NOTE: Static analysis metrics are strictly objective automated measurements,
kept separate from subjective human ratings or AI-judge evaluations.
"""

from __future__ import annotations

import ast
import io
import tempfile
import threading
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

_FLAKE8_STDOUT_LOCK = threading.Lock()

try:
    from radon.complexity import cc_visit
    from radon.metrics import mi_visit
    _HAS_RADON = True
except ImportError:
    _HAS_RADON = False

try:
    from flake8.api import legacy as flake8_legacy
    _HAS_FLAKE8 = True
except ImportError:
    _HAS_FLAKE8 = False


@dataclass
class StaticQualityReport:
    """Objective static code quality measurements for a Python snippet."""

    syntax_valid: bool
    loc: int = 0
    comment_lines: int = 0
    function_count: int = 0
    class_count: int = 0
    has_docstrings: bool = False
    has_type_hints: bool = False
    avg_complexity: Optional[float] = None
    max_complexity: Optional[int] = None
    maintainability_index: Optional[float] = None
    pep8_issue_count: Optional[int] = None
    pep8_issues: list[str] = field(default_factory=list)
    static_score_100: Optional[float] = None
    findings: list[str] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "syntax_valid": self.syntax_valid,
            "loc": self.loc,
            "comment_lines": self.comment_lines,
            "function_count": self.function_count,
            "class_count": self.class_count,
            "has_docstrings": self.has_docstrings,
            "has_type_hints": self.has_type_hints,
            "avg_complexity": self.avg_complexity,
            "max_complexity": self.max_complexity,
            "maintainability_index": self.maintainability_index,
            "pep8_issue_count": self.pep8_issue_count,
            "pep8_issues": self.pep8_issues,
            "static_score_100": self.static_score_100,
            "findings": self.findings,
            "tools_used": self.tools_used,
        }


def analyze_python_quality(code: Optional[str]) -> StaticQualityReport:
    """Analyze Python code statically without executing it."""
    if not code or not code.strip():
        return StaticQualityReport(
            syntax_valid=False,
            findings=["No Python code provided for static analysis."],
            tools_used=["ast"],
        )

    lines = code.splitlines()
    loc = sum(1 for ln in lines if ln.strip() and not ln.strip().startswith("#"))
    comment_lines = sum(1 for ln in lines if ln.strip().startswith("#"))
    tools_used = ["ast"]
    findings: list[str] = []

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return StaticQualityReport(
            syntax_valid=False,
            loc=loc,
            comment_lines=comment_lines,
            static_score_100=0.0,
            findings=[f"SyntaxError on line {exc.lineno}: {exc.msg}"],
            tools_used=tools_used,
        )

    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    has_docstrings = any(ast.get_docstring(n) for n in funcs + classes)
    has_type_hints = any(
        n.returns is not None or any(a.annotation is not None for a in n.args.args)
        for n in funcs
    )

    # Check common anti-patterns via AST
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append(f"Line {node.lineno}: Bare `except:` clause detected (prefer specific exceptions).")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults + node.args.kw_defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    findings.append(f"Line {node.lineno}: Mutable default argument in `{node.name}`.")
                    break
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
            findings.append(f"Line {node.lineno}: Dynamic `{node.func.id}()` call detected.")

    avg_cc: Optional[float] = None
    max_cc: Optional[int] = None
    mi_score: Optional[float] = None
    if _HAS_RADON:
        tools_used.append("radon")
        try:
            blocks = cc_visit(code)
            if blocks:
                complexities = [b.complexity for b in blocks]
                avg_cc = round(sum(complexities) / len(complexities), 2)
                max_cc = int(max(complexities))
                if max_cc > 10:
                    findings.append(f"High cyclomatic complexity detected (max={max_cc}). Consider decomposing.")
            mi_score = round(float(mi_visit(code, multi=True)), 1)
        except Exception:
            pass

    pep8_count: Optional[int] = None
    pep8_issues: list[str] = []
    if _HAS_FLAKE8:
        tools_used.append("flake8")
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as tmp:
                tmp.write(code)
                tmp_path = Path(tmp.name)
            try:
                buf = io.StringIO()
                with _FLAKE8_STDOUT_LOCK:
                    style_guide = flake8_legacy.get_style_guide(
                        max_line_length=100,
                        ignore=["W503", "E203", "D"],
                        quiet=2,
                    )
                    with redirect_stdout(buf):
                        report = style_guide.check_files([str(tmp_path)])
                pep8_count = int(report.total_errors)
                for line in buf.getvalue().splitlines()[:25]:
                    cleaned = line.replace(str(tmp_path), "code.py").strip()
                    if cleaned:
                        pep8_issues.append(cleaned)
            finally:
                tmp_path.unlink(missing_ok=True)
        except Exception:
            pep8_count = None

    # Transparent composite static quality score out of 100
    score = 100.0
    if max_cc is not None and max_cc > 6:
        score -= min(25.0, (max_cc - 6) * 3.0)
    if mi_score is not None and mi_score < 65:
        score -= min(20.0, (65.0 - mi_score) * 0.6)
    if pep8_count is not None:
        score -= min(25.0, pep8_count * 3.0)
    if funcs and not has_docstrings:
        score -= 5.0
    if funcs and not has_type_hints:
        score -= 5.0
    score -= min(20.0, len([f for f in findings if "Bare" in f or "Mutable" in f or "Dynamic" in f]) * 7.0)
    static_score = round(max(0.0, min(100.0, score)), 1)

    return StaticQualityReport(
        syntax_valid=True,
        loc=loc,
        comment_lines=comment_lines,
        function_count=len(funcs),
        class_count=len(classes),
        has_docstrings=has_docstrings,
        has_type_hints=has_type_hints,
        avg_complexity=avg_cc,
        max_complexity=max_cc,
        maintainability_index=mi_score,
        pep8_issue_count=pep8_count,
        pep8_issues=pep8_issues,
        static_score_100=static_score,
        findings=findings,
        tools_used=tools_used,
    )
