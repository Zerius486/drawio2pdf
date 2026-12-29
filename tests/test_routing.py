# -*- coding: utf-8 -*-
import math
import xml.etree.ElementTree as ET

from drawio_renderer.core import CellEdge, CellNode, DiagramPage, parse_style
from drawio_renderer.routing import (
    compute_edge_label_anchor,
    compute_edge_polyline,
    get_node_shape,
)


def _make_page_with_nodes(nodes: dict) -> DiagramPage:
    page = DiagramPage(name="P1", diagram_id="p1", page_w=1000, page_h=800, math=True)
    for nid, (x, y, w, h, style_str) in nodes.items():
        node = CellNode(
            id=nid,
            parent="1",
            value=nid,
            style=parse_style(style_str),
            bbox=(x, y, w, h),
            is_swimlane=False,
            is_edge_label=False,
            is_group=False,
            geometry_relative=False,
            rel_x=0.0,
            rel_y=0.0,
            offset=(0.0, 0.0),
            raw_cell=ET.Element("mxCell"),
        )
        page.boxes[nid] = (x, y, w, h)
        page.all_nodes[nid] = node
        page.normal_cells.append(node)
    return page


def test_exit_x_zero_or_one_horizontal_first_regression():
    """Previously `'exitX=0' in style` was always False on parsed style dicts."""
    page = _make_page_with_nodes(
        {
            "a": (0, 0, 100, 100, "rounded=1;"),
            "b": (200, 200, 100, 100, "rounded=1;"),
        }
    )
    # exitX=1, exitY=0.1 -> closer to top than middle, yet explicitly exiting right edge (exitX=1)
    edge = CellEdge(
        id="e1",
        parent="1",
        value="",
        style=parse_style("edgeStyle=orthogonalEdgeStyle;exitX=1;exitY=0.1;entryX=0;entryY=0.5;"),
        source="a",
        target="b",
        source_point=None,
        target_point=None,
        waypoints=[],
    )
    poly, is_curved = compute_edge_polyline(edge, page)
    assert is_curved is False
    assert poly[0] == (100.0, 10.0)
    # Must move horizontally FIRST to x=200 before going down to y=250
    assert poly[1] == (200.0, 10.0)
    assert poly[-1] == (200.0, 250.0)


def test_default_anchor_intersects_shape_boundary():
    page = _make_page_with_nodes(
        {
            "r": (0, 0, 100, 60, "rounded=1;"),
            "d": (200, 0, 100, 60, "rhombus;"),
            "e": (400, 0, 100, 60, "ellipse;"),
        }
    )
    e1 = CellEdge(
        id="e1",
        parent="1",
        value="",
        style=parse_style(""),
        source="r",
        target="d",
        source_point=None,
        target_point=None,
        waypoints=[],
    )
    poly1, _ = compute_edge_polyline(e1, page)
    # Stops at right border of r (100, 30) and left tip of rhombus d (200, 30)
    assert math.isclose(poly1[0][0], 100.0, abs_tol=1e-2)
    assert math.isclose(poly1[1][0], 200.0, abs_tol=1e-2)

    e2 = CellEdge(
        id="e2",
        parent="1",
        value="",
        style=parse_style("curved=1;"),
        source="d",
        target="e",
        source_point=None,
        target_point=None,
        waypoints=[(350.0, 10.0)],
    )
    poly2, curved = compute_edge_polyline(e2, page)
    assert curved is True
    assert len(poly2) == 3


def test_free_endpoint_edge():
    page = _make_page_with_nodes({})
    edge = CellEdge(
        id="free",
        parent="1",
        value="lbl",
        style=parse_style("edgeStyle=none;"),
        source=None,
        target=None,
        source_point=(10.0, 20.0),
        target_point=(110.0, 20.0),
        waypoints=[],
    )
    poly, curved = compute_edge_polyline(edge, page)
    assert curved is False
    assert poly == [(10.0, 20.0), (110.0, 20.0)]


def test_z_jog_label_anchor_centered():
    z_poly = [(0.0, 0.0), (50.0, 0.0), (50.0, 100.0), (100.0, 100.0)]
    assert compute_edge_label_anchor(z_poly) == (50.0, 50.0)

    # C-shaped wrap-around (horizontal segments go opposite directions) uses longest segment midpoint
    c_poly = [(200.0, 100.0), (20.0, 100.0), (20.0, 0.0), (60.0, 0.0)]
    assert compute_edge_label_anchor(c_poly) == (110.0, 100.0)


def test_get_node_shape_mapping():
    assert get_node_shape(parse_style("swimlane;")) == "swimlane"
    assert get_node_shape(parse_style("text;fillColor=none;")) == "text"
    assert get_node_shape(parse_style("rhombus;")) == "rhombus"
    assert get_node_shape(parse_style("ellipse;")) == "ellipse"
    assert get_node_shape(parse_style("ellipse;shape=cloud;whiteSpace=wrap;html=1;")) == "cloud"
    assert get_node_shape(parse_style("shape=cylinder3;")) == "cylinder"
    assert get_node_shape(parse_style("shape=parallelogram;")) == "parallelogram"
    assert get_node_shape(parse_style("rounded=1;")) == "rounded"
    assert get_node_shape(parse_style("rounded=0;")) == "rect"
