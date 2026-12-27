"""Predefined sample coding, debugging, SQL, architecture, and reasoning tasks."""

from __future__ import annotations

from typing import Any, Optional

SAMPLE_TASKS: list[dict[str, Any]] = [
    {
        "id": "py_word_freq",
        "title": "Top-K Frequent Words (Python)",
        "category": "Python Programming",
        "difficulty": "Easy",
        "prompt": (
            "Write a Python function `top_k_words(text: str, k: int) -> list[str]` that returns the "
            "`k` most frequent case-insensitive alphabetic words in `text`, sorted by descending "
            "frequency and then alphabetically on ties. Ignore punctuation. Handle empty input cleanly."
        ),
        "test_spec": {
            "function_name": "top_k_words",
            "test_cases": [
                {
                    "description": "Basic frequency & tie-break",
                    "args": ["Apple, banana! apple; orange banana apple cherry.", 2],
                    "expected": ["apple", "banana"],
                },
                {
                    "description": "Alphabetical tie break",
                    "args": ["dog cat bird dog cat", 2],
                    "expected": ["cat", "dog"],
                },
                {
                    "description": "Empty string",
                    "args": ["", 3],
                    "expected": [],
                },
            ],
        },
    },
    {
        "id": "algo_binary_search",
        "title": "Rotated Sorted Array Binary Search",
        "category": "Algorithms",
        "difficulty": "Medium",
        "prompt": (
            "Implement `search_rotated(nums: list[int], target: int) -> int` using O(log n) binary search "
            "to find `target` in a rotated sorted array of distinct integers. Return its index or `-1` if "
            "not found. Explain the invariant and edge cases."
        ),
        "test_spec": {
            "function_name": "search_rotated",
            "test_cases": [
                {"description": "Target in right half", "args": [[4, 5, 6, 7, 0, 1, 2], 0], "expected": 4},
                {"description": "Target missing", "args": [[4, 5, 6, 7, 0, 1, 2], 3], "expected": -1},
                {"description": "Single element found", "args": [[1], 1], "expected": 0},
                {"description": "Empty array", "args": [[], 5], "expected": -1},
            ],
        },
    },
    {
        "id": "algo_merge_sort",
        "title": "Stable Merge Sort Implementation",
        "category": "Algorithms",
        "difficulty": "Medium",
        "prompt": (
            "Write a clean, stable `merge_sort(arr: list[int]) -> list[int]` function that returns a new "
            "sorted list without mutating the input list. Include time and space complexity analysis "
            "and compare briefly against Timsort and Quicksort."
        ),
        "test_spec": {
            "function_name": "merge_sort",
            "test_cases": [
                {"description": "Unsorted list", "args": [[38, 27, 43, 3, 9, 82, 10]], "expected": [3, 9, 10, 27, 38, 43, 82]},
                {"description": "Duplicates", "args": [[5, 1, 5, 2, 1]], "expected": [1, 1, 2, 5, 5]},
                {"description": "Empty list", "args": [[]], "expected": []},
            ],
        },
    },
    {
        "id": "ds_lru_cache",
        "title": "LRU Cache Data Structure",
        "category": "Data Structures",
        "difficulty": "Medium",
        "prompt": (
            "Design and implement a thread-safe `LRUCache` class in Python with O(1) `get(key)` and "
            "`put(key, value)` operations, fixed `capacity`, and automatic eviction of the least "
            "recently used item. Do not use `functools.lru_cache` directly; explain your data structure choice."
        ),
        "test_spec": None,
    },
    {
        "id": "sql_query_opt",
        "title": "SQL Query Optimization & Indexing",
        "category": "SQL",
        "difficulty": "Medium",
        "prompt": (
            "Optimize this slow PostgreSQL query running on a 50-million-row `orders` table and a "
            "2-million-row `customers` table:\n\n"
            "```sql\n"
            "SELECT * FROM orders o\n"
            "JOIN customers c ON o.customer_id = c.id\n"
            "WHERE LOWER(c.email) LIKE '%@acme.com'\n"
            "  AND DATE(o.created_at) = '2026-01-15'\n"
            "ORDER BY o.total_amount DESC;\n"
            "```\n\n"
            "Identify every performance bottleneck, rewrite the query, and propose the exact indexes needed."
        ),
        "test_spec": None,
    },
    {
        "id": "debug_python_bug",
        "title": "Debug Mutable Default & Async Bug",
        "category": "Debugging",
        "difficulty": "Medium",
        "prompt": (
            "Find and fix all bugs in this Python snippet, explain why each bug happens, and provide "
            "a clean corrected version with unit tests:\n\n"
            "```python\n"
            "def add_tag(tag, tags=[]):\n"
            "    if tag not in tags:\n"
            "        tags.append(tag)\n"
            "    return tags\n\n"
            "def remove_evens(nums):\n"
            "    for n in nums:\n"
            "        if n % 2 == 0:\n"
            "            nums.remove(n)\n"
            "    return nums\n\n"
            "def average(nums):\n"
            "    return sum(nums) / len(nums)\n"
            "```"
        ),
        "test_spec": None,
    },
    {
        "id": "dev_fastapi_endpoint",
        "title": "REST API Rate-Limited Endpoint",
        "category": "Software Development",
        "difficulty": "Hard",
        "prompt": (
            "Design and implement a FastAPI endpoint `POST /v1/jobs` with Pydantic request/response validation, "
            "idempotency key handling, structured error responses, dependency-injected repository layer, "
            "and a token-bucket rate limiter. Keep the code modular and testable."
        ),
        "test_spec": None,
    },
    {
        "id": "opt_code_refactoring",
        "title": "Refactor Nested Conditionals",
        "category": "Code Optimization",
        "difficulty": "Medium",
        "prompt": (
            "Refactor a deeply nested order-discount calculation function into clean, maintainable, "
            "extensible Python using guard clauses, dataclasses, and the Strategy pattern. "
            "Demonstrate before/after readability and how to add a new discount rule without modifying existing rules."
        ),
        "test_spec": None,
    },
    {
        "id": "algo_time_complexity",
        "title": "Time Complexity Analysis",
        "category": "Algorithms",
        "difficulty": "Medium",
        "prompt": (
            "Analyze the exact Big-O, Big-Omega, and amortized time complexity of these three algorithms:\n"
            "1. Building a binary heap bottom-up (`heapify`).\n"
            "2. Appending N items to a Python `list` (dynamic array).\n"
            "3. A recursive function with recurrence `T(n) = 2T(n/2) + n log n`.\n"
            "Show step-by-step derivations."
        ),
        "test_spec": None,
    },
    {
        "id": "ds_space_complexity",
        "title": "Space Complexity Comparison",
        "category": "Data Structures",
        "difficulty": "Medium",
        "prompt": (
            "Compare the auxiliary space complexity of recursive DFS vs iterative DFS vs BFS on a "
            "general graph with V vertices and E edges, and explain when each approach risks stack overflow "
            "or excessive memory usage. Provide Python implementations of iterative DFS and BFS."
        ),
        "test_spec": None,
    },
    {
        "id": "py_data_analysis",
        "title": "Pandas Cohort Retention Analysis",
        "category": "Python Programming",
        "difficulty": "Medium",
        "prompt": (
            "Given a Pandas DataFrame `events` with columns `user_id`, `event_date`, and `revenue`, "
            "write vectorized Pandas code (no Python row loops) to compute monthly cohort retention "
            "percentages and cumulative revenue per cohort."
        ),
        "test_spec": None,
    },
    {
        "id": "dev_error_handling",
        "title": "Resilient Retry & Circuit Breaker",
        "category": "Software Development",
        "difficulty": "Hard",
        "prompt": (
            "Implement a reusable Python decorator/utility combining exponential backoff with jitter "
            "and a simple circuit breaker (CLOSED, OPEN, HALF_OPEN states) for external HTTP calls. "
            "Ensure transient vs permanent exceptions are handled distinctly."
        ),
        "test_spec": None,
    },
    {
        "id": "py_oop_design",
        "title": "OOP Notification System Design",
        "category": "Python Programming",
        "difficulty": "Medium",
        "prompt": (
            "Design an extensible notification system in Python using abstract base classes, Protocols, "
            "and dependency injection supporting Email, SMS, and Webhook channels, with retry queuing "
            "and a unified `NotificationDispatcher`."
        ),
        "test_spec": None,
    },
    {
        "id": "opt_two_sum_variants",
        "title": "Optimize Pair/Triplet Sum Algorithm",
        "category": "Code Optimization",
        "difficulty": "Medium",
        "prompt": (
            "Given an unsorted list of integers and a target sum, write an optimized "
            "`find_two_sum(nums: list[int], target: int) -> list[int]` returning the sorted pair of "
            "indices whose values add up to `target` (or `[]` if none). Then explain how to optimize "
            "3-Sum from O(n^3) to O(n^2) while avoiding duplicates."
        ),
        "test_spec": {
            "function_name": "find_two_sum",
            "test_cases": [
                {"description": "Basic pair", "args": [[2, 7, 11, 15], 9], "expected": [0, 1]},
                {"description": "Negative numbers", "args": [[-3, 4, 3, 90], 0], "expected": [0, 2]},
                {"description": "No solution", "args": [[1, 2, 3], 10], "expected": []},
            ],
        },
    },
    {
        "id": "dev_architecture",
        "title": "Event-Driven Microservice Architecture",
        "category": "Software Development",
        "difficulty": "Hard",
        "prompt": (
            "Architect a scalable e-commerce order processing platform handling 10,000 orders/minute. "
            "Address service boundaries, transactional outbox pattern, idempotent consumers, "
            "dead-letter queues, observability, and trade-offs between Kafka and RabbitMQ."
        ),
        "test_spec": None,
    },
    {
        "id": "logic_interval_merge",
        "title": "Merge Overlapping Intervals & Proof",
        "category": "Logical Reasoning",
        "difficulty": "Medium",
        "prompt": (
            "Solve the interval merging problem: implement `merge_intervals(intervals: list[list[int]]) -> list[list[int]]`. "
            "Provide a concise proof of correctness showing why sorting by start time guarantees that a "
            "single linear pass merges all overlapping intervals."
        ),
        "test_spec": {
            "function_name": "merge_intervals",
            "test_cases": [
                {"description": "Standard overlap", "args": [[[1, 3], [2, 6], [8, 10], [15, 18]]], "expected": [[1, 6], [8, 10], [15, 18]]},
                {"description": "Touching intervals", "args": [[[1, 4], [4, 5]]], "expected": [[1, 5]]},
                {"description": "Empty input", "args": [[]], "expected": []},
            ],
        },
    },
]


def get_all_tasks() -> list[dict[str, Any]]:
    """Return all predefined sample coding tasks."""
    return [dict(t) for t in SAMPLE_TASKS]


def get_task_by_id(task_id: str) -> Optional[dict[str, Any]]:
    """Return a sample task matching task_id, or None."""
    for task in SAMPLE_TASKS:
        if task["id"] == task_id:
            return dict(task)
    return None


def get_tasks_by_category(category: str) -> list[dict[str, Any]]:
    """Filter sample tasks by task category."""
    return [dict(t) for t in SAMPLE_TASKS if t["category"] == category]
