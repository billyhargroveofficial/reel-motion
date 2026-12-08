from __future__ import annotations

import argparse
import json
from pathlib import Path

import skia

from reel_motion import (
    BF16,
    FP16,
    FP32,
    FontBank,
    Rect,
    SafeProfile,
    SfxCue,
    WordTrack,
    clamp01,
    draw_bit_bar,
    draw_captions,
    draw_editorial_background,
    draw_kinetic_title,
    draw_meta_bar,
    draw_overflow_meter,
    draw_stat_impact,
    draw_typst_callout,
    ease_morph,
    get_theme,
    mix_voice_and_sfx,
    progress,
    render_sfx_track,
    render_short,
)

VOICE_MASTER = Path("/Users/billy/harness-temp/quantization-explainer/tts_drama3/full_drama3_48k.wav")
TIMING_JSON = Path("/Users/billy/harness-temp/quantization-explainer/tts_drama3/timing_drama3.json")
WORDS_JSON = Path("/Users/billy/harness-temp/quantization-explainer/tts_drama3/words_by_scene.json")
OUT_ROOT = Path("/Users/billy/harness-temp/reel-motion-mvp")


def build_bf16_short(theme_name: str, out_dir: Path) -> None:
    theme = get_theme(theme_name)
    profile = SafeProfile.load("pixel9proxl_shorts_v1")
    fonts = FontBank(theme)

    timing = json.loads(TIMING_JSON.read_text(encoding="utf-8"))
    scene_idx = 4
    voice_offset = float(timing["T"][scene_idx])
    duration = float(timing["D"][scene_idx])  # ~36.86s

    words = WordTrack.from_json_file(WORDS_JSON, scene_index=scene_idx, duration=duration)
    # Fix minor ASR typo ("мантисы" -> "мантиссы") while keeping exact timestamps
    from reel_motion.timing import WordToken
    words.words = [
        WordToken(w.index, w.text.replace("мантисы", "мантиссы"), w.norm, w.start, w.end)
        for w in words.words
    ]
    captions = words.build_caption_chunks(max_words=3, max_chars=22, max_gap=0.42)

    # Word-locked story beats (resolved directly from Whisper transcript!)
    t_squeezed = words.find("сжали")         # ~3.64s
    t_fp16 = words.find("FP16")              # ~7.06s
    t_scale5 = words.find("масштаб", 1)      # ~9.24s
    t_65k = words.find("65")                 # ~12.58s
    t_explode = words.find("взрываются")     # ~15.14s
    t_bf16 = words.find("BF16")              # ~19.24s
    t_scale8 = words.find("масштаба", 1)     # ~23.42s
    t_cut = words.find("срезали")            # ~26.62s
    t_range = words.find("Диапазон")         # ~29.18s
    t_no_crash = words.find("перестало")     # ~32.62s
    t_half_mem = words.find("сократилась")   # ~34.90s

    # Shot cut timestamps (aligned right before phrase starts)
    s2_start = words.find("В", 1) - 0.10     # ~6.24s
    s3_start = words.find("Тогда") - 0.12    # ~17.84s
    s4_start = t_range - 0.12                # ~29.06s

    # Procedural studio SFX cues synced to exact words
    sfx_cues = [
        SfxCue(0.05, "sub_hit", 0.24),
        SfxCue(t_squeezed, "whoosh", 0.22),
        SfxCue(t_squeezed + 0.16, "tick", 0.26),
        SfxCue(s2_start, "whoosh", 0.20),
        SfxCue(t_scale5, "tick", 0.28),
        SfxCue(t_65k, "tick", 0.24),
        SfxCue(t_explode, "overflow_buzz", 0.34),
        SfxCue(s3_start, "whoosh", 0.22),
        SfxCue(t_bf16, "tick", 0.26),
        SfxCue(t_scale8, "tick", 0.26),
        SfxCue(t_cut, "whoosh", 0.24),
        SfxCue(t_cut + 0.12, "tick", 0.28),
        SfxCue(s4_start, "chime_ok", 0.25),
        SfxCue(t_no_crash, "tick", 0.22),
        SfxCue(t_half_mem, "sub_hit", 0.26),
    ]

    sfx_wav = out_dir / f"sfx_{theme_name}.wav"
    mixed_wav = out_dir / f"audio_mix_{theme_name}.wav"
    render_sfx_track(sfx_cues, duration, sfx_wav)
    mix_voice_and_sfx(VOICE_MASTER, sfx_wav, mixed_wav, start_sec=voice_offset, duration_sec=duration)

    # Pre-build Typst expressions using theme colors (keep math mode $...$ inside #text!)
    eq_general = (
        f'$ (-1)^(#text(fill: rgb("{theme.accent_3}"))[$s$]) dot '
        f'2^(#text(fill: rgb("{theme.accent}"))[$e - "bias"$]) dot '
        f'(1 + #text(fill: rgb("{theme.accent_2}"))[$m$]) $'
    )
    eq_fp16_ovf = (
        f'$ "FP16"_(max) = 2^(#text(fill: rgb("{theme.accent}"))[$15$]) (2 - 2^(-10)) = '
        f'65#h(0.18em)504 < #text(fill: rgb("{theme.danger}"))[$65#h(0.18em)536 arrow.r infinity$] $'
    )
    eq_bf16_cut = (
        f'$ "FP32" (1 : #text(fill: rgb("{theme.accent}"))[$8$] : 23) #text(fill: rgb("{theme.accent}"))[$arrow.r$] '
        f'"BF16" (1 : #text(fill: rgb("{theme.accent}"))[$8$] : #text(fill: rgb("{theme.accent_2}"))[$7$]) $'
    )
    eq_bf16_max = (
        f'$ "BF16"_(max) approx #text(fill: rgb("{theme.accent_2}"))[$3.4 times 10^(38)$] quad "VRAM" #text(fill: rgb("{theme.accent}"))[$arrow.b 2 times$] $'
    )

    slots = profile.slots
    meta_slot = slots["meta_bar"]
    hero_slot = slots["hero"]
    stage_slot = slots["stage"]
    callout_slot = slots["callout"]
    sub_slot = slots["subtitle"]

    use_italic = not theme.is_dark  # Literata Italic on Swiss Paper-Ink, crisp Condensed Bold on Instrument Panel

    def draw_frame(canvas: skia.Canvas, t: float, fi: int) -> tuple[list[tuple[str, Rect]], int]:
        boxes: list[tuple[str, Rect]] = []
        chroma_px = 0

        # Active shot & danger flash calculation
        if t < s2_start:
            shot_id = 1
            sec_tag = "01 / 04  ·  16-BIT COMPRESSION"
        elif t < s3_start:
            shot_id = 2
            sec_tag = "02 / 04  ·  FP16 OVERFLOW"
        elif t < s4_start:
            shot_id = 3
            sec_tag = "03 / 04  ·  BF16 ARCHITECTURE"
        else:
            shot_id = 4
            sec_tag = "04 / 04  ·  PRODUCTION VERDICT"

        ovf_u = progress(t, t_explode - 0.05, 0.35) if shot_id == 2 else 0.0
        # Subtle 4-frame chromatic burst right on the explosion beat
        if shot_id == 2 and t_explode <= t <= t_explode + 0.14:
            chroma_px = 2

        draw_editorial_background(
            canvas,
            theme,
            profile,
            t,
            duration,
            section_tag=sec_tag,
            accent_flash=ovf_u,
        )
        boxes.append(("meta", draw_meta_bar(canvas, fonts, theme, meta_slot, t, duration, sec_tag, "FP16 vs BF16")))

        if shot_id == 1:
            boxes.append(
                (
                    "hero",
                    draw_kinetic_title(
                        canvas, fonts, theme, hero_slot, t, 0.04,
                        "Зачем сжимать", "веса до 16 бит?",
                        accent_line2=True, use_italic_line2=use_italic,
                    ),
                )
            )
            r1 = Rect(stage_slot.x, stage_slot.y + 20, stage_slot.w, 165)
            boxes.append(("stage_fp32", draw_bit_bar(canvas, fonts, theme, r1, FP32, t, 0.35)))
            if t >= t_squeezed - 0.10:
                r2 = Rect(stage_slot.x, stage_slot.y + 255, stage_slot.w, 175)
                boxes.append(
                    (
                        "stage_fp16",
                        draw_bit_bar(
                            canvas, fonts, theme, r2, FP16, t, t_squeezed - 0.05,
                            subtitle_right="2× БЫСТРЕЕ · 2× МЕНЬШЕ",
                        ),
                    )
                )
            boxes.append(
                (
                    "callout",
                    draw_typst_callout(canvas, fonts, theme, callout_slot, t, 1.4, eq_general, "ФОРМУЛА IEEE-754"),
                )
            )

        elif shot_id == 2:
            boxes.append(
                (
                    "hero",
                    draw_kinetic_title(
                        canvas, fonts, theme, hero_slot, t, s2_start,
                        "Ловушка FP16:", "потолок 65 504",
                        accent_line2=True, use_italic_line2=use_italic,
                    ),
                )
            )
            focus = "overflow" if t >= t_explode - 0.1 else ("exp" if t >= t_scale5 - 0.1 else None)
            r1 = Rect(stage_slot.x, stage_slot.y + 18, stage_slot.w, 180)
            boxes.append(
                (
                    "stage_fp16",
                    draw_bit_bar(
                        canvas, fonts, theme, r1, FP16, t, s2_start + 0.06,
                        focus_part=focus, overflow_u=ovf_u,
                    ),
                )
            )
            if t >= t_65k - 0.8:
                sweep = ease_morph(t, t_65k - 0.5, max(0.8, (t_explode + 0.3) - (t_65k - 0.5)))
                r_gauge = Rect(stage_slot.x, stage_slot.y + 265, stage_slot.w, 225)
                boxes.append(
                    (
                        "stage_gauge",
                        draw_overflow_meter(canvas, fonts, theme, r_gauge, t, t_65k - 0.7, sweep, mode="fp16"),
                    )
                )
            if t >= t_scale5:
                boxes.append(
                    (
                        "callout",
                        draw_typst_callout(canvas, fonts, theme, callout_slot, t, t_scale5, eq_fp16_ovf, "ПРЕДЕЛ 5 БИТ"),
                    )
                )

        elif shot_id == 3:
            boxes.append(
                (
                    "hero",
                    draw_kinetic_title(
                        canvas, fonts, theme, hero_slot, t, s3_start,
                        "Трюк BF16:", "режем хвост",
                        accent_line2=True, use_italic_line2=use_italic,
                    ),
                )
            )
            cut_u = progress(t, t_cut, 0.85)
            focus3 = "frac" if t >= t_cut - 0.1 else ("exp" if t >= t_scale8 - 0.2 else None)

            r_top = Rect(stage_slot.x, stage_slot.y + 12, stage_slot.w, 175)
            boxes.append(
                (
                    "stage_fp32_cut",
                    draw_bit_bar(
                        canvas, fonts, theme, r_top, FP32, t, s3_start + 0.05,
                        focus_part=focus3, cut_frac_tail_u=cut_u,
                    ),
                )
            )
            r_bot = Rect(stage_slot.x, stage_slot.y + 265, stage_slot.w, 180)
            boxes.append(
                (
                    "stage_bf16",
                    draw_bit_bar(
                        canvas, fonts, theme, r_bot, BF16, t, t_bf16 - 0.15,
                        focus_part=focus3,
                        subtitle_right="8 БИТ МАСШТАБА СОХРАНЕНЫ",
                    ),
                )
            )
            boxes.append(
                (
                    "callout",
                    draw_typst_callout(canvas, fonts, theme, callout_slot, t, t_bf16, eq_bf16_cut, "СРЕЗ МАНТИССЫ"),
                )
            )

        else:
            boxes.append(
                (
                    "hero",
                    draw_kinetic_title(
                        canvas, fonts, theme, hero_slot, t, s4_start,
                        "Итог BF16:", "стандарт обучения",
                        accent_line2=True, use_italic_line2=use_italic,
                    ),
                )
            )
            sweep4 = ease_morph(t, s4_start + 0.15, 1.8)
            r_gauge = Rect(stage_slot.x, stage_slot.y + 16, stage_slot.w, 215)
            boxes.append(
                (
                    "stage_bf16_gauge",
                    draw_overflow_meter(canvas, fonts, theme, r_gauge, t, s4_start + 0.05, sweep4, mode="bf16"),
                )
            )
            r_stats = Rect(stage_slot.x, stage_slot.y + 275, stage_slot.w, 215)
            stat_items = [
                ("10^38", "ДИАПАЗОН", theme.accent_2),
                ("0", "ПАДЕНИЙ", theme.ink),
                ("−50%", "ПАМЯТИ", theme.accent),
            ]
            boxes.append(("stage_stats", draw_stat_impact(canvas, fonts, theme, r_stats, t, s4_start + 0.45, stat_items)))
            boxes.append(
                (
                    "callout",
                    draw_typst_callout(canvas, fonts, theme, callout_slot, t, s4_start + 0.6, eq_bf16_max, "ИТОГОВЫЙ БАЛАНС"),
                )
            )

        # Always draw Kaban subtitles crisp & sharp on top of everything
        cap_box = draw_captions(canvas, fonts, theme, sub_slot, t, captions)
        if cap_box.w > 0:
            boxes.append(("subtitle", cap_box))

        return boxes, chroma_px

    proof_times = [1.5, 4.8, 9.6, 15.6, 20.4, 24.0, 27.6, 35.4]
    report = render_short(
        draw_frame=draw_frame,
        theme=theme,
        profile=profile,
        duration_sec=duration,
        audio_wav=mixed_wav,
        out_dir=out_dir,
        stem=f"bf16_short_{theme_name}",
        proof_times=proof_times,
    )
    print(f"\n=== RENDER DONE [{theme_name}] ===")
    print(f"  Video:    {report.video_path} ({report.video_path.stat().st_size / 1e6:.2f} MB)")
    print(f"  Frames:   {report.frames} @ {report.fps}fps ({report.duration_sec:.2f}s)")
    print(f"  Wall:     {report.render_wall_sec:.2f}s ({report.frames / report.render_wall_sec:.1f} fps)")
    print(f"  QA Clean: {report.proof_clean_path}")
    print(f"  QA Mask:  {report.proof_safezone_path}")
    print(f"  Layout violations: {report.violations_count}")
    for v in report.sample_violations:
        print(f"    ! {v}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="instrument-panel", choices=["instrument-panel", "paper-ink", "dark-geometry"])
    ap.add_argument("--out", default=str(OUT_ROOT / "out"))
    args = ap.parse_args()
    build_bf16_short(args.theme, Path(args.out))


if __name__ == "__main__":
    main()
