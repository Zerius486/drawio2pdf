# -*- coding: utf-8 -*-
"""
core.py
XML model parser for Draw.io diagrams (.drawio / .xml).

Supports:
- Uncompressed and compressed (base64 + raw deflate + URL-encoded) <diagram> blocks
- Multi-page <mxfile> documents and standalone <mxGraphModel> files
- <object> / <UserObject> cell wrappers
- Recursive parent/child coordinate accumulation (swimlanes, groups, nested containers)
- edgeLabel child cells and free-endpoint edges (sourcePoint / targetPoint)
- Extended CSS/hex/named color parsing with optional alpha channel
"""

from __future__ import annotations

import base64
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Point = Tuple[float, float]
BBox = Tuple[float, float, float, float]
RGB = Tuple[float, float, float]
RGBA = Tuple[float, float, float, float]

_NAMED_COLORS: Dict[str, RGBA] = {
    "white": (1.0, 1.0, 1.0, 1.0),
    "black": (0.0, 0.0, 0.0, 1.0),
    "red": (1.0, 0.0, 0.0, 1.0),
    "green": (0.0, 0.502, 0.0, 1.0),
    "lime": (0.0, 1.0, 0.0, 1.0),
    "blue": (0.0, 0.0, 1.0, 1.0),
    "gray": (0.502, 0.502, 0.502, 1.0),
    "grey": (0.502, 0.502, 0.502, 1.0),
    "lightgray": (0.827, 0.827, 0.827, 1.0),
    "lightgrey": (0.827, 0.827, 0.827, 1.0),
    "darkgray": (0.663, 0.663, 0.663, 1.0),
    "darkgrey": (0.663, 0.663, 0.663, 1.0),
    "orange": (1.0, 0.647, 0.0, 1.0),
    "yellow": (1.0, 1.0, 0.0, 1.0),
    "purple": (0.502, 0.0, 0.502, 1.0),
    "cyan": (0.0, 1.0, 1.0, 1.0),
    "magenta": (1.0, 0.0, 1.0, 1.0),
}

_RGB_RE = re.compile(
    r"^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)$",
    re.IGNORECASE,
)


def parse_color_rgba(
    color_str: Optional[str],
    default: Optional[RGBA] = (0.2, 0.2, 0.2, 1.0),
) -> Optional[RGBA]:
    """Parse hex (#RGB/#RRGGBB/#RRGGBBAA), rgb()/rgba(), or common named colors."""
    if not color_str:
        return None
    raw = color_str.strip()
    low = raw.lower()
    if low in ("none", "transparent", "default"):
        return None
    if low in _NAMED_COLORS:
        return _NAMED_COLORS[low]

    m = _RGB_RE.match(low)
    if m:
        r = max(0.0, min(1.0, float(m.group(1)) / 255.0))
        g = max(0.0, min(1.0, float(m.group(2)) / 255.0))
        b = max(0.0, min(1.0, float(m.group(3)) / 255.0))
        a = max(0.0, min(1.0, float(m.group(4)))) if m.group(4) is not None else 1.0
        return (r, g, b, a)

    hex_str = raw.lstrip("#")
    if len(hex_str) == 3:
        hex_str = "".join(c * 2 for c in hex_str)
    if len(hex_str) == 6:
        try:
            return (
                int(hex_str[0:2], 16) / 255.0,
                int(hex_str[2:4], 16) / 255.0,
                int(hex_str[4:6], 16) / 255.0,
                1.0,
            )
        except ValueError:
            return default
    if len(hex_str) == 8:
        try:
            return (
                int(hex_str[0:2], 16) / 255.0,
                int(hex_str[2:4], 16) / 255.0,
                int(hex_str[4:6], 16) / 255.0,
                int(hex_str[6:8], 16) / 255.0,
            )
        except ValueError:
            return default
    return default


def parse_color(
    hex_str: Optional[str],
    default: Optional[RGB] = (0.2, 0.2, 0.2),
) -> Optional[RGB]:
    """Parse a color string into an RGB 3-tuple (0..1), or None for transparent/none."""
    def_rgba: Optional[RGBA] = (*default, 1.0) if default is not None else None
    rgba = parse_color_rgba(hex_str, default=def_rgba)
    if rgba is None:
        return None
    return (rgba[0], rgba[1], rgba[2])


def parse_style(style_str: str) -> Dict[str, str]:
    """Parse Draw.io semicolon-delimited style string into a dict."""
    styles: Dict[str, str] = {}
    if not style_str:
        return styles
    for part in style_str.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            styles[k.strip()] = v.strip()
        else:
            styles[part] = "1"
    return styles


def _float_attr(elem: ET.Element, name: str, default: float = 0.0) -> float:
    raw = elem.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _decode_diagram_model(diagram_elem: ET.Element, filepath: str) -> ET.Element:
    """Extract or decompress the <mxGraphModel> element from a <diagram> tag."""
    gm = diagram_elem.find("mxGraphModel")
    if gm is not None:
        return gm

    # Sometimes nested slightly deeper when uncompressed
    gm = diagram_elem.find(".//mxGraphModel")
    if gm is not None:
        return gm

    payload = (diagram_elem.text or "").strip()
    if not payload:
        name = diagram_elem.get("name", diagram_elem.get("id", "<unnamed>"))
        raise ValueError(f"Empty <diagram> '{name}' in {filepath}")

    name = diagram_elem.get("name", diagram_elem.get("id", "<unnamed>"))
    try:
        raw = base64.b64decode(payload)
    except Exception as exc:
        raise ValueError(
            f"Failed to base64-decode compressed <diagram> '{name}' in {filepath}: {exc}"
        ) from exc

    decompressed: Optional[bytes] = None
    last_err: Optional[Exception] = None
    for wbits in (-15, zlib.MAX_WBITS):
        try:
            decompressed = zlib.decompress(raw, wbits)
            break
        except zlib.error as exc:
            last_err = exc
    if decompressed is None:
        raise ValueError(
            f"Failed to zlib-decompress <diagram> '{name}' in {filepath}: {last_err}"
        )

    try:
        xml_text = urllib.parse.unquote(decompressed.decode("utf-8"))
        model = ET.fromstring(xml_text)
    except Exception as exc:
        raise ValueError(
            f"Failed to parse decompressed XML for <diagram> '{name}' in {filepath}: {exc}"
        ) from exc

    if model.tag == "mxGraphModel":
        return model
    found = model.find(".//mxGraphModel")
    if found is not None:
        return found
    raise ValueError(
        f"Decompressed <diagram> '{name}' in {filepath} does not contain <mxGraphModel>"
    )


@dataclass
class CellNode:
    id: str
    parent: Optional[str]
    value: str
    style: Dict[str, str]
    bbox: BBox
    is_swimlane: bool
    is_edge_label: bool
    is_group: bool
    geometry_relative: bool
    rel_x: float
    rel_y: float
    offset: Point
    raw_cell: ET.Element


@dataclass
class CellEdge:
    id: str
    parent: Optional[str]
    value: str
    style: Dict[str, str]
    source: Optional[str]
    target: Optional[str]
    source_point: Optional[Point]
    target_point: Optional[Point]
    waypoints: List[Point]
    labels: List[CellNode] = field(default_factory=list)
    raw_cell: ET.Element = field(default_factory=lambda: ET.Element("mxCell"))


@dataclass
class DiagramPage:
    name: str
    diagram_id: str
    page_w: float
    page_h: float
    math: bool
    background: Optional[str] = None
    boxes: Dict[str, BBox] = field(default_factory=dict)
    swimlanes: List[CellNode] = field(default_factory=list)
    normal_cells: List[CellNode] = field(default_factory=list)
    edges: List[CellEdge] = field(default_factory=list)
    all_nodes: Dict[str, CellNode] = field(default_factory=dict)


def _iter_wrapped_cells(root_elem: ET.Element) -> List[Tuple[ET.Element, str, str]]:
    """Yield (mxCell, effective_id, effective_value) unwrapping <object>/<UserObject>."""
    items: List[Tuple[ET.Element, str, str]] = []
    for child in root_elem:
        if child.tag == "mxCell":
            cid = child.get("id", "")
            val = child.get("value", "")
            items.append((child, cid, val))
        elif child.tag in ("object", "UserObject"):
            inner = child.find("mxCell")
            if inner is None:
                continue
            cid = child.get("id") or inner.get("id") or ""
            obj_val: Optional[str] = child.get("label")
            if obj_val is None:
                obj_val = inner.get("value", "")
            items.append((inner, cid, obj_val))
    return items


def _is_transparent_group(style: Dict[str, str], value: str) -> bool:
    if "group" not in style:
        return False
    if value.strip():
        return False
    fill = style.get("fillColor", "none").lower()
    stroke = style.get("strokeColor", "none").lower()
    return fill in ("none", "transparent") and stroke in ("none", "transparent")


def _parse_page(gm: ET.Element, name: str, diagram_id: str) -> DiagramPage:
    page_w = _float_attr(gm, "pageWidth", 1800.0)
    page_h = _float_attr(gm, "pageHeight", 1100.0)
    math_flag = gm.get("math", "0") == "1"
    bg_raw = gm.get("background")
    background = bg_raw.strip() if bg_raw and bg_raw.strip() else None

    page = DiagramPage(
        name=name,
        diagram_id=diagram_id,
        page_w=page_w,
        page_h=page_h,
        math=math_flag,
        background=background,
    )

    graph_root = gm.find("root")
    if graph_root is None:
        return page

    raw_items = _iter_wrapped_cells(graph_root)

    # First pass: collect raw metadata, local boxes, parents, and edge IDs
    raw_local_box: Dict[str, BBox] = {}
    raw_relative: Dict[str, bool] = {}
    raw_parent: Dict[str, Optional[str]] = {}
    edge_ids: set[str] = set()
    parsed_meta: List[Tuple[ET.Element, str, str, Dict[str, str], Optional[ET.Element]]] = []

    for cell, cid, val in raw_items:
        parent = cell.get("parent")
        if cid:
            raw_parent[cid] = parent
        style = parse_style(cell.get("style", ""))
        geo = cell.find("mxGeometry")
        if geo is not None and cid:
            is_rel = geo.get("relative") == "1"
            raw_relative[cid] = is_rel
            raw_local_box[cid] = (
                _float_attr(geo, "x", 0.0),
                _float_attr(geo, "y", 0.0),
                _float_attr(geo, "width", 0.0),
                _float_attr(geo, "height", 0.0),
            )
        if cell.get("edge") == "1" and cid:
            edge_ids.add(cid)
        parsed_meta.append((cell, cid, val, style, geo))

    # Cycle-safe absolute origin resolver for container cells
    abs_box_cache: Dict[str, BBox] = {}

    def resolve_abs_box(cid: str, visiting: Optional[set[str]] = None) -> BBox:
        if cid in abs_box_cache:
            return abs_box_cache[cid]
        if visiting is None:
            visiting = set()
        if cid in visiting:
            return raw_local_box.get(cid, (0.0, 0.0, 0.0, 0.0))
        visiting.add(cid)

        lx, ly, lw, lh = raw_local_box.get(cid, (0.0, 0.0, 0.0, 0.0))
        parent = raw_parent.get(cid)
        if parent and parent not in ("0", "1") and parent in raw_parent and parent not in edge_ids:
            px, py, pw, ph = resolve_abs_box(parent, visiting)
            if raw_relative.get(cid, False) and pw > 0 and ph > 0:
                ax = px + lx * pw
                ay = py + ly * ph
            else:
                ax = px + lx
                ay = py + ly
        else:
            ax, ay = lx, ly

        visiting.discard(cid)
        bbox = (ax, ay, lw, lh)
        abs_box_cache[cid] = bbox
        return bbox

    def resolve_parent_offset(parent: Optional[str]) -> Point:
        if not parent or parent in ("0", "1") or parent not in raw_parent:
            return (0.0, 0.0)
        if parent in edge_ids:
            return (0.0, 0.0)
        px, py, _, _ = resolve_abs_box(parent)
        return (px, py)

    edge_map: Dict[str, CellEdge] = {}
    pending_edge_labels: List[CellNode] = []

    for cell, cid, val, style, geo in parsed_meta:
        parent = cell.get("parent")
        if cell.get("vertex") == "1":
            is_edge_label = "edgeLabel" in style or (parent is not None and parent in edge_ids)
            is_rel = geo is not None and geo.get("relative") == "1"
            rel_x = _float_attr(geo, "x", 0.0) if (geo is not None and is_rel) else 0.0
            rel_y = _float_attr(geo, "y", 0.0) if (geo is not None and is_rel) else 0.0
            ox, oy = 0.0, 0.0
            if geo is not None:
                off_pt = geo.find("mxPoint[@as='offset']")
                if off_pt is not None:
                    ox = _float_attr(off_pt, "x", 0.0)
                    oy = _float_attr(off_pt, "y", 0.0)

            bbox = resolve_abs_box(cid) if (cid and not is_edge_label) else (0.0, 0.0, 0.0, 0.0)
            if cid and not is_edge_label:
                page.boxes[cid] = bbox

            is_swimlane = "swimlane" in style or style.get("shape") == "swimlane"
            is_group = _is_transparent_group(style, val)

            node = CellNode(
                id=cid,
                parent=parent,
                value=val,
                style=style,
                bbox=bbox,
                is_swimlane=is_swimlane,
                is_edge_label=is_edge_label,
                is_group=is_group,
                geometry_relative=is_rel,
                rel_x=rel_x,
                rel_y=rel_y,
                offset=(ox, oy),
                raw_cell=cell,
            )
            if cid:
                page.all_nodes[cid] = node

            if is_edge_label:
                pending_edge_labels.append(node)
            elif is_group:
                # Transparent grouping container: only contributes offset to children.
                continue
            elif is_swimlane:
                page.swimlanes.append(node)
            else:
                page.normal_cells.append(node)

        elif cell.get("edge") == "1":
            px, py = resolve_parent_offset(parent)
            source_point: Optional[Point] = None
            target_point: Optional[Point] = None
            waypoints: List[Point] = []
            if geo is not None:
                sp = geo.find("mxPoint[@as='sourcePoint']")
                if sp is not None:
                    source_point = (px + _float_attr(sp, "x", 0.0), py + _float_attr(sp, "y", 0.0))
                tp = geo.find("mxPoint[@as='targetPoint']")
                if tp is not None:
                    target_point = (px + _float_attr(tp, "x", 0.0), py + _float_attr(tp, "y", 0.0))
                arr = geo.find("Array")
                if arr is not None:
                    for pt in arr.findall("mxPoint"):
                        waypoints.append(
                            (px + _float_attr(pt, "x", 0.0), py + _float_attr(pt, "y", 0.0))
                        )

            edge = CellEdge(
                id=cid,
                parent=parent,
                value=val,
                style=style,
                source=cell.get("source"),
                target=cell.get("target"),
                source_point=source_point,
                target_point=target_point,
                waypoints=waypoints,
                raw_cell=cell,
            )
            page.edges.append(edge)
            if cid:
                edge_map[cid] = edge

    # Attach edgeLabel child vertices to their owning edges
    for lbl in pending_edge_labels:
        if lbl.parent and lbl.parent in edge_map:
            edge_map[lbl.parent].labels.append(lbl)

    return page


class DrawioDiagram:
    """Parsed Draw.io document containing one or more pages."""

    def __init__(self, filepath: str):
        self.filepath = filepath
        self.tree = ET.parse(filepath)
        self.root = self.tree.getroot()
        self.pages: List[DiagramPage] = []

        if self.root.tag == "mxGraphModel":
            self.pages.append(_parse_page(self.root, name="Page-1", diagram_id="page-1"))
        else:
            diagrams = self.root.findall("diagram")
            if not diagrams:
                gm = self.root.find(".//mxGraphModel")
                if gm is not None:
                    self.pages.append(_parse_page(gm, name="Page-1", diagram_id="page-1"))
                else:
                    raise ValueError(
                        f"No <diagram> or <mxGraphModel> found in {filepath}"
                    )
            else:
                for idx, diag in enumerate(diagrams, start=1):
                    name = diag.get("name") or f"Page-{idx}"
                    diag_id = diag.get("id") or f"page-{idx}"
                    gm = _decode_diagram_model(diag, filepath)
                    self.pages.append(_parse_page(gm, name=name, diagram_id=diag_id))

        first = self.pages[0]
        # Backwards-compatible convenience attributes proxying the first page
        self.page_w: float = first.page_w
        self.page_h: float = first.page_h
        self.math: bool = first.math
        self.boxes: Dict[str, BBox] = first.boxes
        self.swimlanes: List[CellNode] = first.swimlanes
        self.normal_cells: List[CellNode] = first.normal_cells
        self.edges: List[CellEdge] = first.edges
