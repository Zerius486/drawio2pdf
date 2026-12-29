# -*- coding: utf-8 -*-
"""
renderer.py
Pure-vector PDF renderer for Draw.io diagrams using PangoCairo and optional Typst math.

Features:
- Multi-page rendering and automatic content-bounds cropping (--crop / --margin)
- Horizontal and vertical swimlanes with clipped header bars
- Node shapes: rect, rounded (arcSize), rhombus, ellipse, cylinder, parallelogram, text
- Draw.io styling: fontSize, fontColor, fontStyle bitmask, align, verticalAlign,
  opacity/fillOpacity/strokeOpacity, shadow, rotation, dashed lines
- Straight, orthogonal, and smooth cubic Bezier edges with classic, block, open,
  diamond, and oval arrowheads (filled or hollow)
- Proper layering: swimlanes -> edge lines/arrows -> nodes -> edge labels -> debug overlay
- Inline/display Typst SVG vector math seamlessly mixed with Pango CJK text via attr_shape_new
"""

from __future__ import annotations

import html
import math
import re
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

from .core import (  # noqa: E402
    RGBA,
    BBox,
    CellEdge,
    CellNode,
    DiagramPage,
    DrawioDiagram,
    Point,
    parse_color_rgba,
)
from .fonts import (  # noqa: E402
    get_font_preset,
    list_installed_fonts,
    resolve_available_font_chain,
    resolve_typst_math_font,
)
from .math_pango import (  # noqa: E402
    MathSegment,
    is_pure_display_math,
    is_whole_line_bold,
    latex_to_pango_markup,
    parse_rich_segments,
    sanitize_html_text,
    split_rich_lines,
)
from .math_typst import CompiledMath, MathRenderError, MathSpec, TypstMathEngine  # noqa: E402
from .routing import (  # noqa: E402
    compute_bezier_controls,
    compute_edge_label_anchor,
    compute_edge_polyline,
    find_edge_crossings_for_jumps,
    get_node_shape,
)


def _rgba_to_hex(rgba: RGBA) -> str:
    r = max(0, min(255, int(round(rgba[0] * 255))))
    g = max(0, min(255, int(round(rgba[1] * 255))))
    b = max(0, min(255, int(round(rgba[2] * 255))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _parse_float(raw: Optional[str], default: float) -> float:
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _parse_opacity(style: Dict[str, str], key: str, default: float = 1.0) -> float:
    if key not in style:
        return default
    val = _parse_float(style.get(key), default * 100.0)
    return max(0.0, min(1.0, val / 100.0))


def _set_source_rgba_alpha(cr: Any, color: RGBA, extra_alpha: float = 1.0) -> None:
    cr.set_source_rgba(color[0], color[1], color[2], max(0.0, min(1.0, color[3] * extra_alpha)))


def _apply_fill_source(
    cr: Any,
    fill_col: RGBA,
    grad_col: Optional[RGBA],
    grad_dir: str,
    x: float,
    y: float,
    w: float,
    h: float,
    alpha: float = 1.0,
) -> None:
    if grad_col is None:
        _set_source_rgba_alpha(cr, fill_col, alpha)
        return
    d = grad_dir.lower()
    if d == "north":
        x0, y0, x1, y1 = x, y + h, x, y
    elif d == "east":
        x0, y0, x1, y1 = x, y, x + w, y
    elif d == "west":
        x0, y0, x1, y1 = x + w, y, x, y
    else:  # south (Draw.io default)
        x0, y0, x1, y1 = x, y, x, y + h
    pat = cairo.LinearGradient(x0, y0, x1, y1)
    pat.add_color_stop_rgba(0.0, fill_col[0], fill_col[1], fill_col[2], max(0.0, min(1.0, fill_col[3] * alpha)))
    pat.add_color_stop_rgba(1.0, grad_col[0], grad_col[1], grad_col[2], max(0.0, min(1.0, grad_col[3] * alpha)))
    cr.set_source(pat)


def _arrow_retract(
    arrow_type: str,
    filled: bool,
    stroke_w: float,
    arrow_len: float = 8.5,
    arrow_w: float = 4.5,
) -> float:
    if arrow_type in ("none", ""):
        return 0.0
    scale = max(1.0, stroke_w / 1.8)
    alen = arrow_len * scale
    aw = arrow_w * scale
    if arrow_type == "open":
        return 0.8 * stroke_w
    if arrow_type in ("oval", "circle"):
        return 2.0 * (aw * 0.85)
    if arrow_type in ("diamond", "diamondThin"):
        return 2.0 * (alen * 0.72)
    return 0.65 * alen if filled else 0.95 * alen


def _retract_polyline(
    poly: List[Point],
    start_retract: float,
    end_retract: float,
) -> List[Point]:
    if len(poly) < 2:
        return poly
    pts = list(poly)
    if start_retract > 0.0:
        dx = pts[1][0] - pts[0][0]
        dy = pts[1][1] - pts[0][1]
        slen = math.hypot(dx, dy)
        if slen > start_retract + 0.5:
            pts[0] = (pts[0][0] + dx * (start_retract / slen), pts[0][1] + dy * (start_retract / slen))
    if end_retract > 0.0:
        dx = pts[-2][0] - pts[-1][0]
        dy = pts[-2][1] - pts[-1][1]
        slen = math.hypot(dx, dy)
        if slen > end_retract + 0.5:
            pts[-1] = (pts[-1][0] + dx * (end_retract / slen), pts[-1][1] + dy * (end_retract / slen))
    return pts


def _draw_soft_shadow(
    cr: Any,
    shape: str,
    x: float,
    y: float,
    w: float,
    h: float,
    style: Dict[str, str],
    opacity: float,
) -> None:
    """Pure-vector multi-layer soft drop shadow (zero rasterization)."""
    for dx, dy, alpha in ((0.6, 1.0, 0.024), (1.6, 2.2, 0.026), (2.8, 3.6, 0.018)):
        _trace_shape(cr, shape, x + dx, y + dy, w, h, style)
        cr.set_source_rgba(0.06, 0.09, 0.16, alpha * opacity)
        cr.fill()


def _dash_pattern(style: Dict[str, str], default: Sequence[float]) -> List[float]:
    raw = style.get("dashPattern")
    if raw:
        parts = []
        for tok in raw.split():
            try:
                val = float(tok)
                if val > 0:
                    parts.append(val)
            except ValueError:
                continue
        if parts:
            return parts
    return list(default)


def draw_rounded_rect(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    if r <= 1e-3:
        cr.new_sub_path()
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _trace_shape(cr: Any, shape: str, x: float, y: float, w: float, h: float, style: Dict[str, str]) -> None:
    if shape == "rhombus":
        cr.new_sub_path()
        cr.move_to(x + w / 2.0, y)
        cr.line_to(x + w, y + h / 2.0)
        cr.line_to(x + w / 2.0, y + h)
        cr.line_to(x, y + h / 2.0)
        cr.close_path()
        return

    if shape == "ellipse":
        cr.save()
        cr.new_sub_path()
        cr.translate(x + w / 2.0, y + h / 2.0)
        cr.scale(max(w / 2.0, 1e-3), max(h / 2.0, 1e-3))
        cr.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
        cr.restore()
        cr.close_path()
        return

    if shape == "parallelogram":
        skew = min(w * 0.2, _parse_float(style.get("size"), 20.0))
        cr.new_sub_path()
        cr.move_to(x + skew, y)
        cr.line_to(x + w, y)
        cr.line_to(x + w - skew, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        return

    if shape == "cylinder":
        cap_h = min(h * 0.22, _parse_float(style.get("size"), 14.0))
        rx = max(w / 2.0, 1e-3)
        ry = max(cap_h / 2.0, 1e-3)
        cr.new_sub_path()
        # Top cap arc (left -> right across back)
        cr.save()
        cr.translate(x + w / 2.0, y + ry)
        cr.scale(rx, ry)
        cr.arc(0.0, 0.0, 1.0, math.pi, 2.0 * math.pi)
        cr.restore()
        # Right vertical side
        cr.line_to(x + w, y + h - ry)
        # Bottom cap arc (right -> left across front)
        cr.save()
        cr.translate(x + w / 2.0, y + h - ry)
        cr.scale(rx, ry)
        cr.arc(0.0, 0.0, 1.0, 0.0, math.pi)
        cr.restore()
        cr.close_path()
        return

    if shape == "hexagon":
        raw_sz = _parse_float(style.get("size"), 0.18)
        inset = min(0.4 * w, raw_sz * w if raw_sz <= 1.0 else raw_sz)
        cr.new_sub_path()
        cr.move_to(x + inset, y)
        cr.line_to(x + w - inset, y)
        cr.line_to(x + w, y + h / 2.0)
        cr.line_to(x + w - inset, y + h)
        cr.line_to(x + inset, y + h)
        cr.line_to(x, y + h / 2.0)
        cr.close_path()
        return

    if shape == "trapezoid":
        raw_sz = _parse_float(style.get("size"), 0.18)
        inset = min(0.4 * w, raw_sz * w if raw_sz <= 1.0 else raw_sz)
        cr.new_sub_path()
        cr.move_to(x + inset, y)
        cr.line_to(x + w - inset, y)
        cr.line_to(x + w, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        return

    if shape == "triangle":
        cr.new_sub_path()
        cr.move_to(x, y)
        cr.line_to(x + w, y + h / 2.0)
        cr.line_to(x, y + h)
        cr.close_path()
        return

    if shape == "document":
        raw_sz = _parse_float(style.get("size"), 0.22)
        wave = min(0.32 * h, raw_sz * h if raw_sz <= 1.0 else raw_sz)
        base_y = y + h - wave * 0.5
        cr.new_sub_path()
        cr.move_to(x, y)
        cr.line_to(x + w, y)
        cr.line_to(x + w, base_y)
        cr.curve_to(
            x + w * 0.72, base_y - wave * 1.1,
            x + w * 0.28, base_y + wave * 1.1,
            x, base_y,
        )
        cr.close_path()
        return

    if shape == "note":
        fold = min(w * 0.28, h * 0.35, _parse_float(style.get("size"), 16.0))
        cr.new_sub_path()
        cr.move_to(x, y)
        cr.line_to(x + w - fold, y)
        cr.line_to(x + w, y + fold)
        cr.line_to(x + w, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        return

    if shape == "cloud":
        cr.new_sub_path()
        cr.move_to(x + 0.25 * w, y + 0.78 * h)
        cr.curve_to(x + 0.04 * w, y + 0.78 * h, x + 0.01 * w, y + 0.50 * h, x + 0.16 * w, y + 0.44 * h)
        cr.curve_to(x + 0.12 * w, y + 0.22 * h, x + 0.31 * w, y + 0.08 * h, x + 0.48 * w, y + 0.20 * h)
        cr.curve_to(x + 0.60 * w, y + 0.04 * h, x + 0.85 * w, y + 0.10 * h, x + 0.84 * w, y + 0.34 * h)
        cr.curve_to(x + 1.00 * w, y + 0.39 * h, x + 0.99 * w, y + 0.72 * h, x + 0.80 * w, y + 0.76 * h)
        cr.curve_to(x + 0.74 * w, y + 0.92 * h, x + 0.50 * w, y + 0.93 * h, x + 0.42 * w, y + 0.80 * h)
        cr.curve_to(x + 0.35 * w, y + 0.86 * h, x + 0.28 * w, y + 0.84 * h, x + 0.25 * w, y + 0.78 * h)
        cr.close_path()
        return

    if shape == "rounded":
        if "arcSize" in style:
            arc_pct = _parse_float(style.get("arcSize"), 8.0)
            r = min(w, h) * (arc_pct / 100.0)
        else:
            r = 7.0
        draw_rounded_rect(cr, x, y, w, h, r)
        return

    # Plain rectangle / process outer frame
    cr.new_sub_path()
    cr.rectangle(x, y, w, h)


def draw_arrowhead(
    cr: Any,
    p_from: Point,
    p_tip: Point,
    color: RGBA,
    alpha: float = 1.0,
    arrow_type: str = "classic",
    filled: bool = True,
    stroke_w: float = 1.5,
    arrow_len: float = 8.5,
    arrow_w: float = 4.5,
) -> None:
    if arrow_type in ("none", ""):
        return
    dx = p_tip[0] - p_from[0]
    dy = p_tip[1] - p_from[1]
    length = math.hypot(dx, dy)
    if length <= 1e-3:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux

    scale = max(1.0, stroke_w / 1.8)
    alen = arrow_len * scale
    aw = arrow_w * scale

    _set_source_rgba_alpha(cr, color, alpha)

    if arrow_type == "open":
        p1 = (p_tip[0] - alen * ux + aw * nx, p_tip[1] - alen * uy + aw * ny)
        p2 = (p_tip[0] - alen * ux - aw * nx, p_tip[1] - alen * uy - aw * ny)
        cr.new_path()
        cr.move_to(p1[0], p1[1])
        cr.line_to(p_tip[0], p_tip[1])
        cr.line_to(p2[0], p2[1])
        cr.set_line_width(max(1.2, stroke_w))
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()
        return

    if arrow_type in ("oval", "circle"):
        r = aw * 0.85
        cx = p_tip[0] - r * ux
        cy = p_tip[1] - r * uy
        cr.new_path()
        cr.arc(cx, cy, r, 0.0, 2.0 * math.pi)
        if filled:
            cr.fill()
        else:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            _set_source_rgba_alpha(cr, color, alpha)
            cr.set_line_width(max(1.0, stroke_w))
            cr.stroke()
        return

    if arrow_type in ("diamond", "diamondThin"):
        half = alen * 0.72
        dw = aw * (0.95 if arrow_type == "diamondThin" else 1.2)
        p_mid = (p_tip[0] - half * ux, p_tip[1] - half * uy)
        p_back = (p_tip[0] - 2.0 * half * ux, p_tip[1] - 2.0 * half * uy)
        p1 = (p_mid[0] + dw * nx, p_mid[1] + dw * ny)
        p2 = (p_mid[0] - dw * nx, p_mid[1] - dw * ny)
        cr.new_path()
        cr.move_to(p_tip[0], p_tip[1])
        cr.line_to(p1[0], p1[1])
        cr.line_to(p_back[0], p_back[1])
        cr.line_to(p2[0], p2[1])
        cr.close_path()
        if filled:
            cr.fill()
        else:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            _set_source_rgba_alpha(cr, color, alpha)
            cr.set_line_width(max(1.0, stroke_w))
            cr.stroke()
        return

    # classic / block / blockThin triangle
    p_b1 = (p_tip[0] - alen * ux + aw * nx, p_tip[1] - alen * uy + aw * ny)
    p_b2 = (p_tip[0] - alen * ux - aw * nx, p_tip[1] - alen * uy - aw * ny)
    cr.new_path()
    cr.move_to(p_tip[0], p_tip[1])
    cr.line_to(p_b1[0], p_b1[1])
    if arrow_type == "classic":
        p_notch = (p_tip[0] - alen * 0.76 * ux, p_tip[1] - alen * 0.76 * uy)
        cr.line_to(p_notch[0], p_notch[1])
    cr.line_to(p_b2[0], p_b2[1])
    cr.close_path()
    if filled:
        cr.fill()
    else:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        _set_source_rgba_alpha(cr, color, alpha)
        cr.set_line_width(max(1.0, stroke_w))
        cr.stroke()


@dataclass
class _PreparedLayout:
    layout: Any
    width: float
    height: float
    typst_shapes: List[Tuple[int, CompiledMath]]


def _build_font_description(
    family: str,
    weight: str,
    italic: bool,
    font_size_pt: float,
) -> Any:
    desc = Pango.FontDescription()
    desc.set_family(family)
    desc.set_weight(Pango.Weight.BOLD if weight.lower() == "bold" else Pango.Weight.NORMAL)
    desc.set_style(Pango.Style.ITALIC if italic else Pango.Style.NORMAL)
    desc.set_size(max(1, int(round(font_size_pt * Pango.SCALE))))
    return desc


class DrawioPdfRenderer:
    """High-fidelity vector PDF renderer for Draw.io diagrams."""

    def __init__(
        self,
        font_family: Optional[str] = None,
        font_preset: str = "modern",
        heading_font: Optional[str] = None,
        code_font: Optional[str] = None,
        math_font: Optional[str] = None,
        math_backend: str = "auto",
        strict: bool = False,
        crop: bool = False,
        margin: float = 16.0,
        inline_dollar: bool = False,
        background: str = "auto",
        math_scale: Optional[float] = None,
        font_scale: Union[float, str] = "auto",
        line_spacing: float = 1.0,
        jump_style: Optional[str] = None,
    ):
        if math_backend not in ("auto", "typst", "pango"):
            raise ValueError(
                f"Invalid math_backend {math_backend!r}; expected 'auto', 'typst', or 'pango'"
            )
        if jump_style is not None and jump_style not in ("none", "arc", "gap"):
            raise ValueError(
                f"Invalid jump_style {jump_style!r}; expected None, 'none', 'arc', or 'gap'"
            )
        if isinstance(font_scale, str) and font_scale.strip().lower() == "auto":
            self.font_scale_mode = "auto"
            self.font_scale_fixed = 1.0
        else:
            try:
                fs_val = float(font_scale)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid font_scale {font_scale!r}; expected 'auto' or a float in [0.4, 3.0]"
                ) from exc
            if not (0.4 <= fs_val <= 3.0):
                raise ValueError(
                    f"Invalid font_scale {fs_val!r}; expected 'auto' or a float in [0.4, 3.0]"
                )
            self.font_scale_mode = "fixed"
            self.font_scale_fixed = fs_val
        self._last_page_scales: List[float] = []
        preset = get_font_preset(font_preset)
        installed = list_installed_fonts()

        self.font_preset = preset.name
        body_raw = font_family if font_family else preset.body_font
        heading_raw = (
            heading_font
            if heading_font
            else (font_family if font_family else preset.heading_font)
        )
        code_raw = code_font if code_font else preset.code_font

        self.font_family = resolve_available_font_chain(body_raw, installed=installed)
        self.heading_font = resolve_available_font_chain(heading_raw, installed=installed)
        self.code_font = resolve_available_font_chain(code_raw, installed=installed)
        self.math_font = (
            math_font
            if math_font is not None
            else resolve_typst_math_font(preset.math_font_typst, installed=installed)
        )
        self.pango_math_font = (
            math_font
            if math_font is not None
            else resolve_available_font_chain(preset.math_font_pango, installed=installed)
        )
        self.strict = strict
        self.crop = crop
        self.margin = float(margin)
        self.inline_dollar = inline_dollar
        self.background = background
        self.math_scale = float(math_scale if math_scale is not None else preset.math_scale)
        self.line_spacing = max(0.5, min(3.0, float(line_spacing)))
        self.jump_style = jump_style

        self._check_primary_font(self.font_family)

        if math_backend == "typst":
            self._typst_engine: Optional[TypstMathEngine] = TypstMathEngine(
                math_font=self.math_font, strict=strict, optical_scale=self.math_scale
            )
            if not self._typst_engine.available:
                msg = (
                    "Typst math backend requested, but `typst` or `Rsvg` (gir1.2-rsvg-2.0) is unavailable."
                )
                if strict:
                    raise MathRenderError(msg)
                print(f"Warning: {msg} Falling back to Pango.", file=sys.stderr)
                self._typst_engine = None
            self.active_math_backend = "typst" if self._typst_engine is not None else "pango"
        elif math_backend == "auto":
            if TypstMathEngine.is_available():
                self._typst_engine = TypstMathEngine(
                    math_font=self.math_font, strict=strict, optical_scale=self.math_scale
                )
                self.active_math_backend = "typst"
            else:
                self._typst_engine = None
                self.active_math_backend = "pango"
        else:
            self._typst_engine = None
            self.active_math_backend = "pango"

    def _check_primary_font(self, font_family: str) -> None:
        try:
            fmap = PangoCairo.font_map_get_default()
            names = {fam.get_name().lower() for fam in fmap.list_families()}
            candidates = [f.strip() for f in font_family.split(",") if f.strip()]
            if candidates and not any(c.lower() in names for c in candidates):
                print(
                    f"Warning: Primary font '{font_family}' was not found in fontconfig; "
                    f"Pango will use a fallback font.",
                    file=sys.stderr,
                )
        except Exception:
            pass

    def _resolve_element_font(
        self, style: Dict[str, str], is_heading: bool = False
    ) -> str:
        fallback = self.heading_font if is_heading else self.font_family
        raw = style.get("fontFamily", "").strip()
        if not raw:
            return fallback
        cleaned = ", ".join(
            p.strip().strip("'\"") for p in raw.split(",") if p.strip().strip("'\"")
        )
        if not cleaned:
            return fallback
        return f"{cleaned}, {fallback}"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def _resolve_background(self, page: DiagramPage) -> Optional[RGBA]:
        mode = self.background.strip()
        low = mode.lower()
        if low == "transparent":
            return None
        if low == "paper":
            return (0.992, 0.994, 0.998, 1.0)
        if low == "white":
            return (1.0, 1.0, 1.0, 1.0)
        if low == "auto":
            if page.background:
                parsed = parse_color_rgba(page.background, default=None)
                if parsed is not None:
                    return parsed
            return (1.0, 1.0, 1.0, 1.0)
        return parse_color_rgba(mode, default=(1.0, 1.0, 1.0, 1.0))

    def render(
        self,
        drawio_path: str,
        output_pdf_path: str,
        pages: Optional[Sequence[int]] = None,
        debug_issues: Optional[Sequence[Any]] = None,
    ) -> bool:
        diagram = DrawioDiagram(drawio_path)
        if not diagram.pages:
            return False

        selected_indices = (
            list(range(len(diagram.pages)))
            if pages is None
            else [idx for idx in pages if 0 <= idx < len(diagram.pages)]
        )
        if not selected_indices:
            raise ValueError(
                f"No matching pages {list(pages or [])} in {drawio_path} (total: {len(diagram.pages)})"
            )

        is_svg = output_pdf_path.lower().endswith(".svg")
        if is_svg and len(selected_indices) > 1:
            print(
                f"Warning: SVG output supports a single page; rendering page {selected_indices[0] + 1} only.",
                file=sys.stderr,
            )
            selected_indices = selected_indices[:1]

        first_page = diagram.pages[selected_indices[0]]
        first_edges = [(edge, *compute_edge_polyline(edge, first_page)) for edge in first_page.edges]
        init_w, init_h = first_page.page_w, first_page.page_h
        if self.crop:
            b0 = self._compute_page_bounds(first_page, first_edges)
            if b0 is not None:
                init_w = max(10.0, (b0[2] - b0[0]) + 2.0 * self.margin)
                init_h = max(10.0, (b0[3] - b0[1]) + 2.0 * self.margin)

        if is_svg:
            surface: Any = cairo.SVGSurface(output_pdf_path, init_w, init_h)
        else:
            surface = cairo.PDFSurface(output_pdf_path, init_w, init_h)
        cr = cairo.Context(surface)
        self._last_page_scales = []

        for out_idx, page_idx in enumerate(selected_indices):
            page = diagram.pages[page_idx]
            resolved_edges = [
                (edge, *compute_edge_polyline(edge, page)) for edge in page.edges
            ]

            offset_x, offset_y = 0.0, 0.0
            page_w, page_h = page.page_w, page.page_h
            if self.crop:
                bounds = self._compute_page_bounds(page, resolved_edges)
                if bounds is not None:
                    min_x, min_y, max_x, max_y = bounds
                    page_w = max(10.0, (max_x - min_x) + 2.0 * self.margin)
                    page_h = max(10.0, (max_y - min_y) + 2.0 * self.margin)
                    offset_x = -min_x + self.margin
                    offset_y = -min_y + self.margin

            if not is_svg:
                surface.set_size(page_w, page_h)
            page_scale = self._compute_page_font_scale(cr, page)
            self._last_page_scales.append(page_scale)
            if self._typst_engine is not None:
                self._precompile_page_math(page, page_scale=page_scale)

            cr.save()
            bg_col = self._resolve_background(page)
            if bg_col is not None:
                cr.set_source_rgba(*bg_col)
                cr.paint()
            cr.translate(offset_x, offset_y)

            # Layer 1: Swimlanes
            self._render_swimlanes(cr, page, page_scale=page_scale)
            # Layer 2: Edge strokes and arrowheads (under node cards)
            self._render_edge_paths(cr, resolved_edges)
            # Layer 3: Node cards and free text
            self._render_nodes(cr, page, page_scale=page_scale)
            # Layer 4: Edge labels (always readable on top of nodes)
            self._render_edge_labels(cr, resolved_edges, page_scale=page_scale)
            # Layer 5: Optional diagnostic overlay
            if debug_issues:
                page_issues = [
                    iss for iss in debug_issues if getattr(iss, "page", page.name) == page.name
                ]
                self._render_debug_overlay(cr, page_issues)

            cr.restore()
            if not is_svg and out_idx < len(selected_indices) - 1:
                surface.show_page()

        surface.finish()
        return True

    # ------------------------------------------------------------------
    # Bounds Calculation (for --crop)
    # ------------------------------------------------------------------

    def _compute_page_bounds(
        self,
        page: DiagramPage,
        resolved_edges: List[Tuple[CellEdge, List[Point], bool]],
    ) -> Optional[BBox]:
        xs: List[float] = []
        ys: List[float] = []
        for node in (*page.swimlanes, *page.normal_cells):
            x, y, w, h = node.bbox
            if w <= 0 and h <= 0:
                continue
            xs.extend([x, x + w])
            ys.extend([y, y + h])
        for _edge, poly, _curved in resolved_edges:
            for px, py in poly:
                xs.append(px)
                ys.append(py)
        if not xs or not ys:
            return None
        return (min(xs), min(ys), max(xs), max(ys))

    # ------------------------------------------------------------------
    # Typst Math Precompilation
    # ------------------------------------------------------------------

    def _collect_specs_from_line(
        self,
        line: str,
        font_size_pt: float,
        color_hex: str,
        specs: List[MathSpec],
    ) -> None:
        for seg in parse_rich_segments(line, inline_dollar=self.inline_dollar):
            if isinstance(seg, MathSegment):
                specs.append(
                    MathSpec(
                        latex=seg.latex,
                        font_size_pt=round(font_size_pt, 2),
                        color_hex=color_hex,
                        display=seg.display,
                    )
                )

    def _scale_secondary(
        self, page_scale: float, factor: float, cap: Optional[float] = None
    ) -> float:
        if self.font_scale_mode == "fixed":
            return page_scale
        val = 1.0 + factor * (page_scale - 1.0)
        return min(val, cap) if cap is not None else val

    def _resolve_swimlane_font_size(
        self, style: Dict[str, str], start_size: float, page_scale: float
    ) -> float:
        explicit_fs = _parse_float(style.get("fontSize"), 0.0) or None
        if explicit_fs is not None:
            return (
                explicit_fs * self.font_scale_fixed
                if self.font_scale_mode == "fixed"
                else explicit_fs
            )
        scaled = 11.5 * self._scale_secondary(page_scale, 1.0, cap=1.25)
        return min(scaled, max(8.0, start_size * 0.48))

    def _resolve_edge_label_font_size(
        self, style: Dict[str, str], page_scale: float
    ) -> float:
        explicit_fs = _parse_float(style.get("fontSize"), 0.0) or None
        if explicit_fs is not None:
            return (
                explicit_fs * self.font_scale_fixed
                if self.font_scale_mode == "fixed"
                else explicit_fs
            )
        return 9.2 * self._scale_secondary(page_scale, 0.65, cap=1.22)

    def _resolve_text_node_font_size(
        self, idx: int, explicit_fs: Optional[float], page_scale: float
    ) -> float:
        if explicit_fs is not None:
            return (
                explicit_fs * self.font_scale_fixed
                if self.font_scale_mode == "fixed"
                else explicit_fs
            )
        base = 18.0 if idx == 0 else 11.2
        return base * self._scale_secondary(page_scale, 0.6)

    def _node_padding_and_avail(
        self, shape: str, style: Dict[str, str], w: float, h: float
    ) -> Tuple[float, float, float, float, float, float]:
        global_sp = _parse_float(style.get("spacing"), 0.0)
        default_px = (
            12.0
            if shape not in ("rhombus", "ellipse", "triangle", "hexagon", "cloud")
            else max(10.0, w * 0.16)
        )
        pad_l = _parse_float(style.get("spacingLeft"), default_px) + global_sp
        pad_r = _parse_float(style.get("spacingRight"), default_px) + global_sp
        pad_t = _parse_float(style.get("spacingTop"), 7.0) + global_sp
        pad_b = _parse_float(style.get("spacingBottom"), 7.0) + global_sp
        if shape == "process":
            bar = min(w * 0.14, _parse_float(style.get("size"), 12.0))
            pad_l = max(pad_l, bar + 6.0)
            pad_r = max(pad_r, bar + 6.0)
        elif shape in ("hexagon", "trapezoid"):
            raw_sz = _parse_float(style.get("size"), 0.18)
            inset = min(0.4 * w, raw_sz * w if raw_sz <= 1.0 else raw_sz)
            pad_l = max(pad_l, inset + 4.0)
            pad_r = max(pad_r, inset + 4.0)
        elif shape == "parallelogram":
            skew = min(w * 0.2, _parse_float(style.get("size"), 20.0))
            pad_l = max(pad_l, skew + 4.0)
            pad_r = max(pad_r, skew + 4.0)
        avail_w = max(24.0, w - pad_l - pad_r)
        avail_h = max(16.0, h - pad_t - pad_b)
        return (pad_l, pad_r, pad_t, pad_b, avail_w, avail_h)

    def _compute_page_font_scale(self, cr: Any, page: DiagramPage) -> float:
        if self.font_scale_mode == "fixed":
            return self.font_scale_fixed

        candidates: List[Tuple[CellNode, str, List[str], float, float]] = []
        for node in page.normal_cells:
            shape = get_node_shape(node.style)
            if shape == "text" or "fontSize" in node.style:
                continue
            x, y, w, h = node.bbox
            if w < 70.0 or h < 40.0:
                continue
            lines = split_rich_lines(node.value)
            if not lines:
                continue
            _pl, _pr, _pt, _pb, avail_w, avail_h = self._node_padding_and_avail(
                shape, node.style, w, h
            )
            candidates.append((node, shape, lines, avail_w, avail_h))

        if not candidates:
            return 1.0

        tall_tokens = (
            r"\begin{cases}",
            r"\begin{bmatrix}",
            r"\begin{pmatrix}",
            r"\frac",
            r"\sum",
            r"\int",
        )
        max_overflow = int(len(candidates) * 0.08)
        for cand_s in (1.38, 1.32, 1.26, 1.20, 1.14, 1.08, 1.0):
            overflow_count = 0
            line_gap = 4.0 * cand_s * self.line_spacing
            for node, shape, lines, avail_w, avail_h in candidates:
                _preps, heights, extra_pads = self._build_node_line_specs(
                    cr,
                    lines,
                    shape,
                    node.style,
                    avail_w,
                    font_scale=1.0,
                    page_scale=cand_s,
                    use_typst=False,
                )
                est_heights: List[float] = []
                for rl, lh in zip(lines, heights):
                    if is_pure_display_math(rl, inline_dollar=self.inline_dollar):
                        mult = 2.3 if any(tok in rl for tok in tall_tokens) else 1.4
                        est_heights.append(lh * mult)
                    else:
                        est_heights.append(lh)
                total_h = (
                    sum(est_heights)
                    + sum(2.0 * ep for ep in extra_pads)
                    + line_gap * max(0, len(est_heights) - 1)
                )
                if total_h > avail_h * 0.86:
                    overflow_count += 1
                    if overflow_count > max_overflow:
                        break
            if overflow_count <= max_overflow:
                return cand_s
        return 1.0

    def _precompile_page_math(self, page: DiagramPage, page_scale: float = 1.0) -> None:
        assert self._typst_engine is not None
        specs: List[MathSpec] = []

        for lane in page.swimlanes:
            is_vertical = lane.style.get("horizontal", "1") == "0"
            _, _, lw, lh = lane.bbox
            start_size = min(_parse_float(lane.style.get("startSize"), 30.0), lw if is_vertical else lh)
            fsize = self._resolve_swimlane_font_size(lane.style, start_size, page_scale)
            col = parse_color_rgba(lane.style.get("fontColor"), default=(1.0, 1.0, 1.0, 1.0))
            col_hex = _rgba_to_hex(col or (1.0, 1.0, 1.0, 1.0))
            for line in split_rich_lines(lane.value):
                self._collect_specs_from_line(line, fsize, col_hex, specs)

        for node in page.normal_cells:
            shape = get_node_shape(node.style)
            lines = split_rich_lines(node.value)
            if not lines:
                continue
            explicit_fs = _parse_float(node.style.get("fontSize"), 0.0) or None
            if shape == "text":
                for idx, line in enumerate(lines):
                    fs = self._resolve_text_node_font_size(idx, explicit_fs, page_scale)
                    col_hex = _rgba_to_hex(
                        parse_color_rgba(node.style.get("fontColor"), default=None)
                        or ((0.059, 0.090, 0.165, 1.0) if idx == 0 else (0.278, 0.333, 0.412, 1.0))
                    )
                    self._collect_specs_from_line(line, fs, col_hex, specs)
            else:
                explicit_fc = parse_color_rgba(node.style.get("fontColor"), default=None)
                for idx, line in enumerate(lines):
                    is_bold = is_whole_line_bold(line)
                    fs, col_hex = self._resolve_node_line_typography(
                        idx, is_bold, explicit_fs, explicit_fc, page_scale=page_scale
                    )
                    self._collect_specs_from_line(line, fs, col_hex, specs)

        for edge in page.edges:
            if edge.value:
                fs = self._resolve_edge_label_font_size(edge.style, page_scale)
                fc = parse_color_rgba(edge.style.get("fontColor"), default=(0.118, 0.161, 0.231, 1.0))
                col_hex = _rgba_to_hex(fc or (0.118, 0.161, 0.231, 1.0))
                for line in split_rich_lines(edge.value):
                    self._collect_specs_from_line(line, fs, col_hex, specs)
            for lbl in edge.labels:
                fs = self._resolve_edge_label_font_size(lbl.style, page_scale)
                fc = parse_color_rgba(lbl.style.get("fontColor"), default=(0.118, 0.161, 0.231, 1.0))
                col_hex = _rgba_to_hex(fc or (0.118, 0.161, 0.231, 1.0))
                for line in split_rich_lines(lbl.value):
                    self._collect_specs_from_line(line, fs, col_hex, specs)

        if specs:
            self._typst_engine.compile_batch(specs)

    def _resolve_node_line_typography(
        self,
        idx: int,
        is_bold: bool,
        explicit_fs: Optional[float],
        explicit_fc: Optional[RGBA],
        page_scale: float = 1.0,
    ) -> Tuple[float, str]:
        scale = self.font_scale_fixed if self.font_scale_mode == "fixed" else page_scale
        if idx == 0 and is_bold:
            fs = (
                (explicit_fs * self.font_scale_fixed if self.font_scale_mode == "fixed" else explicit_fs)
                if explicit_fs
                else 10.5 * scale
            )
            col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#0F172A"
        elif is_bold:
            fs = (
                (explicit_fs * self.font_scale_fixed if self.font_scale_mode == "fixed" else explicit_fs)
                if explicit_fs
                else 9.6 * scale
            )
            col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#1E293B"
        else:
            fs = (
                (explicit_fs * self.font_scale_fixed if self.font_scale_mode == "fixed" else explicit_fs)
                if explicit_fs
                else 9.2 * scale
            )
            col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#334155"
        return (fs, col_hex)

    # ------------------------------------------------------------------
    # Unified Text Layout & Rendering (Pango or Typst+Pango Mixing)
    # ------------------------------------------------------------------

    def _prepare_line_layout(
        self,
        cr: Any,
        lines: Sequence[str],
        font_size_pt: float,
        weight: str,
        color_hex: str,
        italic: bool = False,
        underline: bool = False,
        strikethrough: bool = False,
        font_family: Optional[str] = None,
        align: Pango.Alignment = Pango.Alignment.LEFT,
        width_pt: Optional[float] = None,
        hanging_indent_pt: float = 0.0,
        use_typst: bool = True,
    ) -> _PreparedLayout:
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(
            _build_font_description(
                font_family or self.font_family, weight, italic, font_size_pt
            )
        )
        layout.set_alignment(align)
        if width_pt is not None:
            layout.set_width(int(max(10.0, width_pt) * Pango.SCALE))
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        if hanging_indent_pt > 0.0 and align == Pango.Alignment.LEFT:
            layout.set_indent(-int(round(hanging_indent_pt * Pango.SCALE)))

        typst_compiled_seq: List[Optional[CompiledMath]] = []
        markup_parts: List[str] = []

        for line_idx, line in enumerate(lines):
            if line_idx > 0:
                markup_parts.append("\n")
            if self._typst_engine is None or not use_typst:
                markup_parts.append(
                    latex_to_pango_markup(
                        line,
                        math_font=self.pango_math_font,
                        inline_dollar=self.inline_dollar,
                        code_font=self.code_font,
                    )
                )
            else:
                for seg in parse_rich_segments(line, inline_dollar=self.inline_dollar):
                    if isinstance(seg, MathSegment):
                        spec = MathSpec(
                            latex=seg.latex,
                            font_size_pt=round(font_size_pt, 2),
                            color_hex=color_hex,
                            display=seg.display,
                        )
                        cm = self._typst_engine.get(spec)
                        if cm is not None:
                            markup_parts.append("\uFFFC")
                            typst_compiled_seq.append(cm)
                        else:
                            markup_parts.append(
                                latex_to_pango_markup(
                                    f"\\({seg.latex}\\)",
                                    math_font=self.pango_math_font,
                                    inline_dollar=False,
                                    code_font=self.code_font,
                                )
                            )
                    else:
                        markup_parts.append(
                            sanitize_html_text(seg.content, code_font=self.code_font)
                        )

        inner_markup = "".join(markup_parts)
        if underline:
            inner_markup = f"<u>{inner_markup}</u>"
        if strikethrough:
            inner_markup = f"<s>{inner_markup}</s>"
        full_markup = f"<span foreground='{html.escape(color_hex, quote=True)}'>{inner_markup}</span>"

        typst_shapes: List[Tuple[int, CompiledMath]] = []
        try:
            ok, attr_list, plain_text, _accel = Pango.parse_markup(full_markup, -1, "\x00")
            if not ok:
                raise RuntimeError("Pango.parse_markup returned False")
            if typst_compiled_seq:
                seq_idx = 0
                byte_pos = 0
                for ch in plain_text:
                    ch_bytes = len(ch.encode("utf-8"))
                    if ch == "\uFFFC" and seq_idx < len(typst_compiled_seq):
                        cm = typst_compiled_seq[seq_idx]
                        seq_idx += 1
                        if cm is not None:
                            rect = Pango.Rectangle()
                            rect.x = 0
                            rect.y = -int(round(cm.ascent_pt * Pango.SCALE))
                            rect.width = int(round(cm.width_pt * Pango.SCALE))
                            rect.height = int(round(cm.height_pt * Pango.SCALE))
                            shape_attr = Pango.attr_shape_new(rect, rect)
                            shape_attr.start_index = byte_pos
                            shape_attr.end_index = byte_pos + ch_bytes
                            attr_list.insert(shape_attr)
                            typst_shapes.append((byte_pos, cm))
                    byte_pos += ch_bytes
            layout.set_text(plain_text, -1)
            layout.set_attributes(attr_list)
        except Exception as exc:
            if self.strict:
                raise MathRenderError(
                    f"Pango markup parse failed for {list(lines)!r}: {exc}"
                ) from exc
            print(
                f"Warning: Pango markup failed for {list(lines)!r} ({exc}); falling back to plain text.",
                file=sys.stderr,
            )
            plain = re.sub(r"<[^>]+>", "", inner_markup).replace("\uFFFC", "")
            layout.set_text(plain, -1)
            typst_shapes = []

        _, log_rect = layout.get_pixel_extents()
        return _PreparedLayout(
            layout=layout,
            width=float(log_rect.width),
            height=float(log_rect.height),
            typst_shapes=typst_shapes,
        )

    def _show_prepared_layout(self, cr: Any, prep: _PreparedLayout, x: float, y: float) -> None:
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, prep.layout)

        if not prep.typst_shapes or self._typst_engine is None:
            return

        # Collect per-line byte ranges and exact baselines for multi-line wrapped layouts
        line_baselines: List[Tuple[int, int, float]] = []
        it = prep.layout.get_iter()
        while True:
            line = it.get_line_readonly()
            baseline_pt = it.get_baseline() / Pango.SCALE
            line_baselines.append((line.start_index, line.start_index + line.length, baseline_pt))
            if not it.next_line():
                break

        for byte_pos, cm in prep.typst_shapes:
            pos = prep.layout.index_to_pos(byte_pos)
            sx = x + pos.x / Pango.SCALE
            baseline_pt = line_baselines[0][2] if line_baselines else 0.0
            for ls, le, bl in line_baselines:
                if ls <= byte_pos < le:
                    baseline_pt = bl
                    break
            sy = y + baseline_pt - cm.ascent_pt
            self._typst_engine.render_svg(cr, cm, sx, sy)

    # ------------------------------------------------------------------
    # Layer 1: Swimlanes (Horizontal & Vertical)
    # ------------------------------------------------------------------

    def _render_swimlanes(self, cr: Any, page: DiagramPage, page_scale: float = 1.0) -> None:
        for node in page.swimlanes:
            x, y, w, h = node.bbox
            style = node.style
            is_vertical = style.get("horizontal", "1") == "0"
            opacity = _parse_opacity(style, "opacity", 1.0)
            fill_col = parse_color_rgba(
                style.get("swimlaneFillColor", style.get("fillColor", "#F8FAFC")),
                default=None,
            )
            grad_col = parse_color_rgba(style.get("gradientColor"), default=None)
            grad_dir = style.get("gradientDirection", "south")
            head_col = parse_color_rgba(
                style.get("swimlaneHeadColor", "#1E293B"),
                default=None,
            )
            stroke_col = parse_color_rgba(style.get("strokeColor", "#64748B"), default=None)
            stroke_w = _parse_float(style.get("strokeWidth"), 1.5)
            start_size = min(_parse_float(style.get("startSize"), 30.0), w if is_vertical else h)

            draw_rounded_rect(cr, x, y, w, h, 8.0)
            if fill_col is not None:
                _apply_fill_source(cr, fill_col, grad_col, grad_dir, x, y, w, h, opacity)
                cr.fill_preserve()
            if stroke_col is not None:
                _set_source_rgba_alpha(cr, stroke_col, opacity)
                cr.set_line_width(stroke_w)
                if style.get("dashed") == "1":
                    cr.set_dash(_dash_pattern(style, [6.0, 4.0]))
                cr.stroke()
                cr.set_dash([])

            # Clip header fill to swimlane outer rounded boundary so bottom corners stay sharp
            if head_col is not None:
                cr.save()
                draw_rounded_rect(cr, x, y, w, h, 8.0)
                cr.clip()
                if is_vertical:
                    cr.rectangle(x, y, start_size, h)
                else:
                    cr.rectangle(x, y, w, start_size)
                _set_source_rgba_alpha(cr, head_col, opacity)
                cr.fill()
                cr.restore()

            lines = split_rich_lines(node.value)
            if not lines:
                continue
            fsize = self._resolve_swimlane_font_size(style, start_size, page_scale)
            font_col = parse_color_rgba(style.get("fontColor"), default=(1.0, 1.0, 1.0, 1.0))
            col_hex = _rgba_to_hex(font_col or (1.0, 1.0, 1.0, 1.0))
            fstyle = int(_parse_float(style.get("fontStyle"), 1.0))
            prep = self._prepare_line_layout(
                cr,
                lines,
                font_size_pt=fsize,
                weight="Bold",
                color_hex=col_hex,
                italic=bool(fstyle & 2),
                underline=bool(fstyle & 4),
                strikethrough=bool(fstyle & 8),
                font_family=self._resolve_element_font(style, is_heading=True),
            )

            if is_vertical:
                cr.save()
                cr.translate(x + start_size / 2.0, y + h / 2.0)
                cr.rotate(-math.pi / 2.0)
                self._show_prepared_layout(cr, prep, -prep.width / 2.0, -prep.height / 2.0)
                cr.restore()
            else:
                tx = x + 14.0
                ty = y + (start_size - prep.height) / 2.0
                self._show_prepared_layout(cr, prep, tx, ty)

    # ------------------------------------------------------------------
    # Layer 2: Edge Strokes & Arrowheads
    # ------------------------------------------------------------------

    def _trace_segment_with_jumps(
        self,
        cr: Any,
        p0: Point,
        p1: Point,
        cross_pts: List[Point],
        jump_mode: str,
        move_start: bool,
        jump_r: float = 5.5,
    ) -> None:
        if move_start:
            cr.move_to(p0[0], p0[1])
        if not cross_pts or jump_mode not in ("arc", "gap"):
            cr.line_to(p1[0], p1[1])
            return
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        slen = math.hypot(dx, dy)
        if slen <= 2.0 * jump_r + 1.0:
            cr.line_to(p1[0], p1[1])
            return
        ux, uy = dx / slen, dy / slen
        nx, ny = -uy, ux
        # Sort crossings strictly along segment direction
        ordered: List[Tuple[float, Point]] = []
        for cp in cross_pts:
            proj = (cp[0] - p0[0]) * ux + (cp[1] - p0[1]) * uy
            if jump_r + 1.0 < proj < slen - jump_r - 1.0:
                ordered.append((proj, (p0[0] + proj * ux, p0[1] + proj * uy)))
        ordered.sort(key=lambda item: item[0])
        if not ordered:
            cr.line_to(p1[0], p1[1])
            return

        last_proj = 0.0
        for proj, mid in ordered:
            if proj - jump_r <= last_proj + 0.5:
                continue
            pre = (mid[0] - jump_r * ux, mid[1] - jump_r * uy)
            post = (mid[0] + jump_r * ux, mid[1] + jump_r * uy)
            cr.line_to(pre[0], pre[1])
            if jump_mode == "arc":
                # Smooth semicircular bridge using two Bezier quarters
                top_c1 = (pre[0] + jump_r * 0.55 * nx, pre[1] + jump_r * 0.55 * ny)
                top = (mid[0] + jump_r * nx, mid[1] + jump_r * ny)
                top_c2 = (top[0] - jump_r * 0.55 * ux, top[1] - jump_r * 0.55 * uy)
                top_c3 = (top[0] + jump_r * 0.55 * ux, top[1] + jump_r * 0.55 * uy)
                top_c4 = (post[0] + jump_r * 0.55 * nx, post[1] + jump_r * 0.55 * ny)
                cr.curve_to(top_c1[0], top_c1[1], top_c2[0], top_c2[1], top[0], top[1])
                cr.curve_to(top_c3[0], top_c3[1], top_c4[0], top_c4[1], post[0], post[1])
            else:
                cr.move_to(post[0], post[1])
            last_proj = proj + jump_r
        cr.line_to(p1[0], p1[1])

    def _trace_orthogonal_path(
        self,
        cr: Any,
        pts: List[Point],
        rounded_r: float,
        seg_jumps: Dict[int, List[Point]],
        jump_mode: str,
    ) -> None:
        n = len(pts)
        if n < 2:
            return
        if rounded_r <= 0.5 or n == 2:
            for si in range(n - 1):
                self._trace_segment_with_jumps(
                    cr, pts[si], pts[si + 1], seg_jumps.get(si, []), jump_mode, move_start=(si == 0)
                )
            return

        # Precompute corner pullback lengths
        pull: List[float] = [0.0] * n
        for i in range(1, n - 1):
            len_prev = math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
            len_next = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            pull[i] = min(rounded_r, len_prev * 0.45, len_next * 0.45)

        cur_start = pts[0]
        for si in range(n - 1):
            a, b = pts[si], pts[si + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            slen = math.hypot(dx, dy)
            if slen <= 1e-3:
                continue
            ux, uy = dx / slen, dy / slen
            seg_end = (b[0] - pull[si + 1] * ux, b[1] - pull[si + 1] * uy) if si + 1 < n - 1 else b
            self._trace_segment_with_jumps(
                cr, cur_start, seg_end, seg_jumps.get(si, []), jump_mode, move_start=(si == 0)
            )
            if si + 1 < n - 1 and pull[si + 1] > 0.5:
                nxt = pts[si + 2]
                ndx, ndy = nxt[0] - b[0], nxt[1] - b[1]
                nlen = math.hypot(ndx, ndy)
                if nlen > 1e-3:
                    nux, nuy = ndx / nlen, ndy / nlen
                    q_end = (b[0] + pull[si + 1] * nux, b[1] + pull[si + 1] * nuy)
                    c1 = (seg_end[0] + (2.0 / 3.0) * (b[0] - seg_end[0]), seg_end[1] + (2.0 / 3.0) * (b[1] - seg_end[1]))
                    c2 = (q_end[0] + (2.0 / 3.0) * (b[0] - q_end[0]), q_end[1] + (2.0 / 3.0) * (b[1] - q_end[1]))
                    cr.curve_to(c1[0], c1[1], c2[0], c2[1], q_end[0], q_end[1])
                    cur_start = q_end
                    continue
            cur_start = seg_end

    def _render_edge_paths(
        self,
        cr: Any,
        resolved_edges: List[Tuple[CellEdge, List[Point], bool]],
    ) -> None:
        jump_map = find_edge_crossings_for_jumps(resolved_edges)
        for edge_idx, (edge, poly, is_curved) in enumerate(resolved_edges):
            if len(poly) < 2:
                continue
            style = edge.style
            stroke_col = parse_color_rgba(style.get("strokeColor", "#334155"), default=None)
            stroke_w = _parse_float(style.get("strokeWidth"), 2.0)
            opacity = _parse_opacity(style, "opacity", 1.0) * _parse_opacity(
                style, "strokeOpacity", 1.0
            )
            end_arrow = style.get("endArrow", "classic")
            end_fill = style.get("endFill", "1") != "0"
            start_arrow = style.get("startArrow", "none")
            start_fill = style.get("startFill", "1") != "0"

            start_ret = _arrow_retract(start_arrow, start_fill, stroke_w)
            end_ret = _arrow_retract(end_arrow, end_fill, stroke_w)

            effective_jump = (
                self.jump_style
                if self.jump_style is not None
                else style.get("jumpStyle", "none")
            ).lower()
            seg_jumps: Dict[int, List[Point]] = {}
            if effective_jump in ("arc", "gap") and edge_idx in jump_map:
                for sj, cpt in jump_map[edge_idx]:
                    seg_jumps.setdefault(sj, []).append(cpt)

            cr.new_path()
            if is_curved and len(poly) >= 2:
                segs = compute_bezier_controls(poly)
                end_from = segs[-1][2] if math.hypot(segs[-1][3][0] - segs[-1][2][0], segs[-1][3][1] - segs[-1][2][1]) > 1e-2 else segs[-1][0]
                end_tip = segs[-1][3]
                start_from = segs[0][1] if math.hypot(segs[0][1][0] - segs[0][0][0], segs[0][1][1] - segs[0][0][1]) > 1e-2 else segs[0][3]
                start_tip = segs[0][0]

                draw_segs = list(segs)
                if start_ret > 0.0:
                    p0, c1, c2, p3 = draw_segs[0]
                    dx, dy = start_from[0] - p0[0], start_from[1] - p0[1]
                    slen = math.hypot(dx, dy)
                    if slen > start_ret + 0.5:
                        p0_new = (p0[0] + dx * (start_ret / slen), p0[1] + dy * (start_ret / slen))
                        draw_segs[0] = (p0_new, c1, c2, p3)
                if end_ret > 0.0:
                    p0, c1, c2, p3 = draw_segs[-1]
                    dx, dy = end_from[0] - p3[0], end_from[1] - p3[1]
                    slen = math.hypot(dx, dy)
                    if slen > end_ret + 0.5:
                        p3_new = (p3[0] + dx * (end_ret / slen), p3[1] + dy * (end_ret / slen))
                        draw_segs[-1] = (p0, c1, c2, p3_new)

                cr.move_to(draw_segs[0][0][0], draw_segs[0][0][1])
                for _p0, c1, c2, p3 in draw_segs:
                    cr.curve_to(c1[0], c1[1], c2[0], c2[1], p3[0], p3[1])
            else:
                draw_poly = _retract_polyline(poly, start_ret, end_ret)
                rounded_r = (
                    _parse_float(style.get("arcSize"), 10.0)
                    if style.get("rounded") == "1"
                    else 0.0
                )
                self._trace_orthogonal_path(cr, draw_poly, rounded_r, seg_jumps, effective_jump)
                end_from, end_tip = poly[-2], poly[-1]
                start_from, start_tip = poly[1], poly[0]

            if stroke_col is not None:
                _set_source_rgba_alpha(cr, stroke_col, opacity)
                cr.set_line_width(stroke_w)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                if style.get("dashed") == "1":
                    cr.set_dash(_dash_pattern(style, [6.0, 4.0]))
                cr.stroke()
                cr.set_dash([])

                draw_arrowhead(
                    cr, end_from, end_tip, stroke_col, opacity, end_arrow, end_fill, stroke_w
                )
                draw_arrowhead(
                    cr, start_from, start_tip, stroke_col, opacity, start_arrow, start_fill, stroke_w
                )

    # ------------------------------------------------------------------
    # Layer 3: Nodes
    # ------------------------------------------------------------------

    def _render_nodes(self, cr: Any, page: DiagramPage, page_scale: float = 1.0) -> None:
        for node in page.normal_cells:
            x, y, w, h = node.bbox
            if w <= 0 and h <= 0:
                continue
            style = node.style
            shape = get_node_shape(style)
            rotation_deg = _parse_float(style.get("rotation"), 0.0)
            opacity = _parse_opacity(style, "opacity", 1.0)

            cr.save()
            if abs(rotation_deg) > 1e-3:
                cx, cy = x + w / 2.0, y + h / 2.0
                cr.translate(cx, cy)
                cr.rotate(math.radians(rotation_deg))
                cr.translate(-cx, -cy)

            if shape == "text":
                self._render_text_node(cr, node, x, y, w, h, page_scale=page_scale)
                cr.restore()
                continue

            fill_col = parse_color_rgba(style.get("fillColor", "#FFFFFF"), default=None)
            grad_col = parse_color_rgba(style.get("gradientColor"), default=None)
            grad_dir = style.get("gradientDirection", "south")
            stroke_col = parse_color_rgba(style.get("strokeColor", "#2563EB"), default=None)
            stroke_w = _parse_float(style.get("strokeWidth"), 1.5)
            fill_alpha = opacity * _parse_opacity(style, "fillOpacity", 1.0)
            stroke_alpha = opacity * _parse_opacity(style, "strokeOpacity", 1.0)

            # Pure-vector multi-layer soft drop shadow (skip only when shadow=0 explicitly)
            if style.get("shadow", "1") != "0" and fill_col is not None:
                _draw_soft_shadow(cr, shape, x, y, w, h, style, opacity)

            _trace_shape(cr, shape, x, y, w, h, style)
            if fill_col is not None:
                _apply_fill_source(cr, fill_col, grad_col, grad_dir, x, y, w, h, fill_alpha)
                cr.fill_preserve()
            if stroke_col is not None:
                _set_source_rgba_alpha(cr, stroke_col, stroke_alpha)
                cr.set_line_width(stroke_w)
                if style.get("dashed") == "1":
                    cr.set_dash(_dash_pattern(style, [5.0, 3.5]))
                cr.stroke()
                cr.set_dash([])

            # Inner front rim line for cylinder shape
            if shape == "cylinder" and stroke_col is not None:
                cap_h = min(h * 0.22, _parse_float(style.get("size"), 14.0))
                rx = max(w / 2.0, 1e-3)
                ry = max(cap_h / 2.0, 1e-3)
                cr.save()
                cr.new_path()
                cr.translate(x + w / 2.0, y + ry)
                cr.scale(rx, ry)
                cr.arc(0.0, 0.0, 1.0, 0.0, math.pi)
                cr.restore()
                _set_source_rgba_alpha(cr, stroke_col, stroke_alpha)
                cr.set_line_width(stroke_w)
                cr.stroke()

            # Inner side bars for process shape
            if shape == "process" and stroke_col is not None:
                bar = min(w * 0.14, _parse_float(style.get("size"), 12.0))
                cr.new_path()
                cr.move_to(x + bar, y)
                cr.line_to(x + bar, y + h)
                cr.move_to(x + w - bar, y)
                cr.line_to(x + w - bar, y + h)
                _set_source_rgba_alpha(cr, stroke_col, stroke_alpha)
                cr.set_line_width(stroke_w)
                cr.stroke()

            # Folded corner flap for note shape
            if shape == "note":
                fold = min(w * 0.28, h * 0.35, _parse_float(style.get("size"), 16.0))
                cr.new_path()
                cr.move_to(x + w - fold, y)
                cr.line_to(x + w - fold, y + fold)
                cr.line_to(x + w, y + fold)
                cr.close_path()
                cr.set_source_rgba(0.06, 0.09, 0.16, 0.08 * opacity)
                cr.fill_preserve()
                if stroke_col is not None:
                    _set_source_rgba_alpha(cr, stroke_col, stroke_alpha)
                    cr.set_line_width(stroke_w)
                    cr.stroke()

            self._render_node_text(cr, node, shape, x, y, w, h, page_scale=page_scale)
            cr.restore()

    def _render_text_node(
        self,
        cr: Any,
        node: CellNode,
        x: float,
        y: float,
        w: float,
        h: float,
        page_scale: float = 1.0,
    ) -> None:
        lines = split_rich_lines(node.value)
        if not lines:
            return
        style = node.style
        align_name = style.get("align", "center").lower()
        align = {
            "left": Pango.Alignment.LEFT,
            "right": Pango.Alignment.RIGHT,
        }.get(align_name, Pango.Alignment.CENTER)
        explicit_fs = _parse_float(style.get("fontSize"), 0.0) or None
        explicit_fc = parse_color_rgba(style.get("fontColor"), default=None)
        fstyle = int(_parse_float(style.get("fontStyle"), 0.0))

        def build_preps(shrink: float) -> List[_PreparedLayout]:
            out: List[_PreparedLayout] = []
            for idx, line in enumerate(lines):
                fs = self._resolve_text_node_font_size(idx, explicit_fs, page_scale) * shrink
                if idx == 0:
                    weight = (
                        "Bold"
                        if (explicit_fs is None or fstyle & 1 or "<b>" in line.lower())
                        else "Regular"
                    )
                    col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#0F172A"
                else:
                    weight = "Bold" if (fstyle & 1) else "Regular"
                    col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#475569"
                out.append(
                    self._prepare_line_layout(
                        cr,
                        [line],
                        font_size_pt=fs,
                        weight=weight,
                        color_hex=col_hex,
                        italic=bool(fstyle & 2),
                        underline=bool(fstyle & 4),
                        strikethrough=bool(fstyle & 8),
                        font_family=self._resolve_element_font(style, is_heading=(idx == 0)),
                        align=align,
                        width_pt=w,
                    )
                )
            return out

        gap = 4.0 * page_scale * self.line_spacing
        preps = build_preps(1.0)
        total_h = sum(p.height for p in preps) + gap * max(0, len(preps) - 1)
        if h > 0 and total_h > h + 2.0:
            shrink = max(0.78, h / total_h)
            gap = max(1.5 * min(1.0, self.line_spacing), gap * shrink)
            preps = build_preps(shrink)
            total_h = sum(p.height for p in preps) + gap * max(0, len(preps) - 1)
        valign = style.get("verticalAlign", "middle").lower()
        if valign == "top":
            curr_y = y + 4.0
        elif valign == "bottom":
            curr_y = y + max(4.0, h - total_h - 4.0)
        else:
            curr_y = y + max(4.0, (h - total_h) / 2.0)

        for p in preps:
            self._show_prepared_layout(cr, p, x, curr_y)
            curr_y += p.height + gap

    def _measure_bullet_indent(
        self,
        cr: Any,
        plain_prefix: str,
        font_size_pt: float,
        weight: str,
        italic: bool,
        font_family: str,
    ) -> float:
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(
            _build_font_description(font_family, weight, italic, font_size_pt)
        )
        layout.set_text(plain_prefix, -1)
        _, lr = layout.get_pixel_extents()
        return float(lr.width)

    def _build_node_line_specs(
        self,
        cr: Any,
        raw_lines: List[str],
        shape: str,
        style: Dict[str, str],
        avail_w: float,
        font_scale: float,
        page_scale: float = 1.0,
        use_typst: bool = True,
    ) -> Tuple[List[_PreparedLayout], List[float], List[float]]:
        align_name = style.get("align", "center").lower()
        base_align = {
            "left": Pango.Alignment.LEFT,
            "right": Pango.Alignment.RIGHT,
        }.get(align_name, Pango.Alignment.CENTER)

        explicit_fs = _parse_float(style.get("fontSize"), 0.0) or None
        explicit_fc = parse_color_rgba(style.get("fontColor"), default=None)
        fstyle = int(_parse_float(style.get("fontStyle"), 0.0))
        italic = bool(fstyle & 2)
        underline = bool(fstyle & 4)
        strikethrough = bool(fstyle & 8)
        bullet_re = re.compile(r"^(\s*(?:[•▪▸◦‣\-–*]\s+|\d+[.)、]\s+))")

        preps: List[_PreparedLayout] = []
        heights: List[float] = []
        extra_pads: List[float] = []
        for idx, rl in enumerate(raw_lines):
            pure_display = is_pure_display_math(rl, inline_dollar=self.inline_dollar)
            whole_bold = bool(fstyle & 1) or is_whole_line_bold(rl)
            fs, col_hex = self._resolve_node_line_typography(
                idx, whole_bold, explicit_fs, explicit_fc, page_scale=page_scale
            )
            fs *= font_scale
            weight = "Bold" if whole_bold else "Regular"
            line_align = Pango.Alignment.CENTER if pure_display else base_align
            line_font = self._resolve_element_font(
                style, is_heading=(idx == 0 and whole_bold)
            )

            hang_pt = 0.0
            if line_align == Pango.Alignment.LEFT and not pure_display:
                plain_start = re.sub(r"<[^>]+>", "", rl)
                bm = bullet_re.match(plain_start)
                if bm:
                    hang_pt = self._measure_bullet_indent(
                        cr, bm.group(1), fs, weight, italic, line_font
                    )
                    hang_pt = min(hang_pt, avail_w * 0.28)

            prep = self._prepare_line_layout(
                cr,
                [rl],
                font_size_pt=fs,
                weight=weight,
                color_hex=col_hex,
                italic=italic,
                underline=underline,
                strikethrough=strikethrough,
                font_family=line_font,
                align=line_align,
                width_pt=avail_w,
                hanging_indent_pt=hang_pt,
                use_typst=use_typst,
            )
            preps.append(prep)
            heights.append(max(11.0 * font_scale, prep.height))
            extra_pads.append(2.0 if pure_display else 0.0)
        return (preps, heights, extra_pads)

    def _render_node_text(
        self,
        cr: Any,
        node: CellNode,
        shape: str,
        x: float,
        y: float,
        w: float,
        h: float,
        page_scale: float = 1.0,
    ) -> None:
        raw_lines = split_rich_lines(node.value)
        if not raw_lines:
            return
        style = node.style
        valign = style.get("verticalAlign", "middle").lower()

        pad_l, _pad_r, pad_t, pad_b, avail_w, avail_h = self._node_padding_and_avail(
            shape, style, w, h
        )
        line_gap = 4.0 * page_scale * self.line_spacing

        preps, heights, extra_pads = self._build_node_line_specs(
            cr, raw_lines, shape, style, avail_w, font_scale=1.0, page_scale=page_scale
        )
        total_text_h = (
            sum(heights)
            + sum(2.0 * ep for ep in extra_pads)
            + line_gap * max(0, len(heights) - 1)
        )

        # Anti-overflow: first tighten line spacing, then gently scale font down to 0.72x.
        if total_text_h > avail_h + 2.0:
            if len(heights) > 1:
                excess = total_text_h - avail_h
                line_gap = max(1.5 * min(1.0, self.line_spacing), line_gap - excess / (len(heights) - 1))
                total_text_h = (
                    sum(heights)
                    + sum(2.0 * ep for ep in extra_pads)
                    + line_gap * max(0, len(heights) - 1)
                )
            if total_text_h > avail_h + 2.0:
                local_scale = max(0.72, avail_h / total_text_h)
                preps, heights, extra_pads = self._build_node_line_specs(
                    cr,
                    raw_lines,
                    shape,
                    style,
                    avail_w,
                    font_scale=local_scale,
                    page_scale=page_scale,
                )
                total_text_h = (
                    sum(heights)
                    + sum(2.0 * ep for ep in extra_pads)
                    + line_gap * max(0, len(heights) - 1)
                )
                # Second pass in case re-wrapping kept total height above avail_h
                if total_text_h > avail_h + 2.0 and local_scale > 0.72:
                    local_scale = max(0.72, local_scale * (avail_h / total_text_h))
                    preps, heights, extra_pads = self._build_node_line_specs(
                        cr,
                        raw_lines,
                        shape,
                        style,
                        avail_w,
                        font_scale=local_scale,
                        page_scale=page_scale,
                    )
                    total_text_h = (
                        sum(heights)
                        + sum(2.0 * ep for ep in extra_pads)
                        + line_gap * max(0, len(heights) - 1)
                    )

        if valign == "top":
            curr_y = y + pad_t
        elif valign == "bottom":
            curr_y = y + max(pad_t, h - pad_b - total_text_h)
        else:
            curr_y = y + max(pad_t, (h - total_text_h) / 2.0)

        for p, lh, ep in zip(preps, heights, extra_pads):
            curr_y += ep
            if curr_y + lh > y + h + 4.0 and shape != "rhombus":
                break
            self._show_prepared_layout(cr, p, x + pad_l, curr_y)
            curr_y += lh + ep + line_gap

    # ------------------------------------------------------------------
    # Layer 4: Edge Labels (Inline & Attached edgeLabel Children)
    # ------------------------------------------------------------------

    def _render_edge_labels(
        self,
        cr: Any,
        resolved_edges: List[Tuple[CellEdge, List[Point], bool]],
        page_scale: float = 1.0,
    ) -> None:
        for edge, poly, _is_curved in resolved_edges:
            if len(poly) < 2:
                continue
            stroke_col = parse_color_rgba(edge.style.get("strokeColor", "#334155"), default=None)
            opacity = _parse_opacity(edge.style, "opacity", 1.0)

            if edge.value:
                self._draw_label_pill(
                    cr, edge.value, edge.style, stroke_col, poly, None, opacity, page_scale=page_scale
                )

            for lbl in edge.labels:
                if lbl.value:
                    lbl_stroke = parse_color_rgba(
                        lbl.style.get("labelBorderColor"), default=stroke_col
                    )
                    self._draw_label_pill(
                        cr, lbl.value, lbl.style, lbl_stroke, poly, lbl, opacity, page_scale=page_scale
                    )

    def _draw_label_pill(
        self,
        cr: Any,
        value: str,
        style: Dict[str, str],
        border_col: Optional[RGBA],
        poly: List[Point],
        label_node: Optional[CellNode],
        opacity: float,
        page_scale: float = 1.0,
    ) -> None:
        lines = split_rich_lines(value)
        if not lines:
            return
        fs = self._resolve_edge_label_font_size(style, page_scale)
        fc = parse_color_rgba(style.get("fontColor"), default=(0.118, 0.161, 0.231, 1.0))
        col_hex = _rgba_to_hex(fc or (0.118, 0.161, 0.231, 1.0))
        fstyle = int(_parse_float(style.get("fontStyle"), 1.0))
        prep = self._prepare_line_layout(
            cr,
            lines,
            font_size_pt=fs,
            weight="Bold",
            color_hex=col_hex,
            italic=bool(fstyle & 2),
            underline=bool(fstyle & 4),
            strikethrough=bool(fstyle & 8),
            font_family=self._resolve_element_font(style, is_heading=False),
            align=Pango.Alignment.CENTER,
        )

        mid_pt = compute_edge_label_anchor(poly, label_node=label_node)
        pad_x, pad_y = 6.0, 2.5
        pill_w = prep.width + pad_x * 2.0
        pill_h = prep.height + pad_y * 2.0
        pill_x = mid_pt[0] - pill_w / 2.0
        pill_y = mid_pt[1] - pill_h / 2.0

        bg_col = parse_color_rgba(
            style.get("labelBackgroundColor", "#FFFFFF"),
            default=(1.0, 1.0, 1.0, 1.0),
        )
        draw_rounded_rect(cr, pill_x, pill_y, pill_w, pill_h, 4.0)
        if bg_col is not None:
            _set_source_rgba_alpha(cr, bg_col, opacity)
            cr.fill_preserve()
        if border_col is not None:
            cr.set_source_rgba(border_col[0], border_col[1], border_col[2], 0.45 * opacity)
        else:
            cr.set_source_rgba(0.75, 0.82, 0.90, opacity)
        cr.set_line_width(1.0)
        cr.stroke()

        self._show_prepared_layout(cr, prep, pill_x + pad_x, pill_y + pad_y)

    # ------------------------------------------------------------------
    # Layer 5: Debug Overlay
    # ------------------------------------------------------------------

    def _render_debug_overlay(self, cr: Any, issues: Sequence[Any]) -> None:
        for iss in issues:
            bbox = getattr(iss, "bbox", None)
            pt = getattr(iss, "point", None)
            if bbox is not None:
                x, y, w, h = bbox
                cr.save()
                cr.rectangle(x, y, w, h)
                cr.set_source_rgba(0.93, 0.15, 0.15, 0.16)
                cr.fill_preserve()
                cr.set_source_rgba(0.86, 0.10, 0.10, 0.90)
                cr.set_line_width(1.5)
                cr.set_dash([4.0, 3.0])
                cr.stroke()
                cr.restore()
            if pt is not None:
                px, py = pt
                cr.save()
                cr.arc(px, py, 7.0, 0.0, 2.0 * math.pi)
                cr.set_source_rgba(0.93, 0.15, 0.15, 0.28)
                cr.fill_preserve()
                cr.set_source_rgba(0.86, 0.10, 0.10, 0.95)
                cr.set_line_width(2.0)
                cr.stroke()
                cr.restore()
