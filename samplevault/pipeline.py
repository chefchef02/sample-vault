"""Arayüzün (app.py) kullandığı ortak iş hattı: indir → kes → Drive → Sheets."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Callable

from . import config, media
from .models import Sample

Log = Callable[[str], None]


def _origin(sample: Sample) -> str:
    url = sample.url.lower()
    if media.is_local(sample.url):
        return "yerel dosya"
    return "YouTube" if ("youtube" in url or "youtu.be" in url) else "web"


def process_one(sample: Sample, google, state, log: Log, tmp: Path) -> None:
    # 1) Tam şarkı: arşivde yoksa indir. Ableton webm/opus/m4a'yı açamadığı için tam şarkı hep MP3 olur
    #    (kaynak niteliği Vibe/Not'ta "kaynak: Opus…" olarak kalır).
    full = sample.find_full()
    if full:
        log("Tam şarkı arşivde var, indirme atlandı")
    else:
        log("Şarkı indiriliyor…")
        src, found = media.download(sample, tmp)
        sample.full_dir.mkdir(parents=True, exist_ok=True)
        full = sample.full_dir / f"{sample.full_stem}{src.suffix.lower()}"
        shutil.move(str(src), str(full))
        log(f"İndirildi: {found}")
    desc = media.describe_audio(full)  # kaynak niteliği (dönüşümden önce: opus/aac vb.)
    if not media.is_real_mp3(full):
        log("MP3'e çevriliyor (Ableton uyumlu)…")
        full = media.ensure_daw_format(full)
    full = media.tag_full_file(full)  # ada tempo/ton yaz: "Şarkı (2015) · 84bpm E.mp3"
    sample.source_note = f"kaynak: {desc.split(' · ')[0]} · {_origin(sample)}"
    log(f"Kaynak: {desc} ({_origin(sample)})")

    # 2) Milimetrik kesim
    dur = media.probe_duration(full)
    if dur and sample.end > dur + 0.05:
        raise ValueError(f"Bitiş ({sample.end:.1f}s) şarkı süresini ({dur:.1f}s) aşıyor.")
    try:  # tempo/ton etiketi (numpy yoksa ya da analiz başarısızsa sessizce atlanır)
        from . import analysis
        log("Tempo ve ton analiz ediliyor…")
        bpm, key = analysis.tag_for_crop(full, sample.start, sample.end)
        sample.bpm, sample.key = bpm, key or ""
        if sample.tag:
            log(f"→ {sample.tag}")
    except Exception:  # noqa: BLE001
        pass
    log("Kesiliyor (WAV 24-bit + MP3 320k)…")
    media.cut_wav(full, sample.chop_wav, sample.start, sample.end)
    media.to_mp3(sample.chop_wav, sample.chop_mp3,
                 {"title": f"{sample.title} [{sample.section}]", "artist": sample.artist})
    config.hide(config.PREVIEWS)

    if google is None:
        log("Google bağlı değil: Drive/Sheets adımları atlandı")
        return

    # 3) Drive
    log("Drive'a yükleniyor…")
    folder = google.song_folder(sample)
    chop_link = google.upload(sample.chop_mp3, folder)
    full_link = state.data["fulls"].get(sample.full_key)
    if not full_link:
        full_mp3 = tmp / f"{full.stem}.mp3"
        media.to_mp3(full, full_mp3,
                     {"title": sample.title, "artist": sample.artist, "date": str(sample.year)})
        full_link = google.upload(full_mp3, folder)
        state.data["fulls"][sample.full_key] = full_link
        state.save()

    # 4) Sheets
    log("Tabloya işleniyor…")
    google.add_crop(sample, chop_link, full_link)


def run_samples(samples: list[Sample], google, state, log: Log) -> tuple[int, list[str]]:
    """Dönüş: (başarılı sayısı, hata mesajları). Bir crop patlarsa diğerlerine devam eder."""
    ok, errors = 0, []
    with tempfile.TemporaryDirectory(prefix="vault_") as tmp:
        for i, s in enumerate(samples, 1):
            log(f"━ Crop {i}/{len(samples)}: {s.section}  ({s.duration_text})")
            try:
                process_one(s, google, state, log, Path(tmp))
                ok += 1
                log(f"✔ Crop {i} tamam")
            except Exception as e:  # noqa: BLE001 - kullanıcıya göster, devam et
                errors.append(f"Crop {i} ({s.section}): {media.explain(e)}")
                log(f"✘ Crop {i} hata: {media.explain(e)}")
    return ok, errors
