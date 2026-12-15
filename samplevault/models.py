"""Yapıştırılan JSON'un modeli, doğrulaması ve isimlendirme kuralları."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import config

AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".aiff", ".aif", ".wma", ".webm"}
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean(text: str) -> str:
    """Dosya adı için güvenli (Windows dahil) metin."""
    s = _BAD_CHARS.sub("", str(text))
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    return s


def folder_name(text: str) -> str:
    """'Jazz Fusion' -> 'Jazz_Fusion'."""
    return re.sub(r"[^\w\-]+", "_", clean(text), flags=re.UNICODE).strip("_")


# Klasörler için ana türler (alt tür tabloda yazıldığı gibi kalır)
_BROAD = [
    ("Jazz", ("jazz",)),
    ("Rock", ("rock", "punk", "metal", "new wave", "krautrock", "grunge", "shoegaze")),
    ("Hip Hop", ("hip hop", "hip-hop", "hiphop", "rap", "lo-fi", "lofi", "trap")),
    ("Funk & Soul", ("funk", "soul", "disco", "boogie", "r&b", "rnb", "gospel", "motown")),
    ("Pop", ("pop",)),
    ("Electronic", ("electronic", "techno", "house", "ambient", "synth", "idm", "trance", "dnb", "drum and bass")),
    ("Latin", ("bossa", "samba", "mpb", "latin", "salsa", "tropic", "cumbia")),
    ("Reggae", ("reggae", "dub", "ska", "dancehall")),
    ("Blues", ("blues",)),
    ("Folk & World", ("folk", "country", "world", "afro", "traditional", "enka", "min'yo")),
    ("Classical", ("classical", "orchestral", "baroque", "opera", "piano")),
    ("Soundtrack", ("soundtrack", "score", "library", "ost", "film")),
]


def broad_genre(genre: str) -> str:
    low = genre.lower()
    for name, keys in _BROAD:
        if any(k in low for k in keys):
            return name
    return genre.strip().title()


def parse_time(value) -> float:
    """83 | 83.5 | '1:23' | '01:23.5' | '1:02:03' -> saniye."""
    if isinstance(value, bool):
        raise ValueError(f"Geçersiz zaman: {value!r}")
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError(f"Negatif zaman: {value}")
        return float(value)
    text = str(value).strip().replace(",", ".")
    if not text:
        raise ValueError("Boş zaman değeri")
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        raise ValueError(f"Geçersiz zaman: {value!r}") from None
    if len(parts) > 3 or any(p < 0 for p in parts):
        raise ValueError(f"Geçersiz zaman: {value!r}")
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + p
    return seconds


def fmt_time(seconds: float, sep: str = ":", frac_sep: str = ".") -> str:
    """24 -> '00:24'; 24.5 -> '00:24.5'; 3725 -> '1:02:05' (sep ile ayarlanır)."""
    whole = int(seconds)
    frac = round(seconds - whole, 3)
    if frac >= 1:
        whole, frac = whole + 1, 0
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    out = f"{h}{sep}{m:02d}{sep}{s:02d}" if h else f"{m:02d}{sep}{s:02d}"
    if frac:
        out += frac_sep + f"{frac:.3f}".split(".")[1].rstrip("0")
    return out


@dataclass
class Sample:
    artist: str
    title: str
    year: int
    genre: str
    section: str
    start: float
    end: float
    vibe: str = ""
    country: str = ""
    url: str = ""
    bpm: int | None = None
    key: str = ""
    src_cache: str = ""  # Kesim Stüdyosu'nda önceden indirilmiş kaynak dosya (varsa tekrar indirilmez)
    source_note: str = ""  # "kaynak: Opus 48 kHz · YouTube" (şarkı satırında gösterilir)

    REQUIRED = ("artist", "title", "year", "genre", "section", "start", "end")

    @classmethod
    def from_dict(cls, data: dict) -> "Sample":
        if not isinstance(data, dict):
            raise ValueError("Her örnek bir JSON nesnesi olmalı.")
        d = {str(k).strip().lower(): v for k, v in data.items()}
        has_url = bool(str(d.get("url") or "").strip())
        required = ("genre", "start", "end") if has_url else cls.REQUIRED
        missing = [k for k in required if d.get(k) in (None, "")]
        if missing:
            raise ValueError("Eksik alan(lar): " + ", ".join(missing))
        try:
            year = int(d.get("year") or 0)
        except (TypeError, ValueError):
            raise ValueError(f"Geçersiz yıl: {d['year']!r}") from None
        start, end = parse_time(d["start"]), parse_time(d["end"])
        if end <= start:
            raise ValueError(f"'end' ({d['end']}) 'start' ({d['start']}) değerinden büyük olmalı.")
        s = cls(
            artist=clean(d.get("artist") or ""), title=clean(d.get("title") or ""), year=year,
            genre=str(d["genre"]).strip(), section=clean(d.get("section") or "") or "Chop",
            start=start, end=end,
            vibe=str(d.get("vibe") or "").strip(),
            country=str(d.get("country") or "").strip(),
            url=str(d.get("url") or "").strip(),
            src_cache=str(d.get("src_cache") or "").strip(),
        )
        if not folder_name(s.genre) or re.match(r"(?i)https?:|www\.", s.genre):
            raise ValueError("Geçersiz tür (link olamaz; örn: Jazz Fusion).")
        return s

    @property
    def resolved(self) -> bool:
        return bool(self.artist and self.title and self.year)

    # --- adlandırma -------------------------------------------------------
    @property
    def track(self) -> str:
        return f"{self.artist} - {self.title}"

    @property
    def main_genre(self) -> str:
        return broad_genre(self.genre)

    @property
    def genre_dir(self) -> str:
        return folder_name(self.main_genre)

    @property
    def country_dir(self) -> str:
        return folder_name(self.country) or "Diger"

    @property
    def decade_dir(self) -> str:
        return f"{self.year // 10 * 10}s"

    @property
    def decade_short(self) -> str:
        return f"{(self.year % 100) // 10 * 10:02d}s"

    @property
    def category(self) -> str:
        parts = [self.genre, self.decade_short] + ([self.country] if self.country else [])
        return " • ".join(parts)

    @property
    def duration_text(self) -> str:
        return f"{fmt_time(self.start)} - {fmt_time(self.end)}"

    @property
    def full_key(self) -> str:
        return f"{self.artist}|{self.title}|{self.year}".lower()

    @property
    def tag(self) -> str:
        """'92bpm Am' (analiz yoksa boş)."""
        return " ".join(p for p in (f"{self.bpm}bpm" if self.bpm else "", self.key) if p)

    @property
    def vibe_text(self) -> str:
        """Tablodaki Vibe/Not alanı: kullanıcının notu + analiz etiketi."""
        tag = f"{self.bpm} BPM · {self.key}" if self.bpm and self.key else (f"{self.bpm} BPM" if self.bpm else self.key)
        return " · ".join(p for p in (self.vibe, tag) if p)

    def chop_name(self, ext: str) -> str:
        span = f"{fmt_time(self.start, '.', '_')}-{fmt_time(self.end, '.', '_')}"
        suffix = f" · {self.tag}" if self.tag else ""
        return f"{self.track} [{self.section} {span}{suffix}].{ext}"

    def full_name(self, ext: str) -> str:
        return f"{self.track} ({self.year}).{ext}"

    # --- yerel yollar -----------------------------------------------------
    # Sample_Vault/<Ana Tür>/<Ülke>/<Sanatçı - Şarkı>/{Chops, Full_Track}
    @property
    def song_rel(self) -> Path:
        return Path(self.genre_dir) / self.country_dir / clean(self.track)

    @property
    def song_dir(self) -> Path:
        return config.VAULT / self.song_rel

    @property
    def chop_wav(self) -> Path:
        return self.song_dir / "Chops" / self.chop_name("wav")

    @property
    def full_dir(self) -> Path:
        return self.song_dir / "Full_Track"

    @property
    def full_stem(self) -> str:
        return f"{self.track} ({self.year})"

    def find_full(self) -> Path | None:
        """Arşivdeki tam şarkı (orijinal biçimiyle: webm/m4a/wav...). Yoksa None."""
        d = self.full_dir
        if not d.exists():
            return None
        found = sorted(p for p in d.iterdir()
                       if p.is_file() and p.suffix.lower() in AUDIO_EXTS
                       and (p.stem == self.full_stem or p.stem.startswith(self.full_stem + " · ")))
        return found[0] if found else None

    @property
    def chop_mp3(self) -> Path:  # gizli .previews altında aynı hiyerarşi
        return config.PREVIEWS / self.song_rel / self.chop_name("mp3")

    @property
    def song_label(self) -> str:
        """Tabloda şarkı satırında görünen ad."""
        return self.track


def parse_payload(payload) -> list[Sample]:
    """Tek nesne ya da liste kabul eder."""
    items = payload if isinstance(payload, list) else [payload]
    if not items:
        raise ValueError("Boş liste.")
    out = []
    for i, item in enumerate(items, 1):
        try:
            out.append(Sample.from_dict(item))
        except ValueError as e:
            raise ValueError(f"[{i}. örnek] {e}") from None
    return out
