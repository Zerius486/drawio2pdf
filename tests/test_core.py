# -*- coding: utf-8 -*-
import base64
import urllib.parse
import zlib
from pathlib import Path

import pytest

from drawio_renderer.core import DrawioDiagram, parse_color, parse_color_rgba, parse_style


def _compress_model(xml_text: str) -> str:
    quoted = urllib.parse.quote(xml_text, safe="")
    comp = zlib.compressobj(level=9, wbits=-15)
    raw = comp.compress(quoted.encode("utf-8")) + comp.flush()
    return base64.b64encode(raw).decode("ascii")


def test_parse_color_variants():
    assert parse_color("#fff") == (1.0, 1.0, 1.0)
    assert parse_color("#00ff00") == (0.0, 1.0, 0.0)
    assert parse_color("none") is None
    assert parse_color("transparent") is None
    assert parse_color("red") == (1.0, 0.0, 0.0)
    assert parse_color("rgb(255, 0, 128)")[:2] == (1.0, 0.0)
    rgba = parse_color_rgba("#11223380")
    assert rgba is not None
    assert abs(rgba[3] - (0x80 / 255.0)) < 1e-3
    assert parse_color_rgba("rgba(0, 0, 255, 0.5)") == (0.0, 0.0, 1.0, 0.5)


def test_parse_style():
    s = parse_style("swimlane;fillColor=#F8FAFC;startSize=32;dashed=1;")
    assert s["swimlane"] == "1"
    assert s["fillColor"] == "#F8FAFC"
    assert s["startSize"] == "32"
    assert s["dashed"] == "1"


def test_compressed_multipage_drawio(tmp_path: Path):
    inner1 = (
        '<mxGraphModel pageWidth="600" pageHeight="400" math="1">'
        "<root>"
        '<mxCell id="0"/><mxCell id="1" parent="0"/>'
        '<mxCell id="n1" value="Alpha" style="rounded=1;" vertex="1" parent="1">'
        '<mxGeometry x="20" y="30" width="100" height="50" as="geometry"/></mxCell>'
        "</root></mxGraphModel>"
    )
    inner2 = (
        '<mxGraphModel pageWidth="800" pageHeight="500" math="0">'
        "<root>"
        '<mxCell id="0"/><mxCell id="1" parent="0"/>'
        '<mxCell id="n2" value="Beta" style="ellipse;" vertex="1" parent="1">'
        '<mxGeometry x="40" y="60" width="120" height="60" as="geometry"/></mxCell>'
        "</root></mxGraphModel>"
    )
    mxfile = (
        "<mxfile>"
        f'<diagram id="d1" name="First">{_compress_model(inner1)}</diagram>'
        f'<diagram id="d2" name="Second">{_compress_model(inner2)}</diagram>'
        "</mxfile>"
    )
    path = tmp_path / "compressed.drawio"
    path.write_text(mxfile, encoding="utf-8")

    diag = DrawioDiagram(str(path))
    assert len(diag.pages) == 2
    assert diag.pages[0].name == "First"
    assert diag.pages[0].page_w == 600.0
    assert diag.pages[0].math is True
    assert diag.pages[0].boxes["n1"] == (20.0, 30.0, 100.0, 50.0)
    assert diag.pages[1].name == "Second"
    assert diag.pages[1].page_w == 800.0
    assert diag.pages[1].boxes["n2"] == (40.0, 60.0, 120.0, 60.0)


def test_corrupt_compressed_diagram_raises(tmp_path: Path):
    path = tmp_path / "bad.drawio"
    path.write_text('<mxfile><diagram id="d1" name="Bad">!!!notbase64!!!</diagram></mxfile>', encoding="utf-8")
    with pytest.raises(ValueError, match="Failed to"):
        DrawioDiagram(str(path))


def test_nested_parent_coords_group_object_and_edgelabel(tmp_path: Path):
    xml = """<mxfile><diagram id="d1" name="Nested"><mxGraphModel pageWidth="900" pageHeight="600">
      <root>
        <mxCell id="0"/><mxCell id="1" parent="0"/>
        <mxCell id="lane" value="Lane" style="swimlane;startSize=30;" vertex="1" parent="1">
          <mxGeometry x="100" y="50" width="500" height="400" as="geometry"/>
        </mxCell>
        <mxCell id="grp" value="" style="group;fillColor=none;strokeColor=none;" vertex="1" parent="lane">
          <mxGeometry x="20" y="40" width="300" height="200" as="geometry"/>
        </mxCell>
        <object label="WrappedNode" id="child_a">
          <mxCell style="rounded=1;" vertex="1" parent="grp">
            <mxGeometry x="10" y="15" width="120" height="60" as="geometry"/>
          </mxCell>
        </object>
        <UserObject label="TargetNode" id="child_b">
          <mxCell style="rounded=1;" vertex="1" parent="lane">
            <mxGeometry x="250" y="55" width="120" height="60" as="geometry"/>
          </mxCell>
        </UserObject>
        <mxCell id="edge1" value="" style="edgeStyle=orthogonalEdgeStyle;exitX=1;exitY=0.5;entryX=0;entryY=0.5;" edge="1" parent="lane" source="child_a" target="child_b">
          <mxGeometry relative="1" as="geometry">
            <Array as="points"><mxPoint x="200" y="85"/></Array>
          </mxGeometry>
        </mxCell>
        <mxCell id="lbl1" value="Signal" style="edgeLabel;html=1;" vertex="1" parent="edge1">
          <mxGeometry x="0" y="-12" relative="1" as="geometry">
            <mxPoint x="5" y="-3" as="offset"/>
          </mxGeometry>
        </mxCell>
      </root>
    </mxGraphModel></diagram></mxfile>"""
    path = tmp_path / "nested.drawio"
    path.write_text(xml, encoding="utf-8")

    diag = DrawioDiagram(str(path))
    p = diag.pages[0]
    # Transparent group must not appear in normal_cells
    assert all(n.id != "grp" for n in p.normal_cells)
    # Absolute coords: lane(100,50) + grp(20,40) + child_a(10,15) = (130, 105)
    assert p.boxes["child_a"] == (130.0, 105.0, 120.0, 60.0)
    assert p.boxes["child_b"] == (350.0, 105.0, 120.0, 60.0)
    assert p.all_nodes["child_a"].value == "WrappedNode"
    assert p.all_nodes["child_b"].value == "TargetNode"
    assert len(p.edges) == 1
    e = p.edges[0]
    assert e.waypoints == [(300.0, 135.0)]
    assert len(e.labels) == 1
    assert e.labels[0].value == "Signal"
    assert e.labels[0].offset == (5.0, -3.0)
    # edgeLabel must NOT be in normal_cells
    assert all(n.id != "lbl1" for n in p.normal_cells)
