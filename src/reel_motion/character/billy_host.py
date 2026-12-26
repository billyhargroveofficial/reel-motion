from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import skia

from ..components import sk_color
from ..easing import clamp01
from ..themes import Theme
from .editor_rig import EditorPose

ASSETS_DIR = Path(__file__).resolve().parents[3] / "assets" / "billy_host"

RIG_BASES = (
    "neutral",
    "neutral_look_up",
    "neutral_look_right",
    "explain",
    "curious",
    "smug",
)
RIG_VISEMES = ("closed", "narrow", "open_a", "round_o")
EXTRA_KEYS = ("neutral_blink", "shock", "happy", "happy_closed")


@lru_cache(maxsize=4)
def _load_bank(assets_dir: str) -> tuple[dict[str, skia.Image], dict[str, dict]]:
    root = Path(assets_dir)
    rig_dir = root / "rig"
    bank: dict[str, skia.Image] = {}

    for b in RIG_BASES:
        for v in RIG_VISEMES:
            k = f"{b}__{v}"
            p = rig_dir / f"{k}.png"
            if p.exists():
                img = skia.Image.open(str(p))
                if img is not None:
                    bank[k] = img
        # Fallback direct base
        pb = root / f"{b}.png"
        if pb.exists():
            img = skia.Image.open(str(pb))
            if img is not None:
                bank[b] = img

    for k in EXTRA_KEYS:
        p = root / f"{k}.png"
        if p.exists():
            img = skia.Image.open(str(p))
            if img is not None:
                bank[k] = img

    meta_path = root / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return bank, meta


def _viseme_slot(pose: EditorPose) -> str:
    """Strict phoneme-first Russian mouth articulation: shuts cleanly on X/A (п, б, м), rounds on О/У, drops jaw on А/Я."""
    v = pose.viseme
    mo = clamp01(pose.mouth_open)
    if v in ("X", "A"):
        return "closed"
    if v in ("E", "F"):
        return "round_o"
    if v in ("D", "H"):
        return "open_a"
    if v == "C":
        return "open_a" if mo > 0.38 else "narrow"
    # B, G (narrow vowels / consonants: и, ы, с, т, к, ф, в)
    return "narrow" if mo > 0.08 else "closed"


def _pick_sprite_key(pose: EditorPose, bank: dict[str, skia.Image], frame_idx: int) -> str:
    vslot = _viseme_slot(pose)
    blinking = pose.blink_open < 0.35

    looking_up = pose.look_y < -0.34
    looking_right = (pose.look_x > 0.34) and not looking_up
    em = pose.emotion

    if em == "shock":
        if vslot == "closed" and "curious__closed" in bank:
            return "curious__closed"
        if "shock" in bank:
            return "shock"

    if em == "happy":
        if vslot == "closed" and "happy_closed" in bank:
            return "happy_closed"
        if "happy" in bank:
            return "happy"

    if em == "explain":
        if abs(pose.look_x) < 0.16 and abs(pose.look_y) < 0.16:
            base = "neutral"
        else:
            base = "explain"
    elif em == "curious":
        base = "neutral_look_up" if looking_up else "curious"
    elif em == "smug":
        base = "smug"
    else:
        if blinking and vslot == "closed" and not looking_up and not looking_right and "neutral_blink" in bank:
            return "neutral_blink"
        if looking_up:
            base = "neutral_look_up"
        elif looking_right:
            base = "neutral_look_right"
        else:
            base = "neutral"

    rig_key = f"{base}__{vslot}"
    if rig_key in bank:
        return rig_key
    if base in bank:
        return base
    return next(iter(bank))


def draw_billy_host(
    canvas: skia.Canvas,
    theme: Theme,
    pose: EditorPose,
    frame_idx: int,
    assets_dir: Path | None = None,
    base_height: float = 292.0,
) -> None:
    """Zero-flicker phoneme-rigged Billy Host: locked eyes/cheeks, true Russian visemes (closed/narrow/open_a/round_o), 60fps physics."""
    bank, meta = _load_bank(str(assets_dir or ASSETS_DIR))
    if not bank:
        return

    key = _pick_sprite_key(pose, bank, frame_idx)
    img = bank[key]
    iw, ih = float(img.width()), float(img.height())
    if iw <= 1.0 or ih <= 1.0:
        return

    info = meta.get(key)
    if info:
        body_h = float(info["body_h"])
        foot_y = float(info["foot_y"])
        body_cx = float(info["body_cx"])
    else:
        body_h = ih
        foot_y = ih
        body_cx = iw * 0.5

    px_scale = base_height / max(1.0, body_h)
    dst_x = -body_cx * px_scale
    dst_y = -foot_y * px_scale + 4.0
    dst_w = iw * px_scale
    dst_h = ih * px_scale

    # Expressive 60fps speech motion (snappy elastic bounce + squash/stretch + rhythmic lean)
    beat_lift = clamp01(-pose.head_bob_y / 7.5)
    mo = clamp01(pose.mouth_open)
    talk_sy = 1.0 + 0.062 * beat_lift + 0.020 * mo
    talk_sx = 1.0 / math.sqrt(talk_sy)
    bounce_y = -10.0 * beat_lift - 2.5 * mo

    t_sec = frame_idx / 60.0
    idle_groove = 1.5 * math.sin(t_sec * 2.1)
    lean = (pose.body_tilt_deg * 0.90) + (pose.head_tilt_deg * 1.20) + idle_groove
    lean = max(-10.0, min(10.0, lean))

    sx = pose.scale * pose.scale_x * talk_sx
    sy = pose.scale * pose.scale_y * talk_sy
    face_flip = 1.0 if pose.facing >= 0.0 else -1.0

    canvas.save()
    canvas.translate(pose.x, pose.y)

    # Dynamic grounded contact shadow
    lift_norm = clamp01(-bounce_y / 28.0)
    shadow_w = 122.0 * pose.scale * (1.0 - 0.16 * lift_norm) * (0.94 + 0.08 * pose.scale_x)
    shadow_a = 0.17 * (1.0 - 0.35 * lift_norm)
    canvas.drawOval(
        skia.Rect.MakeXYWH(-shadow_w * 0.5, -7.0, shadow_w, 14.0),
        skia.Paint(Color=sk_color(theme.ink, shadow_a), AntiAlias=True),
    )

    canvas.translate(0.0, bounce_y)
    canvas.scale(sx * face_flip, sy)
    canvas.rotate(lean, 0.0, -28.0)

    dst = skia.Rect.MakeXYWH(dst_x, dst_y, dst_w, dst_h)
    sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
    canvas.drawImageRect(img, dst, sampling, skia.Paint(AntiAlias=True))

    canvas.restore()
