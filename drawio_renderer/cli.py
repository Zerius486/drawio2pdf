# -*- coding: utf-8 -*-
"""
cli.py
Command-line interface for drawio2pdf.

Subcommands:
  drawio2pdf convert <input.drawio> [-o output.pdf] [options]
  drawio2pdf check <input.drawio> [--format text|json] [--debug-pdf out.pdf]
  drawio2pdf batch <directory> [-r] [-o out_dir] [--check] [-j N] [options]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import glob
import os
import sys
from typing import List, Optional, Tuple

from . import __version__
from .crossing_checker import LayoutReport, check_diagram_layout


def _parse_pages_spec(spec: Optional[str]) -> Optional[List[int]]:
    """Parse 1-based page selector string (e.g. '1,3-4') into sorted 0-based indices."""
    if not spec:
        return None
    indices: List[int] = []
    seen: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a, b = int(a_str.strip()), int(b_str.strip())
            if a < 1 or b < a:
                raise ValueError(f"Invalid page range: {part!r}")
            for p in range(a - 1, b):
                if p not in seen:
                    seen.add(p)
                    indices.append(p)
        else:
            p = int(part)
            if p < 1:
                raise ValueError(f"Page number must be >= 1, got {p}")
            if (p - 1) not in seen:
                seen.add(p - 1)
                indices.append(p - 1)
    return indices or None


def _resolve_bg_arg(args: argparse.Namespace) -> str:
    return "transparent" if args.transparent else args.background


def _make_renderer(args: argparse.Namespace):
    from .renderer import DrawioPdfRenderer

    return DrawioPdfRenderer(
        font_family=args.font,
        math_font=args.math_font,
        math_backend=args.math_backend,
        strict=args.strict,
        crop=args.crop,
        margin=args.margin,
        inline_dollar=args.inline_dollar,
        background=_resolve_bg_arg(args),
        math_scale=args.math_scale,
        jump_style=args.jump_style,
    )


def _add_render_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--font",
        default="Noto Sans CJK SC",
        help="Primary font family (default: Noto Sans CJK SC).",
    )
    parser.add_argument(
        "--math-font",
        default=None,
        help="Math font override (Pango default: DejaVu Serif; Typst default: built-in New Computer Modern Math).",
    )
    parser.add_argument(
        "--math-backend",
        choices=("auto", "typst", "pango"),
        default="auto",
        help="Math rendering backend (default: auto, preferring Typst SVG vectors).",
    )
    parser.add_argument(
        "--crop",
        action="store_true",
        help="Crop each page to the bounding box of its content plus --margin.",
    )
    parser.add_argument(
        "--margin",
        type=float,
        default=16.0,
        help="Margin in points when --crop is enabled (default: 16).",
    )
    parser.add_argument(
        "--inline-dollar",
        action="store_true",
        help="Also parse single $...$ inline LaTeX math delimiters.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail immediately on math/markup errors instead of falling back.",
    )
    parser.add_argument(
        "--background",
        default="auto",
        help="Canvas background: auto (XML or white), white, paper, transparent, or #RRGGBB.",
    )
    parser.add_argument(
        "--transparent",
        action="store_true",
        help="Render with a transparent canvas background (shorthand for --background transparent).",
    )
    parser.add_argument(
        "--math-scale",
        type=float,
        default=1.12,
        help="Optical scale factor for Typst math relative to CJK body font (default: 1.12).",
    )
    parser.add_argument(
        "--jump-style",
        choices=("none", "arc", "gap"),
        default=None,
        help="Override crossing jump style for straight/orthogonal edges (default: per-edge XML style).",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress progress logs.")


def _print_report_text(src: str, report: LayoutReport, quiet: bool = False) -> None:
    if report.ok:
        if not quiet:
            print(f"✓ [PASS] No layout issues in {src}!")
        return
    print(f"✗ [FAIL] Found {len(report.issues)} issue(s) in {src}:", file=sys.stderr)
    for iss in report.issues:
        print(f"  - [{iss.kind}] ({iss.page}) {iss.message}", file=sys.stderr)


def _batch_worker(
    task: Tuple[str, str, str, Optional[str], str, bool, bool, float, bool, str, float, Optional[str], bool]
) -> Tuple[str, str, bool, Optional[str], Optional[LayoutReport]]:
    (
        src,
        dst,
        font,
        math_font,
        math_backend,
        strict,
        crop,
        margin,
        inline_dollar,
        background,
        math_scale,
        jump_style,
        do_check,
    ) = task
    try:
        from .renderer import DrawioPdfRenderer

        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        renderer = DrawioPdfRenderer(
            font_family=font,
            math_font=math_font,
            math_backend=math_backend,
            strict=strict,
            crop=crop,
            margin=margin,
            inline_dollar=inline_dollar,
            background=background,
            math_scale=math_scale,
            jump_style=jump_style,
        )
        ok = renderer.render(src, dst)
        report: Optional[LayoutReport] = check_diagram_layout(src) if do_check else None
        return (src, dst, ok, None, report)
    except Exception as exc:
        return (src, dst, False, str(exc), None)


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        prog="drawio2pdf",
        description="High-fidelity mathematical vector PDF renderer for Draw.io diagrams.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: convert
    convert_p = subparsers.add_parser("convert", help="Convert a .drawio/.xml file to vector PDF or SVG.")
    convert_p.add_argument("input", help="Path to input .drawio or .xml file.")
    convert_p.add_argument(
        "-o",
        "--output",
        help="Path to output .pdf or .svg file (default: input path with .pdf extension).",
    )
    convert_p.add_argument(
        "--pages",
        default=None,
        help="1-based page selector for multi-page documents (e.g. '1,3-4').",
    )
    convert_p.add_argument(
        "--debug-overlay",
        action="store_true",
        help="Overlay detected crossings, overlaps, and collisions in red.",
    )
    _add_render_options(convert_p)

    # Subcommand: check
    check_p = subparsers.add_parser(
        "check",
        help="Verify zero edge crossings, overlaps, collisions, and canvas overflows.",
    )
    check_p.add_argument("input", help="Path to .drawio file to check.")
    check_p.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    check_p.add_argument(
        "--no-node-check",
        action="store_true",
        help="Disable edge-through-node collision detection.",
    )
    check_p.add_argument(
        "--no-label-check",
        action="store_true",
        help="Disable edge label overlap detection.",
    )
    check_p.add_argument(
        "--no-overflow-check",
        action="store_true",
        help="Disable canvas overflow detection.",
    )
    check_p.add_argument(
        "--debug-pdf",
        default=None,
        help="Optional output PDF path with detected issues highlighted in red.",
    )
    check_p.add_argument("-q", "--quiet", action="store_true", help="Suppress pass messages.")

    # Subcommand: batch
    batch_p = subparsers.add_parser(
        "batch",
        help="Batch convert (and optionally verify) all .drawio files in a directory.",
    )
    batch_p.add_argument("dir", help="Directory containing .drawio files.")
    batch_p.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Write PDFs under this directory (default: alongside source files).",
    )
    batch_p.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Recursively scan subdirectories for .drawio files.",
    )
    batch_p.add_argument(
        "--check",
        action="store_true",
        help="Run layout checks on every file and exit non-zero if any check fails.",
    )
    batch_p.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=1,
        help="Parallel worker count for batch rendering (default: 1).",
    )
    batch_p.add_argument(
        "--format",
        choices=("pdf", "svg"),
        default="pdf",
        help="Output vector format for batch conversion (default: pdf).",
    )
    _add_render_options(batch_p)

    args = parser.parse_args(argv)

    if args.command == "convert":
        src = args.input
        if not os.path.exists(src):
            print(f"Error: File not found: {src}", file=sys.stderr)
            sys.exit(1)
        dst = args.output if args.output else os.path.splitext(src)[0] + ".pdf"
        pages = _parse_pages_spec(args.pages)
        debug_issues = check_diagram_layout(src).issues if args.debug_overlay else None
        if not args.quiet:
            print(f"Rendering {src} -> {dst} ...")
        renderer = _make_renderer(args)
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        success = renderer.render(src, dst, pages=pages, debug_issues=debug_issues)
        if success:
            if not args.quiet:
                fmt_label = "SVG" if dst.lower().endswith(".svg") else "PDF"
                print(
                    f"✓ Vector {fmt_label} generated ({renderer.active_math_backend}): {dst}"
                )
        else:
            sys.exit(1)

    elif args.command == "check":
        src = args.input
        if not os.path.exists(src):
            print(f"Error: File not found: {src}", file=sys.stderr)
            sys.exit(1)
        report = check_diagram_layout(
            src,
            check_nodes=not args.no_node_check,
            check_labels=not args.no_label_check,
            check_overflow=not args.no_overflow_check,
        )
        if args.format == "json":
            print(report.to_json())
        else:
            _print_report_text(src, report, quiet=args.quiet)
        if args.debug_pdf:
            from .renderer import DrawioPdfRenderer

            renderer = DrawioPdfRenderer()
            os.makedirs(os.path.dirname(os.path.abspath(args.debug_pdf)), exist_ok=True)
            renderer.render(src, args.debug_pdf, debug_issues=report.issues)
            if not args.quiet and args.format == "text":
                print(f"Debug overlay PDF written to: {args.debug_pdf}")
        if not report.ok:
            sys.exit(1)

    elif args.command == "batch":
        folder = args.dir
        if not os.path.isdir(folder):
            print(f"Error: Directory not found: {folder}", file=sys.stderr)
            sys.exit(1)
        pattern = os.path.join(folder, "**", "*.drawio") if args.recursive else os.path.join(folder, "*.drawio")
        files = sorted(glob.glob(pattern, recursive=args.recursive))
        if not files:
            if not args.quiet:
                print(f"No .drawio files found in {folder}.")
            return

        if not args.quiet:
            print(f"Found {len(files)} .drawio file(s) in {folder}.")

        ext = f".{args.format}"
        bg_arg = _resolve_bg_arg(args)
        tasks = []
        for f in files:
            if args.output_dir:
                rel = os.path.relpath(f, folder)
                out_file = os.path.join(args.output_dir, os.path.splitext(rel)[0] + ext)
            else:
                out_file = os.path.splitext(f)[0] + ext
            tasks.append(
                (
                    f,
                    out_file,
                    args.font,
                    args.math_font,
                    args.math_backend,
                    args.strict,
                    args.crop,
                    args.margin,
                    args.inline_dollar,
                    bg_arg,
                    args.math_scale,
                    args.jump_style,
                    args.check,
                )
            )

        all_ok = True
        jobs = max(1, int(args.jobs))
        if jobs == 1 or len(tasks) == 1:
            results = [_batch_worker(t) for t in tasks]
        else:
            with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
                results = list(pool.map(_batch_worker, tasks))

        for src, dst, ok, err, batch_report in results:
            if err or not ok:
                all_ok = False
                print(f"✗ Failed rendering {src}: {err or 'unknown error'}", file=sys.stderr)
                continue
            if not args.quiet:
                print(f"✓ {os.path.basename(src)} -> {dst}")
            if batch_report is not None:
                if batch_report.ok:
                    if not args.quiet:
                        print("  Layout check: PASS")
                else:
                    all_ok = False
                    print(
                        f"  Layout check: FAIL ({len(batch_report.issues)} issue(s))",
                        file=sys.stderr,
                    )
                    for iss in batch_report.issues:
                        print(f"    - [{iss.kind}] ({iss.page}) {iss.message}", file=sys.stderr)

        if not all_ok:
            sys.exit(1)
        if not args.quiet:
            print("✓ All batch operations completed.")


if __name__ == "__main__":
    main()
