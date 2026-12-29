# -*- coding: utf-8 -*-
import base64
import re
import subprocess
import urllib.parse
import zlib
from pathlib import Path

import pytest

from drawio_renderer.builder import DrawioBuilder
from drawio_renderer.crossing_checker import check_diagram_layout
from drawio_renderer.fonts import FONT_PRESETS
from drawio_renderer.math_typst import TypstMathEngine
from drawio_renderer.renderer import DrawioPdfRenderer


def _pdf_info(pdf: Path) -> str:
    return subprocess.check_output(["pdfinfo", str(pdf)], text=True)


def _pdf_text(pdf: Path) -> str:
    return subprocess.check_output(["pdftotext", str(pdf), "-"], text=True)


def _pdf_has_raster_images(pdf: Path) -> bool:
    out = subprocess.check_output(["pdfimages", "-list", str(pdf)], text=True)
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    # Header is 2 lines: column names and dashed separator
    return len(lines) > 2


def _make_showcase_diagram(path: Path) -> None:
    b = DrawioBuilder("ShapesAndMath", width=1000, height=700)
    b.add_title("t1", "矢量图形与数学混排测试", r"包含 \(\frac{\hat{\omega}_{k+1} - \bar{\omega}}{\sqrt{M^2 + B^2}}\) 与多形状", 40, 16, 920, 56)
    b.add_swimlane("lane_h", "水平泳道", 40, 90, 660, 540, horizontal=True)
    b.add_swimlane("lane_v", "垂直泳道", 730, 90, 230, 540, horizontal=False, start_size=34)
    b.add_node("n_rect", ["<b>矩形节点</b>", r"\(\mathbf{A} \in \mathbb{R}^{n\times n}\)"], 70, 150, 180, 90, shape="rect")
    b.add_node("n_round", ["<b>圆角节点</b>", r"\(R_k^{-1} + \alpha < \beta\)"], 300, 150, 180, 90, shape="rounded")
    b.add_node("n_rhomb", ["<b>条件判断</b>", r"\(\eta \ge 0.75\)"], 180, 310, 180, 110, shape="rhombus", fill_color="#FEFCE8", stroke_color="#CA8A04")
    b.add_node("n_ell", ["<b>椭圆终态</b>", "完成"], 450, 330, 150, 70, shape="ellipse", fill_color="#DCFCE7", stroke_color="#15803D")
    b.add_node("n_cyl", ["<b>参数库</b>", "SQLite"], 80, 480, 150, 90, shape="cylinder", fill_color="#EFF6FF")
    b.add_node("n_par", ["<b>输入输出</b>", "CSV"], 350, 490, 180, 70, shape="parallelogram", fill_color="#F3E8FF", stroke_color="#7E22CE")
    b.add_edge("e1", "n_rect", "n_round", "正交", (1.0, 0.5), (0.0, 0.5))
    b.add_edge("e2", "n_rhomb", "n_ell", "是", (1.0, 0.5), (0.0, 0.5), curved=True)
    b.add_edge("e3", "n_cyl", "n_par", "读取", (1.0, 0.5), (0.0, 0.5), bidirectional=True, dashed=True)

    b.add_page("Page2", width=500, height=300)
    b.add_node("p2_a", ["<b>第二页节点</b>", r"$$J = \int_{t_1}^{t_2} x^2\,dt$$"], 60, 80, 320, 120, shape="rounded")
    b.save(str(path))


@pytest.mark.parametrize("backend", ["pango", "typst"])
def test_render_showcase_vector_multipage(tmp_path: Path, backend: str):
    if backend == "typst" and not TypstMathEngine.is_available():
        pytest.skip("Typst or Rsvg unavailable")

    src = tmp_path / "showcase.drawio"
    dst = tmp_path / f"showcase_{backend}.pdf"
    _make_showcase_diagram(src)

    renderer = DrawioPdfRenderer(math_backend=backend, inline_dollar=False)
    assert renderer.render(str(src), str(dst)) is True
    assert dst.exists() and dst.stat().st_size > 1000
    assert _pdf_has_raster_images(dst) is False

    info = _pdf_info(dst)
    assert re.search(r"Pages:\s+2", info)
    text = _pdf_text(dst)
    assert "矢量图形与数学混排测试" in text
    assert "第二页节点" in text


def test_render_crop_and_page_selection_and_debug_overlay(tmp_path: Path):
    src = tmp_path / "showcase.drawio"
    _make_showcase_diagram(src)

    cropped = tmp_path / "cropped.pdf"
    r = DrawioPdfRenderer(math_backend="pango", crop=True, margin=12.0)
    assert r.render(str(src), str(cropped), pages=[1]) is True
    info = _pdf_info(cropped)
    assert re.search(r"Pages:\s+1", info)
    m = re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)", info)
    assert m is not None
    # Node on page 2 is 320x120 -> cropped width ~344, height ~144
    assert float(m.group(1)) < 400.0
    assert float(m.group(2)) < 200.0

    # Debug overlay renders cleanly
    debug_pdf = tmp_path / "debug.pdf"
    issues = check_diagram_layout(str(src)).issues
    assert r.render(str(src), str(debug_pdf), debug_issues=issues) is True
    assert debug_pdf.exists() and _pdf_has_raster_images(debug_pdf) is False


def test_render_compressed_drawio_e2e(tmp_path: Path):
    inner = (
        '<mxGraphModel pageWidth="500" pageHeight="260" math="1">'
        "<root>"
        '<mxCell id="0"/><mxCell id="1" parent="0"/>'
        '<mxCell id="a" value="压缩格式测试" style="rounded=1;fillColor=#EFF6FF;strokeColor=#2563EB;" vertex="1" parent="1">'
        '<mxGeometry x="60" y="70" width="220" height="80" as="geometry"/></mxCell>'
        "</root></mxGraphModel>"
    )
    quoted = urllib.parse.quote(inner, safe="")
    comp = zlib.compressobj(level=9, wbits=-15)
    b64 = base64.b64encode(comp.compress(quoted.encode("utf-8")) + comp.flush()).decode("ascii")
    src = tmp_path / "comp.drawio"
    src.write_text(f'<mxfile><diagram id="d1" name="C">{b64}</diagram></mxfile>', encoding="utf-8")

    dst = tmp_path / "comp.pdf"
    r = DrawioPdfRenderer(math_backend="pango")
    assert r.render(str(src), str(dst)) is True
    assert "压缩格式测试" in _pdf_text(dst)
    assert _pdf_has_raster_images(dst) is False


def test_render_v21_visual_features_pdf_and_svg(tmp_path: Path):
    import xml.etree.ElementTree as ET

    b = DrawioBuilder("V21Showcase", width=1200, height=800)
    b.add_title("t", "v2.1.0 视觉增强综合测试", "渐变、13 种图形、胶囊、圆角折线、空心箭头、跳线拱桥、局部着色与悬挂缩进", 40, 14, 1120, 56)

    # New shapes + gradient + capsule
    b.add_node("h1", ["<b>六边形</b>"], 50, 100, 160, 70, shape="hexagon", fill_color="#DBEAFE", gradient_color="#93C5FD", stroke_color="#1D4ED8")
    b.add_node("tr1", ["<b>梯形</b>"], 250, 100, 160, 70, shape="trapezoid", fill_color="#FEF3C7", gradient_color="#FCD34D", stroke_color="#D97706")
    b.add_node("tri1", ["<b>三角</b>"], 450, 100, 120, 80, shape="triangle", fill_color="#DCFCE7", stroke_color="#15803D")
    b.add_node("doc1", ["<b>文档</b>"], 610, 100, 150, 80, shape="document", fill_color="#F3E8FF", stroke_color="#7E22CE")
    b.add_node("proc1", ["<b>子流程</b>"], 800, 100, 160, 70, shape="process", fill_color="#E0F2FE", stroke_color="#0284C7")
    b.add_node("note1", ["<b>便签</b>"], 1000, 100, 150, 80, shape="note", fill_color="#FEF9C3", stroke_color="#CA8A04")
    b.add_node("cld1", ["<b>云端</b>"], 50, 220, 180, 95, shape="cloud", fill_color="#F1F5F9", stroke_color="#475569")

    # Capsule (arcSize=50), hanging indent + inline color/bold + display math auto-center + overflow shrink
    cap_cell = b.add_node("cap", ["<b>全圆角胶囊</b>"], 270, 240, 180, 56, shape="rounded", fill_color="#FCE7F3", stroke_color="#DB2777")
    cap_cell.set("style", cap_cell.get("style", "").replace("arcSize=8", "arcSize=50"))

    b.add_node(
        "rich",
        [
            "<b>富文本与排版精修</b>",
            '• <b>局部加粗</b>：<font color="#DC2626">红色告警</font> 与 <span style="color:#059669;font-weight:bold;">绿色正常</span>，续行应自动悬挂缩进对齐文字起点',
            r"$$J = \int_{t_1}^{t_2} \|\omega - \hat{\omega}\|_2^2\,dt$$",
            "• <b>溢出缩放</b>：当内容较多时自动压缩行距并按比例微缩字号以防裁切",
        ],
        500, 215, 420, 150,
        shape="rounded", fill_color="#FFFFFF", gradient_color="#F8FAFC", stroke_color="#334155",
    )

    # Rounded orthogonal edge + hollow diamond arrow + jump arc crossing
    b.add_node("ea", ["A"], 80, 440, 100, 50)
    b.add_node("eb", ["B"], 460, 580, 100, 50)
    b.add_node("ec", ["C"], 270, 400, 100, 50)
    b.add_node("ed", ["D"], 270, 620, 100, 50)
    b.add_edge("je1", "ea", "eb", "", (1.0, 0.5), (0.0, 0.5), waypoints=[(320, 465), (320, 605)], rounded=True, end_arrow="diamond")
    e_cross = b.add_edge("je2", "ec", "ed", "", (0.5, 1.0), (0.5, 0.0), jump_style="arc", stroke_color="#DC2626")
    e_cross.set("style", e_cross.get("style", "") + "endFill=0;")

    src = tmp_path / "v21.drawio"
    b.save(str(src))

    pdf_out = tmp_path / "v21.pdf"
    r_pdf = DrawioPdfRenderer(math_backend="auto", background="transparent")
    assert r_pdf.render(str(src), str(pdf_out)) is True
    assert pdf_out.exists() and _pdf_has_raster_images(pdf_out) is False
    txt = _pdf_text(pdf_out)
    assert "视觉增强综合测试" in txt
    assert "全圆角胶囊" in txt
    assert "红色告警" in txt

    svg_out = tmp_path / "v21.svg"
    r_svg = DrawioPdfRenderer(math_backend="auto", background="transparent", crop=True, margin=16.0)
    assert r_svg.render(str(src), str(svg_out)) is True
    svg_text = svg_out.read_text(encoding="utf-8")
    assert "<image" not in svg_text.lower()
    ET.fromstring(svg_text)  # must be well-formed XML


@pytest.mark.parametrize("preset_name", sorted(FONT_PRESETS.keys()))
def test_render_all_font_presets_and_node_overrides(tmp_path: Path, preset_name: str):
    b = DrawioBuilder(f"Preset_{preset_name}", width=760, height=340)
    b.add_title("t", f"字体预设 {preset_name}", "多通道标题、正文、等宽代码与删除线测试", 20, 12, 720, 52)
    b.add_node(
        "n1",
        [
            f"<b>预设：{preset_name}</b>",
            '行内代码 <code>drawio2pdf --font-preset</code> 与 <mark>高亮词</mark>',
            '<s>已弃用参数</s> <font face="DejaVu Sans Mono" size="2" color="#2563EB">face/size</font>',
            r"\(\hat{\bm{x}}_k = A \odot B\)",
        ],
        30, 90, 340, 170,
    )
    b.add_node(
        "n2",
        ["节点级 fontFamily 与删除线", "fontStyle=8 覆盖测试"],
        400, 90, 320, 170,
        font_family="DejaVu Sans Mono",
        font_style=8,
        fill_color="#FEF2F2",
        stroke_color="#DC2626",
    )
    src = tmp_path / f"{preset_name}.drawio"
    dst = tmp_path / f"{preset_name}.pdf"
    b.save(str(src))

    renderer = DrawioPdfRenderer(font_preset=preset_name, line_spacing=1.15, math_backend="auto")
    assert renderer.render(str(src), str(dst)) is True
    assert dst.exists() and dst.stat().st_size > 1000
    assert _pdf_has_raster_images(dst) is False
    txt = _pdf_text(dst)
    assert f"字体预设 {preset_name}" in txt
    assert "高亮词" in txt.replace("\n", "")


def test_font_scale_auto_vs_dense_vs_fixed(tmp_path: Path):
    # Spacious diagram should upscale uniformly
    b_sparse = DrawioBuilder("Sparse", width=800, height=400)
    b_sparse.add_node("s1", ["<b>模块一</b>", "简短说明文本"], 40, 60, 320, 140)
    b_sparse.add_node("s2", ["<b>模块二</b>", r"公式 \(x_k = A x_{k-1}\)"], 420, 60, 320, 140)
    p_sparse = tmp_path / "sparse.drawio"
    b_sparse.save(str(p_sparse))

    r_auto = DrawioPdfRenderer(math_backend="pango", font_scale="auto")
    assert r_auto.render(str(p_sparse), str(tmp_path / "sparse.pdf")) is True
    assert r_auto._last_page_scales[0] >= 1.14

    # Fixed override is honored verbatim
    r_fixed = DrawioPdfRenderer(math_backend="pango", font_scale=1.2)
    assert r_fixed.render(str(p_sparse), str(tmp_path / "sparse_fixed.pdf")) is True
    assert r_fixed._last_page_scales == [1.2]

    # Dense diagram stays close to 1.0 without clipping
    b_dense = DrawioBuilder("Dense", width=800, height=300)
    b_dense.add_node(
        "d1",
        [
            "<b>密集卡片</b>",
            "第一行较长说明文字用于测试自动缩放保护阈值",
            "第二行较长说明文字确保不会因为放大而溢出裁切",
            "第三行说明文字继续占用纵向可用高度空间",
            "第四行说明文字模拟真实紧凑状态机节点",
        ],
        40,
        40,
        360,
        130,
    )
    p_dense = tmp_path / "dense.drawio"
    b_dense.save(str(p_dense))

    r_dense = DrawioPdfRenderer(math_backend="pango", font_scale="auto")
    assert r_dense.render(str(p_dense), str(tmp_path / "dense.pdf")) is True
    assert r_dense._last_page_scales[0] <= 1.08
    assert _pdf_has_raster_images(tmp_path / "dense.pdf") is False
