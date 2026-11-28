"""Comprehensive automated test suite for the DSA Atelier Workbench & PDF Monograph.

All tests execute against isolated temporary directories so production data
(`data/` and `DSA_Master_Log.pdf`) and
`DSA_Logs.md` are never mutated.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.math_renderer import render_markdown_with_math, repair_unclosed_code_fences
from app.pdf_generator import build_pdf, count_pdf_pages, render_monograph_html
from app.server import create_server
from app.storage import CANONICAL_TOPICS, DSAStore, MAX_BACKUPS


def _pdfinfo_pages(pdf_path: Path) -> int:
    """Independent page count via poppler `pdfinfo` when installed."""
    proc = subprocess.run(
        ["pdfinfo", str(pdf_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    match = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.MULTILINE)
    if not match:
        raise AssertionError(f"Could not parse Pages from pdfinfo:\n{proc.stdout}")
    return int(match.group(1))


def _pdftotext(pdf_path: Path, first_page: int | None = None, last_page: int | None = None) -> str:
    """Extract text from a PDF (optionally a specific page range) via `pdftotext`."""
    cmd = ["pdftotext"]
    if first_page is not None:
        cmd.extend(["-f", str(first_page)])
    if last_page is not None:
        cmd.extend(["-l", str(last_page)])
    cmd.extend([str(pdf_path), "-"])
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    return proc.stdout


def _make_sample_daily_temperatures() -> dict:
    """Realistic LeetCode #739 problem with LaTeX math, Python 3 code, and 155-line ASCII dry run."""
    question_md = (
        "Given an array of integers `temperatures` represents the daily temperatures, "
        "return an array `answer` such that `answer[i]` is the number of days you have to wait "
        "after the $i^{th}$ day to get a warmer temperature. If there is no future day for which "
        "this is possible, keep `answer[i] == 0` instead.\n\n"
        "### Complexity Goal\n"
        "Brute force runs in $O(n^2)$, while a monotonic decreasing stack achieves $O(n)$ time "
        "and $O(n)$ auxiliary space.\n\n"
        "### Constraints\n"
        "- $1 \\le \\text{temperatures.length} \\le 10^5$\n"
        "- $30 \\le \\text{temperatures}[i] \\le 100$\n"
        "- Average wait bounded by $\\frac{n(n-1)}{2}$ in worst case.\n"
    )
    python_code = (
        "from typing import List\n\n"
        "class Solution:\n"
        "    def dailyTemperatures(self, temperatures: List[int]) -> List[int]:\n"
        '        """Monotonic decreasing stack storing unresolved day indices."""\n'
        "        n = len(temperatures)\n"
        "        answer = [0] * n\n"
        "        stack: List[int] = []  # indices with strictly non-increasing temps\n\n"
        "        for day, temp in enumerate(temperatures):\n"
        "            while stack and temperatures[stack[-1]] < temp:\n"
        "                prev_day = stack.pop()\n"
        "                answer[prev_day] = day - prev_day\n"
        "            stack.append(day)\n\n"
        "        return answer\n"
    )

    trace_lines = [
        "================================================================================",
        "INPUT: temperatures = [73, 74, 75, 71, 69, 72, 76, 73]",
        "INDEX:                  0   1   2   3   4   5   6   7",
        "================================================================================",
        "",
    ]
    for step in range(1, 151):
        trace_lines.append(
            f"STEP {step:03d} | day={step % 8} | temp={68 + (step % 11):2d} "
            f"| stack=[{(step - 1) % 6}, {step % 6}] | ans_delta={step % 5}  <-- trace"
        )
    trace_lines.append("RESULT: [1, 1, 4, 2, 1, 1, 0, 0]")

    return {
        "topic_id": "stack-monotonic-stack",
        "title": "739. Daily Temperatures",
        "difficulty": "Medium",
        "key_insight": "Maintain a monotonic decreasing stack of day indices waiting for a strictly warmer temperature.",
        "question_md": question_md,
        "python_code": python_code,
        "workflow_text": "\n".join(trace_lines),
        "solve_duration_sec": 745,
    }


class TestMathRenderer(unittest.TestCase):
    """Verify LaTeX math conversion, code-span protection, and unclosed fence repair."""

    def test_inline_latex_expressions(self) -> None:
        html_out = render_markdown_with_math(
            "Time $O(n^2)$ with $1 \\le \\text{temperatures.length} \\le 10^5$ on the $i^{th}$ day."
        )
        self.assertIn('<span class="math-inline">O(n<sup>2</sup>)</span>', html_out)
        self.assertIn("≤", html_out)
        self.assertIn("temperatures.length", html_out)
        self.assertIn("10<sup>5</sup>", html_out)
        self.assertIn("i<sup>th</sup>", html_out)

    def test_display_math_and_symbols(self) -> None:
        md = (
            "Recurrence:\n\n"
            "$$dp_i = \\min(dp_{i-1} + c_i, \\infty) \\implies O(n \\log n)$$\n\n"
            "Pairs: $\\frac{n(n-1)}{2}$ and $x \\in S \\subseteq U$, $a \\neq b$, $p \\times q \\cdot r \\approx \\pm 1$."
        )
        html_out = render_markdown_with_math(md)
        self.assertIn('<div class="math-display">', html_out)
        self.assertIn("<sub>i</sub>", html_out)
        self.assertIn("∞", html_out)
        self.assertIn("⇒", html_out)
        self.assertIn("log", html_out)
        self.assertIn("∈", html_out)
        self.assertIn("⊆", html_out)
        self.assertIn("≠", html_out)
        self.assertIn("×", html_out)
        self.assertIn("·", html_out)
        self.assertIn("≈", html_out)
        self.assertIn("±", html_out)
        self.assertNotIn("<p><div class=\"math-display\">", html_out)

    def test_unclosed_code_fence_auto_repair(self) -> None:
        broken_md = (
            "Starter signature:\n\n"
            "```python\n"
            "def solve(nums):\n"
            "    return sum(nums)\n\n"
            "### Example 1\n"
            "Input: `nums = [1, 2, 3]` with $O(n)$ time.\n"
        )
        repaired = repair_unclosed_code_fences(broken_md)
        self.assertGreaterEqual(repaired.count("```"), 2)

        rendered = render_markdown_with_math(broken_md)
        self.assertIn("<h3>Example 1</h3>", rendered)
        self.assertIn('<span class="math-inline">O(n)</span>', rendered)
        self.assertIn("<pre><code", rendered)

    def test_fenced_and_inline_code_protected_from_math(self) -> None:
        md = (
            "Inline code `$O(n^2)$` stays literal, and escaped \\$5 stays literal.\n\n"
            "```python\n"
            'price = "$10^5$ and $i^{th}$"\n'
            "```\n\n"
            "Real math: $a_i \\ge 0$."
        )
        rendered = render_markdown_with_math(md)
        self.assertIn("<code>$O(n^2)$</code>", rendered)
        self.assertIn("$5", rendered)
        self.assertIn("$10^5$ and $i^{th}$", rendered)
        self.assertIn('<span class="math-inline">a<sub>i</sub> ≥ 0</span>', rendered)


class TestStorageAndStats(unittest.TestCase):
    """Verify clean init, atomic persistence, backups, streaks, and 84-day heatmap."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="dsa_store_test_"))
        self.store = DSAStore(
            data_path=self.tmp_dir / "data" / "dsa_logs.json",
            backups_dir=self.tmp_dir / "data" / "backups",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_clean_initialization_zero_problems(self) -> None:
        dsa_logs_md = REPO_ROOT / "DSA_Logs.md"
        before_hash = hashlib.sha256(dsa_logs_md.read_bytes()).hexdigest()

        state = self.store.get_state()
        self.assertEqual(len(state["topics"]), 16)
        self.assertEqual(
            [t["id"] for t in state["topics"]],
            [t["id"] for t in CANONICAL_TOPICS],
        )
        self.assertEqual(state["problems"], [])
        self.assertEqual(state["stats"]["total_solved"], 0)
        self.assertEqual(state["stats"]["topics_unlocked"], 0)
        self.assertEqual(state["stats"]["total_topics"], 16)
        self.assertEqual(state["stats"]["current_streak"], 0)
        self.assertEqual(state["stats"]["longest_streak"], 0)
        self.assertEqual(state["stats"]["last_updated_display"], "No executions yet")
        self.assertEqual(len(state["stats"]["heatmap"]), 84)
        self.assertTrue(all(day["count"] == 0 for day in state["stats"]["heatmap"]))
        self.assertEqual(
            state["stats"]["heatmap"][-1]["date"],
            datetime.now().astimezone().date().isoformat(),
        )

        after_hash = hashlib.sha256(dsa_logs_md.read_bytes()).hexdigest()
        self.assertEqual(before_hash, after_hash)

    def test_streak_and_heatmap_calculation(self) -> None:
        today = datetime.now().astimezone().replace(hour=14, minute=30, second=0, microsecond=0)
        # Active 3-day streak ending today + older 5-day streak 20 days ago
        offsets = [0, 0, 1, 2, 20, 21, 22, 23, 24]
        problems = []
        for idx, days_ago in enumerate(offsets):
            dt = today - timedelta(days=days_ago)
            problems.append(
                {
                    "id": f"p-{idx}",
                    "topic_id": "arrays-hashing" if idx % 2 == 0 else "two-pointers",
                    "title": f"Problem {idx}",
                    "difficulty": ["Easy", "Medium", "Hard"][idx % 3],
                    "key_insight": "",
                    "question_md": "desc",
                    "python_code": "pass",
                    "workflow_text": "",
                    "logged_at": dt.isoformat(timespec="seconds"),
                    "logged_display": dt.strftime("%b %d, %Y · %I:%M %p"),
                    "updated_at": dt.isoformat(timespec="seconds"),
                    "solve_duration_sec": 60,
                }
            )

        stats = self.store.compute_stats(
            {"topics": CANONICAL_TOPICS, "problems": problems}
        )
        self.assertEqual(stats["total_solved"], 9)
        self.assertEqual(stats["topics_unlocked"], 2)
        self.assertEqual(stats["current_streak"], 3)
        self.assertEqual(stats["longest_streak"], 5)
        self.assertEqual(stats["easy_count"], 3)
        self.assertEqual(stats["medium_count"], 3)
        self.assertEqual(stats["hard_count"], 3)
        self.assertEqual(len(stats["heatmap"]), 84)
        heatmap_map = {cell["date"]: cell["count"] for cell in stats["heatmap"]}
        self.assertEqual(heatmap_map[today.date().isoformat()], 2)
        self.assertEqual(heatmap_map[(today - timedelta(days=1)).date().isoformat()], 1)
        self.assertEqual(heatmap_map[(today - timedelta(days=20)).date().isoformat()], 1)

    def test_rolling_backups_pruned_at_max_limit(self) -> None:
        for idx in range(MAX_BACKUPS + 5):
            self.store.add_problem(
                {
                    "topic_id": "arrays-hashing",
                    "title": f"Backup Probe {idx}",
                    "difficulty": "Easy",
                    "question_md": f"Q {idx}",
                }
            )
        backups = list((self.tmp_dir / "data" / "backups").glob("dsa_logs_*.json"))
        self.assertEqual(len(backups), MAX_BACKUPS)


class TestRestApiAndPdfMonograph(unittest.TestCase):
    """End-to-end REST API, PDF monograph generation, and page-count verification."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="dsa_api_test_"))
        self.server = create_server(host="127.0.0.1", port=0, base_dir=self.tmp_dir)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
    ) -> tuple[int, dict, bytes]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers.items()), err.read()

    def test_full_crud_stacking_and_pdf_verification(self) -> None:
        # 1. Clean state & static asset serving + path traversal guard
        status, _, body = self._request("GET", "/api/state")
        self.assertEqual(status, 200)
        state = json.loads(body)
        self.assertEqual(len(state["topics"]), 16)
        self.assertEqual(state["problems"], [])

        status, _, index_bytes = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Atelier", index_bytes)

        status, _, _ = self._request("GET", "/static/../../etc/passwd")
        self.assertEqual(status, 404)

        # 2. On-demand 0-problem PDF must be valid %PDF- with EXACTLY 17 pages
        status, headers, pdf_bytes = self._request("GET", "/pdf/DSA_Master_Log.pdf")
        self.assertEqual(status, 200)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertIn("application/pdf", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "no-store")

        pdf_path = self.tmp_dir / "DSA_Master_Log.pdf"
        self.assertTrue(pdf_path.exists())
        self.assertEqual(count_pdf_pages(pdf_path), 17)
        self.assertEqual(_pdfinfo_pages(pdf_path), 17)

        # 3. Preview Markdown endpoint
        status, _, body = self._request(
            "POST",
            "/api/preview-md",
            {"markdown": "Complexity is $O(n^2)$ and $1 \\le n \\le 10^5$."},
        )
        self.assertEqual(status, 200)
        preview = json.loads(body)
        self.assertIn("<sup>2</sup>", preview["html"])
        self.assertIn("≤", preview["html"])
        self.assertIn("10<sup>5</sup>", preview["html"])

        # 4. POST realistic problem under Stack & Monotonic Stack
        sample1 = _make_sample_daily_temperatures()
        status, _, body = self._request("POST", "/api/problems", sample1)
        self.assertEqual(status, 201)
        created1 = json.loads(body)
        prob1 = created1["problem"]
        self.assertEqual(prob1["topic_id"], "stack-monotonic-stack")
        self.assertEqual(prob1["title"], "739. Daily Temperatures")
        self.assertRegex(
            prob1["logged_at"],
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$",
        )
        self.assertRegex(
            prob1["logged_display"],
            r"^[A-Z][a-z]{2} \d{1,2}, \d{4} · \d{2}:\d{2} (AM|PM)$",
        )
        self.assertGreater(created1["build_ms"], 0)
        self.assertEqual(created1["state"]["stats"]["total_solved"], 1)
        self.assertEqual(created1["state"]["stats"]["topics_unlocked"], 1)
        self.assertEqual(created1["state"]["stats"]["current_streak"], 1)

        # Verify generated PDF contents & that remaining 15 unsolved chapters are 1 blank page each
        total_pages = count_pdf_pages(pdf_path)
        self.assertEqual(total_pages, _pdfinfo_pages(pdf_path))
        self.assertEqual(created1["state"]["pdf"]["page_count"], total_pages)
        self.assertGreater(total_pages, 17)

        full_text = _pdftotext(pdf_path)
        self.assertIn("739. Daily Temperatures", full_text)
        self.assertIn(prob1["logged_display"], full_text)
        self.assertIn("temperatures.length", full_text)
        self.assertIn("≤", full_text)
        self.assertIn("def dailyTemperatures", full_text)
        self.assertIn("STEP 001", full_text)
        self.assertIn("STEP 150", full_text)
        self.assertIn("RESULT: [1, 1, 4, 2, 1, 1, 0, 0]", full_text)

        # Count open chapter pages: 15 unsolved chapters must each occupy strictly 1 page
        open_chapter_pages = 0
        for pno in range(2, total_pages + 1):
            page_text = _pdftotext(pdf_path, first_page=pno, last_page=pno)
            if "0 LOGGED" in page_text.upper() and "OPEN CHAPTER" in page_text.upper():
                open_chapter_pages += 1
        self.assertEqual(open_chapter_pages, 15)
        # Cover (1) + 15 open single pages + solved chapter pages == total_pages
        # Verify chapters 1..3 are pages 2..4 (1 page each before chapter 4 starts on page 5)
        self.assertIn("Arrays & Hashing", _pdftotext(pdf_path, 2, 2))
        self.assertIn("Two Pointers", _pdftotext(pdf_path, 3, 3))
        self.assertIn("Sliding Window", _pdftotext(pdf_path, 4, 4))
        self.assertIn("Stack & Monotonic Stack", _pdftotext(pdf_path, 5, 5))
        # Last 12 pages must be chapters 05..16, 1 page each
        self.assertIn("Binary Search", _pdftotext(pdf_path, total_pages - 11, total_pages - 11))
        self.assertIn("Bit Manipulation & Math", _pdftotext(pdf_path, total_pages, total_pages))

        # 5. Stack a 2nd problem sequentially under the SAME topic
        sample2 = {
            "topic_id": "stack-monotonic-stack",
            "title": "84. Largest Rectangle in Histogram",
            "difficulty": "Hard",
            "key_insight": "Monotonic increasing stack finds nearest smaller bar on both left and right in O(n).",
            "question_md": "Given `heights` of length $1 \\le n \\le 10^5$, return max rectangle area.",
            "python_code": "def largestRectangleArea(heights):\n    stack, best = [], 0\n    for i, h in enumerate(heights + [0]):\n        while stack and heights[stack[-1]] > h:\n            height = heights[stack.pop()]\n            width = i if not stack else i - stack[-1] - 1\n            best = max(best, height * width)\n        stack.append(i)\n    return best\n",
            "workflow_text": "heights=[2,1,5,6,2,3] -> pop 6 (area 6), pop 5 (area 10) -> max=10",
            "solve_duration_sec": 1220,
        }
        status, _, body = self._request("POST", "/api/problems", sample2)
        self.assertEqual(status, 201)
        created2 = json.loads(body)
        prob2 = created2["problem"]
        self.assertEqual(created2["state"]["stats"]["total_solved"], 2)
        self.assertEqual(created2["state"]["stats"]["chapter_counts"]["stack-monotonic-stack"], 2)
        stacked_text = _pdftotext(pdf_path)
        self.assertIn("#04.1", stacked_text)
        self.assertIn("#04.2", stacked_text)
        self.assertIn("84. Largest Rectangle in Histogram", stacked_text)

        # 6. PUT update preserves logged_at & logged_display, updates content
        status, _, body = self._request(
            "PUT",
            f"/api/problems/{prob1['id']}",
            {
                "title": "739. Daily Temperatures (Revised)",
                "key_insight": "Updated insight: store strictly decreasing unresolved indices.",
            },
        )
        self.assertEqual(status, 200)
        updated1 = json.loads(body)["problem"]
        self.assertEqual(updated1["title"], "739. Daily Temperatures (Revised)")
        self.assertEqual(updated1["logged_at"], prob1["logged_at"])
        self.assertEqual(updated1["logged_display"], prob1["logged_display"])

        # 7. DELETE both problems -> returns to clean 17-page monograph
        status, _, body = self._request("DELETE", f"/api/problems/{prob1['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["deleted_id"], prob1["id"])

        status, _, body = self._request("DELETE", f"/api/problems/{prob2['id']}")
        self.assertEqual(status, 200)
        after_del = json.loads(body)
        self.assertEqual(after_del["state"]["stats"]["total_solved"], 0)
        self.assertEqual(count_pdf_pages(pdf_path), 17)
        self.assertEqual(_pdfinfo_pages(pdf_path), 17)

        # 8. POST custom topic -> 17 topics, 18-page monograph (1 cover + 17 blank chapters)
        status, _, body = self._request("POST", "/api/topics", {"name": "Segment Trees & Fenwick"})
        self.assertEqual(status, 201)
        topic_resp = json.loads(body)
        self.assertEqual(topic_resp["topic"]["num"], 17)
        self.assertEqual(topic_resp["topic"]["id"], "segment-trees-fenwick")
        self.assertEqual(count_pdf_pages(pdf_path), 18)
        self.assertEqual(_pdfinfo_pages(pdf_path), 18)

        # 9. Validation errors
        status, _, _ = self._request("POST", "/api/problems", {"topic_id": "arrays-hashing", "title": ""})
        self.assertEqual(status, 400)
        status, _, _ = self._request("DELETE", "/api/problems/nonexistent-id")
        self.assertEqual(status, 404)


class TestPdfStressAndUiBoundaries(unittest.TestCase):
    """Stress test huge 15,000+ char dry runs and verify pure copy-paste UI constraints."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="dsa_stress_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_15000_char_dry_run_stress_pdf(self) -> None:
        store = DSAStore(
            data_path=self.tmp_dir / "dsa_logs.json",
            backups_dir=self.tmp_dir / "backups",
        )
        big_lines = [
            f"ITER {i:03d} | ptr_l={i:03d} ptr_r={250 - i:03d} | window_sum={i * 17:05d} "
            f"| state={'->'.join(['A', 'B', 'C', 'D', 'E'])} | invariant=OK"
            for i in range(1, 211)
        ]
        huge_trace = "\n".join(big_lines)
        self.assertGreater(len(huge_trace), 15000)

        store.add_problem(
            {
                "topic_id": "sliding-window",
                "title": "76. Minimum Window Substring (Stress Trace)",
                "difficulty": "Hard",
                "key_insight": "Expand right until all target frequencies are met, then greedily shrink left.",
                "question_md": "Given strings `s` and `t` of lengths $m$ and $n$ ($1 \\le m, n \\le 10^5$), find minimum window.",
                "python_code": "def minWindow(s: str, t: str) -> str:\n    return ''\n",
                "workflow_text": huge_trace,
                "solve_duration_sec": 1840,
            }
        )
        state = store.get_state()
        out_pdf = self.tmp_dir / "stress.pdf"
        res = build_pdf(state, out_pdf)

        self.assertTrue(out_pdf.exists())
        self.assertTrue(out_pdf.read_bytes().startswith(b"%PDF-"))
        pdfinfo_count = _pdfinfo_pages(out_pdf)
        self.assertEqual(res["page_count"], pdfinfo_count)
        self.assertEqual(count_pdf_pages(out_pdf), pdfinfo_count)
        # Multi-page flow: 1 cover + 15 blank chapters + >=3 pages for 210-line trace
        self.assertGreaterEqual(pdfinfo_count, 19)

        extracted = _pdftotext(out_pdf)
        self.assertIn("ITER 001", extracted)
        self.assertIn("ITER 210", extracted)

    def test_pure_copy_paste_ui_no_md_file_upload(self) -> None:
        index_html = (REPO_ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
        app_js = (REPO_ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
        styles_css = (REPO_ROOT / "app" / "static" / "styles.css").read_text(encoding="utf-8")

        # Pure copy-paste only: zero file upload inputs or .md import controls
        self.assertNotRegex(index_html, r'type\s*=\s*["\']file["\']')
        self.assertNotRegex(app_js, r'type\s*=\s*["\']file["\']')
        self.assertNotIn("FileReader", app_js)
        self.assertNotIn("DSA_Logs.md", app_js)

        # Offline-first: no external CDN fonts or scripts
        for content in (index_html, styles_css, app_js):
            self.assertNotIn("fonts.googleapis.com", content)
            self.assertNotIn("cdnjs.cloudflare.com", content)
            self.assertNotIn("unpkg.com", content)
            self.assertNotIn("cdn.jsdelivr.net", content)

    def test_launcher_script_valid_and_executable(self) -> None:
        launcher = REPO_ROOT / "start_dsa_logger.sh"
        self.assertTrue(launcher.is_file())
        self.assertTrue(launcher.stat().st_mode & 0o111, "start_dsa_logger.sh must be executable")
        proc = subprocess.run(
            ["bash", "-n", str(launcher)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"bash -n failed: {proc.stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
