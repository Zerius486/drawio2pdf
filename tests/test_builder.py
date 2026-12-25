# -*- coding: utf-8 -*-
import importlib.util
from pathlib import Path

from drawio_renderer import DrawioBuilder, DrawioDiagram, check_diagram_layout


def test_builder_multipage_and_shapes(tmp_path: Path):
    b = DrawioBuilder("One", width=600, height=400)
    b.add_node("n1", ["Start"], 40, 40, 120, 60, shape="ellipse")
    b.add_node("n2", ["Check"], 240, 30, 140, 80, shape="rhombus")
    b.add_edge("e1", "n1", "n2", "go", (1.0, 0.5), (0.0, 0.5))
    b.add_page("Two", width=500, height=300)
    b.add_node("d1", ["DB"], 100, 80, 100, 90, shape="cylinder")
    p = tmp_path / "built.drawio"
    b.save(str(p))

    diag = DrawioDiagram(str(p))
    assert len(diag.pages) == 2
    assert diag.pages[0].name == "One"
    assert diag.pages[1].name == "Two"
    assert check_diagram_layout(str(p)).ok is True


def test_skywalker_example_generates_clean_diagrams(tmp_path: Path):
    ex_path = Path(__file__).resolve().parent.parent / "examples" / "skywalker_diagrams.py"
    spec = importlib.util.spec_from_file_location("skywalker_example", ex_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    files = mod.generate_skywalker_diagrams(str(tmp_path))
    assert len(files) == 2
    for f in files:
        assert Path(f).exists()
        report = check_diagram_layout(f)
        assert report.ok is True, f"Unexpected layout issues in {f}: {report.to_json()}"
