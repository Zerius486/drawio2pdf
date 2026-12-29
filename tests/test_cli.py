# -*- coding: utf-8 -*-
import json
import subprocess
import sys
from pathlib import Path

from drawio_renderer import __version__
from drawio_renderer.builder import DrawioBuilder


def test_cli_version_and_skywalker_removed():
    ver = subprocess.run(
        [sys.executable, "-m", "drawio_renderer", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert __version__ in ver.stdout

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


def test_wrapper_script_via_symlink_preserves_cwd(tmp_path: Path):
    repo_wrapper = Path(__file__).resolve().parent.parent / "bin" / "drawio2pdf"
    bin_dir = tmp_path / "bin"
    work_dir = tmp_path / "work"
    bin_dir.mkdir()
    work_dir.mkdir()

    symlink = bin_dir / "drawio2pdf"
    symlink.symlink_to(repo_wrapper)

    b = DrawioBuilder("RelTest", width=400, height=200)
    b.add_node("a", ["Relative"], 40, 50, 120, 60)
    b.save(str(work_dir / "rel.drawio"))

    chk = subprocess.run(
        [str(symlink), "check", "rel.drawio"],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "PASS" in chk.stdout

    cvt = subprocess.run(
        [str(symlink), "convert", "rel.drawio"],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Vector PDF generated" in cvt.stdout
    out_pdf = work_dir / "rel.pdf"
    assert out_pdf.exists() and out_pdf.stat().st_size > 500


def test_cli_svg_and_new_render_options(tmp_path: Path):
    b = DrawioBuilder("Opts", width=400, height=220)
    b.add_node("a", ["<b>SVG Test</b>", r"\(\|x\|_2\)"], 40, 50, 180, 90)
    src = tmp_path / "opts.drawio"
    dst_svg = tmp_path / "opts.svg"
    b.save(str(src))

    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "drawio_renderer",
            "convert",
            str(src),
            "-o",
            str(dst_svg),
            "--transparent",
            "--crop",
            "--math-scale",
            "1.10",
            "--jump-style",
            "arc",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert dst_svg.exists() and dst_svg.stat().st_size > 200
    assert "Vector SVG generated" in res.stdout
    assert "<image" not in dst_svg.read_text(encoding="utf-8").lower()


def test_cli_fonts_subcommand_zero_gui():
    code = (
        "import sys; sys.modules['cairo']=None; sys.modules['gi']=None; "
        "sys.modules['typst']=None; "
        "from drawio_renderer.cli import main; "
        "main(['fonts'])"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    for preset in ("modern", "academic", "ieee", "serif", "handwriting", "mono"):
        assert f"- {preset}:" in res.stdout
    assert "Detected recommended fonts:" in res.stdout


def test_cli_convert_with_font_preset_options(tmp_path: Path):
    b = DrawioBuilder("FontOpts", width=420, height=220)
    b.add_node("a", ["<b>预设测试</b>", "<code>pipx</code> 与 <mark>高亮</mark>"], 40, 50, 220, 90)
    src = tmp_path / "fopts.drawio"
    dst = tmp_path / "fopts.pdf"
    b.save(str(src))

    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "drawio_renderer",
            "convert",
            str(src),
            "-o",
            str(dst),
            "--font-preset",
            "academic",
            "--code-font",
            "DejaVu Sans Mono",
            "--line-spacing",
            "1.2",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert dst.exists() and dst.stat().st_size > 500
    assert "Vector PDF generated" in res.stdout


def test_cli_font_scale_options(tmp_path: Path):
    b = DrawioBuilder("ScaleOpts", width=480, height=240)
    b.add_node("a", ["<b>缩放测试</b>", "内容"], 40, 50, 260, 120)
    src = tmp_path / "sopts.drawio"
    b.save(str(src))

    for mode in ("auto", "1.15"):
        dst = tmp_path / f"sopts_{mode}.pdf"
        res = subprocess.run(
            [
                sys.executable,
                "-m",
                "drawio_renderer",
                "convert",
                str(src),
                "-o",
                str(dst),
                "--font-scale",
                mode,
                "--math-backend",
                "pango",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert dst.exists() and dst.stat().st_size > 500
        assert "Vector PDF generated" in res.stdout
