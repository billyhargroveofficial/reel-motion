from __future__ import annotations

import numpy as np


def _upsample_box(arr: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    """Fast smooth bilinear-like upsample using repeat + separable box blur (pure NumPy)."""
    rh = int(np.ceil(target_h / arr.shape[0]))
    rw = int(np.ceil(target_w / arr.shape[1]))
    up = np.repeat(np.repeat(arr, rh, axis=0), rw, axis=1)[:target_h, :target_w]
    # 2-pass small separable smoothing so octaves look like organic paper fibers, not blocks
    if rh >= 4:
        k = min(9, rh | 1)
        pad = k // 2
        c = np.cumsum(np.pad(up, ((pad, pad + 1), (0, 0)), mode="edge"), axis=0)
        up = (c[k:] - c[:-k]) / float(k)
        c = np.cumsum(np.pad(up, ((0, 0), (pad, pad + 1)), mode="edge"), axis=1)
        up = (c[:, k:] - c[:, :-k]) / float(k)
    return up


class PaperStockBank:
    """Precomputed 6-8 fps multi-octave cotton paper texture bank (survives H.264 Shorts compression).

    Produces multiplicative paper grain multipliers centered near 1.0 so ink, vermilion,
    and cobalt soak naturally into paper fibers without darkening the palette.
    """

    def __init__(self, width: int, height: int, variants: int = 8, seed: int = 108) -> None:
        self.width = width
        self.height = height
        self.variants = variants
        rng = np.random.default_rng(seed)

        # Static warm edge vignette + subtle paper tonal cloud (screen-space, does not flicker)
        yy = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
        xx = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
        r2 = xx * xx * 0.85 + yy * yy
        vignette = 1.0 - 0.036 * np.clip((r2 - 0.38) / 1.15, 0.0, 1.0)
        macro_cloud = _upsample_box(rng.normal(0.0, 0.0085, size=(height // 48, width // 48)).astype(np.float32), height, width)

        self._mult_tiles: list[np.ndarray] = []
        for _ in range(variants):
            # Multi-octave organic Munken cotton paper fibers (3px tooth + 10px pulp + laid fiber)
            fine = _upsample_box(rng.normal(0.0, 0.011, size=(height // 3, width // 3)).astype(np.float32), height, width)
            med = _upsample_box(rng.normal(0.0, 0.007, size=(height // 10, width // 10)).astype(np.float32), height, width)
            fiber = _upsample_box(rng.normal(0.0, 0.0055, size=(height // 4, width // 28)).astype(np.float32), height, width)
            specks = (rng.random((height // 3 + 1, width // 3 + 1)) < 0.00028).astype(np.float32) * (-0.07)
            specks = np.repeat(np.repeat(specks, 3, axis=0), 3, axis=1)[:height, :width]

            mult = np.clip(vignette + macro_cloud + fine + med + fiber + specks, 0.84, 1.02)
            # Store as uint8 fixed-point [0..255] where 255 = 1.00 for blazing-fast integer multiply!
            self._mult_tiles.append(np.clip(np.round(mult * 255.0), 0, 255).astype(np.uint16))

    def apply_inplace(self, rgba: np.ndarray, frame_idx: int) -> None:
        """Soak the entire rendered sheet in 7.5 fps tactile cotton paper texture (Multiply)."""
        tile = self._mult_tiles[(frame_idx // 8) % self.variants]
        rgb = rgba[:, :, :3].astype(np.uint16)
        rgb = (rgb * tile[:, :, None] + 127) // 255
        rgba[:, :, :3] = np.minimum(rgb, 255).astype(np.uint8)


class GrainBank:
    """Precomputed 24fps-cadence monochrome film grain bank for dark themes."""

    def __init__(self, width: int, height: int, sigma: float = 2.2, variants: int = 8, seed: int = 42) -> None:
        self.sigma = sigma
        self.variants = variants
        if sigma <= 0.0:
            self._tiles: list[np.ndarray] = []
            return
        rng = np.random.default_rng(seed)
        hw, hh = width // 2, height // 2
        self._tiles = []
        for _ in range(variants):
            g = rng.normal(0.0, sigma, size=(hh, hw)).astype(np.int16)
            g = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)
            self._tiles.append(g)

    def apply_inplace(self, rgba: np.ndarray, frame_idx: int, chroma_shift_px: int = 0) -> None:
        """Apply organic grain + optional transient chromatic aberration on dark beats."""
        if chroma_shift_px > 0:
            s = int(chroma_shift_px)
            r = rgba[:, :, 0].copy()
            b = rgba[:, :, 2].copy()
            rgba[:, s:, 0] = r[:, :-s]
            rgba[:, :-s, 2] = b[:, s:]

        if not self._tiles:
            return
        tile = self._tiles[(frame_idx // 3) % self.variants]
        rgb = rgba[:, :, :3].astype(np.int16)
        rgb += tile[:, :, None]
        np.clip(rgb, 0, 255, out=rgb)
        rgba[:, :, :3] = rgb.astype(np.uint8)
