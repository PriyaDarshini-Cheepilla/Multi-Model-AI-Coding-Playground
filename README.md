# Multi-Model AI Coding & Evaluation Playground

A production-minded AI engineering and benchmarking platform built with **Python**, **Streamlit**, **GroqCloud API**, **SQLite**, **Pandas**, **Plotly**, **Radon**, **Flake8**, **ReportLab**, and **Pytest**.

---

## Problem Statement

Evaluating LLM performance on software engineering tasks using ad-hoc prompts makes it hard to compare correctness, code quality, speed, reliability, and cost objectively. This platform provides a reproducible, persistent workbench for multi-model coding benchmarks, static analysis, isolated test execution, bias-reduced blind human ratings, structured AI-as-a-Judge scoring, and executive reporting.

---

## Key Features

- **9-Page Developer Workbench**: Home, AI Playground, Benchmark Center, Code Evaluation, Model Leaderboard, Analytics Dashboard, Evaluation History, Reports, and Settings.
- **100-Question Structured Benchmark Dataset**: Handcrafted unique questions across 8 categories (Python Programming 20, Data Structures 15, Algorithms 15, Debugging 15, SQL 10, Logical Reasoning 10, Code Optimization 10, Software Engineering 5) and 3 difficulties (Easy, Medium, Hard).
- **Concurrent Multi-Model Benchmarking**: Parallel execution via `ThreadPoolExecutor` with configurable batch concurrency, inter-batch rate-limit pacing, retry/backoff, pause/cancel, and safe resume.
- **Automated Code Evaluation & Static Analysis**: Smart multi-block Python extraction, AST syntax validation, `radon` cyclomatic complexity & maintainability index, `flake8` PEP 8 checks, float-tolerance & exception test comparators, and hardened Docker-isolated test execution.
- **Human, Blind & AI-as-a-Judge Evaluation**:
  - Weighted human ratings (1–10) with written feedback.
  - Randomized, identity-hidden blind evaluation sessions to reduce bias.
  - Optional AI-as-a-Judge with strict Pydantic JSON schema validation.
  - Heuristic reliability evaluation findings (explicitly labelled as findings, not guaranteed hallucination detection).
- **Professional Analytics & Exports**: 10 interactive Plotly charts, category/metric leaderboard with sample-size confidence labels, model comparison insights (measured vs subjective), and real **CSV**, **JSON**, and **PDF** exports.
- **Non-Destructive SQLite Persistence**: Idempotent schema migrations (`v1 → v2`), foreign keys, transactions, integrity checks, and hot database backups.

---

## Architecture

```mermaid
flowchart LR
    UI["Streamlit UI (9 Pages)"] --> PG["AI Playground"]
    UI --> BM["Benchmark Center"]
    UI --> CE["Code Evaluation"]
    UI --> LB["Leaderboard & Analytics"]
    UI --> EV["Blind Eval & AI Judge"]
    UI --> RP["Reports (CSV / JSON / PDF)"]

    PG --> PR["GroqProvider / DemoProvider\n(ThreadPoolExecutor)"]
    BM --> ENG["BenchmarkEngine\n(100-Question Dataset)"]
    ENG --> PR
    ENG --> EX["Code Executor\n(AST + Docker Sandbox)"]
    ENG --> QA["Static Quality\n(Radon + Flake8)"]
    ENG --> REL["Reliability Checks"]
    EV --> JD["AI Judge (Pydantic JSON)"]

    PR --> DB[("SQLite Database\n(Migrations v1 + v2)")]
    ENG --> DB
    JD --> DB
    DB --> LB
    DB --> RP
```

---

## Technology Stack

- **Language**: Python 3.10+ (tested on Python 3.11.7)
- **UI**: Streamlit (`>=1.38.0`)
- **AI Provider**: GroqCloud API (`groq` Python SDK)
- **Concurrency**: `concurrent.futures.ThreadPoolExecutor`
- **Database**: SQLite with parameterized SQL & non-destructive migrations
- **Static Analysis**: `ast`, `radon`, `flake8`
- **Validation**: Pydantic v2
- **Analytics & Viz**: Pandas & Plotly
- **Exports**: CSV, JSON, ReportLab PDF
- **Testing**: Pytest

---

## Folder Structure

```text
multi-model-ai-playground/
├── app.py                        # 9-page Streamlit entry point & AI Playground
├── config.py                     # Env config, defaults, task categories, weights
├── requirements.txt              # Compatible dependencies
├── Dockerfile                    # Non-root Streamlit deployment container
├── docker-compose.yml            # Local/cloud container orchestration
├── docker/
│   └── Dockerfile.sandbox        # Hardened minimal sandbox image for code tests
├── benchmarks/
│   ├── dataset.py                # 100-question validator & idempotent DB seeder
│   ├── questions_part1.py        # Python (20), Data Structures (15), Algorithms (15)
│   ├── questions_part2.py        # Debugging (15), SQL (10), Logic (10), Opt (10), SWE (5)
│   └── engine.py                 # Concurrent runner with pause/cancel/resume
├── database/
│   ├── schema.py                 # Core (v1) & Benchmarking (v2) SQLite schemas
│   ├── migrations.py             # Non-destructive schema migration runner
│   └── db.py                     # CRUD manager, integrity checks, backup, analytics DF
├── evaluation/
│   ├── code_executor.py          # Multi-block extractor, AST check, float-tol Docker runner
│   ├── code_quality.py           # Static quality analysis (AST, radon, flake8)
│   ├── reliability.py            # Heuristic reliability findings
│   ├── evaluator.py              # Weighted human evaluation scoring
│   ├── ai_judge.py               # Pydantic-validated AI-as-a-Judge evaluator
│   ├── scoring.py                # Final /100 benchmark score & blind labeling
│   └── metrics.py                # Leaderboards, highlights, strengths/weaknesses
├── models/
│   ├── base.py                   # Provider ABC & ModelConfig/ModelResponse
│   ├── groq_provider.py          # Official Groq SDK + Demo provider + retries
│   └── model_registry.py         # SQLite-backed configurable model/pricing registry
├── ui/
│   ├── home.py                   # Platform overview & readiness
│   ├── comparison.py             # Side-by-side response cards & ratings
│   ├── benchmark.py              # Benchmark Center UI
│   ├── code_eval.py              # Code Evaluation Workbench UI
│   ├── leaderboard.py            # Model Leaderboard UI
│   ├── dashboard.py              # 10-chart Analytics Dashboard UI
│   ├── history.py                # Prompt, Human, Blind & AI Judge History UI
│   ├── reports.py                # Comparison Reports & CSV/JSON/PDF Exports UI
│   └── settings.py               # API status, judge, models, pricing, DB tools
├── utils/
│   ├── cost_calculator.py        # Configurable USD/1M-token cost estimator
│   ├── exporter.py               # CSV, JSON, and ReportLab PDF generators
│   └── helpers.py                # Masking, redaction, extraction, formatting
├── sample_tasks/
│   └── tasks.py                  # 16 quick-load Playground tasks
└── tests/
    ├── test_models.py
    ├── test_evaluation.py
    ├── test_database.py
    ├── test_cost_calculator.py
    ├── test_benchmarks.py
    ├── test_quality_and_judge.py
    └── test_exports_and_migrations.py
```

---

## Installation & Configuration

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Set your GroqCloud API key in `.env`:

```env
GROQ_API_KEY=your_groq_api_key_here
DEMO_MODE=false
DATABASE_PATH=data/playground.db
REQUEST_TIMEOUT_SECONDS=60
MAX_RETRIES=2
```

Run locally:

```powershell
streamlit run app.py
```

### Default Verified GroqCloud Models

| Model | Model ID | Input \$/1M | Output \$/1M |
| :--- | :--- | ---: | ---: |
| GPT-OSS 120B | `openai/gpt-oss-120b` | \$0.33 | \$0.71 |
| GPT-OSS 20B | `openai/gpt-oss-20b` | \$0.17 | \$0.36 |
| Qwen 3.8 27B | `qwen/qwen3.8-27b` | \$0.80 | \$4.00 |

All model IDs, parameters, and pricing rates are editable at runtime in **Settings** and persist in SQLite.

---

## Evaluation Methodology & Formulas

### 1. Human Evaluation Score (1–10)
$$\text{Human Score} = (\text{Correctness} \times 0.40) + (\text{Code Quality} \times 0.25) + (\text{Clarity} \times 0.15) + (\text{Usefulness} \times 0.20)$$

### 2. Final Benchmark Score (Normalized 0–100)
Default weights:
- **Automated Test Pass Rate**: 40%
- **Static Code Quality**: 20%
- **Correctness**: 20%
- **Clarity**: 10%
- **Efficiency (Latency)**: 10%

Missing metrics are **kept separate (`None`)** and never silently treated as `0` or `100`. The final score normalizes across only the available weighted components, and reports confidence levels (`Low < 10`, `Moderate 10–29`, `High ≥ 30` samples).

### 3. AI-as-a-Judge & Bias Reduction
- Blind response labels (`Response A`, `B`, `C`...) and randomized ordering.
- Strict Pydantic JSON validation (`correctness`, `completeness`, `code_quality`, `logical_consistency`, `clarity`, `instruction_adherence`, `overall_score`, `reliability_findings`, `explanation`).
- Authoritative test execution results passed when available; judge explicitly instructed never to invent test results.
- Human, AI Judge, and objective measured metrics are stored and displayed separately.

---

## Security Design

- **Secret Protection**: `.env`, `*.db`, `data/`, `.venv/`, logs, and `.streamlit/secrets.toml` are excluded via `.gitignore`. UI masks API keys and redacts secrets from errors.
- **Isolated Code Execution**: Generated code is **never** executed inside Streamlit or an unrestricted host subprocess. When Docker is available, tests run inside an ephemeral container with `--network none`, `--read-only`, `--tmpfs /tmp:rw,noexec,nosuid,size=32m`, `--user 65534:65534`, `--memory 128m`, `--cpus 0.5`, `--pids-limit 64`, `--cap-drop ALL`, `--security-opt no-new-privileges`, stripped environment variables, and strict timeouts.
- **Safe Fallback**: If Docker is unavailable, automated execution is disabled with a clear warning while AST syntax checks and static analysis (`radon`/`flake8`) remain available.
- **Database Safety**: Parameterized SQL queries, transactions, foreign keys, non-destructive migrations, integrity checks, and hot backup snapshots.

---

## Deployment

### Docker Compose (Streamlit App)

```bash
docker compose up --build -d
```

### Build Optional Isolated Sandbox Image

```bash
docker build -f docker/Dockerfile.sandbox -t python:3.11-slim .
```

*(Note: Cloud platforms that do not expose a Docker daemon to the app container will safely run in static-analysis-only mode for generated code.)*

---

## Testing

All tests run without real API keys or network access:

```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## Known Limitations

- **Docker Code Execution on Host**: Requires Docker Engine/Desktop running on the host. When absent, test execution is disabled by design (no unrestricted subprocess fallback).
- **Heuristic Reliability Checks**: Flag structural/claim issues to aid review; they are **not** guaranteed hallucination detection.
- **Configurable Pricing**: Estimated costs rely on user-configurable USD/1M-token rates and actual Groq usage metadata; check GroqCloud for live billing rates.
- **Small Sample Confidence**: Leaderboard confidence badges warn when `N < 10`.

---

## Screenshots

*(Add screenshots of Home, AI Playground, Benchmark Center, Code Evaluation, Leaderboard, Analytics Dashboard, Blind Evaluation, Reports, and Settings.)*

---

## Future Improvements

- Additional LLM providers (OpenAI, Anthropic, Gemini, local Ollama).
- Multi-turn debugging/repair benchmark loops.
- Asynchronous worker queue (Celery/Redis) for large unattended 100-question full-suite runs.
- Pairwise ELO rating system across blind human comparisons.
