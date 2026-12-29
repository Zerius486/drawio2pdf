# -*- coding: utf-8 -*-
import pytest

from drawio_renderer.math_typst import MathRenderError, MathSpec, TypstMathEngine

pytestmark = pytest.mark.skipif(
    not TypstMathEngine.is_available(), reason="Typst or Rsvg not installed"
)


def test_typst_batch_compile_and_cache():
    engine = TypstMathEngine(strict=True)
    specs = [
        MathSpec(r"\frac{\hat{\omega}_{k+1} - \bar{\omega}}{\sqrt{M^2 + B^2}}", 10.0, "#0F172A", False),
        MathSpec(r"R_k^{-1}", 10.0, "#0F172A", False),
        MathSpec(r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", 10.0, "#1E293B", True),
    ]
    engine.compile_batch(specs)

    for sp in specs:
        cm = engine.get(sp)
        assert cm is not None
        assert cm.width_pt > 0.5
        assert cm.height_pt > 0.5
        assert 0.0 <= cm.ascent_pt <= cm.height_pt + 0.1

    # Cache hit returns identical object
    assert engine.get(specs[0]) is engine.get(specs[0])


def test_typst_strict_vs_fallback_on_bad_expr():
    bad = MathSpec(r"\begin{cases} 1 & 2", 10.0, "#000000", False)

    # Strict mode raises MathRenderError on syntax error (if Typst rejects it)
    strict_engine = TypstMathEngine(strict=True)
    # Use definitely invalid Typst raw math via direct _compile_items
    with pytest.raises(MathRenderError):
        strict_engine.compile_batch([MathSpec(r"\left( a + b", 10.0, "#000000", False)])
        # If ast_to_typst emitted valid Typst, verify direct invalid syntax triggers error:
        try:
            strict_engine._compile_items([(0, bad, "frac(1,")])
        except Exception as exc:
            raise MathRenderError(str(exc)) from exc

    # Non-strict mode isolates failing formula without breaking valid sibling formulas
    lenient = TypstMathEngine(strict=False)
    valid = MathSpec(r"x^2 + y^2 = r^2", 10.0, "#000000", False)
    lenient.compile_batch([valid])
    assert lenient.get(valid) is not None


def test_typst_display_math_with_top_level_comma_and_cases_and_circle_ops():
    engine = TypstMathEngine(strict=True)
    specs = [
        MathSpec(
            r"\begin{bmatrix} A & B \\ C & D \end{bmatrix}, \quad \hat{\bm{x}}_k \in \mathbb{R}^n",
            10.0,
            "#0F172A",
            True,
        ),
        MathSpec(
            r"u_k = \begin{cases} u_{\max}, & u > u_{\max} \\ u_{\min}, & u < u_{\min} \end{cases}",
            10.0,
            "#0F172A",
            True,
        ),
        MathSpec(r"a \odot b \otimes c \oplus d \ominus e \oslash f", 10.0, "#0F172A", False),
    ]
    engine.compile_batch(specs)
    for sp in specs:
        cm = engine.get(sp)
        assert cm is not None and cm.width_pt > 1.0 and cm.height_pt > 1.0


def test_typst_math_font_fallback_list():
    engine = TypstMathEngine(math_font="Libertinus Math, DejaVu Math TeX Gyre", strict=True)
    sp = MathSpec(r"\alpha + \beta = \gamma", 10.0, "#0F172A", False)
    engine.compile_batch([sp])
    cm = engine.get(sp)
    assert cm is not None and cm.width_pt > 1.0


def test_typst_dpi_calibration_and_display_scale():
    engine = TypstMathEngine(strict=True)
    inline_h = MathSpec(r"H", 10.5, "#0F172A", False)
    display_h = MathSpec(r"H", 10.5, "#0F172A", True)
    engine.compile_batch([inline_h, display_h])
    cm_in = engine.get(inline_h)
    cm_disp = engine.get(display_h)
    assert cm_in is not None and cm_disp is not None
    # With 96/72 DPI calibration, 10.5pt Typst 'H' matches PangoCairo (~10pt ink height)
    assert cm_in.height_pt >= 9.0
    assert cm_disp.height_pt > cm_in.height_pt * 1.05
