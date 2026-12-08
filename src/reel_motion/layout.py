from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import skia

PROFILES_DIR = Path(__file__).resolve().parents[2] / "profiles"


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self) -> float:
        return self.x + self.w

    @property
    def y2(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w * 0.5

    @property
    def cy(self) -> float:
        return self.y + self.h * 0.5

    def intersects(self, other: "Rect", margin: float = 0.0) -> bool:
        return not (
            self.x2 + margin <= other.x
            or other.x2 + margin <= self.x
            or self.y2 + margin <= other.y
            or other.y2 + margin <= self.y
        )

    def to_skia(self) -> skia.Rect:
        return skia.Rect.MakeXYWH(self.x, self.y, self.w, self.h)


@dataclass(frozen=True)
class SafeProfile:
    profile_id: str
    device: str
    width: int
    height: int
    fps: int
    safe_content: Rect
    slots: dict[str, Rect]
    ui_overlays: list[dict]

    @classmethod
    def load(cls, name: str = "pixel9proxl_shorts_v1") -> "SafeProfile":
        path = PROFILES_DIR / f"{name}.json"
        if not path.exists():
            path = Path(name)
        data = json.loads(path.read_text(encoding="utf-8"))
        sc = data["safe_content"]
        safe_rect = Rect(sc["x_min"], sc["y_min"], sc["x_max"] - sc["x_min"], sc["y_max"] - sc["y_min"])
        slots = {k: Rect(v["x"], v["y"], v["w"], v["h"]) for k, v in data["slots"].items()}
        return cls(
            profile_id=data["profile_id"],
            device=data["device"],
            width=int(data["master_px"][0]),
            height=int(data["master_px"][1]),
            fps=int(data["fps"]),
            safe_content=safe_rect,
            slots=slots,
            ui_overlays=data["ui_overlays_pixel"],
        )


@dataclass
class LayoutViolation:
    frame: int
    slot: str
    kind: str
    message: str


class LayoutChecker:
    """Deterministic per-frame Safe Frame & slot collision checker."""

    def __init__(self, profile: SafeProfile) -> None:
        self.profile = profile
        self.violations: list[LayoutViolation] = []

    def check_frame(self, frame: int, boxes: list[tuple[str, Rect]]) -> None:
        sc = self.profile.safe_content
        # 1. Safe-frame bounds check
        for name, r in boxes:
            if r.w <= 0 or r.h <= 0:
                continue
            if r.x < sc.x - 2 or r.x2 > sc.x2 + 2 or r.y < sc.y - 25 or r.y2 > sc.y2 + 2:
                self.violations.append(
                    LayoutViolation(
                        frame=frame,
                        slot=name,
                        kind="E_SAFE_FRAME",
                        message=(
                            f"frame={frame} slot={name} box=({r.x:.0f},{r.y:.0f}..{r.x2:.0f},{r.y2:.0f}) "
                            f"exceeds safe=({sc.x:.0f},{sc.y:.0f}..{sc.x2:.0f},{sc.y2:.0f})"
                        ),
                    )
                )
        # 2. Pairwise slot overlap check
        for i in range(len(boxes)):
            n1, r1 = boxes[i]
            for j in range(i + 1, len(boxes)):
                n2, r2 = boxes[j]
                if r1.intersects(r2, margin=-1.0):
                    self.violations.append(
                        LayoutViolation(
                            frame=frame,
                            slot=f"{n1}×{n2}",
                            kind="E_COLLISION",
                            message=f"frame={frame} overlap between {n1} and {n2}",
                        )
                    )


def draw_shorts_ui_overlay(canvas: skia.Canvas, profile: SafeProfile) -> None:
    """Render translucent Pixel 9 Pro XL YouTube Shorts UI overlay for QA verification."""
    kind_colors = {
        "chrome": skia.ColorSetARGB(120, 255, 196, 0),
        "crop": skia.ColorSetARGB(95, 0, 220, 120),
        "buttons": skia.ColorSetARGB(135, 255, 60, 130),
        "scrim": skia.ColorSetARGB(75, 50, 140, 255),
        "meta": skia.ColorSetARGB(135, 40, 110, 255),
    }
    label_font = skia.Font(skia.Typeface("Helvetica"), 20)
    label_paint = skia.Paint(Color=skia.ColorWHITE, AntiAlias=True)

    for ov in profile.ui_overlays:
        x1, y1, x2, y2 = ov["rect"]
        paint = skia.Paint(Color=kind_colors.get(ov["kind"], skia.ColorSetARGB(100, 255, 0, 0)))
        canvas.drawRect(skia.Rect.MakeLTRB(x1, y1, x2, y2), paint)
        canvas.drawString(ov["name"].upper(), x1 + 12, y1 + 28, label_font, label_paint)

    # Draw safe content border
    sc = profile.safe_content
    border = skia.Paint(
        Color=skia.ColorSetARGB(220, 70, 255, 130),
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=3.0,
        AntiAlias=True,
    )
    canvas.drawRect(sc.to_skia(), border)
    canvas.drawString(
        f"SAFE CONTENT ({int(sc.x)}..{int(sc.x2)} x {int(sc.y)}..{int(sc.y2)})",
        sc.x + 8,
        sc.y - 8,
        label_font,
        skia.Paint(Color=skia.ColorSetARGB(255, 70, 255, 130), AntiAlias=True),
    )
