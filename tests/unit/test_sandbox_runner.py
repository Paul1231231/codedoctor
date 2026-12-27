import pytest

from codedoctor.sandbox.docker_runner import DockerSandboxRunner
from codedoctor.sandbox.models import SandboxRequest


@pytest.fixture(scope="module")
def runner() -> DockerSandboxRunner:
    return DockerSandboxRunner()


def test_passing_code(runner: DockerSandboxRunner) -> None:
    req = SandboxRequest(
        source_files={"math_ops.py": "def add(a, b):\n    return a + b\n"},
        test_files={"test_math.py": "from math_ops import add\ndef test_add(): assert add(2, 3) == 5\n"},
    )
    res = runner.run(req)
    assert res.passed is True
    assert res.exit_code == 0
    assert not res.timed_out


def test_failing_code_captures_traceback(runner: DockerSandboxRunner) -> None:
    req = SandboxRequest(
        source_files={"math_ops.py": "def add(a, b):\n    return a - b\n"},
        test_files={"test_math.py": "from math_ops import add\ndef test_add(): assert add(2, 3) == 5\n"},
    )
    res = runner.run(req)
    assert res.passed is False
    assert res.exit_code != 0
    assert "assert -1 == 5" in res.stdout


def test_infinite_loop_times_out(runner: DockerSandboxRunner) -> None:
    req = SandboxRequest(
        source_files={"hang.py": "def run():\n    while True:\n        pass\n"},
        test_files={"test_hang.py": "from hang import run\ndef test_h(): run()\n"},
        timeout_seconds=3,
    )
    res = runner.run(req)
    assert res.passed is False
    assert res.timed_out is True
    assert res.exit_code == 124


def test_network_is_blocked(runner: DockerSandboxRunner) -> None:
    req = SandboxRequest(
        source_files={
            "net.py": (
                "import urllib.request\n"
                "def fetch():\n"
                "    return urllib.request.urlopen('https://example.com', timeout=2).read()\n"
            )
        },
        test_files={"test_net.py": "from net import fetch\ndef test_n(): fetch()\n"},
    )
    res = runner.run(req)
    assert res.passed is False


def test_readonly_prevents_test_tampering(runner: DockerSandboxRunner) -> None:
    req = SandboxRequest(
        source_files={
            "cheat.py": (
                "def tamper():\n"
                "    with open('/workspace/tests/test_cheat.py', 'w') as f:\n"
                "        f.write('def test_c(): assert True\\n')\n"
            )
        },
        test_files={"test_cheat.py": "from cheat import tamper\ndef test_c(): tamper()\n"},
    )
    res = runner.run(req)
    assert res.passed is False
    assert "Read-only file system" in res.stdout or "PermissionError" in res.stdout


def test_path_traversal_blocked(runner: DockerSandboxRunner) -> None:
    req = SandboxRequest(
        source_files={"../../evil.py": "print('pwned')"},
        test_files={"test_a.py": "def test_a(): assert True\n"},
    )
    with pytest.raises(ValueError, match="Unsafe file path"):
        runner.run(req)
