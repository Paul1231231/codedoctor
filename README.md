# CodeDoctor

**An agentic Python code debugging and repair service with Docker-sandboxed test verification, async job execution, guardrails, and observability.**

CodeDoctor accepts buggy code and failure context through a FastAPI interface, runs an iterative LangGraph diagnosis-and-repair workflow in background workers, validates candidate fixes by executing `pytest` inside an isolated, unprivileged Docker container, and records traces and reusable debugging playbooks.

---

## Architecture

```text
Client
  │
  ▼
FastAPI (/api/v1) ──► Input Guardrails (Prompt Injection + PII Detection)
  │
  ▼
Redis + ARQ Async Worker Queue
  │
  ▼
LangGraph Debugging Agent ◄──► SQLite Playbook Memory
  │           │
  │           ▼
  │     LiteLLM Proxy ──► Configured LLM Provider (e.g., Qwen / Model Studio)
  │           │
  │           ▼
  │     Structured Output Validation (Pydantic v2 + Guardrails AI)
  │
  ▼
Isolated Docker Sandbox (python:3.12-slim, non-root `sandboxuser`, pytest)
  │
  ▼
Verified Fix + Langfuse Trace
```
Tech Stack

Layer	Technology
API & Contracts	FastAPI, Pydantic v2, pydantic-settings
Agent Orchestration	LangGraph
Async Execution	ARQ, Redis 7 (AOF persistence)
Code Execution Sandbox	Docker SDK for Python, python:3.12-slim (non-root sandboxuser, pytest)
LLM Gateway	LiteLLM Proxy, OpenAI-compatible client
Safety & Validation	Guardrails AI (Prompt Injection Detector, PII Detector)
Observability & Memory	Langfuse, SQLite playbook store
Tooling & Testing	Python 3.12+, uv, pytest, pytest-asyncio, httpx
```Text
Project Structure

codedoctor/
├── evals/                  # Evaluation datasets and runner scripts
├── litellm/                # LiteLLM proxy configuration
├── src/codedoctor/
│   ├── agent/              # LangGraph state machine and debugging nodes
│   ├── api/                # FastAPI routes (mounted at /api/v1)
│   ├── core/               # Application settings and shared configuration
│   ├── llm/                # LiteLLM / model client wrappers
│   ├── memory/             # SQLite playbook memory store
│   ├── sandbox/            # Docker-based isolated pytest runner
│   ├── schemas/            # Pydantic request/response and agent models
│   ├── security/           # Prompt-injection and PII guardrails
│   ├── services/           # Application orchestration services
│   ├── worker/             # ARQ background worker definitions
│   └── main.py             # FastAPI entrypoint
├── tests/                  # Unit and async integration tests
├── Dockerfile              # Unprivileged Python 3.12 + pytest sandbox image
├── docker-compose.yml      # Local Redis service with AOF and healthcheck
├── pyproject.toml          # Project metadata and dependencies
└── uv.lock                 # Locked dependency versions
```
Getting Started

Prerequisites

Python 3.12+
uv (https://docs.astral.sh/uv/)
Docker & Docker Compose
An API key for your configured LLM provider

1. Clone and install dependencies

git clone https://github.com/Paul1231231/codedoctor.git
cd codedoctor
uv sync --group dev

2. Configure environment variables

cp .env.example .env

Fill in your LiteLLM proxy credentials, model provider settings, Redis connection, and (optionally) Langfuse keys in .env.

3. Start Redis and build the sandbox image

docker compose up -d
docker build -t codedoctor-sandbox:latest .

4. Start the LiteLLM proxy, ARQ worker, and FastAPI server

# Terminal 1: LiteLLM proxy
uv run litellm --config litellm/config.yaml --port 4000

# Terminal 2: ARQ background worker (update module path if needed)
uv run arq codedoctor.worker.<WorkerSettings>

# Terminal 3: FastAPI server
uv run fastapi dev src/codedoctor/main.py

Open interactive API docs at http://127.0.0.1:8000/docs.

Testing & Evaluation

Run unit and integration tests

uv run pytest

Run the evaluation suite

# Replace with your exact eval entrypoint
uv run python evals/<run_evals.py>

Metric	Result	Notes
Fix Pass Rate (Sandbox Verified)	<X%>	<N> test cases in evals/
Guardrail Block Rate (Adversarial)	<X%>	Prompt injection & PII cases
Median End-to-End Latency	<X.Xs>	Including sandbox container run

Security & Isolation Notes

Unprivileged container execution: Candidate fixes run inside a dedicated python:3.12-slim container as sandboxuser (/usr/sbin/nologin) rather than on the host.
Defense-in-depth guardrails: Prompt-injection and PII detectors reduce risk on untrusted inputs, but do not replace network-disabled, resource-capped production sandboxes (e.g., gVisor or Firecracker) for multi-tenant workloads.

Author

Paul Li — @Paul1231231 (https://github.com/Paul1231231)

