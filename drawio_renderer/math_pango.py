# -*- coding: utf-8 -*-
"""
math_pango.py
将标签中的 LaTeX 片段 \\( ... \\) 与 $$ ... $$ 转换为 Pango Markup。

采用 DejaVu Serif 数学衬线字体渲染公式内部字符，保证：
- 希腊字母（θ, ω, ζ, λ, τ）拥有真正的斜体字形与紧凑数学字距（避免 CJK 全角希腊字母）
- 组合重音符号（\\hat{\\theta}, \\hat{\\omega}, \\bar{\\omega}, \\dot{x}）通过 OpenType GPOS 精确居中于字母正上方
- 上下标 ^{..} / _{..}、分式 \\frac{..}{..}、范数 \\|..|、算子 \\int / \\sum / \\mathcal{L} 排版清晰
"""

import re

_GREEK = [
    (r"\\alpha", "<i>α</i>"), (r"\\beta", "<i>β</i>"), (r"\\gamma", "<i>γ</i>"),
    (r"\\delta", "<i>δ</i>"), (r"\\Delta", "Δ"), (r"\\epsilon", "<i>ε</i>"),
    (r"\\varepsilon", "<i>ε</i>"), (r"\\zeta", "<i>ζ</i>"), (r"\\eta", "<i>η</i>"),
    (r"\\theta", "<i>θ</i>"), (r"\\Theta", "Θ"), (r"\\lambda", "<i>λ</i>"),
    (r"\\Lambda", "Λ"), (r"\\mu", "<i>μ</i>"), (r"\\pi", "<i>π</i>"),
    (r"\\rho", "<i>ρ</i>"), (r"\\sigma", "<i>σ</i>"), (r"\\tau", "<i>τ</i>"),
    (r"\\phi", "<i>φ</i>"), (r"\\varphi", "<i>φ</i>"), (r"\\omega", "<i>ω</i>"),
    (r"\\Omega", "Ω"),
]

_OPERATORS = [
    (r"\^\s*\\circ", "°"), (r"\^\{\\circ\}", "°"), (r"\\circ", "°"),
    (r"\\qquad", "\u2003\u2003"), (r"\\quad", "\u2003"),
    (r"\\sum", "∑"),
    (r"\\int", "∫\u2009"),
    (r"\\cdot", "·"), (r"\\times", "×"),
    (r"\\pm", "±"), (r"\\mp", "∓"), (r"\\neq", "≠"), (r"\\ne(?![a-z])", "≠"),
    (r"\\leq", "≤"), (r"\\geq", "≥"),
    (r"\\le(?![a-z])", "≤"), (r"\\ge(?![a-z])", "≥"),
    (r"\\approx", "≈"), (r"\\sim(?![a-z])", "∼"),
    (r"\\leftrightarrow", "↔"), (r"\\leftarrow", "←"),
    (r"\\to(?![a-z])", "→"), (r"\\rightarrow", "→"),
    (r"\\Rightarrow", "⇒"), (r"\\mapsto", "↦"),
    (r"\\in(?![a-z])", "∈"), (r"\\notin", "∉"), (r"\\forall", "∀"),
    (r"\\infty", "∞"), (r"\\partial", "∂"),
    (r"\\\|", "‖"),
    (r"\\left", ""), (r"\\right", ""), (r"\\!", ""),
    (r"\\,", "\u2009"), (r"\\;", "\u2005"), (r"\\:", "\u2005"), (r"\\ ", " "),
]

_FUNCTIONS = ["cos", "sin", "tan", "log", "ln", "exp", "min", "max", "det", "sign", "mean", "diag", "rank", "round", "sat"]

# 单个上下标原子：已斜体的单字母（含组合音标）、或连续字母数字及正负号
_SCRIPT_ATOM = r"(<i>[^<]*</i>|[A-Za-z0-9.+\-−±]+)"


def _needs_parens_num(s: str) -> bool:
    plain = re.sub(r"<[^>]+>", "", s).strip()
    if plain.startswith("(") and plain.endswith(")"):
        return False
    return any(ch in plain for ch in ("+", "−", "-"))


def _needs_parens_den(s: str) -> bool:
    plain = re.sub(r"<[^>]+>", "", s).strip()
    if plain.startswith("(") and plain.endswith(")"):
        return False
    return any(ch in plain for ch in ("+", "−", "-", " ", "\u2009", "\u2005"))


def _format_frac(m: re.Match) -> str:
    num = m.group(1).strip()
    den = m.group(2).strip()
    num_s = f"({num})" if _needs_parens_num(num) else num
    den_s = f"({den})" if _needs_parens_den(den) else den
    if _needs_parens_num(num) or _needs_parens_den(den) or "(" in num_s:
        return f"{num_s} / {den_s}"
    return f"{num_s}/{den_s}"


def _convert_math(expr: str) -> str:
    expr = expr.strip()
    if not expr:
        return ""

    # 0. 转义字面花括号与下划线占位，待上下标解析完成后再恢复
    expr = expr.replace(r"\{", "\x01").replace(r"\}", "\x02").replace(r"\_", "\x07")

    # 1. 花体字 \mathcal{L} 等
    expr = re.sub(r"\\mathcal\{L\}", "ℒ", expr)
    expr = re.sub(r"\\mathcal\{([^{}]*)\}", r"<i><b>\1</b></i>", expr)
    expr = re.sub(r"\\big(?![a-z])", "", expr)
    expr = re.sub(r"\\Big(?![a-z])", "", expr)

    # 2. 先保护 \text{...} / \operatorname{...} / \mathrm{...} 内部文本（正体，不斜体单字母）
    text_store = []

    def _save_text(m):
        text_store.append(m.group(1))
        return f"\x10{len(text_store) - 1}\x11"

    for cmd in ("text", "operatorname", "mathrm", "mathsf"):
        expr = re.sub(r"\\" + cmd + r"\{([^{}]*)\}", _save_text, expr)
    expr = re.sub(r"\\mathbf\{([^{}]*)\}", r"<b>\1</b>", expr)

    # 3. 常用算子函数名保护为正体占位
    for fn in _FUNCTIONS:
        expr = re.sub(r"\\" + fn + r"(?![a-zA-Z])", lambda m, f=fn: _save_text_str(f, text_store), expr)

    # 4. 单字母变量自动斜体（不斜体 \cmd 中的字母与多字母单词）
    expr = re.sub(r"(?<![A-Za-z\\])([A-Za-z])(?![A-Za-z])", r"<i>\1</i>", expr)

    # 5. 希腊字母与数学运算符替换
    for pat, repl in _GREEK + _OPERATORS:
        expr = re.sub(pat, repl, expr)

    # 将数学环境中的连字符 '-' 替换为标准数学减号 '−' (U+2212)
    expr = expr.replace("-", "−")

    # 恢复正体文本块
    for idx, tval in enumerate(text_store):
        expr = expr.replace(f"\x10{idx}\x11", tval)

    # 6. 组合附加符号（在上下标之前处理，以便 \hat{\omega}_k 先合成 ω̂ 再加下标）
    def accent(mark):
        def _f(m):
            inner = m.group(1).strip()
            if inner.endswith("</i>"):
                return inner[:-4] + mark + "</i>"
            return inner + mark
        return _f

    expr = re.sub(r"\\dot\{([^{}]+)\}", accent("\u0307"), expr)
    expr = re.sub(r"\\ddot\{([^{}]+)\}", accent("\u0308"), expr)
    expr = re.sub(r"\\hat\{([^{}]+)\}", accent("\u0302"), expr)
    expr = re.sub(r"\\bar\{([^{}]+)\}", accent("\u0304"), expr)
    expr = re.sub(r"\\tilde\{([^{}]+)\}", accent("\u0303"), expr)

    # 7. 上下标处理（先处理单原子上下标，再处理花括号分组上下标，避免重复包裹）
    expr = re.sub(r"_" + _SCRIPT_ATOM, r"<sub>\1</sub>", expr)
    expr = re.sub(r"\^" + _SCRIPT_ATOM, r"<sup>\1</sup>", expr)
    for _ in range(2):
        expr = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", expr)
        expr = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", expr)

    # 8. 结构命令：\frac 与 \sqrt（此时内部上下标花括号已转为标签，可安全匹配）
    for _ in range(2):
        expr = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", _format_frac, expr)
        expr = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", expr)

    # 9. 清理残余分组符号与反斜杠，恢复字面花括号与下划线
    expr = expr.replace("{", "").replace("}", "").replace("\\", "")
    expr = expr.replace("\x01", "{").replace("\x02", "}").replace("\x07", "_")

    # 10. 大型算子 (∫, ∑) 切换为 DejaVu Math TeX Gyre 以获得标准 TeX 积分/求和符号高度
    expr = expr.replace("∫", "<span font_family='DejaVu Math TeX Gyre' size='115%'>∫</span>")
    expr = expr.replace("∑", "<span font_family='DejaVu Math TeX Gyre' size='110%'>∑</span>")

    # 使用 DejaVu Serif 渲染数学公式片段，彻底解决 CJK 字体下希腊字母全角与重音符错位问题
    return f"<span font_family='DejaVu Serif'>{expr}</span>"


def _save_text_str(s: str, store: list) -> str:
    store.append(s)
    return f"\x10{len(store) - 1}\x11"


_VALID_TAGS = ["b", "/b", "i", "/i", "sup", "/sup", "sub", "/sub", "span", "/span", "tt", "/tt"]
_TAG_RE = re.compile(
    r"<\s*(" + "|".join(re.escape(t) for t in _VALID_TAGS) + r")(?:\s+[^>]*)?>",
    re.IGNORECASE,
)


def latex_to_pango_markup(text: str) -> str:
    """把一行标签文字（可含 <b> 等简单 HTML 与 LaTeX）转换为合法的 Pango Markup。"""
    if not text:
        return ""

    res = re.sub(r"\$\$(.*?)\$\$", lambda m: _convert_math(m.group(1)), text, flags=re.DOTALL)
    res = re.sub(r"\\\((.*?)\\\)", lambda m: _convert_math(m.group(1)), res, flags=re.DOTALL)

    # HTML 实体还原为字符，随后统一按 Pango 规则转义
    res = (res.replace("&quot;", "\"").replace("&lt;", "\x03").replace("&gt;", "\x04")
              .replace("&nbsp;", " ").replace("&amp;", "&"))

    placeholders = []

    def save_tag(m):
        placeholders.append(m.group(0))
        return f"\x05{len(placeholders) - 1}\x06"

    protected = _TAG_RE.sub(save_tag, res)
    protected = re.sub(r"<[^>]*>", "", protected)  # 其余 HTML 标签（font/div 等）直接丢弃
    protected = (protected.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                          .replace("\x03", "&lt;").replace("\x04", "&gt;"))
    for i, tag in enumerate(placeholders):
        protected = protected.replace(f"\x05{i}\x06", tag)
    return protected
