# -*- coding: utf-8 -*-
from drawio_renderer.math_ast import ast_to_typst, parse_latex
from drawio_renderer.math_pango import (
    MathSegment,
    is_pure_display_math,
    is_whole_line_bold,
    latex_to_pango_markup,
    parse_rich_segments,
    sanitize_html_text,
    split_rich_lines,
)


def test_mathbf_and_mathcal_do_not_corrupt_pango_tags():
    out = latex_to_pango_markup(r"\(\mathbf{x} + \mathcal{X} + \mathcal{L} + \mathbb{R}\)")
    assert "<<i>b</i>>" not in out
    assert "<<i>i</i>>" not in out
    assert "<b>x</b>" in out
    assert "ℒ" in out
    assert "ℝ" in out


def test_inequalities_not_stripped_as_html():
    out = latex_to_pango_markup(r"\(a < b\) and \(c > d\) and \(x < y > z\)")
    assert "&lt;" in out
    assert "&gt;" in out
    assert "<i>b</i>" in out
    assert "<i>y</i>" in out

    plain = latex_to_pango_markup("if a < b and c > d then ok")
    assert "a &lt; b and c &gt; d" in plain


def test_nested_braces_and_accents_ast():
    expr = r"\frac{\hat{\omega}_{k+1} - \bar{\omega}}{\sqrt{M^2 + B^2}}"
    pango = latex_to_pango_markup(rf"\({expr}\)")
    assert "\u0302" in pango
    assert "\u0304" in pango
    assert "√(" in pango
    assert "<sub>" in pango
    assert "<sup>" in pango

    typ = ast_to_typst(parse_latex(expr))
    assert "frac(" in typ
    assert "hat(omega)" in typ
    assert "macron(omega)" in typ
    assert "sqrt(" in typ


def test_matrix_and_cases_to_typst():
    m = ast_to_typst(parse_latex(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}"))
    assert m == 'mat(delim: "[", 1, 2; 3, 4)'
    c = ast_to_typst(parse_latex(r"\begin{cases} x & x \ge 0 \\ -x & x < 0 \end{cases}"))
    assert c.startswith("cases(")
    assert ">=" in c


def test_typst_literal_slash_and_tilde_not_fraction_or_space():
    pct = ast_to_typst(parse_latex(r"25\% / 40\% / 85\%"))
    assert "slash" in pct
    assert " / " not in pct
    eta = ast_to_typst(
        parse_latex(r"\eta_{\text{fit}} = 1 - \|\omega - \hat{\omega}\|_2 \,/\, \|\omega - \bar{\omega}\|_2")
    )
    assert "slash" in eta
    assert "thin / thin" not in eta
    rng = ast_to_typst(parse_latex(r"5 \sim 10"))
    assert "tilde.op" in rng


def test_inline_dollar_guards_telemetry_tokens():
    line = "1kHz 实时遥测 $TUNE / $SYSID / $RESULT"
    segs_off = parse_rich_segments(line, inline_dollar=False)
    assert not any(isinstance(s, MathSegment) for s in segs_off)

    segs_on = parse_rich_segments(line, inline_dollar=True)
    assert not any(isinstance(s, MathSegment) for s in segs_on)

    segs_price = parse_rich_segments("cost $5 and $6 total", inline_dollar=True)
    assert not any(isinstance(s, MathSegment) for s in segs_price)

    segs_math = parse_rich_segments(r"energy $E = mc^2$ done", inline_dollar=True)
    math_segs = [s for s in segs_math if isinstance(s, MathSegment)]
    assert len(math_segs) == 1
    assert math_segs[0].latex == "E = mc^2"


def test_split_rich_lines_handles_br_div_p():
    raw = "<div>Line 1</div><div>Line 2<br/>Line 3<br />Line 4</div><p>Line 5</p>"
    assert split_rich_lines(raw) == ["Line 1", "Line 2", "Line 3", "Line 4", "Line 5"]


def test_pango_markup_is_valid_with_gi():
    import gi

    gi.require_version("Pango", "1.0")
    from gi.repository import Pango

    samples = [
        r"\(\mathbf{A} \in \mathbb{R}^{n \times n}\)",
        r"\(R_{k+1} = R_k - (1-\lambda)\frac{(R_k \varphi_k)(R_k \varphi_k)^T}{\varphi_k^T R_k \varphi_k}\)",
        r"\(\theta \notin [\theta_{\min}, \theta_{\max}]\) & <b>bold</b>",
        r"\(a < b > c\)",
        r"$$\int_{t_1}^{t_2} \hat{\omega}(t)\,dt = \sum_{k=1}^{N_s} \Delta\omega_k$$",
        r"\(\|x\|_2 \le \langle u, v \rangle\)",
    ]
    for s in samples:
        markup = latex_to_pango_markup(s)
        ok, _attrs, _text, _accel = Pango.parse_markup(markup, -1, "\x00")
        assert ok is True, f"Invalid Pango markup for {s!r}: {markup!r}"


def test_extended_latex_symbols_and_norm_compaction():
    eta = ast_to_typst(
        parse_latex(r"\eta_{\text{fit}} = 1 - \|\omega - \hat{\omega}\|_2 \,/\, \|\omega - \bar{\omega}\|_2")
    )
    assert "norm(omega - hat(omega))_2" in eta
    assert "norm(omega - macron(omega))_2" in eta

    ext = ast_to_typst(
        parse_latex(r"\bm{\theta} \triangleq \binom{n}{k} + \ell^\top + \overset{a}{\to} + \underset{b}{=} \implies \iff")
    )
    assert "bold(theta)" in ext
    assert "eq.delta" in ext
    assert "binom(n, k)" in ext
    assert "ell^(top)" in ext
    assert "limits(arrow.r)^a" in ext
    assert "limits(=)_b" in ext
    assert "==>" in ext
    assert "<==>" in ext

    pango_ext = latex_to_pango_markup(r"\(\bm{x} \coloneqq \binom{n}{k} + \ell^\dagger \triangleq y\)")
    assert "<b><i>x</i></b>" in pango_ext
    assert "≔" in pango_ext
    assert "ℓ" in pango_ext
    assert "†" in pango_ext
    assert "≜" in pango_ext


def test_html_color_span_font_and_whole_line_bold():
    s = sanitize_html_text('<font color="#DC2626">Red</font> <span style="color: rgb(0, 128, 0); font-weight: bold;">Green</span></b>')
    assert "foreground='#DC2626'" in s
    assert "foreground='#008000'" in s
    assert "weight='bold'" in s
    assert "style=" not in s  # raw CSS style must never leak into Pango markup
    assert "</b>" not in s  # stray closing tag dropped safely

    assert is_whole_line_bold("<b>Header Title</b>") is True
    assert is_whole_line_bold("<strong>Header Title</strong>") is True
    assert is_whole_line_bold("• <b>FdcanInit()</b>：说明文字") is False
    assert is_whole_line_bold("<b>A</b> and <b>B</b>") is False
    assert is_pure_display_math(r"$$x = \frac{a}{b}$$") is True
    assert is_pure_display_math(r"前缀 $$x = 1$$") is False


def test_circle_operators_and_cases_trailing_comma_strip():
    typ = ast_to_typst(parse_latex(r"a \odot b \otimes c \oplus d \ominus e \oslash f"))
    assert "dot.o" in typ
    assert "times.o" in typ
    assert "plus.o" in typ
    assert "minus.o" in typ
    assert "slash.o" in typ

    pango = latex_to_pango_markup(r"\(a \odot b \otimes c \oplus d \ominus e \oslash f\)")
    for ch in ("⊙", "⊗", "⊕", "⊖", "⊘"):
        assert ch in pango

    cases_typ = ast_to_typst(
        parse_latex(r"\begin{cases} u_{\max}, & u > u_{\max} \\ u_{\min}, & u < u_{\min} \end{cases}")
    )
    assert "u_(max), &" not in cases_typ
    assert "u_(max) & quad u > u_(max)" in cases_typ
    assert "u_(min) & quad u < u_(min)" in cases_typ


def test_extended_html_font_code_mark_and_strikethrough():
    raw = (
        '<font face="LXGW WenKai" size="5" color="#1D4ED8">手写标题</font> '
        '<code>drawio2pdf</code> <mark>重点</mark> '
        '<s>旧版</s> <span style="font-family: JetBrains Mono; font-size: 12px; '
        'letter-spacing: 0.5px; text-decoration: underline line-through;">组合样式</span>'
    )
    plain_code = sanitize_html_text(raw)
    assert "font_family='LXGW WenKai'" in plain_code
    assert "size='large'" in plain_code
    assert "foreground='#1D4ED8'" in plain_code
    assert "<tt>drawio2pdf</tt>" in plain_code
    assert "background='#FEF08A'" in plain_code
    assert "<s>旧版</s>" in plain_code
    assert "font_family='JetBrains Mono'" in plain_code
    assert "size='12288'" in plain_code
    assert "letter_spacing='512'" in plain_code
    assert "underline='single'" in plain_code
    assert "strikethrough='true'" in plain_code

    styled_code = sanitize_html_text("<code>pipx install</code>", code_font="JetBrains Mono")
    assert "font_family='JetBrains Mono'" in styled_code
    assert "background='#F1F5F9'" in styled_code
    assert "<tt>" not in styled_code

    import gi

    gi.require_version("Pango", "1.0")
    from gi.repository import Pango

    ok, _attrs, _txt, _accel = Pango.parse_markup(
        sanitize_html_text(raw, code_font="JetBrains Mono"), -1, "\x00"
    )
    assert ok is True

    # Entity-escaped literal tag names must remain visible text instead of parsing as markup
    lit = sanitize_html_text("支持 &lt;code&gt;、&lt;mark&gt; 与 <s>&lt;s&gt; 标签</s>", code_font="JetBrains Mono")
    assert "&lt;code&gt;" in lit
    assert "&lt;mark&gt;" in lit
    assert "<s>&lt;s&gt; 标签</s>" in lit
    assert "<tt>" not in lit
    assert "background='#FEF08A'" not in lit
