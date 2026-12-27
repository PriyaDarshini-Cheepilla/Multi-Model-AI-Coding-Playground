# Multi-Model AI Coding & Evaluation Playground

A full-stack Python developer tool built with **Streamlit**, **GroqCloud API**, **SQLite**, **Pandas**, **Plotly**, and **Pytest** for benchmarking multiple AI models side by side on coding, debugging, SQL, algorithmic, and software engineering tasks.

---

## Main Features

- **Concurrent Multi-Model Execution**: Send the same prompt simultaneously to multiple GroqCloud models using `ThreadPoolExecutor` with independent error isolation.
- **Configurable Groq Model Registry**: Pre-configured with 3 live-verified GroqCloud models (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`), all editable, toggleable, and price-configurable from the Settings page.
- **Side-by-Side Comparison**: Inspect complete responses, syntax-highlighted code blocks, extracted Python code, measured latency, measured token usage, and estimated cost per model.
- **Weighted Human Evaluation System**: Score responses from 1–10 across Correctness (40%), Code Quality (25%), Clarity (15%), and Usefulness (20%) with written feedback persisted in SQLite.
- **Automated Syntax Check & Isolated Execution**: Safe AST Python syntax validation built in, plus Docker-isolated test execution with strict security flags (automatically disabled with explanation when Docker is unavailable).
- **Interactive Analytics Dashboard**: Pandas + Plotly charts for leaderboard rankings, evaluation scores, criteria breakdowns, latency, measured token consumption, estimated costs, category performance, and historical trends.
- **Searchable History**: Filter comparisons by date, model, task category, keyword, or mode (Live vs Demo), inspect inline, delete records, or reopen past comparisons.
- **16 Curated Sample Tasks**: Covering Python, binary search, sorting, data structures, SQL optimization, debugging, FastAPI, refactoring, time/space complexity, Pandas, error handling, OOP, architecture, and logical reasoning.
- **Strict Live vs Demo Separation**: Real GroqCloud responses in production mode; clearly labelled mock responses only when Demo Mode is explicitly enabled.

---

## Technology Stack

- **Language**: Python 3.10+ (tested on Python 3.11)
- **Frontend**: Streamlit
- **AI Provider**: GroqCloud API via official `groq` Python SDK
- **Concurrency**: `concurrent.futures.ThreadPoolExecutor`
- **Database**: SQLite (parameterized queries & transactions)
- **Analytics**: Pandas & Plotly
- **Configuration**: `python-dotenv`
- **Testing**: Pytest

---

## Architecture & Folder Structure

```text
multi-model-ai-playground/
├── app.py                     # Main Streamlit entry point & Playground page
├── config.py                  # Environment loading, defaults, weights, categories
├── requirements.txt           # Pinned compatible dependencies
├── .env.example               # Template for environment variables
├── .gitignore                 # Protects .env, venv, database, caches
├── .streamlit/config.toml     # Dark developer-tool theme
├── models/
│   ├── __init__.py
│   ├── base.py                # Abstract provider & ModelConfig/ModelResponse dataclasses
│   ├── groq_provider.py       # Groq SDK integration, Demo provider, ThreadPoolExecutor runner
│   └── model_registry.py      # SQLite-backed configurable model & pricing registry
├── evaluation/
│   ├── __init__.py
│   ├── evaluator.py           # Weighted human evaluation scoring & validation
│   ├── metrics.py             # Pandas leaderboard, category, token & trend aggregations
│   └── code_executor.py       # AST syntax checker & Docker-isolated test runner
├── database/
│   ├── __init__.py
│   ├── schema.py              # SQLite DDL schema (prompts, responses, evaluations, test_results, settings)
│   └── db.py                  # CRUD manager, filters, analytics DataFrame queries
├── ui/
│   ├── __init__.py
│   ├── comparison.py          # Side-by-side cards, human rating UI, automated checks
│   ├── dashboard.py           # Interactive Plotly analytics dashboard
│   ├── history.py             # Filterable prompt & evaluation history
│   └── settings.py            # API status, model/pricing editor, Demo & Docker status
├── utils/
│   ├── __init__.py
│   ├── cost_calculator.py     # Configurable USD/1M-token cost estimation
│   └── helpers.py             # Key masking, error redaction, validation, formatters
├── sample_tasks/
│   ├── __init__.py
│   └── tasks.py               # 16 curated coding & software engineering tasks
└── tests/
    ├── __init__.py
    ├── test_models.py         # Mocked Groq SDK, retries, concurrency, registry
    ├── test_evaluation.py     # Weighted scoring, metrics, syntax check, sample tasks
    ├── test_database.py       # CRUD, filters, cascade delete, settings, analytics DF
    └── test_cost_calculator.py# Pricing math, missing data -> N/A, validation
```

---

## Installation & Setup

### 1. Create and Activate Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and add your GroqCloud API key:

```bash
cp .env.example .env
```

```env
GROQ_API_KEY=your_groq_api_key_here
DEMO_MODE=false
DATABASE_PATH=data/playground.db
REQUEST_TIMEOUT_SECONDS=60
MAX_RETRIES=2
```

> **Security Note**: Never commit `.env` or hardcode API keys in source code. The Settings UI only ever displays a masked preview of `GROQ_API_KEY`.

---

## Groq Model Configuration

Initial default models (verified against GroqCloud's `/openai/v1/models` endpoint on 2026-12-27):

| Display Name | Model ID | Default Input $/1M | Default Output $/1M |
| :--- | :--- | ---: | ---: |
| GPT-OSS 120B | `openai/gpt-oss-120b` | \$0.33 | \$0.71 |
| GPT-OSS 20B | `openai/gpt-oss-20b` | \$0.17 | \$0.36 |
| Qwen 3.8 27B | `qwen/qwen3.8-27b` | \$0.80 | \$4.00 |

Model identifiers, enabled/disabled status, defaults, temperature, max tokens, and pricing can all be updated at runtime from **Settings** (persisted in SQLite) or overridden via environment variables (`GROQ_MODEL_GPT_OSS_120B`, `GROQ_MODEL_GPT_OSS_20B`, `GROQ_MODEL_QWEN`). Click **Test GroqCloud Connection & Verify Model IDs** in Settings to check live model availability on your account.

---

## Running the Application

```bash
streamlit run app.py
```

The app opens at `http://localhost:8501`.

---

## Database Structure

SQLite (`data/playground.db`) stores:

1. `prompts` — Prompt text, task category, demo flag, UTC timestamp.
2. `model_responses` — Linked responses, provider, model ID/name, latency, measured input/output/total tokens, estimated cost, status, error message, finish reason.
3. `evaluations` — Linked human ratings (1–10), weighted overall score, written feedback, timestamps.
4. `test_results` — AST syntax validity, Docker execution flag, passed/failed counts, execution time, stdout/stderr, error details.
5. `app_settings` — Persisted model configurations, pricing overrides, and Demo Mode toggle.

---

## Evaluation Methodology

Human evaluation is kept strictly separate from automated code checks.

$$\text{Overall Score} = (\text{Correctness} \times 0.40) + (\text{Code Quality} \times 0.25) + (\text{Clarity} \times 0.15) + (\text{Usefulness} \times 0.20)$$

Each criterion is scored on a 1–10 scale.

---

## Cost Tracking

- **Measured Token Usage**: Extracted directly from GroqCloud's `response.usage` metadata (`prompt_tokens`, `completion_tokens`, `total_tokens`). If unavailable (or in Demo Mode), shown as `N/A`.
- **Estimated API Cost**: Computed from measured token counts and configurable USD-per-1M-token rates in Settings. If either token metadata or pricing is missing, shown as `N/A`.

---

## Code Execution Security

AI-generated code is **never** executed inside the Streamlit process or in an unrestricted host subprocess.

When Docker is installed and running, predefined test cases execute inside a hardened ephemeral container:

- `--network none` (no network access)
- `--read-only` root filesystem with small `noexec,nosuid` `/tmp`
- `--user 65534:65534` (non-root execution)
- `--memory 128m --cpus 0.5 --pids-limit 64`
- `--cap-drop ALL --security-opt no-new-privileges`
- Host environment variables and API keys stripped
- Strict execution timeout and automatic `--rm` cleanup

If Docker is unavailable on the host, automated execution is **disabled** and only safe Python `ast.parse()` syntax validation runs, with a clear UI explanation.

---

## Testing

Run the full Pytest unit test suite (requires no API keys or network):

```bash
pytest -v
```

---

## Troubleshooting

- **Missing/Invalid API Key**: Confirm `.env` contains a valid `GROQ_API_KEY` and restart Streamlit. Use **Settings → Test GroqCloud Connection**.
- **Model Not Found / Deprecated**: Run the connection check in Settings to view accessible model IDs on your GroqCloud account and update the model ID accordingly.
- **Rate Limits**: The provider automatically retries rate limits, timeouts, and transient 5xx errors with exponential backoff. Reduce concurrent requests or wait briefly if limits persist.
- **Code Execution Disabled**: Install and start Docker Desktop/Engine to enable isolated container execution. Syntax checking works without Docker.

---

## Screenshots

*(Add screenshots of Playground, Side-by-Side Comparison, Analytics Dashboard, History, and Settings pages here after running the application locally.)*

---

## Future Improvements

- Additional providers (OpenAI, Anthropic, Google Gemini, Ollama) via `BaseModelProvider`.
- Blind A/B voting mode to reduce evaluator bias.
- Exportable CSV / Markdown / JSON benchmark reports.
- Custom user-defined automated test suites stored per prompt.
