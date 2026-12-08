from __future__ import annotations

import json
from pathlib import Path

import skia

from reel_motion import (
    FontBank,
    Rect,
    SafeProfile,
    SfxCue,
    WordToken,
    WordTrack,
    clamp01,
    draw_captions,
    draw_editorial_background,
    draw_kinetic_title,
    draw_meta_bar,
    draw_stat_impact,
    get_theme,
    mix_voice_and_sfx,
    progress,
    render_sfx_track,
    render_short,
    spring_snappy,
)
from reel_motion.blocks_mobile import (
    P_BF16,
    P_FP16,
    P_FP32,
    draw_additive_overflow_bar,
    draw_anatomy_stack,
    draw_calc_crash_hero,
    draw_compare_payoff_rows,
    draw_hero_number_to_bits,
    draw_proportional_bar,
    draw_scientific_zoom,
    draw_text_fit,
)
from reel_motion.components import sk_color

AUDIO_DIR = Path("/Users/billy/harness-temp/reel-motion-v2/audio")
OUT_DIR = Path("/Users/billy/harness-temp/reel-motion-v2/out")


def load_clean_words(json_path: Path, duration: float) -> WordTrack:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    # Merge split decimal/hyphen ASR tokens like ("6", ",5") -> "6,5", ("Из", "-за") -> "Из-за", ("3", ",4") -> "3,4"
    merged: list[dict] = []
    for item in raw:
        w = str(item["word"]).strip()
        if not w:
            continue
        if merged and (w.startswith(",") or w.startswith("-")):
            merged[-1]["word"] = merged[-1]["word"] + w
            merged[-1]["end"] = float(item["end"])
            continue
        merged.append({"word": w, "start": float(item["start"]), "end": float(item["end"])})

    # Clean minor Whisper spelling quirks while keeping exact timestamps
    fixes = {
        "мантиса": "мантисса",
        "мантисы": "мантиссы",
        "нейросядь": "нейросеть",
        "упадет": "упадёт",
        "65504": "65 504",
        "6500": "6 500",
    }
    wt = WordTrack.from_scene_words(merged, duration=duration)
    clean_tokens: list[WordToken] = []
    for tok in wt.words:
        txt = tok.text
        for bad, good in fixes.items():
            txt = txt.replace(bad, good)
        clean_tokens.append(WordToken(tok.index, txt, tok.norm, tok.start, tok.end))
    wt.words = clean_tokens
    return wt


def render_part1(theme_name: str = "paper-ink") -> None:
    """Part 1: How computers store floats (6,5 -> 10^3 vs 10^-3 -> 3 blocks -> FP32 -> teaser Part 2)."""
    theme = get_theme(theme_name)
    profile = SafeProfile.load("pixel9proxl_shorts_v1")
    fonts = FontBank(theme)

    voice_wav = AUDIO_DIR / "part1_charon_48k.wav"
    import subprocess
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voice_wav)]))
    words = load_clean_words(AUDIO_DIR / "part1_words.json", duration)
    captions = words.build_caption_chunks(max_words=3, max_chars=21, max_gap=0.40)

    # Exact word-locked cues
    t_bits = words.find("нули")              # ~4.38s
    s2_start = words.find("Забудь") - 0.12   # ~5.46s
    t_6500 = words.find("6500")              # ~9.64s
    t_small = words.find("шесть")            # ~13.50s
    t_base2 = words.find("двойки") - 0.35    # ~20.35s
    s3_start = words.find("Любое") - 0.12    # ~21.36s
    t_sign = words.find("Первый")            # ~23.98s
    t_exp = words.find("Второй")             # ~26.08s
    t_mant = words.find("Третий")            # ~31.56s
    s4_start = words.find("стандарте") - 0.35  # ~36.17s
    t_b_sign = words.find("1", 1)            # ~39.78s
    t_b_exp = words.find("8")                # ~41.32s
    t_b_frac = words.find("23")              # ~42.62s
    t_heavy = words.find("миллиарды")        # ~46.38s
    t_teaser = words.find("взорвалось")      # ~51.22s

    sfx_cues = [
        SfxCue(0.05, "sub_hit", 0.22),
        SfxCue(t_bits, "tick", 0.24),
        SfxCue(s2_start, "whoosh", 0.20),
        SfxCue(t_6500, "tick", 0.24),
        SfxCue(t_small, "tick", 0.24),
        SfxCue(t_base2, "sub_hit", 0.24),
        SfxCue(s3_start, "whoosh", 0.20),
        SfxCue(t_sign, "tick", 0.24),
        SfxCue(t_exp, "tick", 0.26),
        SfxCue(t_mant, "tick", 0.26),
        SfxCue(s4_start, "whoosh", 0.22),
        SfxCue(t_b_sign, "tick", 0.22),
        SfxCue(t_b_exp, "tick", 0.24),
        SfxCue(t_b_frac, "tick", 0.24),
        SfxCue(t_heavy, "sub_hit", 0.26),
        SfxCue(t_teaser, "overflow_buzz", 0.24),
    ]
    sfx_wav = OUT_DIR / "part1_sfx.wav"
    mixed_wav = OUT_DIR / "part1_mix.wav"
    render_sfx_track(sfx_cues, duration, sfx_wav)
    mix_voice_and_sfx(voice_wav, sfx_wav, mixed_wav)

    meta_slot = profile.slots["meta_bar"]
    hero_slot = profile.slots["hero"]
    # Expanded spacious STAGE (height 720px!) so every mobile block is HUGE
    big_stage = Rect(84, 470, 816, 720)
    sub_slot = profile.slots["subtitle"]
    use_italic = not theme.is_dark

    def draw_frame(canvas: skia.Canvas, t: float, fi: int) -> tuple[list[tuple[str, Rect]], int]:
        boxes: list[tuple[str, Rect]] = []
        chroma = 0

        if t < s2_start:
            shot_id = 1
            sec = "ЧАСТЬ 1 / 2  ·  КАК ХРАНИТСЯ ЧИСЛО"
        elif t < s3_start:
            shot_id = 2
            sec = "ЧАСТЬ 1 / 2  ·  ИДЕЯ ЗУМА"
        elif t < s4_start:
            shot_id = 3
            sec = "ЧАСТЬ 1 / 2  ·  ТРИ БЛОКА"
        else:
            shot_id = 4
            sec = "ЧАСТЬ 1 / 2  ·  ФОРМАТ FP32"

        draw_editorial_background(canvas, theme, profile, t, duration, sec, accent_flash=0.4 if (shot_id == 4 and t >= t_teaser) else 0.0)
        boxes.append(("meta", draw_meta_bar(canvas, fonts, theme, meta_slot, t, duration, sec, "ML · 01")))

        if shot_id == 1:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, 0.02, "Как дробь влезает", "в нули и единицы?", True, use_italic)))
            boxes.append(("stage", draw_hero_number_to_bits(canvas, fonts, theme, big_stage, t, t_bits)))

        elif shot_id == 2:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s2_start, "Одни цифры —", "разный зум", True, use_italic)))
            boxes.append(("stage", draw_scientific_zoom(canvas, fonts, theme, big_stage, t, t_6500 - 0.2, t_small - 0.15, t_base2)))

        elif shot_id == 3:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s3_start, "Три простых блока", "внутри памяти", True, use_italic)))
            boxes.append(("stage", draw_anatomy_stack(canvas, fonts, theme, big_stage, t, t_sign, t_exp, t_mant)))

        else:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s4_start, "Стандарт FP32:", "идеально, но тяжело", True, use_italic)))
            focus = None
            if t >= t_b_frac - 0.1 and t < t_heavy:
                focus = "frac"
            elif t >= t_b_exp - 0.1 and t < t_b_frac - 0.1:
                focus = "exp"
            elif t >= t_b_sign - 0.1 and t < t_b_exp - 0.1:
                focus = "sign"
            r_bar = Rect(big_stage.x, big_stage.y + 18, big_stage.w, 190)
            boxes.append(("stage_fp32", draw_proportional_bar(canvas, fonts, theme, r_bar, P_FP32, t, s4_start + 0.05, focus_part=focus)))

            if t >= t_heavy - 0.25:
                r_stats = Rect(big_stage.x, big_stage.y + 250, big_stage.w, 220)
                boxes.append(("stage_heavy", draw_stat_impact(canvas, fonts, theme, r_stats, t, t_heavy - 0.2, [
                    ("70B", "ПАРАМЕТРОВ", theme.ink),
                    ("280 ГБ", "В FP32", theme.accent),
                ])))
            if t >= t_teaser - 0.2:
                ut = spring_snappy(t, t_teaser - 0.15)
                ty = big_stage.y + 520 + (1 - clamp01(ut)) * 24
                th = 112.0
                tr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(big_stage.x, ty, big_stage.w, th), theme.corner_radius + 3, theme.corner_radius + 3)
                canvas.drawRRect(tr, skia.Paint(Color=sk_color(theme.accent, clamp01(ut)), AntiAlias=True))
                fg = theme.bg if theme.is_dark else theme.surface
                draw_text_fit(canvas, fonts, fonts.display_bold, "СЖАЛИ ВДВОЕ → ВЗРЫВ?  ЧАСТЬ 2 →", big_stage.w - 32, 42, 30, big_stage.x + 16, ty + 70, skia.Paint(Color=sk_color(fg, clamp01(ut)), AntiAlias=True), align="center")
                boxes.append(("stage_teaser", Rect(big_stage.x, ty, big_stage.w, th)))

        cap = draw_captions(canvas, fonts, theme, sub_slot, t, captions)
        if cap.w > 0:
            boxes.append(("subtitle", cap))
        return boxes, chroma

    proof_times = [1.8, 4.8, 15.8, 20.85, 28.5, 33.8, 42.8, 51.8]
    rep = render_short(draw_frame, theme, profile, duration, mixed_wav, OUT_DIR, f"short_part1_{theme_name}", proof_times)
    print(f"[PART 1 DONE] {rep.video_path} ({rep.video_path.stat().st_size/1e6:.2f} MB) in {rep.render_wall_sec:.1f}s | violations={rep.violations_count}")


def render_part2(theme_name: str = "paper-ink") -> None:
    """Part 2: FP16 vs BF16 (40k+30k=∞ hook -> FP32->FP16 blocks -> physical smash 65 504 -> cut FP32->BF16 -> 70 144 ✓)."""
    theme = get_theme(theme_name)
    profile = SafeProfile.load("pixel9proxl_shorts_v1")
    fonts = FontBank(theme)

    voice_wav = AUDIO_DIR / "part2_charon_48k.wav"
    import subprocess
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voice_wav)]))
    words = load_clean_words(AUDIO_DIR / "part2_words.json", duration)
    captions = words.build_caption_chunks(max_words=3, max_chars=21, max_gap=0.40)

    # Exact word-locked cues
    t_40k = words.find("40", 1)               # ~0.38s
    t_30k = words.find("30", 1)               # ~1.32s
    t_fp16_1 = words.find("FP16", 1)          # ~2.60s
    t_inf_1 = words.find("бесконечность", 1)  # ~4.62s

    s2_start = words.find("Чтобы") - 0.12     # ~7.72s
    t_squeezed = words.find("сжали")          # ~10.14s
    t_10bit = words.find("10", 1)             # ~13.58s
    t_5bit = words.find("5", 1)               # ~17.66s
    t_cut_scale = words.find("урезали")       # ~15.82s

    s3_start = words.find("Из-за") - 0.12 if any(w.norm == "изза" for w in words.words) else words.find("5", 2) - 0.65
    t_wall = words.find("65504") - 0.4        # ~19.98s
    t_add40 = words.find("40", 2)             # ~23.12s
    t_add30 = words.find("30", 2)             # ~23.98s
    t_crash = words.find("пробивает")         # ~26.80s
    t_grad = words.find("градиенты")          # ~29.66s

    s4_start = words.find("Тогда") - 0.12     # ~32.20s
    t_bf16 = words.find("BF16")               # ~35.04s
    t_fp32_base = words.find("FP32")          # ~37.48s
    t_keep8 = words.find("оставили")          # ~38.52s
    t_slice = words.find("отрезали")          # ~41.40s

    s5_start = words.find("Теперь") - 0.12    # ~44.02s
    t_70144 = words.find("70", 2)             # ~47.40s
    t_ceiling = words.find("Потолок")         # ~52.02s
    t_mem = words.find("Память")              # ~55.10s

    sfx_cues = [
        SfxCue(0.05, "tick", 0.22),
        SfxCue(t_30k, "tick", 0.22),
        SfxCue(t_inf_1, "overflow_buzz", 0.34),
        SfxCue(s2_start, "whoosh", 0.20),
        SfxCue(t_squeezed, "tick", 0.24),
        SfxCue(t_cut_scale, "tick", 0.28),
        SfxCue(s3_start, "whoosh", 0.22),
        SfxCue(t_add40, "tick", 0.24),
        SfxCue(t_add30, "whoosh", 0.20),
        SfxCue(t_crash, "overflow_buzz", 0.36),
        SfxCue(t_grad, "sub_hit", 0.28),
        SfxCue(s4_start, "whoosh", 0.22),
        SfxCue(t_keep8, "tick", 0.26),
        SfxCue(t_slice, "whoosh", 0.26),
        SfxCue(t_slice + 0.10, "tick", 0.30),
        SfxCue(s5_start, "whoosh", 0.20),
        SfxCue(t_70144, "chime_ok", 0.30),
        SfxCue(t_ceiling, "tick", 0.22),
        SfxCue(t_mem, "sub_hit", 0.26),
    ]
    sfx_wav = OUT_DIR / "part2_sfx.wav"
    mixed_wav = OUT_DIR / "part2_mix.wav"
    render_sfx_track(sfx_cues, duration, sfx_wav)
    mix_voice_and_sfx(voice_wav, sfx_wav, mixed_wav)

    meta_slot = profile.slots["meta_bar"]
    hero_slot = profile.slots["hero"]
    big_stage = Rect(84, 470, 816, 720)
    sub_slot = profile.slots["subtitle"]
    use_italic = not theme.is_dark

    def draw_frame(canvas: skia.Canvas, t: float, fi: int) -> tuple[list[tuple[str, Rect]], int]:
        boxes: list[tuple[str, Rect]] = []
        chroma = 0

        if t < s2_start:
            shot_id = 1
            sec = "ЧАСТЬ 2 / 2  ·  ОШИБКА FP16"
        elif t < s3_start:
            shot_id = 2
            sec = "ЧАСТЬ 2 / 2  ·  32 → 16 БИТ"
        elif t < s4_start:
            shot_id = 3
            sec = "ЧАСТЬ 2 / 2  ·  СТЕНА 65 504"
        elif t < s5_start:
            shot_id = 4
            sec = "ЧАСТЬ 2 / 2  ·  ТРЮК BF16"
        else:
            shot_id = 5
            sec = "ЧАСТЬ 2 / 2  ·  ИТОГ"

        flash = 0.0
        if shot_id == 1 and t >= t_inf_1:
            flash = clamp01((t - t_inf_1) / 0.25)
            if t <= t_inf_1 + 0.14:
                chroma = 2
        elif shot_id == 3 and t >= t_crash:
            flash = clamp01((t - t_crash) / 0.25)
            if t <= t_crash + 0.15:
                chroma = 2

        draw_editorial_background(canvas, theme, profile, t, duration, sec, accent_flash=flash)
        boxes.append(("meta", draw_meta_bar(canvas, fonts, theme, meta_slot, t, duration, sec, "FP16 vs BF16")))

        if shot_id == 1:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, 0.02, "Почему FP16", "роняет нейросеть?", True, use_italic)))
            boxes.append(("stage", draw_calc_crash_hero(canvas, fonts, theme, big_stage, t, t_40k, t_30k, t_fp16_1, t_inf_1)))

        elif shot_id == 2:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s2_start, "Сжали вдвое —", "сломали зум", True, use_italic)))
            r1 = Rect(big_stage.x, big_stage.y + 18, big_stage.w, 185)
            boxes.append(("stage_fp32", draw_proportional_bar(canvas, fonts, theme, r1, P_FP32, t, s2_start + 0.05, focus_part=("exp" if t >= t_cut_scale - 0.2 else None))))
            if t >= t_squeezed - 0.15:
                f_fp16 = "danger_exp" if t >= t_cut_scale - 0.1 else ("frac" if t >= t_10bit - 0.1 else None)
                r2 = Rect(big_stage.x, big_stage.y + 260, big_stage.w, 185)
                boxes.append(("stage_fp16", draw_proportional_bar(
                    canvas, fonts, theme, r2, P_FP16, t, t_squeezed - 0.1,
                    focus_part=f_fp16,
                    right_note="УРЕЗАЛИ ДО 5 БИТ!" if t >= t_cut_scale - 0.1 else "2 БАЙТА",
                )))
            if t >= t_cut_scale - 0.05:
                uc = spring_snappy(t, t_cut_scale)
                cy = big_stage.y + 505 + (1 - clamp01(uc)) * 24
                ch = 110.0
                cr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(big_stage.x, cy, big_stage.w, ch), theme.corner_radius + 3, theme.corner_radius + 3)
                canvas.drawRRect(cr, skia.Paint(Color=sk_color(theme.danger, 0.18 * clamp01(uc)), AntiAlias=True))
                canvas.drawRRect(cr, skia.Paint(Color=sk_color(theme.danger, 0.95 * clamp01(uc)), Style=skia.Paint.kStroke_Style, StrokeWidth=3.0, AntiAlias=True))
                draw_text_fit(canvas, fonts, fonts.mono_bold, "МАСШТАБ:   8 БИТ  →  5 БИТ", big_stage.w - 32, 40, 28, big_stage.x + 16, cy + 68, skia.Paint(Color=sk_color(theme.danger, clamp01(uc)), AntiAlias=True), align="center")
                boxes.append(("stage_callout", Rect(big_stage.x, cy, big_stage.w, ch)))

        elif shot_id == 3:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s3_start, "Стена 65 504:", "пробитие в ∞", True, use_italic)))
            boxes.append(("stage", draw_additive_overflow_bar(canvas, fonts, theme, big_stage, t, s3_start + 0.05, t_add40, t_add30, t_crash, t_grad)))

        elif shot_id == 4:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s4_start, "Трюк BF16:", "режем хвост", True, use_italic)))
            cut_u = progress(t, t_slice, 0.90)
            f_top = "exp" if (t >= t_keep8 - 0.15 and t < t_slice - 0.1) else None
            r1 = Rect(big_stage.x, big_stage.y + 18, big_stage.w, 195)
            boxes.append(("stage_fp32_cut", draw_proportional_bar(
                canvas, fonts, theme, r1, P_FP32, t, s4_start + 0.05,
                focus_part=f_top, cut_tail_u=cut_u,
                right_note="СРЕЗ −16 БИТ" if cut_u > 0.1 else "ИСХОДНЫЙ FP32",
            )))
            if t >= t_keep8 - 0.25:
                r2 = Rect(big_stage.x, big_stage.y + 295, big_stage.w, 195)
                boxes.append(("stage_bf16", draw_proportional_bar(
                    canvas, fonts, theme, r2, P_BF16, t, t_keep8 - 0.2,
                    focus_part=("exp" if t < t_slice else None),
                    right_note="8 БИТ МАСШТАБА СОХРАНЕНЫ",
                )))
            if t >= t_slice + 0.3:
                us = spring_snappy(t, t_slice + 0.3)
                sy = big_stage.y + 535 + (1 - clamp01(us)) * 20
                sh = 94.0
                sr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(big_stage.x, sy, big_stage.w, sh), theme.corner_radius + 3, theme.corner_radius + 3)
                canvas.drawRRect(sr, skia.Paint(Color=sk_color(theme.accent_2, 0.18 * clamp01(us)), AntiAlias=True))
                canvas.drawRRect(sr, skia.Paint(Color=sk_color(theme.accent_2, 0.95 * clamp01(us)), Style=skia.Paint.kStroke_Style, StrokeWidth=3.0, AntiAlias=True))
                draw_text_fit(canvas, fonts, fonts.mono_bold, "ТА ЖЕ ПАМЯТЬ (2 БАЙТА) · ПОЛНЫЙ ЗУМ", big_stage.w - 32, 34, 24, big_stage.x + 16, sy + 58, skia.Paint(Color=sk_color(theme.accent_2, clamp01(us)), AntiAlias=True), align="center")
                boxes.append(("stage_note", Rect(big_stage.x, sy, big_stage.w, sh)))

        else:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s5_start, "Проверка BF16:", "больше не падает", True, use_italic)))
            r_cmp = Rect(big_stage.x, big_stage.y + 18, big_stage.w, 260)
            boxes.append(("stage_cmp", draw_compare_payoff_rows(canvas, fonts, theme, r_cmp, t, t_70144)))
            if t >= t_ceiling - 0.3:
                r_st = Rect(big_stage.x, big_stage.y + 335, big_stage.w, 240)
                boxes.append(("stage_stats", draw_stat_impact(canvas, fonts, theme, r_st, t, t_ceiling - 0.25, [
                    ("10^38", "ПОТОЛОК", theme.accent_2),
                    ("−50%", "ПАМЯТИ", theme.accent),
                    ("0", "ПАДЕНИЙ", theme.ink),
                ])))

        cap = draw_captions(canvas, fonts, theme, sub_slot, t, captions)
        if cap.w > 0:
            boxes.append(("subtitle", cap))
        return boxes, chroma

    proof_times = [2.2, 5.4, 16.5, 24.4, 28.4, 39.2, 42.6, 55.8]
    rep = render_short(draw_frame, theme, profile, duration, mixed_wav, OUT_DIR, f"short_part2_{theme_name}", proof_times)
    print(f"[PART 2 DONE] {rep.video_path} ({rep.video_path.stat().st_size/1e6:.2f} MB) in {rep.render_wall_sec:.1f}s | violations={rep.violations_count}")


if __name__ == "__main__":
    render_part1("paper-ink")
    render_part2("paper-ink")
