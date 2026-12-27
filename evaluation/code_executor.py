"""Automated Python code extraction, syntax validation, and Docker-isolated test execution.

SECURITY POLICY:
- AI-generated code is NEVER executed inside the main Streamlit process.
- AI-generated code is NEVER executed in an unrestricted host subprocess.
- Test execution runs strictly inside an isolated Docker container with:
  network disabled, read-only root filesystem, non-root user, memory/CPU/PID limits,
  dropped Linux capabilities, no-new-privileges, strict timeout, and zero host env/API keys.
- If Docker isolation is unavailable, code execution is disabled with a clear explanation.
"""

from __future__ import annotations

import ast
import json
import math
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from utils.helpers import extract_code_blocks, extract_primary_python_code

_RUNNER_SCRIPT = '''import json
import math
import sys
import time

def values_match(actual, expected, float_tol=1e-6):
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if math.isnan(expected) and math.isnan(actual):
            return True
        return math.isclose(float(actual), float(expected), rel_tol=float_tol, abs_tol=float_tol)
    if isinstance(expected, list) and isinstance(actual, list):
        return len(actual) == len(expected) and all(
            values_match(a, e, float_tol) for a, e in zip(actual, expected)
        )
    if isinstance(expected, dict) and isinstance(actual, dict):
        return set(actual.keys()) == set(expected.keys()) and all(
            values_match(actual[k], expected[k], float_tol) for k in expected
        )
    return actual == expected

def main():
    spec_path = sys.argv[1]
    code_path = sys.argv[2]

    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)
    with open(code_path, "r", encoding="utf-8") as f:
        source = f.read()

    float_tol = float(spec.get("float_tol", 1e-6))
    namespace = {"__name__": "__sandbox__"}
    start = time.perf_counter()
    try:
        exec(compile(source, "<generated_code>", "exec"), namespace)
    except Exception as exc:
        elapsed = round(time.perf_counter() - start, 4)
        print(json.dumps({
            "passed": 0,
            "failed": len(spec.get("test_cases", [])),
            "execution_time_seconds": elapsed,
            "error": f"Error loading generated code: {type(exc).__name__}: {exc}",
            "details": []
        }))
        return

    func_name = spec.get("function_name", "")
    fn = namespace.get(func_name)
    if not callable(fn):
        elapsed = round(time.perf_counter() - start, 4)
        print(json.dumps({
            "passed": 0,
            "failed": len(spec.get("test_cases", [])),
            "execution_time_seconds": elapsed,
            "error": f"Expected callable function '{func_name}' was not found in generated code.",
            "details": []
        }))
        return

    passed = 0
    failed = 0
    details = []
    for idx, case in enumerate(spec.get("test_cases", []), start=1):
        args = case.get("args", [])
        kwargs = case.get("kwargs", {})
        expected = case.get("expected")
        expect_exc = case.get("expect_exception")
        desc = case.get("description", f"Test case {idx}")
        try:
            actual = fn(*args, **kwargs)
            if expect_exc:
                failed += 1
                details.append({
                    "case": desc,
                    "passed": False,
                    "expected": f"raises {expect_exc}",
                    "actual": repr(actual),
                    "error": f"Expected exception {expect_exc} was not raised.",
                })
            else:
                ok = values_match(actual, expected, float_tol=float_tol)
                if ok:
                    passed += 1
                else:
                    failed += 1
                details.append({
                    "case": desc,
                    "passed": ok,
                    "expected": repr(expected),
                    "actual": repr(actual),
                    "error": None,
                })
        except Exception as exc:
            if expect_exc and type(exc).__name__ == expect_exc:
                passed += 1
                details.append({
                    "case": desc,
                    "passed": True,
                    "expected": f"raises {expect_exc}",
                    "actual": f"raised {type(exc).__name__}",
                    "error": None,
                })
            else:
                failed += 1
                details.append({
                    "case": desc,
                    "passed": False,
                    "expected": f"raises {expect_exc}" if expect_exc else repr(expected),
                    "actual": None,
                    "error": f"{type(exc).__name__}: {exc}",
                })

    elapsed = round(time.perf_counter() - start, 4)
    print(json.dumps({
        "passed": passed,
        "failed": failed,
        "execution_time_seconds": elapsed,
        "error": None,
        "details": details,
    }))

if __name__ == "__main__":
    main()
'''


@dataclass
class DockerStatus:
    """Status of Docker availability for isolated code execution."""

    available: bool
    reason: str
    cli_path: Optional[str] = None


@dataclass
class CodeTestResult:
    """Result of syntax validation and (when Docker is available) isolated test execution."""

    syntax_valid: bool
    executed: bool
    status: str
    passed_count: int = 0
    failed_count: int = 0
    total_tests: int = 0
    pass_percentage: Optional[float] = None
    execution_time_seconds: Optional[float] = None
    stdout: str = ""
    stderr: str = ""
    error_message: Optional[str] = None
    details: list[dict[str, Any]] = field(default_factory=list)
    extracted_code: Optional[str] = None


def compare_outputs(actual: Any, expected: Any, float_tol: float = 1e-6) -> bool:
    """Compare actual and expected outputs with recursive float tolerance."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if math.isnan(float(expected)) and math.isnan(float(actual)):
            return True
        return math.isclose(float(actual), float(expected), rel_tol=float_tol, abs_tol=float_tol)
    if isinstance(expected, list) and isinstance(actual, list):
        return len(actual) == len(expected) and all(
            compare_outputs(a, e, float_tol) for a, e in zip(actual, expected)
        )
    if isinstance(expected, tuple) and isinstance(actual, tuple):
        return len(actual) == len(expected) and all(
            compare_outputs(a, e, float_tol) for a, e in zip(actual, expected)
        )
    if isinstance(expected, dict) and isinstance(actual, dict):
        return set(actual.keys()) == set(expected.keys()) and all(
            compare_outputs(actual[k], expected[k], float_tol) for k in expected
        )
    return actual == expected


def extract_best_python_code(
    response_text: Optional[str],
    expected_function: Optional[str] = None,
) -> Optional[str]:
    """Extract the most relevant Python code block from a response with multiple blocks."""
    if not response_text:
        return None
    blocks = extract_code_blocks(response_text)
    if not blocks:
        return None
    py_blocks = [code for lang, code in blocks if lang in ("python", "py", "python3")]
    candidates = py_blocks or [code for lang, code in blocks if lang == ""]
    if not candidates:
        return extract_primary_python_code(response_text)

    if expected_function:
        matching = [c for c in candidates if f"def {expected_function}" in c or f"class {expected_function}" in c]
        if matching:
            # Prefer syntactically valid matching block, then longest
            valid_matching = [c for c in matching if validate_python_syntax(c)[0]]
            pool = valid_matching or matching
            return max(pool, key=len)

    # Prefer syntactically valid longest block
    valid_blocks = [c for c in candidates if validate_python_syntax(c)[0]]
    pool = valid_blocks or candidates
    return max(pool, key=len)


def check_docker_availability() -> DockerStatus:
    """Check whether Docker CLI is installed and the daemon is reachable."""
    docker_path = shutil.which("docker")
    if not docker_path:
        return DockerStatus(
            available=False,
            reason=(
                "Docker is not installed or not on PATH. For security, AI-generated code "
                "is never executed directly on the host or inside Streamlit. Install and "
                "start Docker to enable isolated container execution."
            ),
            cli_path=None,
        )
    try:
        proc = subprocess.run(
            [docker_path, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return DockerStatus(
                available=True,
                reason=f"Docker daemon available (v{proc.stdout.strip()}).",
                cli_path=docker_path,
            )
        return DockerStatus(
            available=False,
            reason=(
                "Docker CLI was found, but the Docker daemon is not running or inaccessible. "
                "Start Docker Desktop / Docker Engine to enable sandboxed code execution."
            ),
            cli_path=docker_path,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return DockerStatus(
            available=False,
            reason=f"Docker availability check failed: {exc}. Code execution remains disabled.",
            cli_path=docker_path,
        )


def validate_python_syntax(code: str) -> tuple[bool, Optional[str]]:
    """Validate Python syntax safely via AST parsing (never executes code)."""
    if not code or not code.strip():
        return False, "No Python code provided."
    try:
        ast.parse(code)
        return True, None
    except SyntaxError as exc:
        return False, f"SyntaxError on line {exc.lineno}: {exc.msg}"


def evaluate_code_response(
    response_text: Optional[str],
    test_spec: Optional[dict[str, Any]] = None,
    docker_image: str = "python:3.11-slim",
    timeout_seconds: int = 5,
    memory_limit: str = "128m",
    cpu_limit: str = "0.5",
) -> CodeTestResult:
    """Validate Python syntax and optionally run predefined test cases inside Docker."""
    expected_fn = test_spec.get("function_name") if test_spec else None
    code = extract_best_python_code(response_text, expected_function=expected_fn)
    if not code:
        return CodeTestResult(
            syntax_valid=False,
            executed=False,
            status="no_code",
            error_message="No Python code block was found in this response.",
        )

    syntax_ok, syntax_err = validate_python_syntax(code)
    if not syntax_ok:
        return CodeTestResult(
            syntax_valid=False,
            executed=False,
            status="syntax_error",
            error_message=syntax_err,
            extracted_code=code,
        )

    cases = test_spec.get("test_cases", []) if test_spec else []
    total_tests = len(cases)
    if not cases:
        return CodeTestResult(
            syntax_valid=True,
            executed=False,
            status="syntax_valid_only",
            total_tests=0,
            error_message="Python syntax is valid. No predefined automated test cases were attached.",
            extracted_code=code,
        )

    docker_status = check_docker_availability()
    if not docker_status.available or not docker_status.cli_path:
        return CodeTestResult(
            syntax_valid=True,
            executed=False,
            status="sandbox_unavailable",
            total_tests=total_tests,
            error_message=f"Syntax check passed, but execution is disabled: {docker_status.reason}",
            extracted_code=code,
        )

    with tempfile.TemporaryDirectory(prefix="ai_eval_sandbox_") as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "solution.py").write_text(code, encoding="utf-8")
        (tmp_path / "spec.json").write_text(json.dumps(test_spec), encoding="utf-8")
        (tmp_path / "runner.py").write_text(_RUNNER_SCRIPT, encoding="utf-8")

        cmd = [
            docker_status.cli_path,
            "run",
            "--rm",
            "--network", "none",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m",
            "--user", "65534:65534",
            "--memory", memory_limit,
            "--cpus", cpu_limit,
            "--pids-limit", "64",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "-v", f"{tmpdir}:/sandbox:ro",
            "-w", "/tmp",
            docker_image,
            "python", "-I", "/sandbox/runner.py", "/sandbox/spec.json", "/sandbox/solution.py",
        ]

        start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=max(1, int(timeout_seconds)) + 5,
                check=False,
                env={"PATH": str(Path(docker_status.cli_path).parent)},
            )
            elapsed = round(time.perf_counter() - start, 4)
        except subprocess.TimeoutExpired:
            return CodeTestResult(
                syntax_valid=True,
                executed=True,
                status="timeout",
                failed_count=total_tests,
                total_tests=total_tests,
                pass_percentage=0.0,
                execution_time_seconds=float(timeout_seconds),
                error_message=f"Container execution timed out after {timeout_seconds}s.",
                extracted_code=code,
            )
        except OSError as exc:
            return CodeTestResult(
                syntax_valid=True,
                executed=False,
                status="runtime_error",
                total_tests=total_tests,
                error_message=f"Failed to launch isolated Docker container: {exc}",
                extracted_code=code,
            )

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        if proc.returncode != 0:
            return CodeTestResult(
                syntax_valid=True,
                executed=True,
                status="runtime_error",
                failed_count=total_tests,
                total_tests=total_tests,
                pass_percentage=0.0,
                execution_time_seconds=elapsed,
                stdout=stdout,
                stderr=stderr,
                error_message=stderr or f"Container exited with code {proc.returncode}.",
                extracted_code=code,
            )

        try:
            payload = json.loads(stdout.splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            return CodeTestResult(
                syntax_valid=True,
                executed=True,
                status="runtime_error",
                total_tests=total_tests,
                execution_time_seconds=elapsed,
                stdout=stdout,
                stderr=stderr,
                error_message="Could not parse structured test results from sandbox container.",
                extracted_code=code,
            )

        passed = int(payload.get("passed", 0))
        failed = int(payload.get("failed", 0))
        denom = max(1, passed + failed)
        pass_pct = round((passed / denom) * 100.0, 1)
        err = payload.get("error")
        status = "passed" if (failed == 0 and not err and passed > 0) else "failed"
        if err and passed == 0:
            status = "runtime_error"

        return CodeTestResult(
            syntax_valid=True,
            executed=True,
            status=status,
            passed_count=passed,
            failed_count=failed,
            total_tests=passed + failed,
            pass_percentage=pass_pct,
            execution_time_seconds=payload.get("execution_time_seconds", elapsed),
            stdout=stdout,
            stderr=stderr,
            error_message=err,
            details=payload.get("details", []),
            extracted_code=code,
        )
