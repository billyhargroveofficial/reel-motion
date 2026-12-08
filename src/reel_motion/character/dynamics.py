from __future__ import annotations

import math
from dataclasses import dataclass

from ..easing import clamp01, lerp


class SecondOrderScalar:
    """Critically/under-damped 2nd-order procedural dynamics (t3ssel8r formulation).

    f: natural frequency (Hz), z: damping ratio (<1 bouncy, 1 critical), r: initial response.
    """

    def __init__(self, f: float = 3.0, z: float = 0.65, r: float = 0.0, x0: float = 0.0) -> None:
        self.k1 = z / (math.pi * f)
        self.k2 = 1.0 / ((2.0 * math.pi * f) ** 2)
        self.k3 = (r * z) / (2.0 * math.pi * f)
        self.xp = x0
        self.y = x0
        self.yd = 0.0

    def step(self, dt: float, x: float, xd: float | None = None) -> float:
        if dt <= 0.0:
            return self.y
        if xd is None:
            xd = (x - self.xp) / dt
            self.xp = x
        # Clamp k2 for guaranteed numerical stability even at large dt
        k2_stable = max(self.k2, dt * dt / 2.0 + dt * self.k1 / 2.0, dt * self.k1)
        self.y = self.y + dt * self.yd
        self.yd = self.yd + dt * (x + self.k3 * xd - self.y - self.k1 * self.yd) / k2_stable
        return self.y


def solve_2bone_ik(
    shoulder: tuple[float, float],
    target: tuple[float, float],
    l1: float,
    l2: float,
    bend_dir: float = 1.0,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Analytic 2-bone IK returning (elbow_xy, hand_xy) in O(1) math."""
    sx, sy = shoulder
    tx, ty = target
    dx, dy = tx - sx, ty - sy
    dist = math.hypot(dx, dy)
    max_reach = max(1.0, (l1 + l2) * 0.995)
    min_reach = max(2.0, abs(l1 - l2) + 2.0)
    clamped = min(max_reach, max(min_reach, dist))

    if dist < 1e-4:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = dx / dist, dy / dist

    hx = sx + ux * clamped
    hy = sy + uy * clamped

    cos_a = (l1 * l1 + clamped * clamped - l2 * l2) / max(1e-5, 2.0 * l1 * clamped)
    cos_a = max(-1.0, min(1.0, cos_a))
    ang_base = math.atan2(uy, ux)
    ang_elbow = ang_base + bend_dir * math.acos(cos_a)
    ex = sx + math.cos(ang_elbow) * l1
    ey = sy + math.sin(ang_elbow) * l1
    return (ex, ey), (hx, hy)


@dataclass
class JumpCurve:
    """Volume-preserving parabolic hop: anticipation -> launch -> apex -> landing squash -> settle."""

    t_start: float
    duration: float
    p0: tuple[float, float]
    p1: tuple[float, float]
    arc_h: float = 115.0

    def sample(self, t: float) -> tuple[float, float, float, float]:
        """Return (x, y, scale_x, scale_y) with sx * sy == 1.0."""
        u = clamp01((t - self.t_start) / max(0.05, self.duration))
        # Phases: [0..0.14] crouch, [0.14..0.72] airborne arc, [0.72..0.84] landing squash, [0.84..1.0] settle
        if u < 0.14:
            p = u / 0.14
            sy = lerp(1.0, 0.87, math.sin(p * math.pi * 0.5))
            return self.p0[0], self.p0[1], 1.0 / sy, sy
        if u < 0.72:
            p = (u - 0.14) / 0.58
            # Ease-out horizontal, crisp gravity parabola vertical
            px = lerp(self.p0[0], self.p1[0], 1.0 - (1.0 - p) ** 1.45)
            py = lerp(self.p0[1], self.p1[1], p) - self.arc_h * 4.0 * p * (1.0 - p)
            # Stretch on launch & descent, neutral near apex
            vel_factor = abs(2.0 * p - 1.0)
            sy = lerp(1.02, 1.16, vel_factor)
            return px, py, 1.0 / sy, sy
        if u < 0.84:
            p = (u - 0.72) / 0.12
            sy = lerp(1.08, 0.84, math.sin(p * math.pi * 0.5))
            return self.p1[0], self.p1[1], 1.0 / sy, sy
        p = (u - 0.84) / 0.16
        # Slight damped bounce back to 1.0
        sy = 1.0 - 0.16 * math.exp(-p * 4.2) * math.cos(p * math.pi * 1.35)
        return self.p1[0], self.p1[1], 1.0 / sy, sy


def generate_blink_schedule(
    duration: float,
    turn_times: list[float],
    suppress_windows: list[tuple[float, float]] | None = None,
    seed: int = 77,
) -> list[float]:
    """Natural human blink cadence (2.6-4.4s + 15% double blinks + blink-on-turn, suppressed on punchlines)."""
    import random

    rng = random.Random(seed)
    suppress = suppress_windows or []

    def is_suppressed(t: float) -> bool:
        return any(a <= t <= b for a, b in suppress)

    blinks: list[float] = []
    t = rng.uniform(1.6, 2.8)
    while t < duration - 0.4:
        if not is_suppressed(t):
            blinks.append(t)
            if rng.random() < 0.15 and not is_suppressed(t + 0.22):
                blinks.append(t + 0.22)
        t += rng.uniform(2.6, 4.4)

    for tt in turn_times:
        if 0.3 < tt < duration - 0.3 and not is_suppressed(tt):
            if all(abs(tt - b) > 0.45 for b in blinks):
                blinks.append(tt)

    blinks.sort()
    return blinks


def eval_blink_openness(t: float, blink_times: list[float]) -> float:
    """Asymmetric 134ms blink (2f close -> 2f shut -> 4f ease-out open @60fps). Returns 1.0=open, 0.0=closed."""
    # Total ~0.135s
    for bt in blink_times:
        dt = t - bt
        if 0.0 <= dt <= 0.14:
            if dt < 0.034:
                return max(0.0, 1.0 - dt / 0.034)
            if dt < 0.068:
                return 0.0
            u = (dt - 0.068) / 0.072
            return clamp01(1.0 - (1.0 - u) ** 2.2)
    return 1.0
