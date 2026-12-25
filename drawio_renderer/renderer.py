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
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
from .math_pango import (  # noqa: E402
    MathSegment,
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

    if shape == "rounded":
        if "arcSize" in style:
            arc_pct = _parse_float(style.get("arcSize"), 8.0)
            r = min(w, h) * (arc_pct / 100.0)
            # Keep sensible visual cap for Draw.io's percentage arcSize
            r = min(r, 24.0)
        else:
            r = 7.0
        draw_rounded_rect(cr, x, y, w, h, r)
        return

    # Plain rectangle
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


class DrawioPdfRenderer:
    """High-fidelity vector PDF renderer for Draw.io diagrams."""

    def __init__(
        self,
        font_family: str = "Noto Sans CJK SC",
        math_font: Optional[str] = None,
        math_backend: str = "auto",
        strict: bool = False,
        crop: bool = False,
        margin: float = 16.0,
        inline_dollar: bool = False,
    ):
        if math_backend not in ("auto", "typst", "pango"):
            raise ValueError(
                f"Invalid math_backend {math_backend!r}; expected 'auto', 'typst', or 'pango'"
            )
        self.font_family = font_family
        self.math_font = math_font
        self.pango_math_font = math_font or "DejaVu Serif"
        self.strict = strict
        self.crop = crop
        self.margin = float(margin)
        self.inline_dollar = inline_dollar

        self._check_primary_font(font_family)

        if math_backend == "typst":
            self._typst_engine: Optional[TypstMathEngine] = TypstMathEngine(
                math_font=math_font, strict=strict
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
                self._typst_engine = TypstMathEngine(math_font=math_font, strict=strict)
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
            if font_family.lower() not in names:
                print(
                    f"Warning: Primary font '{font_family}' was not found in fontconfig; "
                    f"Pango will use a fallback font.",
                    file=sys.stderr,
                )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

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

        first_page = diagram.pages[selected_indices[0]]
        surface = cairo.PDFSurface(output_pdf_path, first_page.page_w, first_page.page_h)
        cr = cairo.Context(surface)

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

            surface.set_size(page_w, page_h)
            if self._typst_engine is not None:
                self._precompile_page_math(page)

            cr.save()
            # Clean off-white canvas
            cr.set_source_rgb(0.992, 0.994, 0.998)
            cr.paint()
            cr.translate(offset_x, offset_y)

            # Layer 1: Swimlanes
            self._render_swimlanes(cr, page)
            # Layer 2: Edge strokes and arrowheads (under node cards)
            self._render_edge_paths(cr, resolved_edges)
            # Layer 3: Node cards and free text
            self._render_nodes(cr, page)
            # Layer 4: Edge labels (always readable on top of nodes)
            self._render_edge_labels(cr, resolved_edges)
            # Layer 5: Optional diagnostic overlay
            if debug_issues:
                page_issues = [
                    iss for iss in debug_issues if getattr(iss, "page", page.name) == page.name
                ]
                self._render_debug_overlay(cr, page_issues)

            cr.restore()
            if out_idx < len(selected_indices) - 1:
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

    def _precompile_page_math(self, page: DiagramPage) -> None:
        assert self._typst_engine is not None
        specs: List[MathSpec] = []

        for lane in page.swimlanes:
            fsize = _parse_float(lane.style.get("fontSize"), 11.0)
            col = parse_color_rgba(lane.style.get("fontColor"), default=(1.0, 1.0, 1.0, 1.0))
            col_hex = _rgba_to_hex(col or (1.0, 1.0, 1.0, 1.0))
            for line in split_rich_lines(lane.value):
                self._collect_specs_from_line(line, fsize, col_hex, specs)

        for node in page.normal_cells:
            shape = get_node_shape(node.style)
            lines = split_rich_lines(node.value)
            if not lines:
                continue
            if shape == "text":
                base_fs = _parse_float(node.style.get("fontSize"), 16.5)
                for idx, line in enumerate(lines):
                    fs = base_fs if idx == 0 else _parse_float(node.style.get("fontSize"), 10.5)
                    col_hex = _rgba_to_hex(
                        parse_color_rgba(node.style.get("fontColor"), default=None)
                        or ((0.059, 0.090, 0.165, 1.0) if idx == 0 else (0.278, 0.333, 0.412, 1.0))
                    )
                    self._collect_specs_from_line(line, fs, col_hex, specs)
            else:
                explicit_fs = _parse_float(node.style.get("fontSize"), 0.0) or None
                explicit_fc = parse_color_rgba(node.style.get("fontColor"), default=None)
                for idx, line in enumerate(lines):
                    is_bold = ("<b>" in line.lower() or "<strong>" in line.lower())
                    fs, col_hex = self._resolve_node_line_typography(
                        idx, is_bold, explicit_fs, explicit_fc
                    )
                    self._collect_specs_from_line(line, fs, col_hex, specs)

        for edge in page.edges:
            if edge.value:
                fs = _parse_float(edge.style.get("fontSize"), 8.6)
                fc = parse_color_rgba(edge.style.get("fontColor"), default=(0.118, 0.161, 0.231, 1.0))
                col_hex = _rgba_to_hex(fc or (0.118, 0.161, 0.231, 1.0))
                for line in split_rich_lines(edge.value):
                    self._collect_specs_from_line(line, fs, col_hex, specs)
            for lbl in edge.labels:
                fs = _parse_float(lbl.style.get("fontSize"), 8.6)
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
    ) -> Tuple[float, str]:
        if idx == 0 and is_bold:
            fs = explicit_fs if explicit_fs else 10.2
            col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#0F172A"
        elif is_bold:
            fs = explicit_fs if explicit_fs else 9.2
            col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#1E293B"
        else:
            fs = explicit_fs if explicit_fs else 8.8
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
        align: Pango.Alignment = Pango.Alignment.LEFT,
        width_pt: Optional[float] = None,
    ) -> _PreparedLayout:
        layout = PangoCairo.create_layout(cr)
        style_tok = "Italic " if italic else ""
        desc_str = f"{self.font_family} {weight} {style_tok}{font_size_pt:.2f}".strip()
        layout.set_font_description(Pango.FontDescription(desc_str))
        layout.set_alignment(align)
        if width_pt is not None:
            layout.set_width(int(max(10.0, width_pt) * Pango.SCALE))
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)

        typst_compiled_seq: List[Optional[CompiledMath]] = []
        markup_parts: List[str] = []

        for line_idx, line in enumerate(lines):
            if line_idx > 0:
                markup_parts.append("\n")
            if self._typst_engine is None:
                markup_parts.append(
                    latex_to_pango_markup(
                        line,
                        math_font=self.pango_math_font,
                        inline_dollar=self.inline_dollar,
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
                                )
                            )
                    else:
                        markup_parts.append(sanitize_html_text(seg.content))

        inner_markup = "".join(markup_parts)
        if underline:
            inner_markup = f"<u>{inner_markup}</u>"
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

    def _render_swimlanes(self, cr: Any, page: DiagramPage) -> None:
        for node in page.swimlanes:
            x, y, w, h = node.bbox
            style = node.style
            is_vertical = style.get("horizontal", "1") == "0"
            opacity = _parse_opacity(style, "opacity", 1.0)
            fill_col = parse_color_rgba(
                style.get("swimlaneFillColor", style.get("fillColor", "#F8FAFC")),
                default=None,
            )
            head_col = parse_color_rgba(
                style.get("swimlaneHeadColor", "#1E293B"),
                default=None,
            )
            stroke_col = parse_color_rgba(style.get("strokeColor", "#64748B"), default=None)
            stroke_w = _parse_float(style.get("strokeWidth"), 1.5)
            start_size = min(_parse_float(style.get("startSize"), 30.0), w if is_vertical else h)

            draw_rounded_rect(cr, x, y, w, h, 8.0)
            if fill_col is not None:
                _set_source_rgba_alpha(cr, fill_col, opacity)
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
            fsize = _parse_float(style.get("fontSize"), 11.0)
            font_col = parse_color_rgba(style.get("fontColor"), default=(1.0, 1.0, 1.0, 1.0))
            col_hex = _rgba_to_hex(font_col or (1.0, 1.0, 1.0, 1.0))
            prep = self._prepare_line_layout(
                cr, lines, font_size_pt=fsize, weight="Bold", color_hex=col_hex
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

    def _render_edge_paths(
        self,
        cr: Any,
        resolved_edges: List[Tuple[CellEdge, List[Point], bool]],
    ) -> None:
        for edge, poly, is_curved in resolved_edges:
            if len(poly) < 2:
                continue
            style = edge.style
            stroke_col = parse_color_rgba(style.get("strokeColor", "#334155"), default=None)
            stroke_w = _parse_float(style.get("strokeWidth"), 2.0)
            opacity = _parse_opacity(style, "opacity", 1.0) * _parse_opacity(
                style, "strokeOpacity", 1.0
            )

            cr.new_path()
            if is_curved and len(poly) >= 2:
                segs = compute_bezier_controls(poly)
                cr.move_to(segs[0][0][0], segs[0][0][1])
                for _p0, c1, c2, p3 in segs:
                    cr.curve_to(c1[0], c1[1], c2[0], c2[1], p3[0], p3[1])
                end_from = segs[-1][2] if math.hypot(segs[-1][3][0] - segs[-1][2][0], segs[-1][3][1] - segs[-1][2][1]) > 1e-2 else segs[-1][0]
                end_tip = segs[-1][3]
                start_from = segs[0][1] if math.hypot(segs[0][1][0] - segs[0][0][0], segs[0][1][1] - segs[0][0][1]) > 1e-2 else segs[0][3]
                start_tip = segs[0][0]
            else:
                cr.move_to(poly[0][0], poly[0][1])
                for pt in poly[1:]:
                    cr.line_to(pt[0], pt[1])
                end_from, end_tip = poly[-2], poly[-1]
                start_from, start_tip = poly[1], poly[0]

            if stroke_col is not None:
                _set_source_rgba_alpha(cr, stroke_col, opacity)
                cr.set_line_width(stroke_w)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                if style.get("dashed") == "1":
                    cr.set_dash(_dash_pattern(style, [6.0, 4.0]))
                cr.stroke()
                cr.set_dash([])

                end_arrow = style.get("endArrow", "classic")
                end_fill = style.get("endFill", "1") != "0"
                draw_arrowhead(
                    cr, end_from, end_tip, stroke_col, opacity, end_arrow, end_fill, stroke_w
                )

                start_arrow = style.get("startArrow", "none")
                start_fill = style.get("startFill", "1") != "0"
                draw_arrowhead(
                    cr, start_from, start_tip, stroke_col, opacity, start_arrow, start_fill, stroke_w
                )

    # ------------------------------------------------------------------
    # Layer 3: Nodes
    # ------------------------------------------------------------------

    def _render_nodes(self, cr: Any, page: DiagramPage) -> None:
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
                self._render_text_node(cr, node, x, y, w, h)
                cr.restore()
                continue

            fill_col = parse_color_rgba(style.get("fillColor", "#FFFFFF"), default=None)
            stroke_col = parse_color_rgba(style.get("strokeColor", "#2563EB"), default=None)
            stroke_w = _parse_float(style.get("strokeWidth"), 1.5)
            fill_alpha = opacity * _parse_opacity(style, "fillOpacity", 1.0)
            stroke_alpha = opacity * _parse_opacity(style, "strokeOpacity", 1.0)

            # Subtle drop shadow (skip only when shadow=0 explicitly)
            if style.get("shadow", "1") != "0" and fill_col is not None:
                _trace_shape(cr, shape, x + 2.0, y + 2.5, w, h, style)
                cr.set_source_rgba(0.06, 0.09, 0.16, 0.055 * opacity)
                cr.fill()

            _trace_shape(cr, shape, x, y, w, h, style)
            if fill_col is not None:
                _set_source_rgba_alpha(cr, fill_col, fill_alpha)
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

            self._render_node_text(cr, node, shape, x, y, w, h)
            cr.restore()

    def _render_text_node(
        self, cr: Any, node: CellNode, x: float, y: float, w: float, h: float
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

        preps: List[_PreparedLayout] = []
        for idx, line in enumerate(lines):
            if idx == 0:
                fs = explicit_fs or 16.5
                weight = "Bold" if (explicit_fs is None or fstyle & 1 or "<b>" in line.lower()) else "Regular"
                col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#0F172A"
            else:
                fs = explicit_fs or 10.5
                weight = "Bold" if (fstyle & 1) else "Regular"
                col_hex = _rgba_to_hex(explicit_fc) if explicit_fc else "#475569"
            preps.append(
                self._prepare_line_layout(
                    cr,
                    [line],
                    font_size_pt=fs,
                    weight=weight,
                    color_hex=col_hex,
                    italic=bool(fstyle & 2),
                    underline=bool(fstyle & 4),
                    align=align,
                    width_pt=w,
                )
            )

        gap = 4.0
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

    def _render_node_text(
        self, cr: Any, node: CellNode, shape: str, x: float, y: float, w: float, h: float
    ) -> None:
        raw_lines = split_rich_lines(node.value)
        if not raw_lines:
            return
        style = node.style
        align_name = style.get("align", "center").lower()
        align = {
            "left": Pango.Alignment.LEFT,
            "right": Pango.Alignment.RIGHT,
        }.get(align_name, Pango.Alignment.CENTER)
        valign = style.get("verticalAlign", "middle").lower()

        explicit_fs = _parse_float(style.get("fontSize"), 0.0) or None
        explicit_fc = parse_color_rgba(style.get("fontColor"), default=None)
        fstyle = int(_parse_float(style.get("fontStyle"), 0.0))

        pad_x = 12.0 if shape not in ("rhombus", "ellipse") else max(10.0, w * 0.16)
        avail_w = max(24.0, w - 2.0 * pad_x)
        line_gap = 3.5

        preps: List[_PreparedLayout] = []
        for idx, rl in enumerate(raw_lines):
            is_bold = bool(fstyle & 1) or ("<b>" in rl.lower()) or ("<strong>" in rl.lower())
            fs, col_hex = self._resolve_node_line_typography(
                idx, is_bold, explicit_fs, explicit_fc
            )
            weight = "Bold" if is_bold else "Regular"
            preps.append(
                self._prepare_line_layout(
                    cr,
                    [rl],
                    font_size_pt=fs,
                    weight=weight,
                    color_hex=col_hex,
                    italic=bool(fstyle & 2),
                    underline=bool(fstyle & 4),
                    align=align,
                    width_pt=avail_w,
                )
            )

        heights = [max(13.0, p.height) for p in preps]
        total_text_h = sum(heights) + line_gap * max(0, len(heights) - 1)
        if valign == "top":
            curr_y = y + 7.0
        elif valign == "bottom":
            curr_y = y + max(7.0, h - total_text_h - 7.0)
        else:
            curr_y = y + max(7.0, (h - total_text_h) / 2.0)

        for p, lh in zip(preps, heights):
            if curr_y + lh > y + h + 4.0 and shape != "rhombus":
                break
            self._show_prepared_layout(cr, p, x + pad_x, curr_y)
            curr_y += lh + line_gap

    # ------------------------------------------------------------------
    # Layer 4: Edge Labels (Inline & Attached edgeLabel Children)
    # ------------------------------------------------------------------

    def _render_edge_labels(
        self,
        cr: Any,
        resolved_edges: List[Tuple[CellEdge, List[Point], bool]],
    ) -> None:
        for edge, poly, _is_curved in resolved_edges:
            if len(poly) < 2:
                continue
            stroke_col = parse_color_rgba(edge.style.get("strokeColor", "#334155"), default=None)
            opacity = _parse_opacity(edge.style, "opacity", 1.0)

            if edge.value:
                self._draw_label_pill(cr, edge.value, edge.style, stroke_col, poly, None, opacity)

            for lbl in edge.labels:
                if lbl.value:
                    lbl_stroke = parse_color_rgba(
                        lbl.style.get("labelBorderColor"), default=stroke_col
                    )
                    self._draw_label_pill(cr, lbl.value, lbl.style, lbl_stroke, poly, lbl, opacity)

    def _draw_label_pill(
        self,
        cr: Any,
        value: str,
        style: Dict[str, str],
        border_col: Optional[RGBA],
        poly: List[Point],
        label_node: Optional[CellNode],
        opacity: float,
    ) -> None:
        lines = split_rich_lines(value)
        if not lines:
            return
        fs = _parse_float(style.get("fontSize"), 8.6)
        fc = parse_color_rgba(style.get("fontColor"), default=(0.118, 0.161, 0.231, 1.0))
        col_hex = _rgba_to_hex(fc or (0.118, 0.161, 0.231, 1.0))
        prep = self._prepare_line_layout(
            cr,
            lines,
            font_size_pt=fs,
            weight="Bold",
            color_hex=col_hex,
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
