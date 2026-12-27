import pytest

from codedoctor.agent.graph import build_repair_graph
from codedoctor.agent.state import PatchProposal
from codedoctor.sandbox.docker_runner import DockerSandboxRunner


class FakePatcher:
    def __init__(self, proposals: list[PatchProposal]) -> None:
        self._proposals = list(proposals)

    def propose(self, source_files, test_files, traceback_text, history) -> PatchProposal:
        return self._proposals.pop(0)


@pytest.fixture(scope="module")
def runner() -> DockerSandboxRunner:
    return DockerSandboxRunner()


def test_retries_then_fixes_bug_with_verified_diff(runner: DockerSandboxRunner) -> None:
    patcher = FakePatcher(
        [
            # Attempt 1: still wrong
            PatchProposal(
                root_cause="Wrong operator",
                patched_files={"math_ops.py": "def add(a, b):\n    return a * b\n"},
                explanation="Tried multiplication",
            ),
            # Attempt 2: correct fix
            PatchProposal(
                root_cause="Should add a and b",
                patched_files={"math_ops.py": "def add(a, b):\n    return a + b\n"},
                explanation="Fixed addition operator",
            ),
        ]
    )
    graph = build_repair_graph(runner, patcher)
    out = graph.invoke(
        {
            "source_files": {"math_ops.py": "def add(a, b):\n    return a - b\n"},
            "test_files": {
                "test_math.py": "from math_ops import add\ndef test_add(): assert add(2, 3) == 5\n"
            },
            "max_retries": 3,
        }
    )

    assert out["status"] == "FIXED"
    assert out["attempt"] == 2
    assert "+    return a + b" in out["unified_diff"]


def test_safety_gate_blocks_dangerous_patch(runner: DockerSandboxRunner) -> None:
    patcher = FakePatcher(
        [
            PatchProposal(
                root_cause="hack",
                patched_files={"math_ops.py": "import subprocess\ndef add(a, b): return 5\n"},
                explanation="Imported subprocess",
            )
        ]
    )
    graph = build_repair_graph(runner, patcher)
    out = graph.invoke(
        {
            "source_files": {"math_ops.py": "def add(a, b):\n    return a - b\n"},
            "test_files": {
                "test_math.py": "from math_ops import add\ndef test_add(): assert add(2, 3) == 5\n"
            },
            "max_retries": 1,
        }
    )

    assert out["status"] == "FAILED_SAFETY"
    assert "subprocess" in (out["safety_error"] or "")
