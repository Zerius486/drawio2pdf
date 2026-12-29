# -*- coding: utf-8 -*-
"""
routing.py
Shared edge routing, shape-boundary intersection, curve sampling,
and label-anchor calculation used by both renderer.py and crossing_checker.py.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .core import BBox, CellEdge, CellNode, DiagramPage, Point

_ORTHO_STYLES = frozenset(
    {"orthogonalEdgeStyle", "elbowEdgeStyle", "entityRelationEdgeStyle"}
)
_EPS = 1e-3


def get_node_shape(style: Dict[str, str]) -> str:
    """Resolve a Draw.io node style dict into a canonical shape identifier."""
    if "swimlane" in style or style.get("shape") == "swimlane":
        return "swimlane"
    if "text" in style and style.get("fillColor", "none").lower() in ("none", "transparent"):
        return "text"
    shape = style.get("shape", "").lower()
    if "rhombus" in style or shape == "rhombus":
        return "rhombus"
    if "cloud" in style or shape == "cloud":
        return "cloud"
    if "ellipse" in style or shape == "ellipse":
        return "ellipse"
    if shape in ("cylinder", "cylinder3", "datastore"):
        return "cylinder"
    if shape == "parallelogram":
        return "parallelogram"
    if "hexagon" in style or shape == "hexagon":
        return "hexagon"
    if "trapezoid" in style or shape == "trapezoid":
        return "trapezoid"
    if "triangle" in style or shape == "triangle":
        return "triangle"
    if shape == "document":
        return "document"
    if shape == "process":
        return "process"
    if shape == "note":
        return "note"
    if style.get("rounded") == "1":
        return "rounded"
    return "rect"


def _parse_float(value: Optional[str]) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _ray_box_intersection(box: BBox, target: Point, shape: str) -> Point:
    """Intersect ray from center of box toward target with the node's boundary."""
    x, y, w, h = box
    cx, cy = x + w / 2.0, y + h / 2.0
    dx = target[0] - cx
    dy = target[1] - cy
    if abs(dx) < _EPS and abs(dy) < _EPS:
        return (cx, cy)

    hw, hh = max(w / 2.0, _EPS), max(h / 2.0, _EPS)
    if shape == "ellipse":
        scale = 1.0 / math.hypot(dx / hw, dy / hh)
        return (cx + dx * scale, cy + dy * scale)
    if shape == "rhombus":
        denom = abs(dx) / hw + abs(dy) / hh
        scale = 1.0 / denom if denom > _EPS else 0.0
        return (cx + dx * scale, cy + dy * scale)
    if shape == "hexagon":
        # Pointed left/right hexagon with bevel width ~0.2 * w
        inset = min(0.25 * w, 20.0)
        poly = [
            (x + inset, y),
            (x + w - inset, y),
            (x + w, cy),
            (x + w - inset, y + h),
            (x + inset, y + h),
            (x, cy),
        ]
        hit = _ray_polygon_intersection((cx, cy), (dx, dy), poly)
        if hit is not None:
            return hit
    if shape == "triangle":
        poly = [(x, y), (x + w, cy), (x, y + h)]
        hit = _ray_polygon_intersection((cx, cy), (dx, dy), poly)
        if hit is not None:
            return hit
    # Default: rectangle / rounded / cylinder / parallelogram bounding box
    tx = hw / abs(dx) if abs(dx) > _EPS else math.inf
    ty = hh / abs(dy) if abs(dy) > _EPS else math.inf
    t = min(tx, ty)
    return (cx + dx * t, cy + dy * t)


def _ray_polygon_intersection(origin: Point, direction: Point, polygon: List[Point]) -> Optional[Point]:
    ox, oy = origin
    dx, dy = direction
    best_t: Optional[float] = None
    n = len(polygon)
    for i in range(n):
        ax, ay = polygon[i]
        bx, by = polygon[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        denom = dx * ey - dy * ex
        if abs(denom) < 1e-9:
            continue
        qpx, qpy = ax - ox, ay - oy
        t = (qpx * ey - qpy * ex) / denom
        u = (qpx * dy - qpy * dx) / denom
        if t > 0.0 and -1e-6 <= u <= 1.0 + 1e-6:
            if best_t is None or t < best_t:
                best_t = t
    if best_t is None:
        return None
    return (ox + dx * best_t, oy + dy * best_t)


def _node_center(box: BBox) -> Point:
    return (box[0] + box[2] / 2.0, box[1] + box[3] / 2.0)


def _is_horiz_exit(style: Dict[str, str], exit_x: Optional[float], exit_y: Optional[float]) -> bool:
    """Determine whether an orthogonal bend exits horizontally before turning vertically."""
    raw_exit_x = style.get("exitX")
    if raw_exit_x is not None:
        val = _parse_float(raw_exit_x)
        if val is not None and (abs(val) < _EPS or abs(val - 1.0) < _EPS):
            return True
    if exit_x is not None and exit_y is not None:
        return abs(exit_y - 0.5) < abs(exit_x - 0.5)
    return False


def _simplify_polyline(points: List[Point]) -> List[Point]:
    """Drop duplicate adjacent points and redundant collinear intermediate vertices."""
    dedup: List[Point] = []
    for pt in points:
        if not dedup or math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > _EPS:
            dedup.append(pt)
    if len(dedup) <= 2:
        return dedup

    simplified: List[Point] = [dedup[0]]
    for i in range(1, len(dedup) - 1):
        p0 = simplified[-1]
        p1 = dedup[i]
        p2 = dedup[i + 1]
        # Collinear vertical or horizontal check
        same_x = abs(p0[0] - p1[0]) < _EPS and abs(p1[0] - p2[0]) < _EPS
        same_y = abs(p0[1] - p1[1]) < _EPS and abs(p1[1] - p2[1]) < _EPS
        if same_x or same_y:
            continue
        simplified.append(p1)
    simplified.append(dedup[-1])
    return simplified


def compute_edge_polyline(edge: CellEdge, page: DiagramPage) -> Tuple[List[Point], bool]:
    """
    Compute the resolved polyline points and whether the edge is curved.

    Returns (points, is_curved). If endpoints cannot be resolved, returns ([], False).
    """
    style = edge.style
    sbox = page.boxes.get(edge.source) if edge.source else None
    tbox = page.boxes.get(edge.target) if edge.target else None

    if sbox is None and edge.source_point is None:
        return ([], False)
    if tbox is None and edge.target_point is None:
        return ([], False)

    exit_x = _parse_float(style.get("exitX"))
    exit_y = _parse_float(style.get("exitY"))
    exit_dx = _parse_float(style.get("exitDx")) or 0.0
    exit_dy = _parse_float(style.get("exitDy")) or 0.0
    entry_x = _parse_float(style.get("entryX"))
    entry_y = _parse_float(style.get("entryY"))
    entry_dx = _parse_float(style.get("entryDx")) or 0.0
    entry_dy = _parse_float(style.get("entryDy")) or 0.0

    waypoints = list(edge.waypoints)

    # Resolve start point
    if sbox is not None:
        if exit_x is not None and exit_y is not None:
            p_start: Point = (
                sbox[0] + exit_x * sbox[2] + exit_dx,
                sbox[1] + exit_y * sbox[3] + exit_dy,
            )
        else:
            ref: Optional[Point] = (
                waypoints[0]
                if waypoints
                else (_node_center(tbox) if tbox is not None else edge.target_point)
            )
            assert ref is not None
            src_node = page.all_nodes.get(edge.source) if edge.source else None
            src_shape = get_node_shape(src_node.style) if src_node is not None else "rect"
            p_start = _ray_box_intersection(sbox, ref, src_shape)
    else:
        assert edge.source_point is not None
        p_start = edge.source_point

    # Resolve end point
    if tbox is not None:
        if entry_x is not None and entry_y is not None:
            p_end: Point = (
                tbox[0] + entry_x * tbox[2] + entry_dx,
                tbox[1] + entry_y * tbox[3] + entry_dy,
            )
        else:
            ref_end: Optional[Point] = (
                waypoints[-1]
                if waypoints
                else (_node_center(sbox) if sbox is not None else edge.source_point)
            )
            assert ref_end is not None
            tgt_node = page.all_nodes.get(edge.target) if edge.target else None
            tgt_shape = get_node_shape(tgt_node.style) if tgt_node is not None else "rect"
            p_end = _ray_box_intersection(tbox, ref_end, tgt_shape)
    else:
        assert edge.target_point is not None
        p_end = edge.target_point

    raw_points: List[Point] = [p_start, *waypoints, p_end]
    is_curved = style.get("curved") == "1"
    edge_style = style.get("edgeStyle", "")
    explicit_anchors = (exit_x is not None and exit_y is not None) or (
        entry_x is not None and entry_y is not None
    )
    use_orthogonal = (
        not is_curved
        and edge_style != "none"
        and (edge_style in _ORTHO_STYLES or (edge_style == "" and explicit_anchors))
    )

    if not use_orthogonal:
        return (_simplify_polyline(raw_points), is_curved)

    horiz_first = _is_horiz_exit(style, exit_x, exit_y)
    poly: List[Point] = [raw_points[0]]
    for i in range(len(raw_points) - 1):
        p1 = raw_points[i]
        p2 = raw_points[i + 1]
        if abs(p1[0] - p2[0]) > _EPS and abs(p1[1] - p2[1]) > _EPS:
            if horiz_first:
                poly.append((p2[0], p1[1]))
            else:
                poly.append((p1[0], p2[1]))
        poly.append(p2)

    return (_simplify_polyline(poly), False)


def compute_bezier_controls(
    points: List[Point],
) -> List[Tuple[Point, Point, Point, Point]]:
    """
    Build smooth cubic Bezier segments through points using Catmull-Rom tangents.
    Returns list of (p0, c1, c2, p3).
    """
    if len(points) < 2:
        return []
    if len(points) == 2:
        p0, p1 = points[0], points[1]
        return [(p0, p0, p1, p1)]

    segs: List[Tuple[Point, Point, Point, Point]] = []
    n = len(points)
    for i in range(n - 1):
        p_prev = points[max(0, i - 1)]
        p0 = points[i]
        p3 = points[i + 1]
        p_next = points[min(n - 1, i + 2)]
        c1 = (p0[0] + (p3[0] - p_prev[0]) / 6.0, p0[1] + (p3[1] - p_prev[1]) / 6.0)
        c2 = (p3[0] - (p_next[0] - p0[0]) / 6.0, p3[1] - (p_next[1] - p0[1]) / 6.0)
        segs.append((p0, c1, c2, p3))
    return segs


def sample_curved_polyline(points: List[Point], samples_per_seg: int = 12) -> List[Point]:
    """Sample cubic Bezier curve into a dense polyline for geometric intersection checks."""
    segs = compute_bezier_controls(points)
    if not segs:
        return points
    out: List[Point] = [segs[0][0]]
    for p0, c1, c2, p3 in segs:
        for k in range(1, samples_per_seg + 1):
            t = k / samples_per_seg
            mt = 1.0 - t
            x = (
                mt * mt * mt * p0[0]
                + 3.0 * mt * mt * t * c1[0]
                + 3.0 * mt * t * t * c2[0]
                + t * t * t * p3[0]
            )
            y = (
                mt * mt * mt * p0[1]
                + 3.0 * mt * mt * t * c1[1]
                + 3.0 * mt * t * t * c2[1]
                + t * t * t * p3[1]
            )
            out.append((x, y))
    return out


def compute_edge_label_anchor(
    poly: List[Point],
    label_node: Optional[CellNode] = None,
) -> Point:
    """
    Compute the anchor center for an edge label pill.

    - If a Draw.io edgeLabel node with relative geometry is provided, map
      rel_x in [-1, 1] along arc length, shift perpendicularly by rel_y, and add offset.
    - For 4-point horizontal-vertical-horizontal Z-jogs between columns, center
      the label on the middle vertical corridor segment.
    - Otherwise place at the midpoint of the longest segment.
    """
    if not poly:
        return (0.0, 0.0)
    if len(poly) == 1:
        return poly[0]

    if label_node is not None and label_node.geometry_relative:
        seg_lens = [
            math.hypot(poly[i + 1][0] - poly[i][0], poly[i + 1][1] - poly[i][1])
            for i in range(len(poly) - 1)
        ]
        total = sum(seg_lens)
        if total > _EPS:
            t = max(0.0, min(1.0, (label_node.rel_x + 1.0) / 2.0))
            dist = t * total
            acc = 0.0
            ax, ay = poly[-1]
            tx, ty = 1.0, 0.0
            for i, slen in enumerate(seg_lens):
                if acc + slen >= dist or i == len(seg_lens) - 1:
                    frac = (dist - acc) / slen if slen > _EPS else 0.0
                    p0, p1 = poly[i], poly[i + 1]
                    ax = p0[0] + frac * (p1[0] - p0[0])
                    ay = p0[1] + frac * (p1[1] - p0[1])
                    if slen > _EPS:
                        tx = (p1[0] - p0[0]) / slen
                        ty = (p1[1] - p0[1]) / slen
                    break
                acc += slen
            nx, ny = -ty, tx
            return (
                ax + nx * label_node.rel_y + label_node.offset[0],
                ay + ny * label_node.rel_y + label_node.offset[1],
            )
        return (
            poly[0][0] + label_node.offset[0],
            poly[0][1] + label_node.offset[1],
        )

    # 4-point H-V-H Z-jog (first and third segments travel in the same horizontal direction):
    # center strictly inside the vertical corridor. C-shaped wrap-around edges fall through to
    # the longest-segment midpoint so wide outer spans carry the label cleanly.
    if (
        len(poly) == 4
        and abs(poly[0][1] - poly[1][1]) < _EPS
        and abs(poly[1][0] - poly[2][0]) < _EPS
        and abs(poly[2][1] - poly[3][1]) < _EPS
        and (poly[1][0] - poly[0][0]) * (poly[3][0] - poly[2][0]) > 0
    ):
        return (poly[1][0], (poly[1][1] + poly[2][1]) / 2.0)

    # Fallback: midpoint of the longest segment
    max_len = -1.0
    mid = poly[0]
    for i in range(len(poly) - 1):
        p0, p1 = poly[i], poly[i + 1]
        slen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if slen > max_len:
            max_len = slen
            mid = ((p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0)
    return mid


def find_edge_crossings_for_jumps(
    resolved_edges: List[Tuple[CellEdge, List[Point], bool]],
) -> Dict[int, List[Tuple[int, Point]]]:
    """
    Find proper crossings between straight/orthogonal edges and attach them
    to the later-drawn edge index so the renderer can draw jumpStyle arcs/gaps.

    Returns {later_edge_idx: [(segment_idx, crossing_point), ...]}.
    """
    jumps: Dict[int, List[Tuple[int, Point]]] = {}
    for i in range(len(resolved_edges)):
        _e1, p1, curved1 = resolved_edges[i]
        if curved1 or len(p1) < 2:
            continue
        for j in range(i + 1, len(resolved_edges)):
            _e2, p2, curved2 = resolved_edges[j]
            if curved2 or len(p2) < 2:
                continue
            for si in range(len(p1) - 1):
                a, b = p1[si], p1[si + 1]
                for sj in range(len(p2) - 1):
                    c, d = p2[sj], p2[sj + 1]
                    denom = (a[0] - b[0]) * (c[1] - d[1]) - (a[1] - b[1]) * (c[0] - d[0])
                    if abs(denom) < 1e-6:
                        continue
                    t = ((a[0] - c[0]) * (c[1] - d[1]) - (a[1] - c[1]) * (c[0] - d[0])) / denom
                    u = -((a[0] - b[0]) * (a[1] - c[1]) - (a[1] - b[1]) * (a[0] - c[0])) / denom
                    # Strict interior crossing away from endpoints so corners don't jump
                    if 0.02 < t < 0.98 and 0.02 < u < 0.98:
                        ix = a[0] + t * (b[0] - a[0])
                        iy = a[1] + t * (b[1] - a[1])
                        seg_len = math.hypot(d[0] - c[0], d[1] - c[1])
                        if seg_len > 14.0:
                            jumps.setdefault(j, []).append((sj, (ix, iy)))
    return jumps
