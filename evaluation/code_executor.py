"""Automated Python code extraction, syntax validation, and Docker-isolated test execution.

SECURITY POLICY:
- AI-generated code is NEVER executed inside the main Streamlit process.
- AI-generated code is NEVER executed in an unrestricted host subprocess.
- Test execution runs strictly inside an isolated Docker container with:
  network disabled, read-only root filesystem, non-root user, memory/CPU/PID limits,
  dropped Linux capabilities, no-new-privileges, strict timeout, explicit cleanup,
  and zero host env/API keys passed into the container.
- If Docker isolation is unavailable, code execution is disabled with a clear explanation.
"""

from __future__ import annotations

import ast
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from utils.helpers import extract_code_blocks, extract_primary_python_code

DEFAULT_SANDBOX_IMAGE = "playground-python-sandbox:latest"

_RUNNER_SCRIPT = '''import json
import math
import sys
import time

def values_match(actual, expected, float_tol=1e-6):
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if math.isnan(float(expected)) and math.isnan(float(actual)):
            return True
        return math.isclose(float(actual), float(expected), rel_tol=float_tol, abs_tol=float_tol)
    if isinstance(expected, list) and isinstance(actual, (list, tuple)):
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
    image_available: Optional[bool] = None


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


def find_docker_executable() -> Optional[str]:
    """Locate the Docker CLI binary across PATH and common Windows install directories."""
    env_override = os.getenv("DOCKER_CLI_PATH", "").strip()
    if env_override and Path(env_override).is_file():
        return env_override

    on_path = shutil.which("docker")
    if on_path:
        return on_path

    candidates: list[Path] = []
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "DockerDesktop" / "resources" / "bin" / "docker.exe")
        candidates.append(Path(local_app_data) / "Docker" / "resources" / "bin" / "docker.exe")
    program_files = os.getenv("ProgramFiles")
    if program_files:
        candidates.append(Path(program_files) / "Docker" / "Docker" / "resources" / "bin" / "docker.exe")
    program_w6432 = os.getenv("ProgramW6432")
    if program_w6432:
        candidates.append(Path(program_w6432) / "Docker" / "Docker" / "resources" / "bin" / "docker.exe")

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _build_docker_client_env(docker_path: str) -> dict[str, str]:
    """Build minimal env strictly for invoking the Docker CLI on host (zero app API keys)."""
    allowed_keys = (
        "SYSTEMROOT",
        "SystemRoot",
        "WINDIR",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "HOME",
        "TEMP",
        "TMP",
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "DOCKER_CONFIG",
        "DOCKER_CERT_PATH",
        "DOCKER_TLS_VERIFY",
    )
    env: dict[str, str] = {"PATH": str(Path(docker_path).parent)}
    for key in allowed_keys:
        val = os.getenv(key)
        if val:
            env[key] = val
    return env


def compare_outputs(actual: Any, expected: Any, float_tol: float = 1e-6) -> bool:
    """Compare actual and expected outputs with recursive float tolerance."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if math.isnan(float(expected)) and math.isnan(float(actual)):
            return True
        return math.isclose(float(actual), float(expected), rel_tol=float_tol, abs_tol=float_tol)
    if isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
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
            valid_matching = [c for c in matching if validate_python_syntax(c)[0]]
            pool = valid_matching or matching
            return max(pool, key=len)

    valid_blocks = [c for c in candidates if validate_python_syntax(c)[0]]
    pool = valid_blocks or candidates
    return max(pool, key=len)


def check_docker_availability(docker_image: Optional[str] = None) -> DockerStatus:
    """Check whether Docker CLI is found, daemon is reachable, and sandbox image exists."""
    docker_path = find_docker_executable()
    if not docker_path:
        return DockerStatus(
            available=False,
            reason=(
                "Docker is not installed or not found on PATH / standard Windows install paths. "
                "For security, AI-generated code is never executed directly on the host or inside Streamlit."
            ),
            cli_path=None,
            image_available=False,
        )
    client_env = _build_docker_client_env(docker_path)
    try:
        proc = subprocess.run(
            [docker_path, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            env=client_env,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return DockerStatus(
                available=False,
                reason=(
                    "Docker CLI was found, but the Docker daemon is not running or inaccessible. "
                    "Start Docker Desktop / Docker Engine to enable sandboxed code execution."
                ),
                cli_path=docker_path,
                image_available=False,
            )

        server_ver = proc.stdout.strip()
        image_ok: Optional[bool] = None
        if docker_image:
            img_proc = subprocess.run(
                [docker_path, "image", "inspect", docker_image],
                capture_output=True,
                text=True,
                timeout=6,
                check=False,
                env=client_env,
            )
            image_ok = img_proc.returncode == 0
            if not image_ok:
                return DockerStatus(
                    available=True,
                    reason=(
                        f"Docker daemon available (v{server_ver}), but sandbox image "
                        f"'{docker_image}' is not built yet. Run: "
                        f"docker build -f docker/Dockerfile.sandbox -t {docker_image} ."
                    ),
                    cli_path=docker_path,
                    image_available=False,
                )

        return DockerStatus(
            available=True,
            reason=f"Docker daemon available (v{server_ver}).",
            cli_path=docker_path,
            image_available=image_ok,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return DockerStatus(
            available=False,
            reason=f"Docker availability check failed: {exc}. Code execution remains disabled.",
            cli_path=docker_path,
            image_available=False,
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


def _force_remove_container(docker_path: str, container_name: str, client_env: dict[str, str]) -> None:
    try:
        subprocess.run(
            [docker_path, "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=client_env,
        )
    except (subprocess.TimeoutExpired, OSError):
        pass


def evaluate_code_response(
    response_text: Optional[str],
    test_spec: Optional[dict[str, Any]] = None,
    docker_image: str = DEFAULT_SANDBOX_IMAGE,
    timeout_seconds: int = 5,
    memory_limit: str = "128m",
    cpu_limit: str = "0.5",
    pids_limit: int = 64,
) -> CodeTestResult:
    """Validate Python syntax and optionally run predefined test cases inside hardened Docker."""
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

    docker_status = check_docker_availability(docker_image=docker_image)
    if not docker_status.available or not docker_status.cli_path:
        return CodeTestResult(
            syntax_valid=True,
            executed=False,
            status="sandbox_unavailable",
            total_tests=total_tests,
            error_message=f"Syntax check passed, but execution is disabled: {docker_status.reason}",
            extracted_code=code,
        )
    if docker_status.image_available is False:
        return CodeTestResult(
            syntax_valid=True,
            executed=False,
            status="sandbox_unavailable",
            total_tests=total_tests,
            error_message=f"Syntax check passed, but execution is disabled: {docker_status.reason}",
            extracted_code=code,
        )

    client_env = _build_docker_client_env(docker_status.cli_path)
    container_name = f"ai-eval-{uuid.uuid4().hex[:12]}"

    with tempfile.TemporaryDirectory(prefix="ai_eval_sandbox_") as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "solution.py").write_text(code, encoding="utf-8")
        (tmp_path / "spec.json").write_text(json.dumps(test_spec), encoding="utf-8")
        (tmp_path / "runner.py").write_text(_RUNNER_SCRIPT, encoding="utf-8")

        cmd = [
            docker_status.cli_path,
            "run",
            "--rm",
            "--name", container_name,
            "--network", "none",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m",
            "--user", "65534:65534",
            "--memory", memory_limit,
            "--cpus", cpu_limit,
            "--pids-limit", str(int(pids_limit)),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "-v", f"{tmpdir}:/sandbox:ro",
            "-w", "/tmp",
            docker_image,
            "python", "-I", "-B", "/sandbox/runner.py", "/sandbox/spec.json", "/sandbox/solution.py",
        ]

        start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=max(1, int(timeout_seconds)),
                check=False,
                env=client_env,
            )
            elapsed = round(time.perf_counter() - start, 4)
        except subprocess.TimeoutExpired:
            _force_remove_container(docker_status.cli_path, container_name, client_env)
            return CodeTestResult(
                syntax_valid=True,
                executed=True,
                status="timeout",
                failed_count=total_tests,
                total_tests=total_tests,
                pass_percentage=0.0,
                execution_time_seconds=float(timeout_seconds),
                error_message=f"Container execution timed out after {timeout_seconds}s and was terminated.",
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
