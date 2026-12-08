from __future__ import annotations

import math


def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def progress(t: float, t0: float, duration: float) -> float:
    if duration <= 0.0:
        return 1.0 if t >= t0 else 0.0
    return clamp01((t - t0) / duration)


def spring(t: float, stiffness: float = 600.0, damping: float = 32.0, mass: float = 1.0) -> float:
    """Analytical damped harmonic oscillator from 0 -> 1 starting at t=0.

    Default (600, 32, 1.0): snappy pop-in with subtle ~6% overshoot (~3px on 48px move).
    Heavy settle (216, 36, 1.5): smooth editorial settle with minimal overshoot.
    """
    if t <= 0.0:
        return 0.0
    w0 = math.sqrt(stiffness / mass)
    zeta = damping / (2.0 * math.sqrt(stiffness * mass))
    if zeta < 1.0:
        wd = w0 * math.sqrt(1.0 - zeta * zeta)
        envelope = math.exp(-zeta * w0 * t)
        val = 1.0 - envelope * (math.cos(wd * t) + (zeta * w0 / wd) * math.sin(wd * t))
    elif abs(zeta - 1.0) < 1e-6:
        envelope = math.exp(-w0 * t)
        val = 1.0 - envelope * (1.0 + w0 * t)
    else:
        sq = math.sqrt(zeta * zeta - 1.0)
        r1 = -w0 * (zeta - sq)
        r2 = -w0 * (zeta + sq)
        c1 = r2 / (r2 - r1)
        c2 = -r1 / (r2 - r1)
        val = 1.0 - (c1 * math.exp(r1 * t) + c2 * math.exp(r2 * t))
    return val


def spring_snappy(t: float, t0: float) -> float:
    return spring(t - t0, stiffness=600.0, damping=32.0, mass=1.0)


def spring_settle(t: float, t0: float) -> float:
    return spring(t - t0, stiffness=216.0, damping=36.0, mass=1.5)


def spring_punch(t: float, t0: float) -> float:
    return spring(t - t0, stiffness=780.0, damping=26.0, mass=1.0)


def cubic_bezier(u: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """Evaluate 1D CSS cubic-bezier(x1, y1, x2, y2) at normalized time u in [0, 1]."""
    u = clamp01(u)
    if u == 0.0 or u == 1.0:
        return u

    def sample_x(s: float) -> float:
        return ((1.0 - 3.0 * x2 + 3.0 * x1) * s + (3.0 * x2 - 6.0 * x1)) * s * s + 3.0 * x1 * s

    def sample_dx(s: float) -> float:
        return (3.0 * (1.0 - 3.0 * x2 + 3.0 * x1) * s + 2.0 * (3.0 * x2 - 6.0 * x1)) * s + 3.0 * x1

    def sample_y(s: float) -> float:
        return ((1.0 - 3.0 * y2 + 3.0 * y1) * s + (3.0 * y2 - 6.0 * y1)) * s * s + 3.0 * y1 * s

    s = u
    for _ in range(6):
        dx = sample_dx(s)
        if abs(dx) < 1e-7:
            break
        s -= (sample_x(s) - u) / dx
        s = clamp01(s)
    return sample_y(s)


def ease_whip(t: float, t0: float, duration: float = 0.22) -> float:
    return cubic_bezier(progress(t, t0, duration), 0.70, 0.0, 0.30, 1.0)


def ease_morph(t: float, t0: float, duration: float = 0.38) -> float:
    return cubic_bezier(progress(t, t0, duration), 0.45, 0.0, 0.20, 1.0)


def ease_editorial(t: float, t0: float, duration: float = 0.28) -> float:
    return cubic_bezier(progress(t, t0, duration), 0.16, 1.0, 0.30, 1.0)


def ease_swiss_in(t: float, t0: float, duration: float = 0.30) -> float:
    """Swiss Editorial enter: sharp deceleration, 0% overshoot (never bouncy on text/math)."""
    return cubic_bezier(progress(t, t0, duration), 0.16, 1.0, 0.30, 1.0)


def ease_swiss_out(t: float, t0: float, duration: float = 0.16) -> float:
    """Swiss Editorial exit: 2x faster than enter, clean acceleration out."""
    return cubic_bezier(progress(t, t0, duration), 0.70, 0.0, 0.84, 0.0)


def ease_swiss_heavy(t: float, t0: float, duration: float = 0.38) -> float:
    """Weighted print-sheet settle for big architectural shifts and wipes."""
    return cubic_bezier(progress(t, t0, duration), 0.19, 1.0, 0.22, 1.0)


def quantize_time(t: float, fps: float = 12.0) -> float:
    """Mixed-framerate helper (e.g. 12fps print stamps / ink boil on a 60fps camera)."""
    return math.floor(t * fps) / fps


def camera_push(t: float, t0: float, t1: float, s0: float = 1.0, s1: float = 1.036) -> float:
    """Continuous extrapolated camera zoom that never stalls to zero velocity before a cut."""
    span = max(0.5, t1 - t0)
    # Extrapolate slightly past t1 so motion feels alive across the edit
    u = max(0.0, (t - t0) / (span + 0.35))
    return s0 + (s1 - s0) * u


def lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * u
