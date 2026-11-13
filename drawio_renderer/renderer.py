# -*- coding: utf-8 -*-
"""
renderer.py
Vector PDF renderer implementation for Draw.io diagrams using PangoCairo.
Supports swimlanes, orthogonal routing, dashed lines, bidirectional arrows,
LaTeX-to-Pango mathematical typography, and multi-line automatic layout.
"""

import math
import re
import cairo
import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

from .core import DrawioDiagram, parse_color
from .math_pango import latex_to_pango_markup


def draw_rounded_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def draw_arrowhead(cr, p_from, p_tip, color, arrow_len=8.5, arrow_w=4.5):
    dx = p_tip[0] - p_from[0]
    dy = p_tip[1] - p_from[1]
    length = math.hypot(dx, dy)
    if length <= 1e-3:
        return
    ux = dx / length
    uy = dy / length
    nx = -uy
    ny = ux

    p_b1 = (p_tip[0] - arrow_len * ux + arrow_w * nx, p_tip[1] - arrow_len * uy + arrow_w * ny)
    p_b2 = (p_tip[0] - arrow_len * ux - arrow_w * nx, p_tip[1] - arrow_len * uy - arrow_w * ny)

    cr.new_path()
    cr.move_to(p_tip[0], p_tip[1])
    cr.line_to(p_b1[0], p_b1[1])
    cr.line_to(p_b2[0], p_b2[1])
    cr.close_path()
    if color:
        cr.set_source_rgb(*color)
        cr.fill()


class DrawioPdfRenderer:
    def __init__(self, font_family: str = "Noto Sans CJK SC"):
        self.font_family = font_family

    def render(self, drawio_path: str, output_pdf_path: str) -> bool:
        diagram = DrawioDiagram(drawio_path)

        surface = cairo.PDFSurface(output_pdf_path, diagram.page_w, diagram.page_h)
        cr = cairo.Context(surface)

        # Clean off-white canvas
        cr.set_source_rgb(0.992, 0.994, 0.998)
        cr.paint()

        # 1. Render Swimlanes
        self._render_swimlanes(cr, diagram)

        # 2. Render Node Cards (below edge labels so edge pills stay readable)
        self._render_nodes(cr, diagram)

        # 3. Render Edges (Orthogonal lines, Arrows, Labels)
        self._render_edges(cr, diagram)

        surface.finish()
        return True

    def _render_swimlanes(self, cr, diagram: DrawioDiagram):
        for cell, style, box in diagram.swimlanes:
            x, y, w, h = box
            fill_col = parse_color(style.get("swimlaneFillColor", style.get("fillColor", "#F8FAFC")))
            head_col = parse_color(style.get("swimlaneHeadColor", "#1E293B"))
            stroke_col = parse_color(style.get("strokeColor", "#64748B"))
            stroke_w = float(style.get("strokeWidth", 1.5))
            start_size = float(style.get("startSize", 30))

            draw_rounded_rect(cr, x, y, w, h, 8)
            if fill_col:
                cr.set_source_rgb(*fill_col)
                cr.fill_preserve()
            if stroke_col:
                cr.set_source_rgb(*stroke_col)
                cr.set_line_width(stroke_w)
                if style.get("dashed") == "1":
                    cr.set_dash([6.0, 4.0])
                cr.stroke()
                cr.set_dash([])

            if head_col:
                draw_rounded_rect(cr, x, y, w, start_size, 8)
                cr.set_source_rgb(*head_col)
                cr.fill()

            val = cell.get("value", "")
            markup = latex_to_pango_markup(val)

            layout = PangoCairo.create_layout(cr)
            desc = Pango.FontDescription(f"{self.font_family} Bold 11")
            layout.set_font_description(desc)
            try:
                layout.set_markup(f"<span foreground='#FFFFFF'>{markup}</span>", -1)
            except Exception:
                layout.set_text(re.sub(r"<[^>]+>", "", markup), -1)

            _, log_rect = layout.get_pixel_extents()
            tx = x + 14
            ty = y + (start_size - log_rect.height) / 2
            cr.move_to(tx, ty)
            PangoCairo.show_layout(cr, layout)

    def _render_edges(self, cr, diagram: DrawioDiagram):
        for cell, style in diagram.edges:
            src = cell.get("source")
            tgt = cell.get("target")
            if not src or not tgt or src not in diagram.boxes or tgt not in diagram.boxes:
                continue

            sbox = diagram.boxes[src]
            tbox = diagram.boxes[tgt]

            exit_x = float(style.get("exitX", 0.5))
            exit_y = float(style.get("exitY", 0.5))
            entry_x = float(style.get("entryX", 0.5))
            entry_y = float(style.get("entryY", 0.5))

            p_start = (sbox[0] + exit_x * sbox[2], sbox[1] + exit_y * sbox[3])
            p_end = (tbox[0] + entry_x * tbox[2], tbox[1] + entry_y * tbox[3])

            points = [p_start]
            geo = cell.find("mxGeometry")
            if geo is not None:
                arr = geo.find("Array")
                if arr is not None:
                    for pt in arr.findall("mxPoint"):
                        points.append((float(pt.get("x")), float(pt.get("y"))))
            points.append(p_end)

            poly = [points[0]]
            for i in range(len(points) - 1):
                p1 = points[i]
                p2 = points[i + 1]
                if abs(p1[0] - p2[0]) > 1e-3 and abs(p1[1] - p2[1]) > 1e-3:
                    if "exitX=0" in style or "exitX=1" in style or abs(exit_y - 0.5) < abs(exit_x - 0.5):
                        poly.append((p2[0], p1[1]))
                    else:
                        poly.append((p1[0], p2[1]))
                poly.append(p2)

            stroke_col = parse_color(style.get("strokeColor", "#334155"))
            stroke_w = float(style.get("strokeWidth", 2.0))

            cr.new_path()
            cr.move_to(poly[0][0], poly[0][1])
            for pt in poly[1:]:
                cr.line_to(pt[0], pt[1])

            if stroke_col:
                cr.set_source_rgb(*stroke_col)
                cr.set_line_width(stroke_w)
                if style.get("dashed") == "1":
                    cr.set_dash([6.0, 4.0])
                cr.stroke()
                cr.set_dash([])

            # End Arrowhead
            if style.get("endArrow", "classic") != "none":
                draw_arrowhead(cr, poly[-2], poly[-1], stroke_col)

            # Start Arrowhead (bidirectional edge support)
            if style.get("startArrow", "none") in ("classic", "block"):
                draw_arrowhead(cr, poly[1], poly[0], stroke_col)

            # Edge Label Pill (supports <br> multi-line labels)
            val = cell.get("value", "")
            if val:
                lines = [latex_to_pango_markup(part.strip()) for part in val.split("<br>") if part.strip()]
                markup = "\n".join(lines)
                layout = PangoCairo.create_layout(cr)
                layout.set_alignment(Pango.Alignment.CENTER)
                desc = Pango.FontDescription(f"{self.font_family} Bold 8.6")
                layout.set_font_description(desc)
                try:
                    layout.set_markup(f"<span foreground='#1E293B'>{markup}</span>", -1)
                except Exception:
                    layout.set_text(re.sub(r"<[^>]+>", "", markup), -1)

                _, log_rect = layout.get_pixel_extents()

                # If this is a 4-point horizontal-vertical-horizontal Z-jog between columns,
                # place the pill at the midpoint of the central corridor vertical segment
                # so the pill stays strictly centered in the inter-column channel.
                if (
                    len(poly) == 4
                    and abs(poly[0][1] - poly[1][1]) < 1e-3
                    and abs(poly[1][0] - poly[2][0]) < 1e-3
                    and abs(poly[2][1] - poly[3][1]) < 1e-3
                ):
                    mid_pt = (poly[1][0], (poly[1][1] + poly[2][1]) / 2.0)
                else:
                    max_seg_len = -1
                    mid_pt = poly[0]
                    for i in range(len(poly) - 1):
                        seg_len = math.hypot(poly[i + 1][0] - poly[i][0], poly[i + 1][1] - poly[i][1])
                        if seg_len > max_seg_len:
                            max_seg_len = seg_len
                            mid_pt = ((poly[i][0] + poly[i + 1][0]) / 2, (poly[i][1] + poly[i + 1][1]) / 2)

                pill_pad_x = 6
                pill_pad_y = 2.5
                pill_w = log_rect.width + pill_pad_x * 2
                pill_h = log_rect.height + pill_pad_y * 2
                pill_x = mid_pt[0] - pill_w / 2
                pill_y = mid_pt[1] - pill_h / 2

                draw_rounded_rect(cr, pill_x, pill_y, pill_w, pill_h, 4)
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.fill_preserve()
                if stroke_col:
                    cr.set_source_rgba(stroke_col[0], stroke_col[1], stroke_col[2], 0.45)
                else:
                    cr.set_source_rgb(0.75, 0.82, 0.90)
                cr.set_line_width(1.0)
                cr.stroke()

                cr.move_to(pill_x + pill_pad_x, pill_y + pill_pad_y)
                PangoCairo.show_layout(cr, layout)

    def _render_nodes(self, cr, diagram: DrawioDiagram):
        for cell, style, box in diagram.normal_cells:
            x, y, w, h = box
            val = cell.get("value", "")

            # Title banner
            if "text" in style and style.get("fillColor") == "none":
                lines = [l.strip() for l in val.split("<br>") if l.strip()]
                if lines:
                    layout = PangoCairo.create_layout(cr)
                    desc = Pango.FontDescription(f"{self.font_family} Bold 16.5")
                    layout.set_font_description(desc)
                    t1 = latex_to_pango_markup(lines[0])
                    try:
                        layout.set_markup(f"<span foreground='#0F172A'>{t1}</span>", -1)
                    except Exception:
                        layout.set_text(re.sub(r"<[^>]+>", "", t1), -1)
                    _, log1 = layout.get_pixel_extents()
                    cr.move_to(x + (w - log1.width) / 2, y + 6)
                    PangoCairo.show_layout(cr, layout)

                    if len(lines) > 1:
                        desc2 = Pango.FontDescription(f"{self.font_family} Regular 10.5")
                        layout.set_font_description(desc2)
                        t2 = latex_to_pango_markup(lines[1])
                        try:
                            layout.set_markup(f"<span foreground='#475569'>{t2}</span>", -1)
                        except Exception:
                            layout.set_text(re.sub(r"<[^>]+>", "", t2), -1)
                        _, log2 = layout.get_pixel_extents()
                        cr.move_to(x + (w - log2.width) / 2, y + 32)
                        PangoCairo.show_layout(cr, layout)
                continue

            fill_col = parse_color(style.get("fillColor", "#FFFFFF"))
            stroke_col = parse_color(style.get("strokeColor", "#2563EB"))
            stroke_w = float(style.get("strokeWidth", 1.5))

            # Subtle drop shadow
            draw_rounded_rect(cr, x + 2, y + 2.5, w, h, 7)
            cr.set_source_rgba(0.06, 0.09, 0.16, 0.055)
            cr.fill()

            # Main card
            draw_rounded_rect(cr, x, y, w, h, 7)
            if fill_col:
                cr.set_source_rgb(*fill_col)
                cr.fill_preserve()
            if stroke_col:
                cr.set_source_rgb(*stroke_col)
                cr.set_line_width(stroke_w)
                if style.get("dashed") == "1":
                    cr.set_dash([5.0, 3.5])
                cr.stroke()
                cr.set_dash([])

            raw_lines = val.split("<br>")
            parsed_items = []
            for rl in raw_lines:
                rl = rl.strip()
                if not rl:
                    continue
                is_bold = "<b>" in rl or "<strong>" in rl
                markup_line = latex_to_pango_markup(rl)
                parsed_items.append((markup_line, is_bold))

            if not parsed_items:
                continue

            align_left = style.get("align") == "left"
            pad_x = 12
            avail_w = max(40, w - 2 * pad_x)

            # Pre-layout each line to measure exact height with word wrapping
            layouts = []
            total_text_h = 0
            line_gap = 3.5
            for idx, (mline, is_b) in enumerate(parsed_items):
                layout = PangoCairo.create_layout(cr)
                layout.set_width(int(avail_w * Pango.SCALE))
                layout.set_wrap(Pango.WrapMode.WORD_CHAR)
                layout.set_alignment(Pango.Alignment.LEFT if align_left else Pango.Alignment.CENTER)

                if idx == 0 and is_b:
                    desc = Pango.FontDescription(f"{self.font_family} Bold 10.2")
                    color_hex = "#0F172A"
                elif is_b:
                    desc = Pango.FontDescription(f"{self.font_family} Bold 9.2")
                    color_hex = "#1E293B"
                else:
                    desc = Pango.FontDescription(f"{self.font_family} Regular 8.8")
                    color_hex = "#334155"

                layout.set_font_description(desc)
                try:
                    layout.set_markup(f"<span foreground='{color_hex}'>{mline}</span>", -1)
                except Exception:
                    layout.set_text(re.sub(r"<[^>]+>", "", mline), -1)

                _, log_line = layout.get_pixel_extents()
                lh = max(13, log_line.height)
                layouts.append((layout, lh))
                total_text_h += lh
            if len(layouts) > 1:
                total_text_h += (len(layouts) - 1) * line_gap

            curr_y = y + max(7, (h - total_text_h) / 2)
            for layout, lh in layouts:
                if curr_y + lh > y + h + 2:
                    break
                cr.move_to(x + pad_x, curr_y)
                PangoCairo.show_layout(cr, layout)
                curr_y += lh + line_gap
