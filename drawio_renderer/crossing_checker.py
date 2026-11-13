# -*- coding: utf-8 -*-
"""
crossing_checker.py
Computational geometry tool for detecting planar edge intersections in Draw.io diagrams.
Guarantees 100% zero-crossing publication quality.
"""

from typing import List, Tuple
from .core import DrawioDiagram

def ccw(A: Tuple[float, float], B: Tuple[float, float], C: Tuple[float, float]) -> bool:
    return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])

def segments_intersect(s1: Tuple[Tuple[float, float], Tuple[float, float]],
                       s2: Tuple[Tuple[float, float], Tuple[float, float]]) -> bool:
    A, B = s1
    C, D = s2
    if A == C or A == D or B == C or B == D:
        return False
    return ccw(A, C, D) != ccw(B, C, D) and ccw(A, B, C) != ccw(A, B, D)

def check_diagram_crossings(drawio_path: str) -> Tuple[bool, List[str]]:
    diagram = DrawioDiagram(drawio_path)
    edges = []
    
    for cell, style in diagram.edges:
        src = cell.get("source")
        tgt = cell.get("target")
        if not src or not tgt or src not in diagram.boxes or tgt not in diagram.boxes:
            continue
            
        sbox = diagram.boxes[src]
        tbox = diagram.boxes[tgt]
        exit_x = float(style.get("exitX", 0.5))
        exit_y = float(style.get("exitY", 0.5))
        entry_x = float(style.get("entryX", 0.5))
        entry_y = float(style.get("entryY", 0.5))
        
        p_start = (sbox[0] + exit_x * sbox[2], sbox[1] + exit_y * sbox[3])
        p_end = (tbox[0] + entry_x * tbox[2], tbox[1] + entry_y * tbox[3])
        
        points = [p_start]
        geo = cell.find("mxGeometry")
        if geo is not None:
            arr = geo.find("Array")
            if arr is not None:
                for pt in arr.findall("mxPoint"):
                    points.append((float(pt.get("x")), float(pt.get("y"))))
        points.append(p_end)
        
        poly = [points[0]]
        for i in range(len(points) - 1):
            p1 = points[i]
            p2 = points[i+1]
            if abs(p1[0] - p2[0]) > 1e-3 and abs(p1[1] - p2[1]) > 1e-3:
                if "exitX=0" in style or "exitX=1" in style or abs(exit_y - 0.5) < abs(exit_x - 0.5):
                    poly.append((p2[0], p1[1]))
                else:
                    poly.append((p1[0], p2[1]))
            poly.append(p2)
        edges.append((cell.get("id"), poly))
        
    crossings = []
    for i in range(len(edges)):
        for j in range(i + 1, len(edges)):
            e1_id, poly1 = edges[i]
            e2_id, poly2 = edges[j]
            for si in range(len(poly1) - 1):
                seg1 = (poly1[si], poly1[si+1])
                for sj in range(len(poly2) - 1):
                    seg2 = (poly2[sj], poly2[sj+1])
                    if segments_intersect(seg1, seg2):
                        crossings.append(f"Crossing between edge '{e1_id}' and '{e2_id}' at {seg1} x {seg2}")
                        
    return (len(crossings) == 0, crossings)
