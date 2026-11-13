# -*- coding: utf-8 -*-
"""
cli.py
Command-line interface for drawio_renderer.
Usage:
  python -m drawio_renderer convert input.drawio -o output.pdf
  python -m drawio_renderer check input.drawio
  python -m drawio_renderer batch <directory>
  python -m drawio_renderer skywalker <docs_directory>
"""

import argparse
import os
import sys
import glob

from .renderer import DrawioPdfRenderer
from .crossing_checker import check_diagram_crossings
from .skywalker_diagrams import generate_skywalker_diagrams


def main():
    parser = argparse.ArgumentParser(
        prog="drawio2pdf",
        description="High-fidelity mathematical vector PDF renderer for Draw.io diagrams."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: convert
    convert_p = subparsers.add_parser("convert", help="Convert a single .drawio file to vector PDF.")
    convert_p.add_argument("input", help="Path to input .drawio or .xml file.")
    convert_p.add_argument("-o", "--output", help="Path to output .pdf file. Default is input with .pdf extension.")
    convert_p.add_argument("--font", default="Noto Sans CJK SC", help="Primary font family (default: Noto Sans CJK SC).")

    # Subcommand: check
    check_p = subparsers.add_parser("check", help="Verify planar zero-crossing layout on .drawio file.")
    check_p.add_argument("input", help="Path to .drawio file to check.")

    # Subcommand: batch
    batch_p = subparsers.add_parser("batch", help="Batch convert and verify all .drawio files in a folder.")
    batch_p.add_argument("dir", help="Directory containing .drawio files.")
    batch_p.add_argument("--check", action="store_true", help="Also check planar crossings.")
    batch_p.add_argument("--font", default="Noto Sans CJK SC", help="Primary font family.")

    # Subcommand: skywalker
    sky_p = subparsers.add_parser(
        "skywalker",
        help="Generate, verify (zero-crossing), and render the 2 core Skywalker diagrams (.drawio + .pdf)."
    )
    sky_p.add_argument("docs_dir", help="Target docs directory (e.g. /home/zerius/Projects/h7_framework/docs).")
    sky_p.add_argument("--font", default="Noto Sans CJK SC", help="Primary font family.")

    args = parser.parse_args()
    renderer = DrawioPdfRenderer(font_family=args.font if hasattr(args, "font") else "Noto Sans CJK SC")

    if args.command == "convert":
        src = args.input
        if not os.path.exists(src):
            print(f"Error: File not found: {src}", file=sys.stderr)
            sys.exit(1)
        dst = args.output if args.output else os.path.splitext(src)[0] + ".pdf"
        print(f"Rendering {src} -> {dst} ...")
        success = renderer.render(src, dst)
        if success:
            print(f"✓ Vector PDF successfully generated: {dst}")
        else:
            sys.exit(1)

    elif args.command == "check":
        src = args.input
        if not os.path.exists(src):
            print(f"Error: File not found: {src}", file=sys.stderr)
            sys.exit(1)
        ok, crossings = check_diagram_crossings(src)
        if ok:
            print(f"✓ [PASS] ZERO edge crossings in {src}!")
        else:
            print(f"✗ [FAIL] Found {len(crossings)} crossings in {src}:", file=sys.stderr)
            for c in crossings:
                print(f"  - {c}", file=sys.stderr)
            sys.exit(1)

    elif args.command == "batch":
        folder = args.dir
        if not os.path.isdir(folder):
            print(f"Error: Directory not found: {folder}", file=sys.stderr)
            sys.exit(1)
        files = glob.glob(os.path.join(folder, "*.drawio"))
        if not files:
            print(f"No .drawio files found in {folder}.")
            return

        print(f"Found {len(files)} .drawio file(s) in {folder}.")
        for f in sorted(files):
            pdf = os.path.splitext(f)[0] + ".pdf"
            print(f"Converting {os.path.basename(f)} -> {os.path.basename(pdf)} ...")
            renderer.render(f, pdf)
            if args.check:
                ok, crossings = check_diagram_crossings(f)
                status = "PASS (0 crossings)" if ok else f"FAIL ({len(crossings)} crossings)"
                print(f"  Crossing check: {status}")
        print("✓ All batch operations completed.")

    elif args.command == "skywalker":
        docs_dir = args.docs_dir
        files = generate_skywalker_diagrams(docs_dir)
        all_ok = True
        for f in files:
            pdf = os.path.splitext(f)[0] + ".pdf"
            ok, crossings = check_diagram_crossings(f)
            if not ok:
                all_ok = False
                print(f"✗ [FAIL] Found {len(crossings)} crossings in {f}:", file=sys.stderr)
                for c in crossings:
                    print(f"  - {c}", file=sys.stderr)
            else:
                print(f"✓ [PASS] 0 crossings in {os.path.basename(f)}")
            renderer.render(f, pdf)
            print(f"✓ Rendered PDF: {pdf}")
        if not all_ok:
            sys.exit(1)


if __name__ == "__main__":
    main()
