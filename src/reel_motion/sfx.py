from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 48000


@dataclass(frozen=True)
class SfxCue:
    time: float
    kind: str  # "tick" | "whoosh" | "sub_hit" | "overflow_buzz" | "chime_ok"
    gain: float = 0.22


def _synth_tick() -> np.ndarray:
    """Crisp mechanical instrument switch click (Teenage Engineering tactile feel)."""
    dur = 0.045
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    env = np.exp(-t * 140.0)
    sig = (np.sin(2 * np.pi * 2400 * t) * 0.55 + np.sin(2 * np.pi * 5100 * t) * 0.25) * env
    rng = np.random.default_rng(7)
    sig += rng.normal(0, 0.25, len(t)) * np.exp(-t * 260.0)
    return sig.astype(np.float32)


def _synth_whoosh() -> np.ndarray:
    """Smooth filtered air whoosh for whip-pan / card transition."""
    dur = 0.24
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 1.0, n)
    # Simple moving-average lowpass + bell envelope
    kernel = np.ones(24) / 24.0
    filt = np.convolve(noise, kernel, mode="same")
    env = np.sin(np.pi * (t / dur)) ** 1.8
    sweep = np.sin(2 * np.pi * (180 + 420 * (t / dur)) * t) * 0.12
    return ((filt * 0.65 + sweep) * env).astype(np.float32)


def _synth_sub_hit() -> np.ndarray:
    """Warm cinematic low-end thump for key reveal / punchline."""
    dur = 0.32
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = 125.0 * np.exp(-t * 8.5) + 42.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    env = np.exp(-t * 11.0) * np.minimum(1.0, t / 0.006)
    return (np.sin(phase) * env * 0.9).astype(np.float32)


def _synth_overflow_buzz() -> np.ndarray:
    """Short sharp instrument warning buzz + low impact for FP16 overflow."""
    dur = 0.36
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    env = np.exp(-t * 8.5) * np.minimum(1.0, t / 0.004)
    # Slight dissonant saw-ish pulse + sub
    s1 = np.tanh(3.0 * np.sin(2 * np.pi * 165.0 * t)) * 0.35
    s2 = np.tanh(2.5 * np.sin(2 * np.pi * 176.0 * t)) * 0.28
    sub = np.sin(2 * np.pi * 55.0 * t) * 0.55
    return ((s1 + s2 + sub) * env).astype(np.float32)


def _synth_chime_ok() -> np.ndarray:
    """Clean dual-harmonic editorial chime for BF16 success / final takeaway."""
    dur = 0.42
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    env = np.exp(-t * 7.5) * np.minimum(1.0, t / 0.008)
    sig = np.sin(2 * np.pi * 523.25 * t) * 0.45 + np.sin(2 * np.pi * 783.99 * t) * 0.35
    return (sig * env).astype(np.float32)


_SYNTHS = {
    "tick": _synth_tick,
    "whoosh": _synth_whoosh,
    "sub_hit": _synth_sub_hit,
    "overflow_buzz": _synth_overflow_buzz,
    "chime_ok": _synth_chime_ok,
}


def render_sfx_track(cues: list[SfxCue], total_duration: float, out_wav: Path) -> Path:
    """Synthesize a sample-accurate 48kHz mono WAV track of all procedural SFX cues."""
    n_samples = int(round(total_duration * SR)) + SR // 4
    buf = np.zeros(n_samples, dtype=np.float32)
    cache: dict[str, np.ndarray] = {}

    for cue in cues:
        if cue.kind not in _SYNTHS:
            continue
        if cue.kind not in cache:
            cache[cue.kind] = _SYNTHS[cue.kind]()
        clip = cache[cue.kind] * cue.gain
        idx = int(round(cue.time * SR))
        if idx < 0 or idx >= n_samples:
            continue
        end = min(n_samples, idx + len(clip))
        buf[idx:end] += clip[: end - idx]

    np.clip(buf, -0.95, 0.95, out=buf)
    pcm16 = (buf * 32767.0).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())
    return out_wav


def mix_voice_and_sfx(
    voice_wav: Path,
    sfx_wav: Path,
    out_wav: Path,
    start_sec: float = 0.0,
    duration_sec: float | None = None,
) -> Path:
    """Slice voice segment, normalize to -14.5 LUFS, and mix crisp SFX layer."""
    cmd = ["ffmpeg", "-y"]
    if start_sec > 0:
        cmd += ["-ss", f"{start_sec:.4f}"]
    if duration_sec is not None:
        cmd += ["-t", f"{duration_sec:.4f}"]
    cmd += [
        "-i",
        str(voice_wav),
        "-i",
        str(sfx_wav),
        "-filter_complex",
        "[0:a]aresample=48000,loudnorm=I=-14.5:TP=-1.0:LRA=9[v];"
        "[1:a]aresample=48000,volume=0.85[s];"
        "[v][s]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        "alimiter=limit=0.92:level=disabled[out]",
        "-map",
        "[out]",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg audio mix failed:\n{res.stderr}")
    return out_wav
