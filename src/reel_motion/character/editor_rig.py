from __future__ import annotations

import math
from dataclasses import dataclass

import skia

from ..components import sk_color
from ..easing import clamp01
from ..themes import Theme
from .dynamics import solve_2bone_ik


@dataclass
class EditorPose:
    """Instantaneous render state of The Margin Editor (Корректор в красных очках)."""

    x: float                       # foot/base anchor X in 1080x1920 coords
    y: float                       # foot/base anchor Y
    scale: float = 1.0             # uniform size multiplier (1.0 ≈ 235px tall)
    scale_x: float = 1.0           # squash & stretch X (sx * sy = 1)
    scale_y: float = 1.0           # squash & stretch Y
    facing: float = 1.0            # +1 right, -1 left (smoothly interpolated or flipped)
    body_tilt_deg: float = 0.0     # subtle torso lean
    head_tilt_deg: float = 0.0     # expressive head tilt on speech beats
    head_bob_y: float = 0.0        # soft vertical head nod (-8..+4 px)
    hair_sway: float = 0.0         # secondary spring sway for hair tuft (-1..+1)
    emotion: str = "neutral"       # neutral | explain | curious | shock | smug | happy
    viseme: str = "X"              # Preston Blair X, A..H
    mouth_open: float = 0.0        # 0..1 smooth jaw openness
    blink_open: float = 1.0        # 1.0 open, 0.0 shut
    look_x: float = 0.0            # normalized pupil offset -1..+1
    look_y: float = 0.0            # normalized pupil offset -1..+1
    point_at: tuple[float, float] | None = None  # optional world target for red editorial pencil!
    point_blend: float = 0.0       # 0..1 smooth raise of pointing arm
    glasses_hop_y: float = 0.0     # expressive glasses lift on shock!


def _boil_paint(
    color_hex: str,
    frame_idx: int,
    stroke_w: float = 3.2,
    alpha: float = 1.0,
    style: skia.Paint.Style = skia.Paint.kStroke_Style,
    salt: int = 11,
    multiply: bool = False,
    seg_len: float = 10.0,
    dev: float = 0.70,
) -> skia.Paint:
    """7.5 fps editorial ink-pen stroke (New Yorker / Christoph Niemann hand-inked feel)."""
    phase = (frame_idx // 8) % 4
    seed = (phase * 97 + salt) & 0xFFFF
    pe = skia.DiscretePathEffect.Make(seg_len, dev, seed)
    p = skia.Paint(
        Color=sk_color(color_hex, alpha),
        Style=style,
        StrokeWidth=stroke_w,
        StrokeCap=skia.Paint.kRound_Cap,
        StrokeJoin=skia.Paint.kRound_Join,
        AntiAlias=True,
        PathEffect=pe,
    )
    if multiply:
        p.setBlendMode(skia.BlendMode.kMultiply)
    return p


def _draw_mouth(
    canvas: skia.Canvas,
    cx: float,
    cy: float,
    viseme: str,
    mouth_open: float,
    emotion: str,
    ink_hex: str,
    accent_hex: str,
    paper_hex: str,
    frame_idx: int,
) -> None:
    """Crisp Preston Blair mouth shapes (15fps visemes + subtle 60fps jaw stretch) with editorial ink craft."""
    p_stroke = _boil_paint(ink_hex, frame_idx, stroke_w=3.0, salt=31)
    p_fill = skia.Paint(Color=sk_color(ink_hex, 0.96), Style=skia.Paint.kFill_Style, AntiAlias=True)
    p_teeth = skia.Paint(Color=sk_color(paper_hex, 1.0), Style=skia.Paint.kFill_Style, AntiAlias=True)
    p_tongue = skia.Paint(Color=sk_color(accent_hex, 0.85), Style=skia.Paint.kFill_Style, AntiAlias=True)

    # Subtle 60fps volume-preserving jaw modulation pivoted at upper lip
    sy = 0.86 + 0.28 * clamp01(mouth_open)
    sx = 1.0 / math.sqrt(sy)

    canvas.save()
    canvas.translate(cx, cy)
    canvas.scale(sx, sy)

    if emotion == "shock" and viseme in ("X", "C", "D", "E"):
        # Expressive open shock oval!
        oval = skia.Rect.MakeXYWH(-10.0, -2.0, 20.0, 24.0)
        canvas.drawOval(oval, p_fill)
        canvas.drawOval(oval, p_stroke)
        canvas.restore()
        return

    if viseme == "X":
        # Neutral / expressive resting ink line
        path = skia.Path()
        if emotion == "smug":
            path.moveTo(-12.0, 2.0)
            path.quadTo(2.0, 3.0, 14.0, -5.0)
        elif emotion == "happy":
            path.moveTo(-13.0, -1.0)
            path.quadTo(0.0, 11.0, 13.0, -1.0)
        elif emotion == "curious":
            path.moveTo(-9.0, 2.0)
            path.quadTo(0.0, -2.0, 10.0, 3.0)
        else:
            path.moveTo(-11.0, 1.0)
            path.quadTo(0.0, 4.5, 11.0, 0.5)
        canvas.drawPath(path, p_stroke)

    elif viseme == "A":
        # Firm closed bilabial lips (п, б, м)
        path = skia.Path()
        path.moveTo(-12.5, 1.5)
        path.quadTo(0.0, 0.5, 12.5, 1.5)
        canvas.drawPath(path, _boil_paint(ink_hex, frame_idx, stroke_w=3.6, salt=33))

    elif viseme == "B":
        # Narrow clenched teeth / 'и, ы, с, т'
        rect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-13.0, -2.0, 26.0, 8.5), 3.5, 3.5)
        canvas.drawRRect(rect, p_teeth)
        canvas.drawRRect(rect, p_stroke)

    elif viseme == "C":
        # Mid-open relaxed speech ('е, э', unstressed vowels)
        p = skia.Path()
        p.moveTo(-12.0, -1.0)
        p.quadTo(0.0, -3.5, 12.0, -1.0)
        p.quadTo(11.0, 12.5, 0.0, 13.0)
        p.quadTo(-11.0, 12.5, -12.0, -1.0)
        p.close()
        canvas.drawPath(p, p_fill)
        # Tiny upper tooth hint
        canvas.drawRect(skia.Rect.MakeXYWH(-7.5, -1.5, 15.0, 3.5), p_teeth)
        canvas.drawPath(p, p_stroke)

    elif viseme == "D":
        # Wide open jaw ('а, я')
        p = skia.Path()
        p.moveTo(-13.5, -2.0)
        p.quadTo(0.0, -4.5, 13.5, -2.0)
        p.quadTo(12.0, 19.5, 0.0, 20.5)
        p.quadTo(-12.0, 19.5, -13.5, -2.0)
        p.close()
        canvas.drawPath(p, p_fill)
        canvas.drawOval(skia.Rect.MakeXYWH(-7.5, 11.0, 15.0, 7.5), p_tongue)
        canvas.drawRect(skia.Rect.MakeXYWH(-8.5, -2.5, 17.0, 4.2), p_teeth)
        canvas.drawPath(p, p_stroke)

    elif viseme == "E":
        # Rounded mid-open ('о, ё, ш, ж, ч')
        oval = skia.Rect.MakeXYWH(-9.5, -2.0, 19.0, 18.0)
        canvas.drawOval(oval, p_fill)
        canvas.drawOval(skia.Rect.MakeXYWH(-5.0, 9.5, 10.0, 5.5), p_tongue)
        canvas.drawOval(oval, p_stroke)

    elif viseme == "F":
        # Tight puckered round ('у, ю')
        oval = skia.Rect.MakeXYWH(-6.5, 0.0, 13.0, 12.5)
        canvas.drawOval(oval, p_fill)
        canvas.drawOval(oval, p_stroke)

    elif viseme == "G":
        # Upper teeth over lower lip ('ф, в')
        path = skia.Path()
        path.moveTo(-12.0, 2.5)
        path.quadTo(0.0, 6.5, 12.0, 2.5)
        canvas.drawRect(skia.Rect.MakeXYWH(-7.0, -2.0, 14.0, 4.8), p_teeth)
        canvas.drawRect(skia.Rect.MakeXYWH(-7.0, -2.0, 14.0, 4.8), p_stroke)
        canvas.drawPath(path, p_stroke)

    elif viseme == "H":
        # Tongue behind upper teeth ('л, р')
        p = skia.Path()
        p.moveTo(-11.5, -1.5)
        p.quadTo(0.0, -3.5, 11.5, -1.5)
        p.quadTo(10.0, 14.0, 0.0, 14.5)
        p.quadTo(-10.0, 14.0, -11.5, -1.5)
        p.close()
        canvas.drawPath(p, p_fill)
        # Curled tongue tip touching top!
        canvas.drawOval(skia.Rect.MakeXYWH(-6.0, 2.0, 12.0, 8.5), p_tongue)
        canvas.drawPath(p, p_stroke)

    canvas.restore()


def draw_margin_editor(
    canvas: skia.Canvas,
    theme: Theme,
    pose: EditorPose,
    frame_idx: int,
) -> None:
    """Draw 'The Margin Editor' (Корректор в красных очках) in New Yorker / Christoph Niemann editorial ink.

    Renders in <0.30 ms/frame on CPU Skia. Uses opaque paper silhouette (#F5EFE4) + deep soot ink (#161513)
    + vermilion round glasses & editorial pencil (#C43622). PaperStockBank soaks it naturally into paper fibers.
    """
    ink = theme.ink
    paper = theme.bg
    surface = theme.surface
    accent = theme.accent
    face_dir = 1.0 if pose.facing >= 0.0 else -1.0

    # Local coordinate system: (0, 0) = bottom center between feet; total height ~225px at scale=1.0
    canvas.save()
    canvas.translate(pose.x, pose.y)
    canvas.scale(pose.scale * pose.scale_x, pose.scale * pose.scale_y)

    # Subtle contact paper shadow under feet (grounds character cleanly on paper sheet)
    canvas.drawOval(
        skia.Rect.MakeXYWH(-46.0, -5.0, 92.0, 12.0),
        skia.Paint(Color=sk_color(ink, 0.14), AntiAlias=True),
    )

    # Torso & legs pivot
    canvas.save()
    canvas.rotate(pose.body_tilt_deg, 0.0, -30.0)

    # 1. Crisp ink legs & editorial loafers (simple Steinberg lines)
    p_leg = _boil_paint(ink, frame_idx, stroke_w=4.4, salt=5)
    p_ink_fill = skia.Paint(Color=sk_color(ink, 1.0), Style=skia.Paint.kFill_Style, AntiAlias=True)
    p_paper_fill = skia.Paint(Color=sk_color(paper, 1.0), Style=skia.Paint.kFill_Style, AntiAlias=True)

    # Left & right legs
    canvas.drawLine(-16.0, -48.0, -19.0, -6.0, p_leg)
    canvas.drawLine(16.0, -48.0, 19.0, -6.0, p_leg)
    # Shoes facing direction
    canvas.drawOval(skia.Rect.MakeXYWH(-23.0 + (4.0 if face_dir > 0 else -10.0), -10.0, 22.0, 10.0), p_ink_fill)
    canvas.drawOval(skia.Rect.MakeXYWH(12.0 + (4.0 if face_dir > 0 else -10.0), -10.0, 22.0, 10.0), p_ink_fill)

    # 2. Iconic black editorial turtleneck torso (sharp graphic silhouette!)
    torso = skia.Path()
    torso.moveTo(-34.0, -44.0)
    torso.quadTo(-40.0, -96.0, -24.0, -118.0)
    torso.lineTo(24.0, -118.0)
    torso.quadTo(40.0, -96.0, 34.0, -44.0)
    torso.close()
    canvas.drawPath(torso, p_ink_fill)
    canvas.drawPath(torso, _boil_paint(ink, frame_idx, stroke_w=2.8, salt=9))

    # Crisp paper-white editorial collar / shirt triangle + subtle vermilion tie knot
    collar = skia.Path()
    collar.moveTo(-14.0, -118.0)
    collar.lineTo(0.0, -99.0)
    collar.lineTo(14.0, -118.0)
    collar.close()
    canvas.drawPath(collar, p_paper_fill)
    tie = skia.Path()
    tie.moveTo(-4.0, -114.0)
    tie.lineTo(4.0, -114.0)
    tie.lineTo(0.0, -98.0)
    tie.close()
    canvas.drawPath(tie, skia.Paint(Color=sk_color(accent, 0.95), AntiAlias=True))

    # 3. Back/resting arm (curved editorial gesture)
    back_sh_x = -26.0 * face_dir
    back_sh_y = -104.0
    back_arm = skia.Path()
    back_arm.moveTo(back_sh_x, back_sh_y)
    if pose.emotion == "shock":
        back_arm.quadTo(back_sh_x - 36.0 * face_dir, -124.0, back_sh_x - 34.0 * face_dir, -162.0)
    elif pose.emotion == "explain":
        back_arm.quadTo(back_sh_x - 28.0 * face_dir, -82.0, back_sh_x - 16.0 * face_dir, -66.0)
    else:
        back_arm.quadTo(back_sh_x - 22.0 * face_dir, -76.0, back_sh_x - 10.0 * face_dir, -56.0)
    canvas.drawPath(back_arm, _boil_paint(ink, frame_idx, stroke_w=4.4, salt=19))

    # 4. Head group (independent head tilt + soft speech nod!)
    canvas.save()
    head_cx = 2.0 * face_dir
    head_cy = -158.0 + pose.head_bob_y
    canvas.translate(head_cx, head_cy)
    canvas.rotate(pose.head_tilt_deg)

    # Neck
    canvas.drawRect(skia.Rect.MakeXYWH(-8.0, 28.0, 16.0, 16.0), p_paper_fill)
    canvas.drawLine(-7.5, 29.0, -7.5, 42.0, _boil_paint(ink, frame_idx, stroke_w=3.0, salt=21))
    canvas.drawLine(7.5, 29.0, 7.5, 42.0, _boil_paint(ink, frame_idx, stroke_w=3.0, salt=22))

    # Opaque warm-paper head silhouette (blocks underlying grid/formulas cleanly!)
    head_rect = skia.Rect.MakeXYWH(-38.0, -45.0, 76.0, 84.0)
    head_path = skia.Path()
    head_path.addRRect(skia.RRect.MakeRectXY(head_rect, 34.0, 36.0))
    canvas.drawPath(head_path, skia.Paint(Color=sk_color(surface, 1.0), Style=skia.Paint.kFill_Style, AntiAlias=True))

    # Smooth curved ear on back side (fine seg_len so it stays round!)
    ear_x = -38.0 * face_dir
    canvas.drawOval(skia.Rect.MakeXYWH(ear_x - 6.5, -6.0, 13.0, 17.0), skia.Paint(Color=sk_color(surface, 1.0), AntiAlias=True))
    canvas.drawOval(skia.Rect.MakeXYWH(ear_x - 6.5, -6.0, 13.0, 17.0), _boil_paint(ink, frame_idx, stroke_w=2.8, salt=25, seg_len=4.0, dev=0.35))

    # Crisp ink head outline
    canvas.drawPath(head_path, _boil_paint(ink, frame_idx, stroke_w=3.5, salt=27, seg_len=8.0, dev=0.55))

    # Editorial ink hair cap (higher forehead so expressive eyebrows are 100% legible!) + springy tuft
    hair = skia.Path()
    sway = pose.hair_sway * 10.0
    hair.moveTo(-36.0, -18.0)
    hair.quadTo(-40.0, -49.0, -4.0, -51.0)
    hair.quadTo(28.0, -52.0, 36.0, -28.0)
    hair.quadTo(18.0, -40.0, -8.0, -39.0)
    hair.quadTo(-26.0, -36.0, -36.0, -18.0)
    hair.close()
    canvas.drawPath(hair, p_ink_fill)

    tuft = skia.Path()
    tuft.moveTo(-4.0 * face_dir, -49.0)
    tuft.quadTo((10.0 + sway) * face_dir, -69.0, (25.0 + sway * 1.4) * face_dir, -59.0)
    tuft.quadTo((14.0 + sway * 0.6) * face_dir, -53.0, 4.0 * face_dir, -47.0)
    tuft.close()
    canvas.drawPath(tuft, p_ink_fill)

    # Slight 3/4 facial feature shift in facing direction
    fx = 7.0 * face_dir

    # New Yorker minimal ink nose (clean single curve!)
    nose = skia.Path()
    nose.moveTo(fx + 2.0 * face_dir, -4.0)
    nose.quadTo(fx + 10.0 * face_dir, 4.0, fx + 2.0 * face_dir, 7.5)
    canvas.drawPath(nose, _boil_paint(ink, frame_idx, stroke_w=2.6, salt=37, seg_len=4.0, dev=0.35))

    # 5. Eyes & Iconic Smooth Round Vermilion Glasses (#C43622)!
    eye_y = -9.0
    eye_l_x = fx - 14.5
    eye_r_x = fx + 14.5
    lens_r = 14.2
    g_hop = pose.glasses_hop_y

    # Soft tinted glass lens fill
    p_lens_fill = skia.Paint(Color=sk_color(surface, 0.94), AntiAlias=True)
    canvas.drawCircle(eye_l_x, eye_y + g_hop, lens_r, p_lens_fill)
    canvas.drawCircle(eye_r_x, eye_y + g_hop, lens_r, p_lens_fill)

    # Pupils / eyelids inside glasses
    px_off = clamp01(abs(pose.look_x)) * (1.0 if pose.look_x >= 0 else -1.0) * 5.2
    py_off = clamp01(abs(pose.look_y)) * (1.0 if pose.look_y >= 0 else -1.0) * 4.2

    for ex in (eye_l_x, eye_r_x):
        if pose.blink_open < 0.18:
            bp = skia.Path()
            bp.moveTo(ex - 7.5, eye_y + 1.0)
            bp.quadTo(ex, eye_y + 4.5, ex + 7.5, eye_y + 1.0)
            canvas.drawPath(bp, _boil_paint(ink, frame_idx, stroke_w=2.8, salt=43, seg_len=4.0, dev=0.3))
        elif pose.emotion == "happy":
            hp = skia.Path()
            hp.moveTo(ex - 7.0, eye_y + 2.0)
            hp.quadTo(ex, eye_y - 6.5, ex + 7.0, eye_y + 2.0)
            canvas.drawPath(hp, _boil_paint(ink, frame_idx, stroke_w=3.2, salt=45, seg_len=4.0, dev=0.3))
        else:
            pr = 4.5 if pose.emotion == "shock" else 3.8
            canvas.save()
            open_h = max(2.0, 18.0 * pose.blink_open)
            canvas.clipRect(skia.Rect.MakeXYWH(ex - 11.0, eye_y - open_h * 0.5, 22.0, open_h))
            canvas.drawCircle(ex + px_off, eye_y + py_off, pr, p_ink_fill)
            canvas.drawCircle(ex + px_off - 1.3, eye_y + py_off - 1.3, 1.2, p_paper_fill)
            if pose.emotion == "smug":
                canvas.drawRect(skia.Rect.MakeXYWH(ex - 12.0, eye_y - 12.0, 24.0, 9.5), p_lens_fill)
                canvas.drawLine(ex - 9.0, eye_y - 2.5, ex + 9.0, eye_y - 2.5, _boil_paint(ink, frame_idx, stroke_w=2.4, salt=47, seg_len=5.0, dev=0.3))
            canvas.restore()

    # Signature SMOOTH ROUND VERMILION GLASSES frames (fine seg_len=3.5, dev=0.35 -> round, tactile, zero octagons!)
    p_glasses = _boil_paint(accent, frame_idx, stroke_w=4.2, salt=51, seg_len=3.5, dev=0.32)
    canvas.drawCircle(eye_l_x, eye_y + g_hop, lens_r, p_glasses)
    canvas.drawCircle(eye_r_x, eye_y + g_hop, lens_r, p_glasses)
    canvas.drawLine(eye_l_x + lens_r - 1.0, eye_y + g_hop - 1.0, eye_r_x - lens_r + 1.0, eye_y + g_hop - 1.0, p_glasses)
    stem_start = eye_l_x - lens_r if face_dir > 0 else eye_r_x + lens_r
    canvas.drawLine(stem_start, eye_y + g_hop - 1.0, ear_x, eye_y + g_hop + 3.0, _boil_paint(accent, frame_idx, stroke_w=3.0, salt=53, seg_len=5.0, dev=0.3))

    # Expressive Eyebrows clearly visible on clean white forehead!
    p_brow = _boil_paint(ink, frame_idx, stroke_w=3.2, salt=57, seg_len=5.0, dev=0.35)
    brow_y = eye_y - 19.5 + (1.0 - pose.blink_open) * 3.0
    if pose.emotion == "shock":
        canvas.drawLine(eye_l_x - 8, brow_y - 5, eye_l_x + 7, brow_y - 8, p_brow)
        canvas.drawLine(eye_r_x - 7, brow_y - 8, eye_r_x + 8, brow_y - 5, p_brow)
    elif pose.emotion == "curious":
        canvas.drawLine(eye_l_x - 8, brow_y, eye_l_x + 7, brow_y - 2, p_brow)
        canvas.drawLine(eye_r_x - 7, brow_y - 7, eye_r_x + 8, brow_y - 3, p_brow)
    elif pose.emotion == "smug":
        canvas.drawLine(eye_l_x - 8, brow_y + 2, eye_l_x + 8, brow_y + 4, p_brow)
        canvas.drawLine(eye_r_x - 8, brow_y - 3, eye_r_x + 8, brow_y - 1, p_brow)
    elif pose.emotion == "explain":
        canvas.drawLine(eye_l_x - 8, brow_y - 2, eye_l_x + 7, brow_y - 4, p_brow)
        canvas.drawLine(eye_r_x - 7, brow_y - 4, eye_r_x + 8, brow_y - 2, p_brow)
    else:
        canvas.drawLine(eye_l_x - 7, brow_y, eye_l_x + 7, brow_y - 1, p_brow)
        canvas.drawLine(eye_r_x - 7, brow_y - 1, eye_r_x + 7, brow_y, p_brow)

    # 6. Dynamic Lip-Synced Mouth (Preston Blair 9 shapes!)
    _draw_mouth(
        canvas,
        cx=fx + 1.0 * face_dir,
        cy=18.5,
        viseme=pose.viseme,
        mouth_open=pose.mouth_open,
        emotion=pose.emotion,
        ink_hex=ink,
        accent_hex=accent,
        paper_hex=surface,
        frame_idx=frame_idx,
    )

    canvas.restore()  # end head group

    # 7. Front expressive arm with 2-bone IK + Red Editorial Pencil / Pointer!
    sh_x = 24.0 * face_dir
    sh_y = -104.0
    # Wide theatrical arms in shock so pencil NEVER overlaps mouth/face!
    rest_tx = (58.0 if pose.emotion == "shock" else (48.0 if pose.emotion == "explain" else 36.0)) * face_dir
    rest_ty = -156.0 if pose.emotion == "shock" else (-114.0 if pose.emotion == "explain" else -76.0)

    if pose.point_at is not None and pose.point_blend > 0.02:
        wx, wy = pose.point_at
        lx = (wx - pose.x) / max(0.2, pose.scale * pose.scale_x)
        ly = (wy - pose.y) / max(0.2, pose.scale * pose.scale_y)
        ang = math.atan2(ly - sh_y, lx - sh_x)
        reach = min(76.0, max(44.0, math.hypot(lx - sh_x, ly - sh_y) * 0.42))
        pt_tx = sh_x + math.cos(ang) * reach
        pt_ty = sh_y + math.sin(ang) * reach
        htx = rest_tx + (pt_tx - rest_tx) * pose.point_blend
        hty = rest_ty + (pt_ty - rest_ty) * pose.point_blend
        pencil_ang = ang
    else:
        htx, hty = rest_tx, rest_ty
        pencil_ang = (-0.52 if face_dir > 0 else math.pi + 0.52)

    elbow, hand = solve_2bone_ik((sh_x, sh_y), (htx, hty), l1=42.0, l2=38.0, bend_dir=(1.0 if face_dir > 0 else -1.0))

    arm_p = skia.Path()
    arm_p.moveTo(sh_x, sh_y)
    arm_p.quadTo(elbow[0], elbow[1], hand[0], hand[1])
    canvas.drawPath(arm_p, _boil_paint(ink, frame_idx, stroke_w=4.6, salt=61))

    # Crisp editorial red pencil held in hand!
    p_len = 56.0 if (pose.point_at is not None and pose.point_blend > 0.3) else 42.0
    p_back = 14.0
    px0 = hand[0] - math.cos(pencil_ang) * p_back
    py0 = hand[1] - math.sin(pencil_ang) * p_back
    px1 = hand[0] + math.cos(pencil_ang) * p_len
    py1 = hand[1] + math.sin(pencil_ang) * p_len
    canvas.drawLine(px0, py0, px1, py1, _boil_paint(accent, frame_idx, stroke_w=5.0, salt=67, seg_len=8.0, dev=0.4))
    tip_x = px1 + math.cos(pencil_ang) * 9.0
    tip_y = py1 + math.sin(pencil_ang) * 9.0
    canvas.drawLine(px1, py1, tip_x, tip_y, _boil_paint(ink, frame_idx, stroke_w=2.8, salt=71, seg_len=4.0, dev=0.25))

    # Clean smooth round ink hand gripping pencil
    canvas.drawCircle(hand[0], hand[1], 6.2, skia.Paint(Color=sk_color(surface, 1.0), AntiAlias=True))
    canvas.drawCircle(hand[0], hand[1], 6.2, _boil_paint(ink, frame_idx, stroke_w=2.8, salt=73, seg_len=3.0, dev=0.25))

    canvas.restore()  # end torso
    canvas.restore()  # end root
