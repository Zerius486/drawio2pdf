# -*- coding: utf-8 -*-
"""
crossing_checker.py
Computational geometry and layout quality checker for Draw.io diagrams.

Detects:
- edge_crossing: proper intersections and T-junctions between edges
- edge_overlap: collinear overlapping segments between edges
- edge_node_collision: edges passing through unrelated node bodies
- label_overlap: edge label pills overlapping nodes or other edge labels
- canvas_overflow: elements extending outside pageWidth / pageHeight

Uses zero GUI/Cairo dependencies so `drawio2pdf check` runs fast everywhere.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .core import BBox, CellEdge, CellNode, DiagramPage, DrawioDiagram, Point
from .math_pango import split_rich_lines
from .routing import (
    compute_edge_label_anchor,
    compute_edge_polyline,
    get_node_shape,
    sample_curved_polyline,
)

EPS = 1e-3
Segment = Tuple[Point, Point]


@dataclass
class LayoutIssue:
    kind: str
    severity: str
    message: str
    elements: List[str] = field(default_factory=list)
    bbox: Optional[BBox] = None
    point: Optional[Point] = None
    page: str = "Page-1"

    def to_dict(self) -> Dict[str, object]:
        out: Dict[str, object] = {
            "kind": self.kind,
            "severity": self.severity,
            "page": self.page,
            "message": self.message,
            "elements": self.elements,
        }
        if self.bbox is not None:
            out["bbox"] = [round(v, 2) for v in self.bbox]
        if self.point is not None:
            out["point"] = [round(v, 2) for v in self.point]
        return out


@dataclass
class LayoutReport:
    issues: List[LayoutIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(iss.severity == "error" for iss in self.issues)

    def to_dict(self) -> Dict[str, object]:
        return {
            "ok": self.ok,
            "issue_count": len(self.issues),
            "issues": [iss.to_dict() for iss in self.issues],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


# ---------------------------------------------------------------------------
# Geometry Primitives
# ---------------------------------------------------------------------------


def _pts_close(a: Point, b: Point, eps: float = EPS) -> bool:
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= eps


def _cross(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(p: Point, a: Point, b: Point, eps: float = EPS) -> bool:
    seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
    if seg_len <= eps:
        return _pts_close(p, a, eps)
    if abs(_cross(a, b, p)) > eps * seg_len:
        return False
    return (
        min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps
        and min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps
    )


def segments_relation(
    s1: Segment,
    s2: Segment,
    eps: float = EPS,
    allow_shared_endpoints: bool = True,
) -> Tuple[str, Optional[Point], Optional[BBox]]:
    """
    Classify the relationship between two 2D line segments.

    Returns (kind, point, bbox) where kind is one of:
    - "none": disjoint, or only share an allowed endpoint without overlapping
    - "crossing": proper crossing, interior vertex touch, or T-junction
    - "overlap": collinear overlapping span of length > eps
    """
    a, b = s1
    c, d = s2
    len1 = math.hypot(b[0] - a[0], b[1] - a[1])
    len2 = math.hypot(d[0] - c[0], d[1] - c[1])
    if len1 <= eps or len2 <= eps:
        return ("none", None, None)

    o1 = _cross(a, b, c)
    o2 = _cross(a, b, d)
    o3 = _cross(c, d, a)
    o4 = _cross(c, d, b)
    tol1 = eps * len1
    tol2 = eps * len2

    # Collinear check
    if abs(o1) <= tol1 and abs(o2) <= tol1 and abs(o3) <= tol2 and abs(o4) <= tol2:
        # Project onto dominant axis
        if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
            lo1, hi1 = sorted((a[0], b[0]))
            lo2, hi2 = sorted((c[0], d[0]))
            ov_lo, ov_hi = max(lo1, lo2), min(hi1, hi2)
            if ov_hi - ov_lo > eps:
                # Reconstruct overlap bbox
                def _y_at(x: float) -> float:
                    t = (x - a[0]) / (b[0] - a[0])
                    return a[1] + t * (b[1] - a[1])

                y1, y2 = _y_at(ov_lo), _y_at(ov_hi)
                return (
                    "overlap",
                    ((ov_lo + ov_hi) / 2.0, (y1 + y2) / 2.0),
                    (ov_lo, min(y1, y2) - 2.0, ov_hi - ov_lo, abs(y2 - y1) + 4.0),
                )
        else:
            lo1, hi1 = sorted((a[1], b[1]))
            lo2, hi2 = sorted((c[1], d[1]))
            ov_lo, ov_hi = max(lo1, lo2), min(hi1, hi2)
            if ov_hi - ov_lo > eps:
                def _x_at(y: float) -> float:
                    t = (y - a[1]) / (b[1] - a[1])
                    return a[0] + t * (b[0] - a[0])

                x1, x2 = _x_at(ov_lo), _x_at(ov_hi)
                return (
                    "overlap",
                    ((x1 + x2) / 2.0, (ov_lo + ov_hi) / 2.0),
                    (min(x1, x2) - 2.0, ov_lo, abs(x2 - x1) + 4.0, ov_hi - ov_lo),
                )
        return ("none", None, None)

    # Shared endpoint check: only ignore when caller explicitly permits (edge start/end anchors)
    shared_pt: Optional[Point] = None
    for p1 in (a, b):
        for p2 in (c, d):
            if _pts_close(p1, p2, eps):
                shared_pt = p1
                break
        if shared_pt is not None:
            break
    if shared_pt is not None:
        if allow_shared_endpoints:
            return ("none", None, None)
        return ("crossing", shared_pt, None)

    # Proper crossing
    if (o1 > tol1) != (o2 > tol1) and (o3 > tol2) != (o4 > tol2):
        # Compute intersection point
        denom = (a[0] - b[0]) * (c[1] - d[1]) - (a[1] - b[1]) * (c[0] - d[0])
        if abs(denom) > 1e-9:
            t = ((a[0] - c[0]) * (c[1] - d[1]) - (a[1] - c[1]) * (c[0] - d[0])) / denom
            ix = a[0] + t * (b[0] - a[0])
            iy = a[1] + t * (b[1] - a[1])
        else:
            ix = (a[0] + b[0] + c[0] + d[0]) / 4.0
            iy = (a[1] + b[1] + c[1] + d[1]) / 4.0
        return ("crossing", (ix, iy), None)

    # T-junction (endpoint of one segment lies strictly inside the other)
    for pt, seg_a, seg_b in ((a, c, d), (b, c, d), (c, a, b), (d, a, b)):
        if _on_segment(pt, seg_a, seg_b, eps):
            return ("crossing", pt, None)

    return ("none", None, None)


def segments_intersect(s1: Segment, s2: Segment, eps: float = EPS) -> bool:
    """Return True if two segments cross (proper/T-junction) or collinearly overlap."""
    kind, _pt, _bbox = segments_relation(s1, s2, eps=eps)
    return kind in ("crossing", "overlap")


def _segment_intersects_bbox(seg: Segment, bbox: BBox) -> bool:
    """Liang-Barsky segment vs axis-aligned rectangle intersection test."""
    (x0, y0), (x1, y1) = seg
    rx, ry, rw, rh = bbox
    if rw <= 0 or rh <= 0:
        return False
    dx = x1 - x0
    dy = y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, x0 - rx),
        (dx, rx + rw - x0),
        (-dy, y0 - ry),
        (dy, ry + rh - y0),
    ):
        if abs(p) <= 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t0 <= t1


def _bbox_overlap_area(b1: BBox, b2: BBox) -> float:
    ix0 = max(b1[0], b2[0])
    iy0 = max(b1[1], b2[1])
    ix1 = min(b1[0] + b1[2], b2[0] + b2[2])
    iy1 = min(b1[1] + b1[3], b2[1] + b2[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    return (ix1 - ix0) * (iy1 - iy0)


def _strip_markup_for_width(line: str) -> str:
    text = re.sub(r"\\\(\s*(.*?)\s*\\\)", lambda m: m.group(1), line)
    text = re.sub(r"\$\$\s*(.*?)\s*\$\$", lambda m: m.group(1), text)
    text = re.sub(r"\\[a-zA-Z]+", "X", text)
    text = re.sub(r"[{}]", "", text)
    text = re.sub(r"</?(?:b|i|u|s|tt|sup|sub|span|strong|em)(?:\s[^>]*)?>", "", text, flags=re.I)
    return text


def _estimate_label_bbox(
    value: str,
    style: Dict[str, str],
    poly: List[Point],
    label_node: Optional[CellNode],
) -> Optional[BBox]:
    lines = split_rich_lines(value)
    if not lines:
        return None
    try:
        fs = float(style.get("fontSize", 8.6))
    except ValueError:
        fs = 8.6
    max_w = 0.0
    for line in lines:
        plain = _strip_markup_for_width(line)
        w = sum(fs * 1.0 if ord(ch) > 127 else fs * 0.56 for ch in plain)
        if w > max_w:
            max_w = w
    pill_w = max_w + 12.0
    pill_h = len(lines) * (fs * 1.4) + 5.0
    cx, cy = compute_edge_label_anchor(poly, label_node=label_node)
    return (cx - pill_w / 2.0, cy - pill_h / 2.0, pill_w, pill_h)


# ---------------------------------------------------------------------------
# Public Checkers
# ---------------------------------------------------------------------------


def _check_page(
    page: DiagramPage,
    check_nodes: bool,
    check_labels: bool,
    check_overflow: bool,
) -> List[LayoutIssue]:
    issues: List[LayoutIssue] = []

    resolved: List[Tuple[CellEdge, List[Point], List[Point]]] = []
    for edge in page.edges:
        poly, is_curved = compute_edge_polyline(edge, page)
        if len(poly) >= 2:
            check_poly = sample_curved_polyline(poly) if is_curved else poly
            resolved.append((edge, poly, check_poly))

    # 1. Edge crossings & collinear overlaps
    for i in range(len(resolved)):
        e1, _p1, cp1 = resolved[i]
        e1_anchors = (cp1[0], cp1[-1])
        for j in range(i + 1, len(resolved)):
            e2, _p2, cp2 = resolved[j]
            e2_anchors = (cp2[0], cp2[-1])
            seen_crossing_pts: List[Point] = []
            for si in range(len(cp1) - 1):
                seg1 = (cp1[si], cp1[si + 1])
                for sj in range(len(cp2) - 1):
                    seg2 = (cp2[sj], cp2[sj + 1])
                    # Only treat a shared endpoint as harmless if it is an actual edge anchor
                    # on both edges (fan-out/fan-in from the same node port).
                    shares_anchor = any(
                        _pts_close(p1, p2)
                        for p1 in e1_anchors
                        for p2 in e2_anchors
                        if (_pts_close(p1, seg1[0]) or _pts_close(p1, seg1[1]))
                        and (_pts_close(p2, seg2[0]) or _pts_close(p2, seg2[1]))
                    )
                    kind, pt, ov_bbox = segments_relation(
                        seg1, seg2, allow_shared_endpoints=shares_anchor
                    )
                    if kind == "crossing":
                        if pt is not None and any(_pts_close(pt, prev, eps=1.0) for prev in seen_crossing_pts):
                            continue
                        if pt is not None:
                            seen_crossing_pts.append(pt)
                        issues.append(
                            LayoutIssue(
                                kind="edge_crossing",
                                severity="error",
                                page=page.name,
                                message=f"Crossing between edge '{e1.id}' and '{e2.id}' at ({pt[0]:.1f}, {pt[1]:.1f})" if pt else f"Crossing between edge '{e1.id}' and '{e2.id}'",
                                elements=[e1.id, e2.id],
                                point=pt,
                            )
                        )
                    elif kind == "overlap":
                        issues.append(
                            LayoutIssue(
                                kind="edge_overlap",
                                severity="error",
                                page=page.name,
                                message=f"Collinear overlap between edge '{e1.id}' and '{e2.id}'",
                                elements=[e1.id, e2.id],
                                point=pt,
                                bbox=ov_bbox,
                            )
                        )

    # Filter visible solid node boxes (ignore swimlanes, groups, borderless text)
    solid_nodes = [
        node
        for node in page.normal_cells
        if get_node_shape(node.style) != "text" and node.bbox[2] > 0 and node.bbox[3] > 0
    ]

    # 2. Edge-node collisions
    if check_nodes:
        for edge, _poly, cp in resolved:
            for node in solid_nodes:
                if node.id and node.id in (edge.source, edge.target):
                    continue
                x, y, w, h = node.bbox
                inset = min(1.5, w / 4.0, h / 4.0)
                shrunk: BBox = (x + inset, y + inset, w - 2.0 * inset, h - 2.0 * inset)
                hit = False
                for si in range(len(cp) - 1):
                    if _segment_intersects_bbox((cp[si], cp[si + 1]), shrunk):
                        hit = True
                        break
                if hit:
                    issues.append(
                        LayoutIssue(
                            kind="edge_node_collision",
                            severity="error",
                            page=page.name,
                            message=f"Edge '{edge.id}' passes through node '{node.id}'",
                            elements=[edge.id, node.id],
                            bbox=node.bbox,
                        )
                    )

    # 3. Label overlaps (label-label and label-node)
    if check_labels:
        label_boxes: List[Tuple[str, BBox]] = []
        for edge, poly, _cp in resolved:
            if edge.value:
                lb = _estimate_label_bbox(edge.value, edge.style, poly, None)
                if lb is not None:
                    label_boxes.append((f"{edge.id}:label", lb))
            for lbl in edge.labels:
                if lbl.value:
                    lb = _estimate_label_bbox(lbl.value, lbl.style, poly, lbl)
                    if lb is not None:
                        label_boxes.append((f"{edge.id}:{lbl.id}", lb))

        for i in range(len(label_boxes)):
            id1, b1 = label_boxes[i]
            for j in range(i + 1, len(label_boxes)):
                id2, b2 = label_boxes[j]
                if _bbox_overlap_area(b1, b2) > 2.0:
                    issues.append(
                        LayoutIssue(
                            kind="label_overlap",
                            severity="error",
                            page=page.name,
                            message=f"Label '{id1}' overlaps label '{id2}'",
                            elements=[id1, id2],
                            bbox=b1,
                        )
                    )
            for node in solid_nodes:
                if _bbox_overlap_area(b1, node.bbox) > 2.0:
                    issues.append(
                        LayoutIssue(
                            kind="label_overlap",
                            severity="error",
                            page=page.name,
                            message=f"Label '{id1}' overlaps node '{node.id}'",
                            elements=[id1, node.id],
                            bbox=b1,
                        )
                    )

    # 4. Canvas overflow
    if check_overflow:
        for node in (*page.swimlanes, *page.normal_cells):
            x, y, w, h = node.bbox
            if w <= 0 and h <= 0:
                continue
            if x < -EPS or y < -EPS or x + w > page.page_w + EPS or y + h > page.page_h + EPS:
                issues.append(
                    LayoutIssue(
                        kind="canvas_overflow",
                        severity="error",
                        page=page.name,
                        message=(
                            f"Element '{node.id}' ({x:.1f},{y:.1f},{x+w:.1f},{y+h:.1f}) "
                            f"exceeds canvas ({page.page_w:.0f}x{page.page_h:.0f})"
                        ),
                        elements=[node.id],
                        bbox=node.bbox,
                    )
                )
        for edge, poly, _cp in resolved:
            for px, py in poly:
                if px < -EPS or py < -EPS or px > page.page_w + EPS or py > page.page_h + EPS:
                    issues.append(
                        LayoutIssue(
                            kind="canvas_overflow",
                            severity="error",
                            page=page.name,
                            message=(
                                f"Edge '{edge.id}' point ({px:.1f},{py:.1f}) "
                                f"exceeds canvas ({page.page_w:.0f}x{page.page_h:.0f})"
                            ),
                            elements=[edge.id],
                            point=(px, py),
                        )
                    )
                    break

    return issues


def check_diagram_layout(
    drawio_path: str,
    check_nodes: bool = True,
    check_labels: bool = True,
    check_overflow: bool = True,
) -> LayoutReport:
    """Run full geometric and layout checks across all pages of a Draw.io diagram."""
    diagram = DrawioDiagram(drawio_path)
    all_issues: List[LayoutIssue] = []
    for page in diagram.pages:
        all_issues.extend(
            _check_page(
                page,
                check_nodes=check_nodes,
                check_labels=check_labels,
                check_overflow=check_overflow,
            )
        )
    return LayoutReport(issues=all_issues)


def check_diagram_crossings(drawio_path: str) -> Tuple[bool, List[str]]:
    """Backwards-compatible check returning (is_planar, crossing_messages)."""
    report = check_diagram_layout(
        drawio_path,
        check_nodes=False,
        check_labels=False,
        check_overflow=False,
    )
    msgs = [iss.message for iss in report.issues]
    return (len(msgs) == 0, msgs)
