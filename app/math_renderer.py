"""Markdown + LaTeX math renderer for DSA question notes and preview.

Exports:
    render_markdown_with_math(md_text: str) -> str
"""

from __future__ import annotations

import html
import re
from typing import Dict, List, Tuple

import markdown


_FENCE_OPEN_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
_HEADING_BREAK_RE = re.compile(r"^#{2,6}\s+\S")

# LaTeX symbol replacements (longest keys matched first)
_LATEX_SYMBOLS: Dict[str, str] = {
    r"\Leftrightarrow": "⇔",
    r"\leftrightarrow": "↔",
    r"\Rightarrow": "⇒",
    r"\rightarrow": "→",
    r"\Leftarrow": "⇐",
    r"\leftarrow": "←",
    r"\implies": "⇒",
    r"\iff": "⇔",
    r"\to": "→",
    r"\subseteq": "⊆",
    r"\supseteq": "⊇",
    r"\subset": "⊂",
    r"\supset": "⊃",
    r"\varnothing": "∅",
    r"\emptyset": "∅",
    r"\varepsilon": "ε",
    r"\epsilon": "ε",
    r"\varphi": "φ",
    r"\phi": "φ",
    r"\approx": "≈",
    r"\equiv": "≡",
    r"\infty": "∞",
    r"\notin": "∉",
    r"\times": "×",
    r"\cdot": "·",
    r"\cdots": "⋯",
    r"\ldots": "…",
    r"\dots": "…",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\oplus": "⊕",
    r"\wedge": "∧",
    r"\land": "∧",
    r"\vee": "∨",
    r"\lor": "∨",
    r"\lnot": "¬",
    r"\neg": "¬",
    r"\lfloor": "⌊",
    r"\rfloor": "⌋",
    r"\lceil": "⌈",
    r"\rceil": "⌉",
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\theta": "θ",
    r"\lambda": "λ",
    r"\sigma": "σ",
    r"\omega": "ω",
    r"\Omega": "Ω",
    r"\Theta": "Θ",
    r"\Delta": "Δ",
    r"\Sigma": "Σ",
    r"\Pi": "Π",
    r"\mu": "μ",
    r"\pi": "π",
    r"\tau": "τ",
    r"\sum": "∑",
    r"\prod": "∏",
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\sim": "∼",
    r"\div": "÷",
    r"\pm": "±",
    r"\mp": "∓",
    r"\in": "∈",
    r"\cup": "∪",
    r"\cap": "∩",
}

_LATEX_OPERATORS = {
    "log",
    "ln",
    "lg",
    "min",
    "max",
    "gcd",
    "lcm",
    "mod",
    "bmod",
    "sin",
    "cos",
    "tan",
    "lim",
    "arg",
    "det",
    "exp",
    "sup",
    "inf",
}

_TEXT_COMMANDS = {
    "text": ("<span class=\"math-text\">", "</span>"),
    "mathrm": ("<span class=\"math-text\">", "</span>"),
    "operatorname": ("<span class=\"math-op\">", "</span>"),
    "textbf": ("<strong>", "</strong>"),
    "mathbf": ("<strong>", "</strong>"),
    "texttt": ("<code>", "</code>"),
    "mathit": ("<em>", "</em>"),
    "textit": ("<em>", "</em>"),
}


def repair_unclosed_code_fences(md_text: str) -> str:
    """Safely close unclosed triple-backtick/tilde code fences.

    Handles pasted LeetCode starter code blocks that omit a closing fence
    before a subsequent Markdown heading (e.g., ``### Example 1``), before
    another opening fence with a language specifier, or at EOF.
    """
    if not md_text:
        return ""

    lines = md_text.splitlines()
    out: List[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    fence_marker = "```"

    for line in lines:
        m = _FENCE_OPEN_RE.match(line)
        if not in_fence:
            if m:
                ticks = m.group(2)
                info = m.group(3)
                # Backtick info strings cannot contain backticks per CommonMark
                if ticks[0] == "`" and "`" in info:
                    out.append(line)
                    continue
                in_fence = True
                fence_char = ticks[0]
                fence_len = len(ticks)
                fence_marker = fence_char * fence_len
            out.append(line)
        else:
            # Check for a valid closing fence: same char, >= fence_len, only whitespace after
            if (
                m
                and m.group(2)[0] == fence_char
                and len(m.group(2)) >= fence_len
                and m.group(3).strip() == ""
            ):
                in_fence = False
                out.append(line)
                continue

            # Another opening fence with an explicit info string (e.g. ```python)
            # while already inside a fence means the previous fence was unclosed.
            if m and m.group(3).strip() != "":
                ticks = m.group(2)
                if not (ticks[0] == "`" and "`" in m.group(3)):
                    out.append(fence_marker)
                    out.append("")
                    fence_char = ticks[0]
                    fence_len = len(ticks)
                    fence_marker = fence_char * fence_len
                    out.append(line)
                    continue

            # Column-0 Markdown subheading (##..######) inside an open code fence
            # indicates an unclosed pasted starter-code block.
            if _HEADING_BREAK_RE.match(line):
                # Trim trailing blank lines inside the code block before closing
                trailing_blanks: List[str] = []
                while out and out[-1].strip() == "":
                    trailing_blanks.append(out.pop())
                out.append(fence_marker)
                if trailing_blanks:
                    out.extend(reversed(trailing_blanks))
                else:
                    out.append("")
                in_fence = False
                out.append(line)
                continue

            out.append(line)

    if in_fence:
        out.append(fence_marker)

    result = "\n".join(out)
    if md_text.endswith("\n"):
        result += "\n"
    return result


def _read_braced_group(s: str, pos: int) -> Tuple[str, int]:
    """Read a balanced ``{...}`` group starting at ``pos`` (where ``s[pos] == '{'``)."""
    depth = 0
    start = pos + 1
    i = pos
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
        i += 1
    # Unclosed brace: consume rest gracefully
    return s[start:], n


def _read_script_arg(s: str, pos: int) -> Tuple[str, int]:
    """Read a superscript/subscript argument starting at ``pos``."""
    n = len(s)
    while pos < n and s[pos] == " ":
        pos += 1
    if pos >= n:
        return "", pos
    if s[pos] == "{":
        content, next_pos = _read_braced_group(s, pos)
        return _convert_latex_expr(content), next_pos
    if s[pos] == "\\":
        # Command token like \infty, \alpha, \text{...}
        j = pos + 1
        while j < n and s[j].isalpha():
            j += 1
        if j == pos + 1 and j < n:
            j += 1
        cmd = s[pos:j]
        if cmd[1:] in _TEXT_COMMANDS and j < n and s[j] == "{":
            content, next_pos = _read_braced_group(s, j)
            open_tag, close_tag = _TEXT_COMMANDS[cmd[1:]]
            return f"{open_tag}{_format_plain_math_text(content)}{close_tag}", next_pos
        return _convert_latex_expr(cmd), j
    return html.escape(s[pos], quote=False), pos + 1


def _format_plain_math_text(text: str) -> str:
    """Format literal text inside ``\\text{...}`` without parsing math operators."""
    # Unescape common LaTeX text escapes
    cleaned = re.sub(r"\\([_{}%#&$])", r"\1", text)
    return html.escape(cleaned, quote=False)


def _convert_latex_expr(expr: str) -> str:
    """Convert a LaTeX math expression into clean semantic HTML."""
    out: List[str] = []
    i = 0
    n = len(expr)

    while i < n:
        ch = expr[i]

        # Backslash commands and escapes
        if ch == "\\":
            if i + 1 >= n:
                out.append("\\")
                i += 1
                continue

            nxt = expr[i + 1]
            # Spacing & single-char escapes
            if nxt in (",", ";", ":", " "):
                out.append(" ")
                i += 2
                continue
            if nxt == "!":
                i += 2
                continue
            if nxt in ("{", "}", "_", "%", "#", "$", "&", "|"):
                out.append(html.escape(nxt, quote=False))
                i += 2
                continue
            if nxt == "\\":
                out.append("<br>")
                i += 2
                continue

            # Alphabetic command name
            j = i + 1
            while j < n and expr[j].isalpha():
                j += 1
            cmd_name = expr[i + 1 : j]
            cmd_full = expr[i:j]

            # \left / \right delimiter modifiers
            if cmd_name in ("left", "right"):
                k = j
                while k < n and expr[k] == " ":
                    k += 1
                if k < n:
                    if expr[k] == ".":
                        i = k + 1
                        continue
                    if expr[k] == "\\" and k + 1 < n and expr[k + 1] in ("{", "}", "|"):
                        out.append(html.escape(expr[k + 1], quote=False))
                        i = k + 2
                        continue
                    out.append(html.escape(expr[k], quote=False))
                    i = k + 1
                    continue
                i = j
                continue

            # \frac{a}{b}
            if cmd_name in ("frac", "dfrac", "tfrac"):
                k = j
                while k < n and expr[k] == " ":
                    k += 1
                if k < n and expr[k] == "{":
                    num_raw, k = _read_braced_group(expr, k)
                elif k < n:
                    num_raw, k = expr[k], k + 1
                else:
                    num_raw = ""
                while k < n and expr[k] == " ":
                    k += 1
                if k < n and expr[k] == "{":
                    den_raw, k = _read_braced_group(expr, k)
                elif k < n:
                    den_raw, k = expr[k], k + 1
                else:
                    den_raw = ""
                num_html = _convert_latex_expr(num_raw)
                den_html = _convert_latex_expr(den_raw)
                out.append(
                    f'<span class="math-frac">'
                    f"<sup>{num_html}</sup>&frasl;<sub>{den_html}</sub>"
                    f"</span>"
                )
                i = k
                continue

            # \sqrt[k]{x} or \sqrt{x}
            if cmd_name == "sqrt":
                k = j
                root_index = ""
                while k < n and expr[k] == " ":
                    k += 1
                if k < n and expr[k] == "[":
                    end_bracket = expr.find("]", k + 1)
                    if end_bracket != -1:
                        root_index = _convert_latex_expr(expr[k + 1 : end_bracket])
                        k = end_bracket + 1
                while k < n and expr[k] == " ":
                    k += 1
                if k < n and expr[k] == "{":
                    rad_raw, k = _read_braced_group(expr, k)
                    rad_html = _convert_latex_expr(rad_raw)
                elif k < n:
                    rad_html, k = html.escape(expr[k], quote=False), k + 1
                else:
                    rad_html = ""
                prefix = f"<sup>{root_index}</sup>" if root_index else ""
                if len(rad_html) == 1:
                    out.append(f"{prefix}√{rad_html}")
                else:
                    out.append(f'{prefix}√(<span class="math-radicand">{rad_html}</span>)')
                i = k
                continue

            # \text{...}, \mathrm{...}, \mathbf{...}, etc.
            if cmd_name in _TEXT_COMMANDS:
                open_tag, close_tag = _TEXT_COMMANDS[cmd_name]
                k = j
                while k < n and expr[k] == " ":
                    k += 1
                if k < n and expr[k] == "{":
                    content, k = _read_braced_group(expr, k)
                    out.append(f"{open_tag}{_format_plain_math_text(content)}{close_tag}")
                    i = k
                    continue
                i = j
                continue

            # \pmod{m}
            if cmd_name == "pmod":
                k = j
                while k < n and expr[k] == " ":
                    k += 1
                if k < n and expr[k] == "{":
                    content, k = _read_braced_group(expr, k)
                    out.append(f' (<span class="math-op">mod</span> {_convert_latex_expr(content)})')
                    i = k
                    continue
                out.append(' <span class="math-op">mod</span>')
                i = j
                continue

            # \quad / \qquad
            if cmd_name == "quad":
                out.append("&ensp;")
                i = j
                continue
            if cmd_name == "qquad":
                out.append("&emsp;")
                i = j
                continue

            # Known symbols
            if cmd_full in _LATEX_SYMBOLS:
                out.append(_LATEX_SYMBOLS[cmd_full])
                i = j
                continue

            # Known math operators (\log, \min, \max, ...)
            if cmd_name in _LATEX_OPERATORS:
                out.append(f'<span class="math-op">{cmd_name}</span>')
                i = j
                continue

            # Unknown command: strip leading backslash if alphabetic so output stays readable
            out.append(html.escape(cmd_name or nxt, quote=False))
            i = j if cmd_name else i + 2
            continue

        # Superscript
        if ch == "^":
            arg_html, next_pos = _read_script_arg(expr, i + 1)
            out.append(f"<sup>{arg_html}</sup>")
            i = next_pos
            continue

        # Subscript
        if ch == "_":
            arg_html, next_pos = _read_script_arg(expr, i + 1)
            out.append(f"<sub>{arg_html}</sub>")
            i = next_pos
            continue

        # Grouping braces {...}
        if ch == "{":
            content, next_pos = _read_braced_group(expr, i)
            out.append(_convert_latex_expr(content))
            i = next_pos
            continue

        # Whitespace normalization
        if ch == "~":
            out.append("&nbsp;")
            i += 1
            continue

        # Regular character (HTML-escaped)
        out.append(html.escape(ch, quote=False))
        i += 1

    return "".join(out)


def _extract_fenced_code_blocks(text: str) -> Tuple[str, Dict[str, str]]:
    """Temporarily replace fenced code blocks with safe tokens."""
    tokens: Dict[str, str] = {}
    lines = text.splitlines(keepends=True)
    out: List[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    buf: List[str] = []

    for line in lines:
        stripped = line.rstrip("\r\n")
        m = _FENCE_OPEN_RE.match(stripped)
        if not in_fence:
            if m:
                ticks = m.group(2)
                if not (ticks[0] == "`" and "`" in m.group(3)):
                    in_fence = True
                    fence_char = ticks[0]
                    fence_len = len(ticks)
                    buf = [line]
                    continue
            out.append(line)
        else:
            buf.append(line)
            if (
                m
                and m.group(2)[0] == fence_char
                and len(m.group(2)) >= fence_len
                and m.group(3).strip() == ""
            ):
                token = f"ZXQCODEBLOCK{len(tokens)}ZXQ"
                tokens[token] = "".join(buf)
                out.append(token + ("\n" if line.endswith("\n") else ""))
                in_fence = False
                buf = []

    if in_fence and buf:
        token = f"ZXQCODEBLOCK{len(tokens)}ZXQ"
        tokens[token] = "".join(buf)
        out.append(token)

    return "".join(out), tokens


def _extract_inline_code_spans(text: str) -> Tuple[str, Dict[str, str]]:
    """Temporarily replace inline backtick code spans with safe tokens."""
    tokens: Dict[str, str] = {}
    out: List[str] = []
    i = 0
    n = len(text)

    while i < n:
        if text[i] == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            tick_len = j - i
            delimiter = "`" * tick_len
            close_idx = text.find(delimiter, j)
            # Ensure closing delimiter has exact tick_len
            while close_idx != -1:
                after = close_idx + tick_len
                before_ok = close_idx == j or text[close_idx - 1] != "`"
                after_ok = after == n or text[after] != "`"
                if before_ok and after_ok:
                    break
                close_idx = text.find(delimiter, close_idx + 1)

            if close_idx != -1:
                span = text[i : close_idx + tick_len]
                token = f"ZXQINLINECODE{len(tokens)}ZXQ"
                tokens[token] = span
                out.append(token)
                i = close_idx + tick_len
                continue

        out.append(text[i])
        i += 1

    return "".join(out), tokens


_DISPLAY_MATH_RE = re.compile(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$", re.DOTALL)
_INLINE_MATH_RE = re.compile(
    r"(?<!\\)\$(?!\s)((?:[^$\n\\]|\\.)+?)(?<!\s)(?<!\\)\$(?![0-9])"
)
_ESCAPED_DOLLAR_RE = re.compile(r"\\\$")


def render_markdown_with_math(md_text: str) -> str:
    """Render Markdown with inline ``$...$`` and display ``$$...$$`` LaTeX math.

    - Repairs unclosed triple-backtick code fences before rendering.
    - Protects fenced code blocks and inline code spans from math substitution.
    - Renders math to semantic HTML wrapped in ``<span class="math-inline">``
      and ``<div class="math-display">``.
    """
    if not md_text:
        return ""

    normalized = md_text.replace("\r\n", "\n").replace("\r", "\n")
    repaired = repair_unclosed_code_fences(normalized)

    # 1. Protect fenced code blocks and inline code spans before math parsing
    text, fenced_tokens = _extract_fenced_code_blocks(repaired)
    text, inline_code_tokens = _extract_inline_code_spans(text)

    # 2. Protect escaped literal dollars (\$)
    escaped_dollar_token = "ZXQESCDOLLARZXQ"
    text = _ESCAPED_DOLLAR_RE.sub(escaped_dollar_token, text)

    # 3. Extract & convert display math ($$...$$) and inline math ($...$)
    display_math_tokens: Dict[str, str] = {}
    inline_math_tokens: Dict[str, str] = {}

    def _replace_display(match: re.Match[str]) -> str:
        raw_expr = match.group(1).strip()
        rendered = _convert_latex_expr(raw_expr)
        token = f"ZXQDISPLAYMATH{len(display_math_tokens)}ZXQ"
        display_math_tokens[token] = f'<div class="math-display">{rendered}</div>'
        return f"\n\n{token}\n\n"

    def _replace_inline(match: re.Match[str]) -> str:
        raw_expr = match.group(1)
        rendered = _convert_latex_expr(raw_expr)
        token = f"ZXQINLINEMATH{len(inline_math_tokens)}ZXQ"
        inline_math_tokens[token] = f'<span class="math-inline">{rendered}</span>'
        return token

    text = _DISPLAY_MATH_RE.sub(_replace_display, text)
    text = _INLINE_MATH_RE.sub(_replace_inline, text)

    # 4. Restore escaped dollars, inline code spans, and fenced code blocks
    text = text.replace(escaped_dollar_token, "$")
    for token, span in inline_code_tokens.items():
        text = text.replace(token, span)
    for token, block in fenced_tokens.items():
        text = text.replace(token, block)

    # 5. Render Markdown to HTML
    rendered_html = markdown.markdown(
        text,
        extensions=["fenced_code", "tables", "sane_lists", "nl2br"],
    )

    # 6. Restore rendered math HTML (unwrapping <p> around block display math)
    for token, math_html in display_math_tokens.items():
        rendered_html = rendered_html.replace(f"<p>{token}</p>", math_html)
        rendered_html = rendered_html.replace(token, math_html)

    for token, math_html in inline_math_tokens.items():
        rendered_html = rendered_html.replace(token, math_html)

    return rendered_html
