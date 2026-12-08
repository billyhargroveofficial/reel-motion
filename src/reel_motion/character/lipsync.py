from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..timing import WordTrack

# Preston Blair 9 visemes (compatible with Rhubarb A..H + X):
# X = rest/closed neutral
# A = closed bilabial (п, б, м)
# B = clenched teeth / narrow vowel (и, ы, й, с, з, т, д, н, ц, к, г, х)
# C = half-open relaxed vowel (е, э, безударн. а/о)
# D = wide open jaw (а, я)
# E = rounded mid-open (о, ё, ш, ж, ч, щ)
# F = puckered tight round (у, ю)
# G = upper teeth on lower lip (ф, в)
# H = tongue behind upper teeth (л, р)

_VIS_PRIORITY = {"A": 5, "G": 4, "F": 3, "E": 3, "D": 3, "H": 2, "C": 1, "B": 1, "X": 0}
_VOWELS = set("аеёиоуыэюя")
_ROUNDED_VOWELS = set("оёую")


@dataclass(frozen=True)
class LipSyncData:
    fps: int
    visemes: list[str]          # per-frame viseme code ("X", "A".."H")
    mouth_open: np.ndarray      # smooth 60fps normalized jaw openness 0..1
    speech_env: np.ndarray      # smooth asymmetric RMS envelope 0..1 (for soft head nod)
    beat_impulses: np.ndarray   # stressed-syllable impulses 0..1 (min 270ms cooldown)


def _ru_word_to_visemes(word_raw: str) -> list[tuple[str, float]]:
    """Convert Russian word to weighted viseme sequence with basic orthoepy rules."""
    w = "".join(ch for ch in word_raw.lower() if "а" <= ch <= "я" or ch == "ё")
    if not w:
        # Handle digits/Latin acronyms (FP16, BF16, 40 000, 6,5) smoothly
        alnum = "".join(ch for ch in word_raw.lower() if ch.isalnum())
        if not alnum:
            return []
        lat_map = {
            "f": ("G", 1.1), "p": ("A", 1.0), "b": ("A", 1.0), "m": ("A", 1.0),
            "v": ("G", 1.0), "o": ("E", 1.6), "u": ("F", 1.5), "a": ("D", 1.7),
            "e": ("C", 1.4), "i": ("B", 1.4), "l": ("H", 1.0),
        }
        out_lat: list[tuple[str, float]] = []
        for ch in alnum:
            if ch.isdigit():
                out_lat.append(("C", 1.2))
                out_lat.append(("B", 0.9))
            else:
                out_lat.append(lat_map.get(ch, ("B", 0.9)))
        return out_lat

    # Common Russian orthoepy simplifications
    w = w.replace("ться", "ца").replace("тся", "ца")
    if w.endswith("ого"):
        w = w[:-3] + "ово"
    elif w.endswith("его"):
        w = w[:-3] + "ево"
    w = w.replace("чт", "шт").replace("сч", "щ")
    w = w.replace("стн", "сн").replace("здн", "зн").replace("лнц", "нц")

    # Estimate rough vowel stress position (if 'ё' exists, it is stressed; else last-but-one or first)
    vowel_indices = [i for i, c in enumerate(w) if c in _VOWELS]
    if "ё" in w:
        stress_idx = w.index("ё")
    elif len(vowel_indices) == 1:
        stress_idx = vowel_indices[0]
    elif len(vowel_indices) >= 2:
        stress_idx = vowel_indices[-2]
    else:
        stress_idx = -1

    seq: list[tuple[str, float]] = []
    n = len(w)
    for i, ch in enumerate(w):
        if ch in ("ь", "ъ"):
            continue
        nxt = w[i + 1] if i + 1 < n else ""
        if ch in ("п", "б", "м"):
            seq.append(("A", 0.95))
        elif ch in ("ф", "в"):
            seq.append(("G", 0.95))
        elif ch == "а":
            seq.append(("D" if i == stress_idx else "C", 2.0 if i == stress_idx else 1.4))
        elif ch == "я":
            if i == 0 or (i > 0 and w[i - 1] in _VOWELS):
                seq.append(("B", 0.6))
            seq.append(("D" if i == stress_idx else "C", 1.8 if i == stress_idx else 1.3))
        elif ch == "о":
            # Akanie: unstressed 'о' reduces to open/mid 'C', stressed 'о' is rounded 'E'
            seq.append(("E" if i == stress_idx else "C", 2.0 if i == stress_idx else 1.35))
        elif ch == "ё":
            seq.append(("E", 2.1))
        elif ch in ("у", "ю"):
            seq.append(("F", 2.0 if i == stress_idx else 1.45))
        elif ch in ("е", "э"):
            seq.append(("C", 1.65 if i == stress_idx else 1.2))
        elif ch in ("и", "ы", "й"):
            seq.append(("B", 1.55 if i == stress_idx else 1.05))
        elif ch in ("ш", "ж", "ч", "щ"):
            seq.append(("E", 1.0))
        elif ch in ("л", "р"):
            seq.append(("H", 0.95))
        else:
            # Anticipatory lip rounding before rounded vowels о/ё/у/ю
            if nxt in _ROUNDED_VOWELS:
                seq.append(("E" if nxt in ("о", "ё") else "F", 0.75))
            else:
                seq.append(("B", 0.75))

    # Collapse adjacent duplicates
    merged: list[tuple[str, float]] = []
    for v, wt in seq:
        if merged and merged[-1][0] == v:
            merged[-1] = (v, merged[-1][1] + wt * 0.7)
        else:
            merged.append((v, wt))
    return merged


def _read_mono_wav(wav_path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def build_russian_lipsync(
    words: WordTrack,
    wav_path: Path,
    duration: float,
    fps: int = 60,
    lead_sec: float = 0.040,
) -> LipSyncData:
    """Fast (<0.15s) pure-NumPy Russian hybrid lip-sync: Whisper words G2V + WAV RMS/VAD + Rhubarb anti-flapping."""
    total_frames = max(1, int(round(duration * fps)))
    samples, sr = _read_mono_wav(wav_path)

    # 1. Compute 10ms acoustic RMS envelope + normalized speech activity
    hop = max(1, sr // 100)  # 10ms hop
    n_hops = max(1, int(np.ceil(duration * 100.0)))
    rms_10ms = np.zeros(n_hops, dtype=np.float32)
    for h_i in range(n_hops):
        s0 = h_i * hop
        s1 = min(len(samples), s0 + hop * 2)
        if s0 < len(samples) and s1 > s0:
            seg = samples[s0:s1]
            rms_10ms[h_i] = float(np.sqrt(np.mean(seg * seg)))

    p95 = float(np.percentile(rms_10ms, 95)) + 1e-6
    norm_rms = np.clip(rms_10ms / p95, 0.0, 1.35)

    # Hysteresis VAD (avoid cutting soft endings, cut true silence cleanly)
    vad = np.zeros(n_hops, dtype=bool)
    active = False
    for i in range(n_hops):
        v = float(norm_rms[i])
        if not active and v > 0.14:
            active = True
        elif active and v < 0.065:
            active = False
        vad[i] = active

    # 2. Build raw timeline of (start, end, viseme) from WordTrack G2V
    raw_events: list[tuple[float, float, str]] = []
    for tok in words.words:
        vseq = _ru_word_to_visemes(tok.text)
        if not vseq:
            continue
        w_start = max(0.0, tok.start - lead_sec)
        w_end = max(w_start + 0.05, tok.end - lead_sec * 0.5)
        tot_wt = sum(wt for _, wt in vseq)
        cur = w_start
        span = w_end - w_start
        for vis, wt in vseq:
            dur_v = span * (wt / tot_wt)
            raw_events.append((cur, cur + dur_v, vis))
            cur += dur_v

    # 3. Sample at 15 fps (every 4 frames @ 60fps = 66.7ms anti-flapping grid!)
    step_frames = max(1, fps // 15)  # 4 frames @ 60fps
    n_slots = (total_frames + step_frames - 1) // step_frames
    slot_vis: list[str] = ["X"] * n_slots

    ev_idx = 0
    n_ev = len(raw_events)
    for si in range(n_slots):
        t_mid = (si * step_frames + step_frames * 0.5) / float(fps)
        # Check acoustic activity (with slight lead compensation)
        h_idx = min(n_hops - 1, max(0, int((t_mid + lead_sec) * 100.0)))
        is_voiced = bool(vad[h_idx]) or (h_idx > 0 and bool(vad[h_idx - 1]))

        while ev_idx < n_ev and raw_events[ev_idx][1] < t_mid - 0.03:
            ev_idx += 1

        # Pick highest-priority viseme overlapping this 67ms slot
        best_v = "X"
        best_p = -1
        j = ev_idx
        while j < n_ev and raw_events[j][0] <= t_mid + 0.035:
            s0, s1, v = raw_events[j]
            if s1 >= t_mid - 0.03:
                pr = _VIS_PRIORITY.get(v, 0)
                # Prefer closed bilabial 'A' even right before voice onset!
                if is_voiced or v == "A":
                    if pr > best_p:
                        best_p = pr
                        best_v = v
            j += 1
        slot_vis[si] = best_v

    # 4. Rhubarb-inspired pause relaxation & tweening:
    # - pauses < 120ms (1 slot): hold previous shape
    # - pauses 120..340ms (2..5 slots): relax wide D/E -> C for 1 slot then X
    # - abrupt D/E -> X: insert soft closing tween C
    i = 0
    while i < n_slots:
        if slot_vis[i] == "X":
            j = i
            while j < n_slots and slot_vis[j] == "X":
                j += 1
            gap_len = j - i
            prev_v = slot_vis[i - 1] if i > 0 else "X"
            if gap_len == 1 and prev_v != "X":
                slot_vis[i] = prev_v
            elif gap_len >= 2 and prev_v in ("D", "E", "F"):
                slot_vis[i] = "C"  # smooth 1-slot asymmetric close tween
            i = j
        else:
            i += 1

    # Expand 15fps viseme slots to 60fps frame array
    visemes_60: list[str] = []
    for fi in range(total_frames):
        visemes_60.append(slot_vis[min(n_slots - 1, fi // step_frames)])

    # 5. Build 60fps smooth asymmetric speech envelope (attack 35ms / release 180ms) & beat impulses (270ms cooldown)
    t_frames = np.arange(total_frames, dtype=np.float32) / float(fps)
    rms_60 = np.interp(t_frames, np.arange(n_hops, dtype=np.float32) / 100.0, norm_rms).astype(np.float32)

    speech_env = np.zeros(total_frames, dtype=np.float32)
    mouth_open = np.zeros(total_frames, dtype=np.float32)
    beat_impulses = np.zeros(total_frames, dtype=np.float32)

    dt = 1.0 / float(fps)
    a_att = 1.0 - float(np.exp(-dt / 0.035))
    a_rel = 1.0 - float(np.exp(-dt / 0.180))
    m_att = 1.0 - float(np.exp(-dt / 0.020))
    m_rel = 1.0 - float(np.exp(-dt / 0.075))

    env_val = 0.0
    m_val = 0.0
    cooldown = 0
    for fi in range(total_frames):
        x = float(rms_60[fi])
        env_val += (x - env_val) * (a_att if x > env_val else a_rel)
        speech_env[fi] = min(1.0, env_val)

        # Jaw openness target blends acoustic level with viseme openness
        vis_open_map = {"X": 0.0, "A": 0.0, "G": 0.18, "B": 0.25, "H": 0.42, "F": 0.48, "C": 0.56, "E": 0.78, "D": 1.0}
        target_open = vis_open_map.get(visemes_60[fi], 0.0) * (0.45 + 0.55 * min(1.0, x * 1.3))
        m_val += (target_open - m_val) * (m_att if target_open > m_val else m_rel)
        mouth_open[fi] = min(1.0, m_val)

        if cooldown > 0:
            cooldown -= 1
        elif x > 0.55 and (x - env_val) > 0.12:
            beat_impulses[fi] = min(1.0, (x - 0.35) * 1.4)
            cooldown = int(round(0.28 * fps))

    return LipSyncData(
        fps=fps,
        visemes=visemes_60,
        mouth_open=mouth_open,
        speech_env=speech_env,
        beat_impulses=beat_impulses,
    )
