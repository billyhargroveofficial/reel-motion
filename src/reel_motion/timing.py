from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WordToken:
    index: int
    text: str
    norm: str
    start: float
    end: float


@dataclass(frozen=True)
class CaptionChunk:
    words: list[WordToken]
    start: float
    end: float


_PUNCT_RE = re.compile(r"[^\wа-яА-ЯёЁ0-9+-]+", re.UNICODE)
_HANGING_RU = {
    "в", "во", "на", "и", "а", "но", "к", "ко", "с", "со", "у", "о", "об",
    "от", "до", "по", "за", "из", "для", "при", "как", "что", "или", "не",
    "ни", "бы", "же", "ли", "то", "да", "про", "без", "над", "под", "через",
}


def normalize_word(w: str) -> str:
    return _PUNCT_RE.sub("", w.lower().replace("ё", "е")).strip()


class WordTrack:
    def __init__(self, words: list[WordToken], duration: float) -> None:
        self.words = words
        self.duration = duration

    @classmethod
    def from_scene_words(
        cls,
        raw_words: list[dict],
        duration: float | None = None,
        offset: float = 0.0,
    ) -> "WordTrack":
        tokens: list[WordToken] = []
        for idx, item in enumerate(raw_words):
            text = str(item["word"]).strip()
            if not text:
                continue
            s = max(0.0, float(item["start"]) + offset)
            e = max(s + 0.04, float(item["end"]) + offset)
            tokens.append(WordToken(index=idx, text=text, norm=normalize_word(text), start=s, end=e))
        total = duration if duration is not None else (tokens[-1].end + 0.4 if tokens else 1.0)
        return cls(tokens, total)

    @classmethod
    def from_json_file(cls, path: str | Path, scene_index: int | None = None, duration: float | None = None) -> "WordTrack":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if scene_index is not None:
            raw = data[scene_index]
        elif isinstance(data, dict) and "words" in data:
            raw = data["words"]
        else:
            raw = data
        return cls.from_scene_words(raw, duration=duration)

    def find(self, needle: str, occurrence: int = 1, edge: str = "start") -> float:
        """Find exact or prefix word/phrase match in normalized Russian transcript."""
        parts = [normalize_word(p) for p in needle.split() if normalize_word(p)]
        if not parts:
            raise ValueError(f"Empty cue needle: {needle!r}")
        hits: list[tuple[float, float]] = []
        n = len(parts)
        for i in range(len(self.words) - n + 1):
            ok = True
            for j, p in enumerate(parts):
                wn = self.words[i + j].norm
                if not (wn == p or (len(p) >= 4 and wn.startswith(p))):
                    ok = False
                    break
            if ok:
                hits.append((self.words[i].start, self.words[i + n - 1].end))
        if len(hits) < occurrence:
            sample = " ".join(w.text for w in self.words)
            raise KeyError(
                f"Cue {needle!r} (occ={occurrence}) not found (found {len(hits)}). Transcript: {sample}"
            )
        s, e = hits[occurrence - 1]
        return s if edge == "start" else e

    def build_caption_chunks(
        self,
        max_words: int = 3,
        max_chars: int = 24,
        max_gap: float = 0.45,
        min_dur: float = 0.58,
    ) -> list[CaptionChunk]:
        """Group words into crisp 2-4 word editorial caption chunks without orphan Russian prepositions."""
        chunks: list[CaptionChunk] = []
        buf: list[WordToken] = []
        for idx_w, tok in enumerate(self.words):
            if buf:
                gap = tok.start - buf[-1].end
                cur_chars = sum(len(x.text) for x in buf) + len(buf)
                ends_sentence = buf[-1].text.endswith((".", "!", "?", ":", ";", "—"))
                last_is_hanging = buf[-1].norm in _HANGING_RU and not ends_sentence
                # Allow 1 extra word rather than stranding a preposition at end of chunk
                limit_words = max_words + (1 if last_is_hanging else 0)
                limit_chars = max_chars + (7 if last_is_hanging else 0)
                if (
                    len(buf) >= limit_words
                    or cur_chars + len(tok.text) > limit_chars
                    or gap > max_gap
                    or ends_sentence
                ):
                    chunks.append(CaptionChunk(words=buf, start=buf[0].start, end=buf[-1].end))
                    buf = []
            buf.append(tok)
        if buf:
            chunks.append(CaptionChunk(words=buf, start=buf[0].start, end=buf[-1].end))

        # Pull orphan trailing Russian preposition forward into the next chunk when possible
        balanced: list[CaptionChunk] = []
        i = 0
        while i < len(chunks):
            ch = chunks[i]
            if (
                i + 1 < len(chunks)
                and len(ch.words) >= 2
                and ch.words[-1].norm in _HANGING_RU
                and not ch.words[-1].text.endswith((".", "!", "?", ":", ";", "—"))
                and (chunks[i + 1].start - ch.words[-1].end) < 0.35
                and len(chunks[i + 1].words) <= max_words
            ):
                moved = ch.words[-1]
                left_words = ch.words[:-1]
                balanced.append(CaptionChunk(words=left_words, start=left_words[0].start, end=left_words[-1].end))
                nxt = chunks[i + 1]
                new_nxt_words = [moved] + nxt.words
                chunks[i + 1] = CaptionChunk(words=new_nxt_words, start=moved.start, end=nxt.end)
            else:
                balanced.append(ch)
            i += 1

        # Extend chunk end gently to bridge micro-gaps and meet minimum comfortable hold
        smoothed: list[CaptionChunk] = []
        for i, ch in enumerate(balanced):
            end = max(ch.end + 0.14, ch.start + min_dur)
            if i + 1 < len(balanced):
                end = min(end, balanced[i + 1].start - 0.02)
            smoothed.append(CaptionChunk(words=ch.words, start=ch.start, end=max(ch.end, end)))
        return smoothed
