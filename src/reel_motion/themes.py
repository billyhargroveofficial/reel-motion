from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"


@dataclass(frozen=True)
class Theme:
    name: str
    display_name: str
    is_dark: bool
    # Core colors (RGB hex)
    bg: str
    bg_alt: str
    surface: str
    surface_border: str
    grid: str
    ink: str
    ink_muted: str
    accent: str          # Primary highlight (orange / vermilion / lime)
    accent_2: str        # Secondary highlight (mint / cobalt / cyan)
    accent_3: str        # Tertiary (sign / neutral badge)
    danger: str          # Overflow / error
    # Fonts (filenames inside assets/fonts)
    font_display: str
    font_display_italic: str
    font_body: str
    font_mono: str
    font_mono_bold: str
    font_math_family: str
    # Texture & Postprocess
    grain_sigma: float
    grid_step_px: int
    corner_radius: float
    bloom_strength: float

    def font_path(self, filename: str) -> Path:
        p = ASSETS_DIR / filename
        if not p.exists():
            raise FileNotFoundError(f"Font asset missing: {p}")
        return p


THEMES: dict[str, Theme] = {
    "instrument-panel": Theme(
        name="instrument-panel",
        display_name="Приборная панель (Teenage Engineering / Tech Lab)",
        is_dark=True,
        bg="#1F211E",
        bg_alt="#262925",
        surface="#2C302B",
        surface_border="#454A43",
        grid="#2D312C",
        ink="#F2EDDF",
        ink_muted="#9B9A90",
        accent="#FF7A38",       # Signal Teenage Engineering Orange
        accent_2="#6FE3B5",     # Crisp oscilloscope mint
        accent_3="#7DA6FF",     # Sign bit blue
        danger="#FF3B30",       # Hard instrument red
        font_display="RobotoCondensed-Variable.ttf",
        font_display_italic="Literata-Italic-Variable.ttf",
        font_body="GolosText-Variable.ttf",
        font_mono="IBMPlexMono-Medium.ttf",
        font_mono_bold="IBMPlexMono-Bold.ttf",
        font_math_family="STIX Two Math",
        grain_sigma=1.35,
        grid_step_px=48,
        corner_radius=6.0,
        bloom_strength=0.14,
    ),
    "paper-ink": Theme(
        name="paper-ink",
        display_name="Бумага и чернила (Swiss Editorial)",
        is_dark=False,
        bg="#F5EFE4",           # Archival warm cotton stock
        bg_alt="#EFE7D8",
        surface="#FAF6EE",
        surface_border="#CFC4B0",
        grid="#E3D9C7",
        ink="#161513",          # Deep print soot
        ink_muted="#6B645A",
        accent="#C43622",       # Swiss Vermilion / Киноварь
        accent_2="#1A4BD6",     # Editorial Cobalt
        accent_3="#236B53",     # Deep editorial pine
        danger="#C91F1F",       # Hard editorial red
        font_display="InterTight-SemiBold.ttf",
        font_display_italic="Spectral-SemiBoldItalic.ttf",
        font_body="Onest-SemiBold.ttf",
        font_mono="MartianMono-CondMedium.ttf",
        font_mono_bold="MartianMono-CondBold.ttf",
        font_math_family="STIX Two Math",
        grain_sigma=1.8,
        grid_step_px=54,
        corner_radius=0.0,      # Sharp Swiss print geometry (no SaaS rounded cards)
        bloom_strength=0.0,
    ),
    "dark-geometry": Theme(
        name="dark-geometry",
        display_name="Тёмная геометрия (Dark Minimal Data-Viz)",
        is_dark=True,
        bg="#121417",
        bg_alt="#181B20",
        surface="#1D2127",
        surface_border="#323842",
        grid="#1F242C",
        ink="#ECEDE7",
        ink_muted="#8A919C",
        accent="#C1F65B",       # Electric Lime
        accent_2="#58D5FF",     # Ice Cyan
        accent_3="#B892FF",     # Violet
        danger="#FF4D5A",
        font_display="Onest-Variable.ttf",
        font_display_italic="Literata-Italic-Variable.ttf",
        font_body="Onest-Variable.ttf",
        font_mono="IBMPlexMono-Medium.ttf",
        font_mono_bold="IBMPlexMono-Bold.ttf",
        font_math_family="STIX Two Math",
        grain_sigma=2.0,
        grid_step_px=54,
        corner_radius=6.0,
        bloom_strength=0.16,
    ),
}


def get_theme(name: str) -> Theme:
    if name not in THEMES:
        raise KeyError(f"Unknown theme {name!r}. Available: {list(THEMES)}")
    return THEMES[name]


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = max(0, min(255, int(round(alpha * 255))))
    return (r, g, b, a)
