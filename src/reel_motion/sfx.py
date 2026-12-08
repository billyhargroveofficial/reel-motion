from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .themes import ASSETS_DIR

SR = 48000
FOLEY_DIR = ASSETS_DIR.parent / "sfx" / "paper_ink"


@dataclass(frozen=True)
class SfxCue:
    time: float
    kind: str  # "paper_slide" | "pen_stroke" | "shutter_click" | "felt_thump" | "paper_crumple" (plus legacy aliases)
    gain: float = 0.24
    pan: float = 0.0  # -0.5..+0.5 subtle stereo placement


_LEGACY_ALIAS = {
    "tick": "shutter_click",
    "whoosh": "paper_slide",
    "sub_hit": "felt_thump",
    "overflow_buzz": "paper_crumple",
    "chime_ok": "pen_stroke",
}


def _load_wav_stereo(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 1:
        return np.stack([data, data], axis=1)
    return data.reshape(-1, ch)[:, :2]


def _pitch_shift_resample(stereo: np.ndarray, ratio: float) -> np.ndarray:
    """Fast subtle micro-pitch shift (±4%) so repeated foley hits never sound robotic."""
    if abs(ratio - 1.0) < 1e-3 or len(stereo) < 16:
        return stereo
    n_out = max(16, int(round(len(stereo) / ratio)))
    idx = np.linspace(0.0, len(stereo) - 1, n_out)
    i0 = np.floor(idx).astype(np.int32)
    i1 = np.minimum(i0 + 1, len(stereo) - 1)
    frac = (idx - i0)[:, None]
    return (stereo[i0] * (1.0 - frac) + stereo[i1] * frac).astype(np.float32)


def _peak_normalize(stereo: np.ndarray, target_peak: float = 0.65, max_gain: float = 4.0) -> np.ndarray:
    pk = float(np.max(np.abs(stereo))) if len(stereo) else 0.0
    if pk < 1e-5:
        return stereo
    gain = min(max_gain, target_peak / pk)
    out = (stereo * gain).astype(np.float32)
    # Clean fade-in (5ms) and smooth tail fade-out (last 35%) so no sample ever leaves hiss
    n = len(out)
    fi = min(n // 4, int(SR * 0.005))
    if fi > 1:
        out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    fo = max(16, int(n * 0.38))
    if fo < n:
        out[-fo:] *= (np.linspace(1.0, 0.0, fo, dtype=np.float32) ** 2.0)[:, None]
    return out


def _fallback_paper_synth(kind: str) -> np.ndarray:
    """Warm filtered organic fallback (zero harsh sine beeps or tanh buzzers)."""
    rng = np.random.default_rng(hash(kind) & 0xFFFF)
    if kind == "felt_thump":
        dur = 0.24
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        freq = 110.0 * np.exp(-t * 11.0) + 46.0
        phase = 2 * np.pi * np.cumsum(freq) / SR
        env = np.exp(-t * 14.0) * np.minimum(1.0, t / 0.008)
        sig = np.sin(phase) * env * 0.85
    else:
        dur = 0.22 if kind in ("paper_slide", "pen_stroke", "paper_crumple") else 0.055
        n = int(SR * dur)
        t = np.linspace(0, dur, n, endpoint=False)
        noise = rng.normal(0, 1.0, n)
        k = 18 if kind == "paper_slide" else 8
        filt = np.convolve(noise, np.ones(k) / float(k), mode="same")
        env = (np.sin(np.pi * (t / dur)) ** 1.6) if dur > 0.1 else np.exp(-t * 120.0)
        sig = filt * env * 0.7
    return _peak_normalize(np.stack([sig, sig], axis=1).astype(np.float32))


def _load_foley_bank() -> dict[str, list[np.ndarray]]:
    """Load real CC0 paper-ink foley WAV samples from assets/sfx/paper_ink/ with round-robin variants."""
    cats = ["paper_slide", "pen_stroke", "shutter_click", "felt_thump", "paper_crumple"]
    bank: dict[str, list[np.ndarray]] = {}
    for cat in cats:
        files = sorted(FOLEY_DIR.glob(f"{cat}_*.wav"))
        clips: list[np.ndarray] = []
        for f in files:
            try:
                clips.append(_peak_normalize(_load_wav_stereo(f), target_peak=0.80))
            except Exception:
                pass
        if not clips:
            clips = [_fallback_paper_synth(cat)]
        bank[cat] = clips
    return bank


def _generate_room_tone(n_samples: int, seed: int = 99) -> np.ndarray:
    """Subtle warm studio paper room tone (~-34 dBFS) so pauses between words never feel dead."""
    rng = np.random.default_rng(seed)
    # Generate low-passed pink-ish gentle ambience via 2-stage moving average
    white = rng.normal(0.0, 1.0, n_samples).astype(np.float32)
    k1 = 24
    c1 = np.cumsum(np.pad(white, (k1, 0)))
    lp1 = (c1[k1:] - c1[:-k1]) / float(k1)
    k2 = 64
    c2 = np.cumsum(np.pad(lp1, (k2, 0)))
    lp2 = (c2[k2:] - c2[:-k2]) / float(k2)
    # Remove DC / rumble with gentle high-pass (subtract very slow drift)
    k_hp = 800
    chp = np.cumsum(np.pad(lp2, (k_hp, 0)))
    tone = lp2 - (chp[k_hp:] - chp[:-k_hp]) / float(k_hp)
    rms = float(np.sqrt(np.mean(tone * tone))) + 1e-7
    # Target -34 dBFS (~0.020 linear RMS)
    tone = tone * (0.018 / rms)
    # Subtle stereo decorrelation
    tone_r = np.roll(tone, 311)
    return np.stack([tone, tone_r], axis=1).astype(np.float32)


def render_sfx_track(cues: list[SfxCue], total_duration: float, out_wav: Path, include_room_tone: bool = False) -> Path:
    """Render sample-accurate 48kHz stereo paper-ink foley SFX track (clean silence bed, zero background hiss)."""
    n_samples = int(round(total_duration * SR)) + SR // 4
    buf = np.zeros((n_samples, 2), dtype=np.float32)
    bank = _load_foley_bank()
    rr_counts: dict[str, int] = {}
    rng = np.random.default_rng(2026)

    for cue in cues:
        cat = _LEGACY_ALIAS.get(cue.kind, cue.kind)
        if cat not in bank:
            continue
        variants = bank[cat]
        idx_v = rr_counts.get(cat, 0) % len(variants)
        rr_counts[cat] = rr_counts.get(cat, 0) + 1

        # Micro-pitch ±4% + slight lead (-0.06s = ~3-4 frames @ 60fps so transient hits on ease-out peak)
        pitch_ratio = float(rng.uniform(0.96, 1.04))
        clip = _pitch_shift_resample(variants[idx_v], pitch_ratio) * cue.gain

        # Subtle stereo pan
        pan = max(-0.5, min(0.5, cue.pan))
        clip[:, 0] *= (1.0 - max(0.0, pan) * 0.45)
        clip[:, 1] *= (1.0 - max(0.0, -pan) * 0.45)

        t_hit = max(0.0, cue.time - 0.055)
        idx = int(round(t_hit * SR))
        if idx >= n_samples:
            continue
        end = min(n_samples, idx + len(clip))
        buf[idx:end] += clip[: end - idx]

    np.clip(buf, -0.95, 0.95, out=buf)
    pcm16 = (buf * 32767.0).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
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
    """Normalize voice to -14.5 LUFS (TP -1.5 dBTP) and mix filtered tactile paper-ink foley bed."""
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
        "[0:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14.5:TP=-1.5:LRA=8[v];"
        "[1:a]aresample=48000,highpass=f=70,lowpass=f=9500,volume=0.45[s];"
        "[v][s]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        "alimiter=limit=0.84:level=disabled[out]",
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
