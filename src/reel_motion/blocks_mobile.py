from __future__ import annotations

import math
from dataclasses import dataclass

import skia

from .components import FontBank, sk_color
from .easing import clamp01, ease_editorial, ease_morph, lerp, progress, spring_punch, spring_settle, spring_snappy
from .layout import Rect
from .math_typst import draw_typst_in_rect, get_typst_image
from .themes import Theme


def draw_text_fit(
    canvas: skia.Canvas,
    fonts: FontBank,
    tf: skia.Typeface,
    text: str,
    max_w: float,
    start_size: float,
    min_size: float,
    x: float,
    y: float,
    paint: skia.Paint,
    align: str = "left",  # "left" | "center" | "right"
) -> float:
    """Draw text auto-shrinking only if needed to fit max_w; returns actual width."""
    sz = start_size
    f = fonts.font(tf, sz)
    w = f.measureText(text)
    while w > max_w and sz > min_size:
        sz -= 2.0
        f = fonts.font(tf, sz)
        w = f.measureText(text)
    if align == "center":
        dx = x + (max_w - w) * 0.5
    elif align == "right":
        dx = x + max_w - w
    else:
        dx = x
    canvas.drawString(text, dx, y, f, paint)
    return w


def draw_hero_number_to_bits(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_bits: float,
) -> Rect:
    """Part 1 Shot 1: Huge tactile '6,5' morphing into bold 0/1 binary tiles."""
    u_in = spring_settle(t, 0.08)
    u_bits = progress(t, t_bits, 0.55)

    # Top giant number card
    num_y = box.y + 150 - u_bits * 35.0
    f_giant = fonts.font(fonts.display_bold, 152)
    txt = "6,5"
    tw = f_giant.measureText(txt)
    dy = (1.0 - u_in) * 40.0
    canvas.drawString(
        txt,
        box.x + (box.w - tw) * 0.5,
        num_y + dy,
        f_giant,
        skia.Paint(Color=sk_color(theme.ink, clamp01(u_in * 1.4)), AntiAlias=True),
    )

    # Subtle accent underline under 6,5
    u_bar = ease_editorial(t, 0.25, 0.35)
    canvas.drawLine(
        box.cx - 120 * u_bar,
        num_y + 26 + dy,
        box.cx + 120 * u_bar,
        num_y + 26 + dy,
        skia.Paint(Color=sk_color(theme.accent, 0.95), StrokeWidth=5.0, AntiAlias=True),
    )

    # Downward arrow + bold 8-bit chunky tiles (huge 78px cells, super readable on phone!)
    if u_bits > 0.01:
        f_arr = fonts.font(fonts.mono_bold, 44)
        au = spring_snappy(t, t_bits)
        arr = "↓   ТОЛЬКО 0 И 1"
        aw = f_arr.measureText(arr)
        canvas.drawString(
            arr,
            box.x + (box.w - aw) * 0.5,
            num_y + 98,
            f_arr,
            skia.Paint(Color=sk_color(theme.accent, clamp01(au)), AntiAlias=True),
        )

        bits = "0100000011010000"
        # Two clean rows of 8 chunky tiles (each 92 x 86 px!)
        cols = 8
        gap = 12.0
        cw = (box.w - gap * (cols - 1)) / cols
        ch = 84.0
        f_bit = fonts.font(fonts.mono_bold, 44)
        grid_y = num_y + 135.0

        for idx, b in enumerate(bits):
            r, c = divmod(idx, cols)
            cu = spring_snappy(t, t_bits + 0.08 + idx * 0.032)
            if cu <= 0.01:
                continue
            x = box.x + c * (cw + gap)
            y = grid_y + r * (ch + gap) + (1.0 - cu) * 28.0
            is_one = b == "1"
            bg_c = theme.accent if is_one else theme.surface
            fg_c = theme.bg if (theme.is_dark and is_one) else (theme.surface if (not theme.is_dark and is_one) else theme.ink)
            rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, cw, ch), theme.corner_radius + 2, theme.corner_radius + 2)
            canvas.drawRRect(rr, skia.Paint(Color=sk_color(bg_c, clamp01(cu)), AntiAlias=True))
            if not is_one:
                canvas.drawRRect(
                    rr,
                    skia.Paint(Color=sk_color(theme.surface_border, clamp01(cu)), Style=skia.Paint.kStroke_Style, StrokeWidth=2.0, AntiAlias=True),
                )
            bw = f_bit.measureText(b)
            canvas.drawString(b, x + (cw - bw) * 0.5, y + ch * 0.68, f_bit, skia.Paint(Color=sk_color(fg_c, clamp01(cu)), AntiAlias=True))

    return box


def draw_scientific_zoom(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_big: float,
    t_small: float,
    t_base2: float,
) -> Rect:
    """Part 1 Shot 2: Huge crystal-clear Typst STIX Two Math scientific notation rows -> base 2."""
    rows = [
        (
            t_big,
            f'$ 6 thin 500 #text(fill: rgb("{theme.ink_muted}"))[$ = $] +6","5 #text(fill: rgb("{theme.accent}"))[$ times 10^3 $] $',
            "ЗУМ ВПЕРЁД · × 1 000",
            theme.accent,
        ),
        (
            t_small,
            f'$ 0","0065 #text(fill: rgb("{theme.ink_muted}"))[$ = $] +6","5 #text(fill: rgb("{theme.accent_2}"))[$ times 10^(-3) $] $',
            "ЗУМ НАЗАД · ÷ 1 000",
            theme.accent_2,
        ),
    ]
    card_h = 192.0
    gap = 26.0

    for idx, (t0, math_expr, sub_lbl, col) in enumerate(rows):
        u = spring_settle(t, t0)
        if u <= 0.01:
            continue
        dim = 0.42 if (idx == 0 and t >= t_small + 0.15 and t < t_base2) else 1.0
        alpha = clamp01(u) * dim
        y = box.y + 10.0 + idx * (card_h + gap) + (1.0 - u) * 32.0
        rect = skia.Rect.MakeXYWH(box.x, y, box.w, card_h)
        rr = skia.RRect.MakeRectXY(rect, theme.corner_radius + 2, theme.corner_radius + 2)
        canvas.drawRRect(rr, skia.Paint(Color=sk_color(theme.surface, 0.94 * alpha), AntiAlias=True))
        canvas.drawRRect(
            rr,
            skia.Paint(Color=sk_color(col if dim > 0.8 else theme.surface_border, 0.9 * clamp01(u)), Style=skia.Paint.kStroke_Style, StrokeWidth=2.5, AntiAlias=True),
        )
        # Left color bar
        canvas.drawRect(skia.Rect.MakeXYWH(box.x, y, 8.0, card_h), skia.Paint(Color=sk_color(col, alpha)))

        # Publication-grade Typst STIX Two Math equation
        eq_rect = Rect(box.x + 34.0, y + 26.0, box.w - 64.0, 82.0)
        draw_typst_in_rect(
            canvas,
            math_expr,
            theme.ink,
            eq_rect,
            alpha=alpha,
            align="left",
            valign="center",
            font_size_pt=32.0,
            ppi=360.0,
            math_font=theme.font_math_family,
        )

        # Big readable subtitle (30 px!)
        f_sub = fonts.font(fonts.mono_bold, 29)
        p_col = skia.Paint(Color=sk_color(col, alpha), AntiAlias=True)
        canvas.drawString(sub_lbl, box.x + 34.0, y + 156.0, f_sub, p_col)

    # Bottom callout banner when speaker says "только вместо десяток — двойки"
    if t >= t_base2 - 0.1:
        ub = spring_snappy(t, t_base2)
        al_b = clamp01(ub)
        by = box.y + 2 * (card_h + gap) + 12.0 + (1.0 - al_b) * 24.0
        bh = 112.0
        br = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box.x, by, box.w, bh), theme.corner_radius + 2, theme.corner_radius + 2)
        canvas.drawRRect(br, skia.Paint(Color=sk_color(theme.accent, al_b), AntiAlias=True))
        txt_c = theme.bg if theme.is_dark else theme.surface

        # Crisp editorial label + true Typst STIX Two Math (10^n -> 2^n), optically centered together
        lbl = "В КОМПЬЮТЕРЕ:"
        f_lbl = fonts.font(fonts.display_bold, 36)
        lbl_w = f_lbl.measureText(lbl)
        math_img = get_typst_image(
            r"$ 10^n arrow.r 2^n $",
            txt_c,
            font_size_pt=34.0,
            ppi=360.0,
            math_font=theme.font_math_family,
        )
        target_mh = 54.0
        scale = min(target_mh / float(math_img.height()), (box.w - lbl_w - 88.0) / float(math_img.width()))
        mw = float(math_img.width()) * scale
        mh = float(math_img.height()) * scale
        gap_x = 26.0
        total_w = lbl_w + gap_x + mw
        sx = box.cx - total_w * 0.5
        canvas.drawString(lbl, sx, by + bh * 0.5 + 13.0, f_lbl, skia.Paint(Color=sk_color(txt_c, al_b), AntiAlias=True))
        sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
        canvas.drawImageRect(
            math_img,
            skia.Rect.MakeXYWH(sx + lbl_w + gap_x, by + (bh - mh) * 0.5 - 7.0, mw, mh),
            sampling,
            skia.Paint(Alphaf=al_b, AntiAlias=True),
        )

    return box


def draw_anatomy_stack(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_sign: float,
    t_exp: float,
    t_mant: float,
) -> Rect:
    """Part 1 Shot 3: 3 massive tactile stacked cards (Sign / Exponent=Zoom / Mantissa=Details)."""
    cards = [
        (t_sign, r"$ plus.minus $", "1. ЗНАК", "Плюс или минус", "1 БИТ", theme.accent_3),
        (t_exp, r"$ times 2^n $", "2. ЭКСПОНЕНТА", "Ручка зума · масштаб", "ДИАПАЗОН", theme.accent),
        (t_mant, r'$ 1","x x $', "3. МАНТИССА", "Подробные цифры", "ТОЧНОСТЬ", theme.accent_2),
    ]
    # Determine which card is currently active
    active_idx = 0
    if t >= t_mant - 0.15:
        active_idx = 2
    elif t >= t_exp - 0.15:
        active_idx = 1

    card_h = 166.0
    gap = 24.0
    for idx, (t0, math_sym, title, desc, badge, col) in enumerate(cards):
        if t < t0 - 0.12:
            continue
        u = spring_snappy(t, t0 - 0.05)
        is_active = idx == active_idx
        alpha = (1.0 if is_active else 0.42) * clamp01(u)
        y = box.y + idx * (card_h + gap) + (1.0 - clamp01(u)) * 34.0
        rect = skia.Rect.MakeXYWH(box.x, y, box.w, card_h)
        rr = skia.RRect.MakeRectXY(rect, theme.corner_radius + 4, theme.corner_radius + 4)

        canvas.drawRRect(rr, skia.Paint(Color=sk_color(theme.surface, 0.96 * alpha), AntiAlias=True))
        stroke_w = 3.5 if is_active else 1.5
        canvas.drawRRect(
            rr,
            skia.Paint(Color=sk_color(col if is_active else theme.surface_border, alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=stroke_w, AntiAlias=True),
        )

        # Left symbol square (162 x card_h) rendered via Typst STIX Two Math
        sym_w = 166.0
        sym_rect = skia.Rect.MakeXYWH(box.x, y, sym_w, card_h)
        canvas.drawRRect(
            skia.RRect.MakeRectXY(sym_rect, theme.corner_radius + 4, theme.corner_radius + 4),
            skia.Paint(Color=sk_color(col, alpha), AntiAlias=True),
        )
        sym_fg = theme.bg if theme.is_dark else theme.surface
        sym_box = Rect(box.x + 20.0, y + 36.0, sym_w - 40.0, card_h - 72.0)
        draw_typst_in_rect(
            canvas,
            math_sym,
            sym_fg,
            sym_box,
            alpha=alpha,
            align="center",
            valign="center",
            font_size_pt=36.0,
            ppi=360.0,
            math_font=theme.font_math_family,
        )

        # Right copy (HUGE mobile-legible text: 44px title + 34px desc!)
        tx = box.x + sym_w + 26.0
        tw = box.w - sym_w - 42.0
        draw_text_fit(canvas, fonts, fonts.display_bold, title, tw, 44, 34, tx, y + 66, skia.Paint(Color=sk_color(theme.ink, alpha), AntiAlias=True))
        draw_text_fit(canvas, fonts, fonts.body_reg, desc, tw, 34, 28, tx, y + 114, skia.Paint(Color=sk_color(theme.ink_muted, alpha), AntiAlias=True))

        # Top-right tag
        f_badge = fonts.font(fonts.mono_bold, 24)
        bw = f_badge.measureText(badge)
        canvas.drawString(badge, box.x2 - bw - 20, y + 36, f_badge, skia.Paint(Color=sk_color(col, alpha), AntiAlias=True))

    return box


@dataclass(frozen=True)
class PropFormat:
    name: str
    total_bits: int
    bytes_label: str
    sign_bits: int
    exp_bits: int
    frac_bits: int
    max_label: str
    max_typst: str | None = None


P_FP32 = PropFormat("FP32", 32, "4 БАЙТА", 1, 8, 23, "3,4 × 10^38", r'$ 3","4 times 10^(38) $')
P_FP16 = PropFormat("FP16", 16, "2 БАЙТА", 1, 5, 10, "65 504", None)
P_BF16 = PropFormat("BF16", 16, "2 БАЙТА", 1, 8, 7, "3,4 × 10^38", r'$ 3","4 times 10^(38) $')


def draw_proportional_bar(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    fmt: PropFormat,
    t: float,
    t0: float,
    scale_to_32: bool = False,        # If True, 16-bit formats take 50% width or align to 32-bit scale!
    focus_part: str | None = None,    # None | "sign" | "exp" | "frac" | "danger_exp"
    cut_tail_u: float = 0.0,          # 0..1 animates physically cutting right 16 bits off FP32 -> BF16!
    right_note: str | None = None,
) -> Rect:
    """Mobile-first HUGE proportional bit blocks (height 118px, bold labels inside — NO tiny 20px cells!)."""
    u = spring_settle(t, t0)
    if u <= 0.01:
        return Rect(box.x, box.y, 0, 0)

    canvas.save()
    canvas.translate(0.0, (1.0 - u) * 28.0)

    # Header row (38px title + 28px meta)
    f_hdr = fonts.font(fonts.mono_bold, 38)
    f_meta = fonts.font(fonts.mono_med, 28)
    hy = box.y + 38.0
    canvas.drawString(fmt.name, box.x, hy, f_hdr, skia.Paint(Color=sk_color(theme.ink, clamp01(u * 1.4)), AntiAlias=True))
    nw = f_hdr.measureText(fmt.name)
    canvas.drawString(f"  ·  {fmt.bytes_label}", box.x + nw, hy - 2, f_meta, skia.Paint(Color=sk_color(theme.ink_muted, clamp01(u)), AntiAlias=True))

    rn_col = theme.danger if focus_part == "danger_exp" else (theme.accent if focus_part == "exp" else theme.ink_muted)
    if right_note is None and fmt.max_typst is not None:
        m_img = get_typst_image(
            fmt.max_typst,
            rn_col,
            font_size_pt=24.0,
            ppi=320.0,
            math_font=theme.font_math_family,
        )
        mh = 30.0
        mw = float(m_img.width()) * (mh / float(m_img.height()))
        pfx = "MAX "
        pw = f_meta.measureText(pfx)
        start_x = box.x2 - (pw + mw + 4.0)
        canvas.drawString(pfx, start_x, hy - 2, f_meta, skia.Paint(Color=sk_color(rn_col, clamp01(u)), AntiAlias=True))
        sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
        canvas.drawImageRect(
            m_img,
            skia.Rect.MakeXYWH(start_x + pw + 4.0, hy - mh + 4.0, mw, mh),
            sampling,
            skia.Paint(Alphaf=clamp01(u), AntiAlias=True),
        )
    else:
        rn = right_note if right_note is not None else f"MAX {fmt.max_label}"
        rn_w = f_meta.measureText(rn)
        canvas.drawString(rn, box.x2 - rn_w, hy - 2, f_meta, skia.Paint(Color=sk_color(rn_col, clamp01(u)), AntiAlias=True))

    # Proportional bar geometry (HUGE 116px height!)
    bar_y = hy + 20.0
    bar_h = 114.0
    gap = 10.0

    # Give sign a readable minimum width (72px), distribute rest proportionally to bits
    denom_bits = 32 if scale_to_32 else fmt.total_bits
    total_w = box.w * (fmt.total_bits / denom_bits) if scale_to_32 else box.w
    sign_w = 72.0
    rem_w = total_w - sign_w - 2 * gap
    rem_bits = fmt.exp_bits + fmt.frac_bits
    exp_w = max(132.0, rem_w * (fmt.exp_bits / rem_bits))
    frac_w = max(140.0, rem_w - exp_w)

    # Build segments (if cut_tail_u > 0 on FP32, split frac into 7 kept + 16 cut!)
    segs: list[tuple[str, float, float, str, str, str, float, float]] = []
    # (part_id, x, w, big_lbl, sub_lbl, color, drop_y, alpha_mult)
    x_cur = box.x
    segs.append(("sign", x_cur, sign_w, "±", "1", theme.accent_3, 0.0, 1.0))
    x_cur += sign_w + gap
    exp_col = theme.danger if focus_part == "danger_exp" else theme.accent
    segs.append(("exp", x_cur, exp_w, f"{fmt.exp_bits} БИТ", "МАСШТАБ", exp_col, 0.0, 1.0))
    x_cur += exp_w + gap

    if cut_tail_u > 0.005 and fmt.frac_bits == 23:
        kept_w = frac_w * (7.0 / 23.0) - 4.0
        cut_w = frac_w - kept_w - 8.0
        segs.append(("frac", x_cur, kept_w, "7", "ТОЧН.", theme.accent_2, 0.0, 1.0))
        cu = ease_morph(cut_tail_u, 0.0, 1.0)
        segs.append(("cut", x_cur + kept_w + 8.0 + cu * 18.0, cut_w, "−16 БИТ", "ОТРЕЗАЛИ", theme.danger, cu * 75.0, max(0.0, 1.0 - cu * 0.85)))
        cut_line_x = x_cur + kept_w + 4.0
    else:
        segs.append(("frac", x_cur, frac_w, f"{fmt.frac_bits} БИТ", "ТОЧНОСТЬ", theme.accent_2, 0.0, 1.0))
        cut_line_x = None

    for idx, (pid, sx, sw, big_l, sub_l, col, drop_y, am) in enumerate(segs):
        su = spring_snappy(t, t0 + 0.05 + idx * 0.07)
        if su <= 0.01 or am <= 0.01:
            continue
        is_f = (
            focus_part is None
            or focus_part == pid
            or (focus_part == "danger_exp" and pid == "exp")
            or (pid == "cut")
        )
        al = (0.96 if is_f else 0.25) * clamp01(su) * am
        sy = bar_y + drop_y + (1.0 - clamp01(su)) * 18.0

        jx = math.sin(t * 75.0) * 4.0 if (focus_part == "danger_exp" and pid == "exp") else 0.0
        rrect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + jx, sy, sw, bar_h), theme.corner_radius + 3, theme.corner_radius + 3)

        if theme.is_dark and is_f and focus_part is not None and pid != "cut":
            canvas.drawRRect(
                rrect,
                skia.Paint(Color=sk_color(col, 0.26 * clamp01(su)), MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 10.0)),
            )

        canvas.drawRRect(rrect, skia.Paint(Color=sk_color(col, al), AntiAlias=True))

        fg = theme.bg if (theme.is_dark and is_f) else (theme.surface if (not theme.is_dark and is_f) else theme.ink)
        draw_text_fit(canvas, fonts, fonts.display_bold, big_l, sw - 14, 42, 26, sx + jx + 7, sy + 58, skia.Paint(Color=sk_color(fg, al), AntiAlias=True), align="center")
        draw_text_fit(canvas, fonts, fonts.mono_bold, sub_l, sw - 12, 22, 16, sx + jx + 6, sy + 92, skia.Paint(Color=sk_color(fg, al * 0.88), AntiAlias=True), align="center")

    # Crisp animated red scissor/cut line when slicing FP32 -> BF16
    if cut_line_x is not None and cut_tail_u > 0.02:
        lu = clamp01(cut_tail_u * 2.5)
        p_cut = skia.Paint(Color=sk_color(theme.danger, 0.95 * (1.0 - 0.3 * cut_tail_u)), StrokeWidth=5.0, AntiAlias=True)
        canvas.drawLine(cut_line_x, bar_y - 22, cut_line_x, bar_y + (bar_h + 24) * lu, p_cut)

    canvas.restore()
    return Rect(box.x, box.y, box.w, (bar_y + bar_h + 8) - box.y)


def draw_calc_crash_hero(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_40k: float,
    t_30k: float,
    t_fp16: float,
    t_inf: float,
) -> Rect:
    """Part 2 Shot 1: Massive calculator hook: 40 000 + 30 000 -> FP16 -> = ∞ CRASH!"""
    # Mode badge top-center
    if t >= t_fp16 - 0.15:
        um = spring_snappy(t, t_fp16 - 0.10)
        bw, bh = 310.0, 56.0
        bx = box.cx - bw * 0.5
        by = box.y + 8.0
        col = theme.danger if t >= t_inf else theme.accent
        rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(bx, by, bw, bh), theme.corner_radius + 2, theme.corner_radius + 2)
        canvas.drawRRect(rr, skia.Paint(Color=sk_color(col, clamp01(um)), AntiAlias=True))
        fg = theme.bg if theme.is_dark else theme.surface
        lbl = "FP16 · OVERFLOW" if t >= t_inf else "РЕЖИМ: FP16"
        draw_text_fit(canvas, fonts, fonts.mono_bold, lbl, bw - 20, 30, 22, bx + 10, by + 39, skia.Paint(Color=sk_color(fg, clamp01(um)), AntiAlias=True), align="center")

    # Huge addition expression: 40 000 + 30 000
    y_expr = box.y + 195.0
    u1 = spring_snappy(t, t_40k)
    u2 = spring_snappy(t, t_30k)
    if u1 > 0.01:
        f_num = fonts.font(fonts.display_bold, 92)
        p_ink = skia.Paint(Color=sk_color(theme.ink, clamp01(u1 * 1.4)), AntiAlias=True)
        p_acc = skia.Paint(Color=sk_color(theme.accent, clamp01(u2 * 1.4)), AntiAlias=True)
        s1 = "40 000"
        s_plus = " + "
        s2 = "30 000"
        w1 = f_num.measureText(s1)
        wp = f_num.measureText(s_plus)
        w2 = f_num.measureText(s2)
        tot = w1 + wp + w2
        sx = box.cx - tot * 0.5
        canvas.drawString(s1, sx, y_expr + (1 - u1) * 32, f_num, p_ink)
        if u2 > 0.01:
            canvas.drawString(s_plus, sx + w1, y_expr + (1 - u2) * 32, f_num, p_acc)
            canvas.drawString(s2, sx + w1 + wp, y_expr + (1 - u2) * 32, f_num, skia.Paint(Color=sk_color(theme.ink, clamp01(u2 * 1.4)), AntiAlias=True))

    # Divider line
    if t >= t_30k + 0.25:
        ul = ease_editorial(t, t_30k + 0.25, 0.3)
        canvas.drawLine(box.x + 60, y_expr + 44, box.x + 60 + (box.w - 120) * ul, y_expr + 44, skia.Paint(Color=sk_color(theme.surface_border, 0.9), StrokeWidth=3.0))

    # Result: starts as "= 70 000?" then violently explodes into "= ∞"
    if t >= t_inf - 0.05:
        ui = spring_punch(t, t_inf)
        jx = math.sin(t * 95.0) * 6.0 * max(0.0, 1.0 - (t - t_inf) * 1.2)
        f_inf = fonts.font(fonts.display_bold, 168)
        res_s = "= ∞"
        rw = f_inf.measureText(res_s)
        if theme.is_dark:
            canvas.drawString(
                res_s,
                box.cx - rw * 0.5 + jx,
                y_expr + 215 + (1 - clamp01(ui)) * 30,
                f_inf,
                skia.Paint(Color=sk_color(theme.danger, 0.35), MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14.0)),
            )
        canvas.drawString(
            res_s,
            box.cx - rw * 0.5 + jx,
            y_expr + 215 + (1 - clamp01(ui)) * 30,
            f_inf,
            skia.Paint(Color=sk_color(theme.danger, clamp01(ui * 1.5)), AntiAlias=True),
        )
        draw_text_fit(
            canvas, fonts, fonts.mono_bold, "ОБУЧЕНИЕ ПАДАЕТ  ·  NaN", box.w, 34, 24,
            box.x, y_expr + 280, skia.Paint(Color=sk_color(theme.danger, clamp01(ui)), AntiAlias=True), align="center",
        )
    elif t >= t_30k + 0.45:
        uq = spring_snappy(t, t_30k + 0.45)
        draw_text_fit(
            canvas, fonts, fonts.display_bold, "= 70 000 ?", box.w, 96, 60,
            box.x, y_expr + 175, skia.Paint(Color=sk_color(theme.ink_muted, clamp01(uq)), AntiAlias=True), align="center",
        )

    return box


def draw_additive_overflow_bar(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_wall: float,
    t_add40: float,
    t_add30: float,
    t_crash: float,
    t_grad: float,
) -> Rect:
    """Part 2 Shot 3: Physical bar of 40 000 + docked 30 000 physically smashing through the 65 504 wall!"""
    u_wall = spring_settle(t, t_wall)
    if u_wall <= 0.01:
        return Rect(box.x, box.y, 0, 0)

    # Top huge readout
    f_big = fonts.font(fonts.display_bold, 72)
    f_mono = fonts.font(fonts.mono_bold, 32)
    if t >= t_crash:
        jx = math.sin(t * 85.0) * 5.0 * max(0.0, 1.0 - (t - t_crash) * 0.9)
        draw_text_fit(canvas, fonts, fonts.mono_bold, "70 000  →  ∞", box.w, 72, 48, box.x + jx, box.y + 82, skia.Paint(Color=sk_color(theme.danger, 1.0), AntiAlias=True), align="center")
    elif t >= t_add30:
        draw_text_fit(canvas, fonts, fonts.display_bold, "40 000 + 30 000 = 70 000", box.w, 60, 44, box.x, box.y + 78, skia.Paint(Color=sk_color(theme.ink, 1.0), AntiAlias=True), align="center")
    elif t >= t_add40:
        draw_text_fit(canvas, fonts, fonts.display_bold, "40 000", box.w, 78, 56, box.x, box.y + 78, skia.Paint(Color=sk_color(theme.accent_2, 1.0), AntiAlias=True), align="center")
    else:
        draw_text_fit(canvas, fonts, fonts.display_bold, "ПОТОЛОК FP16: 65 504", box.w, 56, 40, box.x, box.y + 78, skia.Paint(Color=sk_color(theme.danger, clamp01(u_wall)), AntiAlias=True), align="center")

    # Scale track: 0 .. 74 000 mapped to box.w; wall at 65 504 (~88.5%)
    track_y = box.y + 165.0
    track_h = 112.0
    max_scale = 74000.0
    wall_x = box.x + box.w * (65504.0 / max_scale)

    # Background track
    canvas.drawRRect(
        skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box.x, track_y, box.w, track_h), theme.corner_radius + 2, theme.corner_radius + 2),
        skia.Paint(Color=sk_color(theme.surface, 0.9), AntiAlias=True),
    )
    # Danger zone right of wall
    canvas.drawRect(
        skia.Rect.MakeLTRB(wall_x, track_y, box.x2, track_y + track_h),
        skia.Paint(Color=sk_color(theme.danger, 0.22)),
    )

    # Segment 1: 40 000 (physically fits comfortably below wall!)
    u40 = spring_snappy(t, t_add40)
    w40 = box.w * (40000.0 / max_scale) * clamp01(u40)
    if w40 > 4:
        r40 = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box.x, track_y + 8, w40 - 4, track_h - 16), theme.corner_radius, theme.corner_radius)
        canvas.drawRRect(r40, skia.Paint(Color=sk_color(theme.accent_2, 0.92), AntiAlias=True))
        fg = theme.bg if theme.is_dark else theme.surface
        if w40 > 140:
            draw_text_fit(canvas, fonts, fonts.mono_bold, "40 000", w40 - 20, 38, 24, box.x + 8, track_y + 68, skia.Paint(Color=sk_color(fg, clamp01(u40)), AntiAlias=True), align="center")

    # Segment 2: + 30 000 physically docks right onto 40 000 and SMASHES through the 65 504 wall!
    if t >= t_add30:
        u30 = ease_morph(t, t_add30, 0.85)
        w30 = box.w * (30000.0 / max_scale) * clamp01(u30)
        x30 = box.x + box.w * (40000.0 / max_scale)
        is_over = (x30 + w30) > wall_x
        c30 = theme.danger if (is_over and t >= t_crash - 0.3) else theme.accent
        jx = math.sin(t * 90.0) * 4.0 if t >= t_crash else 0.0
        r30 = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x30 + jx, track_y + 8, w30, track_h - 16), theme.corner_radius, theme.corner_radius)
        canvas.drawRRect(r30, skia.Paint(Color=sk_color(c30, 0.95), AntiAlias=True))
        fg = theme.bg if theme.is_dark else theme.surface
        if w30 > 120:
            draw_text_fit(canvas, fonts, fonts.mono_bold, "+30 000", w30 - 16, 36, 22, x30 + jx + 8, track_y + 68, skia.Paint(Color=sk_color(fg, 1.0), AntiAlias=True), align="center")

    # Vertical RED WALL at 65 504 (drawn over bar so breakthrough is unmistakable!)
    canvas.drawLine(wall_x, track_y - 34, wall_x, track_y + track_h + 36, skia.Paint(Color=sk_color(theme.danger, 1.0), StrokeWidth=6.0, AntiAlias=True))
    wl = "MAX 65 504"
    ww = f_mono.measureText(wl)
    canvas.drawString(wl, min(box.x2 - ww, wall_x - ww * 0.5), track_y + track_h + 74, f_mono, skia.Paint(Color=sk_color(theme.danger, 1.0), AntiAlias=True))
    canvas.drawString("0", box.x, track_y + track_h + 74, f_mono, skia.Paint(Color=sk_color(theme.ink_muted, 0.9), AntiAlias=True))

    # Bottom crash alert card when speaker says "градиенты сгорают, обучение падает"
    if t >= t_grad - 0.1:
        ug = spring_snappy(t, t_grad)
        gy = track_y + track_h + 106.0 + (1 - clamp01(ug)) * 20
        gh = 94.0
        gr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box.x, gy, box.w, gh), theme.corner_radius + 2, theme.corner_radius + 2)
        canvas.drawRRect(gr, skia.Paint(Color=sk_color(theme.danger, 0.20 * clamp01(ug)), AntiAlias=True))
        canvas.drawRRect(gr, skia.Paint(Color=sk_color(theme.danger, 0.95 * clamp01(ug)), Style=skia.Paint.kStroke_Style, StrokeWidth=3.0, AntiAlias=True))
        draw_text_fit(
            canvas, fonts, fonts.mono_bold, "ГРАДИЕНТЫ → NaN  ·  ОБУЧЕНИЕ УПАЛО", box.w - 32, 34, 24,
            box.x + 16, gy + 58, skia.Paint(Color=sk_color(theme.danger, clamp01(ug)), AntiAlias=True), align="center",
        )

    return box


def draw_compare_payoff_rows(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_bf16_ok: float,
) -> Rect:
    """Part 2 Shot 5 top: Big clean side-by-side verdict rows FP16 (∞ ✗) vs BF16 (70 144 ✓)."""
    row_h = 108.0
    gap = 20.0

    # Row 1: FP16 crashed (dimmed reminder)
    u1 = spring_settle(t, t_bf16_ok - 3.0)
    r1 = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box.x, box.y, box.w, row_h), theme.corner_radius + 2, theme.corner_radius + 2)
    canvas.drawRRect(r1, skia.Paint(Color=sk_color(theme.surface, 0.65 * clamp01(u1)), AntiAlias=True))
    canvas.drawRect(skia.Rect.MakeXYWH(box.x, box.y, 8, row_h), skia.Paint(Color=sk_color(theme.danger, 0.75)))
    draw_text_fit(canvas, fonts, fonts.mono_bold, "FP16   40 000 + 30 000", box.w * 0.62, 34, 24, box.x + 28, box.y + 66, skia.Paint(Color=sk_color(theme.ink_muted, 0.9), AntiAlias=True))
    draw_text_fit(canvas, fonts, fonts.mono_bold, "= ∞  CRASH", box.w * 0.34, 38, 28, box.x + box.w * 0.63, box.y + 68, skia.Paint(Color=sk_color(theme.danger, 0.95), AntiAlias=True), align="right")

    # Row 2: BF16 succeeds!
    u2 = spring_snappy(t, t_bf16_ok - 0.25)
    y2 = box.y + row_h + gap + (1.0 - clamp01(u2)) * 22.0
    r2 = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(box.x, y2, box.w, row_h + 12), theme.corner_radius + 2, theme.corner_radius + 2)
    canvas.drawRRect(r2, skia.Paint(Color=sk_color(theme.surface, 0.98 * clamp01(u2)), AntiAlias=True))
    canvas.drawRRect(r2, skia.Paint(Color=sk_color(theme.accent_2, clamp01(u2)), Style=skia.Paint.kStroke_Style, StrokeWidth=3.5, AntiAlias=True))
    canvas.drawRect(skia.Rect.MakeXYWH(box.x, y2, 10, row_h + 12), skia.Paint(Color=sk_color(theme.accent_2, clamp01(u2))))
    draw_text_fit(canvas, fonts, fonts.mono_bold, "BF16   40 000 + 30 000", box.w * 0.58, 34, 24, box.x + 28, y2 + 72, skia.Paint(Color=sk_color(theme.ink, clamp01(u2)), AntiAlias=True))
    draw_text_fit(canvas, fonts, fonts.mono_bold, "= 70 144 OK", box.w * 0.38, 40, 28, box.x + box.w * 0.59, y2 + 74, skia.Paint(Color=sk_color(theme.accent_2, clamp01(u2)), AntiAlias=True), align="right")

    return Rect(box.x, box.y, box.w, 2 * row_h + gap + 14)
