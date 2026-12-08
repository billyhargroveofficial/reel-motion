from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import numpy as np
import skia

from .layout import Rect
from .themes import ASSETS_DIR

CACHE_DIR = Path("/Users/billy/harness-temp/reel-motion-mvp/typst_cache")
_MEM_CACHE: dict[tuple[str, str, float, float, str, str], skia.Image] = {}


def render_typst_formula(
    expr: str,
    ink_hex: str,
    font_size_pt: float = 28.0,
    ppi: float = 288.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
) -> tuple[skia.Image, int, int]:
    """Compile a Typst math expression to a tight transparent PNG and return skia.Image.

    Uses Typst 0.15+ with local STIX Two Math font path and caches by content hash.
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    src = f"""#set page(width: auto, height: auto, margin: 4pt, fill: none)
#set text(font: "{text_font}", size: {font_size_pt}pt, fill: rgb("{ink_hex}"))
#show math.equation: set text(font: "{math_font}", size: {font_size_pt}pt, fill: rgb("{ink_hex}"))
{expr}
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
    return img, img.width(), img.height()


def trim_transparent_image(img: skia.Image) -> skia.Image:
    """Tightly crop transparent padding around a rendered Typst formula."""
    arr = img.toarray()  # H x W x 4 RGBA
    alpha = arr[:, :, 3]
    ys, xs = np.where(alpha > 4)
    if len(ys) == 0:
        return img
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    cropped = np.ascontiguousarray(arr[y0:y1, x0:x1])
    return skia.Image.fromarray(cropped, colorType=skia.kRGBA_8888_ColorType)


def get_typst_image(
    expr: str,
    ink_hex: str,
    font_size_pt: float = 28.0,
    ppi: float = 320.0,
    math_font: str = "STIX Two Math",
    text_font: str = "Golos Text",
) -> skia.Image:
    """Return tightly-trimmed Typst skia.Image cached in memory for zero per-frame overhead."""
    cache_key = (expr, ink_hex, font_size_pt, ppi, math_font, text_font)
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
