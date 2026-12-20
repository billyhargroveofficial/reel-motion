from __future__ import annotations

import json
import subprocess
from pathlib import Path

import skia

from reel_motion import (
    FontBank,
    Rect,
    SafeProfile,
    SfxCue,
    WordToken,
    WordTrack,
    camera_push,
    clamp01,
    draw_captions,
    draw_column_wipe,
    draw_editorial_background,
    draw_kinetic_title,
    draw_meta_bar,
    draw_stat_impact,
    ease_swiss_in,
    get_theme,
    mix_voice_and_sfx,
    progress,
    render_sfx_track,
    render_short,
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
from reel_motion.character import CharacterCue, CharacterTrack, draw_margin_editor
from reel_motion.components import sk_color

import os

AUDIO_DIR = Path(os.environ.get("REEL_MOTION_AUDIO_DIR", "./data/series_fp_bf16/audio"))
OUT_DIR = Path(os.environ.get("REEL_MOTION_OUT_DIR", "./out/series_fp_bf16"))


def load_clean_words(json_path: Path, duration: float) -> WordTrack:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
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


def _apply_camera_rig(canvas: skia.Canvas, profile: SafeProfile, t: float, shot_t0: float, shot_t1: float) -> None:
    """Continuous 60fps editorial CameraRig (subtle push 1.00->1.034 + punch-in settle on cut)."""
    sc = camera_push(t, shot_t0, shot_t1, s0=1.00, s1=1.034)
    # Brief crisp punch-in settle at start of cuts (except frame 0)
    if shot_t0 > 0.2:
        cut_u = ease_swiss_in(t, shot_t0, 0.22)
        sc += (1.0 - cut_u) * 0.022
    cx, cy = profile.safe_content.cx, profile.safe_content.y + 490.0
    canvas.translate(cx, cy)
    canvas.scale(sc, sc)
    canvas.translate(-cx, -cy)


def _wipe_progress(t: float, cut_times: list[float], half_dur: float = 0.14) -> float:
    for ct in cut_times:
        if ct - half_dur <= t <= ct + half_dur:
            return (t - (ct - half_dur)) / (2.0 * half_dur)
    return 0.0


def render_part1(theme_name: str = "paper-ink") -> None:
    """Part 1: How computers store floats — Swiss Editorial paper-ink v2."""
    theme = get_theme(theme_name)
    profile = SafeProfile.load("pixel9proxl_shorts_v1")
    fonts = FontBank(theme)

    voice_wav = AUDIO_DIR / "part1_charon_48k.wav"
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voice_wav)]))
    words = load_clean_words(AUDIO_DIR / "part1_words.json", duration)
    captions = words.build_caption_chunks(max_words=3, max_chars=23, max_gap=0.40)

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

    cut_times = [s2_start, s3_start, s4_start]

    # Curated CC0 tactile paper-ink foley cues
    sfx_cues = [
        SfxCue(0.28, "pen_stroke", 0.24, pan=-0.1),
        SfxCue(1.52, "pen_stroke", 0.18, pan=-0.2),
        SfxCue(t_bits, "shutter_click", 0.24),
        SfxCue(s2_start, "paper_slide", 0.26),
        SfxCue(t_6500, "pen_stroke", 0.22, pan=0.15),
        SfxCue(t_small, "pen_stroke", 0.22, pan=0.15),
        SfxCue(t_base2, "felt_thump", 0.28),
        SfxCue(s3_start, "paper_slide", 0.26),
        SfxCue(t_sign, "shutter_click", 0.22),
        SfxCue(t_exp, "shutter_click", 0.24),
        SfxCue(t_mant, "shutter_click", 0.24),
        SfxCue(s4_start, "paper_slide", 0.26),
        SfxCue(t_b_sign, "shutter_click", 0.20, pan=-0.2),
        SfxCue(t_b_exp, "shutter_click", 0.22, pan=0.0),
        SfxCue(t_b_frac, "shutter_click", 0.22, pan=0.2),
        SfxCue(t_heavy, "felt_thump", 0.26),
        SfxCue(t_teaser, "paper_crumple", 0.28),
    ]
    sfx_wav = OUT_DIR / "part1_sfx.wav"
    mixed_wav = OUT_DIR / "part1_mix.wav"
    render_sfx_track(sfx_cues, duration, sfx_wav)
    mix_voice_and_sfx(voice_wav, sfx_wav, mixed_wav)

    hero_slot = Rect(84, 228, 816, 195)
    big_stage = Rect(84, 468, 816, 680)
    # Sidecar Dock: Margin Editor sits bottom-left (x=182, y=1488), captions clean on the right (x=304..892)!
    sub_slot = Rect(304, 1270, 588, 175)
    use_italic = not theme.is_dark

    DOCK_L = (182.0, 1488.0)
    char_cues = [
        CharacterCue(0.00, pos=DOCK_L, emotion="curious", look_at=(492, 640), facing=1.0, scale=0.98),
        CharacterCue(1.50, emotion="explain", look_at=(484, 675), point_at=(484, 675)),
        CharacterCue(t_bits - 0.15, pos=(188.0, 1140.0), emotion="explain", look_at=(520, 860), point_at=(520, 860), hop=True, hop_arc=95.0),
        CharacterCue(s2_start, pos=DOCK_L, emotion="explain", look_at=(620, 560), point_at=(-1, -1), hop=True, hop_arc=80.0),
        CharacterCue(t_6500 - 0.15, emotion="explain", look_at=(680, 560), point_at=(680, 560)),
        CharacterCue(t_small - 0.15, emotion="curious", look_at=(680, 780), point_at=(680, 780)),
        CharacterCue(t_base2 - 0.10, emotion="smug", look_at="camera", point_at=(520, 960), punchline_hold=1.2),
        CharacterCue(s3_start, pos=DOCK_L, emotion="explain", look_at=(460, 580), point_at=(-1, -1)),
        CharacterCue(t_exp - 0.15, pos=(765.0, 1135.0), emotion="explain", facing=-1.0, look_at=(380, 740), point_at=(380, 740), hop=True, hop_arc=110.0),
        CharacterCue(t_mant - 0.10, emotion="curious", facing=-1.0, look_at=(380, 940), point_at=(380, 940)),
        CharacterCue(s4_start, pos=DOCK_L, emotion="explain", facing=1.0, look_at=(490, 580), point_at=(-1, -1), hop=True, hop_arc=95.0),
        CharacterCue(t_b_exp - 0.10, emotion="explain", look_at=(290, 580), point_at=(290, 580)),
        CharacterCue(t_b_frac - 0.10, emotion="explain", look_at=(620, 580), point_at=(620, 580)),
        CharacterCue(t_heavy - 0.20, emotion="curious", look_at=(660, 840), point_at=(660, 840)),
        CharacterCue(t_teaser - 0.12, pos=(175.0, 1488.0), emotion="shock", look_at="camera", point_at=(-1, -1), hop=True, hop_arc=65.0, hop_dur=0.40, punchline_hold=1.8),
    ]
    char_track = CharacterTrack.bake(char_cues, words, voice_wav, duration, fps=profile.fps, default_pos=DOCK_L, default_scale=0.98)

    def draw_frame(canvas: skia.Canvas, t: float, fi: int) -> tuple[list[tuple[str, Rect]], int]:
        boxes: list[tuple[str, Rect]] = []
        if t < s2_start:
            shot_id, st0, st1, sec, snum = 1, 0.0, s2_start, "ЧАСТЬ 1 / 2  ·  КАК ХРАНИТСЯ ЧИСЛО", "01"
        elif t < s3_start:
            shot_id, st0, st1, sec, snum = 2, s2_start, s3_start, "ЧАСТЬ 1 / 2  ·  ИДЕЯ ЗУМА", "02"
        elif t < s4_start:
            shot_id, st0, st1, sec, snum = 3, s3_start, s4_start, "ЧАСТЬ 1 / 2  ·  ТРИ БЛОКА", "03"
        else:
            shot_id, st0, st1, sec, snum = 4, s4_start, duration, "ЧАСТЬ 1 / 2  ·  ФОРМАТ FP32", "04"

        # Screen-space archival paper sheet + hairline grid (never shimmers under camera zoom!)
        draw_editorial_background(canvas, theme, profile, t, duration, sec, accent_flash=0.45 if (shot_id == 4 and t >= t_teaser) else 0.0)

        # CameraRig applies smooth extrapolated 60fps zoom strictly to editorial content!
        canvas.save()
        _apply_camera_rig(canvas, profile, t, st0, st1)

        if shot_id == 1:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, 0.0, "Как дробь влезает", "в нули и единицы?", True, use_italic, instant_frame0=True, section_num=snum)))
            boxes.append(("stage", draw_hero_number_to_bits(canvas, fonts, theme, big_stage, t, t_bits, frame_idx=fi)))

        elif shot_id == 2:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s2_start, "Одни цифры —", "разный зум", True, use_italic, section_num=snum)))
            boxes.append(("stage", draw_scientific_zoom(canvas, fonts, theme, big_stage, t, t_6500 - 0.2, t_small - 0.15, t_base2, frame_idx=fi)))

        elif shot_id == 3:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s3_start, "Три простых блока", "внутри памяти", True, use_italic, section_num=snum)))
            boxes.append(("stage", draw_anatomy_stack(canvas, fonts, theme, big_stage, t, t_sign, t_exp, t_mant, frame_idx=fi)))

        else:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s4_start, "Стандарт FP32:", "идеально, но тяжело", True, use_italic, section_num=snum)))
            focus = None
            if t >= t_b_frac - 0.1 and t < t_heavy:
                focus = "frac"
            elif t >= t_b_exp - 0.1 and t < t_b_frac - 0.1:
                focus = "exp"
            elif t >= t_b_sign - 0.1 and t < t_b_exp - 0.1:
                focus = "sign"
            r_bar = Rect(big_stage.x, big_stage.y + 18, big_stage.w, 190)
            boxes.append(("stage_fp32", draw_proportional_bar(canvas, fonts, theme, r_bar, P_FP32, t, s4_start + 0.05, focus_part=focus, frame_idx=fi)))

            if t >= t_heavy - 0.25:
                r_stats = Rect(big_stage.x, big_stage.y + 245, big_stage.w, 210)
                boxes.append(("stage_heavy", draw_stat_impact(canvas, fonts, theme, r_stats, t, t_heavy - 0.2, [
                    ("70B", "ПАРАМЕТРОВ", theme.ink),
                    ("280 ГБ", "В FP32", theme.accent),
                ])))
            if t >= t_teaser - 0.2:
                ut = ease_swiss_in(t, t_teaser - 0.15, 0.26)
                ty = big_stage.y + 505 + (1 - ut) * 18
                th = 108.0
                canvas.drawRect(skia.Rect.MakeXYWH(big_stage.x, ty, big_stage.w * ut, th), skia.Paint(Color=sk_color(theme.accent, 1.0)))
                if ut > 0.35:
                    draw_text_fit(
                        canvas, fonts, fonts.mono_bold, "СЖАЛИ ВДВОЕ → ВЗРЫВ?   ЧАСТЬ 2 →",
                        big_stage.w - 32, 28, 22, big_stage.x + 16, ty + 64,
                        skia.Paint(Color=sk_color(theme.surface, clamp01((ut - 0.35) / 0.55)), AntiAlias=True),
                        align="center", tracking_em=0.08,
                    )
                boxes.append(("stage_teaser", Rect(big_stage.x, ty, big_stage.w, th)))

        canvas.restore()

        # Crisp on-paper Sidecar captions (right of The Margin Editor!)
        cap = draw_captions(canvas, fonts, theme, sub_slot, t, captions, align="left")
        if cap.w > 0:
            boxes.append(("subtitle", cap))

        # The Margin Editor (Корректор в красных очках) with Russian lip-sync, eye-tracking & IK pencil!
        draw_margin_editor(canvas, theme, char_track.pose_at(fi), fi)

        # Fast 4-column Swiss paper wipe across cuts
        wu = _wipe_progress(t, cut_times, half_dur=0.13)
        if wu > 0.0:
            draw_column_wipe(canvas, theme, profile.width, profile.height, wu, cols=4)

        return boxes, 0

    proof_times = [0.05, 2.2, 4.8, 15.8, 20.85, 28.5, 33.8, 51.8]
    rep = render_short(draw_frame, theme, profile, duration, mixed_wav, OUT_DIR, f"short_part1_{theme_name}", proof_times)
    print(f"[PART 1 DONE] {rep.video_path} ({rep.video_path.stat().st_size/1e6:.2f} MB) in {rep.render_wall_sec:.1f}s | violations={rep.violations_count}")


def render_part2(theme_name: str = "paper-ink") -> None:
    """Part 2: FP16 vs BF16 — Swiss Editorial paper-ink v2."""
    theme = get_theme(theme_name)
    profile = SafeProfile.load("pixel9proxl_shorts_v1")
    fonts = FontBank(theme)

    voice_wav = AUDIO_DIR / "part2_charon_48k.wav"
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voice_wav)]))
    words = load_clean_words(AUDIO_DIR / "part2_words.json", duration)
    captions = words.build_caption_chunks(max_words=3, max_chars=23, max_gap=0.40)

    t_40k = words.find("40", 1)
    t_30k = words.find("30", 1)
    t_fp16_1 = words.find("FP16", 1)
    t_inf_1 = words.find("бесконечность", 1)

    s2_start = words.find("Чтобы") - 0.12
    t_squeezed = words.find("сжали")
    t_10bit = words.find("10", 1)
    t_cut_scale = words.find("урезали")

    s3_start = words.find("Из-за") - 0.12 if any(w.norm == "изза" for w in words.words) else words.find("5", 2) - 0.65
    t_add40 = words.find("40", 2)
    t_add30 = words.find("30", 2)
    t_crash = words.find("пробивает")
    t_grad = words.find("градиенты")

    s4_start = words.find("Тогда") - 0.12
    t_keep8 = words.find("оставили")
    t_slice = words.find("отрезали")

    s5_start = words.find("Теперь") - 0.12
    t_70144 = words.find("70", 2)
    t_ceiling = words.find("Потолок")
    t_mem = words.find("Память")

    cut_times = [s2_start, s3_start, s4_start, s5_start]

    sfx_cues = [
        SfxCue(0.08, "shutter_click", 0.22),
        SfxCue(t_30k, "shutter_click", 0.22),
        SfxCue(t_inf_1, "paper_crumple", 0.30),
        SfxCue(t_inf_1 + 0.10, "pen_stroke", 0.24),
        SfxCue(s2_start, "paper_slide", 0.26),
        SfxCue(t_squeezed, "shutter_click", 0.22),
        SfxCue(t_cut_scale, "felt_thump", 0.26),
        SfxCue(s3_start, "paper_slide", 0.26),
        SfxCue(t_add40, "shutter_click", 0.22),
        SfxCue(t_add30, "paper_slide", 0.22),
        SfxCue(t_crash, "paper_crumple", 0.32),
        SfxCue(t_grad, "felt_thump", 0.26),
        SfxCue(s4_start, "paper_slide", 0.26),
        SfxCue(t_keep8, "shutter_click", 0.24),
        SfxCue(t_slice, "paper_crumple", 0.28),
        SfxCue(t_slice + 0.12, "felt_thump", 0.24),
        SfxCue(s5_start, "paper_slide", 0.26),
        SfxCue(t_70144, "pen_stroke", 0.26),
        SfxCue(t_ceiling, "shutter_click", 0.22),
        SfxCue(t_mem, "felt_thump", 0.26),
    ]
    sfx_wav = OUT_DIR / "part2_sfx.wav"
    mixed_wav = OUT_DIR / "part2_mix.wav"
    render_sfx_track(sfx_cues, duration, sfx_wav)
    mix_voice_and_sfx(voice_wav, sfx_wav, mixed_wav)

    hero_slot = Rect(84, 228, 816, 195)
    big_stage = Rect(84, 468, 816, 680)
    sub_slot = Rect(304, 1270, 588, 175)
    use_italic = not theme.is_dark

    DOCK_L = (182.0, 1488.0)
    char_cues = [
        CharacterCue(0.00, pos=DOCK_L, emotion="explain", look_at=(492, 650), point_at=(492, 650), facing=1.0, scale=0.98),
        CharacterCue(t_fp16_1 - 0.15, emotion="curious", look_at=(492, 495), point_at=(-1, -1)),
        CharacterCue(t_inf_1 - 0.08, pos=(172.0, 1488.0), emotion="shock", look_at=(492, 850), point_at=(-1, -1), hop=True, hop_arc=75.0, hop_dur=0.42, punchline_hold=1.6),
        CharacterCue(s2_start, pos=DOCK_L, emotion="explain", look_at=(492, 580), point_at=(492, 580), hop=False),
        CharacterCue(t_cut_scale - 0.15, pos=(186.0, 1488.0), emotion="shock", facing=1.0, look_at=(492, 1005), point_at=(492, 1005), hop=True, hop_arc=75.0, hop_dur=0.42),
        CharacterCue(s3_start, pos=(765.0, 1025.0), emotion="curious", facing=-1.0, look_at=(320, 695), point_at=(320, 695), hop=True, hop_arc=110.0),
        CharacterCue(t_add40 - 0.10, emotion="explain", facing=-1.0, look_at=(320, 695), point_at=(320, 695)),
        CharacterCue(t_add30 - 0.10, emotion="curious", facing=-1.0, look_at=(680, 695), point_at=(680, 695)),
        CharacterCue(t_crash - 0.08, pos=DOCK_L, emotion="shock", facing=1.0, look_at=(780, 695), point_at=(-1, -1), hop=True, hop_arc=105.0, hop_dur=0.48, punchline_hold=1.4),
        CharacterCue(s4_start, pos=DOCK_L, emotion="explain", facing=1.0, look_at=(492, 580), point_at=(492, 580)),
        CharacterCue(t_slice - 0.12, pos=(186.0, 1488.0), emotion="smug", facing=1.0, look_at=(620, 650), point_at=(620, 650), hop=True, hop_arc=75.0, hop_dur=0.42),
        CharacterCue(s5_start, pos=DOCK_L, emotion="explain", facing=1.0, look_at=(550, 650), point_at=(-1, -1), hop=True, hop_arc=95.0),
        CharacterCue(t_70144 - 0.10, pos=(186.0, 1488.0), emotion="happy", look_at=(680, 660), point_at=(680, 660), hop=True, hop_arc=75.0, hop_dur=0.45),
        CharacterCue(t_mem - 0.15, emotion="smug", look_at="camera", point_at=(-1, -1), punchline_hold=2.0),
    ]
    char_track = CharacterTrack.bake(char_cues, words, voice_wav, duration, fps=profile.fps, default_pos=DOCK_L, default_scale=0.98)

    def draw_frame(canvas: skia.Canvas, t: float, fi: int) -> tuple[list[tuple[str, Rect]], int]:
        boxes: list[tuple[str, Rect]] = []
        if t < s2_start:
            shot_id, st0, st1, sec, snum = 1, 0.0, s2_start, "ЧАСТЬ 2 / 2  ·  ОШИБКА FP16", "01"
        elif t < s3_start:
            shot_id, st0, st1, sec, snum = 2, s2_start, s3_start, "ЧАСТЬ 2 / 2  ·  32 → 16 БИТ", "02"
        elif t < s4_start:
            shot_id, st0, st1, sec, snum = 3, s3_start, s4_start, "ЧАСТЬ 2 / 2  ·  СТЕНА 65 504", "03"
        elif t < s5_start:
            shot_id, st0, st1, sec, snum = 4, s4_start, s5_start, "ЧАСТЬ 2 / 2  ·  ТРЮК BF16", "04"
        else:
            shot_id, st0, st1, sec, snum = 5, s5_start, duration, "ЧАСТЬ 2 / 2  ·  ИТОГ", "05"

        flash = 0.0
        if shot_id == 1 and t >= t_inf_1:
            flash = clamp01((t - t_inf_1) / 0.25)
        elif shot_id == 3 and t >= t_crash:
            flash = clamp01((t - t_crash) / 0.25)

        draw_editorial_background(canvas, theme, profile, t, duration, sec, accent_flash=flash)

        canvas.save()
        _apply_camera_rig(canvas, profile, t, st0, st1)

        if shot_id == 1:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, 0.0, "Почему FP16", "роняет нейросеть?", True, use_italic, instant_frame0=True, section_num=snum)))
            boxes.append(("stage", draw_calc_crash_hero(canvas, fonts, theme, big_stage, t, t_40k, t_30k, t_fp16_1, t_inf_1, frame_idx=fi)))

        elif shot_id == 2:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s2_start, "Сжали вдвое —", "сломали зум", True, use_italic, section_num=snum)))
            r1 = Rect(big_stage.x, big_stage.y + 14, big_stage.w, 185)
            boxes.append(("stage_fp32", draw_proportional_bar(canvas, fonts, theme, r1, P_FP32, t, s2_start + 0.05, focus_part=("exp" if t >= t_cut_scale - 0.2 else None), frame_idx=fi)))
            if t >= t_squeezed - 0.15:
                f_fp16 = "danger_exp" if t >= t_cut_scale - 0.1 else ("frac" if t >= t_10bit - 0.1 else None)
                r2 = Rect(big_stage.x, big_stage.y + 250, big_stage.w, 185)
                boxes.append(("stage_fp16", draw_proportional_bar(
                    canvas, fonts, theme, r2, P_FP16, t, t_squeezed - 0.1,
                    focus_part=f_fp16,
                    right_note="УРЕЗАЛИ ДО 5 БИТ!" if t >= t_cut_scale - 0.1 else "2 БАЙТА",
                    frame_idx=fi,
                )))
            if t >= t_cut_scale - 0.05:
                uc = ease_swiss_in(t, t_cut_scale, 0.26)
                cy = big_stage.y + 492 + (1 - uc) * 16
                ch = 96.0
                canvas.drawRect(skia.Rect.MakeXYWH(big_stage.x, cy, big_stage.w * uc, ch), skia.Paint(Color=sk_color(theme.danger, 1.0)))
                if uc > 0.35:
                    draw_text_fit(
                        canvas, fonts, fonts.mono_bold, "МАСШТАБ:   8 БИТ  →  5 БИТ",
                        big_stage.w - 32, 30, 22, big_stage.x + 16, cy + 58,
                        skia.Paint(Color=sk_color(theme.surface, clamp01((uc - 0.35) / 0.55)), AntiAlias=True),
                        align="center", tracking_em=0.10,
                    )
                boxes.append(("stage_callout", Rect(big_stage.x, cy, big_stage.w, ch)))

        elif shot_id == 3:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s3_start, "Стена 65 504:", "пробитие в ∞", True, use_italic, section_num=snum)))
            boxes.append(("stage", draw_additive_overflow_bar(canvas, fonts, theme, big_stage, t, s3_start + 0.05, t_add40, t_add30, t_crash, t_grad, frame_idx=fi)))

        elif shot_id == 4:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s4_start, "Трюк BF16:", "режем хвост", True, use_italic, section_num=snum)))
            cut_u = progress(t, t_slice, 0.90)
            f_top = "exp" if (t >= t_keep8 - 0.15 and t < t_slice - 0.1) else None
            r1 = Rect(big_stage.x, big_stage.y + 14, big_stage.w, 195)
            boxes.append(("stage_fp32_cut", draw_proportional_bar(
                canvas, fonts, theme, r1, P_FP32, t, s4_start + 0.05,
                focus_part=f_top, cut_tail_u=cut_u,
                right_note="СРЕЗ −16 БИТ" if cut_u > 0.1 else "ИСХОДНЫЙ FP32",
                frame_idx=fi,
            )))
            if t >= t_keep8 - 0.25:
                r2 = Rect(big_stage.x, big_stage.y + 286, big_stage.w, 195)
                boxes.append(("stage_bf16", draw_proportional_bar(
                    canvas, fonts, theme, r2, P_BF16, t, t_keep8 - 0.2,
                    focus_part=("exp" if t < t_slice else None),
                    right_note="8 БИТ МАСШТАБА СОХРАНЕНЫ",
                    frame_idx=fi,
                )))
            if t >= t_slice + 0.25:
                us = ease_swiss_in(t, t_slice + 0.25, 0.26)
                sy = big_stage.y + 522 + (1 - us) * 16
                sh = 88.0
                canvas.drawRect(skia.Rect.MakeXYWH(big_stage.x, sy, big_stage.w * us, sh), skia.Paint(Color=sk_color(theme.accent_3, 1.0)))
                if us > 0.35:
                    draw_text_fit(
                        canvas, fonts, fonts.mono_bold, "ТА ЖЕ ПАМЯТЬ (2 БАЙТА) · ПОЛНЫЙ ЗУМ",
                        big_stage.w - 32, 26, 20, big_stage.x + 16, sy + 54,
                        skia.Paint(Color=sk_color(theme.surface, clamp01((us - 0.35) / 0.55)), AntiAlias=True),
                        align="center", tracking_em=0.08,
                    )
                boxes.append(("stage_note", Rect(big_stage.x, sy, big_stage.w, sh)))

        else:
            boxes.append(("hero", draw_kinetic_title(canvas, fonts, theme, hero_slot, t, s5_start, "Проверка BF16:", "больше не падает", True, use_italic, section_num=snum)))
            r_cmp = Rect(big_stage.x, big_stage.y + 14, big_stage.w, 250)
            boxes.append(("stage_cmp", draw_compare_payoff_rows(canvas, fonts, theme, r_cmp, t, t_70144, frame_idx=fi)))
            if t >= t_ceiling - 0.3:
                r_st = Rect(big_stage.x, big_stage.y + 322, big_stage.w, 230)
                boxes.append(("stage_stats", draw_stat_impact(canvas, fonts, theme, r_st, t, t_ceiling - 0.25, [
                    ("10^38", "ПОТОЛОК", theme.accent_3),
                    ("−50%", "ПАМЯТИ", theme.accent),
                    ("0", "ПАДЕНИЙ", theme.ink),
                ])))

        canvas.restore()

        cap = draw_captions(canvas, fonts, theme, sub_slot, t, captions, align="left")
        if cap.w > 0:
            boxes.append(("subtitle", cap))

        draw_margin_editor(canvas, theme, char_track.pose_at(fi), fi)

        wu = _wipe_progress(t, cut_times, half_dur=0.13)
        if wu > 0.0:
            draw_column_wipe(canvas, theme, profile.width, profile.height, wu, cols=4)

        return boxes, 0

    proof_times = [0.05, 5.4, 16.5, 24.4, 28.4, 39.2, 42.6, 55.8]
    rep = render_short(draw_frame, theme, profile, duration, mixed_wav, OUT_DIR, f"short_part2_{theme_name}", proof_times)
    print(f"[PART 2 DONE] {rep.video_path} ({rep.video_path.stat().st_size/1e6:.2f} MB) in {rep.render_wall_sec:.1f}s | violations={rep.violations_count}")


if __name__ == "__main__":
    render_part1("paper-ink")
    render_part2("paper-ink")
