# -*- coding: utf-8 -*-
import json
import subprocess
import sys
from pathlib import Path

from drawio_renderer.builder import DrawioBuilder


def test_cli_version_and_skywalker_removed():
    ver = subprocess.run(
        [sys.executable, "-m", "drawio_renderer", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "2.0.0" in ver.stdout

    sky = subprocess.run(
        [sys.executable, "-m", "drawio_renderer", "skywalker", "/tmp"],
        capture_output=True,
        text=True,
    )
    assert sky.returncode != 0
    assert "invalid choice" in sky.stderr


def test_cli_check_does_not_import_cairo_or_gi(tmp_path: Path):
    b = DrawioBuilder("Clean", width=400, height=200)
    b.add_node("a", ["A"], 20, 40, 80, 50)
    b.add_node("b", ["B"], 200, 40, 80, 50)
    b.add_edge("e1", "a", "b", "ok", (1.0, 0.5), (0.0, 0.5))
    src = tmp_path / "clean.drawio"
    b.save(str(src))

    code = (
        "import sys; sys.modules['cairo']=None; sys.modules['gi']=None; "
        "sys.modules['typst']=None; "
        "from drawio_renderer.cli import main; "
        f"main(['check', {str(src)!r}, '--format', 'json'])"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    assert data["ok"] is True


def test_cli_batch_check_exits_nonzero_on_failure(tmp_path: Path):
    b = DrawioBuilder("Cross", width=400, height=300)
    b.add_node("n1", ["1"], 20, 20, 60, 40)
    b.add_node("n2", ["2"], 220, 120, 60, 40)
    b.add_node("n3", ["3"], 20, 120, 60, 40)
    b.add_node("n4", ["4"], 220, 20, 60, 40)
    b.add_edge("e1", "n1", "n2", "", (1.0, 0.5), (0.0, 0.5), curved=True)
    b.add_edge("e2", "n3", "n4", "", (1.0, 0.5), (0.0, 0.5), curved=True)
    src = tmp_path / "cross.drawio"
    b.save(str(src))

    out_dir = tmp_path / "pdfs"
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "drawio_renderer",
            "batch",
            str(tmp_path),
            "-o",
            str(out_dir),
            "--check",
            "--math-backend",
            "pango",
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode != 0
    assert (out_dir / "cross.pdf").exists()


def test_cli_convert_command(tmp_path: Path):
    b = DrawioBuilder("Simple", width=400, height=200)
    b.add_node("a", ["Hello"], 40, 50, 120, 60)
    src = tmp_path / "s.drawio"
    dst = tmp_path / "s.pdf"
    b.save(str(src))

    res = subprocess.run(
        [sys.executable, "-m", "drawio_renderer", "convert", str(src), "-o", str(dst)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert dst.exists() and dst.stat().st_size > 500
    assert "Vector PDF generated" in res.stdout
