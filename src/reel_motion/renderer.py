from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import skia

from .components import get_missing_glyph_details, get_missing_glyphs, reset_missing_glyphs
from .layout import LayoutChecker, Rect, SafeProfile, draw_shorts_ui_overlay
from .math_typst import get_typst_auto_expand_events, reset_typst_auto_expand_events
from .postprocess import GrainBank, PaperStockBank
from .themes import Theme

FrameDrawFn = Callable[[skia.Canvas, float, int], tuple[list[tuple[str, Rect]], int]]
# Returns (active_boxes_for_layout_qa, chroma_shift_px)


@dataclass
class RenderReport:
    video_path: Path
    proof_clean_path: Path
    proof_safezone_path: Path
    frames: int
    fps: int
    duration_sec: float
    render_wall_sec: float
    violations_count: int
    sample_violations: list[str]
    clip_warnings_count: int = 0
    sample_clip_warnings: list[str] = field(default_factory=list)
    missing_glyphs_count: int = 0
    missing_glyphs: dict[str, int] = field(default_factory=dict)
    missing_glyph_warnings: list[str] = field(default_factory=list)
    typst_auto_expand_count: int = 0


def _save_contact_sheet(frames_rgba: list[tuple[str, np.ndarray]], out_jpg: Path, cols: int = 4) -> None:
    if not frames_rgba:
        return
    rows = (len(frames_rgba) + cols - 1) // cols
    tw, th = 360, 640
    pad = 14
    sheet_w = cols * tw + (cols + 1) * pad
    sheet_h = rows * th + (rows + 1) * pad
    surf = skia.Surface(sheet_w, sheet_h)
    canvas = surf.getCanvas()
    canvas.clear(skia.ColorSetRGB(16, 16, 18))

    lbl_font = skia.Font(skia.Typeface("Helvetica"), 20)
    lbl_bg = skia.Paint(Color=skia.ColorSetARGB(195, 10, 10, 12))
    lbl_fg = skia.Paint(Color=skia.ColorWHITE, AntiAlias=True)
    sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)

    for idx, (tag, arr) in enumerate(frames_rgba):
        r, c = divmod(idx, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + pad)
        img = skia.Image.fromarray(np.ascontiguousarray(arr), colorType=skia.kRGBA_8888_ColorType)
        canvas.drawImageRect(img, skia.Rect.MakeXYWH(x, y, tw, th), sampling)
        canvas.drawRect(skia.Rect.MakeXYWH(x, y, tw, 30), lbl_bg)
        canvas.drawString(tag, x + 8, y + 22, lbl_font, lbl_fg)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    surf.makeImageSnapshot().save(str(out_jpg), skia.kJPEG, 90)


def render_short(
    draw_frame: FrameDrawFn,
    theme: Theme,
    profile: SafeProfile,
    duration_sec: float,
    audio_wav: Path,
    out_dir: Path,
    stem: str,
    proof_times: list[float] | None = None,
    checker: LayoutChecker | None = None,
    inner_pad: float = 0.0,
) -> RenderReport:
    """Render 1080x1920 @ 60fps MP4 via Skia -> FFmpeg pipe + clean & Safe-Zone QA sheets."""
    t_wall0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h, fps = profile.width, profile.height, profile.fps
    total_frames = int(round(duration_sec * fps))

    video_path = out_dir / f"{stem}.mp4"
    proof_clean_path = out_dir / f"{stem}_proof_clean.jpg"
    proof_safezone_path = out_dir / f"{stem}_proof_safezone.jpg"

    if proof_times is None:
        proof_times = [duration_sec * p for p in (0.04, 0.16, 0.30, 0.44, 0.56, 0.70, 0.84, 0.95)]
    proof_frame_map = {min(total_frames - 1, max(0, int(round(pt * fps)))): pt for pt in proof_times}

    paper_bank = PaperStockBank(w, h) if not theme.is_dark else None
    grain = GrainBank(w, h, sigma=theme.grain_sigma) if theme.is_dark else None
    checker = checker if checker is not None else LayoutChecker(profile)
    reset_missing_glyphs()
    reset_typst_auto_expand_events()

    # Pre-allocate persistent Skia raster buffer (zero per-frame alloc!)
    buf = np.zeros((h, w, 4), dtype=np.uint8)
    info = skia.ImageInfo.Make(w, h, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
    surface = skia.Surface.MakeRasterDirect(info, buf)
    canvas = surface.getCanvas()

    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-i",
        str(audio_wav),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-maxrate",
        "12M",
        "-bufsize",
        "24M",
        "-pix_fmt",
        "yuv420p",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(video_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    clean_snaps: list[tuple[str, np.ndarray]] = []
    safe_snaps: list[tuple[str, np.ndarray]] = []

    try:
        for fi in range(total_frames):
            t = fi / float(fps)
            boxes, chroma_px = draw_frame(canvas, t, fi)
            checker.check_frame(fi, boxes, inner_pad=inner_pad)
            surface.flushAndSubmit()

            if paper_bank is not None:
                paper_bank.apply_inplace(buf, fi)
            elif grain is not None:
                grain.apply_inplace(buf, fi, chroma_shift_px=chroma_px)
            proc.stdin.write(buf.tobytes())

            if fi in proof_frame_map:
                tag = f"t={t:.2f}s (f={fi})"
                clean_snaps.append((tag, buf.copy()))
                # Render Pixel 9 Pro XL Shorts UI mask on top for QA sheet
                overlay_buf = buf.copy()
                ov_surf = skia.Surface.MakeRasterDirect(info, overlay_buf)
                draw_shorts_ui_overlay(ov_surf.getCanvas(), profile)
                ov_surf.flushAndSubmit()
                safe_snaps.append((tag, overlay_buf))
    finally:
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg video encode failed (rc={rc}):\n{stderr}")

    _save_contact_sheet(clean_snaps, proof_clean_path, cols=4)
    _save_contact_sheet(safe_snaps, proof_safezone_path, cols=4)

    missing_map = get_missing_glyphs()
    missing_details = get_missing_glyph_details()
    for ch, count in missing_map.items():
        checker.record_missing_glyph(-1, ch, missing_details.get(ch, ""), count=count)
    typst_expands = get_typst_auto_expand_events()

    wall = time.perf_counter() - t_wall0
    return RenderReport(
        video_path=video_path,
        proof_clean_path=proof_clean_path,
        proof_safezone_path=proof_safezone_path,
        frames=total_frames,
        fps=fps,
        duration_sec=duration_sec,
        render_wall_sec=wall,
        violations_count=len(checker.violations),
        sample_violations=[v.message for v in checker.violations[:8]],
        clip_warnings_count=len(checker.clip_warnings),
        sample_clip_warnings=[v.message for v in checker.clip_warnings[:8]],
        missing_glyphs_count=sum(missing_map.values()),
        missing_glyphs=missing_map,
        missing_glyph_warnings=[v.message for v in checker.missing_glyph_warnings[:8]],
        typst_auto_expand_count=len(typst_expands),
    )
