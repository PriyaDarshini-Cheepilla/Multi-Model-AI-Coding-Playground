"""Pandas analytics, leaderboard rankings, and comparison report builders."""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd


def compute_model_leaderboard(df: pd.DataFrame) -> pd.DataFrame:
    """v1 Playground leaderboard: aggregate per-model evaluation scores, latency, tokens, and cost."""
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
    if df is None or df.empty:
        return pd.DataFrame()
    eval_df = df.dropna(subset=["overall_score", "date"])
    if eval_df.empty:
        return pd.DataFrame()
    trend = (
        eval_df.groupby(["date", "model_name"], as_index=False)
        .agg(avg_score=("overall_score", "mean"), count=("overall_score", "count"))
        .sort_values("date")
    )
    trend["avg_score"] = trend["avg_score"].round(2)
    return trend


def compute_token_summary(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    token_df = df.dropna(subset=["input_tokens", "output_tokens"], how="all")
    if token_df.empty:
        return pd.DataFrame()
    return (
        token_df.groupby("model_name", as_index=False)
        .agg(
            input_tokens=("input_tokens", "sum"),
            output_tokens=("output_tokens", "sum"),
            total_tokens=("total_tokens", "sum"),
            estimated_cost=("estimated_cost", "sum"),
        )
    )


# ----------------------------------------------------------------------
# v2 Benchmark Leaderboard & Comparison Report Helpers
# ----------------------------------------------------------------------
def confidence_label(sample_size: int) -> str:
    if sample_size >= 30:
        return "High"
    if sample_size >= 10:
        return "Moderate"
    return "Low (small N)"


def compute_benchmark_leaderboard(
    bm_df: pd.DataFrame,
    min_samples: int = 1,
) -> pd.DataFrame:
    """Compute overall benchmark ranking with sample sizes and confidence labels."""
    if bm_df is None or bm_df.empty:
        return pd.DataFrame()

    rows = []
    for (model_id, model_name), g in bm_df.groupby(["model_id", "model_name"], dropna=False):
        total = len(g)
        ok = g[g["status"] == "success"]
        completed_n = len(ok)
        if completed_n < min_samples:
            continue

        def _mean(col: str, digits: int = 2) -> Optional[float]:
            if col not in ok.columns:
                return None
            s = ok[col].dropna()
            return round(float(s.mean()), digits) if not s.empty else None

        def _sum(col: str, digits: Optional[int] = None):
            if col not in ok.columns:
                return None
            s = ok[col].dropna()
            if s.empty:
                return None
            val = float(s.sum())
            return int(val) if digits is None else round(val, digits)

        rows.append(
            {
                "Model": model_name,
                "Model ID": model_id,
                "Samples (OK/Total)": f"{completed_n}/{total}",
                "Completed": completed_n,
                "Confidence": confidence_label(completed_n),
                "Success Rate (%)": round(completed_n / total * 100.0, 1) if total else 0.0,
                "Final Score (/100)": _mean("final_score", 2),
                "Weight Coverage (%)": _mean("score_weight_coverage", 1),
                "Test Pass Rate (%)": _mean("test_pass_rate", 1),
                "Static Quality (/100)": _mean("code_quality_score", 1),
                "AI Judge (/10)": _mean("judge_overall_score", 2),
                "Avg Latency (s)": _mean("latency_seconds", 2),
                "Total Tokens": _sum("total_tokens", None),
                "Total Est. Cost ($)": _sum("estimated_cost", 6),
                "Avg Est. Cost ($)": _mean("estimated_cost", 6),
            }
        )

    if not rows:
        return pd.DataFrame()

    board = pd.DataFrame(rows).sort_values(
        by=["Final Score (/100)", "Test Pass Rate (%)", "Avg Latency (s)"],
        ascending=[False, False, True],
        na_position="last",
    ).reset_index(drop=True)
    board.insert(0, "Rank", range(1, len(board) + 1))
    return board


def compute_benchmark_highlights(bm_df: pd.DataFrame, min_samples: int = 1) -> dict[str, dict[str, Any]]:
    """Identify category/metric winners only among models with sufficient samples."""
    highlights: dict[str, dict[str, Any]] = {}
    if bm_df is None or bm_df.empty:
        return highlights

    ok = bm_df[bm_df["status"] == "success"]
    if ok.empty:
        return highlights

    def _pick_best(subset: pd.DataFrame, metric: str, higher: bool = True, unit: str = "") -> Optional[dict[str, Any]]:
        if subset.empty or metric not in subset.columns:
            return None
        valid = subset.dropna(subset=[metric])
        if valid.empty:
            return None
        agg = valid.groupby("model_name")[metric].agg(["mean", "count"]).reset_index()
        agg = agg[agg["count"] >= min_samples]
        if agg.empty:
            return None
        agg = agg.sort_values("mean", ascending=not higher).iloc[0]
        return {
            "model": str(agg["model_name"]),
            "value": f"{agg['mean']:.2f}{unit}" if metric != "estimated_cost" else f"${agg['mean']:.6f}",
            "n": int(agg["count"]),
            "confidence": confidence_label(int(agg["count"])),
        }

    for label, cats in (
        ("Best Coding Model", ["Python Programming", "Software Engineering", "Code Optimization"]),
        ("Best Debugging Model", ["Debugging"]),
        ("Best Algorithms Model", ["Algorithms", "Data Structures"]),
    ):
        pick = _pick_best(ok[ok["category"].isin(cats)], "final_score", higher=True, unit="/100")
        if pick:
            highlights[label] = pick

    for label, metric, higher, unit in (
        ("Fastest Model", "latency_seconds", False, "s"),
        ("Lowest Est. Cost", "estimated_cost", False, ""),
        ("Highest Test Pass Rate", "test_pass_rate", True, "%"),
    ):
        pick = _pick_best(ok, metric, higher=higher, unit=unit)
        if pick:
            highlights[label] = pick

    return highlights


def build_model_comparison_insights(bm_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Build structured strengths/weaknesses report per model distinguishing measured vs subjective data."""
    if bm_df is None or bm_df.empty:
        return []
    ok = bm_df[bm_df["status"] == "success"]
    if ok.empty:
        return []

    insights: list[dict[str, Any]] = []
    for model_name, g in ok.groupby("model_name"):
        cat_scores = g.dropna(subset=["final_score"]).groupby("category")["final_score"].mean()
        best_cat = f"{cat_scores.idxmax()} ({cat_scores.max():.1f}/100)" if not cat_scores.empty else "Insufficient data"
        worst_cat = f"{cat_scores.idxmin()} ({cat_scores.min():.1f}/100)" if len(cat_scores) >= 2 else "N/A (single category)"

        avg_lat = g["latency_seconds"].dropna().mean()
        avg_cost = g["estimated_cost"].dropna().mean()
        avg_pass = g["test_pass_rate"].dropna().mean()
        avg_qual = g["code_quality_score"].dropna().mean()
        avg_judge = g["judge_overall_score"].dropna().mean()

        strengths = []
        weaknesses = []
        if pd.notna(avg_pass):
            if avg_pass >= 80:
                strengths.append(f"High automated test pass rate ({avg_pass:.1f}%).")
            elif avg_pass < 50:
                weaknesses.append(f"Low automated test pass rate ({avg_pass:.1f}%).")
        if pd.notna(avg_qual):
            if avg_qual >= 85:
                strengths.append(f"Strong static code quality ({avg_qual:.1f}/100).")
            elif avg_qual < 65:
                weaknesses.append(f"Static quality issues detected ({avg_qual:.1f}/100).")
        if pd.notna(avg_lat):
            if avg_lat <= 1.2:
                strengths.append(f"Fast average latency ({avg_lat:.2f}s measured).")
            elif avg_lat >= 4.0:
                weaknesses.append(f"Slower average latency ({avg_lat:.2f}s measured).")
        if pd.notna(avg_judge):
            if avg_judge >= 8.0:
                strengths.append(f"High AI judge score ({avg_judge:.2f}/10 — subjective).")
            elif avg_judge < 6.0:
                weaknesses.append(f"Lower AI judge score ({avg_judge:.2f}/10 — subjective).")

        insights.append(
            {
                "model_name": str(model_name),
                "sample_size": len(g),
                "confidence": confidence_label(len(g)),
                "best_category": best_cat,
                "weakest_category": worst_cat,
                "avg_latency_s": round(float(avg_lat), 2) if pd.notna(avg_lat) else None,
                "avg_est_cost": round(float(avg_cost), 6) if pd.notna(avg_cost) else None,
                "avg_test_pass_pct": round(float(avg_pass), 1) if pd.notna(avg_pass) else None,
                "avg_static_quality": round(float(avg_qual), 1) if pd.notna(avg_qual) else None,
                "avg_judge_score": round(float(avg_judge), 2) if pd.notna(avg_judge) else None,
                "strengths": strengths or ["More benchmark samples needed for definitive strengths."],
                "weaknesses": weaknesses or ["No major weaknesses flagged in current sample."],
            }
        )
    return insights
