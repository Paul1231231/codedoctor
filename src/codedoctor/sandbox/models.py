from pydantic import BaseModel, Field


class SandboxRequest(BaseModel):
    """Files and command to execute inside an isolated container."""

    source_files: dict[str, str] = Field(
        ..., description="Relative file paths under src/ mapped to file contents."
    )
    test_files: dict[str, str] = Field(
        ..., description="Relative file paths under tests/ mapped to test contents."
    )
    timeout_seconds: int = Field(default=15, ge=1, le=60)


class SandboxResult(BaseModel):
    """Deterministic execution outcome returned to the agent loop."""

    passed: bool
    exit_code: int
    timed_out: bool = False
    stdout: str = ""
    stderr: str = ""
    duration_ms: int
