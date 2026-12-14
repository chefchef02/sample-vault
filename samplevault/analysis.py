"""Ses çözme, dalga formu ve BPM/ton tespiti (yalnızca numpy + ffmpeg; librosa gerekmez).
Tahminler yaklaşıktır: ritmik/tonal müzikte iyi, gürültülü/atonal kayıtlarda yanılabilir."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from .media import _NOWIN

SR = 22050  # analiz örnekleme hızı


def decode(path: Path | str, start: float | None = None, end: float | None = None,
           sr: int = SR, channels: int = 1) -> np.ndarray:
    """ffmpeg ile çöz. channels=1 -> (n,) int16, channels=2 -> (n,2) int16."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    if end is not None:
        cmd += ["-to", f"{end:.3f}"]
    cmd += ["-i", str(path), "-vn", "-f", "s16le", "-ac", str(channels), "-ar", str(sr), "-"]
    p = subprocess.run(cmd, capture_output=True, creationflags=_NOWIN)
    if p.returncode != 0 and not p.stdout:
        raise RuntimeError("ses çözülemedi: " + p.stderr.decode("utf-8", "replace")[-200:])
    a = np.frombuffer(p.stdout, dtype=np.int16)
    return a.reshape(-1, 2) if channels == 2 else a


def envelope(pcm: np.ndarray, rate: int, per_sec: int = 1000) -> np.ndarray:
    """Dalga formu için saniyede `per_sec` adet tepe değeri (0..1)."""
    x = np.abs(pcm.astype(np.int32))
    if x.ndim == 2:
        x = x.max(axis=1)
    b = max(1, rate // per_sec)
    n = len(x) // b
    if n == 0:
        return np.zeros(1, dtype=np.float32)
    return (x[: n * b].reshape(n, b).max(axis=1) / 32768.0).astype(np.float32)


# --------------------------------------------------------------------- STFT
def _stft_mag(y: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    """(frames, bins) genlik; bellek için parça parça."""
    win = np.hanning(n_fft).astype(np.float32)
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    n_frames = 1 + (len(y) - n_fft) // hop
    out = np.empty((n_frames, n_fft // 2 + 1), dtype=np.float32)
    step = 1024
    for i in range(0, n_frames, step):
        idx = np.arange(i, min(i + step, n_frames))
        frames = y[idx[:, None] * hop + np.arange(n_fft)[None, :]] * win
        out[idx] = np.abs(np.fft.rfft(frames, axis=1))
    return out


# --------------------------------------------------------------------- BPM
def detect_bpm(y: np.ndarray, sr: int = SR) -> int | None:
    y = y.astype(np.float32) / 32768.0 if y.dtype != np.float32 else y
    if len(y) < sr * 5:
        return None
    hop = 256
    mag = np.log1p(10 * _stft_mag(y, 1024, hop))
    flux = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1)
    if flux.std() < 1e-6:
        return None
    flux = flux - np.convolve(flux, np.ones(43) / 43, mode="same")  # yerel ortalamayı çıkar
    flux = np.maximum(flux, 0)
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    n = len(flux)
    f = np.fft.rfft(flux, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    ac /= ac[0] + 1e-9
    fps = sr / hop
    bpms = np.arange(60.0, 181.0, 0.5)
    lags = fps * 60.0 / bpms
    li = np.clip(np.round(lags).astype(int), 1, n - 2)
    # alt/üst katları da say (oktav hatasını azaltır) ve 110 BPM çevresine hafif ağırlık ver
    score = ac[li].copy()
    for mult, w in ((2, 0.5), (3, 0.25), (4, 0.25)):
        lj = np.clip(li * mult, 1, n - 2)
        score += w * ac[lj]
    score *= np.exp(-0.5 * (np.log2(bpms / 110.0) / 0.9) ** 2)
    best = int(np.argmax(score))
    if score[best] <= 0:
        return None
    return int(round(float(bpms[best])))


# --------------------------------------------------------------------- Ton
_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def detect_key(y: np.ndarray, sr: int = SR) -> str | None:
    y = y.astype(np.float32) / 32768.0 if y.dtype != np.float32 else y
    if len(y) < sr * 3:
        return None
    n_fft, hop = 8192, 4096
    mag = _stft_mag(y, n_fft, hop)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    sel = (freqs >= 65) & (freqs <= 2000)
    pc = (np.round(12 * np.log2(freqs[sel] / 440.0)).astype(int) + 9) % 12  # 0 = C
    chroma = np.zeros(12)
    spec = (mag[:, sel] ** 0.5).sum(axis=0)  # karekök sıkıştırma: zayıf armonikler tonu şaşırtmasın
    for k in range(12):
        chroma[k] = spec[pc == k].sum()
    if chroma.std() < 1e-6:
        return None
    best, best_r = None, -1.0
    for tonic in range(12):
        for prof, suffix in ((_MAJ, ""), (_MIN, "m")):
            r = np.corrcoef(chroma, np.roll(prof, tonic))[0, 1]
            if r > best_r:
                best, best_r = _NAMES[tonic] + suffix, r
    return best if best_r >= 0.45 else None


# -------------------------------------------------------------- yardımcılar
def analyze_segment(path: Path | str, start: float | None = None, end: float | None = None) -> tuple[int | None, str | None]:
    y = decode(path, start, end)
    return detect_bpm(y), detect_key(y)


def song_profile(full_wav: Path) -> tuple[int | None, str | None]:
    """Tüm şarkı için bir kez hesaplar ve şarkı klasöründe önbelleğe alır."""
    cache = full_wav.parent / ".analysis.json"
    stamp = full_wav.stat().st_mtime_ns
    try:
        d = json.loads(cache.read_text("utf-8"))
        if d.get("stamp") == stamp:
            return d.get("bpm"), d.get("key")
    except (OSError, ValueError):
        pass
    bpm, key = analyze_segment(full_wav)
    try:
        cache.write_text(json.dumps({"stamp": stamp, "bpm": bpm, "key": key}), encoding="utf-8")
    except OSError:
        pass
    return bpm, key


def tag_for_crop(full_wav: Path, start: float, end: float) -> tuple[int | None, str | None]:
    """Uzun crop'ta kendi analizini, kısa crop'ta şarkı geneli değerini kullanır."""
    song_bpm, song_key = song_profile(full_wav)
    if end - start >= 10:
        bpm, key = analyze_segment(full_wav, start, end)
        return bpm or song_bpm, key or song_key
    return song_bpm, song_key
