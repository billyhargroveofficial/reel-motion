from __future__ import annotations

import hashlib
import os
import subprocess
import warnings
from pathlib import Path

import numpy as np
import skia

from .layout import Rect
from .themes import ASSETS_DIR

CACHE_DIR = Path(
    os.environ.get("REEL_MOTION_CACHE_DIR")
    or (Path.home() / ".cache" / "reel-motion" / "typst")
)
DEFAULT_MARGIN_PT = 24.0
AUTO_RETRY_MARGINS_PT: tuple[float, ...] = (48.0, 96.0)

_MEM_CACHE: dict[tuple[str, str, float, float, str, str, bool, float], skia.Image] = {}
_HIGHLIGHT_CACHE: dict[
    tuple[str, str, str, float, float, str, str, bool, float, int],
    tuple[float, float, float, float],
] = {}
_AUTO_EXPAND_EVENTS: list[str] = []


def get_typst_auto_expand_events() -> list[str]:
    """Return list of auto-margin expansion notices recorded since last reset."""
    return list(_AUTO_EXPAND_EVENTS)


def reset_typst_auto_expand_events() -> None:
    """Clear recorded Typst auto-margin expansion notices."""
    _AUTO_EXPAND_EVENTS.clear()


def _find_math_spans(expr: str) -> list[tuple[int, int]]:
    """Find all (open_idx, close_idx) math `$...$` spans in Typst source, respecting nesting.

    Handles:
    - Escaped characters (`\\$`, `\\\\`)
    - String literals `"..."` inside math and `#code(...)` calls
    - Nested content blocks inside math: `#text(fill: rgb(...))[$s$]`
    - Mathematical intervals like `$ x in [0, 1) $` (where `[` is not a content block)
    """
    n = len(expr)
    i = 0
    # Stack entries: ("markup", bracket_depth) or ("math", open_dollar_idx)
    stack: list[tuple[str, int]] = [("markup", 0)]
    spans: list[tuple[int, int]] = []

    while i < n:
        mode, val = stack[-1]
        ch = expr[i]

        if ch == "\\" and i + 1 < n:
            i += 2
            continue

        if mode == "markup":
            if ch == "$":
                stack.append(("math", i))
                i += 1
            elif ch == "[" and len(stack) > 1:
                stack[-1] = ("markup", val + 1)
                i += 1
            elif ch == "]" and len(stack) > 1:
                if val <= 1:
                    stack.pop()
                else:
                    stack[-1] = ("markup", val - 1)
                i += 1
            else:
                i += 1
        else:  # mode == "math"
            if ch == '"':
                # String literal inside math
                i += 1
                while i < n:
                    if expr[i] == "\\" and i + 1 < n:
                        i += 2
                        continue
                    if expr[i] == '"':
                        i += 1
                        break
                    i += 1
            elif ch == "#":
                # Typst code expression inside math, e.g. #text(fill: rgb("#FF00FF"))[$...$]
                i += 1
                # Consume identifier / dotted path
                while i < n and (expr[i].isalnum() or expr[i] in "_-."):
                    i += 1
                # Consume any chained parenthesized argument lists
                while i < n and expr[i] == "(":
                    depth = 1
                    i += 1
                    while i < n and depth > 0:
                        if expr[i] == "\\" and i + 1 < n:
                            i += 2
                            continue
                        if expr[i] == '"':
                            i += 1
                            while i < n:
                                if expr[i] == "\\" and i + 1 < n:
                                    i += 2
                                    continue
                                if expr[i] == '"':
                                    i += 1
                                    break
                                i += 1
                            continue
                        if expr[i] == "(":
                            depth += 1
                        elif expr[i] == ")":
                            depth -= 1
                        i += 1
                # If followed by `[`, enter nested markup content block
                if i < n and expr[i] == "[":
                    stack.append(("markup", 1))
                    i += 1
            elif ch == "$":
                open_idx = val
                stack.pop()
                spans.append((open_idx, i))
                i += 1
            else:
                i += 1

    return spans


def normalize_typst_display(expr: str, display: bool = True) -> str:
    """Promote `$...$` math spans (including nested `[$...$]`) to display mode (`$ ... $`).

    When `display=False`, returns `expr` unchanged.
    """
    if not display or "$" not in expr:
        return expr

    spans = _find_math_spans(expr)
    if not spans:
        return expr

    # Collect insertion positions (insert a space right after open `$` and before close `$` if missing)
    insertions: list[int] = []
    for open_idx, close_idx in spans:
        if close_idx <= open_idx + 1:
            continue
        if not expr[open_idx + 1].isspace():
            insertions.append(open_idx + 1)
        if not expr[close_idx - 1].isspace():
            insertions.append(close_idx)

    if not insertions:
        return expr

    # Apply insertions in reverse index order so earlier indices stay valid
    out = expr
    for pos in sorted(set(insertions), reverse=True):
        out = out[:pos] + " " + out[pos:]
    return out


def detect_edge_clip(
    img: skia.Image,
    border_px: int = 2,
    alpha_threshold: int = 4,
) -> list[str]:
    """Inspect outer `border_px` perimeter of raw Typst PNG BEFORE trimming.

    Returns a list of touching edge names from `["top", "bottom", "left", "right"]`.
    Empty list means the formula is completely unclipped.
    """
    arr = img.toarray()
    h, w = arr.shape[:2]
    if h == 0 or w == 0:
        return []
    b = max(1, min(border_px, h, w))
    alpha = arr[:, :, 3]
    clipped: list[str] = []
    if bool((alpha[:b, :] > alpha_threshold).any()):
        clipped.append("top")
    if bool((alpha[-b:, :] > alpha_threshold).any()):
        clipped.append("bottom")
    if bool((alpha[:, :b] > alpha_threshold).any()):
        clipped.append("left")
    if bool((alpha[:, -b:] > alpha_threshold).any()):
        clipped.append("right")
    return clipped


def _compile_typst_raw(
    norm_expr: str,
    ink_hex: str,
    font_size_pt: float,
    ppi: float,
    math_font: str,
    text_font: str,
    margin_pt: float,
) -> skia.Image:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    src = f"""#set page(width: auto, height: auto, margin: {margin_pt:g}pt, fill: none)
#set text(font: "{text_font}", size: {font_size_pt}pt, fill: rgb("{ink_hex}"))
#show math.equation: set text(font: "{math_font}", size: {font_size_pt}pt, fill: rgb("{ink_hex}"))
{norm_expr}
"""
    key = hashlib.sha256(f"{src}|{ppi}".encode("utf-8")).hexdigest()[:16]
    png_path = CACHE_DIR / f"eq_{key}.png"
    typ_path = CACHE_DIR / f"eq_{key}.typ"

    if not png_path.exists():
        typ_path.write_text(src, encoding="utf-8")
        cmd = [
            "typst",
            "compile",
            "--font-path",
            str(ASSETS_DIR),
            "--format",
            "png",
            "--ppi",
            str(int(ppi)),
            str(typ_path),
            str(png_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Typst compile failed:\n{res.stderr}\nSource:\n{src}")

    img = skia.Image.open(str(png_path))
    if img is None:
        raise RuntimeError(f"Skia failed to open compiled Typst PNG: {png_path}")
    return img


def render_typst_formula(
    expr: str,
    ink_hex: str,
    font_size_pt: float = 28.0,
    ppi: float = 288.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
    display: bool = True,
    margin_pt: float = DEFAULT_MARGIN_PT,
    auto_expand_margin: bool = True,
    clip_border_px: int = 2,
) -> tuple[skia.Image, int, int]:
    """Compile a Typst math expression to a transparent PNG with automatic edge-clip guard.

    By default promotes `$...$` equations to block display mode (`$ ... $`) with a safe
    `margin_pt=24pt`. Inspects the outer `clip_border_px` (2px) perimeter BEFORE trimming:
    if any opaque pixel touches the border, automatically retries with larger margins
    (`48pt`, `96pt`) and raises `RuntimeError` if clipping still persists.
    """
    norm_expr = normalize_typst_display(expr, display=display)

    margins_to_try: list[float] = [float(margin_pt)]
    if auto_expand_margin:
        for m in AUTO_RETRY_MARGINS_PT:
            if m > margin_pt:
                margins_to_try.append(m)
        if margins_to_try[-1] <= margin_pt:
            margins_to_try.append(float(margin_pt) * 2.0)

    last_img: skia.Image | None = None
    last_clipped: list[str] = []
    last_margin = float(margin_pt)

    for attempt_idx, cur_margin in enumerate(margins_to_try):
        img = _compile_typst_raw(
            norm_expr=norm_expr,
            ink_hex=ink_hex,
            font_size_pt=font_size_pt,
            ppi=ppi,
            math_font=math_font,
            text_font=text_font,
            margin_pt=cur_margin,
        )
        clipped = detect_edge_clip(img, border_px=clip_border_px)
        last_img = img
        last_clipped = clipped
        last_margin = cur_margin
        if not clipped:
            if attempt_idx > 0:
                note = (
                    f"Typst formula auto-expanded margin {margin_pt:g}pt -> {cur_margin:g}pt "
                    f"to prevent edge clip: {expr!r}"
                )
                _AUTO_EXPAND_EVENTS.append(note)
                warnings.warn(note, RuntimeWarning, stacklevel=2)
            return img, img.width(), img.height()

    assert last_img is not None
    raise RuntimeError(
        f"Typst formula clipped at edge(s) {last_clipped} even after margin={last_margin:g}pt "
        f"(raw={last_img.width()}x{last_img.height()}px, border_px={clip_border_px}): {expr!r}"
    )


def _trim_with_bbox(img: skia.Image) -> tuple[skia.Image, tuple[int, int, int, int]]:
    """Tightly crop transparent padding and return `(trimmed_image, (x0, y0, x1, y1))`."""
    arr = img.toarray()  # H x W x 4 RGBA
    alpha = arr[:, :, 3]
    ys, xs = np.where(alpha > 4)
    if len(ys) == 0:
        return img, (0, 0, img.width(), img.height())
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    cropped = np.ascontiguousarray(arr[y0:y1, x0:x1])
    return skia.Image.fromarray(cropped, colorType=skia.kRGBA_8888_ColorType), (x0, y0, x1, y1)


def trim_transparent_image(img: skia.Image) -> skia.Image:
    """Tightly crop transparent padding around a rendered Typst formula."""
    trimmed, _ = _trim_with_bbox(img)
    return trimmed


def get_typst_image(
    expr: str,
    ink_hex: str,
    font_size_pt: float = 28.0,
    ppi: float = 320.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
    display: bool = True,
    margin_pt: float = DEFAULT_MARGIN_PT,
) -> skia.Image:
    """Return tightly-trimmed Typst skia.Image cached in memory for zero per-frame overhead."""
    cache_key = (expr, ink_hex, font_size_pt, ppi, math_font, text_font, display, margin_pt)
    cached = _MEM_CACHE.get(cache_key)
    if cached is not None:
        return cached
    raw, _, _ = render_typst_formula(
        expr=expr,
        ink_hex=ink_hex,
        font_size_pt=font_size_pt,
        ppi=ppi,
        math_font=math_font,
        text_font=text_font,
        display=display,
        margin_pt=margin_pt,
    )
    trimmed = trim_transparent_image(raw)
    _MEM_CACHE[cache_key] = trimmed
    return trimmed


def draw_typst_in_rect(
    canvas: skia.Canvas,
    expr: str,
    ink_hex: str,
    dst: Rect,
    alpha: float = 1.0,
    align: str = "center",    # "left" | "center" | "right"
    valign: str = "center",   # "top" | "center" | "bottom"
    font_size_pt: float = 30.0,
    ppi: float = 360.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
    max_scale: float = 1.0,
    display: bool = True,
    margin_pt: float = DEFAULT_MARGIN_PT,
) -> Rect:
    """Draw a publication-grade Typst math expression fitted proportionally inside dst."""
    if alpha <= 0.005:
        return Rect(dst.x, dst.y, 0.0, 0.0)
    img = get_typst_image(
        expr=expr,
        ink_hex=ink_hex,
        font_size_pt=font_size_pt,
        ppi=ppi,
        math_font=math_font,
        text_font=text_font,
        display=display,
        margin_pt=margin_pt,
    )
    iw, ih = float(img.width()), float(img.height())
    if iw <= 0 or ih <= 0:
        return Rect(dst.x, dst.y, 0.0, 0.0)

    scale = min(max_scale, dst.w / iw, dst.h / ih)
    dw, dh = iw * scale, ih * scale

    if align == "left":
        dx = dst.x
    elif align == "right":
        dx = dst.x2 - dw
    else:
        dx = dst.x + (dst.w - dw) * 0.5

    if valign == "top":
        dy = dst.y
    elif valign == "bottom":
        dy = dst.y2 - dh
    else:
        dy = dst.y + (dst.h - dh) * 0.5

    paint = skia.Paint(Alphaf=max(0.0, min(1.0, alpha)), AntiAlias=True)
    sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
    canvas.drawImageRect(
        img,
        skia.Rect.MakeXYWH(dx, dy, dw, dh),
        sampling,
        paint,
    )
    return Rect(dx, dy, dw, dh)


def _pick_sentinel_hex(ink_hex: str, expr: str) -> tuple[str, tuple[int, int, int]]:
    low_expr = expr.lower()
    low_ink = ink_hex.lower().lstrip("#")
    if "ff00ff" not in low_expr and low_ink != "ff00ff":
        return "#FF00FF", (255, 0, 255)
    if "00ff00" not in low_expr and low_ink != "00ff00":
        return "#00FF00", (0, 255, 0)
    return "#00FFFF", (0, 255, 255)


def _wrap_target_occurrence(
    norm_expr: str,
    target: str,
    sentinel_hex: str,
    occurrence: int,
    display: bool,
) -> str:
    if not target:
        raise ValueError("Typst highlight target must be a non-empty string.")

    # Locate the requested occurrence (0-based)
    search_from = 0
    found_idx = -1
    for _ in range(occurrence + 1):
        idx = norm_expr.find(target, search_from)
        if idx == -1:
            raise ValueError(
                f"Typst highlight target {target!r} (occurrence={occurrence}) not found in {norm_expr!r}"
            )
        found_idx = idx
        search_from = idx + len(target)

    spans = _find_math_spans(norm_expr)
    in_math = any(open_i < found_idx and found_idx + len(target) <= close_i for open_i, close_i in spans)
    if in_math:
        inner = f"$ {target} $" if display else f"${target}$"
        wrapped = f'#text(fill: rgb("{sentinel_hex}"))[{inner}]'
    else:
        wrapped = f'#text(fill: rgb("{sentinel_hex}"))[{target}]'

    return norm_expr[:found_idx] + wrapped + norm_expr[found_idx + len(target) :]


def _compute_normalized_highlight_bbox(
    expr: str,
    target: str,
    ink_hex: str,
    font_size_pt: float,
    ppi: float,
    math_font: str,
    text_font: str,
    display: bool,
    margin_pt: float,
    occurrence: int,
) -> tuple[float, float, float, float]:
    cache_key = (expr, target, ink_hex, font_size_pt, ppi, math_font, text_font, display, margin_pt, occurrence)
    cached = _HIGHLIGHT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    norm_expr = normalize_typst_display(expr, display=display)
    sentinel_hex, sentinel_rgb = _pick_sentinel_hex(ink_hex, norm_expr)
    hl_expr = _wrap_target_occurrence(norm_expr, target, sentinel_hex, occurrence, display)

    base_raw, _, _ = render_typst_formula(
        expr=norm_expr,
        ink_hex=ink_hex,
        font_size_pt=font_size_pt,
        ppi=ppi,
        math_font=math_font,
        text_font=text_font,
        display=False,  # already normalized
        margin_pt=margin_pt,
    )
    hl_raw, _, _ = render_typst_formula(
        expr=hl_expr,
        ink_hex=ink_hex,
        font_size_pt=font_size_pt,
        ppi=ppi,
        math_font=math_font,
        text_font=text_font,
        display=False,  # already normalized
        margin_pt=margin_pt,
    )

    base_trim, _ = _trim_with_bbox(base_raw)
    hl_trim, _ = _trim_with_bbox(hl_raw)

    base_arr = base_trim.toarray()
    hl_arr = hl_trim.toarray()
    th, tw = hl_arr.shape[:2]
    if tw <= 0 or th <= 0:
        raise RuntimeError(f"Empty Typst render when locating target {target!r} in {expr!r}")

    if base_arr.shape == hl_arr.shape:
        # Exact RGB diff against base render isolates ONLY the highlighted token pixels
        rgb_diff = np.abs(hl_arr[:, :, :3].astype(np.int16) - base_arr[:, :, :3].astype(np.int16)).max(axis=2)
        mask = (hl_arr[:, :, 3] > 16) & (rgb_diff > 32)
    else:
        # Fallback if token wrapping subtly altered overall bbox: match sentinel chroma directly
        sr, sg, sb = sentinel_rgb
        dist = (
            np.abs(hl_arr[:, :, 0].astype(np.int16) - sr)
            + np.abs(hl_arr[:, :, 1].astype(np.int16) - sg)
            + np.abs(hl_arr[:, :, 2].astype(np.int16) - sb)
        )
        mask = (hl_arr[:, :, 3] > 24) & (dist < 180)

    ys, xs = np.where(mask)
    if len(ys) == 0:
        raise RuntimeError(
            f"Could not locate any painted pixels for target {target!r} in Typst formula {expr!r}"
        )

    nx0 = float(xs.min()) / float(tw)
    ny0 = float(ys.min()) / float(th)
    nx1 = float(xs.max() + 1) / float(tw)
    ny1 = float(ys.max() + 1) / float(th)
    norm_bbox = (nx0, ny0, nx1, ny1)
    _HIGHLIGHT_CACHE[cache_key] = norm_bbox
    return norm_bbox


def locate_typst_highlight(
    expr: str,
    target: str,
    drawn_rect: Rect,
    ink_hex: str = "#161513",
    font_size_pt: float = 30.0,
    ppi: float = 360.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
    display: bool = True,
    margin_pt: float = DEFAULT_MARGIN_PT,
    occurrence: int = 0,
    pad_px: float = 0.0,
) -> Rect:
    """Measure the exact screen-space `Rect` of a subexpression `target` inside `drawn_rect`.

    Uses a cached sentinel-color diff render (zero per-frame overhead after first call) so
    `draw_ink_circle`, `draw_marker_highlight`, and `draw_ink_arrow` lock directly onto
    exact formula tokens (such as `(d y)/(d x)`) with zero manual pixel guessing.
    """
    if drawn_rect.w <= 0.0 or drawn_rect.h <= 0.0:
        return Rect(drawn_rect.x, drawn_rect.y, 0.0, 0.0)

    nx0, ny0, nx1, ny1 = _compute_normalized_highlight_bbox(
        expr=expr,
        target=target,
        ink_hex=ink_hex,
        font_size_pt=font_size_pt,
        ppi=ppi,
        math_font=math_font,
        text_font=text_font,
        display=display,
        margin_pt=margin_pt,
        occurrence=occurrence,
    )
    sx = drawn_rect.x + nx0 * drawn_rect.w - pad_px
    sy = drawn_rect.y + ny0 * drawn_rect.h - pad_px
    sw = (nx1 - nx0) * drawn_rect.w + 2.0 * pad_px
    sh = (ny1 - ny0) * drawn_rect.h + 2.0 * pad_px
    return Rect(sx, sy, sw, sh)


def draw_typst_with_highlights(
    canvas: skia.Canvas,
    expr: str,
    ink_hex: str,
    dst: Rect,
    targets: dict[str, str | tuple[str, int]] | list[str],
    alpha: float = 1.0,
    align: str = "center",
    valign: str = "center",
    font_size_pt: float = 30.0,
    ppi: float = 360.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
    max_scale: float = 1.0,
    display: bool = True,
    margin_pt: float = DEFAULT_MARGIN_PT,
    pad_px: float = 0.0,
) -> tuple[Rect, dict[str, Rect]]:
    """Draw a Typst formula into `dst` and return `(drawn_rect, {name: token_screen_rect})`."""
    drawn_rect = draw_typst_in_rect(
        canvas=canvas,
        expr=expr,
        ink_hex=ink_hex,
        dst=dst,
        alpha=alpha,
        align=align,
        valign=valign,
        font_size_pt=font_size_pt,
        ppi=ppi,
        math_font=math_font,
        text_font=text_font,
        max_scale=max_scale,
        display=display,
        margin_pt=margin_pt,
    )
    target_map: dict[str, tuple[str, int]] = {}
    if isinstance(targets, list):
        for t in targets:
            target_map[t] = (t, 0)
    else:
        for k, v in targets.items():
            if isinstance(v, tuple):
                target_map[k] = (v[0], int(v[1]))
            else:
                target_map[k] = (v, 0)

    rects: dict[str, Rect] = {}
    for k, (sub, occ) in target_map.items():
        rects[k] = locate_typst_highlight(
            expr=expr,
            target=sub,
            drawn_rect=drawn_rect,
            ink_hex=ink_hex,
            font_size_pt=font_size_pt,
            ppi=ppi,
            math_font=math_font,
            text_font=text_font,
            display=display,
            margin_pt=margin_pt,
            occurrence=occ,
            pad_px=pad_px,
        )
    return drawn_rect, rects
