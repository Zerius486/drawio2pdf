# -*- coding: utf-8 -*-
"""
core.py
XML model parser for Draw.io diagrams (.drawio / .xml).
Extracts canvas dimensions, vertices (cells and swimlanes), styles and edges.
"""

import xml.etree.ElementTree as ET
from typing import Dict, Tuple, List, Optional

def parse_color(hex_str: Optional[str], default=(0.2, 0.2, 0.2)) -> Optional[Tuple[float, float, float]]:
    if not hex_str or hex_str.lower() in ("none", "transparent"):
        return None
    hex_str = hex_str.strip().lstrip("#")
    if len(hex_str) == 3:
        hex_str = "".join([c * 2 for c in hex_str])
    if len(hex_str) == 6:
        try:
            r = int(hex_str[0:2], 16) / 255.0
            g = int(hex_str[2:4], 16) / 255.0
            b = int(hex_str[4:6], 16) / 255.0
            return (r, g, b)
        except ValueError:
            return default
    return default

def parse_style(style_str: str) -> Dict[str, str]:
    styles = {}
    if not style_str:
        return styles
    for part in style_str.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            styles[k.strip()] = v.strip()
        elif part.strip():
            styles[part.strip()] = "1"
    return styles

class DrawioDiagram:
    def __init__(self, filepath: str):
        self.filepath = filepath
        self.tree = ET.parse(filepath)
        self.root = self.tree.getroot()
        
        gm = self.root.find(".//mxGraphModel")
        if gm is not None:
            self.page_w = float(gm.get("pageWidth", 1800))
            self.page_h = float(gm.get("pageHeight", 1100))
            self.math = gm.get("math", "0") == "1"
        else:
            self.page_w = 1800.0
            self.page_h = 1100.0
            self.math = False
            
        self.boxes: Dict[str, Tuple[float, float, float, float]] = {}
        self.swimlanes = []
        self.normal_cells = []
        self.edges = []
        
        self._parse()

    def _parse(self):
        for cell in self.root.iter("mxCell"):
            cid = cell.get("id")
            geo = cell.find("mxGeometry")
            if geo is not None:
                x = float(geo.get("x", 0))
                y = float(geo.get("y", 0))
                w = float(geo.get("width", 0))
                h = float(geo.get("height", 0))
                self.boxes[cid] = (x, y, w, h)
                
            if cell.get("vertex") == "1":
                style = parse_style(cell.get("style", ""))
                if "swimlane" in style:
                    self.swimlanes.append((cell, style, self.boxes.get(cid, (0, 0, 0, 0))))
                else:
                    self.normal_cells.append((cell, style, self.boxes.get(cid, (0, 0, 0, 0))))
            elif cell.get("edge") == "1":
                style = parse_style(cell.get("style", ""))
                self.edges.append((cell, style))
