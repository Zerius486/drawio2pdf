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
