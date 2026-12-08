from __future__ import annotations

import numpy as np


class GrainBank:
    """Precomputed 24fps-cadence monochrome film grain bank for fast, organic texture."""

    def __init__(self, width: int, height: int, sigma: float = 2.2, variants: int = 8, seed: int = 42) -> None:
        self.sigma = sigma
        self.variants = variants
        if sigma <= 0.0:
            self._tiles: list[np.ndarray] = []
            return
        rng = np.random.default_rng(seed)
        # Generate half-res grain and upsample 2x for organic filmic grain size (not digital pixel snow)
        hw, hh = width // 2, height // 2
        self._tiles = []
        for _ in range(variants):
            g = rng.normal(0.0, sigma, size=(hh, hw)).astype(np.int16)
            g = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)
            self._tiles.append(g)

    def apply_inplace(self, rgba: np.ndarray, frame_idx: int, chroma_shift_px: int = 0) -> None:
        """Apply organic grain + optional transient chromatic aberration on fast beats."""
        if chroma_shift_px > 0:
            s = int(chroma_shift_px)
            # Subtle horizontal RGB split on R and B channels (leave G anchored)
            r = rgba[:, :, 0].copy()
            b = rgba[:, :, 2].copy()
            rgba[:, s:, 0] = r[:, :-s]
            rgba[:, :-s, 2] = b[:, s:]

        if not self._tiles:
            return
        # Update grain at ~20-24Hz cadence (every 3 frames at 60fps) for genuine cinema texture
        tile = self._tiles[(frame_idx // 3) % self.variants]
        rgb = rgba[:, :, :3].astype(np.int16)
        rgb += tile[:, :, None]
        np.clip(rgb, 0, 255, out=rgb)
        rgba[:, :, :3] = rgb.astype(np.uint8)
