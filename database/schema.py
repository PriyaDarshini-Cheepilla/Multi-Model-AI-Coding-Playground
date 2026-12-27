"""SQLite database schema definitions (v1 core + v2 benchmarking platform)."""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content TEXT NOT NULL,
    task_category TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt_id INTEGER NOT NULL,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    response_content TEXT,
    latency_seconds REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    estimated_cost REAL,
    status TEXT NOT NULL,
    error_message TEXT,
    finish_reason TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (prompt_id) REFERENCES prompts (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id INTEGER NOT NULL UNIQUE,
    prompt_id INTEGER NOT NULL,
    correctness REAL NOT NULL CHECK (correctness >= 1 AND correctness <= 10),
    code_quality REAL NOT NULL CHECK (code_quality >= 1 AND code_quality <= 10),
    clarity REAL NOT NULL CHECK (clarity >= 1 AND clarity <= 10),
    usefulness REAL NOT NULL CHECK (usefulness >= 1 AND usefulness <= 10),
    overall_score REAL NOT NULL CHECK (overall_score >= 1 AND overall_score <= 10),
    feedback TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (response_id) REFERENCES model_responses (id) ON DELETE CASCADE,
    FOREIGN KEY (prompt_id) REFERENCES prompts (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS test_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id INTEGER NOT NULL,
    prompt_id INTEGER NOT NULL,
    syntax_valid INTEGER NOT NULL DEFAULT 0,
    executed INTEGER NOT NULL DEFAULT 0,
    passed_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    execution_time_seconds REAL,
    stdout TEXT DEFAULT '',
    stderr TEXT DEFAULT '',
    error_message TEXT,
    details_json TEXT DEFAULT '[]',
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (response_id) REFERENCES model_responses (id) ON DELETE CASCADE,
    FOREIGN KEY (prompt_id) REFERENCES prompts (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_prompts_created_at ON prompts (created_at);
CREATE INDEX IF NOT EXISTS idx_prompts_category ON prompts (task_category);
CREATE INDEX IF NOT EXISTS idx_responses_prompt_id ON model_responses (prompt_id);
CREATE INDEX IF NOT EXISTS idx_responses_model_id ON model_responses (model_id);
CREATE INDEX IF NOT EXISTS idx_evaluations_prompt_id ON evaluations (prompt_id);
CREATE INDEX IF NOT EXISTS idx_evaluations_response_id ON evaluations (response_id);
CREATE INDEX IF NOT EXISTS idx_test_results_response_id ON test_results (response_id);
"""

MIGRATION_V2_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS benchmark_datasets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    version TEXT NOT NULL DEFAULT '1.0.0',
    question_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS benchmark_questions (
    question_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    category TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK (difficulty IN ('Easy', 'Medium', 'Hard')),
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    expected_behavior TEXT NOT NULL,
    expected_output TEXT DEFAULT '',
    test_spec_json TEXT,
    eval_instructions TEXT DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (dataset_id) REFERENCES benchmark_datasets (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS benchmark_runs (
    run_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    selected_models_json TEXT NOT NULL DEFAULT '[]',
    selected_categories_json TEXT NOT NULL DEFAULT '[]',
    selected_difficulties_json TEXT NOT NULL DEFAULT '[]',
    selected_question_ids_json TEXT NOT NULL DEFAULT '[]',
    total_tasks INTEGER NOT NULL DEFAULT 0,
    completed_tasks INTEGER NOT NULL DEFAULT 0,
    failed_tasks INTEGER NOT NULL DEFAULT 0,
    concurrency INTEGER NOT NULL DEFAULT 3,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (dataset_id) REFERENCES benchmark_datasets (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS benchmark_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    provider TEXT NOT NULL,
    category TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    response_content TEXT,
    extracted_code TEXT,
    latency_seconds REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    estimated_cost REAL,
    status TEXT NOT NULL,
    error_message TEXT,
    syntax_valid INTEGER,
    tests_executed INTEGER NOT NULL DEFAULT 0,
    passed_count INTEGER,
    failed_count INTEGER,
    test_pass_rate REAL,
    test_details_json TEXT DEFAULT '[]',
    code_quality_score REAL,
    code_quality_json TEXT DEFAULT '{}',
    reliability_json TEXT DEFAULT '[]',
    final_score REAL,
    score_weight_coverage REAL,
    score_components_json TEXT DEFAULT '{}',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(run_id, question_id, model_id),
    FOREIGN KEY (run_id) REFERENCES benchmark_runs (run_id) ON DELETE CASCADE,
    FOREIGN KEY (question_id) REFERENCES benchmark_questions (question_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_judge_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_type TEXT NOT NULL CHECK (target_type IN ('response', 'benchmark_result')),
    target_id INTEGER NOT NULL,
    prompt_id INTEGER,
    run_id TEXT,
    question_id TEXT,
    evaluated_model_id TEXT,
    evaluated_model_name TEXT,
    judge_model_id TEXT NOT NULL,
    judge_provider TEXT NOT NULL,
    blind_label TEXT DEFAULT '',
    correctness REAL CHECK (correctness >= 1 AND correctness <= 10),
    completeness REAL CHECK (completeness >= 1 AND completeness <= 10),
    code_quality REAL CHECK (code_quality >= 1 AND code_quality <= 10),
    logical_consistency REAL CHECK (logical_consistency >= 1 AND logical_consistency <= 10),
    clarity REAL CHECK (clarity >= 1 AND clarity <= 10),
    instruction_adherence REAL CHECK (instruction_adherence >= 1 AND instruction_adherence <= 10),
    overall_score REAL CHECK (overall_score >= 1 AND overall_score <= 10),
    reliability_findings_json TEXT DEFAULT '[]',
    explanation TEXT DEFAULT '',
    raw_json TEXT DEFAULT '{}',
    test_results_provided INTEGER NOT NULL DEFAULT 0,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS blind_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('response', 'benchmark_result')),
    target_id INTEGER NOT NULL,
    blind_label TEXT NOT NULL,
    display_order INTEGER NOT NULL,
    correctness REAL NOT NULL CHECK (correctness >= 1 AND correctness <= 10),
    code_quality REAL NOT NULL CHECK (code_quality >= 1 AND code_quality <= 10),
    clarity REAL NOT NULL CHECK (clarity >= 1 AND clarity <= 10),
    usefulness REAL NOT NULL CHECK (usefulness >= 1 AND usefulness <= 10),
    overall_score REAL NOT NULL CHECK (overall_score >= 1 AND overall_score <= 10),
    feedback TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS export_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    export_type TEXT NOT NULL,
    filename TEXT NOT NULL,
    record_count INTEGER NOT NULL DEFAULT 0,
    filters_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bm_questions_cat ON benchmark_questions (category);
CREATE INDEX IF NOT EXISTS idx_bm_questions_diff ON benchmark_questions (difficulty);
CREATE INDEX IF NOT EXISTS idx_bm_runs_created ON benchmark_runs (created_at);
CREATE INDEX IF NOT EXISTS idx_bm_results_run ON benchmark_results (run_id);
CREATE INDEX IF NOT EXISTS idx_bm_results_model ON benchmark_results (model_id);
CREATE INDEX IF NOT EXISTS idx_bm_results_cat ON benchmark_results (category);
CREATE INDEX IF NOT EXISTS idx_bm_results_diff ON benchmark_results (difficulty);
CREATE INDEX IF NOT EXISTS idx_judge_target ON ai_judge_evaluations (target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_judge_run ON ai_judge_evaluations (run_id);
CREATE INDEX IF NOT EXISTS idx_blind_session ON blind_evaluations (session_id);
"""
