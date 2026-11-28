"""Swiss Editorial Monograph PDF engine for the DSA Atelier.

Generates a print-ready A4 HTML document ("The Algorithmic Monograph") and
compiles it to PDF via local headless Chrome, Chromium, or Microsoft Edge.
Uses only Python stdlib plus `markdown` and `pygments`.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from pygments import lex
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer

try:
    from app.math_renderer import render_markdown_with_math
except Exception:  # pragma: no cover - fallback when imported standalone
    try:
        from .math_renderer import render_markdown_with_math  # type: ignore[no-redef]
    except Exception:
        import markdown as _md

        def render_markdown_with_math(md_text: str) -> str:
            """Minimal fallback Markdown renderer if math_renderer is unavailable."""
            if not md_text:
                return ""
            return _md.markdown(
                md_text,
                extensions=["fenced_code", "tables", "sane_lists", "nl2br"],
            )


def find_chrome_binary() -> str:
    """Locate a local Chromium-based browser for headless PDF printing (Linux, Windows, macOS)."""
    env_override = os.environ.get("DSA_CHROME_PATH", "").strip()
    if env_override:
        if Path(env_override).is_file():
            return env_override
        found_override = shutil.which(env_override)
        if found_override:
            return found_override
        raise RuntimeError(f"DSA_CHROME_PATH is set to '{env_override}', which does not exist.")

    # 1. PATH lookup across platforms
    for candidate in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome",
        "msedge",
    ):
        found = shutil.which(candidate)
        if found:
            return found

    # 2. Standard OS installation paths
    candidates: list[Path] = []
    if os.name == "nt":
        for root in (
            os.environ.get("PROGRAMFILES"),
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("LOCALAPPDATA"),
        ):
            if not root:
                continue
            base = Path(root)
            candidates.extend(
                [
                    base / "Google" / "Chrome" / "Application" / "chrome.exe",
                    base / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                    base / "Chromium" / "Application" / "chrome.exe",
                ]
            )
    else:
        candidates.extend(
            [
                Path("/usr/bin/google-chrome"),
                Path("/usr/bin/google-chrome-stable"),
                Path("/usr/bin/chromium"),
                Path("/usr/bin/chromium-browser"),
                Path("/snap/bin/chromium"),
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            ]
        )

    for path in candidates:
        if path.is_file():
            return str(path)

    raise RuntimeError(
        "No Chromium-based browser found for PDF generation. "
        "Install Google Chrome, Chromium, or Microsoft Edge, or set DSA_CHROME_PATH."
    )


try:
    CHROME_BINARY = find_chrome_binary()
except RuntimeError:
    CHROME_BINARY = "google-chrome"

# Pygments Token -> short CSS class mapper (matches standard HtmlFormatter classes)
_PYGMENTS_FORMATTER = HtmlFormatter(nowrap=True)
_TOKEN_CLASS_CACHE: dict[Any, str] = {}


def _token_css_class(ttype: Any) -> str:
    """Resolve a Pygments token type to its short CSS class name (e.g. 'k', 's2')."""
    cached = _TOKEN_CLASS_CACHE.get(ttype)
    if cached is not None:
        return cached
    cls = _PYGMENTS_FORMATTER._get_css_class(ttype)  # noqa: SLF001
    _TOKEN_CLASS_CACHE[ttype] = cls or ""
    return cls or ""


def _highlight_python_lines(code: str) -> list[str]:
    """Syntax-highlight Python code into a list of self-contained HTML lines.

    Splitting at the token level ensures multi-line tokens (such as docstrings)
    never leave unclosed <span> tags across table rows, allowing seamless
    multi-page printing with aligned line numbers.
    """
    normalized = code.replace("\r\n", "\n").replace("\r", "\n")
    # Remove a single trailing newline so we don't emit a phantom empty last line
    if normalized.endswith("\n"):
        normalized = normalized[:-1]
    if not normalized:
        return [""]

    lines: list[list[str]] = [[]]
    for ttype, value in lex(normalized, PythonLexer()):
        css_cls = _token_css_class(ttype)
        parts = value.split("\n")
        for idx, part in enumerate(parts):
            if idx > 0:
                lines.append([])
            if not part:
                continue
            escaped = html.escape(part, quote=False)
            if css_cls:
                lines[-1].append(f'<span class="{css_cls}">{escaped}</span>')
            else:
                lines[-1].append(escaped)

    # lex() may append a trailing newline token; drop phantom final line if added
    orig_line_count = normalized.count("\n") + 1
    if len(lines) > orig_line_count and not lines[-1]:
        lines.pop()

    return ["".join(row) if row else "&nbsp;" for row in lines]


def _format_duration(seconds: int | float | None) -> str:
    """Format solve duration in seconds into a crisp compact label."""
    if not seconds:
        return ""
    total = int(seconds)
    if total <= 0:
        return ""
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m {secs:02d}s" if secs > 0 else f"{minutes}m"
    return f"{secs}s"


def _format_logged_display(problem: dict[str, Any]) -> str:
    """Return the exact display date & time for a problem entry."""
    display = (problem.get("logged_display") or "").strip()
    if display:
        return display
    logged_at = (problem.get("logged_at") or "").strip()
    if logged_at:
        try:
            dt = datetime.fromisoformat(logged_at)
            return dt.strftime("%b %d, %Y · %I:%M %p")
        except ValueError:
            return logged_at
    return "Date not recorded"


def _difficulty_meta(difficulty: str | None) -> tuple[str, str, str]:
    """Return (label, css_slug, short_initial) for a difficulty value."""
    raw = (difficulty or "Medium").strip().lower()
    if raw == "easy":
        return ("EASY", "easy", "E")
    if raw == "hard":
        return ("HARD", "hard", "H")
    return ("MEDIUM", "medium", "M")


def _slug_anchor(prefix: str, value: str) -> str:
    """Build a safe HTML anchor id."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(value or "")).strip("-")
    return f"{prefix}-{cleaned or 'item'}"


def _build_monograph_css() -> str:
    """Return the complete Swiss Editorial print CSS for The Algorithmic Monograph."""
    return r"""
@page {
  size: A4 portrait;
  margin: 15mm 14mm 16mm 14mm;
  @top-left {
    content: "ALGORITHMIC MONOGRAPH \00B7  DSA ARCHIVE";
    font-family: "Noto Sans", "Liberation Sans", sans-serif;
    font-size: 6.6pt;
    font-weight: 500;
    letter-spacing: 0.14em;
    color: #71717A;
    vertical-align: bottom;
    padding-bottom: 3mm;
  }
  @top-right {
    content: none;
  }
  @bottom-left {
    content: "PERSONAL STUDY EDITION";
    font-family: "Noto Sans", "Liberation Sans", sans-serif;
    font-size: 6.6pt;
    font-weight: 500;
    letter-spacing: 0.14em;
    color: #71717A;
    vertical-align: top;
    padding-top: 3mm;
  }
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: "Noto Sans", "Liberation Sans", sans-serif;
    font-size: 6.8pt;
    font-weight: 500;
    letter-spacing: 0.06em;
    color: #52525B;
    vertical-align: top;
    padding-top: 3mm;
  }
}

@page :first {
  margin: 14mm 14mm 14mm 14mm;
  @top-left { content: none; }
  @top-right { content: none; }
  @bottom-left { content: none; }
  @bottom-right { content: none; }
}

:root {
  --page-bg: #FFFFFF;
  --ink: #18181B;
  --graphite: #52525B;
  --muted: #71717A;
  --faint: #A1A1AA;
  --rule: #D4D4D8;
  --rule-soft: #E4E4E7;
  --vermilion: #C8431F;
  --vermilion-deep: #B53514;
  --paper-plate: #F9F8F5;
  --draft-plate: #F8F7F4;
  --plate-border: #DFDDD6;
  --easy: #1E6B4B;
  --easy-bg: #F3F8F5;
  --medium: #B4690E;
  --medium-bg: #FCF8F0;
  --hard: #B42318;
  --hard-bg: #FDF3F2;
  --font-serif: "P052", "Noto Serif Display", "Noto Serif", "Palatino Linotype", "Book Antiqua", Georgia, serif;
  --font-sans: "Noto Sans", "Liberation Sans", "Segoe UI", sans-serif;
  --font-mono: "DejaVu Sans Mono", "Noto Mono", "Liberation Mono", "Cascadia Mono", Consolas, monospace;
}

* {
  box-sizing: border-box;
  -webkit-print-color-adjust: exact !important;
  print-color-adjust: exact !important;
}

html, body {
  margin: 0;
  padding: 0;
  background: var(--page-bg);
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 9pt;
  line-height: 1.48;
  font-kerning: normal;
}

a {
  color: inherit;
  text-decoration: none;
}

/* =====================================================================
   PAGE 1 — COVER & MASTER TABLE OF CONTENTS
   ===================================================================== */
.cover-page {
  display: block;
  width: 100%;
}

.cover-top-rule {
  border-top: 1.5pt solid var(--ink);
  padding-top: 2.5mm;
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 4.5mm;
}

.kicker {
  font-family: var(--font-sans);
  font-size: 6.8pt;
  font-weight: 600;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--graphite);
}

.kicker--vermilion {
  color: var(--vermilion);
}

.cover-title {
  font-family: var(--font-serif);
  font-size: 27pt;
  font-weight: 700;
  line-height: 1.08;
  letter-spacing: -0.015em;
  color: var(--ink);
  margin: 0 0 3.2mm 0;
}

.cover-accent-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6mm;
  margin-bottom: 5.5mm;
}

.cover-vermilion-bar {
  width: 26mm;
  height: 2pt;
  background: var(--vermilion);
  flex-shrink: 0;
}

.cover-meta {
  font-family: var(--font-sans);
  font-size: 7.5pt;
  color: var(--graphite);
  display: flex;
  align-items: center;
  gap: 3mm;
}

.cover-meta strong {
  color: var(--ink);
  font-weight: 600;
}

.cover-meta-sep {
  color: var(--faint);
}

/* 4-Column Telemetry Ledger */
.telemetry-ledger {
  width: 100%;
  border-collapse: collapse;
  border-top: 0.75pt solid var(--ink);
  border-bottom: 0.75pt solid var(--rule);
  margin-bottom: 5mm;
  table-layout: fixed;
}

.telemetry-ledger td {
  padding: 3mm 3.2mm 3.2mm 3.2mm;
  vertical-align: top;
  border-right: 0.75pt solid var(--rule-soft);
}

.telemetry-ledger td:first-child {
  padding-left: 0;
}

.telemetry-ledger td:last-child {
  border-right: none;
  padding-right: 0;
}

.ledger-label {
  font-family: var(--font-sans);
  font-size: 6.4pt;
  font-weight: 600;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
  margin-bottom: 1.2mm;
}

.ledger-value {
  font-family: var(--font-serif);
  font-size: 17.5pt;
  font-weight: 700;
  line-height: 1.05;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.ledger-value--muted {
  font-size: 11.5pt;
  font-weight: 400;
  color: var(--muted);
}

.ledger-sub {
  font-family: var(--font-sans);
  font-size: 6.8pt;
  color: var(--muted);
  margin-top: 1mm;
}

.diff-mix {
  font-family: var(--font-sans);
  font-size: 9.5pt;
  font-weight: 600;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
  margin-top: 1.4mm;
}

.diff-mix-e { color: var(--easy); }
.diff-mix-m { color: var(--medium); }
.diff-mix-h { color: var(--hard); }
.diff-mix-dot { color: var(--faint); margin: 0 1mm; font-weight: 400; }

/* 16-Chapter Visual Progress Strip */
.progress-strip-block {
  margin-bottom: 5.5mm;
}

.progress-strip-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 2mm;
}

.progress-strip-stat {
  font-family: var(--font-mono);
  font-size: 7pt;
  color: var(--graphite);
}

.progress-strip {
  display: grid;
  grid-template-columns: repeat(16, 1fr);
  gap: 1.4mm;
}

.progress-cell {
  display: block;
  text-align: center;
  font-family: var(--font-mono);
  font-size: 6.8pt;
  font-weight: 500;
  line-height: 1;
  padding: 2mm 0;
  border: 0.75pt solid var(--rule);
  color: var(--muted);
  background: var(--page-bg);
}

.progress-cell--unlocked {
  background: var(--vermilion);
  border-color: var(--vermilion);
  color: #FFFFFF;
  font-weight: 700;
}

/* Master Table of Contents */
.toc-section {
  display: block;
}

.toc-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  border-bottom: 0.75pt solid var(--ink);
  padding-bottom: 1.6mm;
  margin-bottom: 3.5mm;
}

.toc-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 8mm;
  align-items: start;
}

.toc-col {
  display: block;
}

.toc-chapter {
  border-bottom: 0.5pt solid var(--rule-soft);
  padding: 2.3mm 0;
  break-inside: avoid;
}

.toc-chapter:last-child {
  border-bottom: 0.5pt solid var(--rule);
}

.toc-chapter-link {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 2mm;
}

.toc-chapter-left {
  display: flex;
  align-items: baseline;
  gap: 2mm;
  min-width: 0;
}

.toc-num {
  font-family: var(--font-mono);
  font-size: 7.4pt;
  font-weight: 600;
  color: var(--muted);
  width: 5.5mm;
  flex-shrink: 0;
}

.toc-chapter--active .toc-num {
  color: var(--vermilion);
}

.toc-dot {
  display: inline-block;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  border: 0.85pt solid var(--faint);
  background: transparent;
  flex-shrink: 0;
  transform: translateY(-0.6px);
}

.toc-dot--active {
  background: var(--vermilion);
  border-color: var(--vermilion);
}

.toc-name {
  font-family: var(--font-sans);
  font-size: 8.6pt;
  font-weight: 500;
  color: #3F3F46;
  line-height: 1.25;
}

.toc-chapter--active .toc-name {
  color: var(--ink);
  font-weight: 600;
}

.toc-count {
  font-family: var(--font-mono);
  font-size: 6.7pt;
  color: var(--faint);
  white-space: nowrap;
  flex-shrink: 0;
}

.toc-chapter--active .toc-count {
  color: var(--vermilion);
  font-weight: 600;
}

/* Nested problem links inside TOC when chapter has logged problems */
.toc-problems {
  margin: 1.4mm 0 0.4mm 8.5mm;
  padding: 0;
  list-style: none;
}

.toc-problem-item {
  margin: 0.8mm 0;
}

.toc-problem-link {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 2mm;
  font-size: 7.2pt;
  line-height: 1.3;
  color: var(--graphite);
}

.toc-problem-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.toc-problem-idx {
  font-family: var(--font-mono);
  font-size: 6.6pt;
  color: var(--muted);
  margin-right: 1mm;
}

.toc-problem-diff {
  font-family: var(--font-mono);
  font-size: 6.2pt;
  font-weight: 700;
  margin-right: 1mm;
}

.toc-problem-diff--easy { color: var(--easy); }
.toc-problem-diff--medium { color: var(--medium); }
.toc-problem-diff--hard { color: var(--hard); }

.toc-problem-date {
  font-family: var(--font-mono);
  font-size: 6.2pt;
  color: var(--muted);
  white-space: nowrap;
  flex-shrink: 0;
}

.cover-colophon {
  margin-top: 6mm;
  padding-top: 2.5mm;
  border-top: 0.75pt solid var(--rule);
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-family: var(--font-sans);
  font-size: 6.5pt;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--muted);
}

/* =====================================================================
   CHAPTERS 01..16 — SHARED OPENER & TWO EXACT STATES
   ===================================================================== */
.chapter {
  display: block;
  break-before: page;
  page-break-before: always;
}

.chapter-opener {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: 5mm;
  padding-bottom: 3.5mm;
  border-bottom: 0.75pt solid var(--ink);
  margin-bottom: 5.5mm;
  break-inside: avoid;
  break-after: avoid;
}

.chapter-opener-left {
  display: flex;
  align-items: flex-end;
  gap: 4.5mm;
  min-width: 0;
}

.chapter-numeral {
  font-family: var(--font-serif);
  font-size: 32pt;
  font-weight: 400;
  line-height: 0.86;
  letter-spacing: -0.02em;
  color: var(--rule);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.chapter--active .chapter-numeral {
  color: var(--ink);
}

.chapter-heading-group {
  display: block;
  min-width: 0;
}

.chapter-kicker {
  font-family: var(--font-sans);
  font-size: 6.6pt;
  font-weight: 600;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--muted);
  margin-bottom: 1.2mm;
}

.chapter--active .chapter-kicker {
  color: var(--vermilion);
}

.chapter-title {
  font-family: var(--font-serif);
  font-size: 19pt;
  font-weight: 700;
  line-height: 1.1;
  color: var(--ink);
  margin: 0;
}

.chapter-opener-right {
  text-align: right;
  flex-shrink: 0;
}

.chapter-status-pill {
  display: inline-block;
  font-family: var(--font-sans);
  font-size: 6.5pt;
  font-weight: 600;
  letter-spacing: 0.13em;
  text-transform: uppercase;
  padding: 1.3mm 2.6mm;
  border: 0.75pt solid var(--rule);
  color: var(--muted);
  background: var(--page-bg);
}

.chapter-status-pill--active {
  border-color: var(--vermilion);
  color: var(--vermilion);
}

.chapter-tally {
  margin-top: 1.4mm;
  font-family: var(--font-mono);
  font-size: 6.8pt;
  color: var(--graphite);
}

/* STATE A — UNSOLVED CHAPTER: PURE WHITE CANVAS + SUBTLE REGISTRATION MARKS */
/* Printable A4 height = 266mm; opener ~22mm + margin 5.5mm + canvas 222mm = 249.5mm (strictly 1 page!) */
.open-canvas {
  position: relative;
  width: 100%;
  height: 222mm;
  background: var(--page-bg);
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  align-items: center;
  padding: 8mm;
  break-inside: avoid;
}

.reg-mark {
  position: absolute;
  width: 5.5mm;
  height: 5.5mm;
  pointer-events: none;
}

.reg-mark--tl {
  top: 0;
  left: 0;
  border-top: 0.75pt solid var(--rule);
  border-left: 0.75pt solid var(--rule);
}

.reg-mark--tr {
  top: 0;
  right: 0;
  border-top: 0.75pt solid var(--rule);
  border-right: 0.75pt solid var(--rule);
}

.reg-mark--bl {
  bottom: 0;
  left: 0;
  border-bottom: 0.75pt solid var(--rule);
  border-left: 0.75pt solid var(--rule);
}

.reg-mark--br {
  bottom: 0;
  right: 0;
  border-bottom: 0.75pt solid var(--rule);
  border-right: 0.75pt solid var(--rule);
}

.open-canvas-caption {
  font-family: var(--font-sans);
  font-size: 7.4pt;
  font-style: italic;
  letter-spacing: 0.02em;
  color: var(--faint);
  margin: 0;
}

/* =====================================================================
   STATE B — SOLVED CHAPTER: PROBLEM ENTRIES
   ===================================================================== */
.problem-entry {
  display: block;
}

.problem-entry--subsequent {
  break-before: page;
  page-break-before: always;
}

.chapter-continuation {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-family: var(--font-sans);
  font-size: 6.6pt;
  font-weight: 600;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
  border-bottom: 0.5pt solid var(--rule);
  padding-bottom: 1.6mm;
  margin-bottom: 4.5mm;
  break-after: avoid;
}

/* 1. Problem Header Band */
.problem-header {
  padding-bottom: 3mm;
  border-bottom: 0.75pt solid var(--rule);
  margin-bottom: 4mm;
  break-inside: avoid;
  break-after: avoid;
}

.problem-header-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 4mm;
}

.problem-title-wrap {
  display: flex;
  align-items: baseline;
  gap: 2.5mm;
  min-width: 0;
}

.problem-index {
  font-family: var(--font-mono);
  font-size: 8.5pt;
  font-weight: 700;
  color: var(--vermilion);
  flex-shrink: 0;
}

.problem-title {
  font-family: var(--font-serif);
  font-size: 14.5pt;
  font-weight: 700;
  line-height: 1.18;
  color: var(--ink);
  margin: 0;
}

.diff-stamp {
  display: inline-block;
  font-family: var(--font-sans);
  font-size: 6.5pt;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  padding: 1mm 2.4mm;
  border-width: 0.85pt;
  border-style: solid;
  flex-shrink: 0;
  margin-top: 0.8mm;
}

.diff-stamp--easy {
  color: var(--easy);
  border-color: var(--easy);
  background: var(--easy-bg);
}

.diff-stamp--medium {
  color: var(--medium);
  border-color: var(--medium);
  background: var(--medium-bg);
}

.diff-stamp--hard {
  color: var(--hard);
  border-color: var(--hard);
  background: var(--hard-bg);
}

.problem-meta-row {
  margin-top: 1.6mm;
  font-family: var(--font-sans);
  font-size: 7.5pt;
  color: var(--graphite);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2.2mm;
}

.problem-meta-strong {
  color: var(--ink);
  font-weight: 600;
}

.meta-dot {
  color: var(--faint);
}

/* 2. Key Insight Marginalia */
.insight-callout {
  border-left: 2.5pt solid var(--vermilion);
  background: var(--paper-plate);
  padding: 2.6mm 3.8mm;
  margin: 0 0 4.5mm 0;
  break-inside: avoid;
}

.insight-label {
  font-family: var(--font-sans);
  font-size: 6.3pt;
  font-weight: 700;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--vermilion);
  margin-bottom: 1mm;
}

.insight-body {
  font-family: var(--font-serif);
  font-size: 9.4pt;
  font-style: italic;
  line-height: 1.44;
  color: var(--ink);
  margin: 0;
}

/* Editorial Section Headings (I, II, III) */
.entry-section {
  display: block;
  margin-bottom: 5mm;
}

.entry-section:last-child {
  margin-bottom: 0;
}

.section-bar {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  border-bottom: 0.75pt solid var(--rule);
  padding-bottom: 1.2mm;
  margin-bottom: 2.8mm;
  break-inside: avoid;
  break-after: avoid;
}

.section-bar-title {
  font-family: var(--font-sans);
  font-size: 7pt;
  font-weight: 700;
  letter-spacing: 0.15em;
  text-transform: uppercase;
  color: var(--graphite);
}

.section-bar-meta {
  font-family: var(--font-mono);
  font-size: 6.6pt;
  color: var(--muted);
}

/* 3. Section I — Question & Notes (Markdown + LaTeX Math) */
.question-body {
  display: block;
  font-family: var(--font-sans);
  font-size: 8.8pt;
  line-height: 1.52;
  color: var(--ink);
  overflow-wrap: break-word;
}

.question-body > *:first-child {
  margin-top: 0;
}

.question-body > *:last-child {
  margin-bottom: 0;
}

.question-body h1,
.question-body h2,
.question-body h3,
.question-body h4 {
  font-family: var(--font-serif);
  color: var(--ink);
  margin: 3.4mm 0 1.5mm 0;
  line-height: 1.25;
  break-after: avoid;
}

.question-body h1 { font-size: 12pt; }
.question-body h2 { font-size: 10.8pt; }
.question-body h3 { font-size: 9.8pt; }
.question-body h4 { font-size: 9.2pt; font-family: var(--font-sans); font-weight: 600; }

.question-body p {
  margin: 0 0 2.2mm 0;
}

.question-body ul,
.question-body ol {
  margin: 1.2mm 0 2.6mm 0;
  padding-left: 5.5mm;
}

.question-body li {
  margin: 0.9mm 0;
}

.question-body strong {
  font-weight: 600;
  color: var(--ink);
}

.question-body code {
  font-family: var(--font-mono);
  font-size: 7.9pt;
  background: #F3F2EE;
  border: 0.5pt solid var(--rule-soft);
  padding: 0.25mm 1.1mm;
  color: var(--ink);
}

.question-body pre {
  font-family: var(--font-mono);
  font-size: 7.8pt;
  line-height: 1.42;
  background: var(--paper-plate);
  border: 0.75pt solid var(--plate-border);
  border-left: 2pt solid var(--rule);
  padding: 2.5mm 3.2mm;
  margin: 2.2mm 0 2.8mm 0;
  white-space: pre-wrap;
  overflow-wrap: break-word;
  break-inside: auto;
}

.question-body pre code {
  background: transparent;
  border: none;
  padding: 0;
  font-size: inherit;
}

.question-body blockquote {
  margin: 2.2mm 0;
  padding: 1.5mm 3.5mm;
  border-left: 2pt solid var(--rule);
  color: var(--graphite);
  background: #FAFAFA;
}

.question-body hr {
  border: none;
  border-top: 0.75pt solid var(--rule-soft);
  margin: 3mm 0;
}

.question-body table {
  width: 100%;
  border-collapse: collapse;
  margin: 2.5mm 0;
  font-size: 8.2pt;
}

.question-body th {
  text-align: left;
  font-weight: 600;
  border-top: 0.75pt solid var(--ink);
  border-bottom: 0.75pt solid var(--ink);
  padding: 1.4mm 2mm;
}

.question-body td {
  border-bottom: 0.5pt solid var(--rule-soft);
  padding: 1.3mm 2mm;
  vertical-align: top;
}

/* Rendered LaTeX Math Typography */
.math-inline {
  font-family: var(--font-serif);
  font-size: 9.4pt;
  color: var(--ink);
  white-space: nowrap;
}

.math-display {
  font-family: var(--font-serif);
  font-size: 10.2pt;
  color: var(--ink);
  text-align: center;
  margin: 2.5mm 0;
  padding: 1.8mm 3mm;
  background: #FCFCFA;
  border-top: 0.5pt solid var(--rule-soft);
  border-bottom: 0.5pt solid var(--rule-soft);
  break-inside: avoid;
}

.math-inline sup,
.math-display sup,
.math-inline sub,
.math-display sub {
  font-size: 72%;
  line-height: 0;
}

.math-frac {
  display: inline;
  white-space: nowrap;
}

.math-op,
.math-text {
  font-style: normal;
}

/* 4. Section II — Python 3 Solution (Warm Paper Plate + Editorial Ink Pygments) */
.code-plate {
  display: block;
  background: var(--paper-plate);
  border: 0.75pt solid var(--plate-border);
  padding: 2.4mm 0;
  break-inside: auto;
  box-decoration-break: clone;
}

.code-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-family: var(--font-mono);
  font-size: 8pt;
  line-height: 1.42;
}

.code-table tr {
  break-inside: avoid;
}

.code-ln {
  width: 9.5mm;
  padding: 0 2.2mm 0 2.4mm;
  text-align: right;
  vertical-align: top;
  color: var(--faint);
  font-size: 7.1pt;
  border-right: 0.5pt solid var(--rule-soft);
  user-select: none;
  font-variant-numeric: tabular-nums;
}

.code-src {
  padding: 0 3.2mm 0 3mm;
  vertical-align: top;
  color: var(--ink);
  white-space: pre-wrap;
  overflow-wrap: break-word;
  word-break: break-word;
  tab-size: 4;
}

/* Bespoke Editorial Ink Pygments Palette */
.code-src .k,
.code-src .kc,
.code-src .kd,
.code-src .kn,
.code-src .kp,
.code-src .kr,
.code-src .kt,
.code-src .ow {
  color: #B53514;
  font-weight: 600;
}

.code-src .s,
.code-src .sa,
.code-src .sb,
.code-src .sc,
.code-src .dl,
.code-src .s2,
.code-src .sh,
.code-src .si,
.code-src .sx,
.code-src .sr,
.code-src .s1,
.code-src .ss {
  color: #1E6B4B;
}

.code-src .sd {
  color: #3F6254;
  font-style: italic;
}

.code-src .se {
  color: #9A3412;
  font-weight: 600;
}

.code-src .c,
.code-src .ch,
.code-src .cm,
.code-src .cp,
.code-src .cpf,
.code-src .c1,
.code-src .cs {
  color: #71717A;
  font-style: italic;
}

.code-src .nf,
.code-src .fm,
.code-src .nc {
  color: #1D4E89;
  font-weight: 600;
}

.code-src .nd {
  color: #92400E;
  font-weight: 600;
}

.code-src .nb {
  color: #2B5B84;
}

.code-src .bp {
  color: #52525B;
  font-style: italic;
}

.code-src .m,
.code-src .mb,
.code-src .mf,
.code-src .mh,
.code-src .mi,
.code-src .il,
.code-src .mo {
  color: #9A3412;
}

.code-src .o {
  color: #52525B;
}

.code-src .p {
  color: #52525B;
}

.code-src .err {
  color: #B42318;
}

/* 5. Section III — Execution Workflow (Full-Width Technical Drafting Plate) */
.workflow-plate {
  display: block;
  background: var(--draft-plate);
  border: 0.75pt solid var(--plate-border);
  border-left: 2pt solid var(--graphite);
  padding: 2.8mm 3.4mm;
  break-inside: auto;
  box-decoration-break: clone;
}

.workflow-pre {
  margin: 0;
  padding: 0;
  font-family: var(--font-mono);
  font-size: 8.1pt;
  line-height: 1.36;
  color: var(--ink);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  break-inside: auto;
  tab-size: 4;
}
"""


def _render_problem_entry(
    problem: dict[str, Any],
    topic: dict[str, Any],
    entry_num: int,
) -> str:
    """Render a single chronological problem entry inside a solved chapter."""
    topic_num = int(topic.get("num", 0))
    entry_code = f"#{topic_num:02d}.{entry_num}"
    anchor_id = _slug_anchor("problem", str(problem.get("id", f"{topic_num}-{entry_num}")))
    title = html.escape(str(problem.get("title") or "Untitled Problem"))
    diff_label, diff_slug, _ = _difficulty_meta(problem.get("difficulty"))
    logged_display = html.escape(_format_logged_display(problem))
    duration_str = _format_duration(problem.get("solve_duration_sec"))

    parts: list[str] = []
    entry_cls = "problem-entry" if entry_num == 1 else "problem-entry problem-entry--subsequent"
    parts.append(f'<article id="{anchor_id}" class="{entry_cls}">')

    if entry_num > 1:
        topic_name_esc = html.escape(str(topic.get("name") or ""))
        parts.append(
            '<div class="chapter-continuation">'
            f"<span>CHAPTER {topic_num:02d} &middot; {topic_name_esc}</span>"
            f"<span>ENTRY {entry_code}</span>"
            "</div>"
        )

    # 1. Problem Header Band
    meta_bits = [
        f'<span>Logged <span class="problem-meta-strong">{logged_display}</span></span>'
    ]
    if duration_str:
        meta_bits.append('<span class="meta-dot">&middot;</span>')
        meta_bits.append(
            f'<span>Solve Time <span class="problem-meta-strong">{html.escape(duration_str)}</span></span>'
        )

    parts.append(
        '<header class="problem-header">'
        '<div class="problem-header-top">'
        '<div class="problem-title-wrap">'
        f'<span class="problem-index">{entry_code}</span>'
        f'<h2 class="problem-title">{title}</h2>'
        "</div>"
        f'<span class="diff-stamp diff-stamp--{diff_slug}">{diff_label}</span>'
        "</div>"
        f'<div class="problem-meta-row">{"".join(meta_bits)}</div>'
        "</header>"
    )

    # 2. Key Insight Marginalia
    key_insight = (problem.get("key_insight") or "").strip()
    if key_insight:
        parts.append(
            '<aside class="insight-callout">'
            '<div class="insight-label">KEY INSIGHT</div>'
            f'<p class="insight-body">{html.escape(key_insight)}</p>'
            "</aside>"
        )

    # 3. Section I — Question & Notes
    question_md = (problem.get("question_md") or "").strip()
    if question_md:
        rendered_q = render_markdown_with_math(question_md)
        parts.append(
            '<section class="entry-section">'
            '<div class="section-bar">'
            '<span class="section-bar-title">I &middot; Question &amp; Notes</span>'
            '<span class="section-bar-meta">Problem Specification</span>'
            "</div>"
            f'<div class="question-body">{rendered_q}</div>'
            "</section>"
        )

    # 4. Section II — Python 3 Solution
    python_code = (problem.get("python_code") or "").rstrip("\n")
    if python_code.strip():
        highlighted_lines = _highlight_python_lines(python_code)
        line_count = len(highlighted_lines)
        width = max(2, len(str(line_count)))
        rows = [
            f'<tr><td class="code-ln">{idx:0{width}d}</td><td class="code-src">{line_html}</td></tr>'
            for idx, line_html in enumerate(highlighted_lines, start=1)
        ]
        parts.append(
            '<section class="entry-section">'
            '<div class="section-bar">'
            '<span class="section-bar-title">II &middot; Python 3 Solution</span>'
            f'<span class="section-bar-meta">{line_count} lines &middot; Python 3</span>'
            "</div>"
            '<div class="code-plate">'
            f'<table class="code-table"><tbody>{"".join(rows)}</tbody></table>'
            "</div>"
            "</section>"
        )

    # 5. Section III — Execution Workflow (Plain Text)
    workflow_text = (problem.get("workflow_text") or "").rstrip("\n")
    if workflow_text.strip():
        normalized_wf = workflow_text.replace("\r\n", "\n").replace("\r", "\n")
        wf_lines = normalized_wf.count("\n") + 1
        parts.append(
            '<section class="entry-section">'
            '<div class="section-bar">'
            '<span class="section-bar-title">III &middot; Execution Workflow &middot; Monospace Trace</span>'
            f'<span class="section-bar-meta">{wf_lines} lines &middot; Plain Text</span>'
            "</div>"
            '<div class="workflow-plate">'
            f'<pre class="workflow-pre">{html.escape(normalized_wf)}</pre>'
            "</div>"
            "</section>"
        )

    parts.append("</article>")
    return "".join(parts)


def render_monograph_html(state: dict[str, Any]) -> str:
    """Render the full Swiss Editorial Monograph HTML document from state."""
    topics = list(state.get("topics") or [])
    topics.sort(key=lambda t: int(t.get("num", 0)))
    problems = list(state.get("problems") or [])
    stats = dict(state.get("stats") or {})

    # Group problems by topic_id in chronological order
    problems_by_topic: dict[str, list[dict[str, Any]]] = {
        str(t.get("id")): [] for t in topics
    }
    for prob in problems:
        tid = str(prob.get("topic_id") or "")
        problems_by_topic.setdefault(tid, []).append(prob)

    for tid, plist in problems_by_topic.items():
        plist.sort(key=lambda p: str(p.get("logged_at") or ""))

    # Compute defensive stat defaults if any keys are omitted
    total_topics = int(stats.get("total_topics", len(topics)))
    total_solved = int(stats.get("total_solved", len(problems)))
    chapter_counts: dict[str, int] = dict(stats.get("chapter_counts") or {})
    for t in topics:
        tid = str(t.get("id"))
        chapter_counts.setdefault(tid, len(problems_by_topic.get(tid, [])))

    topics_unlocked = int(
        stats.get(
            "topics_unlocked",
            sum(1 for t in topics if chapter_counts.get(str(t.get("id")), 0) > 0),
        )
    )
    easy_count = int(
        stats.get(
            "easy_count",
            sum(1 for p in problems if str(p.get("difficulty", "")).lower() == "easy"),
        )
    )
    medium_count = int(
        stats.get(
            "medium_count",
            sum(1 for p in problems if str(p.get("difficulty", "")).lower() == "medium"),
        )
    )
    hard_count = int(
        stats.get(
            "hard_count",
            sum(1 for p in problems if str(p.get("difficulty", "")).lower() == "hard"),
        )
    )
    current_streak = int(stats.get("current_streak", 0))
    longest_streak = int(stats.get("longest_streak", 0))
    last_updated_display = str(
        stats.get("last_updated_display") or "No executions yet"
    )
    generated_display = datetime.now().astimezone().strftime("%b %d, %Y · %I:%M %p")

    pct_unlocked = int(round((topics_unlocked / total_topics) * 100)) if total_topics > 0 else 0

    # Build 16-chapter (or N-chapter) visual progress strip
    strip_cols = max(1, min(len(topics), 16))
    strip_cells: list[str] = []
    for t in topics:
        tid = str(t.get("id"))
        num = int(t.get("num", 0))
        unlocked = chapter_counts.get(tid, 0) > 0
        cell_cls = "progress-cell progress-cell--unlocked" if unlocked else "progress-cell"
        anchor = _slug_anchor("chapter", tid)
        strip_cells.append(f'<a href="#{anchor}" class="{cell_cls}">{num:02d}</a>')

    # Build 2-column Swiss Table of Contents (left column = first half, right column = second half)
    mid = (len(topics) + 1) // 2
    col_slices = [topics[:mid], topics[mid:]]
    toc_cols_html: list[str] = []
    for col_topics in col_slices:
        items_html: list[str] = []
        for t in col_topics:
            tid = str(t.get("id"))
            num = int(t.get("num", 0))
            name = html.escape(str(t.get("name") or ""))
            t_probs = problems_by_topic.get(tid, [])
            count = len(t_probs)
            active = count > 0
            anchor = _slug_anchor("chapter", tid)

            item_cls = "toc-chapter toc-chapter--active" if active else "toc-chapter"
            dot_cls = "toc-dot toc-dot--active" if active else "toc-dot"
            count_label = f"{count} logged" if active else "Open"

            nested_html = ""
            if active:
                sub_items: list[str] = []
                for idx, prob in enumerate(t_probs, start=1):
                    p_anchor = _slug_anchor("problem", str(prob.get("id", f"{num}-{idx}")))
                    p_title = html.escape(str(prob.get("title") or "Untitled"))
                    _, d_slug, d_init = _difficulty_meta(prob.get("difficulty"))
                    p_date = html.escape(_format_logged_display(prob))
                    sub_items.append(
                        '<li class="toc-problem-item">'
                        f'<a class="toc-problem-link" href="#{p_anchor}">'
                        '<span class="toc-problem-title">'
                        f'<span class="toc-problem-idx">{num:02d}.{idx}</span>'
                        f'<span class="toc-problem-diff toc-problem-diff--{d_slug}">[{d_init}]</span>'
                        f"{p_title}"
                        "</span>"
                        f'<span class="toc-problem-date">{p_date}</span>'
                        "</a>"
                        "</li>"
                    )
                nested_html = f'<ul class="toc-problems">{"".join(sub_items)}</ul>'

            items_html.append(
                f'<div class="{item_cls}">'
                f'<a class="toc-chapter-link" href="#{anchor}">'
                '<span class="toc-chapter-left">'
                f'<span class="toc-num">{num:02d}</span>'
                f'<span class="{dot_cls}"></span>'
                f'<span class="toc-name">{name}</span>'
                "</span>"
                f'<span class="toc-count">{count_label}</span>'
                "</a>"
                f"{nested_html}"
                "</div>"
            )
        toc_cols_html.append(f'<div class="toc-col">{"".join(items_html)}</div>')

    streak_unit = "day" if current_streak == 1 else "days"
    streak_sub = (
        f"Longest: {longest_streak}d" if longest_streak > 0 else "Awaiting next streak"
    )
    solved_sub = (
        f"Across {topics_unlocked} active chapters"
        if topics_unlocked > 0
        else "Clean monograph slate"
    )
    chapters_sub = f"{pct_unlocked}% curriculum unlocked"

    cover_html = (
        '<section class="cover-page">'
        '<div class="cover-top-rule">'
        '<span class="kicker kicker--vermilion">Personal Algorithmic Archive</span>'
        '<span class="kicker">Swiss Editorial Monograph</span>'
        "</div>"
        '<h1 class="cover-title">Data Structures &amp; Algorithms Monograph</h1>'
        '<div class="cover-accent-row">'
        '<div class="cover-vermilion-bar"></div>'
        '<div class="cover-meta">'
        f"<span>Last Executed: <strong>{html.escape(last_updated_display)}</strong></span>"
        '<span class="cover-meta-sep">&middot;</span>'
        f"<span>{total_topics} Canonical Chapters</span>"
        "</div>"
        "</div>"
        '<table class="telemetry-ledger"><tbody><tr>'
        "<td>"
        '<div class="ledger-label">Problems Solved</div>'
        f'<div class="ledger-value">{total_solved}</div>'
        f'<div class="ledger-sub">{html.escape(solved_sub)}</div>'
        "</td>"
        "<td>"
        '<div class="ledger-label">Chapters Unlocked</div>'
        f'<div class="ledger-value">{topics_unlocked}<span class="ledger-value--muted"> / {total_topics}</span></div>'
        f'<div class="ledger-sub">{html.escape(chapters_sub)}</div>'
        "</td>"
        "<td>"
        '<div class="ledger-label">Current Streak</div>'
        f'<div class="ledger-value">{current_streak} <span class="ledger-value--muted">{streak_unit}</span></div>'
        f'<div class="ledger-sub">{html.escape(streak_sub)}</div>'
        "</td>"
        "<td>"
        '<div class="ledger-label">Easy &middot; Med &middot; Hard</div>'
        '<div class="diff-mix">'
        f'<span class="diff-mix-e">{easy_count}E</span>'
        '<span class="diff-mix-dot">&middot;</span>'
        f'<span class="diff-mix-m">{medium_count}M</span>'
        '<span class="diff-mix-dot">&middot;</span>'
        f'<span class="diff-mix-h">{hard_count}H</span>'
        "</div>"
        '<div class="ledger-sub">Difficulty distribution</div>'
        "</td>"
        "</tr></tbody></table>"
        '<div class="progress-strip-block">'
        '<div class="progress-strip-header">'
        f'<span class="kicker">Curriculum Coverage &middot; Chapters 01&ndash;{total_topics:02d}</span>'
        f'<span class="progress-strip-stat">{topics_unlocked}/{total_topics} unlocked ({pct_unlocked}%)</span>'
        "</div>"
        f'<div class="progress-strip" style="grid-template-columns: repeat({strip_cols}, 1fr);">'
        f'{"".join(strip_cells)}'
        "</div>"
        "</div>"
        '<div class="toc-section">'
        '<div class="toc-header">'
        '<span class="kicker">Master Table of Contents</span>'
        '<span class="kicker">Click chapter or entry to navigate</span>'
        "</div>"
        f'<div class="toc-grid">{"".join(toc_cols_html)}</div>'
        "</div>"
        '<footer class="cover-colophon">'
        "<span>The Algorithmic Monograph &middot; Personal Study Edition</span>"
        f"<span>Compiled {html.escape(generated_display)}</span>"
        "</footer>"
        "</section>"
    )

    # Render Chapters 01..N
    chapters_html: list[str] = []
    for t in topics:
        tid = str(t.get("id"))
        num = int(t.get("num", 0))
        name = html.escape(str(t.get("name") or ""))
        anchor = _slug_anchor("chapter", tid)
        t_probs = problems_by_topic.get(tid, [])
        count = len(t_probs)

        if count == 0:
            # STATE A — UNSOLVED CHAPTER: EXACTLY ONE SINGLE BLANK PAGE
            chapters_html.append(
                f'<section id="{anchor}" class="chapter chapter--open">'
                '<header class="chapter-opener">'
                '<div class="chapter-opener-left">'
                f'<div class="chapter-numeral">{num:02d}</div>'
                '<div class="chapter-heading-group">'
                f'<div class="chapter-kicker">Chapter {num:02d}</div>'
                f'<h1 class="chapter-title">{name}</h1>'
                "</div>"
                "</div>"
                '<div class="chapter-opener-right">'
                '<span class="chapter-status-pill">0 Logged &middot; Open Chapter</span>'
                "</div>"
                "</header>"
                '<div class="open-canvas">'
                '<span class="reg-mark reg-mark--tl"></span>'
                '<span class="reg-mark reg-mark--tr"></span>'
                '<span class="reg-mark reg-mark--bl"></span>'
                '<span class="reg-mark reg-mark--br"></span>'
                '<p class="open-canvas-caption">Open chapter &middot; Ready for first execution from the Atelier Workbench</p>'
                "</div>"
                "</section>"
            )
        else:
            # STATE B — SOLVED CHAPTER: CHRONOLOGICAL STACKED ENTRIES
            ch_easy = sum(
                1 for p in t_probs if str(p.get("difficulty", "")).lower() == "easy"
            )
            ch_med = sum(
                1 for p in t_probs if str(p.get("difficulty", "")).lower() == "medium"
            )
            ch_hard = sum(
                1 for p in t_probs if str(p.get("difficulty", "")).lower() == "hard"
            )
            pill_label = f"{count} Logged"
            tally_html = (
                f'<span class="diff-mix-e">{ch_easy}E</span> &middot; '
                f'<span class="diff-mix-m">{ch_med}M</span> &middot; '
                f'<span class="diff-mix-h">{ch_hard}H</span>'
            )
            entries_html = "".join(
                _render_problem_entry(prob, t, idx)
                for idx, prob in enumerate(t_probs, start=1)
            )
            chapters_html.append(
                f'<section id="{anchor}" class="chapter chapter--active">'
                '<header class="chapter-opener">'
                '<div class="chapter-opener-left">'
                f'<div class="chapter-numeral">{num:02d}</div>'
                '<div class="chapter-heading-group">'
                f'<div class="chapter-kicker">Chapter {num:02d}</div>'
                f'<h1 class="chapter-title">{name}</h1>'
                "</div>"
                "</div>"
                '<div class="chapter-opener-right">'
                f'<span class="chapter-status-pill chapter-status-pill--active">{pill_label}</span>'
                f'<div class="chapter-tally">{tally_html}</div>'
                "</div>"
                "</header>"
                f"{entries_html}"
                "</section>"
            )

    css = _build_monograph_css()
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        "<title>Data Structures &amp; Algorithms Monograph</title>\n"
        f"<style>{css}</style>\n"
        "</head>\n"
        "<body>\n"
        f"{cover_html}\n"
        f'{"".join(chapters_html)}\n'
        "</body>\n"
        "</html>\n"
    )


def _strip_pdf_streams(raw: bytes) -> bytes:
    """Remove binary stream bodies from PDF bytes so regexes inspect only PDF structure."""
    return re.sub(rb"stream\r?\n.*?\r?\n?endstream", b"stream\nendstream", raw, flags=re.S)


def count_pdf_pages(pdf_path: str | Path) -> int:
    """Accurately count pages in a PDF using pure Python stdlib.

    Follows the PDF Catalog (/Type /Catalog -> /Pages N 0 R) to read the root
    /Pages dictionary's /Count value, falling back to the maximum /Count across
    /Type /Pages objects and finally counting individual /Type /Page objects
    outside stream payloads.
    """
    path = Path(pdf_path)
    if not path.is_file():
        return 0
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        return 0

    structural = _strip_pdf_streams(raw)

    # 1. Exact Catalog -> /Pages N 0 R -> /Count lookup
    obj_pattern = re.compile(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", re.S)
    objects: dict[int, bytes] = {}
    for match in obj_pattern.finditer(structural):
        obj_num = int(match.group(1))
        objects[obj_num] = match.group(2)

    for body in objects.values():
        if re.search(rb"/Type\s*/Catalog(?![A-Za-z0-9_])", body):
            pages_ref = re.search(rb"/Pages\s+(\d+)\s+\d+\s+R", body)
            if pages_ref:
                pages_obj = objects.get(int(pages_ref.group(1)))
                if pages_obj:
                    count_match = re.search(rb"/Count\s+(\d+)", pages_obj)
                    if count_match:
                        return int(count_match.group(1))

    # 2. Fallback: max /Count inside any /Type /Pages dictionary
    pages_counts: list[int] = []
    for body in objects.values():
        if re.search(rb"/Type\s*/Pages(?![A-Za-z0-9_])", body):
            count_match = re.search(rb"/Count\s+(\d+)", body)
            if count_match:
                pages_counts.append(int(count_match.group(1)))
    if pages_counts:
        return max(pages_counts)

    # 3. Final fallback: count /Type /Page dictionaries (strictly excluding /Pages)
    leaf_pages = re.findall(rb"/Type\s*/Page(?![A-Za-z0-9_])", structural)
    return len(leaf_pages)


def build_pdf(state: dict[str, Any], output_pdf_path: str | Path) -> dict[str, Any]:
    """Render state to Monograph HTML, print to PDF with Chrome headless, and atomically replace output."""
    start = time.monotonic()
    out_path = Path(output_pdf_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    html_doc = render_monograph_html(state)

    tmp_dir = Path(tempfile.mkdtemp(prefix="dsa_monograph_"))
    tmp_html = tmp_dir / "monograph.html"
    chrome_profile = tmp_dir / "chrome_profile"
    # Stage temp PDF inside output's directory so os.replace is strictly atomic
    fd, tmp_pdf_name = tempfile.mkstemp(
        prefix=f".{out_path.name}.", suffix=".tmp.pdf", dir=str(out_path.parent)
    )
    os.close(fd)
    tmp_pdf = Path(tmp_pdf_name)

    try:
        tmp_html.write_text(html_doc, encoding="utf-8")
        chrome_bin = find_chrome_binary()
        cmd = [
            chrome_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            "--disable-extensions",
            "--disable-background-networking",
            f"--user-data-dir={chrome_profile}",
            f"--print-to-pdf={tmp_pdf}",
            tmp_html.as_uri(),
        ]
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=90,
            check=False,
        )
        if proc.returncode != 0 or not tmp_pdf.is_file() or tmp_pdf.stat().st_size == 0:
            raise RuntimeError(
                f"Chrome headless PDF build failed (exit {proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()[:500]}"
            )

        page_count = count_pdf_pages(tmp_pdf)
        size_bytes = tmp_pdf.stat().st_size
        try:
            os.replace(tmp_pdf, out_path)
        except PermissionError as exc:
            raise RuntimeError(
                f"Could not overwrite {out_path.name} because it is locked by another program "
                "(e.g., a PDF viewer on Windows). Close the file and press EXECUTE again."
            ) from exc

        built_at = datetime.now().astimezone().isoformat(timespec="seconds")
        duration_ms = int(round((time.monotonic() - start) * 1000))
        return {
            "pdf_path": str(out_path),
            "size_bytes": size_bytes,
            "page_count": page_count,
            "built_at": built_at,
            "duration_ms": duration_ms,
        }
    finally:
        if tmp_pdf.exists():
            try:
                tmp_pdf.unlink()
            except OSError:
                pass
        shutil.rmtree(tmp_dir, ignore_errors=True)
