from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import docker
from docker.errors import APIError, ContainerError
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import ReadTimeout
from codedoctor.sandbox.models import SandboxRequest, SandboxResult

MAX_OUTPUT_CHARS = 8_000


def _safe_write_files(base_dir: Path, files: dict[str, str]) -> None:
    """Write files safely while blocking path-traversal attempts (e.g., '../')."""
    base_resolved = base_dir.resolve()
    for rel_path, content in files.items():
        target = (base_resolved / rel_path).resolve()
        if not str(target).startswith(str(base_resolved) + os.sep):
            raise ValueError(f"Unsafe file path detected: {rel_path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


class DockerSandboxRunner:
    """Runs untrusted Python code and pytest suites in ephemeral, hardened containers."""

    def __init__(self, image: str = "codedoctor-sandbox:latest") -> None:
        self.image = image
        self.client = docker.from_env()

    def run(self, req: SandboxRequest) -> SandboxResult:
        start = time.perf_counter()
        container = None

        with tempfile.TemporaryDirectory(prefix="codedoctor_sbx_") as tmpdir:
            root = Path(tmpdir)
            src_dir = root / "src"
            tests_dir = root / "tests"
            src_dir.mkdir()
            tests_dir.mkdir()

            _safe_write_files(src_dir, req.source_files)
            _safe_write_files(tests_dir, req.test_files)

            try:
                container = self.client.containers.run(
                    image=self.image,
                    command=["pytest", "-q", "--tb=short", "/workspace/tests"],
                    detach=True,
                    working_dir="/workspace",
                    environment={
                        "PYTHONPATH": "/workspace/src",
                        "PYTHONDONTWRITEBYTECODE": "1",
                    },
                    volumes={
                        str(src_dir): {"bind": "/workspace/src", "mode": "ro"},
                        str(tests_dir): {"bind": "/workspace/tests", "mode": "ro"},
                    },
                    tmpfs={"/tmp": "rw,noexec,nosuid,size=64m"},
                    network_mode="none",
                    mem_limit="256m",
                    memswap_limit="256m",
                    nano_cpus=500_000_000,  # 0.5 vCPU
                    pids_limit=64,
                    read_only=True,
                    cap_drop=["ALL"],
                    security_opt=["no-new-privileges:true"],
                )

                timed_out = False
                try:
                    wait_res = container.wait(timeout=req.timeout_seconds)
                    exit_code = int(wait_res.get("StatusCode", 1))
                except (ReadTimeout, RequestsConnectionError, TimeoutError):
                    timed_out = True
                    exit_code = 124  # Standard timeout exit code
                    container.kill()

                stdout = _truncate(
                    container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
                )
                stderr = _truncate(
                    container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")
                )

                duration_ms = int((time.perf_counter() - start) * 1000)
                return SandboxResult(
                    passed=(exit_code == 0 and not timed_out),
                    exit_code=exit_code,
                    timed_out=timed_out,
                    stdout=stdout,
                    stderr=stderr,
                    duration_ms=duration_ms,
                )

            except (APIError, ContainerError) as exc:
                duration_ms = int((time.perf_counter() - start) * 1000)
                return SandboxResult(
                    passed=False,
                    exit_code=1,
                    stderr=f"Sandbox runtime error: {exc}",
                    duration_ms=duration_ms,
                )
            finally:
                if container is not None:
                    try:
                        container.remove(force=True)
                    except APIError:
                        pass
