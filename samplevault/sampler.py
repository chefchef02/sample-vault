"""Klavye Sampler'ın arayüzsüz kısmı: çok sesli çalma motoru, arşivdeki chop'ları tarama, tuş atamaları."""
from __future__ import annotations

import json
import os
import re
from collections import deque
from pathlib import Path

import numpy as np

from . import config

RATE = 44100
BUFFER_MS = 20  # tuşa basınca gecikme hissedilmesin


# ===================================================================== Motor
class _Voice:
    __slots__ = ("vid", "pcm", "pos", "gate", "off")

    def __init__(self, vid: str, pcm: np.ndarray, gate: bool):
        self.vid, self.pcm, self.gate = vid, pcm, gate
        self.pos, self.off = 0, None  # off: sönümlemenin başladığı örnek (None = hâlâ basılı)


class Sampler:
    """Birden fazla chop'u aynı anda çalan küçük mikser.
    Arayüz iş parçacığı komut kuyruğuna yazar; sesleri yalnız ses iş parçacığı değiştirir (kilit gerekmez)."""

    ATTACK = int(RATE * 0.002)
    END_FADE = int(RATE * 0.005)
    RELEASE = int(RATE * 0.010)
    MIN_GATE = int(RATE * 0.040)  # çok kısa dokunuşta bile ses duyulsun

    def __init__(self) -> None:
        self._cmds: deque = deque()
        self._voices: list[_Voice] = []
        self.active: frozenset = frozenset()  # şu an çalan pad'ler (arayüz bunu okur)
        self._dev = None

    # ---------------------------------------------------------------- aygıt
    def open(self) -> None:
        if self._dev is not None:
            return
        import miniaudio  # geç içe aktar: eski kurulumlarda yoksa uygulama yine açılsın

        dev = miniaudio.PlaybackDevice(output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2,
                                       sample_rate=RATE, buffersize_msec=BUFFER_MS)
        gen = self._stream()
        next(gen)
        dev.start(gen)
        self._dev = dev

    def close(self) -> None:
        if self._dev is not None:
            try:
                self._dev.stop()
                self._dev.close()
            except Exception:
                pass
            self._dev = None
        self._cmds.clear()
        self._voices, self.active = [], frozenset()

    def _stream(self):
        required = yield b""
        while True:
            required = yield self.mix(int(required)).tobytes()

    # --------------------------------------------------------------- komutlar
    def note_on(self, vid: str, pcm: np.ndarray, gate: bool, mono: bool) -> None:
        self._cmds.append(("on", vid, pcm, gate, mono))

    def note_off(self, vid: str) -> None:
        self._cmds.append(("off", vid))

    def stop_all(self) -> None:
        self._cmds.append(("stop",))

    # ----------------------------------------------------------------- miks
    def _apply(self, cmd: tuple) -> None:
        if cmd[0] == "on":
            _, vid, pcm, gate, mono = cmd
            for v in self._voices:
                if mono or v.vid == vid:  # aynı pad yeniden basıldı ya da tek ses modu: eskisini hızla söndür
                    v.off = v.pos if v.off is None else min(v.off, v.pos)
            self._voices.append(_Voice(vid, pcm, gate))
        elif cmd[0] == "off":
            for v in self._voices:
                if v.vid == cmd[1] and v.gate and v.off is None:
                    v.off = max(v.pos, self.MIN_GATE)
        else:
            for v in self._voices:
                v.off = v.pos if v.off is None else min(v.off, v.pos)

    def mix(self, n: int) -> np.ndarray:
        while self._cmds:
            self._apply(self._cmds.popleft())
        acc = np.zeros((n, 2), dtype=np.float32)
        alive = []
        for v in self._voices:
            length = len(v.pcm)
            end = length if v.off is None else min(length, v.off + self.RELEASE)
            take = max(0, min(n, end - v.pos))
            if take:
                i = np.arange(v.pos, v.pos + take, dtype=np.float32)
                gain = np.minimum(1.0, np.minimum((i + 1) / self.ATTACK, (length - i) / self.END_FADE))
                if v.off is not None:
                    gain = np.minimum(gain, (v.off + self.RELEASE - i) / self.RELEASE)
                acc[:take] += v.pcm[v.pos:v.pos + take] * np.clip(gain, 0.0, 1.0)[:, None]
                v.pos += take
            if v.pos < end:
                alive.append(v)
        self._voices = alive
        self.active = frozenset(v.vid for v in alive if v.off is None or v.pos < v.off)
        return np.clip(acc, -32768, 32767).astype(np.int16)


# ================================================================== Arşiv
def scan_songs(root: Path | None = None) -> list[dict]:
    """Arşivdeki chop'u olan şarkılar; en son eklenen en üstte."""
    root = Path(root or config.VAULT)
    songs = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        if Path(folder).name != "Chops":
            continue
        wavs = [Path(folder) / f for f in files if f.lower().endswith(".wav") and not f.startswith(".")]
        if not wavs:
            continue
        song = Path(folder).parent
        rel = song.relative_to(root).as_posix() if song != root else "."
        songs.append({"rel": rel, "name": song.name, "chops": sorted(wavs, key=_order),
                      "mtime": max(p.stat().st_mtime for p in wavs)})
    return sorted(songs, key=lambda s: s["mtime"], reverse=True)


def chop_id(path: Path) -> str:
    """Tuş atamasının bağlandığı kimlik: dosya adı, BPM/ton etiketi olmadan."""
    return re.sub(r" · [^\[\]]*\]$", "]", path.stem)


def describe(path: Path) -> tuple[str, str]:
    """'Şarkı [Verse 00.23_7-01.00 · 108bpm E]' -> ('Verse', '00:23.7 - 01:00  ·  108bpm E')."""
    stem = path.stem
    if "[" not in stem or not stem.endswith("]"):
        return stem, ""
    inside = stem[stem.rindex("[") + 1:-1]
    head, _, tag = inside.partition(" · ")
    section, _, span = head.rpartition(" ")
    if not section or "-" not in span:
        return inside, ""
    span = " - ".join(t.replace(".", ":").replace("_", ".") for t in span.split("-", 1))
    return section, f"{span}  ·  {tag}" if tag else span


def _order(path: Path):
    """Chop'ları şarkıdaki sırasına (başlangıç zamanına) göre diz."""
    m = re.match(r"([\d:.]+)", describe(path)[1])
    start = 0.0
    if m:
        for part in m.group(1).split(":"):
            start = start * 60 + float(part or 0)
    return (start, path.name)


# ========================================================== Tuş atamaları
# Windows sanal tuş kodları; fiziksel sıraya göre yan yana: A S D … L Ş İ, sonra Q sırası, Z sırası, rakamlar.
DEFAULT_KEYS = ([ord(c) for c in "ASDFGHJKL"] + [186, 222] + [ord(c) for c in "QWERTYUIOP"]
                + [ord(c) for c in "ZXCVBNM"] + [ord(c) for c in "1234567890"])
# boşluk, Esc, Delete, Backspace, Tab, Shift/Ctrl/Alt, Caps, Windows/menü, NumLock: komut ya da sistem tuşu
RESERVED_KEYS = {8, 9, 16, 17, 18, 20, 27, 32, 46, 91, 92, 93, 144}


class KeyMap:
    """~/.sample_vault/keys.json: şarkı başına {chop kimliği: tuş kodu | null} + çalma ayarları."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.CONFIG_DIR / "keys.json")
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.data = data if isinstance(data, dict) else {}
        self.data.setdefault("songs", {})

    @property
    def gate(self) -> bool:
        return bool(self.data.get("gate", True))

    @property
    def mono(self) -> bool:
        return bool(self.data.get("mono", True))

    def set_option(self, name: str, value: bool) -> None:
        self.data[name] = value
        self.save()

    def keys(self, rel: str, ids: list[str]) -> dict[str, int | None]:
        """Şarkının atamaları. İlk kez görülen chop'a sıradaki boş stok tuş verilir ve kaydedilir."""
        saved = self.data["songs"].setdefault(rel, {})
        used = {saved[i] for i in ids if saved.get(i)}
        free = (k for k in DEFAULT_KEYS if k not in used)
        new = [i for i in ids if i not in saved]
        for i in new:
            saved[i] = next(free, None)
        if new:
            self.save()
        return {i: saved[i] for i in ids}

    def assign(self, rel: str, cid: str, key: int | None, ids: list[str]) -> str | None:
        """Tuşu chop'a ata. Tuş başka bir chop'taysa ikisi yer değiştirir; o chop'un kimliği döner."""
        saved = self.data["songs"].setdefault(rel, {})
        other = next((i for i in ids if i != cid and key and saved.get(i) == key), None)
        if other:
            saved[other] = saved.get(cid)
        saved[cid] = key
        self.save()
        return other

    def reset(self, rel: str) -> None:
        self.data["songs"].pop(rel, None)
        self.save()

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass
