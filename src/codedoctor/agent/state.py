from __future__ import annotations

from typing import Literal, TypedDict
from pydantic import BaseModel, Field

from codedoctor.sandbox.models import SandboxResult


class PatchProposal(BaseModel):
    """Strict structured output returned by the Patch Agent."""

    root_cause: str = Field(..., description="Concise explanation of why the tests failed.")
    patched_files: dict[str, str] = Field(
        ..., description="Modified source file paths mapped to their complete fixed content."
    )
    explanation: str = Field(..., description="Brief summary of the fix applied.")


class RepairState(TypedDict, total=False):
    # Inputs
    source_files: dict[str, str]
    test_files: dict[str, str]
    max_retries: int

    # Working state
    current_source_files: dict[str, str]
    attempt: int
    last_result: SandboxResult | None
    last_proposal: PatchProposal | None
    safety_error: str | None
    traceback_hashes: list[str]
    history: list[str]

    # Outputs
    status: Literal[
        "ALREADY_PASSING",
        "FIXED",
        "FAILED_MAX_RETRIES",
        "FAILED_STUCK_LOOP",
        "FAILED_SAFETY",
    ]
    unified_diff: str
