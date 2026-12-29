# -*- coding: utf-8 -*-
"""
builder.py
Programmatic XML builder for clean, uncompressed Draw.io (.drawio) diagrams.
Supports multi-page documents, swimlanes, standard flowchart shapes,
parent/child nesting, and orthogonal/curved edges with optional labels.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from typing import List, Optional, Tuple

_SHAPE_STYLES = {
    "rounded": "rounded=1;whiteSpace=wrap;html=1;arcSize=8;",
    "rect": "rounded=0;whiteSpace=wrap;html=1;",
    "rhombus": "rhombus;whiteSpace=wrap;html=1;",
    "ellipse": "ellipse;whiteSpace=wrap;html=1;",
    "cylinder": "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;size=14;",
    "parallelogram": "shape=parallelogram;perimeter=parallelogramPerimeter;whiteSpace=wrap;html=1;size=20;",
    "hexagon": "shape=hexagon;perimeter=hexagonPerimeter2;whiteSpace=wrap;html=1;size=0.18;",
    "trapezoid": "shape=trapezoid;perimeter=trapezoidPerimeter;whiteSpace=wrap;html=1;size=0.18;",
    "triangle": "triangle;whiteSpace=wrap;html=1;",
    "document": "shape=document;whiteSpace=wrap;html=1;boundedLbl=1;size=0.22;",
    "process": "shape=process;whiteSpace=wrap;html=1;backgroundOutline=1;",
    "note": "shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;size=16;",
    "cloud": "ellipse;shape=cloud;whiteSpace=wrap;html=1;",
}


class DrawioBuilder:
    """Fluent builder for generating multi-page uncompressed Draw.io XML files."""

    def __init__(self, name: str, width: int = 2040, height: int = 1180):
        self.name = name
        self.width = width
        self.height = height
        self.mxfile = ET.Element(
            "mxfile",
            {
                "host": "Electron",
                "agent": "drawio2pdf-builder",
                "version": "24.7.5",
            },
        )
        self.diagram: ET.Element
        self.model: ET.Element
        self.root: ET.Element
        self._page_count = 0
        self.add_page(name, width=width, height=height)

    def add_page(
        self,
        name: str,
        width: Optional[int] = None,
        height: Optional[int] = None,
        background: Optional[str] = None,
    ) -> ET.Element:
        """Append a new <diagram> page and make it the active target for add_* methods."""
        self._page_count += 1
        w = int(width if width is not None else self.width)
        h = int(height if height is not None else self.height)
        self.diagram = ET.SubElement(
            self.mxfile,
            "diagram",
            {"id": f"diag_{self._page_count}_{name}", "name": name},
        )
        gm_attrs = {
            "dx": str(w),
            "dy": str(h),
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(w),
            "pageHeight": str(h),
            "math": "1",
            "shadow": "0",
        }
        if background:
            gm_attrs["background"] = background
        self.model = ET.SubElement(self.diagram, "mxGraphModel", gm_attrs)
        self.root = ET.SubElement(self.model, "root")
        ET.SubElement(self.root, "mxCell", {"id": "0"})
        ET.SubElement(self.root, "mxCell", {"id": "1", "parent": "0"})
        return self.root

    def add_title(
        self,
        cid: str,
        title: str,
        subtitle: str,
        x: int,
        y: int,
        w: int,
        h: int = 58,
        font_family: Optional[str] = None,
        parent: str = "1",
    ) -> ET.Element:
        val = f"<b>{title}</b><br>{subtitle}" if subtitle else f"<b>{title}</b>"
        ff_str = f"fontFamily={font_family};" if font_family else ""
        style = (
            "text;html=1;strokeColor=none;fillColor=none;"
            f"align=center;verticalAlign=middle;whiteSpace=wrap;rounded=0;{ff_str}"
        )
        cell = ET.SubElement(
            self.root,
            "mxCell",
            {
                "id": cid,
                "value": val,
                "style": style,
                "vertex": "1",
                "parent": parent,
            },
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            {"x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"},
        )
        return cell

    def add_swimlane(
        self,
        cid: str,
        title: str,
        x: int,
        y: int,
        w: int,
        h: int,
        head_color: str = "#1E293B",
        fill_color: str = "#F8FAFC",
        stroke_color: str = "#94A3B8",
        start_size: int = 32,
        horizontal: bool = True,
        font_family: Optional[str] = None,
        parent: str = "1",
    ) -> ET.Element:
        horiz = "1" if horizontal else "0"
        ff_str = f"fontFamily={font_family};" if font_family else ""
        style = (
            f"swimlane;whiteSpace=wrap;html=1;horizontal={horiz};startSize={start_size};"
            f"rounded=1;arcSize=6;fillColor={fill_color};swimlaneFillColor={fill_color};"
            f"swimlaneHeadColor={head_color};strokeColor={stroke_color};"
            f"strokeWidth=1.5;fontColor=#FFFFFF;fontStyle=1;{ff_str}"
        )
        cell = ET.SubElement(
            self.root,
            "mxCell",
            {
                "id": cid,
                "value": title,
                "style": style,
                "vertex": "1",
                "parent": parent,
            },
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            {"x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"},
        )
        return cell

    def add_node(
        self,
        cid: str,
        lines: List[str],
        x: int,
        y: int,
        w: int,
        h: int,
        shape: str = "rounded",
        fill_color: str = "#FFFFFF",
        stroke_color: str = "#2563EB",
        stroke_width: float = 1.6,
        align: str = "left",
        dashed: bool = False,
        font_size: Optional[float] = None,
        font_color: Optional[str] = None,
        font_family: Optional[str] = None,
        font_style: Optional[int] = None,
        gradient_color: Optional[str] = None,
        gradient_direction: str = "south",
        parent: str = "1",
    ) -> ET.Element:
        if shape not in _SHAPE_STYLES:
            raise ValueError(
                f"Unsupported shape {shape!r}; choose from {sorted(_SHAPE_STYLES)}"
            )
        val = "<br>".join(lines)
        dash_str = "dashed=1;" if dashed else ""
        fs_str = f"fontSize={font_size};" if font_size is not None else ""
        fc_str = f"fontColor={font_color};" if font_color is not None else ""
        ff_str = f"fontFamily={font_family};" if font_family else ""
        fst_str = f"fontStyle={font_style};" if font_style is not None else ""
        grad_str = (
            f"gradientColor={gradient_color};gradientDirection={gradient_direction};"
            if gradient_color
            else ""
        )
        style = (
            f"{_SHAPE_STYLES[shape]}"
            f"fillColor={fill_color};{grad_str}strokeColor={stroke_color};strokeWidth={stroke_width};"
            f"align={align};verticalAlign=middle;spacingLeft=10;spacingRight=10;"
            f"{fs_str}{fc_str}{ff_str}{fst_str}{dash_str}"
        )
        cell = ET.SubElement(
            self.root,
            "mxCell",
            {
                "id": cid,
                "value": val,
                "style": style,
                "vertex": "1",
                "parent": parent,
            },
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            {"x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"},
        )
        return cell

    def add_edge(
        self,
        cid: str,
        src: str,
        tgt: str,
        label: str = "",
        exit_xy: Tuple[float, float] = (0.5, 1.0),
        entry_xy: Tuple[float, float] = (0.5, 0.0),
        waypoints: Optional[List[Tuple[float, float]]] = None,
        stroke_color: str = "#334155",
        stroke_width: float = 2.0,
        dashed: bool = False,
        bidirectional: bool = False,
        curved: bool = False,
        rounded: bool = False,
        jump_style: Optional[str] = None,
        end_arrow: str = "classic",
        font_family: Optional[str] = None,
        parent: str = "1",
    ) -> ET.Element:
        dash_str = "dashed=1;" if dashed else ""
        start_arrow = "startArrow=classic;" if bidirectional else "startArrow=none;"
        rounded_flag = "1" if rounded else "0"
        edge_style = "curved=1;" if curved else f"edgeStyle=orthogonalEdgeStyle;rounded={rounded_flag};"
        jump_str = f"jumpStyle={jump_style};" if jump_style else ""
        ff_str = f"fontFamily={font_family};" if font_family else ""
        style = (
            f"{edge_style}orthogonalLoop=1;jettySize=auto;html=1;"
            f"exitX={exit_xy[0]};exitY={exit_xy[1]};exitDx=0;exitDy=0;"
            f"entryX={entry_xy[0]};entryY={entry_xy[1]};entryDx=0;entryDy=0;"
            f"strokeColor={stroke_color};strokeWidth={stroke_width};"
            f"{dash_str}{jump_str}{ff_str}{start_arrow}endArrow={end_arrow};"
        )
        cell = ET.SubElement(
            self.root,
            "mxCell",
            {
                "id": cid,
                "value": label,
                "style": style,
                "edge": "1",
                "parent": parent,
                "source": src,
                "target": tgt,
            },
        )
        geo = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
        if waypoints:
            arr = ET.SubElement(geo, "Array", {"as": "points"})
            for wx, wy in waypoints:
                ET.SubElement(arr, "mxPoint", {"x": str(wx), "y": str(wy)})
        return cell

    def to_xml_string(self) -> str:
        ET.indent(self.mxfile, space="  ")
        return ET.tostring(self.mxfile, encoding="unicode", xml_declaration=True)

    def save(self, filepath: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
        ET.indent(self.mxfile, space="  ")
        tree = ET.ElementTree(self.mxfile)
        tree.write(filepath, encoding="utf-8", xml_declaration=True)
