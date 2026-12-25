# -*- coding: utf-8 -*-
"""
math_pango.py
Rich-text splitting, LaTeX delimiter segmentation, and Pango Markup conversion
backed by the recursive-descent AST parser in math_ast.py.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import List, Union

from .math_ast import ast_to_pango, parse_latex

# ---------------------------------------------------------------------------
# Rich Text Line Splitting
# ---------------------------------------------------------------------------

_BR_RE = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_BLOCK_END_RE = re.compile(r"<\s*/\s*(?:div|p)\s*>", re.IGNORECASE)
_BLOCK_START_RE = re.compile(r"<\s*(?:div|p)(?:\s+[^>]*)?>", re.IGNORECASE)


def split_rich_lines(raw_value: str) -> List[str]:
    """
    Split Draw.io cell HTML text into logical lines.
    Handles <br>, <br/>, <br />, <div>...</div>, <p>...</p>, and raw newlines.
    """
    if not raw_value:
        return []
    text = raw_value.replace("\r\n", "\n").replace("\r", "\n")
    text = _BR_RE.sub("\n", text)
    text = _BLOCK_END_RE.sub("\n", text)
    text = _BLOCK_START_RE.sub("\n", text)
    return [line.strip() for line in text.split("\n") if line.strip()]


# ---------------------------------------------------------------------------
# Math Delimiter Segmentation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TextSegment:
    content: str


@dataclass(frozen=True)
class MathSegment:
    latex: str
    display: bool = False


RichSegment = Union[TextSegment, MathSegment]


def parse_rich_segments(line: str, inline_dollar: bool = False) -> List[RichSegment]:
    """
    Split a single line into ordered TextSegment and MathSegment items.

    Always recognizes:
    - Display math: $$ ... $$
    - Inline math:  \\( ... \\)

    When inline_dollar=True, also recognizes single $ ... $ following Pandoc/KaTeX
    guards (skips escaped \\$, space after opening $, space before closing $,
    and digits immediately after closing $, so '$TUNE / $SYSID' and '$5 and $6'
    are never misparsed as math).
    """
    if not line:
        return []

    segments: List[RichSegment] = []
    buf: List[str] = []
    i = 0
    n = len(line)

    def flush_text() -> None:
        if buf:
            segments.append(TextSegment("".join(buf)))
            buf.clear()

    while i < n:
        # Display math: $$ ... $$
        if line.startswith("$$", i) and (i == 0 or line[i - 1] != "\\"):
            end = line.find("$$", i + 2)
            while end != -1 and line[end - 1] == "\\":
                end = line.find("$$", end + 2)
            if end != -1:
                flush_text()
                segments.append(MathSegment(latex=line[i + 2 : end], display=True))
                i = end + 2
                continue

        # Inline math: \( ... \)
        if line.startswith(r"\(", i):
            end = line.find(r"\)", i + 2)
            if end != -1:
                flush_text()
                segments.append(MathSegment(latex=line[i + 2 : end], display=False))
                i = end + 2
                continue

        # Optional inline $ ... $
        if inline_dollar and line[i] == "$":
            prev_ch = line[i - 1] if i > 0 else ""
            next_ch = line[i + 1] if i + 1 < n else ""
            if prev_ch not in ("\\", "$") and next_ch and not next_ch.isspace() and next_ch != "$":
                j = i + 1
                found_end = -1
                while j < n:
                    if line[j] == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if line[j] == "$":
                        before_close = line[j - 1]
                        after_close = line[j + 1] if j + 1 < n else ""
                        if not before_close.isspace() and not after_close.isdigit():
                            found_end = j
                            break
                    j += 1
                if found_end != -1:
                    flush_text()
                    segments.append(MathSegment(latex=line[i + 1 : found_end], display=False))
                    i = found_end + 1
                    continue

        buf.append(line[i])
        i += 1

    flush_text()
    return segments


# ---------------------------------------------------------------------------
# HTML -> Pango Markup Sanitizer (tag-aware, preserves math '<' and '>')
# ---------------------------------------------------------------------------

_PANGO_TAG_MAP = {
    "strong": "b",
    "em": "i",
    "ins": "u",
    "del": "s",
    "strike": "s",
    "code": "tt",
}

_ATTR_RE = r'(?:\s+[A-Za-z_:][-A-Za-z0-9_:.]*(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s"\'=<>`]+)))*'

_KNOWN_TAG_RE = re.compile(
    r"<(/?)"
    r"(b|i|u|s|tt|sup|sub|span|strong|em|ins|del|strike|code|"
    r"font|div|p|center|small|big|a|h[1-6]|ul|ol|li|table|tr|td|th)"
    r"(" + _ATTR_RE + r")\s*/?>",
    re.IGNORECASE,
)

_KEEP_TAGS = frozenset({"b", "i", "u", "s", "tt", "sup", "sub", "span"})


def sanitize_html_text(text: str) -> str:
    """
    Convert simple HTML text into valid Pango Markup.
    Unlike naive `<[^>]*>` stripping, only recognized HTML tag names are matched,
    so literal comparisons like `a < b > c` are safely escaped instead of deleted.
    """
    if not text:
        return ""

    # Unescape HTML entities first so we can re-escape uniformly for Pango
    decoded = html.unescape(text)
    out: List[str] = []
    last = 0
    for m in _KNOWN_TAG_RE.finditer(decoded):
        if m.start() > last:
            out.append(html.escape(decoded[last : m.start()], quote=False))
        closing = m.group(1)
        name = m.group(2).lower()
        attrs = m.group(3) or ""
        mapped = _PANGO_TAG_MAP.get(name, name)
        if mapped in _KEEP_TAGS:
            if closing:
                out.append(f"</{mapped}>")
            elif mapped == "span" and attrs:
                out.append(f"<{mapped}{attrs}>")
            else:
                out.append(f"<{mapped}>")
        # Other recognized HTML tags (font, div, p, etc.) are dropped cleanly
        last = m.end()

    if last < len(decoded):
        out.append(html.escape(decoded[last:], quote=False))

    return "".join(out)


def latex_to_pango_markup(
    text: str,
    math_font: str = "DejaVu Serif",
    inline_dollar: bool = False,
) -> str:
    """Convert a line of label text (simple HTML + LaTeX math) into valid Pango Markup."""
    if not text:
        return ""
    segments = parse_rich_segments(text, inline_dollar=inline_dollar)
    parts: List[str] = []
    for seg in segments:
        if isinstance(seg, MathSegment):
            ast = parse_latex(seg.latex)
            parts.append(ast_to_pango(ast, math_font=math_font))
        else:
            parts.append(sanitize_html_text(seg.content))
    return "".join(parts)
