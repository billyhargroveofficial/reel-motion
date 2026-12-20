from __future__ import annotations

import math
import warnings
from dataclasses import dataclass

import skia

from .easing import (
    clamp01,
    ease_editorial,
    ease_morph,
    ease_swiss_in,
    ease_whip,
    lerp,
    progress,
    spring_punch,
    spring_settle,
    spring_snappy,
)
from .layout import Rect, SafeProfile
from .math_typst import draw_typst_in_rect, get_typst_image, render_typst_formula, trim_transparent_image
from .themes import ASSETS_DIR, Theme, hex_to_rgba
from .timing import CaptionChunk


DEFAULT_FALLBACK_FONTS: tuple[str, ...] = (
    "Onest-SemiBold.ttf",
    "InterTight-SemiBold.ttf",
    "STIXTwoMath-Regular.otf",
    "IBMPlexMono-Medium.ttf",
)

_DEFAULT_FALLBACK_TYPEFACES: list[skia.Typeface] | None = None
_FALLBACK_FONT_CACHE: dict[tuple[int, float], skia.Font] = {}
_MISSING_GLYPHS: dict[str, int] = {}
_MISSING_GLYPH_DETAILS: dict[str, str] = {}
_WARNED_MISSING_GLYPHS: set[tuple[str, str]] = set()


def get_missing_glyphs() -> dict[str, int]:
    """Return mapping `{char: hit_count}` for glyphs missing across primary + fallback fonts."""
    return dict(_MISSING_GLYPHS)


def get_missing_glyph_details() -> dict[str, str]:
    """Return diagnostic details `{char: message}` for unresolved `.notdef` glyphs."""
    return dict(_MISSING_GLYPH_DETAILS)


def reset_missing_glyphs() -> None:
    """Clear accumulated `.notdef` glyph QA counters and one-time warning cache."""
    _MISSING_GLYPHS.clear()
    _MISSING_GLYPH_DETAILS.clear()
    _WARNED_MISSING_GLYPHS.clear()


def _get_default_fallback_typefaces() -> list[skia.Typeface]:
    global _DEFAULT_FALLBACK_TYPEFACES
    if _DEFAULT_FALLBACK_TYPEFACES is None:
        loaded: list[skia.Typeface] = []
        for fname in DEFAULT_FALLBACK_FONTS:
            p = ASSETS_DIR / fname
            if p.exists():
                tf = skia.Typeface.MakeFromFile(str(p))
                if tf is not None:
                    loaded.append(tf)
        _DEFAULT_FALLBACK_TYPEFACES = loaded
    return _DEFAULT_FALLBACK_TYPEFACES


def _cached_sized_font(tf: skia.Typeface, size: float) -> skia.Font:
    key = (id(tf), round(float(size), 2))
    cached = _FALLBACK_FONT_CACHE.get(key)
    if cached is not None:
        return cached
    f = skia.Font(tf, float(size))
    f.setEdging(skia.Font.Edging.kAntiAlias)
    f.setSubpixel(True)
    _FALLBACK_FONT_CACHE[key] = f
    return f


def _typeface_family_name(font: skia.Font) -> str:
    try:
        tf = font.getTypeface()
        if tf is not None:
            name = tf.getFamilyName()
            if name:
                return str(name)
    except Exception:
        pass
    return "<unknown>"


def _record_missing_glyph(ch: str, primary_font: skia.Font, text_sample: str) -> None:
    _MISSING_GLYPHS[ch] = _MISSING_GLYPHS.get(ch, 0) + 1
    fam = _typeface_family_name(primary_font)
    codepoint = f"U+{ord(ch):04X}"
    detail = f"glyph {ch!r} ({codepoint}) missing in {fam} and all fallback fonts (sample={text_sample[:40]!r})"
    _MISSING_GLYPH_DETAILS.setdefault(ch, detail)
    warn_key = (fam, ch)
    if warn_key not in _WARNED_MISSING_GLYPHS:
        _WARNED_MISSING_GLYPHS.add(warn_key)
        warnings.warn(f"[reel-motion QA] {detail}", RuntimeWarning, stacklevel=3)


def _has_glyph(font: skia.Font, ch: str) -> bool:
    glyphs = font.textToGlyphs(ch)
    return bool(glyphs) and all(g != 0 for g in glyphs)


def _split_font_runs(
    text: str,
    primary_font: skia.Font,
    fallback_typefaces: list[skia.Typeface] | None = None,
    record_missing: bool = True,
) -> list[tuple[str, skia.Font]]:
    """Split text into contiguous `(substring, font)` runs with automatic `.notdef` fallback."""
    if not text:
        return []
    glyphs = primary_font.textToGlyphs(text)
    if 0 not in glyphs:
        return [(text, primary_font)]

    fb_list = fallback_typefaces if fallback_typefaces is not None else _get_default_fallback_typefaces()
    size = float(primary_font.getSize())

    runs: list[tuple[str, skia.Font]] = []
    cur_chars: list[str] = []
    cur_font: skia.Font | None = None

    for ch in text:
        if ord(ch) < 32 or ch in "\u200b\ufeff":
            chosen = primary_font
        elif _has_glyph(primary_font, ch):
            chosen = primary_font
        else:
            chosen = primary_font
            found = False
            for fb_tf in fb_list:
                fb_font = _cached_sized_font(fb_tf, size)
                if _has_glyph(fb_font, ch):
                    chosen = fb_font
                    found = True
                    break
            if not found and record_missing:
                _record_missing_glyph(ch, primary_font, text)

        if cur_font is None:
            cur_font = chosen
            cur_chars.append(ch)
        elif chosen is cur_font:
            cur_chars.append(ch)
        else:
            runs.append(("".join(cur_chars), cur_font))
            cur_font = chosen
            cur_chars = [ch]

    if cur_chars and cur_font is not None:
        runs.append(("".join(cur_chars), cur_font))
    return runs


def sk_color(hex_str: str, alpha: float = 1.0) -> int:
    r, g, b, a = hex_to_rgba(hex_str, alpha)
    return skia.ColorSetARGB(a, r, g, b)


def make_variable_typeface(path: str, weight: float | None = None) -> skia.Typeface:
    tf = skia.Typeface.MakeFromFile(path)
    if tf is None:
        raise RuntimeError(f"Failed to load typeface: {path}")
    if weight is not None and hasattr(skia, "FontArguments"):
        try:
            tag = (ord("w") << 24) | (ord("g") << 16) | (ord("h") << 8) | ord("t")
            coord = skia.FontArguments.VariationPosition.Coordinate(tag, float(weight))
            pos = skia.FontArguments.VariationPosition([coord])
            args = skia.FontArguments()
            args.setVariationDesignPosition(pos)
            cloned = tf.makeClone(args)
            if cloned is not None:
                return cloned
        except Exception:
            pass
    return tf


class FontBank:
    """Loaded Skia typefaces with guaranteed Cyrillic coverage, exact weights, and `.notdef` fallback chain."""

    def __init__(self, theme: Theme, fallback_typefaces: list[skia.Typeface] | None = None) -> None:
        self.theme = theme
        self.display_bold = make_variable_typeface(str(theme.font_path(theme.font_display)), weight=630)
        # Prefer dedicated static Medium/Regular companions when available (CoreText ignores variable clones)
        disp_med_p = ASSETS_DIR / theme.font_display.replace("SemiBold", "Medium").replace("Bold", "Medium")
        if disp_med_p.exists() and disp_med_p.name != theme.font_display:
            self.display_med = make_variable_typeface(str(disp_med_p))
        else:
            self.display_med = make_variable_typeface(str(theme.font_path(theme.font_display)), weight=500)
        self.display_italic = make_variable_typeface(str(theme.font_path(theme.font_display_italic)))

        body_reg_p = ASSETS_DIR / theme.font_body.replace("SemiBold", "Regular").replace("Bold", "Regular")
        if body_reg_p.exists() and body_reg_p.name != theme.font_body:
            self.body_reg = make_variable_typeface(str(body_reg_p))
        else:
            self.body_reg = make_variable_typeface(str(theme.font_path(theme.font_body)), weight=460)
        self.body_bold = make_variable_typeface(str(theme.font_path(theme.font_body)), weight=600)
        self.mono_med = make_variable_typeface(str(theme.font_path(theme.font_mono)))
        self.mono_bold = make_variable_typeface(str(theme.font_path(theme.font_mono_bold)))
        self.fallback_typefaces: list[skia.Typeface] = (
            list(fallback_typefaces) if fallback_typefaces is not None else list(_get_default_fallback_typefaces())
        )

    @property
    def missing_glyphs(self) -> dict[str, int]:
        """Current QA counter of glyphs missing even after fallback resolution."""
        return get_missing_glyphs()

    def font(self, tf: skia.Typeface, size: float) -> skia.Font:
        f = skia.Font(tf, size)
        f.setEdging(skia.Font.Edging.kAntiAlias)
        f.setSubpixel(True)
        return f

    def check_text_glyphs(self, text: str, font: skia.Font) -> list[str]:
        """Return unique characters in `text` that map to `.notdef` (glyph_id == 0) in `font`."""
        missing: list[str] = []
        seen: set[str] = set()
        for ch in text:
            if ch in seen or ord(ch) < 32:
                continue
            if not _has_glyph(font, ch):
                missing.append(ch)
                seen.add(ch)
        return missing

    def resolve_font_for_char(self, ch: str, primary_font: skia.Font) -> tuple[skia.Font, bool]:
        """Resolve a single character against `primary_font` and `self.fallback_typefaces`."""
        if _has_glyph(primary_font, ch):
            return primary_font, True
        size = float(primary_font.getSize())
        for fb_tf in self.fallback_typefaces:
            fb_font = _cached_sized_font(fb_tf, size)
            if _has_glyph(fb_font, ch):
                return fb_font, True
        return primary_font, False


def _measure_run(run_text: str, run_font: skia.Font, tr: float) -> tuple[float, int]:
    glyphs = run_font.textToGlyphs(run_text)
    if not glyphs:
        return 0.0, 0
    if abs(tr) < 1e-4:
        return float(run_font.measureText(run_text)), len(glyphs)
    widths = run_font.getWidths(glyphs)
    if not widths:
        return 0.0, 0
    return float(sum(widths) + tr * max(0, len(widths) - 1)), len(widths)


def _draw_run(
    canvas: skia.Canvas,
    run_text: str,
    x: float,
    y: float,
    run_font: skia.Font,
    paint: skia.Paint,
    tr: float,
) -> tuple[float, int]:
    glyphs = run_font.textToGlyphs(run_text)
    if not glyphs:
        return 0.0, 0
    if abs(tr) < 1e-4:
        canvas.drawString(run_text, x, y, run_font, paint)
        return float(run_font.measureText(run_text)), len(glyphs)
    widths = run_font.getWidths(glyphs)
    if not widths:
        return 0.0, 0
    xpos: list[float] = []
    cur = 0.0
    for w in widths:
        xpos.append(cur)
        cur += float(w) + tr
    blob = skia.TextBlob.MakeFromPosTextH(run_text, xpos, y, run_font)
    if blob is not None:
        canvas.drawTextBlob(blob, x, 0.0, paint)
    else:
        canvas.drawString(run_text, x, y, run_font, paint)
    return cur - tr, len(widths)


def measure_tracked_text(
    text: str,
    font: skia.Font,
    tracking_em: float = 0.0,
    fallback_typefaces: list[skia.Typeface] | None = None,
) -> float:
    """Measure string width including editorial letter-spacing and automatic `.notdef` per-glyph fallback."""
    if not text:
        return 0.0
    tr = tracking_em * float(font.getSize())
    runs = _split_font_runs(text, font, fallback_typefaces=fallback_typefaces, record_missing=True)
    if len(runs) == 1:
        w, _ = _measure_run(runs[0][0], runs[0][1], tr)
        return w
    total = 0.0
    drawn_runs = 0
    for run_text, run_font in runs:
        rw, cnt = _measure_run(run_text, run_font, tr)
        if cnt > 0:
            if drawn_runs > 0:
                total += tr
            total += rw
            drawn_runs += 1
    return total


def draw_tracked_string(
    canvas: skia.Canvas,
    text: str,
    x: float,
    y: float,
    font: skia.Font,
    paint: skia.Paint,
    tracking_em: float = 0.0,
    fallback_typefaces: list[skia.Typeface] | None = None,
) -> float:
    """Draw Cyrillic/Latin/math text with editorial tracking and automatic `.notdef` per-glyph fallback."""
    if not text:
        return 0.0
    tr = tracking_em * float(font.getSize())
    runs = _split_font_runs(text, font, fallback_typefaces=fallback_typefaces, record_missing=True)
    if len(runs) == 1:
        w, _ = _draw_run(canvas, runs[0][0], x, y, runs[0][1], paint, tr)
        return w
    cur_x = x
    drawn_runs = 0
    for run_text, run_font in runs:
        if drawn_runs > 0:
            cur_x += tr
        rw, cnt = _draw_run(canvas, run_text, cur_x, y, run_font, paint, tr)
        if cnt > 0:
            cur_x += rw
            drawn_runs += 1
    return cur_x - x


def draw_editorial_background(
    canvas: skia.Canvas,
    theme: Theme,
    profile: SafeProfile,
    t: float,
    total_dur: float,
    section_tag: str,
    episode_code: str = "ML-04 // IEEE-754",
    accent_flash: float = 0.0,
    section_num: str | None = None,
) -> Rect:
    """Full-bleed Swiss Editorial print-sheet canvas (screen-space, zero camera shimmer)."""
    w, h = profile.width, profile.height
    canvas.clear(skia.ColorSetRGB(245, 239, 228) if not theme.is_dark else sk_color(theme.bg))

    # Subtle ambient paper tone warmth (screen-space)
    center_col = sk_color(theme.surface if not theme.is_dark else theme.bg_alt, 0.55 if not theme.is_dark else 1.0)
    edge_col = sk_color(theme.bg, 1.0)
    shader = skia.GradientShader.MakeRadial(
        center=(w * 0.44, h * 0.34),
        radius=h * 0.72,
        colors=[center_col, edge_col],
    )
    canvas.drawRect(skia.Rect.MakeWH(w, h), skia.Paint(Shader=shader))

    # Ultra-delicate architectural print grid (hairline, never competes with content)
    step = theme.grid_step_px
    grid_alpha = 0.34 if not theme.is_dark else 0.52
    grid_paint = skia.Paint(Color=sk_color(theme.grid, grid_alpha), StrokeWidth=1.0, AntiAlias=False)
    for gx in range(0, w + 1, step):
        canvas.drawLine(gx, 0, gx, h, grid_paint)
    for gy in range(0, h + 1, step):
        canvas.drawLine(0, gy, w, gy, grid_paint)

    sc = profile.safe_content

    # Subtle editorial red/vermilion tonal wash on critical overflow (never a blinding flash!)
    if accent_flash > 0.01:
        flash_alpha = (0.11 if not theme.is_dark else 0.24) * accent_flash
        flash_shader = skia.GradientShader.MakeRadial(
            center=(sc.cx, sc.y + 500),
            radius=500,
            colors=[sk_color(theme.danger, flash_alpha), sk_color(theme.danger, 0.0)],
        )
        canvas.drawRect(skia.Rect.MakeWH(w, h), skia.Paint(Shader=flash_shader))

    return profile.slots["meta_bar"]


def draw_meta_bar(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    meta: Rect,
    t: float,
    total_dur: float,
    left_label: str,
    right_label: str,
) -> Rect:
    f_mono = fonts.font(fonts.mono_med, 20)
    f_idx = fonts.font(fonts.mono_bold, 22)
    p_muted = skia.Paint(Color=sk_color(theme.ink_muted, 0.96), AntiAlias=True)
    p_acc = skia.Paint(Color=sk_color(theme.accent, 1.0), AntiAlias=True)

    # Sharp Swiss vermilion square pip (not a rounded LED) + tracked uppercase Martian Mono Condensed
    canvas.drawRect(skia.Rect.MakeXYWH(meta.x, meta.y + 9, 10.0, 10.0), p_acc)
    draw_tracked_string(canvas, left_label.upper(), meta.x + 20, meta.y + 22, f_mono, p_muted, tracking_em=0.09)

    rtxt = right_label.upper()
    rw = measure_tracked_text(rtxt, f_idx, tracking_em=0.10)
    draw_tracked_string(canvas, rtxt, meta.x2 - rw, meta.y + 22, f_idx, p_acc, tracking_em=0.10)

    # Crisp hairline progress rail under meta bar
    rail_y = meta.y + 38
    canvas.drawLine(meta.x, rail_y, meta.x2, rail_y, skia.Paint(Color=sk_color(theme.surface_border, 0.85), StrokeWidth=1.5))
    prog = clamp01(t / max(0.01, total_dur))
    canvas.drawLine(
        meta.x,
        rail_y,
        meta.x + meta.w * prog,
        rail_y,
        skia.Paint(Color=sk_color(theme.accent, 1.0), StrokeWidth=3.0),
    )
    return meta


def draw_kinetic_title(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    slot: Rect,
    t: float,
    t0: float,
    line1: str,
    line2: str,
    accent_line2: bool = True,
    use_italic_line2: bool = False,
    instant_frame0: bool = False,
    section_num: str | None = None,
) -> Rect:
    """Swiss editorial poster headline: tight Inter Tight SemiBold (-0.03em) + true -10deg Spectral Italic."""
    size1 = 80.0
    # Spectral Italic gets +8% optical boost so its x-height matches Inter Tight seamlessly
    size2 = 86.0 if use_italic_line2 else 80.0
    tr1 = -0.030
    tr2 = -0.012 if use_italic_line2 else -0.030

    f1 = fonts.font(fonts.display_bold, size1)
    f2 = fonts.font(fonts.display_italic if use_italic_line2 else fonts.display_bold, size2)

    avail_w = slot.w - (96.0 if section_num else 0.0)
    while measure_tracked_text(line1, f1, tr1) > avail_w and size1 > 50:
        size1 -= 2.0
        f1 = fonts.font(fonts.display_bold, size1)
    while measure_tracked_text(line2, f2, tr2) > slot.w and size2 > 50:
        size2 -= 2.0
        f2 = fonts.font(fonts.display_italic if use_italic_line2 else fonts.display_bold, size2)

    # Swiss Motion Token: 0% overshoot cubic-bezier(.16, 1, .3, 1); instant_frame0 ensures t=0.00 is never blank!
    if instant_frame0:
        u1 = 0.86 + 0.14 * ease_swiss_in(t, 0.0, 0.22)
        u2 = 0.80 + 0.20 * ease_swiss_in(t, 0.03, 0.26)
        rule_u = 0.65 + 0.35 * ease_swiss_in(t, 0.0, 0.32)
    else:
        u1 = ease_swiss_in(t, t0, 0.28)
        u2 = ease_swiss_in(t, t0 + 0.07, 0.30)
        rule_u = ease_swiss_in(t, t0 + 0.10, 0.34)

    p1 = skia.Paint(Color=sk_color(theme.ink, clamp01(u1 * 1.5)), AntiAlias=True)
    col2 = theme.accent if accent_line2 else theme.ink
    p2 = skia.Paint(Color=sk_color(col2, clamp01(u2 * 1.5)), AntiAlias=True)

    # Tight Swiss poster leading (1.03)
    line_h = size1 * 1.04
    y1_base = slot.y + size1 * 0.90
    y2_base = y1_base + line_h

    # Optional architectural Swiss section number in top-right (e.g. "01", "02")
    if section_num:
        f_num = fonts.font(fonts.display_italic, 62)
        nw = f_num.measureText(section_num)
        canvas.drawString(
            section_num,
            slot.x2 - nw,
            y1_base - 6.0,
            f_num,
            skia.Paint(Color=sk_color(theme.accent, 0.88 * clamp01(u1)), AntiAlias=True),
        )

    # Line 1 (masked reveal)
    canvas.save()
    canvas.clipRect(skia.Rect.MakeXYWH(slot.x - 4, slot.y - 10, slot.w + 8, line_h + 14))
    dy1 = (1.0 - u1) * 44.0
    draw_tracked_string(canvas, line1, slot.x, y1_base + dy1, f1, p1, tracking_em=tr1)
    canvas.restore()

    # Line 2 (masked reveal)
    canvas.save()
    canvas.clipRect(skia.Rect.MakeXYWH(slot.x - 4, y1_base + 2, slot.w + 8, size2 * 1.32))
    dy2 = (1.0 - u2) * 44.0
    draw_tracked_string(canvas, line2, slot.x, y2_base + dy2, f2, p2, tracking_em=tr2)
    canvas.restore()

    used_h = (y2_base + size2 * 0.28) - slot.y
    return Rect(slot.x, slot.y, slot.w, used_h)


@dataclass
class BitFormatSpec:
    name: str
    sign_bits: int
    exp_bits: int
    frac_bits: int
    max_label: str
    bytes_label: str


FP32 = BitFormatSpec("FP32", 1, 8, 23, "3.4 × 10³⁸", "4 БАЙТА")
FP16 = BitFormatSpec("FP16", 1, 5, 10, "65 504", "2 БАЙТА")
BF16 = BitFormatSpec("BF16", 1, 8, 7, "3.4 × 10³⁸", "2 БАЙТА")


def draw_bit_bar(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    fmt: BitFormatSpec,
    t: float,
    t0: float,
    focus_part: str | None = None,  # None | "sign" | "exp" | "frac" | "overflow"
    cut_frac_tail_u: float = 0.0,   # 0..1 animates cutting tail of FP32 mantissa down to 7 bits (BF16)
    overflow_u: float = 0.0,        # 0..1 danger pulse on exponent / max badge
    subtitle_right: str | None = None,
) -> Rect:
    """Instrument-grade IEEE-754 bit strip with per-cell spring stagger & field brackets."""
    enter_u = spring_settle(t, t0)
    if enter_u <= 0.005:
        return Rect(box.x, box.y, 0, 0)

    canvas.save()
    dy_enter = (1.0 - enter_u) * 24.0
    canvas.translate(0.0, dy_enter)

    f_title = fonts.font(fonts.mono_bold, 30)
    f_meta = fonts.font(fonts.mono_med, 21)
    f_small = fonts.font(fonts.mono_med, 19)
    f_cell = fonts.font(fonts.mono_bold, 20 if fmt.sign_bits + fmt.exp_bits + fmt.frac_bits <= 16 else 14)

    # Header line: format name + byte badge + max value
    header_y = box.y + 30
    name_color = theme.danger if overflow_u > 0.35 else theme.ink
    name_w = draw_tracked_string(
        canvas,
        fmt.name,
        box.x,
        header_y,
        f_title,
        skia.Paint(Color=sk_color(name_color, clamp01(enter_u * 1.4)), AntiAlias=True),
        fallback_typefaces=fonts.fallback_typefaces,
    )

    badge_txt = f"  ·  {fmt.bytes_label}  ·  {fmt.sign_bits + fmt.exp_bits + fmt.frac_bits} БИТ"
    draw_tracked_string(
        canvas,
        badge_txt,
        box.x + name_w,
        header_y - 2,
        f_meta,
        skia.Paint(Color=sk_color(theme.ink_muted, clamp01(enter_u)), AntiAlias=True),
        fallback_typefaces=fonts.fallback_typefaces,
    )

    right_txt = subtitle_right if subtitle_right is not None else f"MAX {fmt.max_label}"
    if overflow_u > 0.35:
        right_txt = "OVERFLOW → ∞"
    rw = measure_tracked_text(right_txt, f_meta, fallback_typefaces=fonts.fallback_typefaces)
    right_col = theme.danger if overflow_u > 0.35 else (theme.accent if focus_part == "exp" else theme.ink_muted)
    draw_tracked_string(
        canvas,
        right_txt,
        box.x2 - rw,
        header_y - 2,
        f_meta,
        skia.Paint(Color=sk_color(right_col, clamp01(enter_u)), AntiAlias=True),
        fallback_typefaces=fonts.fallback_typefaces,
    )

    # Bit cells geometry
    total_bits = fmt.sign_bits + fmt.exp_bits + fmt.frac_bits
    gap = 5.0 if total_bits <= 16 else 3.0
    cell_w = (box.w - gap * (total_bits - 1)) / total_bits
    cell_h = 62.0 if total_bits <= 16 else 52.0
    bar_y = header_y + 18.0

    # Sample representative bits for 65504 / 1.5 feel
    sample_bits = "0" + ("10010110"[: fmt.exp_bits]) + ("10110010100110101010011"[: fmt.frac_bits])

    for i in range(total_bits):
        if i < fmt.sign_bits:
            part = "sign"
            base_col = theme.accent_3
        elif i < fmt.sign_bits + fmt.exp_bits:
            part = "exp"
            base_col = theme.accent
        else:
            part = "frac"
            base_col = theme.accent_2

        # Cell stagger entrance
        cu = spring_snappy(t, t0 + 0.04 + i * (0.014 if total_bits <= 16 else 0.007))
        cx = box.x + i * (cell_w + gap)
        cy = bar_y

        # Handle cutting FP32 mantissa tail (bits index >= 1+8+7 = 16)
        is_cut_bit = cut_frac_tail_u > 0.01 and part == "frac" and (i - fmt.sign_bits - fmt.exp_bits) >= 7
        drop_y = 0.0
        alpha_mult = 1.0
        if is_cut_bit:
            cut_i = ease_morph(cut_frac_tail_u, 0.0, 1.0)
            drop_y = cut_i * 42.0
            alpha_mult = max(0.12, 1.0 - cut_i * 0.88)

        # Dim non-focused parts slightly when focus_part is active
        is_focused = focus_part is None or focus_part == part or (focus_part == "overflow" and part == "exp")
        if focus_part == "overflow" and part == "exp" and overflow_u > 0.1:
            base_col = theme.danger

        fill_alpha = (0.94 if is_focused else 0.22) * clamp01(cu) * alpha_mult
        scale_y = 0.25 + 0.75 * clamp01(cu)
        ch = cell_h * scale_y
        cy_draw = cy + (cell_h - ch) * 0.5 + drop_y

        # Slight jitter on overflow
        jx = 0.0
        if overflow_u > 0.1 and part == "exp":
            jx = math.sin(t * 75.0 + i * 1.7) * 3.5 * overflow_u

        rect = skia.Rect.MakeXYWH(cx + jx, cy_draw, cell_w, ch)
        rrect = skia.RRect.MakeRectXY(rect, theme.corner_radius, theme.corner_radius)

        # Glow halo for focused cells in dark themes
        if theme.is_dark and is_focused and focus_part is not None and alpha_mult > 0.5:
            glow_p = skia.Paint(
                Color=sk_color(base_col, 0.22 * clamp01(cu)),
                MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 7.0),
            )
            canvas.drawRRect(rrect, glow_p)

        canvas.drawRRect(rrect, skia.Paint(Color=sk_color(base_col, fill_alpha), AntiAlias=True))

        # Bit digit inside cell (high contrast)
        if cell_w >= 26:
            bit_ch = sample_bits[i]
            bw = f_cell.measureText(bit_ch)
            txt_col = theme.bg if (theme.is_dark and is_focused) else (theme.surface if (not theme.is_dark and is_focused) else theme.ink_muted)
            canvas.drawString(
                bit_ch,
                cx + jx + (cell_w - bw) * 0.5,
                cy_draw + ch * 0.64,
                f_cell,
                skia.Paint(Color=sk_color(txt_col, clamp01(cu) * alpha_mult), AntiAlias=True),
            )

        # Red strikethrough line on cut tail
        if is_cut_bit and cut_frac_tail_u > 0.2:
            sp = skia.Paint(Color=sk_color(theme.danger, 0.85 * cut_frac_tail_u), StrokeWidth=2.2, AntiAlias=True)
            canvas.drawLine(cx + 2, cy_draw + ch - 4, cx + cell_w - 2, cy_draw + 4, sp)

    # Field brackets below bar
    br_y = bar_y + cell_h + 10.0
    fields = [
        ("sign", 0, fmt.sign_bits, "S", theme.accent_3),
        ("exp", fmt.sign_bits, fmt.exp_bits, f"МАСШТАБ · {fmt.exp_bits} БИТ", theme.accent),
        ("frac", fmt.sign_bits + fmt.exp_bits, fmt.frac_bits, f"ТОЧНОСТЬ · {fmt.frac_bits} БИТ", theme.accent_2),
    ]
    for f_id, start_i, count, label, col in fields:
        # When cutting FP32 tail, shrink the mantissa bracket cleanly to 7 kept bits so falling cut bits never collide!
        eff_count = count
        eff_label = label
        if f_id == "frac" and cut_frac_tail_u > 0.05 and count > 7:
            eff_count = 7
            eff_label = "ОСТАЛОСЬ · 7 БИТ"
        x_a = box.x + start_i * (cell_w + gap)
        x_b = box.x + (start_i + eff_count) * (cell_w + gap) - gap
        is_f = focus_part is None or focus_part == f_id or (focus_part == "overflow" and f_id == "exp")
        c = theme.danger if (overflow_u > 0.35 and f_id == "exp") else col
        al = (0.95 if is_f else 0.35) * clamp01(enter_u)
        bp = skia.Paint(Color=sk_color(c, al), StrokeWidth=2.0, AntiAlias=True)
        canvas.drawLine(x_a, br_y, x_a, br_y + 7, bp)
        canvas.drawLine(x_b, br_y, x_b, br_y + 7, bp)
        canvas.drawLine(x_a, br_y + 7, x_b, br_y + 7, bp)

        lw = f_small.measureText(eff_label)
        span_w = x_b - x_a
        if lw > span_w + 16 and f_id == "sign":
            eff_label = "±"
            lw = f_small.measureText(eff_label)
        elif lw > span_w + 28:
            eff_label = f"{eff_count} БИТ"
            lw = f_small.measureText(eff_label)
        lx = max(box.x, min(box.x2 - lw, (x_a + x_b - lw) * 0.5))
        canvas.drawString(eff_label, lx, br_y + 30, f_small, skia.Paint(Color=sk_color(c, al), AntiAlias=True))

    canvas.restore()
    return Rect(box.x, box.y, box.w, (br_y + 38) - box.y)


def draw_overflow_meter(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t0: float,
    value_u: float,      # 0..1 sweeps needle from 100 -> 65504 -> 70000 (overflow!)
    mode: str = "fp16",  # "fp16" | "bf16"
) -> Rect:
    """Instrument gauge showing 65 504 cliff on FP16 vs huge runway on BF16."""
    enter_u = spring_settle(t, t0)
    if enter_u <= 0.01:
        return Rect(box.x, box.y, 0, 0)

    canvas.save()
    canvas.translate(0.0, (1.0 - enter_u) * 20.0)

    # Surface strip with hairline border (no ugly heavy rounded card)
    bg_p = skia.Paint(Color=sk_color(theme.surface, 0.85 * clamp01(enter_u)), AntiAlias=True)
    bd_p = skia.Paint(
        Color=sk_color(theme.surface_border, 0.9 * clamp01(enter_u)),
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=1.5,
        AntiAlias=True,
    )
    r = skia.RRect.MakeRectXY(box.to_skia(), theme.corner_radius, theme.corner_radius)
    canvas.drawRRect(r, bg_p)
    canvas.drawRRect(r, bd_p)

    pad = 24.0
    x1, x2 = box.x + pad, box.x2 - pad
    axis_y = box.y + box.h * 0.62

    f_mono = fonts.font(fonts.mono_med, 20)
    f_big = fonts.font(fonts.mono_bold, 36)

    # Baseline axis
    canvas.drawLine(x1, axis_y, x2, axis_y, skia.Paint(Color=sk_color(theme.ink_muted, 0.65), StrokeWidth=2.5))

    # Ticks
    if mode == "fp16":
        ticks = [(0.0, "1"), (0.34, "1 000"), (0.68, "65 504"), (0.94, "∞")]
        cliff_x = lerp(x1, x2, 0.68)
        # Danger zone right of 65 504
        canvas.drawRect(
            skia.Rect.MakeLTRB(cliff_x, axis_y - 10, x2, axis_y + 10),
            skia.Paint(Color=sk_color(theme.danger, 0.25)),
        )
        canvas.drawLine(cliff_x, axis_y - 24, cliff_x, axis_y + 20, skia.Paint(Color=sk_color(theme.danger, 0.95), StrokeWidth=3.0))
    else:
        ticks = [(0.0, "1"), (0.32, "65 504"), (0.64, "10¹⁸"), (0.96, "3.4×10³⁸")]

    for pos, lbl in ticks:
        tx = lerp(x1, x2, pos)
        canvas.drawLine(tx, axis_y - 10, tx, axis_y + 10, skia.Paint(Color=sk_color(theme.ink_muted, 0.8), StrokeWidth=2.0))
        lw = measure_tracked_text(lbl, f_mono, fallback_typefaces=fonts.fallback_typefaces)
        lx = max(x1, min(x2 - lw, tx - lw * 0.5))
        c = theme.danger if (mode == "fp16" and pos >= 0.68) else theme.ink_muted
        draw_tracked_string(
            canvas,
            lbl,
            lx,
            axis_y + 42,
            f_mono,
            skia.Paint(Color=sk_color(c, 0.95), AntiAlias=True),
            fallback_typefaces=fonts.fallback_typefaces,
        )

    # Moving carriage
    u = clamp01(value_u)
    if mode == "fp16":
        px = lerp(x1, x2, min(0.92, u * 0.92))
        over = u > 0.72
        num_str = "OVERFLOW → ∞" if over else f"{int(lerp(100, 65504, min(1.0, u / 0.72))):,}".replace(",", " ")
        col = theme.danger if over else theme.accent
    else:
        px = lerp(x1, x2, 0.34 + u * 0.42)
        over = False
        num_str = "70 144  ✓ OK" if u > 0.3 else "65 536  ✓ OK"
        col = theme.accent_2

    # Filled active trail
    canvas.drawLine(x1, axis_y, px, axis_y, skia.Paint(Color=sk_color(col, 0.95), StrokeWidth=5.0, AntiAlias=True))
    # Carriage pin
    jx = math.sin(t * 90.0) * 4.0 if over else 0.0
    canvas.drawCircle(px + jx, axis_y, 11.0, skia.Paint(Color=sk_color(col, 1.0), AntiAlias=True))
    canvas.drawCircle(px + jx, axis_y, 4.5, skia.Paint(Color=sk_color(theme.bg, 1.0), AntiAlias=True))

    # Top readout inside gauge
    tag = "FP16 · 5 БИТ МАСШТАБА" if mode == "fp16" else "BF16 · 8 БИТ МАСШТАБА"
    draw_tracked_string(
        canvas,
        tag,
        x1,
        box.y + 38,
        f_mono,
        skia.Paint(Color=sk_color(theme.ink_muted, 0.95), AntiAlias=True),
        fallback_typefaces=fonts.fallback_typefaces,
    )
    nw = measure_tracked_text(num_str, f_big, fallback_typefaces=fonts.fallback_typefaces)
    draw_tracked_string(
        canvas,
        num_str,
        x2 - nw + jx,
        box.y + 44,
        f_big,
        skia.Paint(Color=sk_color(col, 1.0), AntiAlias=True),
        fallback_typefaces=fonts.fallback_typefaces,
    )

    canvas.restore()
    return box


def draw_typst_callout(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    slot: Rect,
    t: float,
    t0: float,
    typst_expr: str,
    tag_label: str,
) -> Rect:
    """Render crisp STIX Two Math Typst formula inside CALLOUT slot."""
    u = spring_settle(t, t0)
    if u <= 0.01:
        return Rect(slot.x, slot.y, 0, 0)

    img = get_typst_image(
        expr=typst_expr,
        ink_hex=theme.ink,
        font_size_pt=24.0,
        ppi=288.0,
        math_font=theme.font_math_family,
    )
    iw, ih = img.width(), img.height()

    # Hairline editorial label on top-left
    canvas.save()
    canvas.translate(0.0, (1.0 - u) * 18.0)

    f_tag = fonts.font(fonts.mono_med, 19)
    canvas.drawLine(slot.x, slot.y + 6, slot.x + 28, slot.y + 6, skia.Paint(Color=sk_color(theme.accent, clamp01(u)), StrokeWidth=2.5))
    draw_tracked_string(
        canvas,
        tag_label.upper(),
        slot.x + 38,
        slot.y + 13,
        f_tag,
        skia.Paint(Color=sk_color(theme.ink_muted, clamp01(u)), AntiAlias=True),
        fallback_typefaces=fonts.fallback_typefaces,
    )

    max_w = slot.w - 16
    max_h = slot.h - 44
    scale = min(max_w / max(1, iw), max_h / max(1, ih), 0.72)
    dw, dh = iw * scale, ih * scale
    dx = slot.x + (slot.w - dw) * 0.5
    dy = slot.y + 30 + (max_h - dh) * 0.5

    dst = skia.Rect.MakeXYWH(dx, dy, dw, dh)
    paint = skia.Paint(Alphaf=clamp01(u), AntiAlias=True)
    sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
    canvas.drawImageRect(img, dst, sampling, paint)
    canvas.restore()
    return Rect(slot.x, slot.y, slot.w, min(slot.h, dy + dh - slot.y + 8))


def draw_stat_impact(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    box: Rect,
    t: float,
    t0: float,
    items: list[tuple[str, str, str]],  # (big_val, title, color_hex)
) -> Rect:
    """Swiss poster big-number stat strip (top accent rules, hairline dividers, massive tabular digits)."""
    n = len(items)
    col_w = box.w / max(1, n)
    f_lbl = fonts.font(fonts.mono_med, 21)

    for idx, (val, lbl, col) in enumerate(items):
        u = ease_swiss_in(t, t0 + idx * 0.10, 0.30)
        if u <= 0.01:
            continue
        cx = box.x + idx * col_w
        # Top Swiss structural bar (3px accent over each column)
        pad_c = 16.0
        canvas.drawLine(
            cx + pad_c,
            box.y + 6.0,
            cx + pad_c + (col_w - 2 * pad_c) * u,
            box.y + 6.0,
            skia.Paint(Color=sk_color(col, 0.95), StrokeWidth=3.5, AntiAlias=True),
        )
        if idx > 0:
            canvas.drawLine(
                cx,
                box.y + 18,
                cx,
                box.y2 - 14,
                skia.Paint(Color=sk_color(theme.ink, 0.16 * u), StrokeWidth=1.5),
            )
        sz = 92.0
        fn = fonts.font(fonts.display_bold, sz)
        dy = (1.0 - u) * 22.0
        if "^" in val:
            base_s, sup_s = val.split("^", 1)
            math_box = Rect(cx + 14.0, box.y + box.h * 0.56 - 86.0 + dy, col_w - 28.0, 86.0)
            draw_typst_in_rect(
                canvas,
                f"$ bold({base_s}^({sup_s})) $",
                col,
                math_box,
                alpha=clamp01(u * 1.4),
                align="center",
                valign="bottom",
                font_size_pt=42.0,
                ppi=360.0,
                math_font=theme.font_math_family,
            )
        else:
            tr = -0.035
            while measure_tracked_text(val, fn, tr) > col_w - 28 and sz > 46:
                sz -= 3.0
                fn = fonts.font(fonts.display_bold, sz)
            nw = measure_tracked_text(val, fn, tr)
            draw_tracked_string(
                canvas,
                val,
                cx + (col_w - nw) * 0.5,
                box.y + box.h * 0.56 + dy,
                fn,
                skia.Paint(Color=sk_color(col, clamp01(u * 1.4)), AntiAlias=True),
                tracking_em=tr,
            )
        lw = measure_tracked_text(lbl, f_lbl, tracking_em=0.10)
        draw_tracked_string(
            canvas,
            lbl,
            cx + (col_w - lw) * 0.5,
            box.y + box.h * 0.56 + 46 + dy * 0.5,
            f_lbl,
            skia.Paint(Color=sk_color(theme.ink_muted, clamp01(u)), AntiAlias=True),
            tracking_em=0.10,
        )
    return box


def draw_captions(
    canvas: skia.Canvas,
    fonts: FontBank,
    theme: Theme,
    slot: Rect,
    t: float,
    chunks: list[CaptionChunk],
    align: str = "center",  # "center" | "left" (left works great in Sidecar Dock right of character!)
) -> Rect:
    """Editorial paper-ink subtitles: crisp Onest directly on paper (zero card/box), single active word accent."""
    active_chunk: CaptionChunk | None = None
    for ch in chunks:
        if ch.start - 0.03 <= t <= ch.end:
            active_chunk = ch
            break
    if active_chunk is None:
        return Rect(slot.x, slot.y, 0, 0)

    u_in = ease_swiss_in(t, active_chunk.start - 0.02, 0.14)
    font_size = (50.0 if slot.w < 660 else 54.0) if not theme.is_dark else 60.0
    f_cap = fonts.font(fonts.body_bold, font_size)

    # Wrap words into 1 or 2 lines fitting slot.w - 16
    max_w = slot.w - 16.0
    space_w = f_cap.measureText(" ")
    lines: list[list] = [[]]
    cur_w = 0.0
    for tok in active_chunk.words:
        ww = f_cap.measureText(tok.text)
        if lines[-1] and cur_w + space_w + ww > max_w:
            lines.append([tok])
            cur_w = ww
        else:
            if lines[-1]:
                cur_w += space_w
            lines[-1].append(tok)
            cur_w += ww

    while len(lines) > 2 and font_size > 38.0:
        font_size -= 3.0
        f_cap = fonts.font(fonts.body_bold, font_size)
        space_w = f_cap.measureText(" ")
        lines = [[]]
        cur_w = 0.0
        for tok in active_chunk.words:
            ww = f_cap.measureText(tok.text)
            if lines[-1] and cur_w + space_w + ww > max_w:
                lines.append([tok])
                cur_w = ww
            else:
                if lines[-1]:
                    cur_w += space_w
                lines[-1].append(tok)
                cur_w += ww

    line_h = font_size * 1.24
    total_h = len(lines) * line_h
    start_y = slot.y + (slot.h - total_h) * 0.5 + font_size * 0.85

    max_line_w = max(
        sum(f_cap.measureText(w.text) for w in ln) + space_w * max(0, len(ln) - 1)
        for ln in lines
    )
    box_x = slot.x if align == "left" else (slot.x + (slot.w - max_line_w) * 0.5 - 12.0)
    box_y = start_y - font_size * 0.90 - 8.0
    box_w = max_line_w + (16.0 if align == "left" else 24.0)
    box_h = total_h + 16.0

    # For dark theme keep matte strip; for light paper-ink draw pure clean typography directly on paper!
    if theme.is_dark:
        back_rect = skia.Rect.MakeXYWH(box_x, box_y, box_w, box_h)
        canvas.drawRRect(
            skia.RRect.MakeRectXY(back_rect, theme.corner_radius, theme.corner_radius),
            skia.Paint(Color=sk_color(theme.surface, 0.84 * u_in), AntiAlias=True),
        )
        canvas.drawRect(
            skia.Rect.MakeXYWH(box_x, box_y, 4.0, box_h),
            skia.Paint(Color=sk_color(theme.accent, u_in), AntiAlias=True),
        )

    # Strictly one active word at time t
    active_word_idx: int | None = None
    for tok in active_chunk.words:
        if tok.start <= t <= tok.end + 0.04:
            active_word_idx = tok.index

    future_hex = "#8E867A" if not theme.is_dark else theme.ink_muted
    for li, ln in enumerate(lines):
        lw = sum(f_cap.measureText(w.text) for w in ln) + space_w * max(0, len(ln) - 1)
        wx = (slot.x + 8.0) if align == "left" else (slot.x + (slot.w - lw) * 0.5)
        wy = start_y + li * line_h
        for tok in ln:
            ww = measure_tracked_text(tok.text, f_cap, fallback_typefaces=fonts.fallback_typefaces)
            if tok.index == active_word_idx:
                col = theme.accent
            elif t > tok.end + 0.04:
                col = theme.ink
            else:
                col = future_hex
            draw_tracked_string(
                canvas,
                tok.text,
                wx,
                wy,
                f_cap,
                skia.Paint(Color=sk_color(col, u_in), AntiAlias=True),
                fallback_typefaces=fonts.fallback_typefaces,
            )
            wx += ww + space_w

    return Rect(box_x, box_y, box_w, box_h)
