"""Streamlit AppTest smoke tests covering all 9 navigation pages."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

ALL_PAGES = [
    "Home",
    "AI Playground",
    "Benchmark Center",
    "Code Evaluation",
    "Model Leaderboard",
    "Analytics Dashboard",
    "Evaluation History",
    "Reports",
    "Settings",
]


def test_all_nine_pages_render_without_exceptions():
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")
    at = AppTest.from_file(app_path, default_timeout=45)
    at.run()
    assert not at.exception, f"Home exceptions: {[str(e.value) for e in at.exception]}"

    for page in ALL_PAGES[1:]:
        at.radio[0].set_value(page).run()
        assert not at.exception, f"{page} exceptions: {[str(e.value) for e in at.exception]}"
