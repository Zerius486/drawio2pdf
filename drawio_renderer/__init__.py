# -*- coding: utf-8 -*-
"""
drawio_renderer
High-fidelity mathematical vector PDF renderer for Draw.io diagrams.
"""

from .renderer import DrawioPdfRenderer
from .math_pango import latex_to_pango_markup
from .crossing_checker import check_diagram_crossings

__version__ = "1.1.0"
__all__ = [
    "DrawioPdfRenderer",
    "latex_to_pango_markup",
    "check_diagram_crossings",
]
