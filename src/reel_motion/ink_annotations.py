from __future__ import annotations

import math

import skia

from .components import sk_color
from .easing import clamp01
from .layout import Rect
from .themes import Theme


def _trim_path(path: skia.Path, u: float) -> skia.Path:
    """Return sub-path from 0..u along total contour length using skia.PathMeasure."""
    u = clamp01(u)
    if u <= 0.001:
        return skia.Path()
    if u >= 0.999:
        return path
    meas = skia.PathMeasure(path, False)
    total = meas.getLength()
    out = skia.Path()
    meas.getSegment(0.0, total * u, out, True)
    return out


def _boil_effect(frame_idx: int, seg_len: float = 14.0, dev: float = 1.25, salt: int = 17) -> skia.PathEffect:
    """12 fps organic hand-drawn line boil (updates seed every 5 frames @ 60fps)."""
    seed = ((frame_idx // 5) * 31 + salt) & 0xFFFF
    return skia.DiscretePathEffect.Make(seg_len, dev, seed)


def draw_ink_underline(
    canvas: skia.Canvas,
    x1: float,
    x2: float,
    y: float,
    color_hex: str,
    u: float,
    frame_idx: int,
    stroke_w: float = 4.5,
    alpha: float = 0.94,
    double: bool = False,
) -> None:
    """Hand-drawn ink pen underline with PathMeasure reveal and 12 fps boil."""
    if u <= 0.005 or alpha <= 0.005:
        return
    path = skia.Path()
    mid_x = (x1 + x2) * 0.5
    path.moveTo(x1, y + 1.5)
    path.quadTo(mid_x, y - 3.2, x2, y + 0.8)
    sub = _trim_path(path, u)
    paint = skia.Paint(
        Color=sk_color(color_hex, alpha),
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=stroke_w,
        StrokeCap=skia.Paint.kRound_Cap,
        AntiAlias=True,
        BlendMode=skia.BlendMode.kMultiply,
        PathEffect=_boil_effect(frame_idx, seg_len=16.0, dev=1.1, salt=23),
    )
    canvas.drawPath(sub, paint)

    if double and u > 0.35:
        u2 = clamp01((u - 0.35) / 0.65)
        p2 = skia.Path()
        p2.moveTo(x1 + 8.0, y + 9.0)
        p2.quadTo(mid_x, y + 6.0, x2 - 6.0, y + 8.5)
        paint2 = skia.Paint(
            Color=sk_color(color_hex, alpha * 0.68),
            Style=skia.Paint.kStroke_Style,
            StrokeWidth=stroke_w * 0.62,
            StrokeCap=skia.Paint.kRound_Cap,
            AntiAlias=True,
            BlendMode=skia.BlendMode.kMultiply,
            PathEffect=_boil_effect(frame_idx, seg_len=14.0, dev=0.9, salt=59),
        )
        canvas.drawPath(_trim_path(p2, u2), paint2)


def draw_ink_circle(
    canvas: skia.Canvas,
    rect: Rect,
    color_hex: str,
    u: float,
    frame_idx: int,
    stroke_w: float = 4.0,
    alpha: float = 0.92,
) -> None:
    """Editorial red-pen oval circling a hero number/term with organic overlap + 12 fps boil."""
    if u <= 0.005 or alpha <= 0.005:
        return
    cx, cy = rect.cx, rect.cy
    rx, ry = rect.w * 0.56, rect.h * 0.60
    path = skia.Path()
    steps = 44
    # Sweep slightly more than 360 deg (-0.25..2*pi+0.35) so ends overlap naturally like real ink
    for i in range(steps + 1):
        frac = i / float(steps)
        ang = -0.35 + frac * (2.0 * math.pi + 0.55)
        # Slight organic wobble in radius
        r_mod = 1.0 + 0.04 * math.sin(ang * 2.0 + 0.7) - 0.025 * frac
        px = cx + math.cos(ang) * rx * r_mod
        py = cy + math.sin(ang) * ry * r_mod
        if i == 0:
            path.moveTo(px, py)
        else:
            path.lineTo(px, py)
    sub = _trim_path(path, u)
    paint = skia.Paint(
        Color=sk_color(color_hex, alpha),
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=stroke_w,
        StrokeCap=skia.Paint.kRound_Cap,
        StrokeJoin=skia.Paint.kRound_Join,
        AntiAlias=True,
        BlendMode=skia.BlendMode.kMultiply,
        PathEffect=_boil_effect(frame_idx, seg_len=15.0, dev=1.35, salt=41),
    )
    canvas.drawPath(sub, paint)


def draw_marker_highlight(
    canvas: skia.Canvas,
    rect: Rect,
    color_hex: str,
    u: float,
    frame_idx: int,
    alpha: float = 0.48,
) -> None:
    """Chisel-tip editorial highlighter swipe with Multiply blend and subtle 12 fps ink edge."""
    u = clamp01(u)
    if u <= 0.005 or alpha <= 0.005:
        return
    w = rect.w * u
    slant = min(8.0, w * 0.25)
    p = skia.Path()
    p.moveTo(rect.x + slant * 0.5, rect.y + 1.0)
    p.lineTo(rect.x + w, rect.y - 0.5)
    p.lineTo(rect.x + w - slant, rect.y2 + 0.5)
    p.lineTo(rect.x, rect.y2 - 1.0)
    p.close()
    paint = skia.Paint(
        Color=sk_color(color_hex, alpha),
        Style=skia.Paint.kFill_Style,
        AntiAlias=True,
        BlendMode=skia.BlendMode.kMultiply,
        PathEffect=_boil_effect(frame_idx, seg_len=24.0, dev=0.85, salt=73),
    )
    canvas.drawPath(p, paint)


def draw_ink_arrow(
    canvas: skia.Canvas,
    p0: tuple[float, float],
    ctrl: tuple[float, float],
    p1: tuple[float, float],
    color_hex: str,
    u: float,
    frame_idx: int,
    stroke_w: float = 3.2,
    alpha: float = 0.92,
) -> None:
    """Curved Swiss/editorial callout arrow drawn progressively along Bezier curve."""
    u = clamp01(u)
    if u <= 0.01 or alpha <= 0.005:
        return
    shaft = skia.Path()
    shaft.moveTo(p0[0], p0[1])
    shaft.quadTo(ctrl[0], ctrl[1], p1[0], p1[1])
    paint = skia.Paint(
        Color=sk_color(color_hex, alpha),
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=stroke_w,
        StrokeCap=skia.Paint.kRound_Cap,
        StrokeJoin=skia.Paint.kRound_Join,
        AntiAlias=True,
        BlendMode=skia.BlendMode.kMultiply,
        PathEffect=_boil_effect(frame_idx, seg_len=14.0, dev=0.9, salt=89),
    )
    canvas.drawPath(_trim_path(shaft, min(1.0, u / 0.82)), paint)

    if u > 0.72:
        hu = clamp01((u - 0.72) / 0.28)
        ang = math.atan2(p1[1] - ctrl[1], p1[0] - ctrl[0])
        hl = 16.0 * hu
        head = skia.Path()
        head.moveTo(p1[0] - hl * math.cos(ang - 0.48), p1[1] - hl * math.sin(ang - 0.48))
        head.lineTo(p1[0], p1[1])
        head.lineTo(p1[0] - hl * math.cos(ang + 0.48), p1[1] - hl * math.sin(ang + 0.48))
        canvas.drawPath(head, paint)


def draw_halftone_dots(
    canvas: skia.Canvas,
    x: float,
    y: float,
    cols: int,
    rows: int,
    spacing: float,
    radius: float,
    color_hex: str,
    alpha: float = 0.28,
) -> None:
    """Architectural Swiss halftone dot matrix accent (print poster texture)."""
    paint = skia.Paint(Color=sk_color(color_hex, alpha), AntiAlias=True)
    for r in range(rows):
        for c in range(cols):
            canvas.drawCircle(x + c * spacing, y + r * spacing, radius, paint)


def draw_column_wipe(
    canvas: skia.Canvas,
    theme: Theme,
    width: int,
    height: int,
    u: float,
    cols: int = 4,
) -> None:
    """Fast staggered 4-column Swiss paper wipe across a shot cut (u in 0..1)."""
    if u <= 0.001 or u >= 0.999:
        return
    col_w = width / float(cols)
    # Each column sweeps in and out quickly with 0.07 stagger
    for i in range(cols):
        st = i * 0.075
        loc = clamp01((u - st) / (1.0 - 0.075 * (cols - 1)))
        if loc <= 0.001 or loc >= 0.999:
            continue
        # First half covers down, second half reveals up
        if loc < 0.5:
            p = loc * 2.0
            p = 1.0 - (1.0 - p) ** 3
            y0, y1 = 0.0, height * p
        else:
            p = (loc - 0.5) * 2.0
            p = p * p * p
            y0, y1 = height * p, float(height)
        x = i * col_w
        # Subtle editorial paper shadow edge + crisp paper column
        col_fill = theme.accent if i == 1 else theme.bg_alt
        canvas.drawRect(
            skia.Rect.MakeLTRB(x, y0, x + col_w + 1.0, y1),
            skia.Paint(Color=sk_color(col_fill, 0.98)),
        )
        canvas.drawLine(
            x, y0, x, y1,
            skia.Paint(Color=sk_color(theme.ink, 0.14), StrokeWidth=1.5),
        )
