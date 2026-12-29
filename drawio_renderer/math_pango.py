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
from typing import Dict, List, Optional, Tuple, Union

from .core import parse_color_rgba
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
    r"(b|i|u|s|tt|sup|sub|span|strong|em|ins|del|strike|code|mark|"
    r"font|div|p|center|small|big|a|h[1-6]|ul|ol|li|table|tr|td|th)"
    r"(" + _ATTR_RE + r")\s*/?>",
    re.IGNORECASE,
)

_KEEP_TAGS = frozenset({"b", "i", "u", "s", "tt", "sup", "sub", "span"})
_SAFE_SPAN_ATTRS = frozenset(
    {
        "foreground",
        "fgcolor",
        "background",
        "bgcolor",
        "weight",
        "style",
        "underline",
        "strikethrough",
        "font_family",
        "size",
        "letter_spacing",
    }
)
_HTML_FONT_SIZE_MAP = {
    "1": "xx-small",
    "2": "x-small",
    "3": "small",
    "4": "medium",
    "5": "large",
    "6": "x-large",
    "7": "xx-large",
}
_ATTR_KV_RE = re.compile(
    r'([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+))'
)


def _color_to_hex(raw: str) -> Optional[str]:
    rgba = parse_color_rgba(raw, default=None)
    if rgba is None:
        return None
    r = max(0, min(255, int(round(rgba[0] * 255))))
    g = max(0, min(255, int(round(rgba[1] * 255))))
    b = max(0, min(255, int(round(rgba[2] * 255))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _parse_attr_dict(attrs_raw: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for m in _ATTR_KV_RE.finditer(attrs_raw):
        val = m.group(2) if m.group(2) is not None else (
            m.group(3) if m.group(3) is not None else (m.group(4) or "")
        )
        out[m.group(1).lower()] = val.strip()
    return out


def _parse_pango_font_size(raw: str) -> Optional[str]:
    s = raw.strip().lower()
    if not s:
        return None
    if s in _HTML_FONT_SIZE_MAP:
        return _HTML_FONT_SIZE_MAP[s]
    if s in ("xx-small", "x-small", "small", "medium", "large", "x-large", "xx-large"):
        return s
    if re.fullmatch(r"\d+(?:\.\d+)?%", s):
        return s
    # In Draw.io canvas coordinates 1 px maps 1:1 to 1 PDF pt.
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(px|pt)", s)
    if m:
        val = float(m.group(1))
        if val > 0:
            return str(int(round(val * 1024.0)))
    return None


def _parse_pango_letter_spacing(raw: str) -> Optional[str]:
    s = raw.strip().lower()
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(px|pt)", s)
    if m:
        return str(int(round(float(m.group(1)) * 1024.0)))
    return None


def _span_attrs_from_style(css: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for decl in css.split(";"):
        if ":" not in decl:
            continue
        k, v = decl.split(":", 1)
        k = k.strip().lower()
        v = v.strip()
        if k == "color":
            hx = _color_to_hex(v)
            if hx:
                out["foreground"] = hx
        elif k == "background-color":
            hx = _color_to_hex(v)
            if hx:
                out["background"] = hx
        elif k == "font-family":
            cleaned = ", ".join(
                part.strip().strip("'\"") for part in v.split(",") if part.strip().strip("'\"")
            )
            if cleaned:
                out["font_family"] = cleaned
        elif k == "font-size":
            sz = _parse_pango_font_size(v)
            if sz:
                out["size"] = sz
        elif k == "letter-spacing":
            ls = _parse_pango_letter_spacing(v)
            if ls:
                out["letter_spacing"] = ls
        elif k == "font-weight":
            low = v.lower()
            if low in ("bold", "bolder", "600", "700", "800", "900"):
                out["weight"] = "bold"
            elif low in ("normal", "400", "500"):
                out["weight"] = "normal"
        elif k == "font-style":
            low = v.lower()
            if low in ("italic", "oblique"):
                out["style"] = "italic"
            elif low == "normal":
                out["style"] = "normal"
        elif k == "text-decoration":
            low = v.lower()
            if "underline" in low:
                out["underline"] = "single"
            if "line-through" in low:
                out["strikethrough"] = "true"
            if low == "none":
                out["underline"] = "none"
                out["strikethrough"] = "false"
    return out


def _format_span_open(attrs: Dict[str, str]) -> str:
    if not attrs:
        return "<span>"
    parts = [f"{k}='{html.escape(v, quote=True)}'" for k, v in attrs.items()]
    return f"<span {' '.join(parts)}>"


def _pop_tag_stack(
    stack: List[Tuple[str, str]], target_name: str, out: List[str]
) -> None:
    for idx in range(len(stack) - 1, -1, -1):
        if stack[idx][0] == target_name:
            while len(stack) > idx:
                _, emit_t = stack.pop()
                out.append(f"</{emit_t}>")
            break


def sanitize_html_text(text: str, code_font: Optional[str] = None) -> str:
    """
    Convert simple HTML text into valid, balanced Pango Markup.
    - Preserves <font face/size/color>, <mark>, <code>/<tt>, <s>/<del>/<strike>,
      and CSS <span style="font-family:...;font-size:...;color:...;background-color:...;
      font-weight:...;font-style:...;text-decoration:...;letter-spacing:...">.
    - Uses a tag stack so unbalanced closing tags never break Pango.parse_markup.
    - Matches only recognized HTML tags with strict attribute syntax so literal
      comparisons like `a < b > c` are safely escaped instead of deleted.
    """
    if not text:
        return ""

    # Match HTML tags on raw text first so entity-escaped literal tags like
    # `&lt;code&gt;` stay visible text instead of being interpreted as markup.
    out: List[str] = []
    stack: List[Tuple[str, str]] = []  # (orig_tag_name, emitted_pango_tag)
    last = 0
    for m in _KNOWN_TAG_RE.finditer(text):
        if m.start() > last:
            out.append(html.escape(html.unescape(text[last : m.start()]), quote=False))
        closing = bool(m.group(1))
        name = m.group(2).lower()
        attrs_raw = html.unescape(m.group(3) or "")

        if name == "font":
            if closing:
                _pop_tag_stack(stack, "font", out)
            else:
                ad = _parse_attr_dict(attrs_raw)
                span_attrs: Dict[str, str] = {}
                if "color" in ad:
                    hx = _color_to_hex(ad["color"])
                    if hx:
                        span_attrs["foreground"] = hx
                if "face" in ad:
                    face = ", ".join(
                        p.strip().strip("'\"") for p in ad["face"].split(",") if p.strip().strip("'\"")
                    )
                    if face:
                        span_attrs["font_family"] = face
                if "size" in ad:
                    sz = _parse_pango_font_size(ad["size"])
                    if sz:
                        span_attrs["size"] = sz
                if span_attrs:
                    out.append(_format_span_open(span_attrs))
                    stack.append(("font", "span"))
        elif name == "mark":
            if closing:
                _pop_tag_stack(stack, "mark", out)
            else:
                out.append(_format_span_open({"background": "#FEF08A", "foreground": "#0F172A"}))
                stack.append(("mark", "span"))
        elif name in ("code", "tt") and code_font:
            if closing:
                _pop_tag_stack(stack, name, out)
            else:
                out.append(
                    _format_span_open(
                        {
                            "font_family": code_font,
                            "background": "#F1F5F9",
                            "foreground": "#0F172A",
                            "size": "92%",
                        }
                    )
                )
                stack.append((name, "span"))
        else:
            mapped = _PANGO_TAG_MAP.get(name, name)
            if mapped in _KEEP_TAGS:
                if closing:
                    _pop_tag_stack(stack, name, out)
                elif mapped == "span":
                    ad = _parse_attr_dict(attrs_raw)
                    pango_attrs: Dict[str, str] = {}
                    if "style" in ad:
                        pango_attrs.update(_span_attrs_from_style(ad["style"]))
                    for k, v in ad.items():
                        if k in _SAFE_SPAN_ATTRS:
                            if k == "style" and v.lower() not in ("normal", "oblique", "italic"):
                                continue
                            if k in ("foreground", "fgcolor", "background", "bgcolor"):
                                hx = _color_to_hex(v)
                                if hx:
                                    pango_attrs[k] = hx
                            else:
                                pango_attrs[k] = v
                    if pango_attrs:
                        out.append(_format_span_open(pango_attrs))
                        stack.append((name, "span"))
                else:
                    out.append(f"<{mapped}>")
                    stack.append((name, mapped))
        last = m.end()

    if last < len(text):
        out.append(html.escape(html.unescape(text[last:]), quote=False))

    while stack:
        _, emit_t = stack.pop()
        out.append(f"</{emit_t}>")

    return "".join(out)


def is_whole_line_bold(line: str) -> bool:
    """
    Return True only if the entire stripped line is enclosed by a single balanced
    <b>...</b> or <strong>...</strong> pair (so inline bold terms stay regular body text).
    """
    s = line.strip()
    m_open = re.match(r"^<(b|strong)(?:\s[^>]*)?>", s, re.IGNORECASE)
    if not m_open:
        return False
    tag = m_open.group(1).lower()
    depth = 0
    tag_re = re.compile(r"<(/?)(b|strong)(?:\s[^>]*)?>", re.IGNORECASE)
    for m in tag_re.finditer(s):
        if m.group(2).lower() != tag:
            continue
        if m.group(1):
            depth -= 1
            if depth == 0:
                return m.end() == len(s)
        else:
            depth += 1
    return False


def is_pure_display_math(line: str, inline_dollar: bool = False) -> bool:
    """Return True if a line contains only a single display $$...$$ math segment."""
    segs = parse_rich_segments(line, inline_dollar=inline_dollar)
    math_segs = [s for s in segs if isinstance(s, MathSegment)]
    if len(math_segs) != 1 or not math_segs[0].display:
        return False
    return all(
        (isinstance(s, MathSegment) or not s.content.strip())
        for s in segs
    )


def latex_to_pango_markup(
    text: str,
    math_font: str = "DejaVu Serif",
    inline_dollar: bool = False,
    code_font: Optional[str] = None,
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
            parts.append(sanitize_html_text(seg.content, code_font=code_font))
    return "".join(parts)
