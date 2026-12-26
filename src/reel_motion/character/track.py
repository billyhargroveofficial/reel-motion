from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from ..easing import clamp01, ease_swiss_in, lerp
from ..timing import WordTrack
from .dynamics import JumpCurve, SecondOrderScalar, eval_blink_openness, generate_blink_schedule
from .editor_rig import EditorPose
from .lipsync import build_russian_lipsync


@dataclass(frozen=True)
class CharacterCue:
    """Declarative director cue for The Margin Editor (like SfxCue, synced to WordTrack)."""

    t: float
    pos: tuple[float, float] | None = None          # foot anchor (x, y); if changed -> smooth hop/slide!
    emotion: str | None = None                      # neutral | explain | curious | shock | smug | happy
    look_at: tuple[float, float] | str | None = None  # world (x, y) or "camera"
    point_at: tuple[float, float] | None = None     # world (x, y) to point red pencil at (or (-1,-1) to lower)
    facing: float | None = None                     # +1 right, -1 left
    scale: float | None = None                      # uniform size (default 1.0)
    hop: bool = True                                # True = parabolic hop with squash&stretch, False = slide
    hop_dur: float = 0.56
    hop_arc: float = 95.0
    punchline_hold: float = 0.0                     # suppress blinking during punchline hold


class CharacterTrack:
    """Pre-baked 60fps procedural physics + Russian lip-sync track (pure O(1) lookup inside draw_frame!)."""

    def __init__(self, poses: list[EditorPose], fps: int = 60) -> None:
        self.poses = poses
        self.fps = fps

    def pose_at(self, frame_idx: int) -> EditorPose:
        if not self.poses:
            return EditorPose(184.0, 1500.0)
        idx = max(0, min(len(self.poses) - 1, frame_idx))
        return self.poses[idx]

    @classmethod
    def bake(
        cls,
        cues: list[CharacterCue],
        words: WordTrack,
        wav_path: Path,
        duration: float,
        fps: int = 60,
        default_pos: tuple[float, float] = (182.0, 1505.0),
        default_scale: float = 1.0,
    ) -> "CharacterTrack":
        total_frames = max(1, int(round(duration * fps)))
        sorted_cues = sorted(cues, key=lambda c: c.t)
        lip = build_russian_lipsync(words, wav_path, duration, fps=fps)

        # Precompute jumps, turn times (for blink-on-turn), and punchline blink-suppression windows
        jumps: list[JumpCurve] = []
        turn_times: list[float] = []
        suppress_windows: list[tuple[float, float]] = []

        cur_pos = default_pos
        cur_facing = 1.0
        for cue in sorted_cues:
            if cue.punchline_hold > 0.0:
                suppress_windows.append((cue.t - 0.15, cue.t + cue.punchline_hold))
            if cue.facing is not None and cue.facing != cur_facing:
                turn_times.append(cue.t)
                cur_facing = cue.facing
            if cue.pos is not None and math.hypot(cue.pos[0] - cur_pos[0], cue.pos[1] - cur_pos[1]) > 8.0:
                if cue.hop:
                    jumps.append(JumpCurve(cue.t, cue.hop_dur, cur_pos, cue.pos, arc_h=cue.hop_arc))
                else:
                    jumps.append(JumpCurve(cue.t, cue.hop_dur * 0.7, cur_pos, cue.pos, arc_h=12.0))
                turn_times.append(cue.t)
                cur_pos = cue.pos
            elif cue.hop and cue.t > 0.15 and cue.hop_arc >= 20.0:
                # Real in-place emphasis/celebration hop when staying at the same dock!
                jumps.append(JumpCurve(cue.t, max(0.36, cue.hop_dur * 0.78), cur_pos, cur_pos, arc_h=cue.hop_arc))

        blink_times = generate_blink_schedule(duration, turn_times, suppress_windows, seed=42)

        # Second-order procedural springs (pre-simulated cleanly at 60fps!)
        dt = 1.0 / float(fps)
        spr_head_tilt = SecondOrderScalar(f=3.1, z=0.66, r=0.2, x0=0.0)
        spr_head_bob = SecondOrderScalar(f=3.6, z=0.62, r=0.4, x0=0.0)
        spr_hair = SecondOrderScalar(f=2.3, z=0.46, r=0.0, x0=0.0)
        spr_look_x = SecondOrderScalar(f=9.5, z=0.88, r=0.0, x0=0.0)  # snappy ~40ms eye saccade!
        spr_look_y = SecondOrderScalar(f=9.5, z=0.88, r=0.0, x0=0.0)
        spr_point = SecondOrderScalar(f=4.2, z=0.72, r=0.0, x0=0.0)
        spr_glasses = SecondOrderScalar(f=5.2, z=0.48, r=0.6, x0=0.0)
        spr_scale = SecondOrderScalar(f=4.0, z=0.78, r=0.0, x0=default_scale)

        poses: list[EditorPose] = []
        cue_idx = 0
        state_pos = default_pos
        state_emotion = "neutral"
        state_look: tuple[float, float] | str = "camera"
        state_point: tuple[float, float] | None = None
        state_facing = 1.0
        state_scale = default_scale
        tilt_polarity = 1.0
        prev_x = default_pos[0]

        for fi in range(total_frames):
            t = fi / float(fps)

            while cue_idx < len(sorted_cues) and sorted_cues[cue_idx].t <= t:
                c = sorted_cues[cue_idx]
                if c.pos is not None:
                    state_pos = c.pos
                if c.emotion is not None:
                    state_emotion = c.emotion
                if c.look_at is not None:
                    state_look = c.look_at
                if c.point_at is not None:
                    state_point = None if c.point_at[0] < 0 else c.point_at
                if c.facing is not None:
                    state_facing = c.facing
                if c.scale is not None:
                    state_scale = c.scale
                cue_idx += 1

            # Position & squash-stretch from active jump curve (60fps smooth!)
            px, py = state_pos
            sx, sy = 1.0, 1.0
            active_jump = None
            for jc in jumps:
                if jc.t_start <= t <= jc.t_start + jc.duration:
                    active_jump = jc
                    break
            if active_jump is not None:
                px, py, sx, sy = active_jump.sample(t)
            else:
                # Subtle organic breathing (T = 3.5s, ±1.2% scaleY, volume preserving)
                breath = 1.0 + 0.012 * math.sin(t * (2.0 * math.pi / 3.5))
                sy = breath
                sx = 1.0 / breath

            vx = (px - prev_x) / dt
            prev_x = px

            # Speech-driven soft head nod & tilt (NO jittery PNGTuber bounce!)
            imp = float(lip.beat_impulses[fi])
            env = float(lip.speech_env[fi])
            if imp > 0.35:
                tilt_polarity = -tilt_polarity

            target_tilt = (env * 4.2 * tilt_polarity) + (5.0 if state_emotion == "curious" else 0.0)
            target_bob = -imp * 8.5 - env * 2.5
            target_hair = max(-1.2, min(1.2, -vx / 480.0 - target_tilt * 0.05))
            target_glasses = -7.5 if state_emotion == "shock" else 0.0

            head_tilt = spr_head_tilt.step(dt, target_tilt)
            head_bob = spr_head_bob.step(dt, target_bob)
            hair_sway = spr_hair.step(dt, target_hair)
            glasses_hop = spr_glasses.step(dt, target_glasses)
            cur_sc = spr_scale.step(dt, state_scale)
            point_blend = spr_point.step(dt, 1.0 if state_point is not None else 0.0)

            # Eye-tracking saccades toward active formula (or straight at camera on punchline!)
            if state_look == "camera" or isinstance(state_look, str):
                tlx, tly = 0.0, 0.0
            else:
                head_wy = py - 158.0 * cur_sc
                dx = state_look[0] - px
                dy = state_look[1] - head_wy
                dist = math.hypot(dx, dy) + 1.0
                tlx = max(-1.0, min(1.0, dx / max(220.0, dist * 0.85)))
                tly = max(-1.0, min(1.0, dy / max(220.0, dist * 0.85)))

            lx = spr_look_x.step(dt, tlx)
            ly = spr_look_y.step(dt, tly)

            # Quantize blink openness gently to 30fps (hold 2 frames) for crisp hand-drawn feel
            t_30 = (fi // 2) * 2 / float(fps)
            blink_open = eval_blink_openness(t_30, blink_times)

            body_tilt = max(-8.0, min(8.0, vx / 110.0 + head_tilt * 0.25))

            poses.append(
                EditorPose(
                    x=px,
                    y=py,
                    scale=cur_sc,
                    scale_x=sx,
                    scale_y=sy,
                    facing=state_facing,
                    body_tilt_deg=body_tilt,
                    head_tilt_deg=head_tilt,
                    head_bob_y=head_bob,
                    hair_sway=hair_sway,
                    emotion=state_emotion,
                    viseme=lip.visemes[fi],
                    mouth_open=float(lip.mouth_open[fi]),
                    blink_open=blink_open,
                    look_x=lx,
                    look_y=ly,
                    point_at=state_point,
                    point_blend=clamp01(point_blend),
                    glasses_hop_y=glasses_hop,
                )
            )

        return cls(poses=poses, fps=fps)
