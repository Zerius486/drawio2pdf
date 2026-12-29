# -*- coding: utf-8 -*-
"""
math_ast.py
Recursive-descent LaTeX math AST parser with dual code generators:
- ast_to_pango(): clean, properly escaped Pango Markup (OpenType GPOS combining accents)
- ast_to_typst(): faithful Typst Math source code for high-precision vector rendering
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union

# ---------------------------------------------------------------------------
# AST Node Definitions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Seq:
    items: Tuple["MathNode", ...]


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class Number:
    value: str


@dataclass(frozen=True)
class Text:
    style: str  # "text" | "mathrm" | "operatorname" | "mathsf" | "mathbf" | "mathcal" | "mathbb"
    content: str


@dataclass(frozen=True)
class Symbol:
    cmd: str  # e.g. "\\alpha", "\\sum", "+", "<"
    is_cmd: bool = False


@dataclass(frozen=True)
class Func:
    name: str  # e.g. "sin", "cos", "sign"


@dataclass(frozen=True)
class Space:
    kind: str  # "thin" | "med" | "thick" | "quad" | "qquad" | "neg" | "space"


@dataclass(frozen=True)
class Accent:
    kind: str  # "hat" | "bar" | "overline" | "underline" | "dot" | "ddot" | "tilde" | "vec"
    body: "MathNode"


@dataclass(frozen=True)
class Script:
    base: "MathNode"
    sub: Optional["MathNode"] = None
    sup: Optional["MathNode"] = None


@dataclass(frozen=True)
class Frac:
    num: "MathNode"
    den: "MathNode"


@dataclass(frozen=True)
class Sqrt:
    body: "MathNode"
    index: Optional["MathNode"] = None


@dataclass(frozen=True)
class Delim:
    left: str
    right: str
    body: "MathNode"


@dataclass(frozen=True)
class Matrix:
    env: str  # "bmatrix" | "pmatrix" | "vmatrix" | "Vmatrix" | "Bmatrix" | "matrix" | "cases" | "aligned"
    rows: Tuple[Tuple["MathNode", ...], ...]


@dataclass(frozen=True)
class Binom:
    n: "MathNode"
    k: "MathNode"


@dataclass(frozen=True)
class Stack:
    kind: str  # "overset" | "underset"
    base: "MathNode"
    script: "MathNode"


@dataclass(frozen=True)
class BoldMath:
    body: "MathNode"


MathNode = Union[
    Seq, Var, Number, Text, Symbol, Func, Space, Accent, Script, Frac, Sqrt, Delim, Matrix, Binom, Stack, BoldMath
]


# ---------------------------------------------------------------------------
# Symbol / Function / Style Tables
# ---------------------------------------------------------------------------

_GREEK_PANGO: Dict[str, str] = {
    r"\alpha": "<i>α</i>",
    r"\beta": "<i>β</i>",
    r"\gamma": "<i>γ</i>",
    r"\delta": "<i>δ</i>",
    r"\epsilon": "<i>ε</i>",
    r"\varepsilon": "<i>ε</i>",
    r"\zeta": "<i>ζ</i>",
    r"\eta": "<i>η</i>",
    r"\theta": "<i>θ</i>",
    r"\vartheta": "<i>ϑ</i>",
    r"\iota": "<i>ι</i>",
    r"\kappa": "<i>κ</i>",
    r"\lambda": "<i>λ</i>",
    r"\mu": "<i>μ</i>",
    r"\nu": "<i>ν</i>",
    r"\xi": "<i>ξ</i>",
    r"\pi": "<i>π</i>",
    r"\varpi": "<i>ϖ</i>",
    r"\rho": "<i>ρ</i>",
    r"\varrho": "<i>ϱ</i>",
    r"\sigma": "<i>σ</i>",
    r"\varsigma": "<i>ς</i>",
    r"\tau": "<i>τ</i>",
    r"\upsilon": "<i>υ</i>",
    r"\phi": "<i>φ</i>",
    r"\varphi": "<i>φ</i>",
    r"\chi": "<i>χ</i>",
    r"\psi": "<i>ψ</i>",
    r"\omega": "<i>ω</i>",
    r"\Gamma": "Γ",
    r"\Delta": "Δ",
    r"\Theta": "Θ",
    r"\Lambda": "Λ",
    r"\Xi": "Ξ",
    r"\Pi": "Π",
    r"\Sigma": "Σ",
    r"\Upsilon": "Υ",
    r"\Phi": "Φ",
    r"\Psi": "Ψ",
    r"\Omega": "Ω",
}

_GREEK_TYPST: Dict[str, str] = {
    r"\alpha": "alpha",
    r"\beta": "beta",
    r"\gamma": "gamma",
    r"\delta": "delta",
    r"\epsilon": "epsilon",
    r"\varepsilon": "epsilon.alt",
    r"\zeta": "zeta",
    r"\eta": "eta",
    r"\theta": "theta",
    r"\vartheta": "theta.alt",
    r"\iota": "iota",
    r"\kappa": "kappa",
    r"\lambda": "lambda",
    r"\mu": "mu",
    r"\nu": "nu",
    r"\xi": "xi",
    r"\pi": "pi",
    r"\varpi": "pi.alt",
    r"\rho": "rho",
    r"\varrho": "rho.alt",
    r"\sigma": "sigma",
    r"\varsigma": "sigma.alt",
    r"\tau": "tau",
    r"\upsilon": "upsilon",
    r"\phi": "phi",
    r"\varphi": "phi.alt",
    r"\chi": "chi",
    r"\psi": "psi",
    r"\omega": "omega",
    r"\Gamma": "Gamma",
    r"\Delta": "Delta",
    r"\Theta": "Theta",
    r"\Lambda": "Lambda",
    r"\Xi": "Xi",
    r"\Pi": "Pi",
    r"\Sigma": "Sigma",
    r"\Upsilon": "Upsilon",
    r"\Phi": "Phi",
    r"\Psi": "Psi",
    r"\Omega": "Omega",
}

_SYM_PANGO: Dict[str, str] = {
    r"\sum": "∑",
    r"\prod": "∏",
    r"\int": "∫\u2009",
    r"\oint": "∮\u2009",
    r"\cdot": "·",
    r"\times": "×",
    r"\odot": "⊙",
    r"\otimes": "⊗",
    r"\oplus": "⊕",
    r"\ominus": "⊖",
    r"\oslash": "⊘",
    r"\div": "÷",
    r"\pm": "±",
    r"\mp": "∓",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\approx": "≈",
    r"\sim": "∼",
    r"\equiv": "≡",
    r"\propto": "∝",
    r"\subset": "⊂",
    r"\subseteq": "⊆",
    r"\supset": "⊃",
    r"\supseteq": "⊇",
    r"\cup": "∪",
    r"\cap": "∩",
    r"\setminus": "∖",
    r"\emptyset": "∅",
    r"\varnothing": "∅",
    r"\in": "∈",
    r"\notin": "∉",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\infty": "∞",
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\ell": "ℓ",
    r"\top": "⊤",
    r"\dagger": "†",
    r"\star": "⋆",
    r"\ast": "*",
    r"\triangleq": "≜",
    r"\coloneqq": "≔",
    r"\implies": "⇒",
    r"\iff": "⇔",
    r"\perp": "⊥",
    r"\parallel": "∥",
    r"\circ": "°",
    r"\to": "→",
    r"\rightarrow": "→",
    r"\leftarrow": "←",
    r"\leftrightarrow": "↔",
    r"\Rightarrow": "⇒",
    r"\Leftarrow": "⇐",
    r"\Leftrightarrow": "⇔",
    r"\mapsto": "↦",
    r"\langle": "⟨",
    r"\rangle": "⟩",
    r"\lfloor": "⌊",
    r"\rfloor": "⌋",
    r"\lceil": "⌈",
    r"\rceil": "⌉",
    r"\dots": "…",
    r"\ldots": "…",
    r"\cdots": "⋯",
    r"\vdots": "⋮",
    r"\|": "‖",
    r"\{": "{",
    r"\}": "}",
    r"\_": "_",
    r"\%": "%",
    r"\$": "$",
    r"\&": "&",
    r"\#": "#",
    r"\mid": "|",
}

_SYM_TYPST: Dict[str, str] = {
    "/": "slash",
    "~": "tilde.op",
    "|": "bar.v",
    "%": '"%"',
    "#": '"#"',
    "$": '"$"',
    "&": '"&"',
    r"\sum": "sum",
    r"\prod": "product",
    r"\int": "integral",
    r"\oint": "integral.cont",
    r"\cdot": "dot.op",
    r"\times": "times",
    r"\odot": "dot.o",
    r"\otimes": "times.o",
    r"\oplus": "plus.o",
    r"\ominus": "minus.o",
    r"\oslash": "slash.o",
    r"\div": "div",
    r"\pm": "plus.minus",
    r"\mp": "minus.plus",
    r"\neq": "!=",
    r"\ne": "!=",
    r"\leq": "<=",
    r"\le": "<=",
    r"\geq": ">=",
    r"\ge": ">=",
    r"\approx": "approx",
    r"\sim": "tilde.op",
    r"\equiv": "equiv",
    r"\propto": "prop",
    r"\subset": "subset",
    r"\subseteq": "subset.eq",
    r"\supset": "supset",
    r"\supseteq": "supset.eq",
    r"\cup": "union",
    r"\cap": "inter",
    r"\setminus": "without",
    r"\emptyset": "emptyset",
    r"\varnothing": "emptyset",
    r"\in": "in",
    r"\notin": "in.not",
    r"\forall": "forall",
    r"\exists": "exists",
    r"\infty": "infinity",
    r"\partial": "partial",
    r"\nabla": "nabla",
    r"\ell": "ell",
    r"\top": "top",
    r"\dagger": "dagger",
    r"\star": "star",
    r"\ast": "ast",
    r"\triangleq": "eq.delta",
    r"\coloneqq": "colon.eq",
    r"\implies": "==>",
    r"\iff": "<==>",
    r"\perp": "perp",
    r"\parallel": "parallel",
    r"\circ": "degree",
    r"\to": "arrow.r",
    r"\rightarrow": "arrow.r",
    r"\leftarrow": "arrow.l",
    r"\leftrightarrow": "arrow.l.r",
    r"\Rightarrow": "arrow.r.double",
    r"\Leftarrow": "arrow.l.double",
    r"\Leftrightarrow": "arrow.l.r.double",
    r"\mapsto": "arrow.r.bar",
    r"\langle": "angle.l",
    r"\rangle": "angle.r",
    r"\lfloor": "floor.l",
    r"\rfloor": "floor.r",
    r"\lceil": "ceil.l",
    r"\rceil": "ceil.r",
    r"\dots": "dots",
    r"\ldots": "dots.h",
    r"\cdots": "dots.c",
    r"\vdots": "dots.v",
    r"\|": "bar.v.double",
    r"\{": "brace.l",
    r"\}": "brace.r",
    r"\_": '"_"',
    r"\%": '"%"',
    r"\$": '"$"',
    r"\&": '"&"',
    r"\#": '"#"',
    r"\mid": "bar.v",
}

_FUNCTIONS = frozenset(
    {
        "sin", "cos", "tan", "cot", "sec", "csc",
        "arcsin", "arccos", "arctan",
        "sinh", "cosh", "tanh",
        "log", "ln", "exp", "min", "max", "arg",
        "det", "dim", "lim", "sup", "inf",
        "sign", "mean", "diag", "rank", "round", "sat", "tr",
    }
)

_TYPST_BUILTIN_FUNCS = frozenset(
    {
        "sin", "cos", "tan", "cot", "sec", "csc",
        "arcsin", "arccos", "arctan",
        "sinh", "cosh", "tanh",
        "log", "ln", "exp", "min", "max", "arg",
        "det", "dim", "lim", "sup", "inf",
    }
)

_TEXT_CMDS = frozenset(
    {"text", "mathrm", "operatorname", "mathsf", "mathbf", "mathcal", "mathbb", "boldsymbol"}
)

_ACCENT_CMDS: Dict[str, str] = {
    "hat": "hat",
    "widehat": "hat",
    "bar": "bar",
    "overline": "overline",
    "underline": "underline",
    "dot": "dot",
    "ddot": "ddot",
    "tilde": "tilde",
    "widetilde": "tilde",
    "vec": "vec",
}

_ACCENT_COMBINING: Dict[str, str] = {
    "hat": "\u0302",
    "bar": "\u0304",
    "overline": "\u0304",
    "underline": "\u0332",
    "dot": "\u0307",
    "ddot": "\u0308",
    "tilde": "\u0303",
    "vec": "\u20d7",
}

_ACCENT_TYPST: Dict[str, str] = {
    "hat": "hat",
    "bar": "macron",
    "overline": "overline",
    "underline": "underline",
    "dot": "dot",
    "ddot": "dot.double",
    "tilde": "tilde",
    "vec": "arrow",
}

_BLACKBOARD_MAP: Dict[str, str] = {
    "A": "𝔸", "B": "𝔹", "C": "ℂ", "D": "𝔻", "E": "𝔼", "F": "𝔽", "G": "𝔾",
    "H": "ℍ", "I": "𝕀", "J": "𝕁", "K": "𝕂", "L": "𝕃", "M": "𝕄", "N": "ℕ",
    "O": "𝕆", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "S": "𝕊", "T": "𝕋", "U": "𝕌",
    "V": "𝕍", "W": "𝕎", "X": "𝕏", "Y": "𝕐", "Z": "ℤ",
}

_CAL_MAP: Dict[str, str] = {
    "B": "ℬ", "E": "ℰ", "F": "ℱ", "H": "ℋ", "I": "ℐ", "L": "ℒ", "M": "ℳ", "R": "ℛ",
}

_SKIP_SIZE_CMDS = frozenset(
    {
        "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr",
        "biggl", "biggr", "Biggl", "Biggr", "displaystyle", "textstyle",
        "scriptstyle", "limits",
    }
)

_SPACE_CMDS: Dict[str, str] = {
    r"\,": "thin",
    r"\;": "med",
    r"\:": "med",
    r"\!": "neg",
    r"\ ": "space",
    r"\quad": "quad",
    r"\qquad": "qquad",
}

_DELIM_TYPST: Dict[str, str] = {
    "(": "(",
    ")": ")",
    "[": "[",
    "]": "]",
    r"\{": "brace.l",
    r"\}": "brace.r",
    "{": "brace.l",
    "}": "brace.r",
    "|": "bar.v",
    r"\|": "bar.v.double",
    r"\langle": "angle.l",
    r"\rangle": "angle.r",
    r"\lfloor": "floor.l",
    r"\rfloor": "floor.r",
    r"\lceil": "ceil.l",
    r"\rceil": "ceil.r",
    ".": "",
}

_DELIM_PANGO: Dict[str, str] = {
    "(": "(",
    ")": ")",
    "[": "[",
    "]": "]",
    r"\{": "{",
    r"\}": "}",
    "{": "{",
    "}": "}",
    "|": "|",
    r"\|": "‖",
    r"\langle": "⟨",
    r"\rangle": "⟩",
    r"\lfloor": "⌊",
    r"\rfloor": "⌋",
    r"\lceil": "⌈",
    r"\rceil": "⌉",
    ".": "",
}

_MATRIX_TYPST_DELIM: Dict[str, str] = {
    "bmatrix": "[",
    "pmatrix": "(",
    "vmatrix": "|",
    "Vmatrix": "||",
    "Bmatrix": "{",
    "matrix": "#none",
}


# ---------------------------------------------------------------------------
# Tokenizer & Recursive-Descent Parser
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"""
    (?P<CMD>\\(?:[A-Za-z]+|[^A-Za-z]))
    | (?P<NUMBER>[0-9]+(?:\.[0-9]+)?)
    | (?P<IDENT>[A-Za-z])
    | (?P<LBRACE>\{)
    | (?P<RBRACE>\})
    | (?P<LBRACK>\[)
    | (?P<RBRACK>\])
    | (?P<SUB>_)
    | (?P<SUP>\^)
    | (?P<AMP>&)
    | (?P<SPACE>\s+)
    | (?P<CHAR>.)
    """,
    re.VERBOSE | re.DOTALL,
)


def _unescape_text(raw: str) -> str:
    return (
        raw.replace(r"\{", "{")
        .replace(r"\}", "}")
        .replace(r"\_", "_")
        .replace(r"\%", "%")
        .replace(r"\$", "$")
        .replace(r"\&", "&")
        .replace(r"\#", "#")
        .replace(r"\ ", " ")
    )


class _LatexParser:
    def __init__(self, source: str):
        self.source = source
        self.pos = 0
        self.n = len(source)

    def _eof(self) -> bool:
        return self.pos >= self.n

    def _skip_ws(self) -> None:
        while self.pos < self.n and self.source[self.pos].isspace():
            self.pos += 1

    def _peek_char(self) -> str:
        return self.source[self.pos] if self.pos < self.n else ""

    def _read_raw_brace_group(self) -> str:
        self._skip_ws()
        if self._peek_char() != "{":
            # Read single command or single char
            if self._peek_char() == "\\":
                m = re.match(r"\\(?:[A-Za-z]+|.)", self.source[self.pos:])
                if m:
                    self.pos += len(m.group(0))
                    return m.group(0)
            if not self._eof():
                ch = self.source[self.pos]
                self.pos += 1
                return ch
            return ""

        self.pos += 1  # consume '{'
        start = self.pos
        depth = 1
        while self.pos < self.n and depth > 0:
            ch = self.source[self.pos]
            if ch == "\\" and self.pos + 1 < self.n:
                self.pos += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    raw = self.source[start:self.pos]
                    self.pos += 1
                    return raw
            self.pos += 1
        return self.source[start:self.pos]

    def _read_optional_bracket(self) -> Optional[str]:
        saved = self.pos
        self._skip_ws()
        if self._peek_char() != "[":
            self.pos = saved
            return None
        self.pos += 1
        start = self.pos
        depth = 1
        while self.pos < self.n and depth > 0:
            ch = self.source[self.pos]
            if ch == "\\" and self.pos + 1 < self.n:
                self.pos += 2
                continue
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    raw = self.source[start:self.pos]
                    self.pos += 1
                    return raw
            self.pos += 1
        self.pos = saved
        return None

    def _read_cmd(self) -> str:
        m = _TOKEN_RE.match(self.source, self.pos)
        if m and m.lastgroup == "CMD":
            self.pos = m.end()
            return m.group("CMD")
        ch = self.source[self.pos]
        self.pos += 1
        return ch

    def _read_delim(self) -> str:
        self._skip_ws()
        if self._eof():
            return "."
        if self._peek_char() == "\\":
            return self._read_cmd()
        ch = self.source[self.pos]
        self.pos += 1
        return ch

    def _read_env(self) -> MathNode:
        env = self._read_raw_brace_group().strip()
        end_marker = rf"\end{{{env}}}"
        start = self.pos
        depth = 1
        begin_re = re.compile(r"\\(begin|end)\{" + re.escape(env) + r"\}")
        end_pos = self.n
        body_end = self.n
        for m in begin_re.finditer(self.source, start):
            if m.group(1) == "begin":
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    body_end = m.start()
                    end_pos = m.end()
                    break
        if depth > 0:
            idx = self.source.find(end_marker, start)
            if idx >= 0:
                body_end = idx
                end_pos = idx + len(end_marker)
        raw_body = self.source[start:body_end]
        self.pos = end_pos

        rows_raw = re.split(r"\\\\(?:\s*\[[^\]]*\])?", raw_body)
        parsed_rows: List[Tuple[MathNode, ...]] = []
        for row in rows_raw:
            row = row.strip()
            if not row:
                continue
            cells = [parse_latex(cell.strip()) for cell in _split_unescaped_amp(row)]
            parsed_rows.append(tuple(cells))
        return Matrix(env=env, rows=tuple(parsed_rows))

    def parse_seq(self, stop_at_rbrace: bool = False, stop_at_right: bool = False) -> MathNode:
        items: List[MathNode] = []
        while not self._eof():
            m = _TOKEN_RE.match(self.source, self.pos)
            if m is None:
                break
            kind = m.lastgroup
            val = m.group(0)

            if kind == "SPACE":
                self.pos = m.end()
                continue
            if kind == "RBRACE":
                if stop_at_rbrace:
                    self.pos = m.end()
                    break
                self.pos = m.end()
                continue
            if kind == "CMD" and val == r"\right":
                if stop_at_right:
                    break
                self.pos = m.end()
                self._read_delim()
                continue
            if kind == "SUB":
                self.pos = m.end()
                sub_node = self._parse_script_arg()
                if items:
                    prev = items.pop()
                    if isinstance(prev, Script) and prev.sub is None:
                        items.append(Script(base=prev.base, sub=sub_node, sup=prev.sup))
                    else:
                        items.append(Script(base=prev, sub=sub_node))
                else:
                    items.append(Script(base=Seq(()), sub=sub_node))
                continue
            if kind == "SUP":
                self.pos = m.end()
                sup_node = self._parse_script_arg()
                if items:
                    prev = items.pop()
                    if isinstance(prev, Script) and prev.sup is None:
                        items.append(Script(base=prev.base, sub=prev.sub, sup=sup_node))
                    else:
                        items.append(Script(base=prev, sup=sup_node))
                else:
                    items.append(Script(base=Seq(()), sup=sup_node))
                continue

            atom = self._parse_atom(kind, val, m.end())
            if atom is not None:
                items.append(atom)

        if len(items) == 1:
            return items[0]
        return Seq(tuple(items))

    def _parse_script_arg(self) -> MathNode:
        self._skip_ws()
        if self._eof():
            return Seq(())
        if self._peek_char() == "{":
            self.pos += 1
            return self.parse_seq(stop_at_rbrace=True)
        m = _TOKEN_RE.match(self.source, self.pos)
        if m is None:
            return Seq(())
        # For single digit/letter/command in x_1 or x_\alpha
        if m.lastgroup == "NUMBER":
            ch = m.group(0)[0]
            self.pos += 1
            return Number(ch)
        atom = self._parse_atom(m.lastgroup, m.group(0), m.end())
        return atom if atom is not None else Seq(())

    def _parse_required_arg(self) -> MathNode:
        self._skip_ws()
        if self._eof():
            return Seq(())
        if self._peek_char() == "{":
            self.pos += 1
            return self.parse_seq(stop_at_rbrace=True)
        m = _TOKEN_RE.match(self.source, self.pos)
        if m is None:
            return Seq(())
        atom = self._parse_atom(m.lastgroup, m.group(0), m.end())
        return atom if atom is not None else Seq(())

    def _parse_atom(self, kind: Optional[str], val: str, end: int) -> Optional[MathNode]:
        self.pos = end
        if kind == "LBRACE":
            return self.parse_seq(stop_at_rbrace=True)
        if kind == "NUMBER":
            return Number(val)
        if kind == "IDENT":
            return Var(val)
        if kind == "CMD":
            name = val[1:]
            if name in _SKIP_SIZE_CMDS:
                return None
            if val in _SPACE_CMDS:
                return Space(_SPACE_CMDS[val])
            if name in _TEXT_CMDS:
                raw = self._read_raw_brace_group()
                style = "mathbf" if name == "boldsymbol" else name
                return Text(style=style, content=_unescape_text(raw))
            if name in _ACCENT_CMDS:
                body = self._parse_required_arg()
                return Accent(kind=_ACCENT_CMDS[name], body=body)
            if name == "bm":
                body = self._parse_required_arg()
                return BoldMath(body=body)
            if name in ("frac", "dfrac", "tfrac"):
                num = self._parse_required_arg()
                den = self._parse_required_arg()
                return Frac(num=num, den=den)
            if name == "binom":
                n_node = self._parse_required_arg()
                k_node = self._parse_required_arg()
                return Binom(n=n_node, k=k_node)
            if name in ("overset", "stackrel"):
                top_node = self._parse_required_arg()
                base_node = self._parse_required_arg()
                return Stack(kind="overset", base=base_node, script=top_node)
            if name == "underset":
                bot_node = self._parse_required_arg()
                base_node = self._parse_required_arg()
                return Stack(kind="underset", base=base_node, script=bot_node)
            if name == "sqrt":
                idx_raw = self._read_optional_bracket()
                idx_node = parse_latex(idx_raw) if idx_raw is not None else None
                body = self._parse_required_arg()
                return Sqrt(body=body, index=idx_node)
            if name == "left":
                left_d = self._read_delim()
                inner = self.parse_seq(stop_at_right=True)
                right_d = "."
                if not self._eof() and self.source.startswith(r"\right", self.pos):
                    self.pos += len(r"\right")
                    right_d = self._read_delim()
                return Delim(left=left_d, right=right_d, body=inner)
            if name == "begin":
                return self._read_env()
            if name in _FUNCTIONS:
                return Func(name)
            return Symbol(cmd=val, is_cmd=True)
        if kind in ("LBRACK", "RBRACK", "AMP", "CHAR"):
            return Symbol(cmd=val, is_cmd=False)
        return None


def _split_unescaped_amp(row: str) -> List[str]:
    parts: List[str] = []
    start = 0
    i = 0
    depth = 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and i + 1 < len(row):
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        elif ch == "&" and depth == 0:
            parts.append(row[start:i])
            start = i + 1
        i += 1
    parts.append(row[start:])
    return parts


def parse_latex(expr: str) -> MathNode:
    """Parse a LaTeX math expression (without outer delimiters) into an AST."""
    expr = expr.strip()
    if not expr:
        return Seq(())
    return _LatexParser(expr).parse_seq()


# ---------------------------------------------------------------------------
# Code Generator 1: Pango Markup
# ---------------------------------------------------------------------------


def _esc(s: str) -> str:
    return html.escape(s, quote=False)


def _is_circ_sup(node: Optional[MathNode]) -> bool:
    return isinstance(node, Symbol) and node.cmd == r"\circ"


def _pango_needs_parens(node: MathNode, is_den: bool = False) -> bool:
    plain = _pango_plain_text(node).strip()
    if plain.startswith("(") and plain.endswith(")"):
        return False
    bad = ("+", "−", "-", " ", "\u2009", "\u2005") if is_den else ("+", "−", "-")
    return any(ch in plain for ch in bad)


def _pango_plain_text(node: MathNode) -> str:
    if isinstance(node, Seq):
        return "".join(_pango_plain_text(it) for it in node.items)
    if isinstance(node, Var):
        return node.name
    if isinstance(node, Number):
        return node.value
    if isinstance(node, Text):
        return node.content
    if isinstance(node, Func):
        return node.name
    if isinstance(node, Space):
        return " " if node.kind in ("space", "med", "thick", "quad", "qquad") else ""
    if isinstance(node, Symbol):
        if node.cmd in _GREEK_PANGO:
            return re.sub(r"<[^>]+>", "", _GREEK_PANGO[node.cmd])
        return _SYM_PANGO.get(node.cmd, node.cmd.lstrip("\\"))
    if isinstance(node, Accent):
        return _pango_plain_text(node.body)
    if isinstance(node, Script):
        return _pango_plain_text(node.base)
    if isinstance(node, Frac):
        return f"{_pango_plain_text(node.num)}/{_pango_plain_text(node.den)}"
    if isinstance(node, Sqrt):
        return f"√({_pango_plain_text(node.body)})"
    if isinstance(node, Delim):
        return f"{_DELIM_PANGO.get(node.left, node.left)}{_pango_plain_text(node.body)}{_DELIM_PANGO.get(node.right, node.right)}"
    if isinstance(node, Matrix):
        return " ; ".join(
            ", ".join(_pango_plain_text(c) for c in row) for row in node.rows
        )
    if isinstance(node, Binom):
        return f"C({_pango_plain_text(node.n)}, {_pango_plain_text(node.k)})"
    if isinstance(node, Stack):
        return _pango_plain_text(node.base)
    if isinstance(node, BoldMath):
        return _pango_plain_text(node.body)
    return ""


def _render_pango_inner(node: MathNode, large_op_font: str) -> str:
    if isinstance(node, Seq):
        return "".join(_render_pango_inner(it, large_op_font) for it in node.items)

    if isinstance(node, Var):
        return f"<i>{_esc(node.name)}</i>"

    if isinstance(node, Number):
        return _esc(node.value)

    if isinstance(node, Text):
        esc = _esc(node.content)
        if node.style == "mathbf":
            return f"<b>{esc}</b>"
        if node.style == "mathcal":
            mapped = "".join(_CAL_MAP.get(ch, ch) for ch in node.content)
            if mapped != node.content and len(node.content) == 1:
                return _esc(mapped)
            return f"<i><b>{_esc(mapped)}</b></i>"
        if node.style == "mathbb":
            mapped = "".join(_BLACKBOARD_MAP.get(ch, ch) for ch in node.content)
            return _esc(mapped)
        return esc

    if isinstance(node, Func):
        return _esc(node.name)

    if isinstance(node, Space):
        return {
            "thin": "\u2009",
            "med": "\u2005",
            "thick": "\u2005",
            "quad": "\u2003",
            "qquad": "\u2003\u2003",
            "neg": "",
            "space": " ",
        }.get(node.kind, " ")

    if isinstance(node, Symbol):
        if node.cmd in _GREEK_PANGO:
            return _GREEK_PANGO[node.cmd]
        if node.cmd in _SYM_PANGO:
            sym = _SYM_PANGO[node.cmd]
            if node.cmd in (r"\int", r"\oint"):
                return f"<span font_family='{_esc(large_op_font)}' size='115%'>{sym[0]}</span>{sym[1:]}"
            if node.cmd in (r"\sum", r"\prod"):
                return f"<span font_family='{_esc(large_op_font)}' size='110%'>{sym}</span>"
            return _esc(sym)
        if node.cmd == "-":
            return "−"
        if node.is_cmd:
            return _esc(node.cmd.lstrip("\\"))
        return _esc(node.cmd)

    if isinstance(node, Accent):
        mark = _ACCENT_COMBINING.get(node.kind, "")
        inner = _render_pango_inner(node.body, large_op_font)
        if mark and inner.endswith("</i>") and inner.count("<i>") == 1:
            return inner[:-4] + mark + "</i>"
        return inner + mark

    if isinstance(node, Script):
        base = _render_pango_inner(node.base, large_op_font)
        out = base
        if node.sub is not None:
            out += f"<sub>{_render_pango_inner(node.sub, large_op_font)}</sub>"
        if node.sup is not None:
            if _is_circ_sup(node.sup):
                out += "°"
            else:
                out += f"<sup>{_render_pango_inner(node.sup, large_op_font)}</sup>"
        return out

    if isinstance(node, Frac):
        num_s = _render_pango_inner(node.num, large_op_font)
        den_s = _render_pango_inner(node.den, large_op_font)
        np = _pango_needs_parens(node.num, is_den=False)
        dp = _pango_needs_parens(node.den, is_den=True)
        if np:
            num_s = f"({num_s})"
        if dp:
            den_s = f"({den_s})"
        if np or dp:
            return f"{num_s} / {den_s}"
        return f"{num_s}/{den_s}"

    if isinstance(node, Sqrt):
        inner = _render_pango_inner(node.body, large_op_font)
        prefix = ""
        if node.index is not None:
            prefix = f"<sup>{_render_pango_inner(node.index, large_op_font)}</sup>"
        return f"{prefix}√({inner})"

    if isinstance(node, Delim):
        l_s = _esc(_DELIM_PANGO.get(node.left, node.left.lstrip("\\")))
        r_s = _esc(_DELIM_PANGO.get(node.right, node.right.lstrip("\\")))
        inner = _render_pango_inner(node.body, large_op_font)
        return f"{l_s}{inner}{r_s}"

    if isinstance(node, Matrix):
        row_strs = [
            ", ".join(_render_pango_inner(c, large_op_font) for c in row)
            for row in node.rows
        ]
        if node.env == "bmatrix":
            return "[" + "; ".join(row_strs) + "]"
        if node.env == "pmatrix":
            return "(" + "; ".join(row_strs) + ")"
        if node.env == "vmatrix":
            return "|" + "; ".join(row_strs) + "|"
        if node.env == "Vmatrix":
            return "‖" + "; ".join(row_strs) + "‖"
        if node.env in ("Bmatrix", "cases"):
            return "{" + "; ".join(row_strs) + "}"
        return "; ".join(row_strs)

    if isinstance(node, Binom):
        return f"binom({_render_pango_inner(node.n, large_op_font)}, {_render_pango_inner(node.k, large_op_font)})"

    if isinstance(node, Stack):
        base_s = _render_pango_inner(node.base, large_op_font)
        scr_s = _render_pango_inner(node.script, large_op_font)
        if node.kind == "overset":
            return f"{base_s}<sup>{scr_s}</sup>"
        return f"{base_s}<sub>{scr_s}</sub>"

    if isinstance(node, BoldMath):
        return f"<b>{_render_pango_inner(node.body, large_op_font)}</b>"

    return ""


def ast_to_pango(
    node: MathNode,
    math_font: str = "DejaVu Serif",
    large_op_font: str = "DejaVu Math TeX Gyre",
) -> str:
    """Render a parsed math AST node into valid Pango Markup."""
    inner = _render_pango_inner(node, large_op_font)
    if not inner:
        return ""
    return f"<span font_family='{html.escape(math_font, quote=True)}'>{inner}</span>"


# ---------------------------------------------------------------------------
# Code Generator 2: Typst Math Source
# ---------------------------------------------------------------------------


def _typst_quote_text(s: str) -> str:
    escaped = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _typst_wrap_group(s: str) -> str:
    s = s.strip()
    if not s:
        return '""'
    if len(s) == 1 and (s.isalnum() or s in ("+", "-")):
        return s
    return f"({s})"


def _typst_join(parts: List[str]) -> str:
    out = ""
    for p in parts:
        if not p:
            continue
        if not out:
            out = p
            continue
        # Preserve spacing so adjacent letters never fuse into multi-char Typst identifiers
        prev_ch = out[-1]
        next_ch = p[0]
        if prev_ch.isspace() or next_ch.isspace():
            out += p
        elif prev_ch in ("(", "[", "{") or next_ch in (")", "]", "}", ",", ";", ":"):
            out += p
        else:
            out += " " + p
    return out


def _is_norm_bar(node: MathNode) -> bool:
    return isinstance(node, Symbol) and node.cmd == r"\|"


def _is_norm_bar_script(node: MathNode) -> bool:
    return isinstance(node, Script) and _is_norm_bar(node.base)


def _format_typst_seq(items: Tuple[MathNode, ...]) -> str:
    """Render a sequence while collapsing paired `\\| ... \\|` (and trailing scripts) into `norm(...)`."""
    parts: List[str] = []
    i = 0
    n = len(items)
    while i < n:
        it = items[i]
        if _is_norm_bar(it):
            # Look ahead for matching closing `\|` or `\|` with sub/sup script
            close_idx = -1
            for j in range(i + 1, n):
                cand = items[j]
                if _is_norm_bar(cand) or _is_norm_bar_script(cand):
                    close_idx = j
                    break
            if close_idx != -1 and close_idx > i + 1:
                inner_items = items[i + 1 : close_idx]
                inner_str = _format_typst_seq(inner_items)
                norm_str = f"norm({inner_str})"
                close_node = items[close_idx]
                if isinstance(close_node, Script):
                    if close_node.sub is not None:
                        norm_str += f"_{_typst_wrap_group(ast_to_typst(close_node.sub))}"
                    if close_node.sup is not None:
                        if _is_circ_sup(close_node.sup):
                            norm_str += "^degree"
                        else:
                            norm_str += f"^{_typst_wrap_group(ast_to_typst(close_node.sup))}"
                parts.append(norm_str)
                i = close_idx + 1
                continue
        parts.append(ast_to_typst(it))
        i += 1
    return _typst_join(parts)


def ast_to_typst(node: MathNode) -> str:
    """Compile a parsed LaTeX math AST node into Typst Math syntax."""
    if isinstance(node, Seq):
        return _format_typst_seq(node.items)

    if isinstance(node, Var):
        return node.name

    if isinstance(node, Number):
        return node.value

    if isinstance(node, Text):
        q = _typst_quote_text(node.content)
        if node.style == "mathbf":
            # Keep single/simple words bold italic-free or bold upright
            if re.fullmatch(r"[A-Za-z0-9]+", node.content) and len(node.content) == 1:
                return f"bold({node.content})"
            return f"bold({q})"
        if node.style == "mathcal":
            return f"cal({node.content})" if re.fullmatch(r"[A-Za-z]", node.content) else f"cal({q})"
        if node.style == "mathbb":
            return f"bb({node.content})" if re.fullmatch(r"[A-Za-z]", node.content) else f"bb({q})"
        if node.style == "operatorname":
            return f"op({q})"
        if node.style == "mathsf":
            return f"sans({q})"
        return q

    if isinstance(node, Func):
        if node.name in _TYPST_BUILTIN_FUNCS:
            return node.name
        return f'op("{node.name}")'

    if isinstance(node, Space):
        return {
            "thin": "thin",
            "med": "med",
            "thick": "thick",
            "quad": "quad",
            "qquad": "wide",
            "neg": "h(-0.16em)",
            "space": "space",
        }.get(node.kind, "space")

    if isinstance(node, Symbol):
        if node.cmd in _GREEK_TYPST:
            return _GREEK_TYPST[node.cmd]
        if node.cmd in _SYM_TYPST:
            return _SYM_TYPST[node.cmd]
        if node.is_cmd:
            return _typst_quote_text(node.cmd.lstrip("\\"))
        if node.cmd == '"':
            return '\\"'
        return node.cmd

    if isinstance(node, Accent):
        fn = _ACCENT_TYPST.get(node.kind, node.kind)
        return f"{fn}({ast_to_typst(node.body)})"

    if isinstance(node, Script):
        base_str = ast_to_typst(node.base)
        if isinstance(node.base, (Script, Frac, Seq)):
            if not (isinstance(node.base, Seq) and len(node.base.items) == 0):
                base_str = f"({base_str})"
        out = base_str if base_str else '""'
        if node.sub is not None:
            out += f"_{_typst_wrap_group(ast_to_typst(node.sub))}"
        if node.sup is not None:
            if _is_circ_sup(node.sup):
                out += "^degree"
            else:
                out += f"^{_typst_wrap_group(ast_to_typst(node.sup))}"
        return out

    if isinstance(node, Frac):
        return f"frac({ast_to_typst(node.num)}, {ast_to_typst(node.den)})"

    if isinstance(node, Sqrt):
        body_s = ast_to_typst(node.body)
        if node.index is not None:
            return f"root({ast_to_typst(node.index)}, {body_s})"
        return f"sqrt({body_s})"

    if isinstance(node, Delim):
        body_s = ast_to_typst(node.body)
        if node.left == r"\|" and node.right == r"\|":
            return f"norm({body_s})"
        l_s = _DELIM_TYPST.get(node.left, node.left.lstrip("\\"))
        r_s = _DELIM_TYPST.get(node.right, node.right.lstrip("\\"))
        if not l_s and not r_s:
            return body_s
        if l_s and r_s:
            return f"lr({l_s} {body_s} {r_s})"
        if l_s:
            return f"lr({l_s} {body_s})"
        return f"lr({body_s} {r_s})"

    if isinstance(node, Matrix):
        if node.env == "cases":
            entries = [
                " & quad ".join(
                    re.sub(r",\s*$", "", ast_to_typst(c)) if idx < len(row) - 1 else ast_to_typst(c)
                    for idx, c in enumerate(row)
                )
                for row in node.rows
            ]
            return "cases(" + ", ".join(entries) + ")"
        if node.env == "aligned":
            entries = [
                " & ".join(ast_to_typst(c) for c in row)
                for row in node.rows
            ]
            return " \\ ".join(entries)
        delim = _MATRIX_TYPST_DELIM.get(node.env, "(")
        rows_s = [
            ", ".join(ast_to_typst(c) for c in row)
            for row in node.rows
        ]
        if delim == "#none":
            return f"mat(delim: #none, {'; '.join(rows_s)})"
        return f'mat(delim: "{delim}", {"; ".join(rows_s)})'

    if isinstance(node, Binom):
        return f"binom({ast_to_typst(node.n)}, {ast_to_typst(node.k)})"

    if isinstance(node, Stack):
        base_s = ast_to_typst(node.base)
        scr_s = ast_to_typst(node.script)
        if node.kind == "overset":
            return f"limits({base_s})^{_typst_wrap_group(scr_s)}"
        return f"limits({base_s})_{_typst_wrap_group(scr_s)}"

    if isinstance(node, BoldMath):
        return f"bold({ast_to_typst(node.body)})"

    return ""
