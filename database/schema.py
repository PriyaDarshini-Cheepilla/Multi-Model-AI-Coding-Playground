"""SQLite database schema definitions."""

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
