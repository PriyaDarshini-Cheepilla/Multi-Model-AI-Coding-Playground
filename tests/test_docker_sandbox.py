"""Docker sandbox execution, timeout, cleanup, and security verification tests."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest

from evaluation.code_executor import (
    DEFAULT_SANDBOX_IMAGE,
    DockerStatus,
    _build_docker_client_env,
    check_docker_availability,
    evaluate_code_response,
    find_docker_executable,
)


def _docker_ready() -> DockerStatus:
    return check_docker_availability(docker_image=DEFAULT_SANDBOX_IMAGE)


def test_missing_docker_never_falls_back_to_host():
    with patch(
        "evaluation.code_executor.check_docker_availability",
        return_value=DockerStatus(available=False, reason="Simulated missing Docker."),
    ):
        res = evaluate_code_response(
            "```python\ndef add(a, b):\n    return a + b\n```",
            test_spec={"function_name": "add", "test_cases": [{"args": [1, 2], "expected": 3}]},
        )
    assert res.syntax_valid is True
    assert res.executed is False
    assert res.status == "sandbox_unavailable"


def test_docker_client_env_excludes_secrets(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_SUPER_SECRET_DO_NOT_LEAK")
    monkeypatch.setenv("MY_CUSTOM_SECRET", "topsecret123")
    env = _build_docker_client_env(r"C:\Docker\docker.exe")
    assert "GROQ_API_KEY" not in env
    assert "MY_CUSTOM_SECRET" not in env
    assert "PATH" in env


@pytest.mark.skipif(
    not (_docker_ready().available and _docker_ready().image_available is not False),
    reason="Docker Engine or playground-python-sandbox:latest image unavailable",
)
def test_real_docker_sandbox_basic_nested_float_and_exceptions():
    code_md = (
        "```python\n"
        "def solve(a, b):\n"
        "    if b == 0:\n"
        "        raise ValueError('zero')\n"
        "    return {'sum': a + b, 'ratio': a / b}\n"
        "```"
    )
    res = evaluate_code_response(
        code_md,
        test_spec={
            "function_name": "solve",
            "float_tol": 1e-6,
            "test_cases": [
                {"description": "normal", "args": [1, 2], "expected": {"sum": 3, "ratio": 0.5}},
                {"description": "float tol", "args": [1, 3], "expected": {"sum": 4, "ratio": 0.3333333}},
                {"description": "exception", "args": [1, 0], "expect_exception": "ValueError"},
            ],
        },
        docker_image=DEFAULT_SANDBOX_IMAGE,
        timeout_seconds=10,
    )
    assert res.executed is True
    assert res.status == "passed"
    assert res.passed_count == 3
    assert res.failed_count == 0
    assert res.pass_percentage == 100.0


@pytest.mark.skipif(
    not (_docker_ready().available and _docker_ready().image_available is not False),
    reason="Docker Engine or playground-python-sandbox:latest image unavailable",
)
def test_real_docker_sandbox_timeout_and_cleanup():
    loop_md = "```python\ndef hang():\n    while True:\n        pass\n```"
    res = evaluate_code_response(
        loop_md,
        test_spec={"function_name": "hang", "test_cases": [{"description": "infinite", "args": [], "expected": 1}]},
        docker_image=DEFAULT_SANDBOX_IMAGE,
        timeout_seconds=2,
    )
    assert res.executed is True
    assert res.status == "timeout"
    assert res.pass_percentage == 0.0

    # Verify no lingering ai-eval-* containers remain
    docker_path = find_docker_executable()
    proc = subprocess.run(
        [docker_path, "ps", "-a", "--filter", "name=ai-eval-", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
        env=_build_docker_client_env(docker_path),
    )
    assert proc.stdout.strip() == ""


@pytest.mark.skipif(
    not (_docker_ready().available and _docker_ready().image_available is not False),
    reason="Docker Engine or playground-python-sandbox:latest image unavailable",
)
def test_real_docker_sandbox_security_restrictions(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_SHOULD_NEVER_ENTER_CONTAINER")
    docker_path = find_docker_executable()
    client_env = _build_docker_client_env(docker_path)
    probe_script = (
        "import json, os, socket, sys\n"
        "results = {'uid': os.getuid(), 'groq_key_present': 'GROQ_API_KEY' in os.environ, 'py': sys.version.split()[0]}\n"
        "try:\n"
        "    open('/root_write_test.txt', 'w').write('x')\n"
        "    results['rootfs_writable'] = True\n"
        "except OSError:\n"
        "    results['rootfs_writable'] = False\n"
        "try:\n"
        "    s = socket.create_connection(('1.1.1.1', 53), timeout=1)\n"
        "    s.close()\n"
        "    results['network_reachable'] = True\n"
        "except OSError:\n"
        "    results['network_reachable'] = False\n"
        "print(json.dumps(results))\n"
    )
    cmd = [
        docker_path, "run", "--rm",
        "--network", "none",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m",
        "--user", "65534:65534",
        "--memory", "128m",
        "--cpus", "0.5",
        "--pids-limit", "64",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "-w", "/tmp",
        DEFAULT_SANDBOX_IMAGE,
        "python", "-I", "-B", "-c", probe_script,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False, env=client_env)
    assert proc.returncode == 0, proc.stderr
    import json
    info = json.loads(proc.stdout.strip())
    assert info["uid"] == 65534
    assert info["groq_key_present"] is False
    assert info["rootfs_writable"] is False
    assert info["network_reachable"] is False
    assert info["py"].startswith("3.11")
