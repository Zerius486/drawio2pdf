# -*- coding: utf-8 -*-
"""
drawio_renderer
High-fidelity mathematical vector PDF renderer for Draw.io diagrams.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any

from .builder import DrawioBuilder
from .core import DiagramPage, DrawioDiagram
from .crossing_checker import (
    LayoutIssue,
    LayoutReport,
    check_diagram_crossings,
    check_diagram_layout,
)
from .fonts import FONT_PRESETS, FontPreset, get_font_preset
from .math_pango import latex_to_pango_markup

if TYPE_CHECKING:
    from .renderer import DrawioPdfRenderer

try:
    __version__ = version("drawio2pdf")
except PackageNotFoundError:
    __version__ = "0.0.0"

__all__ = [
    "__version__",
    "DrawioBuilder",
    "DrawioDiagram",
    "DiagramPage",
    "DrawioPdfRenderer",
    "FONT_PRESETS",
    "FontPreset",
    "LayoutIssue",
    "LayoutReport",
    "get_font_preset",
    "latex_to_pango_markup",
    "check_diagram_crossings",
    "check_diagram_layout",
]


def __getattr__(name: str) -> Any:
    # Lazily load Cairo/Pango/Rsvg so pure-XML checks never require GUI libraries.
    if name == "DrawioPdfRenderer":
        from .renderer import DrawioPdfRenderer

        return DrawioPdfRenderer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
