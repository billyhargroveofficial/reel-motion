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

    def inset(self, pad_x: float, pad_y: float | None = None) -> "Rect":
        py = pad_x if pad_y is None else pad_y
        return Rect(self.x + pad_x, self.y + py, max(0.0, self.w - 2.0 * pad_x), max(0.0, self.h - 2.0 * py))

    def intersects(self, other: "Rect", margin: float = 0.0) -> bool:
        return not (
            self.x2 + margin <= other.x
            or other.x2 + margin <= self.x
            or self.y2 + margin <= other.y
            or other.y2 + margin <= self.y
        )

    def overflow_margins(self, other: "Rect", pad: float = 0.0) -> dict[str, float]:
        """Return positive overflow amounts `{edge: px}` where `other` exits `self.inset(pad)`."""
        inner = self.inset(pad)
        over: dict[str, float] = {}
        left = inner.x - other.x
        right = other.x2 - inner.x2
        top = inner.y - other.y
        bottom = other.y2 - inner.y2
        if left > 0.0:
            over["left"] = left
        if right > 0.0:
            over["right"] = right
        if top > 0.0:
            over["top"] = top
        if bottom > 0.0:
            over["bottom"] = bottom
        return over

    def contains(self, other: "Rect", pad: float = 0.0, tol: float = 1.0) -> bool:
        """Return True if `other` fits completely within `self.inset(pad)` up to `tol` px."""
        return all(v <= tol for v in self.overflow_margins(other, pad=pad).values())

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


def _is_ancestor(ancestor: str, candidate: str) -> bool:
    return candidate.startswith(ancestor + "/")


def _closest_present_parent(name: str, active_names: set[str]) -> str | None:
    if "/" not in name:
        return None
    parts = name.split("/")
    for k in range(len(parts) - 1, 0, -1):
        prefix = "/".join(parts[:k])
        if prefix in active_names:
            return prefix
    return None


class LayoutChecker:
    """Deterministic per-frame Safe Frame, nested container overflow, collision & glyph QA checker.

    Supports hierarchical slot naming inside `check_frame`:
      e.g. `("card", card_rect)`, `("card/title", title_rect)`, `("card/formula", eq_rect)`
    Automatically verifies that every child stays inside its parent (`E_OVERFLOW` -> `clip_warnings`)
    and that sibling children inside a card never overlap (`E_INNER_COLLISION`), without false
    parent-vs-child collision errors.
    """

    def __init__(self, profile: SafeProfile) -> None:
        self.profile = profile
        self.violations: list[LayoutViolation] = []
        self.clip_warnings: list[LayoutViolation] = []
        self.missing_glyph_warnings: list[LayoutViolation] = []

    def check_contained(
        self,
        frame: int,
        parent_name: str,
        parent_rect: Rect,
        child_name: str,
        child_rect: Rect,
        pad: float = 0.0,
        tol: float = 1.0,
    ) -> bool:
        """Verify that `child_rect` stays strictly inside `parent_rect.inset(pad)`.

        Records an `E_OVERFLOW` violation in both `self.violations` and `self.clip_warnings` on breach.
        """
        if parent_rect.w <= 0 or parent_rect.h <= 0 or child_rect.w <= 0 or child_rect.h <= 0:
            return True
        over = {k: v for k, v in parent_rect.overflow_margins(child_rect, pad=pad).items() if v > tol}
        if not over:
            return True
        over_str = ", ".join(f"{k}=+{v:.1f}px" for k, v in over.items())
        v = LayoutViolation(
            frame=frame,
            slot=f"{parent_name}>{child_name}",
            kind="E_OVERFLOW",
            message=(
                f"frame={frame} child={child_name} overflows container={parent_name} "
                f"(pad={pad:.0f}px): {over_str} "
                f"[child=({child_rect.x:.0f},{child_rect.y:.0f}..{child_rect.x2:.0f},{child_rect.y2:.0f}) "
                f"parent=({parent_rect.x:.0f},{parent_rect.y:.0f}..{parent_rect.x2:.0f},{parent_rect.y2:.0f})]"
            ),
        )
        self.violations.append(v)
        self.clip_warnings.append(v)
        return False

    def check_children_no_overlap(
        self,
        frame: int,
        parent_name: str,
        children: list[tuple[str, Rect]],
        margin: float = -1.0,
    ) -> bool:
        """Verify that sibling child elements inside a container do not overlap each other."""
        active = [(n, r) for n, r in children if r.w > 0 and r.h > 0]
        ok = True
        for i in range(len(active)):
            n1, r1 = active[i]
            for j in range(i + 1, len(active)):
                n2, r2 = active[j]
                if r1.intersects(r2, margin=margin):
                    ok = False
                    self.violations.append(
                        LayoutViolation(
                            frame=frame,
                            slot=f"{parent_name}:{n1}×{n2}",
                            kind="E_INNER_COLLISION",
                            message=f"frame={frame} inner overlap inside {parent_name} between {n1} and {n2}",
                        )
                    )
        return ok

    def record_clip_warning(self, frame: int, slot: str, message: str) -> None:
        """Record an explicit clipping/overflow QA warning."""
        v = LayoutViolation(frame=frame, slot=slot, kind="E_CLIP", message=message)
        self.violations.append(v)
        self.clip_warnings.append(v)

    def record_missing_glyph(self, frame: int, char: str, detail: str, count: int = 1) -> None:
        """Record an unresolved `.notdef` glyph QA warning."""
        v = LayoutViolation(
            frame=frame,
            slot=f"glyph:{char!r}",
            kind="E_MISSING_GLYPH",
            message=f"missing glyph {char!r} (U+{ord(char):04X}, hits={count}): {detail}",
        )
        self.violations.append(v)
        self.missing_glyph_warnings.append(v)

    def check_frame(
        self,
        frame: int,
        boxes: list[tuple[str, Rect]],
        inner_pad: float = 0.0,
        contained_pairs: list[tuple[str, Rect, str, Rect, float]] | None = None,
    ) -> None:
        sc = self.profile.safe_content
        active = [(name, r) for name, r in boxes if r.w > 0 and r.h > 0]
        by_name: dict[str, Rect] = {name: r for name, r in active}
        active_names = set(by_name.keys())

        # 1. Safe-frame bounds check + automatic hierarchical `"parent/child"` containment check
        parent_of: dict[str, str | None] = {}
        for name, r in active:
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
            p_name = _closest_present_parent(name, active_names)
            parent_of[name] = p_name
            if p_name is not None:
                self.check_contained(frame, p_name, by_name[p_name], name, r, pad=inner_pad)

        # 2. Explicit container-child checks (if provided)
        if contained_pairs:
            for p_name, p_rect, c_name, c_rect, pad in contained_pairs:
                self.check_contained(frame, p_name, p_rect, c_name, c_rect, pad=pad)

        # 3. Pairwise overlap check (skipping ancestor-descendant pairs, classifying sibling overlaps)
        for i in range(len(active)):
            n1, r1 = active[i]
            for j in range(i + 1, len(active)):
                n2, r2 = active[j]
                if _is_ancestor(n1, n2) or _is_ancestor(n2, n1):
                    continue
                if r1.intersects(r2, margin=-1.0):
                    p1, p2 = parent_of.get(n1), parent_of.get(n2)
                    if p1 is not None and p1 == p2:
                        self.violations.append(
                            LayoutViolation(
                                frame=frame,
                                slot=f"{n1}×{n2}",
                                kind="E_INNER_COLLISION",
                                message=f"frame={frame} inner overlap inside {p1} between {n1} and {n2}",
                            )
                        )
                    else:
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
