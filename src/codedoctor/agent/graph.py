from __future__ import annotations

import difflib
import hashlib
from typing import Literal

from langgraph.graph import END, START, StateGraph

from codedoctor.agent.patcher import Patcher
from codedoctor.agent.safety import validate_patch
from codedoctor.agent.state import RepairState
from codedoctor.sandbox.docker_runner import DockerSandboxRunner
from codedoctor.sandbox.models import SandboxRequest
from codedoctor.memory.playbook import FixPattern, FixPlaybook


def _hash_output(stdout: str, stderr: str) -> str:
    return hashlib.sha256(f"{stdout}\n{stderr}".strip().encode()).hexdigest()[:16]


def _compute_diff(original: dict[str, str], updated: dict[str, str]) -> str:
    chunks: list[str] = []
    for path, old_text in original.items():
        new_text = updated.get(path, old_text)
        if old_text != new_text:
            diff = difflib.unified_diff(
                old_text.splitlines(keepends=True),
                new_text.splitlines(keepends=True),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
            )
            chunks.append("".join(diff))
    return "\n".join(chunks)



def build_repair_graph(runner: DockerSandboxRunner, patcher: Patcher, playbook: FixPlaybook | None = None):
    def reproduce(state: RepairState) -> RepairState:
        res = runner.run(
            SandboxRequest(
                source_files=state["source_files"],
                test_files=state["test_files"],
            )
        )
        return {
            "current_source_files": dict(state["source_files"]),
            "attempt": 0,
            "last_result": res,
            "traceback_hashes": [_hash_output(res.stdout, res.stderr)],
            "history": [],
            "status": "ALREADY_PASSING" if res.passed else "FAILED_MAX_RETRIES",
            "unified_diff": "",
        }

    def route_after_reproduce(state: RepairState) -> Literal["propose_patch", "finalize"]:
        return "finalize" if state["last_result"].passed else "propose_patch"

    def propose_patch(state: RepairState) -> RepairState:
        res = state["last_result"]
        tb = f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"

        if state.get("safety_error"):
            tb += f"\nPREVIOUS SAFETY REJECTION: {state['safety_error']}"

        if playbook is not None:
            hints = playbook.retrieve(tb, k=2)
            if hints:
                hint_block = "\n\n".join(
                    f"- Root cause: {h.root_cause}\n  Fix: {h.explanation}\n  Diff:\n{h.unified_diff}"
                    for h in hints
                )
                tb += f"\n\nPAST VERIFIED FIX PATTERNS (for reference):\n{hint_block}"

        proposal = patcher.propose(
            source_files=state["current_source_files"],
            test_files=state["test_files"],
            traceback_text=tb,
            history=state.get("history", []),
        )
        return {
            "attempt": state["attempt"] + 1,
            "last_proposal": proposal,
            "safety_error": None,
        }
    def safety_gate(state: RepairState) -> RepairState:
        proposal = state["last_proposal"]
        err = validate_patch(state["source_files"], proposal.patched_files)
        if err:
            history = [*state["history"], f"Attempt {state['attempt']} rejected by safety: {err}"]
            return {"safety_error": err, "history": history, "status": "FAILED_SAFETY"}

        merged = {**state["source_files"], **proposal.patched_files}
        return {"current_source_files": merged, "safety_error": None}

    def route_after_safety(
        state: RepairState,
    ) -> Literal["verify_patch", "propose_patch", "finalize"]:
        if not state.get("safety_error"):
            return "verify_patch"
        if state["attempt"] >= state.get("max_retries", 3):
            return "finalize"
        return "propose_patch"

    def verify_patch(state: RepairState) -> RepairState:
        res = runner.run(
            SandboxRequest(
                source_files=state["current_source_files"],
                test_files=state["test_files"],
            )
        )
        tb_hash = _hash_output(res.stdout, res.stderr)
        hashes = [*state["traceback_hashes"], tb_hash]
        history = [
            *state["history"],
            f"Attempt {state['attempt']} ({'PASS' if res.passed else 'FAIL'}): {state['last_proposal'].explanation}",
        ]
        status = "FIXED" if res.passed else state["status"]
        return {
            "last_result": res,
            "traceback_hashes": hashes,
            "history": history,
            "status": status,
        }

    def route_after_verify(state: RepairState) -> Literal["propose_patch", "finalize"]:
        if state["last_result"].passed:
            return "finalize"
        if state["attempt"] >= state.get("max_retries", 3):
            return "finalize"
        # Stuck-loop guard: abort if the last two failures have identical tracebacks
        hashes = state["traceback_hashes"]
        if len(hashes) >= 3 and hashes[-1] == hashes[-2]:
            return "finalize"
        return "propose_patch"

    def finalize(state: RepairState) -> RepairState:
        status = state["status"]
        hashes = state.get("traceback_hashes", [])
        if (
            status not in ("ALREADY_PASSING", "FIXED", "FAILED_SAFETY")
            and len(hashes) >= 3
            and hashes[-1] == hashes[-2]
        ):
            status = "FAILED_STUCK_LOOP"

        diff = (
            _compute_diff(state["source_files"], state["current_source_files"])
            if status == "FIXED"
            else ""
        )
        if status == "FIXED" and playbook is not None and state.get("last_proposal") is not None:
            initial_res = state["last_result"]
            proposal = state["last_proposal"]
            playbook.record(
                FixPattern(
                    error_signature=f"{initial_res.stdout}\n{initial_res.stderr}",
                    root_cause=proposal.root_cause,
                    explanation=proposal.explanation,
                    unified_diff=diff,
                )
            )
        return {"status": status, "unified_diff": diff}

    builder = StateGraph(RepairState)
    builder.add_node("reproduce", reproduce)
    builder.add_node("propose_patch", propose_patch)
    builder.add_node("safety_gate", safety_gate)
    builder.add_node("verify_patch", verify_patch)
    builder.add_node("finalize", finalize)

    builder.add_edge(START, "reproduce")
    builder.add_conditional_edges("reproduce", route_after_reproduce)
    builder.add_edge("propose_patch", "safety_gate")
    builder.add_conditional_edges("safety_gate", route_after_safety)
    builder.add_conditional_edges("verify_patch", route_after_verify)
    builder.add_edge("finalize", END)

    return builder.compile()
