from __future__ import annotations

import json
import os
from typing import Protocol

import litellm

from codedoctor.agent.state import PatchProposal

SYSTEM_PROMPT = (
    "You are CodeDoctor, a senior Python debugging agent. "
    "Fix the failing source files so all unit tests pass. "
    "Never modify test files. Return valid JSON matching the PatchProposal schema."
)


class Patcher(Protocol):
    def propose(
        self,
        source_files: dict[str, str],
        test_files: dict[str, str],
        traceback_text: str,
        history: list[str],
    ) -> PatchProposal: ...


class LiteLLMPatcher:
    """Calls your configured LiteLLM Proxy (or Model Studio directly) with Pydantic output."""

    def __init__(
        self,
        model: str | None = None,
        api_base: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.0,
    ) -> None:
        raw_model = model or os.getenv("MODEL_NAME", "codedoctor-qwen")
        self.model = raw_model if "/" in raw_model else f"openai/{raw_model}"

        raw_base = (
            api_base
            or os.getenv("LITELLM_API_URL")
            or os.getenv("MODEL_API_URL")
        )
        if raw_base and not raw_base.rstrip("/").endswith("/v1"):
            raw_base = f"{raw_base.rstrip('/')}/v1"
        self.api_base = raw_base

        self.api_key = (
            api_key
            or os.getenv("LITELLM_API_KEY")
            or os.getenv("MODEL_API_KEY")
        )
        if not self.api_key:
            raise RuntimeError(
                "Missing API key: set LITELLM_API_KEY or MODEL_API_KEY in .env"
            )
        self.temperature = temperature
    def propose(
        self,
        source_files: dict[str, str],
        test_files: dict[str, str],
        traceback_text: str,
        history: list[str],
    ) -> PatchProposal:
        user_payload = json.dumps(
            {
                "source_files": source_files,
                "test_files": test_files,
                "latest_traceback": traceback_text,
                "previous_attempts": history,
            },
            indent=2,
        )
        resp = litellm.completion(
            model=self.model,
            api_base=self.api_base,
            api_key=self.api_key,
            temperature=self.temperature,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_payload},
            ],
            response_format=PatchProposal,
        )
        content = resp.choices[0].message.content
        return PatchProposal.model_validate_json(content)