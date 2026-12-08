# reel-motion

Агентный фреймворк для генерации вертикальных editorial motion-роликов (`1080×1920 @ 60fps`) в эстетике **«Бумага и чернила» (`paper-ink` / Swiss Editorial)**.

## Стек

- **Python 3.12 + Skia (`skia-python`)** — векторный рендер с субпиксельной типографикой и пружинной физикой (`easing.py`)
- **Typst (`STIX Two Math`)** — математическая вёрстка формул и степеней с RAM/disk-кэшированием (`math_typst.py`)
- **NumPy + FFmpeg** — тонкий бумажный шум (`postprocess.py`), процедурный 48 кГц саунд-дизайн и громкость `-14.5 LUFS` (`sfx.py`), экспорт BT.709 `libx264` (`renderer.py`)
- **Pixel 9 Pro XL Safe Frame** — откалиброванная геометрия безопасной зоны YouTube Shorts (`profiles/pixel9proxl_shorts_v1.json`) и автоматическая проверка наложений (`layout.py`)

## Основная тема

- `paper-ink` — тёплая бумага (`#F3EBDD`), чернила (`#1D1B18`), киноварь (`#C23822`), кобальт (`#1B4FD8`), сосновый зелёный (`#2C6E58`)

## Быстрый старт

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e .
.venv/bin/python examples/series_fp_bf16.py
```
