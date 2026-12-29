# -*- coding: utf-8 -*-
"""
math_typst.py
Pure-vector Typst math compilation backend using the `typst` Python package
and librsvg (`gi.repository.Rsvg`) for direct vector embedding into Cairo PDFs.

Features:
- Exact baseline (ascent/descent) extraction via Typst `measure` + `query`
- Single-pass multi-page batch compilation with persistent in-memory cache
- Per-formula fallback isolation on malformed expressions (strict error or warning)
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .math_ast import ast_to_typst, parse_latex


class MathRenderError(RuntimeError):
    """Raised when strict math rendering fails."""


@dataclass(frozen=True)
class MathSpec:
    latex: str
    font_size_pt: float
    color_hex: str = "#0F172A"
    display: bool = False


@dataclass
class CompiledMath:
    handle: Any  # Rsvg.Handle
    width_pt: float
    height_pt: float
    ascent_pt: float
    descent_pt: float


def _load_typst_and_rsvg() -> Tuple[Optional[Any], Optional[Any]]:
    try:
        import typst
    except Exception:
        return (None, None)
    try:
        import gi

        gi.require_version("Rsvg", "2.0")
        from gi.repository import Rsvg
    except Exception:
        return (None, None)
    return (typst, Rsvg)


def _escape_typst_font(name: str) -> str:
    return name.replace("\\", "\\\\").replace('"', '\\"')


def _format_typst_font_expr(math_font: str) -> str:
    parts = [p.strip() for p in math_font.split(",") if p.strip()]
    if not parts:
        return '""'
    if len(parts) == 1:
        return f'"{_escape_typst_font(parts[0])}"'
    return "(" + ", ".join(f'"{_escape_typst_font(p)}"' for p in parts) + ")"


class TypstMathEngine:
    """Batch-compiled, cached Typst vector math engine for Cairo PDF output."""

    # PangoCairo PDFSurface renders set_size(pt) at 96 DPI (4/3 user units/pt)
    # while Typst compiles pt at 72 DPI (1.0 user unit/pt).
    PANGO_TO_TYPST_DPI: float = 96.0 / 72.0
    # Mild optical boost so math matches surrounding CJK/Latin x-height.
    OPTICAL_SCALE: float = 1.08
    # Extra visual presence for block/display equations.
    DISPLAY_SCALE: float = 1.10

    def __init__(
        self,
        math_font: Optional[str] = None,
        strict: bool = False,
        optical_scale: float = OPTICAL_SCALE,
        display_scale: float = DISPLAY_SCALE,
    ):
        self.math_font = math_font
        self.strict = strict
        self.optical_scale = float(optical_scale)
        self.display_scale = float(display_scale)
        self._typst, self._rsvg = _load_typst_and_rsvg()
        self._cache: Dict[MathSpec, Optional[CompiledMath]] = {}

    @classmethod
    def is_available(cls) -> bool:
        typst_mod, rsvg_mod = _load_typst_and_rsvg()
        return typst_mod is not None and rsvg_mod is not None

    @property
    def available(self) -> bool:
        return self._typst is not None and self._rsvg is not None

    def _build_source(self, items: List[Tuple[int, MathSpec, str]]) -> bytes:
        header_lines = [
            "#set page(width: auto, height: auto, margin: 0pt, fill: none)",
            "#set par(spacing: 0pt, leading: 0pt)",
            '#set text(top-edge: "bounds", bottom-edge: "bounds")',
        ]
        if self.math_font:
            header_lines.append(
                f"#show math.equation: set text(font: {_format_typst_font_expr(self.math_font)})"
            )
        header_lines.extend(
            [
                "#let probe(id, sz, col, body) = {",
                "  set text(size: sz, fill: col)",
                "  let b = box(inset: 0pt, outset: 0pt, body)",
                "  context {",
                "    let m = measure(b)",
                "    let m_ref = measure(b + box(width: 0pt, height: 100pt, baseline: 0pt))",
                "    let d = m_ref.height - 100pt",
                "    let a = m.height - d",
                "    [#metadata((id: id, w: m.width.pt(), h: m.height.pt(), ascent: a.pt(), descent: d.pt())) <bl>]",
                "  }",
                "  b",
                "}",
            ]
        )

        body_lines: List[str] = []
        for idx, spec, typst_expr in items:
            if idx > 0:
                body_lines.append("#pagebreak()")
            col = spec.color_hex if spec.color_hex.startswith("#") else f"#{spec.color_hex}"
            expr_clean = typst_expr.strip() or '""'
            if spec.display:
                eq = f"$ {expr_clean} $"
            else:
                eq = f"${expr_clean}$"
            eff_pt = (
                spec.font_size_pt
                * self.PANGO_TO_TYPST_DPI
                * self.optical_scale
                * (self.display_scale if spec.display else 1.0)
            )
            body_lines.append(
                f'#probe({idx}, {eff_pt:.3f}pt, rgb("{col}"), {eq})'
            )

        return ("\n".join(header_lines + body_lines) + "\n").encode("utf-8")

    def _compile_items(self, items: List[Tuple[int, MathSpec, str]]) -> List[CompiledMath]:
        assert self._typst is not None and self._rsvg is not None
        src = self._build_source(items)
        raw_svgs = self._typst.compile(src, format="svg")
        svgs = [raw_svgs] if isinstance(raw_svgs, (bytes, bytearray)) else list(raw_svgs)
        meta_raw = self._typst.query(src, "<bl>", format="json")
        meta = json.loads(meta_raw) if isinstance(meta_raw, (str, bytes)) else list(meta_raw)

        if len(svgs) != len(items) or len(meta) != len(items):
            raise RuntimeError(
                f"Typst output count mismatch: expected {len(items)}, got {len(svgs)} SVGs / {len(meta)} metrics"
            )

        # Index metadata by id in case query order differs
        meta_by_id: Dict[int, Dict[str, float]] = {
            int(entry["value"]["id"]): entry["value"] for entry in meta
        }

        compiled: List[CompiledMath] = []
        for (idx, _spec, _expr), svg_bytes in zip(items, svgs):
            info = meta_by_id[idx]
            handle = self._rsvg.Handle.new_from_data(bytes(svg_bytes))
            w_pt = max(0.1, float(info["w"]))
            h_pt = max(0.1, float(info["h"]))
            ascent_pt = max(0.0, float(info["ascent"]))
            descent_pt = max(0.0, float(info["descent"]))
            compiled.append(
                CompiledMath(
                    handle=handle,
                    width_pt=w_pt,
                    height_pt=h_pt,
                    ascent_pt=ascent_pt,
                    descent_pt=descent_pt,
                )
            )
        return compiled

    def compile_batch(self, specs: Iterable[MathSpec]) -> None:
        """Compile all uncached specs in a single Typst batch, isolating any bad formula."""
        if not self.available:
            if self.strict:
                raise MathRenderError(
                    "Typst math backend requested, but `typst` or `Rsvg` (gir1.2-rsvg-2.0) is unavailable."
                )
            return

        pending: List[Tuple[int, MathSpec, str]] = []
        seen: set[MathSpec] = set()
        for spec in specs:
            if spec in self._cache or spec in seen:
                continue
            seen.add(spec)
            typst_expr = ast_to_typst(parse_latex(spec.latex))
            pending.append((len(pending), spec, typst_expr))

        if not pending:
            return

        try:
            results = self._compile_items(pending)
            for (_idx, spec, _expr), cm in zip(pending, results):
                self._cache[spec] = cm
        except Exception as batch_err:
            # Isolate failing formulas so one invalid expression never breaks the page.
            for _idx, spec, expr in pending:
                try:
                    cm = self._compile_items([(0, spec, expr)])[0]
                    self._cache[spec] = cm
                except Exception as exc:
                    if self.strict:
                        raise MathRenderError(
                            f"Typst failed on formula {spec.latex!r} (compiled: {expr!r}): {exc}"
                        ) from exc
                    print(
                        f"Warning: Typst failed on formula {spec.latex!r}, "
                        f"falling back to Pango ({exc})",
                        file=sys.stderr,
                    )
                    self._cache[spec] = None
            _ = batch_err

    def get(self, spec: MathSpec) -> Optional[CompiledMath]:
        """Fetch a compiled formula, compiling on demand if not yet cached."""
        if spec not in self._cache:
            self.compile_batch([spec])
        return self._cache.get(spec)

    def render_svg(self, cr: Any, compiled: CompiledMath, x: float, y: float) -> None:
        """Render a compiled Typst SVG directly as vector paths onto a Cairo context."""
        assert self._rsvg is not None
        vp = self._rsvg.Rectangle()
        vp.x = x
        vp.y = y
        vp.width = compiled.width_pt
        vp.height = compiled.height_pt
        compiled.handle.render_document(cr, vp)
