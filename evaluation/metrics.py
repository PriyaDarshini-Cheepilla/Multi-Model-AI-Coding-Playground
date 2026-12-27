"""Pandas analytics and metrics aggregation helpers."""

from __future__ import annotations

import pandas as pd


def compute_model_leaderboard(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate per-model performance, evaluation scores, latency, tokens, and cost."""
    if df is None or df.empty:
        return pd.DataFrame()

    rows = []
    for (model_id, model_name), group in df.groupby(["model_id", "model_name"], dropna=False):
        total_runs = len(group)
        success_df = group[group["status"] == "success"]
        success_rate = (len(success_df) / total_runs * 100.0) if total_runs > 0 else 0.0
        eval_df = group.dropna(subset=["overall_score"])

        rows.append(
            {
                "Model": model_name,
                "Model ID": model_id,
                "Runs": total_runs,
                "Success Rate (%)": round(success_rate, 1),
                "Evaluations": len(eval_df),
                "Avg Score": round(float(eval_df["overall_score"].mean()), 2) if not eval_df.empty else None,
                "Correctness": round(float(eval_df["correctness"].mean()), 2) if not eval_df.empty else None,
                "Code Quality": round(float(eval_df["code_quality"].mean()), 2) if not eval_df.empty else None,
                "Clarity": round(float(eval_df["clarity"].mean()), 2) if not eval_df.empty else None,
                "Usefulness": round(float(eval_df["usefulness"].mean()), 2) if not eval_df.empty else None,
                "Avg Latency (s)": (
                    round(float(success_df["latency_seconds"].dropna().mean()), 2)
                    if not success_df["latency_seconds"].dropna().empty
                    else None
                ),
                "Input Tokens": (
                    int(success_df["input_tokens"].dropna().sum())
                    if not success_df["input_tokens"].dropna().empty
                    else None
                ),
                "Output Tokens": (
                    int(success_df["output_tokens"].dropna().sum())
                    if not success_df["output_tokens"].dropna().empty
                    else None
                ),
                "Total Tokens": (
                    int(success_df["total_tokens"].dropna().sum())
                    if not success_df["total_tokens"].dropna().empty
                    else None
                ),
                "Total Est. Cost ($)": (
                    round(float(success_df["estimated_cost"].dropna().sum()), 6)
                    if not success_df["estimated_cost"].dropna().empty
                    else None
                ),
                "Avg Est. Cost ($)": (
                    round(float(success_df["estimated_cost"].dropna().mean()), 6)
                    if not success_df["estimated_cost"].dropna().empty
                    else None
                ),
            }
        )

    board = pd.DataFrame(rows)
    if board.empty:
        return board
    board = board.sort_values(
        by=["Avg Score", "Success Rate (%)", "Avg Latency (s)"],
        ascending=[False, False, True],
        na_position="last",
    ).reset_index(drop=True)
    board.insert(0, "Rank", range(1, len(board) + 1))
    return board


def compute_category_performance(df: pd.DataFrame) -> pd.DataFrame:
    """Compute average evaluation score and latency grouped by task category and model."""
    if df is None or df.empty:
        return pd.DataFrame()
    eval_df = df.dropna(subset=["overall_score"])
    if eval_df.empty:
        return pd.DataFrame()
    grouped = (
        eval_df.groupby(["task_category", "model_name"], as_index=False)
        .agg(
            avg_score=("overall_score", "mean"),
            evaluations=("overall_score", "count"),
            avg_latency=("latency_seconds", "mean"),
        )
    )
    grouped["avg_score"] = grouped["avg_score"].round(2)
    grouped["avg_latency"] = grouped["avg_latency"].round(2)
    return grouped


def compute_trend_over_time(df: pd.DataFrame) -> pd.DataFrame:
    """Compute daily average evaluation scores and response latency per model."""
    if df is None or df.empty:
        return pd.DataFrame()
    eval_df = df.dropna(subset=["overall_score", "date"])
    if eval_df.empty:
        return pd.DataFrame()
    trend = (
        eval_df.groupby(["date", "model_name"], as_index=False)
        .agg(
            avg_score=("overall_score", "mean"),
            count=("overall_score", "count"),
        )
        .sort_values("date")
    )
    trend["avg_score"] = trend["avg_score"].round(2)
    return trend


def compute_token_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Compute total measured input and output tokens per model."""
    if df is None or df.empty:
        return pd.DataFrame()
    token_df = df.dropna(subset=["input_tokens", "output_tokens"], how="all")
    if token_df.empty:
        return pd.DataFrame()
    summary = (
        token_df.groupby("model_name", as_index=False)
        .agg(
            input_tokens=("input_tokens", "sum"),
            output_tokens=("output_tokens", "sum"),
            total_tokens=("total_tokens", "sum"),
            estimated_cost=("estimated_cost", "sum"),
        )
    )
    return summary
