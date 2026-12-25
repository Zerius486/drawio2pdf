# -*- coding: utf-8 -*-
import json
from pathlib import Path

from drawio_renderer.builder import DrawioBuilder
from drawio_renderer.crossing_checker import (
    check_diagram_crossings,
    check_diagram_layout,
    segments_relation,
)


def test_segments_relation_cases():
    # Proper crossing
    kind, pt, _ = segments_relation(((0, 0), (10, 10)), ((0, 10), (10, 0)))
    assert kind == "crossing"
    assert pt is not None
    assert abs(pt[0] - 5.0) < 1e-3 and abs(pt[1] - 5.0) < 1e-3

    # T-junction
    kind, pt, _ = segments_relation(((0, 5), (10, 5)), ((5, 0), (5, 5)))
    assert kind == "crossing"
    assert pt is not None
    assert abs(pt[0] - 5.0) < 1e-3 and abs(pt[1] - 5.0) < 1e-3

    # Collinear overlap
    kind, _, bbox = segments_relation(((0, 0), (10, 0)), ((5, 0), (15, 0)))
    assert kind == "overlap"
    assert bbox is not None

    # Shared endpoint only -> none
    kind, _, _ = segments_relation(((0, 0), (10, 0)), ((10, 0), (10, 10)))
    assert kind == "none"


def test_edge_overlap_node_collision_label_overlap_overflow(tmp_path: Path):
    b = DrawioBuilder("Bad", width=400, height=300)
    b.add_node("a", ["A"], 20, 40, 60, 40)
    b.add_node("mid", ["Obstacle"], 140, 35, 80, 50)
    b.add_node("b", ["B"], 280, 40, 60, 40)
    b.add_node("out", ["OutOfBounds"], 380, 270, 80, 60)

    # Edge passes straight through `mid`
    b.add_edge("e1", "a", "b", "Long Overlapping Label One", (1.0, 0.5), (0.0, 0.5))
    # Collinear overlapping edge on same y=60
    b.add_edge("e2", "a", "b", "Long Overlapping Label Two", (1.0, 0.5), (0.0, 0.5))

    p = tmp_path / "bad.drawio"
    b.save(str(p))

    ok, msgs = check_diagram_crossings(str(p))
    assert ok is False
    assert any("overlap" in m.lower() for m in msgs)

    report = check_diagram_layout(str(p))
    assert report.ok is False
    kinds = {iss.kind for iss in report.issues}
    assert "edge_overlap" in kinds
    assert "edge_node_collision" in kinds
    assert "label_overlap" in kinds
    assert "canvas_overflow" in kinds

    parsed = json.loads(report.to_json())
    assert parsed["ok"] is False
    assert parsed["issue_count"] == len(report.issues)
