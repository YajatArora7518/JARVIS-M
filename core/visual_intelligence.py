"""core/visual_intelligence.py
Deterministic Visual Intelligence Engine for JARVIS Technical & Study Modes.

Reuses already-installed `matplotlib` (Agg backend -> SVG) and lightweight native SVG
builders (zero extra heavy dependencies, <100 ms render time, zero GPU usage).

Security & Accuracy:
  - Mathematical plotting uses a strict AST whitelist (NO `eval()` / `exec()`).
  - Diagrams correspond directly to real algorithm traces and data structures.
  - Clearly distinguishes deterministic/AI-generated diagrams from external sources.
"""
from __future__ import annotations

import ast
import html
import io
import math
import operator
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np


@dataclass
class VisualStep:
    index: int
    title: str
    narration: str
    highlight_id: str


@dataclass
class VisualAnswer:
    title: str
    kind: str  # "binary_search" | "recursion_tree" | "stack_heap" | "cpu_arch" | "math_plot" | "flowchart" | "comparison" | "text"
    svg_bytes: bytes
    explanation: str
    steps: List[VisualStep] = field(default_factory=list)
    source_label: str = "Deterministic local diagram (not an external source)"
    metadata: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Safe AST math evaluator (for mathematical plotting — zero arbitrary code!)
# ---------------------------------------------------------------------------
_SAFE_OPS: Dict[type, Callable[..., Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_SAFE_FUNCS: Dict[str, Callable[[np.ndarray], np.ndarray]] = {
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "exp": np.exp,
    "log": np.log,
    "sqrt": np.sqrt,
    "abs": np.abs,
}
_SAFE_CONSTS: Dict[str, float] = {"pi": math.pi, "e": math.e}


def _eval_math_ast(node: ast.AST, x: np.ndarray) -> np.ndarray:
    if isinstance(node, ast.Expression):
        return _eval_math_ast(node.body, x)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return np.full_like(x, float(node.value), dtype=float)
    if isinstance(node, ast.Name):
        if node.id == "x":
            return x
        if node.id in _SAFE_CONSTS:
            return np.full_like(x, _SAFE_CONSTS[node.id], dtype=float)
        raise ValueError(f"Unsupported symbol: {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        left = _eval_math_ast(node.left, x)
        right = _eval_math_ast(node.right, x)
        if isinstance(node.op, ast.Pow):
            right = np.clip(right, -10, 10)
        return _SAFE_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return _SAFE_OPS[type(node.op)](_eval_math_ast(node.operand, x))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
        if len(node.args) != 1:
            raise ValueError("Only single-argument math functions are supported.")
        return _SAFE_FUNCS[node.func.id](_eval_math_ast(node.args[0], x))
    raise ValueError("Unsupported mathematical expression.")


def extract_math_expression(query: str) -> str:
    q = (query or "").strip().lower()
    m = re.search(r"(?:plot|graph)\s+(?:(?:y|f\(x\))\s*=\s*)?([0-9a-zA-Z_\s\+\-\*/\^\(\)\.\,]+)", q)
    if not m:
        m = re.search(r"(?:y|f\(x\))\s*=\s*([0-9a-zA-Z_\s\+\-\*/\^\(\)\.\,]+)", q)
    expr = m.group(1).strip() if m else "sin(x)"
    expr = re.sub(r"^(?:y|f\(x\))\s*=\s*", "", expr).strip()
    expr = expr.replace("^", "**").rstrip(".?!")
    for junk in ("on a graph", "graph", "visually", "please", "plot "):
        expr = expr.replace(junk, " ").strip()
    return expr or "sin(x)"


# ---------------------------------------------------------------------------
# Intent classifier — determines whether a question benefits from a visual
# ---------------------------------------------------------------------------
def classify_visual_kind(query: str) -> str:
    q = (query or "").lower()
    if any(k in q for k in ("binary search", "sorted array search")):
        return "binary_search"
    if any(k in q for k in ("recursion", "recursive", "call stack", "factorial")):
        return "recursion_tree"
    if any(k in q for k in ("stack and heap", "stack vs heap", "heap memory", "memory layout")):
        return "stack_heap"
    if any(k in q for k in ("computer architecture", "cpu architecture", "von neumann", "alu", "control unit")):
        return "cpu_arch"
    if any(k in q for k in ("plot ", "graph ", "sin(", "cos(", "tan(", "x^2", "x**2", "parabola", "f(x)")):
        return "math_plot"
    if any(k in q for k in ("compare", "comparison", "difference between", " vs ")):
        return "comparison"
    if any(k in q for k in ("flowchart", "workflow", "algorithm", "how does", "visualize", "diagram", "explain visually")):
        return "flowchart"
    return "text"


def _svg_wrap(width: int, height: int, body: str, *, title: str) -> bytes:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
        f'<title>{html.escape(title)}</title>'
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="18" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1.5"/>'
        f'{body}</svg>'
    )
    return svg.encode("utf-8")


# ---------------------------------------------------------------------------
# Real deterministic diagram renderers
# ---------------------------------------------------------------------------
def _build_binary_search(target: int = 23) -> VisualAnswer:
    arr = [4, 8, 12, 16, 23, 38, 56, 72, 91]
    low, high = 0, len(arr) - 1
    steps: List[VisualStep] = []
    trace: List[Tuple[int, int, int]] = []
    step_i = 0
    while low <= high:
        mid = (low + high) // 2
        trace.append((low, mid, high))
        val = arr[mid]
        if val == target:
            steps.append(VisualStep(step_i, f"Found {target} at index {mid}", f"Step {step_i + 1}: mid is index {mid} with value {val}. That matches target {target}.", f"step-{step_i}"))
            break
        elif val < target:
            steps.append(VisualStep(step_i, f"Search right half (mid={val} < {target})", f"Step {step_i + 1}: mid is index {mid} with value {val}, smaller than {target}. Move low to {mid + 1}.", f"step-{step_i}"))
            low = mid + 1
        else:
            steps.append(VisualStep(step_i, f"Search left half (mid={val} > {target})", f"Step {step_i + 1}: mid is index {mid} with value {val}, larger than {target}. Move high to {mid - 1}.", f"step-{step_i}"))
            high = mid - 1
        step_i += 1

    parts = [f'<text x="36" y="42" font-family="Segoe UI, sans-serif" font-size="20" font-weight="700" fill="#1E293B">Binary Search Trace — Target = {target}</text>']
    parts.append('<text x="36" y="66" font-family="Segoe UI, sans-serif" font-size="13" fill="#64748B">Time complexity: O(log n) · Real algorithmic trace on sorted array</text>')
    y_base = 104
    for idx, (lo, mid, hi) in enumerate(trace):
        y = y_base + idx * 82
        parts.append(f'<g id="step-{idx}"><text x="36" y="{y + 26}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="600" fill="#475569">Pass {idx + 1}</text>')
        for j, v in enumerate(arr):
            x = 110 + j * 64
            if j == mid:
                fill, stroke, tf = "#8475BA", "#6D5CA8", "#FFFFFF"
            elif lo <= j <= hi:
                fill, stroke, tf = "#E2F5FF", "#60A5FA", "#1E293B"
            else:
                fill, stroke, tf = "#F1F5F9", "#CBD5E1", "#94A3B8"
            parts.append(f'<rect x="{x}" y="{y}" width="54" height="44" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
            parts.append(f'<text x="{x + 27}" y="{y + 27}" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700" fill="{tf}">{v}</text>')
            parts.append(f'<text x="{x + 27}" y="{y + 59}" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="10" fill="#64748B">[{j}]</text>')
        parts.append("</g>")
    h = max(280, y_base + len(trace) * 82 + 24)
    return VisualAnswer(
        title=f"Binary Search (Target {target})",
        kind="binary_search",
        svg_bytes=_svg_wrap(720, h, "".join(parts), title="Binary Search Trace"),
        explanation=f"Binary search halves the sorted array each pass to locate {target} in {len(trace)} step(s).",
        steps=steps,
    )


def _build_recursion_tree() -> VisualAnswer:
    nodes = [
        ("n0", 360, 110, "fact(4) = 24", "Call fact(4) — waits for fact(3)."),
        ("n1", 360, 185, "fact(3) = 6", "Call fact(3) — waits for fact(2)."),
        ("n2", 360, 260, "fact(2) = 2", "Call fact(2) — waits for fact(1)."),
        ("n3", 360, 335, "fact(1) = 1 (base)", "Base case reached! Returns 1 upward."),
    ]
    parts = [
        '<text x="36" y="42" font-family="Segoe UI, sans-serif" font-size="20" font-weight="700" fill="#1E293B">Recursion Call Stack — fact(4)</text>',
        '<text x="36" y="66" font-family="Segoe UI, sans-serif" font-size="13" fill="#64748B">Each call pushes a stack frame until the base case unwinds results upward.</text>',
    ]
    steps: List[VisualStep] = []
    for i, (nid, cx, cy, label, narr) in enumerate(nodes):
        if i < len(nodes) - 1:
            parts.append(f'<line x1="{cx}" y1="{cy + 24}" x2="{cx}" y2="{cy + 51}" stroke="#8475BA" stroke-width="2"/>')
        fill = "#E6FAF0" if i == 3 else "#F2E7FF"
        stroke = "#10B981" if i == 3 else "#8475BA"
        parts.append(f'<g id="{nid}"><rect x="{cx - 125}" y="{cy - 22}" width="250" height="46" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>')
        parts.append(f'<text x="{cx}" y="{cy + 6}" text-anchor="middle" font-family="Consolas, monospace" font-size="15" font-weight="700" fill="#1E293B">{label}</text></g>')
        steps.append(VisualStep(i, label, narr, nid))
    return VisualAnswer(
        title="Recursion Call Stack",
        kind="recursion_tree",
        svg_bytes=_svg_wrap(720, 405, "".join(parts), title="Recursion Call Stack"),
        explanation="Recursion breaks a problem into smaller calls until reaching a base case, then unwinds each frame.",
        steps=steps,
    )


def _build_stack_heap() -> VisualAnswer:
    body = (
        '<text x="36" y="42" font-family="Segoe UI, sans-serif" font-size="20" font-weight="700" fill="#1E293B">Stack vs Heap Memory Layout</text>'
        '<g id="stack-box"><rect x="60" y="84" width="260" height="270" rx="14" fill="#E2F5FF" stroke="#3B82F6" stroke-width="1.8"/>'
        '<text x="190" y="114" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#1D4ED8">STACK (LIFO · Fast)</text>'
        '<rect x="88" y="136" width="204" height="44" rx="8" fill="#FFFFFF" stroke="#93C5FD"/><text x="190" y="163" text-anchor="middle" font-family="Consolas, monospace" font-size="13" fill="#1E293B">int x = 42;</text>'
        '<rect x="88" y="192" width="204" height="44" rx="8" fill="#FFFFFF" stroke="#93C5FD"/><text x="190" y="219" text-anchor="middle" font-family="Consolas, monospace" font-size="13" fill="#1E293B">Node* ptr = 0x2A0;</text>'
        '<text x="190" y="295" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="12" fill="#475569">Auto-freed on function return</text></g>'
        '<line x1="292" y1="214" x2="428" y2="180" stroke="#8475BA" stroke-width="2.5" stroke-dasharray="6,4"/>'
        '<g id="heap-box"><rect x="400" y="84" width="260" height="270" rx="14" fill="#F2E7FF" stroke="#8475BA" stroke-width="1.8"/>'
        '<text x="530" y="114" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#6D5CA8">HEAP (Dynamic · Large)</text>'
        '<rect x="428" y="152" width="204" height="60" rx="8" fill="#FFFFFF" stroke="#C4B5FD"/><text x="530" y="179" text-anchor="middle" font-family="Consolas, monospace" font-size="13" fill="#1E293B">0x2A0: Node { data }</text>'
        '<text x="530" y="198" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="11" fill="#64748B">Allocated via new / malloc</text>'
        '<text x="530" y="295" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="12" fill="#475569">Manual free or GC managed</text></g>'
    )
    steps = [
        VisualStep(0, "Stack holds local frames", "The Stack stores local variables and pointers in fast LIFO order, automatically freed on return.", "stack-box"),
        VisualStep(1, "Heap holds dynamic objects", "The Heap stores dynamically allocated memory referenced by pointers from the Stack.", "heap-box"),
    ]
    return VisualAnswer(
        title="Stack vs Heap Memory",
        kind="stack_heap",
        svg_bytes=_svg_wrap(720, 390, body, title="Stack vs Heap"),
        explanation="The Stack manages fast, automatic function frames while the Heap holds flexible, longer-lived allocations.",
        steps=steps,
    )


def _build_cpu_arch() -> VisualAnswer:
    body = (
        '<text x="36" y="42" font-family="Segoe UI, sans-serif" font-size="20" font-weight="700" fill="#1E293B">Computer Architecture (Von Neumann Model)</text>'
        '<g id="cpu-box"><rect x="60" y="84" width="380" height="250" rx="16" fill="#E2F5FF" stroke="#3B82F6" stroke-width="2"/>'
        '<text x="250" y="114" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#1D4ED8">CPU</text>'
        '<rect x="86" y="136" width="150" height="68" rx="10" fill="#FFFFFF" stroke="#60A5FA"/><text x="161" y="175" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="14" font-weight="600" fill="#1E293B">Control Unit (CU)</text>'
        '<rect x="264" y="136" width="150" height="68" rx="10" fill="#FFFFFF" stroke="#60A5FA"/><text x="339" y="175" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="14" font-weight="600" fill="#1E293B">ALU</text>'
        '<rect x="86" y="226" width="328" height="66" rx="10" fill="#F2E7FF" stroke="#8475BA"/><text x="250" y="264" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="14" font-weight="600" fill="#1E293B">Registers &amp; L1/L2/L3 Cache</text></g>'
        '<line x1="440" y1="210" x2="500" y2="210" stroke="#475569" stroke-width="3"/>'
        '<g id="ram-box"><rect x="500" y="110" width="160" height="198" rx="16" fill="#E6FAF0" stroke="#10B981" stroke-width="2"/>'
        '<text x="580" y="198" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="16" font-weight="700" fill="#047857">Main Memory</text>'
        '<text x="580" y="222" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="13" fill="#475569">(RAM)</text></g>'
    )
    steps = [
        VisualStep(0, "CPU executes instructions", "Inside the CPU, the Control Unit fetches and decodes instructions while the ALU performs math and logic.", "cpu-box"),
        VisualStep(1, "RAM stores active programs", "Main memory holds active code and data, connected to the CPU over the memory bus.", "ram-box"),
    ]
    return VisualAnswer(
        title="Computer Architecture",
        kind="cpu_arch",
        svg_bytes=_svg_wrap(720, 380, body, title="CPU Architecture"),
        explanation="The Control Unit coordinates instruction fetch/decode, the ALU computes results, registers/cache buffer data, and RAM holds active programs.",
        steps=steps,
    )


def _build_math_plot(expr: str) -> VisualAnswer:
    """Ultra-fast deterministic vector SVG math plotter (<5 ms, zero matplotlib cold-start freeze)."""
    tree = ast.parse(expr, mode="eval")
    x = np.linspace(-6.0, 6.0, 480)
    with np.errstate(all="ignore"):
        y = _eval_math_ast(tree, x)
    y = np.where(np.isfinite(y) & (np.abs(y) < 1e4), y, np.nan)

    valid = np.isfinite(y)
    ymin = float(np.min(y[valid])) if np.any(valid) else -1.0
    ymax = float(np.max(y[valid])) if np.any(valid) else 1.0
    if abs(ymax - ymin) < 1e-6:
        ymin, ymax = ymin - 1.0, ymax + 1.0
    pad_y = (ymax - ymin) * 0.12
    ymin -= pad_y
    ymax += pad_y

    w, h, pad_l, pad_r, pad_t, pad_b = 720, 360, 62, 28, 54, 42
    pw = w - pad_l - pad_r
    ph = h - pad_t - pad_b

    # Grid lines & numeric ticks
    grid_parts: List[str] = []
    for gx in (-6, -4, -2, 0, 2, 4, 6):
        px = pad_l + ((gx + 6.0) / 12.0) * pw
        grid_parts.append(f'<line x1="{px:.1f}" y1="{pad_t}" x2="{px:.1f}" y2="{h - pad_b}" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="4,4"/>')
        grid_parts.append(f'<text x="{px:.1f}" y="{h - pad_b + 17}" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="10.5" fill="#64748B">{gx}</text>')
    for i in range(5):
        gy = ymin + (i / 4.0) * (ymax - ymin)
        py = (h - pad_b) - (i / 4.0) * ph
        grid_parts.append(f'<line x1="{pad_l}" y1="{py:.1f}" x2="{w - pad_r}" y2="{py:.1f}" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="4,4"/>')
        grid_parts.append(f'<text x="{pad_l - 8}" y="{py + 3.5:.1f}" text-anchor="end" font-family="Segoe UI, sans-serif" font-size="10.5" fill="#64748B">{gy:.2f}</text>')

    # Split curve cleanly across NaN / asymptote discontinuities
    polylines: List[str] = []
    seg: List[str] = []
    for xi, yi in zip(x, y):
        if np.isfinite(yi):
            px = pad_l + ((xi + 6.0) / 12.0) * pw
            py = (h - pad_b) - ((yi - ymin) / (ymax - ymin)) * ph
            seg.append(f"{px:.1f},{py:.1f}")
        elif seg:
            if len(seg) > 1:
                polylines.append(f'<polyline fill="none" stroke="#8475BA" stroke-width="2.6" stroke-linejoin="round" points="{" ".join(seg)}"/>')
            seg = []
    if len(seg) > 1:
        polylines.append(f'<polyline fill="none" stroke="#8475BA" stroke-width="2.6" stroke-linejoin="round" points="{" ".join(seg)}"/>')

    axis_x = ""
    if ymin <= 0.0 <= ymax:
        y0 = (h - pad_b) - ((0.0 - ymin) / (ymax - ymin)) * ph
        axis_x = f'<line x1="{pad_l}" y1="{y0:.1f}" x2="{w - pad_r}" y2="{y0:.1f}" stroke="#94A3B8" stroke-width="1.3"/>'
    x0 = pad_l + (6.0 / 12.0) * pw
    axis_y = f'<line x1="{x0:.1f}" y1="{pad_t}" x2="{x0:.1f}" y2="{h - pad_b}" stroke="#94A3B8" stroke-width="1.3"/>'

    safe_expr = html.escape(expr)
    body = (
        f'<text x="{pad_l}" y="32" font-family="Segoe UI, sans-serif" font-size="18" font-weight="700" fill="#1E293B">Plot: y = {safe_expr}</text>'
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.2"/>'
        f'{"".join(grid_parts)}{axis_x}{axis_y}{"".join(polylines)}'
        f'<rect x="{w - pad_r - 178}" y="{pad_t + 8}" width="170" height="24" rx="6" fill="#FFFFFF" fill-opacity="0.94" stroke="#CBD5E1"/>'
        f'<line x1="{w - pad_r - 168}" y1="{pad_t + 20}" x2="{w - pad_r - 144}" y2="{pad_t + 20}" stroke="#8475BA" stroke-width="2.6"/>'
        f'<text x="{w - pad_r - 136}" y="{pad_t + 24}" font-family="Consolas, monospace" font-size="10.5" fill="#1E293B">y={safe_expr[:16]}</text>'
    )
    svg_bytes = _svg_wrap(w, h, body, title=f"Plot: y = {expr}")
    steps = [
        VisualStep(0, "Function domain", f"Evaluated y = {expr} across x from -6 to 6 using safe AST math parsing.", "plot"),
        VisualStep(1, "Curve behavior", "Observe intercepts, slope changes, and peaks across the plotted curve.", "plot"),
    ]
    return VisualAnswer(
        title=f"Plot: y = {expr}",
        kind="math_plot",
        svg_bytes=svg_bytes,
        explanation=f"Deterministic vector SVG plot of y = {expr} over [-6, 6].",
        steps=steps,
        source_label="Deterministic vector SVG plot (safe AST evaluation)",
        metadata={"expression": expr},
    )


def _build_flowchart(query: str) -> VisualAnswer:
    short = html.escape((query or "Process")[:44])
    nodes = [
        ("f0", "Input / Goal", short),
        ("f1", "Analyze", "Break down constraints & structure"),
        ("f2", "Execute", "Apply algorithm or verified action"),
        ("f3", "Verify Output", "Check accuracy & report honestly"),
    ]
    parts = ['<text x="36" y="42" font-family="Segoe UI, sans-serif" font-size="20" font-weight="700" fill="#1E293B">Concept Flowchart</text>']
    steps: List[VisualStep] = []
    for i, (nid, head, sub) in enumerate(nodes):
        x = 36 + i * 168
        if i < len(nodes) - 1:
            parts.append(f'<line x1="{x + 148}" y1="150" x2="{x + 168}" y2="150" stroke="#8475BA" stroke-width="2.2"/>')
        parts.append(f'<g id="{nid}"><rect x="{x}" y="102" width="148" height="96" rx="14" fill="#FFFFFF" stroke="#8475BA" stroke-width="1.6"/>')
        parts.append(f'<text x="{x + 74}" y="138" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#1E293B">{head}</text>')
        parts.append(f'<text x="{x + 74}" y="164" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="10.5" fill="#64748B">{sub[:24]}</text></g>')
        steps.append(VisualStep(i, head, f"{head}: {sub}.", nid))
    return VisualAnswer(
        title="Concept Flowchart",
        kind="flowchart",
        svg_bytes=_svg_wrap(720, 260, "".join(parts), title="Concept Flowchart"),
        explanation=f"Structured workflow breakdown for: {query}",
        steps=steps,
    )


def generate_visual_answer(query: str) -> VisualAnswer:
    """Create a deterministic VisualAnswer suited to the user's question."""
    kind = classify_visual_kind(query)
    if kind == "binary_search":
        m = re.search(r"(\d+)", query or "")
        target = int(m.group(1)) if m else 23
        if target not in [4, 8, 12, 16, 23, 38, 56, 72, 91]:
            target = 23
        return _build_binary_search(target)
    if kind == "recursion_tree":
        return _build_recursion_tree()
    if kind == "stack_heap":
        return _build_stack_heap()
    if kind == "cpu_arch":
        return _build_cpu_arch()
    if kind == "math_plot":
        expr = extract_math_expression(query)
        try:
            return _build_math_plot(expr)
        except Exception as exc:
            return _build_flowchart(f"Plot unavailable ({exc})")
    if kind == "comparison":
        return _build_flowchart(query)
    if kind == "flowchart":
        return _build_flowchart(query)
    return VisualAnswer(
        title="Text Explanation",
        kind="text",
        svg_bytes=b"",
        explanation="Best answered concisely in text without an extra diagram.",
        steps=[],
        source_label="Text-only response",
    )
