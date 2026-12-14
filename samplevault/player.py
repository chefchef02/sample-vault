"""Basit ses oynatıcı: bellekteki PCM'i miniaudio ile çalar; konum, atlama ve döngü destekler."""
from __future__ import annotations

import threading

import numpy as np

BUFFER_MS = 40  # küçük tampon = konum göstergesi duyulan sese yakın


class Player:
    def __init__(self) -> None:
        import miniaudio  # geç içe aktar: eski kurulumlarda yoksa uygulama yine açılsın

        self._ma = miniaudio
        self.pcm: np.ndarray | None = None  # (n, 2) int16
        self.rate = 44100
        self.pos = 0
        self.playing = False
        self.loop: tuple[int, int] | None = None
        self._lock = threading.Lock()
        self._dev = None

    # ---------------------------------------------------------------- yükleme
    def load(self, pcm: np.ndarray, rate: int = 44100) -> None:
        with self._lock:
            self.playing = False
            self.pcm, self.pos, self.loop = pcm, 0, None
            reopen = self._dev is None or rate != self.rate
        if reopen:  # aygıt işlemleri kilit dışında: ses iş parçacığı kilidi beklerken stop() kilitlenmesin
            self._close_device()
            with self._lock:
                self.rate = rate
            self._open_device()

    def _open_device(self) -> None:
        ma = self._ma
        self._dev = ma.PlaybackDevice(output_format=ma.SampleFormat.SIGNED16, nchannels=2, sample_rate=self.rate,
                                      buffersize_msec=BUFFER_MS)
        gen = self._stream()
        next(gen)
        self._dev.start(gen)

    def _close_device(self) -> None:
        if self._dev is not None:
            try:
                self._dev.stop()
                self._dev.close()
            except Exception:
                pass
            self._dev = None

    def close(self) -> None:
        with self._lock:
            self.playing = False
        self._close_device()

    # ------------------------------------------------------------------ akış
    def _stream(self):
        required = yield b""
        while True:
            n = int(required)
            out = np.zeros((n, 2), dtype=np.int16)
            if self._lock.acquire(blocking=False):  # ses iş parçacığı asla beklemez
                try:
                    if self.playing and self.pcm is not None and len(self.pcm):
                        got = 0
                        while got < n and self.playing:
                            end = self.loop[1] if self.loop else len(self.pcm)
                            if self.pos >= end:
                                if self.loop:
                                    self.pos = self.loop[0]
                                    continue
                                self.playing = False
                                break
                            take = min(n - got, end - self.pos)
                            out[got:got + take] = self.pcm[self.pos:self.pos + take]
                            self.pos += take
                            got += take
                finally:
                    self._lock.release()
            required = yield out.tobytes()

    # --------------------------------------------------------------- kontrol
    @property
    def duration(self) -> float:
        return 0.0 if self.pcm is None else len(self.pcm) / self.rate

    @property
    def position(self) -> float:
        return self.pos / self.rate

    def play(self, start: float | None = None) -> None:
        with self._lock:
            if self.pcm is None:
                return
            if start is not None:
                self.pos = max(0, min(int(start * self.rate), len(self.pcm) - 1))
            elif self.pos >= len(self.pcm) - 1:
                self.pos = 0
            self.playing = True

    def pause(self) -> None:
        with self._lock:
            self.playing = False

    def toggle(self) -> bool:
        if self.playing:
            self.pause()
        else:
            self.play()
        return self.playing

    def seek(self, t: float) -> None:
        with self._lock:
            if self.pcm is not None:
                self.pos = max(0, min(int(t * self.rate), len(self.pcm) - 1))

    def set_loop(self, a: float | None, b: float | None) -> None:
        with self._lock:
            if a is None or b is None or b <= a:
                self.loop = None
            else:
                self.loop = (int(a * self.rate), int(b * self.rate))
