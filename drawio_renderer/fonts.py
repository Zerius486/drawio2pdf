# -*- coding: utf-8 -*-
"""
fonts.py
Built-in typography presets and zero-GUI fontconfig discovery/fallback helpers.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Set


@dataclass(frozen=True)
class FontPreset:
    name: str
    description: str
    body_font: str
    heading_font: str
    code_font: str
    math_font_typst: Optional[str]
    math_font_pango: str
    math_scale: float = 1.08


FONT_PRESETS: Dict[str, FontPreset] = {
    "modern": FontPreset(
        name="modern",
        description="Modern clean sans-serif (Ubuntu Sans + Noto Sans CJK)",
        body_font="Ubuntu Sans, Noto Sans CJK SC, DejaVu Sans",
        heading_font="Ubuntu Sans, Noto Sans CJK SC, DejaVu Sans",
        code_font="JetBrains Mono, Noto Sans Mono, DejaVu Sans Mono",
        math_font_typst=None,
        math_font_pango="DejaVu Serif",
        math_scale=1.08,
    ),
    "academic": FontPreset(
        name="academic",
        description="Academic paper serif (Libertinus Serif + Libertinus Math)",
        body_font="Libertinus Serif, Noto Serif CJK SC, DejaVu Serif",
        heading_font="Libertinus Serif, Noto Serif CJK SC, DejaVu Serif",
        code_font="JetBrains Mono, DejaVu Sans Mono",
        math_font_typst="Libertinus Math",
        math_font_pango="Libertinus Serif",
        math_scale=1.05,
    ),
    "ieee": FontPreset(
        name="ieee",
        description="IEEE / Times-style compact serif (TeX Gyre Termes)",
        body_font="TeX Gyre Termes, Noto Serif CJK SC, DejaVu Serif",
        heading_font="TeX Gyre Termes, Noto Serif CJK SC, DejaVu Serif",
        code_font="DejaVu Sans Mono",
        math_font_typst="TeX Gyre Termes Math",
        math_font_pango="TeX Gyre Termes",
        math_scale=1.04,
    ),
    "serif": FontPreset(
        name="serif",
        description="Editorial mixed serif (STIX Two Text + LXGW Neo ZhiSong)",
        body_font="STIX Two Text, LXGW Neo ZhiSong, Noto Serif CJK SC, DejaVu Serif",
        heading_font="STIX Two Text, Noto Sans CJK SC, DejaVu Sans",
        code_font="JetBrains Mono, DejaVu Sans Mono",
        math_font_typst="STIX Two Math",
        math_font_pango="STIX Two Text",
        math_scale=1.05,
    ),
    "handwriting": FontPreset(
        name="handwriting",
        description="Sketch / teaching style (LXGW WenKai)",
        body_font="LXGW WenKai, Noto Sans CJK SC, DejaVu Sans",
        heading_font="LXGW WenKai, Noto Sans CJK SC, DejaVu Sans",
        code_font="JetBrains Mono, DejaVu Sans Mono",
        math_font_typst="Libertinus Math",
        math_font_pango="DejaVu Serif",
        math_scale=1.04,
    ),
    "mono": FontPreset(
        name="mono",
        description="Technical / protocol monospace (JetBrains Mono + Noto Sans Mono CJK)",
        body_font="JetBrains Mono, Noto Sans Mono CJK SC, Noto Sans CJK SC, DejaVu Sans Mono",
        heading_font="JetBrains Mono, Noto Sans CJK SC",
        code_font="JetBrains Mono, DejaVu Sans Mono",
        math_font_typst="DejaVu Math TeX Gyre",
        math_font_pango="DejaVu Sans Mono",
        math_scale=1.02,
    ),
}


def get_font_preset(name: str) -> FontPreset:
    """Return a built-in FontPreset by name (case-insensitive)."""
    key = name.strip().lower()
    if key not in FONT_PRESETS:
        valid = ", ".join(sorted(FONT_PRESETS))
        raise ValueError(f"Unknown font preset {name!r}; choose from: {valid}")
    return FONT_PRESETS[key]


def list_installed_fonts() -> Set[str]:
    """
    Query installed font families via `fc-list : family` (zero-GUI).
    Returns an empty set if fontconfig is unavailable.
    """
    try:
        proc = subprocess.run(
            ["fc-list", ":", "family"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except Exception:
        return set()
    if proc.returncode != 0:
        return set()
    families: Set[str] = set()
    for line in proc.stdout.splitlines():
        for part in line.split(","):
            name = part.strip()
            if name:
                families.add(name)
    return families


def _split_font_chain(chain: str) -> List[str]:
    return [part.strip() for part in chain.split(",") if part.strip()]


def resolve_available_font_chain(
    chain: str,
    installed: Optional[Set[str]] = None,
) -> str:
    """
    Filter a comma-separated font fallback chain to fonts present on this host.
    If fontconfig returns no data or zero items match, preserve the original chain
    so Pango can perform system-level fallback.
    """
    items = _split_font_chain(chain)
    if not items:
        return chain
    fams = list_installed_fonts() if installed is None else installed
    if not fams:
        return ", ".join(items)
    lower_map = {f.lower() for f in fams}
    kept = [it for it in items if it.lower() in lower_map]
    return ", ".join(kept) if kept else ", ".join(items)


def resolve_typst_math_font(
    preferred: Optional[str],
    installed: Optional[Set[str]] = None,
) -> Optional[str]:
    """
    Resolve a preferred Typst math font (or comma-separated fallback list) against
    installed fonts. Returns None when unspecified or missing so Typst falls back
    cleanly to its built-in New Computer Modern Math.
    """
    if not preferred or not preferred.strip():
        return None
    items = _split_font_chain(preferred)
    if not items:
        return None
    fams = list_installed_fonts() if installed is None else installed
    if not fams:
        return ", ".join(items)
    lower_map = {f.lower() for f in fams}
    kept = [it for it in items if it.lower() in lower_map]
    return ", ".join(kept) if kept else None


def find_recommended_fonts(installed: Optional[Set[str]] = None) -> Dict[str, List[str]]:
    """Summarize notable installed CJK, monospace, and math fonts for CLI diagnostics."""
    fams = list_installed_fonts() if installed is None else installed
    sorted_fams = sorted(fams)
    cjk_kw = ("cjk", "wenkai", "zhisong", "hei", "song", "kai", "ming", "han sans", "han serif")
    mono_kw = ("jetbrains mono", "fira code", "cascadia", "noto sans mono", "dejavu sans mono", "libertinus mono", "ubuntu mono")
    math_kw = ("math", "stix two", "termes math")

    return {
        "cjk": [f for f in sorted_fams if any(k in f.lower() for k in cjk_kw)],
        "mono": [f for f in sorted_fams if any(k in f.lower() for k in mono_kw)],
        "math": [f for f in sorted_fams if any(k in f.lower() for k in math_kw)],
    }
