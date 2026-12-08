from __future__ import annotations

import math
from dataclasses import dataclass

import skia

from .components import FontBank, draw_tracked_string, measure_tracked_text, sk_color
from .easing import (
    clamp01,
    ease_morph,
    ease_swiss_heavy,
    ease_swiss_in,
    lerp,
    progress,
    quantize_time,
)
from .ink_annotations import (
    draw_ink_arrow,
    draw_ink_circle,
    draw_ink_underline,
    draw_marker_highlight,
)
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
    tracking_em: float = 0.0,
) -> float:
    """Draw text auto-shrinking only if needed to fit max_w; supports editorial tracking."""
    sz = start_size
    f = fonts.font(tf, sz)
    w = measure_tracked_text(text, f, tracking_em)
    while w > max_w and sz > min_size:
        sz -= 2.0
        f = fonts.font(tf, sz)
        w = measure_tracked_text(text, f, tracking_em)
    if align == "center":
        dx = x + (max_w - w) * 0.5
    elif align == "right":
        dx = x + max_w - w
    else:
        dx = x
    draw_tracked_string(canvas, text, dx, y, f, paint, tracking_em=tracking_em)
    return w


def _draw_hatch_rect(canvas: skia.Canvas, rect: skia.Rect, color_hex: str, alpha: float = 0.28, step: float = 14.0) -> None:
    """Architectural 45-degree diagonal print hatching (way more editorial than flat pink boxes)."""
    canvas.save()
    canvas.clipRect(rect)
    p = skia.Paint(Color=sk_color(color_hex, alpha), StrokeWidth=2.0, AntiAlias=True)
    h = rect.height()
    x = rect.left() - h
    while x < rect.right() + h:
        canvas.drawLine(x, rect.bottom(), x + h, rect.top(), p)
        x += step
    canvas.restore()


def draw_hero_number_to_bits(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_bits: float,
    frame_idx: int = 0,
) -> Rect:
    """Part 1 Shot 1: Instant-frame0 editorial '6,5' + live 12fps ink underline & callout -> crisp punch-card bits."""
    # Frame 0 is already strong & visible (no empty fade-in!)
    u_in = 0.85 + 0.15 * ease_swiss_in(t, 0.0, 0.28)
    u_bits = ease_swiss_heavy(t, t_bits - 0.10, 0.45)

    # Top giant Swiss display number
    num_y = box.y + 178.0 - u_bits * 54.0
    f_giant = fonts.font(fonts.display_bold, 174)
    txt = "6,5"
    tw = measure_tracked_text(txt, f_giant, tracking_em=-0.04)
    nx = box.x + (box.w - tw) * 0.5
    dy = (1.0 - u_in) * 20.0
    draw_tracked_string(
        canvas,
        txt,
        nx,
        num_y + dy,
        f_giant,
        skia.Paint(Color=sk_color(theme.ink, 1.0), AntiAlias=True),
        tracking_em=-0.04,
    )

    # Beat 1 (0.35s): live 12fps red-ink double underline drawn under 6,5!
    u_ink = ease_swiss_in(t, 0.25, 0.48)
    draw_ink_underline(
        canvas,
        nx - 14.0,
        nx + tw + 14.0,
        num_y + 24.0 + dy,
        theme.accent,
        u_ink,
        frame_idx,
        stroke_w=5.0,
        double=True,
    )

    # Beat 2 (1.55s): Editorial callout arrow pointing to decimal comma -> "ПЛАВАЮЩАЯ ЗАПЯТАЯ"
    if t >= 1.45 and u_bits < 0.75:
        u_arr = ease_swiss_in(t, 1.50, 0.42) * (1.0 - clamp01((u_bits - 0.15) / 0.55))
        if u_arr > 0.02:
            comma_x = box.cx - 8.0
            comma_y = num_y + 36.0 + dy
            draw_ink_arrow(
                canvas,
                (box.x + 265.0, num_y + 126.0 + dy),
                (box.x + 355.0, num_y + 114.0 + dy),
                (comma_x - 4.0, comma_y + 14.0),
                theme.accent_2,
                u_arr,
                frame_idx,
                stroke_w=3.2,
                alpha=u_arr,
            )
            f_note = fonts.font(fonts.display_italic, 35)
            canvas.drawString(
                "дробная часть",
                box.x + 12.0,
                num_y + 136.0 + dy,
                f_note,
                skia.Paint(Color=sk_color(theme.accent_2, u_arr), AntiAlias=True),
            )
            # Small Swiss technical caption on right
            f_cap = fonts.font(fonts.mono_med, 20)
            draw_tracked_string(
                canvas,
                "КАК ЗАПИСАТЬ?",
                box.x2 - 220.0,
                num_y + 132.0 + dy,
                f_cap,
                skia.Paint(Color=sk_color(theme.ink_muted, u_arr), AntiAlias=True),
                tracking_em=0.10,
            )

    # Beat 3 (t_bits): Crisp sharp-cornered Swiss bit strip (0/1 punch-card table with bit indices!)
    if u_bits > 0.01:
        f_lbl = fonts.font(fonts.mono_bold, 26)
        lbl = "ТОЛЬКО 0 И 1 В ПАМЯТИ"
        lw = measure_tracked_text(lbl, f_lbl, tracking_em=0.12)
        ly = num_y + 94.0
        # Thin rules flanking the label
        side_w = max(16.0, (box.w - lw - 44.0) * 0.5)
        p_rule = skia.Paint(Color=sk_color(theme.ink, 0.25 * u_bits), StrokeWidth=1.5)
        canvas.drawLine(box.x, ly - 8.0, box.x + side_w * u_bits, ly - 8.0, p_rule)
        canvas.drawLine(box.x2 - side_w * u_bits, ly - 8.0, box.x2, ly - 8.0, p_rule)
        draw_tracked_string(
            canvas, lbl, box.cx - lw * 0.5, ly, f_lbl,
            skia.Paint(Color=sk_color(theme.accent, u_bits), AntiAlias=True),
            tracking_em=0.12,
        )

        bits = "0100000011010000"
        cols = 8
        gap = 8.0
        cw = (box.w - gap * (cols - 1)) / cols
        ch = 88.0
        f_bit = fonts.font(fonts.mono_bold, 42)
        f_idx = fonts.font(fonts.mono_med, 14)
        grid_y = ly + 36.0

        for idx, b in enumerate(bits):
            r, c = divmod(idx, cols)
            cu = ease_swiss_in(t, t_bits + 0.04 + idx * 0.025, 0.20)
            if cu <= 0.01:
                continue
            x = box.x + c * (cw + gap)
            y = grid_y + r * (ch + 18.0) + (1.0 - cu) * 18.0
            is_one = b == "1"
            cell_rect = skia.Rect.MakeXYWH(x, y, cw, ch)
            if is_one:
                canvas.drawRect(cell_rect, skia.Paint(Color=sk_color(theme.accent, cu)))
                fg_c = theme.surface
            else:
                canvas.drawRect(cell_rect, skia.Paint(Color=sk_color(theme.surface, 0.72 * cu)))
                canvas.drawRect(
                    cell_rect,
                    skia.Paint(Color=sk_color(theme.ink, 0.28 * cu), Style=skia.Paint.kStroke_Style, StrokeWidth=1.5),
                )
                fg_c = theme.ink
            # Tiny architectural bit index in top-left corner of each tile
            canvas.drawString(
                f"{idx:02d}",
                x + 6.0,
                y + 18.0,
                f_idx,
                skia.Paint(Color=sk_color(fg_c, 0.55 * cu), AntiAlias=True),
            )
            bw = f_bit.measureText(b)
            canvas.drawString(
                b,
                x + (cw - bw) * 0.5,
                y + ch * 0.72,
                f_bit,
                skia.Paint(Color=sk_color(fg_c, cu), AntiAlias=True),
            )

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
    frame_idx: int = 0,
) -> Rect:
    """Part 1 Shot 2: Open Swiss Editorial ruled rows (NO rounded cards!) + Focus Pull DoF + Multiply marker."""
    rows = [
        (
            "01",
            t_big,
            f'$ 6 thin 500 #text(fill: rgb("{theme.ink_muted}"))[$ = $] +6","5 #text(fill: rgb("{theme.accent}"))[$ times 10^3 $] $',
            r"$ times 10^3 $",
            "ЗУМ ВПЕРЁД · × 1 000",
            theme.accent,
        ),
        (
            "02",
            t_small,
            f'$ 0","0065 #text(fill: rgb("{theme.ink_muted}"))[$ = $] +6","5 #text(fill: rgb("{theme.accent_2}"))[$ times 10^(-3) $] $',
            r"$ times 10^(-3) $",
            "ЗУМ НАЗАД · ÷ 1 000",
            theme.accent_2,
        ),
    ]
    row_h = 204.0
    gap = 18.0

    for idx, (num_code, t0, math_expr, zoom_part_expr, sub_lbl, col) in enumerate(rows):
        u = ease_swiss_in(t, t0, 0.30)
        if u <= 0.01:
            continue
        is_blurred = (idx == 0 and t >= t_small + 0.12 and t < t_base2 - 0.1)
        y = box.y + 8.0 + idx * (row_h + gap) + (1.0 - u) * 20.0

        # Optional optical Focus Pull (DoF blur) when attention shifts to row 2!
        if is_blurred:
            blur_u = ease_swiss_in(t, t_small + 0.12, 0.25)
            save_p = skia.Paint(
                ImageFilter=skia.ImageFilters.Blur(2.2 * blur_u, 2.2 * blur_u),
                Alphaf=lerp(1.0, 0.56, blur_u),
            )
            canvas.saveLayer(skia.Rect.MakeXYWH(box.x - 12, y - 12, box.w + 24, row_h + 24), save_p)

        # Open Swiss grid structural rules (thick 3.5px accent lead + full 1.5px hairline top & bottom)
        canvas.drawLine(box.x, y, box.x + 88.0 * u, y, skia.Paint(Color=sk_color(col, u), StrokeWidth=4.0))
        canvas.drawLine(box.x + 88.0 * u, y, box.x + box.w * u, y, skia.Paint(Color=sk_color(theme.ink, 0.22 * u), StrokeWidth=1.5))
        canvas.drawLine(box.x, y + row_h, box.x + box.w * u, y + row_h, skia.Paint(Color=sk_color(theme.ink, 0.14 * u), StrokeWidth=1.0))

        # Left column index
        f_num = fonts.font(fonts.mono_bold, 22)
        draw_tracked_string(canvas, num_code, box.x, y + 36.0, f_num, skia.Paint(Color=sk_color(col, u), AntiAlias=True), tracking_em=0.10)

        # Publication-grade Typst STIX Two Math equation directly on open paper!
        eq_rect = Rect(box.x + 62.0, y + 40.0, box.w - 76.0, 86.0)
        eq_drawn = draw_typst_in_rect(
            canvas,
            math_expr,
            theme.ink,
            eq_rect,
            alpha=u,
            align="left",
            valign="center",
            font_size_pt=34.0,
            ppi=360.0,
            math_font=theme.font_math_family,
        )

        # Pixel-exact 12fps ink underline strictly under the exponent zoom part (× 10^3 / × 10^-3)!
        u_hl = ease_swiss_in(t, t0 + 0.26, 0.34)
        if u_hl > 0.02 and eq_drawn.w > 0:
            full_img = get_typst_image(math_expr, theme.ink, font_size_pt=34.0, ppi=360.0, math_font=theme.font_math_family)
            part_img = get_typst_image(zoom_part_expr, col, font_size_pt=34.0, ppi=360.0, math_font=theme.font_math_family)
            part_w = eq_drawn.w * (float(part_img.width()) / max(1.0, float(full_img.width())))
            draw_ink_underline(
                canvas,
                eq_drawn.x2 - part_w - 4.0,
                eq_drawn.x2 + 4.0,
                eq_drawn.y2 + 8.0,
                col,
                u_hl,
                frame_idx,
                stroke_w=3.8,
                alpha=0.90,
            )

        # Crisp tracked Martian Mono Condensed metadata subtitle
        f_sub = fonts.font(fonts.mono_bold, 24)
        draw_tracked_string(
            canvas, sub_lbl, box.x + 62.0, y + 168.0, f_sub,
            skia.Paint(Color=sk_color(col, u), AntiAlias=True),
            tracking_em=0.10,
        )

        if is_blurred:
            canvas.restore()

    # Bottom crisp Swiss print band (sharp 0px corners!) when speaker says "только вместо десяток — двойки"
    if t >= t_base2 - 0.1:
        ub = ease_swiss_in(t, t_base2, 0.26)
        by = box.y + 2 * (row_h + gap) + 20.0 + (1.0 - ub) * 18.0
        bh = 114.0
        # Full-bleed sharp vermilion band with crisp left register mark
        canvas.drawRect(skia.Rect.MakeXYWH(box.x, by, box.w * ub, bh), skia.Paint(Color=sk_color(theme.accent, 1.0)))
        txt_c = theme.surface

        lbl = "В КОМПЬЮТЕРЕ:"
        f_lbl = fonts.font(fonts.mono_bold, 28)
        lbl_w = measure_tracked_text(lbl, f_lbl, tracking_em=0.10)
        math_img = get_typst_image(
            r"$ 10^n arrow.r 2^n $",
            txt_c,
            font_size_pt=36.0,
            ppi=360.0,
            math_font=theme.font_math_family,
        )
        target_mh = 58.0
        scale = min(target_mh / float(math_img.height()), (box.w - lbl_w - 84.0) / float(math_img.width()))
        mw = float(math_img.width()) * scale
        mh = float(math_img.height()) * scale
        gap_x = 28.0
        total_w = lbl_w + gap_x + mw
        sx = box.cx - total_w * 0.5
        if ub > 0.35:
            a_txt = clamp01((ub - 0.35) / 0.55)
            draw_tracked_string(
                canvas, lbl, sx, by + bh * 0.5 + 10.0, f_lbl,
                skia.Paint(Color=sk_color(txt_c, a_txt), AntiAlias=True),
                tracking_em=0.10,
            )
            sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
            canvas.drawImageRect(
                math_img,
                skia.Rect.MakeXYWH(sx + lbl_w + gap_x, by + (bh - mh) * 0.5 - 7.0, mw, mh),
                sampling,
                skia.Paint(Alphaf=a_txt, AntiAlias=True),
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
    frame_idx: int = 0,
) -> Rect:
    """Part 1 Shot 3: Reactive Swiss Grid — active row expands crisply with 12fps ink accent, inactive rows compress!"""
    cards = [
        ("01", t_sign, r"$ plus.minus $", "ЗНАК", "Плюс или минус", "1 БИТ", theme.accent_3),
        ("02", t_exp, r"$ times 2^n $", "ЭКСПОНЕНТА", "Ручка зума · масштаб", "ДИАПАЗОН", theme.accent),
        ("03", t_mant, r'$ 1","x x $', "МАНТИССА", "Подробные цифры", "ТОЧНОСТЬ", theme.accent_2),
    ]
    # Smooth reactive expansion weights for each row
    w_act = [0.0, 0.0, 0.0]
    if t < t_exp - 0.12:
        w_act[0] = 1.0
    elif t < t_mant - 0.12:
        tr = ease_swiss_in(t, t_exp - 0.12, 0.28)
        w_act[0] = 1.0 - tr
        w_act[1] = tr
    else:
        tr = ease_swiss_in(t, t_mant - 0.12, 0.28)
        w_act[1] = 1.0 - tr
        w_act[2] = tr

    y_cur = box.y + 6.0
    gap = 18.0
    for idx, (code, t0, math_sym, title, desc, badge, col) in enumerate(cards):
        if t < t0 - 0.12:
            continue
        u = ease_swiss_in(t, t0 - 0.06, 0.28)
        act = w_act[idx]
        row_h = lerp(136.0, 214.0, act)
        y = y_cur + (1.0 - u) * 20.0

        # Subtle optical blur on compressed inactive rows (Focus Pull!)
        blur_amt = (1.0 - act) * 1.4
        if blur_amt > 0.15:
            canvas.saveLayer(
                skia.Rect.MakeXYWH(box.x - 10, y - 10, box.w + 20, row_h + 20),
                skia.Paint(ImageFilter=skia.ImageFilters.Blur(blur_amt, blur_amt), Alphaf=lerp(0.58, 1.0, act)),
            )

        # Open Swiss rules (no SaaS rounded border!)
        rule_w = lerp(1.5, 4.0, act)
        canvas.drawLine(box.x, y, box.x + box.w * u, y, skia.Paint(Color=sk_color(col if act > 0.4 else theme.ink, lerp(0.22, 1.0, act) * u), StrokeWidth=rule_w))
        canvas.drawLine(box.x, y + row_h, box.x + box.w * u, y + row_h, skia.Paint(Color=sk_color(theme.ink, 0.16 * u), StrokeWidth=1.0))

        # Left sharp Swiss color block (0px corners!) with Typst math symbol
        sym_w = lerp(136.0, 178.0, act)
        canvas.drawRect(
            skia.Rect.MakeXYWH(box.x, y + rule_w * 0.5, sym_w, row_h - rule_w * 0.5),
            skia.Paint(Color=sk_color(col, lerp(0.75, 1.0, act) * u)),
        )
        sym_box = Rect(box.x + 18.0, y + 28.0, sym_w - 36.0, row_h - 56.0)
        draw_typst_in_rect(
            canvas,
            math_sym,
            theme.surface,
            sym_box,
            alpha=u,
            align="center",
            valign="center",
            font_size_pt=38.0,
            ppi=360.0,
            math_font=theme.font_math_family,
        )

        # Right editorial typography
        tx = box.x + sym_w + 28.0
        tw = box.w - sym_w - 40.0
        f_code = fonts.font(fonts.mono_bold, 20)
        draw_tracked_string(canvas, f"{code}  /  {badge}", tx, y + 36.0, f_code, skia.Paint(Color=sk_color(col, u), AntiAlias=True), tracking_em=0.10)

        title_sz = lerp(38.0, 50.0, act)
        draw_text_fit(
            canvas, fonts, fonts.display_bold, title, tw, title_sz, 32,
            tx, y + lerp(86.0, 108.0, act),
            skia.Paint(Color=sk_color(theme.ink, u), AntiAlias=True),
            tracking_em=-0.025,
        )
        draw_text_fit(
            canvas, fonts, fonts.display_italic if act > 0.5 else fonts.body_reg, desc, tw, lerp(28.0, 38.0, act), 24,
            tx, y + lerp(120.0, 162.0, act),
            skia.Paint(Color=sk_color(theme.ink_muted, u), AntiAlias=True),
        )

        # Live 12fps ink underline under the expanded active row's description
        if act > 0.65:
            u_ul = ease_swiss_in(t, t0 + 0.25, 0.36) * act
            draw_ink_underline(canvas, tx, tx + min(tw * 0.72, 320.0), y + 178.0, col, u_ul, frame_idx, stroke_w=3.2, alpha=0.85)

        if blur_amt > 0.15:
            canvas.restore()

        y_cur += row_h + gap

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
    scale_to_32: bool = False,
    focus_part: str | None = None,
    cut_tail_u: float = 0.0,
    right_note: str | None = None,
    frame_idx: int = 0,
) -> Rect:
    """Swiss engineering blueprint proportional bit strip (0px sharp blocks, ruler ticks, paper slice cut!)."""
    u = ease_swiss_in(t, t0, 0.30)
    if u <= 0.01:
        return Rect(box.x, box.y, 0, 0)

    canvas.save()
    canvas.translate(0.0, (1.0 - u) * 18.0)

    # Top hairline rule
    canvas.drawLine(box.x, box.y, box.x + box.w * u, box.y, skia.Paint(Color=sk_color(theme.ink, 0.25 * u), StrokeWidth=1.5))

    # Header row
    f_hdr = fonts.font(fonts.display_bold, 42)
    f_meta = fonts.font(fonts.mono_med, 23)
    hy = box.y + 44.0
    nw = draw_tracked_string(canvas, fmt.name, box.x, hy, f_hdr, skia.Paint(Color=sk_color(theme.ink, u), AntiAlias=True), tracking_em=-0.025)
    draw_tracked_string(canvas, f"  ·  {fmt.bytes_label}", box.x + nw + 4.0, hy - 3.0, f_meta, skia.Paint(Color=sk_color(theme.ink_muted, u), AntiAlias=True), tracking_em=0.08)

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
        pw = measure_tracked_text(pfx, f_meta, tracking_em=0.08)
        start_x = box.x2 - (pw + mw + 4.0)
        draw_tracked_string(canvas, pfx, start_x, hy - 3.0, f_meta, skia.Paint(Color=sk_color(rn_col, u), AntiAlias=True), tracking_em=0.08)
        sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
        canvas.drawImageRect(
            m_img,
            skia.Rect.MakeXYWH(start_x + pw + 4.0, hy - mh + 3.0, mw, mh),
            sampling,
            skia.Paint(Alphaf=u, AntiAlias=True),
        )
    else:
        rn = right_note if right_note is not None else f"MAX {fmt.max_label}"
        rn_w = measure_tracked_text(rn, f_meta, tracking_em=0.08)
        draw_tracked_string(canvas, rn, box.x2 - rn_w, hy - 3.0, f_meta, skia.Paint(Color=sk_color(rn_col, u), AntiAlias=True), tracking_em=0.08)

    bar_y = hy + 24.0
    bar_h = 114.0
    gap = 6.0

    denom_bits = 32 if scale_to_32 else fmt.total_bits
    total_w = box.w * (fmt.total_bits / denom_bits) if scale_to_32 else box.w
    sign_w = 70.0
    rem_w = total_w - sign_w - 2 * gap
    rem_bits = fmt.exp_bits + fmt.frac_bits
    exp_w = max(136.0, rem_w * (fmt.exp_bits / rem_bits))
    frac_w = max(142.0, rem_w - exp_w)

    # Architectural bit-ruler tick marks along top of bar
    f_tick = fonts.font(fonts.mono_med, 14)
    p_tick = skia.Paint(Color=sk_color(theme.ink_muted, 0.65 * u), StrokeWidth=1.0, AntiAlias=True)
    for tx, tl in [
        (box.x, f"BIT {fmt.total_bits - 1}"),
        (box.x + sign_w + gap, f"EXP ({fmt.exp_bits})"),
        (box.x + sign_w + exp_w + 2 * gap, f"MANT ({fmt.frac_bits})"),
    ]:
        canvas.drawLine(tx, bar_y - 9.0, tx, bar_y - 2.0, p_tick)
        canvas.drawString(tl, tx + 5.0, bar_y - 5.0, f_tick, p_tick)

    segs: list[tuple[str, float, float, str, str, str, float, float, float]] = []
    # (part_id, x, w, big_lbl, sub_lbl, color, drop_y, rot_deg, alpha_mult)
    x_cur = box.x
    segs.append(("sign", x_cur, sign_w, "±", "1", theme.accent_3, 0.0, 0.0, 1.0))
    x_cur += sign_w + gap
    exp_col = theme.danger if focus_part == "danger_exp" else theme.accent
    segs.append(("exp", x_cur, exp_w, f"{fmt.exp_bits} БИТ", "МАСШТАБ", exp_col, 0.0, 0.0, 1.0))
    x_cur += exp_w + gap

    if cut_tail_u > 0.005 and fmt.frac_bits == 23:
        kept_w = frac_w * (7.0 / 23.0) - 4.0
        cut_w = frac_w - kept_w - 8.0
        segs.append(("frac", x_cur, kept_w, "7", "ТОЧН.", theme.accent_2, 0.0, 0.0, 1.0))
        cu = ease_morph(cut_tail_u, 0.0, 1.0)
        segs.append(("cut", x_cur + kept_w + 8.0 + cu * 22.0, cut_w, "−16 БИТ", "ОТРЕЗАЛИ", theme.danger, cu * 86.0, cu * 5.2, max(0.0, 1.0 - cu * 0.80)))
        cut_line_x = x_cur + kept_w + 4.0
    else:
        segs.append(("frac", x_cur, frac_w, f"{fmt.frac_bits} БИТ", "ТОЧНОСТЬ", theme.accent_2, 0.0, 0.0, 1.0))
        cut_line_x = None

    for idx, (pid, sx, sw, big_l, sub_l, col, drop_y, rot_deg, am) in enumerate(segs):
        su = ease_swiss_in(t, t0 + 0.04 + idx * 0.06, 0.24)
        if su <= 0.01 or am <= 0.01:
            continue
        is_f = (
            focus_part is None
            or focus_part == pid
            or (focus_part == "danger_exp" and pid == "exp")
            or (pid == "cut")
        )
        al = (0.98 if is_f else 0.24) * su * am
        sy = bar_y + drop_y + (1.0 - su) * 14.0
        jx = math.sin(quantize_time(t, 12.0) * 60.0) * 3.0 if (focus_part == "danger_exp" and pid == "exp") else 0.0

        canvas.save()
        if abs(rot_deg) > 0.05:
            canvas.rotate(rot_deg, sx + sw * 0.2, sy)
        rect = skia.Rect.MakeXYWH(sx + jx, sy, sw, bar_h)
        canvas.drawRect(rect, skia.Paint(Color=sk_color(col, al)))
        if pid == "cut":
            _draw_hatch_rect(canvas, rect, theme.surface, alpha=0.26 * am, step=14.0)
        fg = theme.surface if is_f else theme.ink
        draw_text_fit(canvas, fonts, fonts.display_bold, big_l, sw - 14, 44, 24, sx + jx + 7, sy + 58, skia.Paint(Color=sk_color(fg, al), AntiAlias=True), align="center", tracking_em=-0.025)
        draw_text_fit(canvas, fonts, fonts.mono_bold, sub_l, sw - 12, 20, 14, sx + jx + 6, sy + 92, skia.Paint(Color=sk_color(fg, al * 0.90), AntiAlias=True), align="center", tracking_em=0.08)
        canvas.restore()

    # Crisp dashed red scissor-cut line when slicing FP32 -> BF16
    if cut_line_x is not None and cut_tail_u > 0.02:
        lu = clamp01(cut_tail_u * 2.4)
        dash = skia.DashPathEffect.Make([10.0, 6.0], 0.0)
        p_cut = skia.Paint(
            Color=sk_color(theme.danger, 0.96 * (1.0 - 0.25 * cut_tail_u)),
            StrokeWidth=4.0,
            PathEffect=dash,
            AntiAlias=True,
        )
        canvas.drawLine(cut_line_x, bar_y - 24, cut_line_x, bar_y + (bar_h + 26) * lu, p_cut)

    canvas.restore()
    return Rect(box.x, box.y, box.w, (bar_y + bar_h + 10) - box.y)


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
    frame_idx: int = 0,
) -> Rect:
    """Part 2 Shot 1: Instant-frame0 editorial equation 40 000 + 30 000 -> strike-out -> = ∞ with 12fps red ink oval!"""
    # Mode editorial stamp top-left (sharp 0px print stamp!)
    if t >= t_fp16 - 0.25:
        um = ease_swiss_in(t, t_fp16 - 0.20, 0.22)
        bw, bh = 310.0, 50.0
        bx = box.cx - bw * 0.5
        by = box.y + 8.0
        col = theme.danger if t >= t_inf else theme.accent
        canvas.drawRect(skia.Rect.MakeXYWH(bx, by, bw, bh), skia.Paint(Color=sk_color(col, um)))
        lbl = "FP16 · OVERFLOW" if t >= t_inf else "ФОРМАТ: FP16"
        draw_text_fit(canvas, fonts, fonts.mono_bold, lbl, bw - 20, 24, 18, bx + 10, by + 33, skia.Paint(Color=sk_color(theme.surface, um), AntiAlias=True), align="center", tracking_em=0.10)

    # Huge addition expression — visible right at frame 0 (u1 starts at 0.85!)
    y_expr = box.y + 188.0
    u1 = 0.85 + 0.15 * ease_swiss_in(t, 0.0, 0.24)
    u2 = ease_swiss_in(t, max(0.0, t_30k - 0.12), 0.26)
    f_num = fonts.font(fonts.display_bold, 102)
    tr = -0.035
    s1 = "40 000"
    s_plus = " + "
    s2 = "30 000"
    w1 = measure_tracked_text(s1, f_num, tr)
    wp = measure_tracked_text(s_plus, f_num, tr)
    w2 = measure_tracked_text(s2, f_num, tr)
    tot = w1 + wp + w2
    sx = box.cx - tot * 0.5
    draw_tracked_string(canvas, s1, sx, y_expr + (1 - u1) * 16, f_num, skia.Paint(Color=sk_color(theme.ink, 1.0), AntiAlias=True), tracking_em=tr)
    if u2 > 0.01:
        draw_tracked_string(canvas, s_plus, sx + w1, y_expr + (1 - u2) * 18, f_num, skia.Paint(Color=sk_color(theme.accent, u2), AntiAlias=True), tracking_em=tr)
        draw_tracked_string(canvas, s2, sx + w1 + wp, y_expr + (1 - u2) * 18, f_num, skia.Paint(Color=sk_color(theme.ink, u2), AntiAlias=True), tracking_em=tr)

    # Crisp double arithmetic rule
    ul = 0.5 + 0.5 * ease_swiss_in(t, 0.15, 0.35)
    canvas.drawLine(box.x + 56, y_expr + 40, box.x + 56 + (box.w - 112) * ul, y_expr + 40, skia.Paint(Color=sk_color(theme.ink, 0.85), StrokeWidth=3.0))

    # Result: Spectral Italic "= 70 000 ?" -> explodes into crisp "= ∞" circled with live 12fps red ink oval!
    if t >= t_inf - 0.08:
        ui = ease_swiss_in(t, t_inf - 0.06, 0.22)
        u_circ = ease_swiss_in(t, t_inf + 0.08, 0.36)
        f_inf = fonts.font(fonts.display_bold, 178)
        res_s = "= ∞"
        rw = f_inf.measureText(res_s)
        ry = y_expr + 220.0 + (1.0 - ui) * 18.0
        canvas.drawString(res_s, box.cx - rw * 0.5, ry, f_inf, skia.Paint(Color=sk_color(theme.danger, ui), AntiAlias=True))

        # Live 12fps red-pen circle around ∞!
        draw_ink_circle(
            canvas,
            Rect(box.cx - rw * 0.58, ry - 138.0, rw * 1.16, 152.0),
            theme.danger,
            u_circ,
            frame_idx,
            stroke_w=4.5,
        )

        # Print stamp caption below
        st_y = y_expr + 292.0
        canvas.drawLine(box.x + 140, st_y - 28, box.x2 - 140, st_y - 28, skia.Paint(Color=sk_color(theme.danger, 0.35 * ui), StrokeWidth=1.5))
        draw_text_fit(
            canvas, fonts, fonts.mono_bold, "ОБУЧЕНИЕ ПАДАЕТ  ·  NaN", box.w, 28, 22,
            box.x, st_y + 4, skia.Paint(Color=sk_color(theme.danger, ui), AntiAlias=True), align="center", tracking_em=0.10,
        )
    elif t >= t_30k + 0.25:
        uq = ease_swiss_in(t, t_30k + 0.25, 0.24)
        draw_text_fit(
            canvas, fonts, fonts.display_italic, "= 70 000 ?", box.w, 98, 60,
            box.x, y_expr + 172, skia.Paint(Color=sk_color(theme.ink_muted, uq), AntiAlias=True), align="center",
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
    frame_idx: int = 0,
) -> Rect:
    """Part 2 Shot 3: Architectural graduated ruler 0..74k with 45-deg hatched danger zone & physical breakthrough!"""
    u_wall = ease_swiss_in(t, t_wall, 0.28)
    if u_wall <= 0.01:
        return Rect(box.x, box.y, 0, 0)

    f_mono = fonts.font(fonts.mono_bold, 26)
    if t >= t_crash:
        draw_text_fit(canvas, fonts, fonts.display_bold, "70 000  →  ∞", box.w, 82, 52, box.x, box.y + 84, skia.Paint(Color=sk_color(theme.danger, 1.0), AntiAlias=True), align="center", tracking_em=-0.025)
        draw_ink_underline(canvas, box.cx - 210, box.cx + 210, box.y + 102, theme.danger, ease_swiss_in(t, t_crash, 0.30), frame_idx, stroke_w=4.5, double=True)
    elif t >= t_add30:
        draw_text_fit(canvas, fonts, fonts.display_bold, "40 000 + 30 000 = 70 000", box.w, 64, 44, box.x, box.y + 82, skia.Paint(Color=sk_color(theme.ink, 1.0), AntiAlias=True), align="center", tracking_em=-0.03)
    elif t >= t_add40:
        draw_text_fit(canvas, fonts, fonts.display_bold, "40 000", box.w, 84, 56, box.x, box.y + 82, skia.Paint(Color=sk_color(theme.accent_2, 1.0), AntiAlias=True), align="center", tracking_em=-0.03)
    else:
        draw_text_fit(canvas, fonts, fonts.display_bold, "ПОТОЛОК FP16: 65 504", box.w, 58, 40, box.x, box.y + 82, skia.Paint(Color=sk_color(theme.danger, u_wall), AntiAlias=True), align="center", tracking_em=-0.02)

    track_y = box.y + 170.0
    track_h = 114.0
    max_scale = 74000.0
    wall_x = box.x + box.w * (65504.0 / max_scale)

    # Sharp architectural track with hairline border
    track_rect = skia.Rect.MakeXYWH(box.x, track_y, box.w, track_h)
    canvas.drawRect(track_rect, skia.Paint(Color=sk_color(theme.surface, 0.85)))
    canvas.drawRect(track_rect, skia.Paint(Color=sk_color(theme.ink, 0.35), Style=skia.Paint.kStroke_Style, StrokeWidth=1.5))

    # 45-deg print hatching in danger overflow zone right of wall!
    danger_zone = skia.Rect.MakeLTRB(wall_x, track_y, box.x2, track_y + track_h)
    _draw_hatch_rect(canvas, danger_zone, theme.danger, alpha=0.36, step=12.0)

    # Graduated ruler ticks below track (0, 20k, 40k, 60k)
    f_tk = fonts.font(fonts.mono_med, 18)
    for val, lbl in [(0, "0"), (20000, "20K"), (40000, "40K")]:
        tx = box.x + box.w * (val / max_scale)
        canvas.drawLine(tx, track_y + track_h, tx, track_y + track_h + 12, skia.Paint(Color=sk_color(theme.ink, 0.45), StrokeWidth=1.5))
        canvas.drawString(lbl, tx, track_y + track_h + 36, f_tk, skia.Paint(Color=sk_color(theme.ink_muted, 0.9), AntiAlias=True))

    # Segment 1: 40 000 (sharp cobalt block)
    u40 = ease_swiss_in(t, t_add40, 0.32)
    w40 = box.w * (40000.0 / max_scale) * u40
    if w40 > 4:
        canvas.drawRect(skia.Rect.MakeXYWH(box.x + 2, track_y + 8, w40 - 4, track_h - 16), skia.Paint(Color=sk_color(theme.accent_2, 0.96)))
        if w40 > 140:
            draw_text_fit(canvas, fonts, fonts.mono_bold, "40 000", w40 - 20, 34, 22, box.x + 8, track_y + 68, skia.Paint(Color=sk_color(theme.surface, u40), AntiAlias=True), align="center", tracking_em=0.04)

    # Segment 2: +30 000 smashing through the 65 504 wall
    if t >= t_add30:
        u30 = ease_morph(t, t_add30, 0.80)
        w30 = box.w * (30000.0 / max_scale) * u30
        x30 = box.x + box.w * (40000.0 / max_scale)
        is_over = (x30 + w30) > wall_x
        c30 = theme.danger if (is_over and t >= t_crash - 0.25) else theme.accent
        canvas.drawRect(skia.Rect.MakeXYWH(x30, track_y + 8, w30, track_h - 16), skia.Paint(Color=sk_color(c30, 0.98)))
        if w30 > 120:
            draw_text_fit(canvas, fonts, fonts.mono_bold, "+30 000", w30 - 16, 32, 20, x30 + 8, track_y + 68, skia.Paint(Color=sk_color(theme.surface, 1.0), AntiAlias=True), align="center", tracking_em=0.04)

    # Hard vertical red wall at 65 504
    canvas.drawLine(wall_x, track_y - 30, wall_x, track_y + track_h + 30, skia.Paint(Color=sk_color(theme.danger, 1.0), StrokeWidth=5.0))
    wl = "MAX 65 504"
    ww = measure_tracked_text(wl, f_mono, tracking_em=0.08)
    draw_tracked_string(canvas, wl, min(box.x2 - ww, wall_x - ww * 0.5), track_y + track_h + 68, f_mono, skia.Paint(Color=sk_color(theme.danger, 1.0), AntiAlias=True), tracking_em=0.08)

    # Bottom inverse red Swiss print alert band when speaker says "градиенты сгорают"
    if t >= t_grad - 0.1:
        ug = ease_swiss_in(t, t_grad, 0.26)
        gy = track_y + track_h + 104.0 + (1.0 - ug) * 16.0
        gh = 88.0
        canvas.drawRect(skia.Rect.MakeXYWH(box.x, gy, box.w * ug, gh), skia.Paint(Color=sk_color(theme.danger, 1.0)))
        if ug > 0.35:
            draw_text_fit(
                canvas, fonts, fonts.mono_bold, "ГРАДИЕНТЫ → NaN  ·  ОБУЧЕНИЕ УПАЛО", box.w - 32, 28, 20,
                box.x + 16, gy + 54, skia.Paint(Color=sk_color(theme.surface, clamp01((ug - 0.35) / 0.55)), AntiAlias=True), align="center", tracking_em=0.08,
            )

    return box


def draw_compare_payoff_rows(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t_bf16_ok: float,
    frame_idx: int = 0,
) -> Rect:
    """Part 2 Shot 5 top: Crisp Swiss editorial verdict table (FP16 crossed out vs BF16 highlighted with marker!)."""
    row_h = 104.0
    gap = 18.0

    # Row 1: FP16 crashed (clean ruled row, dimmed & crossed)
    u1 = ease_swiss_in(t, t_bf16_ok - 3.0, 0.26)
    canvas.drawLine(box.x, box.y, box.x + box.w * u1, box.y, skia.Paint(Color=sk_color(theme.ink, 0.22), StrokeWidth=1.5))
    canvas.drawLine(box.x, box.y + row_h, box.x + box.w * u1, box.y + row_h, skia.Paint(Color=sk_color(theme.ink, 0.15), StrokeWidth=1.0))
    canvas.drawRect(skia.Rect.MakeXYWH(box.x, box.y, 10.0, row_h), skia.Paint(Color=sk_color(theme.danger, 0.72 * u1)))
    draw_text_fit(canvas, fonts, fonts.mono_bold, "FP16   40 000 + 30 000", box.w * 0.58, 28, 20, box.x + 26, box.y + 62, skia.Paint(Color=sk_color(theme.ink_muted, 0.85 * u1), AntiAlias=True), tracking_em=0.04)
    draw_text_fit(canvas, fonts, fonts.display_bold, "= ∞  CRASH", box.w * 0.36, 36, 26, box.x + box.w * 0.62, box.y + 64, skia.Paint(Color=sk_color(theme.danger, 0.90 * u1), AntiAlias=True), align="right", tracking_em=-0.01)

    # Row 2: BF16 succeeds — bold rule, yellow Multiply highlighter on "= 70 144 OK" + 12fps ink underline!
    u2 = ease_swiss_in(t, t_bf16_ok - 0.22, 0.28)
    y2 = box.y + row_h + gap + (1.0 - u2) * 16.0
    h2 = row_h + 14.0
    canvas.drawLine(box.x, y2, box.x + box.w * u2, y2, skia.Paint(Color=sk_color(theme.accent_3, u2), StrokeWidth=4.0))
    canvas.drawLine(box.x, y2 + h2, box.x + box.w * u2, y2 + h2, skia.Paint(Color=sk_color(theme.ink, 0.25 * u2), StrokeWidth=1.5))
    canvas.drawRect(skia.Rect.MakeXYWH(box.x, y2, 10.0, h2), skia.Paint(Color=sk_color(theme.accent_3, u2)))

    draw_text_fit(canvas, fonts, fonts.mono_bold, "BF16   40 000 + 30 000", box.w * 0.54, 28, 20, box.x + 26, y2 + 68, skia.Paint(Color=sk_color(theme.ink, u2), AntiAlias=True), tracking_em=0.04)
    res_w = draw_text_fit(canvas, fonts, fonts.mono_bold, "= 70 144 OK", box.w * 0.42, 34, 24, box.x + box.w * 0.56, y2 + 70, skia.Paint(Color=sk_color(theme.accent_3, u2), AntiAlias=True), align="right", tracking_em=0.04)

    u_hl = ease_swiss_in(t, t_bf16_ok + 0.05, 0.30)
    if u_hl > 0.02:
        x_end = box.x + box.w * 0.98
        draw_ink_underline(canvas, x_end - res_w - 4.0, x_end + 2.0, y2 + 86, theme.accent_3, u_hl, frame_idx, stroke_w=3.8)

    return Rect(box.x, box.y, box.w, 2 * row_h + gap + 18)
