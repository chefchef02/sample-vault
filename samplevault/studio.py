"""Kesim Stüdyosu (dinleyerek işaretleme) ve Kütüphane pencereleri.
Renkler/yazı tipleri ana uygulamadan (app.P, app.F...) gelir; tema değişince `rebuild()` çağrılır."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from . import config, media
from .models import broad_genre, clean, fmt_time, folder_name, parse_time


def mmss(t: float, ms: bool = True) -> str:
    t = max(0.0, t)
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:06.3f}" if ms else f"{int(m):02d}:{int(s):02d}"


# ===================================================================== Stüdyo
class Studio(tk.Toplevel):
    def __init__(self, app, url: str):
        super().__init__(app)
        self.app, self.url = app, url
        self.title("Kesim Stüdyosu  切り取りスタジオ")
        self.geometry("1040x600+80+60")
        self.minsize(820, 520)
        try:
            self.iconbitmap(str(config.APP_DIR / "assets" / "icon.ico"))
        except tk.TclError:
            pass
        self.q: queue.Queue = queue.Queue()
        self.pcm = self.env = None
        self.rate, self.dur, self.head = 44100, 0.0, 0.0
        self.view0, self.viewlen = 0.0, 30.0
        self.sel = [None, None]
        self.loop = False
        self.play_sel = False
        self.name, self.msg, self.added = "", "Şarkı indiriliyor…", 0
        self.t0 = __import__("time").time()
        self.failed = False
        self._drag = None
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        for key, fn in (("<space>", self.toggle), ("<Key-i>", self.mark_start), ("<Key-I>", self.mark_start),
                        ("<Key-o>", self.mark_end), ("<Key-O>", self.mark_end), ("<Return>", self.add_crop),
                        ("<Key-l>", self.toggle_loop), ("<Key-L>", self.toggle_loop),
                        ("<Key-plus>", lambda: self.zoom(0.5)), ("<Key-equal>", lambda: self.zoom(0.5)),
                        ("<Key-minus>", lambda: self.zoom(2.0)), ("<Home>", lambda: self.seek(0.0)),
                        ("<Key-p>", self.play_selection), ("<Key-P>", self.play_selection)):
            self.bind(key, lambda _e, f=fn: (f(), "break")[1])
        for key, dt in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -5), ("<Shift-Right>", 5),
                        ("<Control-Left>", -0.1), ("<Control-Right>", 0.1)):
            self.bind(key, lambda _e, d=dt: self.seek(self.now() + d))
        threading.Thread(target=self._load, daemon=True).start()
        self.after(33, self._tick)

    # ------------------------------------------------------------- yükleme
    def _load(self):
        try:
            from . import analysis
            if media.is_local(self.url):  # yerel dosya: indirme yok
                path, info, note = Path(media.clean_src(self.url)), {"title": Path(media.clean_src(self.url)).stem}, ""
            else:
                self.q.put(("msg", "Link çözülüyor…"))
                real_url, note = media.resolve_url(self.url)
                self.app.resolved[self.url] = real_url
                if note:
                    self.q.put(("msg", note))
                path, info = media.download_to_cache(real_url, lambda m: self.q.put(("msg", m)))
            self.q.put(("msg", "Ses çözülüyor…"))
            pcm = analysis.decode(path, sr=44100, channels=2)
            if len(pcm) < 44100 * 3:
                if not media.is_local(self.url):
                    path.unlink(missing_ok=True)
                raise RuntimeError("bu linkten çalınabilir bir şarkı alınamadı (3 sn'den kısa ses geldi). "
                                   "Şarkının YouTube linkini yapıştır.")
            env = analysis.envelope(pcm, 44100)
            self.note = note
            self.q.put(("ready", path, info.get("title") or "", pcm, env))
        except ImportError:
            self.q.put(("fail", "Bu özellik için uygulamanın yeni kurulum dosyası gerekli (numpy/miniaudio eksik)."))
        except Exception as e:  # noqa: BLE001
            self.q.put(("fail", f"Yüklenemedi: {media.explain(e)}"))

    def _pump(self):
        try:
            while True:
                kind, *a = self.q.get_nowait()
                if kind == "msg":
                    self.msg = a[0]
                    if self.env is None:
                        self._redraw_wave()
                elif kind == "fail":
                    self.msg = a[0]
                    self.failed = True
                    self._redraw_wave()
                elif kind == "ready":
                    path, title, pcm, env = a
                    self.pcm, self.env, self.name = pcm, env, title
                    self.dur = len(pcm) / self.rate
                    self.viewlen = min(30.0, max(5.0, self.dur))
                    self.app.src_cache[self.url] = str(path)
                    self.msg = (getattr(self, "note", "") + "  " if getattr(self, "note", "") else "") +                         "Hazır — boşluk tuşu ile dinle, I / O ile işaretle."
                    self.title_lbl.config(text=title[:80])
                    self._redraw_wave()
        except queue.Empty:
            pass

    # ------------------------------------------------------------- arayüz
    def _build(self):
        app, P = self.app, self.app.P
        self.configure(bg=P["bg"])
        for w in self.winfo_children():
            w.destroy()
        root = tk.Frame(self, bg=P["bg"])
        root.pack(fill="both", expand=True, padx=22, pady=16)
        head = tk.Frame(root, bg=P["bg"])
        head.pack(fill="x")
        tk.Label(head, text="01", bg=P["bg"], fg=P["accent"], font=app.FB).pack(side="left")
        tk.Label(head, text="  KESİM STÜDYOSU", bg=P["bg"], fg=P["ink"], font=app.FB).pack(side="left")
        tk.Label(head, text="  切り取りスタジオ", bg=P["bg"], fg=P["muted"], font=app.F).pack(side="left")
        app.btn(head, "KAPAT ✕", self.close).pack(side="right")
        self.title_lbl = tk.Label(root, text=self.name[:80], bg=P["bg"], fg=P["ink"], font=app.FB, anchor="w")
        self.title_lbl.pack(fill="x", pady=(8, 2))
        self.msg_lbl = tk.Label(root, text=self.msg, bg=P["bg"], fg=P["muted"], font=app.FS, anchor="w",
                                justify="left", wraplength=960)
        self.msg_lbl.pack(fill="x")

        self.cv = tk.Canvas(root, height=210, bg=P["field"], highlightthickness=1, highlightbackground=P["line"])
        self.cv.pack(fill="x", pady=(8, 8))
        self.cv.bind("<Configure>", lambda _e: self._redraw_wave())
        self.cv.bind("<ButtonPress-1>", self._press)
        self.cv.bind("<B1-Motion>", self._motion)
        self.cv.bind("<ButtonRelease-1>", self._release)
        self.cv.bind("<MouseWheel>", self._wheel)

        tr = tk.Frame(root, bg=P["bg"])
        tr.pack(fill="x", pady=(4, 6))
        for text, fn in (("⏮ −5s", lambda: self.seek(self.now() - 5)), ("◀ −1s", lambda: self.seek(self.now() - 1))):
            app.btn(tr, text, fn).pack(side="left", padx=(0, 6))
        self.play_btn = app.btn(tr, "▶ OYNAT  [boşluk]", self.toggle, primary=True)
        self.play_btn.pack(side="left", padx=(0, 6))
        for text, fn in (("+1s ▶", lambda: self.seek(self.now() + 1)), ("+5s ⏭", lambda: self.seek(self.now() + 5))):
            app.btn(tr, text, fn).pack(side="left", padx=(0, 6))
        self.loop_btn = app.btn(tr, "DÖNGÜ [L]", self.toggle_loop)
        self.loop_btn.pack(side="left", padx=(12, 6))
        app.btn(tr, "SEÇİMİ ÇAL [P]", self.play_selection).pack(side="left", padx=(0, 6))
        self.time_lbl = tk.Label(tr, text="00:00.000", bg=P["bg"], fg=P["ink"], font=app.FBIG)
        self.time_lbl.pack(side="right")

        mk = tk.Frame(root, bg=P["bg"])
        mk.pack(fill="x", pady=(8, 4))
        app.btn(mk, "BAŞLANGIÇ  [I]", self.mark_start).pack(side="left")
        self.start_lbl = tk.Label(mk, text="—", bg=P["bg"], fg=P["ink"], font=app.FB, width=11)
        self.start_lbl.pack(side="left", padx=(8, 14))
        app.btn(mk, "BİTİŞ  [O]", self.mark_end).pack(side="left")
        self.end_lbl = tk.Label(mk, text="—", bg=P["bg"], fg=P["ink"], font=app.FB, width=11)
        self.end_lbl.pack(side="left", padx=(8, 14))
        self.len_lbl = tk.Label(mk, text="", bg=P["bg"], fg=P["muted"], font=app.F)
        self.len_lbl.pack(side="left")
        app.btn(mk, "＋ CROP EKLE  [Enter]", self.add_crop, primary=True).pack(side="right")
        zm = tk.Frame(root, bg=P["bg"])
        zm.pack(fill="x", pady=(6, 0))
        tk.Label(zm, text="YAKINLAŞTIR 拡大", bg=P["bg"], fg=P["muted"], font=app.FS).pack(side="left")
        app.btn(zm, "−", lambda: self.zoom(2.0)).pack(side="left", padx=(8, 4))
        app.btn(zm, "+", lambda: self.zoom(0.5)).pack(side="left", padx=4)
        app.btn(zm, "TÜMÜ", self.zoom_all).pack(side="left", padx=4)
        self.added_lbl = tk.Label(zm, text="", bg=P["bg"], fg=P["ok"], font=app.F)
        self.added_lbl.pack(side="right")
        tk.Label(root, bg=P["bg"], fg=P["muted"], font=app.FS, justify="left", anchor="w",
                 text="Sürükle: bölge seç  ·  Tıkla: o noktaya git  ·  Tekerlek: yakınlaştır  ·  Shift+tekerlek: kaydır\n"
                      "← → ±1sn (Shift ±5sn, Ctrl ±0.1sn)  ·  Home: başa  ·  P: seçimi çal  ·  + / −: yakınlaştır"
                 ).pack(fill="x", pady=(10, 0))
        self._update_labels()
        self.after(60, self._redraw_wave)

    def rebuild(self):
        self._build()

    # ------------------------------------------------------------- oynatma
    def _player(self):
        pl = self.app.get_player()
        if pl is None:
            return None
        if self.pcm is not None and self.app.player_owner is not self:
            pl.load(self.pcm, self.rate)
            self.app.player_owner = self
            pl.seek(self.head)
        return pl

    def now(self) -> float:
        pl = self.app.player if self.app.player_owner is self else None
        return pl.position if pl is not None else self.head

    def toggle(self):
        if self.pcm is None:
            return
        pl = self._player()
        if pl is None:
            return
        if pl.playing:
            self.head = pl.position
            pl.pause()
        else:
            self._apply_loop(pl)
            pl.play(self.head)
        self._update_labels()

    def _apply_loop(self, pl):
        a, b = self.sel
        pl.set_loop(a, b) if (self.loop and a is not None and b is not None) else pl.set_loop(None, None)

    def toggle_loop(self):
        self.loop = not self.loop
        pl = self.app.player if self.app.player_owner is self else None
        if pl is not None:
            self._apply_loop(pl)
        self._update_labels()

    def play_selection(self):
        a, b = self.sel
        if self.pcm is None or a is None or b is None:
            self.msg = "Önce I ve O ile bir bölge işaretle (ya da sürükleyerek seç)."
            return
        pl = self._player()
        if pl is None:
            return
        self.play_sel = True
        self._apply_loop(pl)
        pl.play(a)

    def seek(self, t: float):
        if self.pcm is None:
            return
        self.head = max(0.0, min(t, self.dur - 0.01))
        pl = self.app.player if self.app.player_owner is self else None
        if pl is not None:
            pl.seek(self.head)
        self._ensure_visible(self.head)
        self._redraw_wave()

    # ----------------------------------------------------------- işaretleme
    def mark_start(self):
        if self.pcm is None:
            return
        t = self.now()
        self.sel[0] = t
        if self.sel[1] is not None and self.sel[1] <= t:
            self.sel[1] = None
        self._update_labels()

    def mark_end(self):
        if self.pcm is None:
            return
        t = self.now()
        if self.sel[0] is not None and t <= self.sel[0]:
            self.msg = "Bitiş, başlangıçtan sonra olmalı."
            return
        self.sel[1] = t
        self._update_labels()

    def add_crop(self):
        a, b = self.sel
        if a is None or b is None:
            self.msg = "Crop eklemek için başlangıç ve bitişi işaretle."
            return
        self.app.add_crop_values(fmt_time(a), fmt_time(b))
        self.added += 1
        self.sel = [None, None]
        self.added_lbl.config(text=f"✔ {self.added} crop ana pencereye eklendi")
        pl = self.app.player if self.app.player_owner is self else None
        if pl is not None:
            pl.set_loop(None, None)
        self._update_labels()

    # --------------------------------------------------------- görünüm/fare
    def _ensure_visible(self, t: float):
        if t < self.view0 or t > self.view0 + self.viewlen:
            self.view0 = max(0.0, min(t - 0.1 * self.viewlen, max(0.0, self.dur - self.viewlen)))

    def zoom(self, factor: float, center: float | None = None):
        if self.pcm is None:
            return
        c = self.now() if center is None else center
        new = max(0.5, min(self.dur, self.viewlen * factor))
        self.view0 = max(0.0, min(c - (c - self.view0) * new / self.viewlen, max(0.0, self.dur - new)))
        self.viewlen = new
        self._redraw_wave()

    def zoom_all(self):
        self.view0, self.viewlen = 0.0, max(1.0, self.dur)
        self._redraw_wave()

    def _x2t(self, x: float) -> float:
        w = max(1, self.cv.winfo_width())
        return self.view0 + max(0.0, min(1.0, x / w)) * self.viewlen

    def _t2x(self, t: float) -> float:
        return (t - self.view0) / self.viewlen * max(1, self.cv.winfo_width())

    def _press(self, e):
        self.focus_set()
        self._drag = (e.x, self._x2t(e.x), False)

    def _motion(self, e):
        if self._drag is None or self.pcm is None:
            return
        x0, t0, moved = self._drag
        if abs(e.x - x0) > 4:
            moved = True
            a, b = sorted((t0, self._x2t(e.x)))
            self.sel = [a, b]
            self._drag = (x0, t0, True)
            self._update_labels()

    def _release(self, e):
        if self._drag is not None and not self._drag[2]:
            self.seek(self._x2t(e.x))
        self._drag = None

    def _wheel(self, e):
        if self.pcm is None:
            return
        if e.state & 0x0001:  # Shift: kaydır
            self.view0 = max(0.0, min(self.view0 - e.delta / 120 * 0.1 * self.viewlen, max(0.0, self.dur - self.viewlen)))
            self._redraw_wave()
        else:
            self.zoom(0.8 if e.delta > 0 else 1.25, self._x2t(e.x))

    # ------------------------------------------------------------- çizim
    def _redraw_wave(self):
        import numpy as np
        cv, P = self.cv, self.app.P
        cv.delete("wf")
        W, H = max(1, cv.winfo_width()), max(1, cv.winfo_height())
        if self.env is None:
            cv.create_text(W // 2, H // 2, text=self.msg, fill=P["muted"], font=self.app.F, tags="wf")
            return
        e, n = self.env, len(self.env)
        edges = np.clip(np.linspace(self.view0 * 1000, (self.view0 + self.viewlen) * 1000, W + 1), 0, n).astype(int)
        mid, amp = H / 2 + 6, H / 2 - 18
        cv.create_line(0, mid, W, mid, fill=P["line"], tags="wf")
        for x in range(W):
            s, t = min(edges[x], n - 1), max(edges[x + 1], min(edges[x], n - 1) + 1)
            v = float(e[s:min(t, n)].max()) if s < n else 0.0
            h = max(1.0, v * amp)
            cv.create_line(x, mid - h, x, mid + h, fill=P["muted"], tags="wf")
        cv.tag_lower("wf")
        self._redraw_overlay()

    def _redraw_overlay(self):
        cv, P = self.cv, self.app.P
        cv.delete("ov")
        if self.env is None:
            return
        W, H = max(1, cv.winfo_width()), max(1, cv.winfo_height())
        # cetvel
        step = next((s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120) if s / self.viewlen * W >= 70), 120)
        t = int(self.view0 / step) * step
        while t <= self.view0 + self.viewlen + step:
            x = self._t2x(t)
            if 0 <= x <= W:
                cv.create_line(x, 0, x, 8, fill=P["muted"], tags="ov")
                cv.create_text(x + 3, 10, text=mmss(t, ms=step < 1), anchor="nw", fill=P["muted"],
                               font=self.app.FS, tags="ov")
            t += step
        # ana penceredeki mevcut crop'lar (sönük)
        for s0, e0 in self.app.crop_ranges():
            x1, x2 = self._t2x(s0), self._t2x(e0)
            if x2 >= 0 and x1 <= W:
                cv.create_rectangle(x1, 24, x2, H - 2, fill=P["line"], outline="", stipple="gray50", tags="ov")
        a, b = self.sel
        if a is not None:
            xa = self._t2x(a)
            cv.create_line(xa, 0, xa, H, fill=P["accent"], width=2, tags="ov")
            if b is not None:
                xb = self._t2x(b)
                cv.create_rectangle(xa, 24, xb, H - 2, fill=P["accent"], outline="", stipple="gray25", tags="ov")
                cv.create_line(xb, 0, xb, H, fill=P["accent"], width=2, tags="ov")
        x = self._t2x(self.now())
        if -2 <= x <= W + 2:
            cv.create_line(x, 0, x, H, fill=P["ink"], width=2, tags="ov")
            cv.create_polygon(x - 6, 0, x + 6, 0, x, 9, fill=P["ink"], outline="", tags="ov")

    def _update_labels(self):
        a, b = self.sel
        self.start_lbl.config(text=mmss(a) if a is not None else "—")
        self.end_lbl.config(text=mmss(b) if b is not None else "—")
        self.len_lbl.config(text=f"uzunluk {b - a:.3f} sn" if a is not None and b is not None else "")
        pl = self.app.player if self.app.player_owner is self else None
        playing = bool(pl and pl.playing)
        self.play_btn.config(text="⏸ DURAKLAT  [boşluk]" if playing else "▶ OYNAT  [boşluk]")
        self.loop_btn.config(text="DÖNGÜ [L]: AÇIK" if self.loop else "DÖNGÜ [L]")
        self.time_lbl.config(text=mmss(self.now()))
        extra = ""
        if self.pcm is None and not self.failed:  # yükleme sürerken geçen süreyi göster
            extra = f"  ({int(__import__('time').time() - self.t0)} sn)"
        self.msg_lbl.config(text=self.msg + extra)

    def _tick(self):
        if not self.winfo_exists():
            return
        self._pump()
        pl = self.app.player if self.app.player_owner is self else None
        if pl is not None and self.pcm is not None:
            if pl.playing:
                pos = pl.position
                a, b = self.sel
                if self.play_sel and not self.loop and b is not None and pos >= b:
                    pl.pause()
                    self.play_sel = False
                    self.head = b
                else:
                    self.head = pos
                if pos > self.view0 + 0.92 * self.viewlen or pos < self.view0:
                    self._ensure_visible(pos)
                    self._redraw_wave()
            else:
                self.head = pl.position
        self._update_labels()
        self._redraw_overlay()
        self.after(33, self._tick)

    def close(self):
        if self.app.player_owner is self and self.app.player is not None:
            self.app.player.pause()
            self.app.player_owner = None
        if self in self.app.windows:
            self.app.windows.remove(self)
        self.app.studio = None
        self.destroy()


# =================================================================== Kütüphane
STATUS_ORDER = ["Yeni", "Kullanıldı", "Favori"]


def find_local(e: dict) -> tuple[Path | None, Path | None]:
    """Tablo satırından yerel WAV ve MP3 önizleme dosyasını bulur."""
    try:
        a, b = (parse_time(x.strip()) for x in e["duration"].split(" - "))
    except ValueError:
        return None, None
    span = f"{fmt_time(a, '.', '_')}-{fmt_time(b, '.', '_')}"
    track = clean(e["song"])
    gdir = folder_name(e["genre"] or broad_genre(e["category"].split("•")[0].strip()))
    cdir = folder_name(e["country"]) or "Diger"
    head = f"{track} [{clean(e['section'])} {span}"

    def look(folder: Path, ext: str):
        if folder.exists():
            for f in folder.iterdir():
                if f.suffix == ext and f.name.startswith(head) and f.name[len(head):len(head) + 1] in ("]", " "):
                    return f
        return None

    return (look(config.VAULT / gdir / cdir / track / "Chops", ".wav"),
            look(config.PREVIEWS / gdir / cdir / track, ".mp3"))


def library_cache() -> Path:
    return config.CONFIG_DIR / "library.json"


def load_library_cache() -> list[dict]:
    """Tablodan en son okunan liste: kütüphane açılır açılmaz (internet yokken de) dolu gelsin."""
    try:
        items = json.loads(library_cache().read_text(encoding="utf-8"))
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def save_library_cache(items: list[dict]) -> None:
    try:
        config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        library_cache().write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


class Library(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Kütüphane  ライブラリ")
        self.geometry("1120x680+60+50")
        self.minsize(900, 520)
        try:
            self.iconbitmap(str(config.APP_DIR / "assets" / "icon.ico"))
        except tk.TclError:
            pass
        self.items: list[dict] = load_library_cache()
        self.q: queue.Queue = queue.Queue()
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="Hepsi")
        self.project = tk.StringVar()
        self.msg = "Yükleniyor…"
        self.playing_item = None
        self._build()
        self.search.trace_add("write", lambda *_: self._fill())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self._pump)
        self.refresh()

    # ----------------------------------------------------------------- UI
    def _build(self):
        app, P = self.app, self.app.P
        self.configure(bg=P["bg"])
        for w in self.winfo_children():
            w.destroy()
        root = tk.Frame(self, bg=P["bg"])
        root.pack(fill="both", expand=True, padx=22, pady=16)
        head = tk.Frame(root, bg=P["bg"])
        head.pack(fill="x")
        tk.Label(head, text="02", bg=P["bg"], fg=P["accent"], font=app.FB).pack(side="left")
        tk.Label(head, text="  KÜTÜPHANE", bg=P["bg"], fg=P["ink"], font=app.FB).pack(side="left")
        tk.Label(head, text="  ライブラリ", bg=P["bg"], fg=P["muted"], font=app.F).pack(side="left")
        app.btn(head, "KAPAT ✕", self.close).pack(side="right")
        app.btn(head, "YENİLE", self.refresh).pack(side="right", padx=8)

        bar = tk.Frame(root, bg=P["bg"])
        bar.pack(fill="x", pady=(12, 8))
        tk.Label(bar, text="ARA 検索", bg=P["bg"], fg=P["muted"], font=app.FS).pack(side="left", padx=(0, 8))
        app.entry(bar, 28, self.search).pack(side="left", ipady=5)
        self.fbtns = {}
        for name in ("Hepsi", *STATUS_ORDER):
            b = app.btn(bar, name.upper(), lambda n=name: self._set_filter(n))
            b.pack(side="left", padx=(8 if name == "Hepsi" else 4, 0))
            self.fbtns[name] = b
        self.count_lbl = tk.Label(bar, text="", bg=P["bg"], fg=P["muted"], font=app.F)
        self.count_lbl.pack(side="right")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("SV.Treeview", background=P["field"], fieldbackground=P["field"], foreground=P["ink"],
                        rowheight=28, font=app.F, borderwidth=0)
        style.map("SV.Treeview", background=[("selected", P["accent"])], foreground=[("selected", P["accent_fg"])])
        style.configure("SV.Treeview.Heading", background=P["ink"], foreground=P["bg"], font=app.FB,
                        relief="flat", borderwidth=0)
        style.map("SV.Treeview.Heading", background=[("active", P["ink"])])
        style.configure("SV.Vertical.TScrollbar", background=P["line"], troughcolor=P["bg"], borderwidth=0,
                        arrowcolor=P["ink"])
        box = tk.Frame(root, bg=P["bg"], highlightthickness=1, highlightbackground=P["line"])
        box.pack(fill="both", expand=True)
        cols = ("song", "section", "dur", "vibe", "status", "project")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", style="SV.Treeview", selectmode="browse")
        for c, text, w in (("song", "ŞARKI  曲", 290), ("section", "BÖLÜM  区間", 130), ("dur", "SÜRE  時間", 130),
                           ("vibe", "VİBE / TEMPO  感", 230), ("status", "DURUM  状態", 100),
                           ("project", "PROJE  案件", 160)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview, style="SV.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("Favori", foreground=P["accent"])
        self.tree.tag_configure("Kullanıldı", foreground=P["muted"])
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())
        self.tree.bind("<Double-1>", lambda _e: self.play_selected())
        self.tree.bind("<space>", lambda _e: (self.play_selected(), "break")[1])

        det = tk.Frame(root, bg=P["bg"])
        det.pack(fill="x", pady=(12, 0))
        self.sel_lbl = tk.Label(det, text="Bir satır seç.", bg=P["bg"], fg=P["ink"], font=app.FB, anchor="w")
        self.sel_lbl.pack(fill="x")
        act = tk.Frame(det, bg=P["bg"])
        act.pack(fill="x", pady=(8, 0))
        self.play_btn = app.btn(act, "▶ DİNLE", self.play_selected, primary=True)
        self.play_btn.pack(side="left", padx=(0, 14))
        for st in STATUS_ORDER:
            app.btn(act, st.upper(), lambda s=st: self.set_status(s)).pack(side="left", padx=(0, 6))
        tk.Label(act, text="PROJE 案件", bg=P["bg"], fg=P["muted"], font=app.FS).pack(side="left", padx=(14, 6))
        app.entry(act, 20, self.project).pack(side="left", ipady=5)
        app.btn(act, "KAYDET", self.save_project).pack(side="left", padx=(6, 0))
        app.btn(act, "TABLODA AÇ ↗", self.open_in_sheet).pack(side="right")
        app.btn(act, "KLASÖRDE GÖSTER ↗", self.reveal).pack(side="right", padx=8)
        self.msg_lbl = tk.Label(root, text=self.msg, bg=P["bg"], fg=P["muted"], font=app.FS, anchor="w")
        self.msg_lbl.pack(fill="x", pady=(8, 0))
        self._mark_filter()
        self._fill()

    def rebuild(self):
        sel = self._selected()
        self._build()
        if sel:
            for iid in self.tree.get_children():
                if self.tree_items.get(iid) is sel:
                    self.tree.selection_set(iid)
                    break

    # ------------------------------------------------------------- veri
    def refresh(self):
        g = self.app.google
        saved = "  (son kaydedilen liste gösteriliyor)" if self.items else ""
        if g is None:
            if not self.app.ready.is_set():  # açılışta bağlantı henüz kurulmadıysa bekle
                self.msg = "Google'a bağlanılıyor…" + saved
                self.after(500, self.refresh)
            else:
                self.msg = "Google bağlı değil." + saved
            self.msg_lbl.config(text=self.msg)
            return
        self.msg = "Tablodan okunuyor…" + saved
        self.msg_lbl.config(text=self.msg)

        def work():
            try:
                self.q.put(("items", g.read_library()))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", f"{e}{saved}"))
        threading.Thread(target=work, daemon=True).start()

    def _pump(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                kind, *a = self.q.get_nowait()
                if kind == "items":
                    self.items = a[0]
                    save_library_cache(self.items)
                    self.msg = f"{len(self.items)} crop yüklendi."
                    self._fill()
                elif kind == "err":
                    self.msg = f"Hata: {a[0]}"
                elif kind == "note":
                    self.msg = a[0]
                elif kind == "play":
                    self._start_play(*a)
                    continue
                self.msg_lbl.config(text=self.msg)
        except queue.Empty:
            pass
        self.after(120, self._pump)

    def _set_filter(self, name):
        self.filter.set(name)
        self._mark_filter()
        self._fill()

    def _mark_filter(self):
        P = self.app.P
        for name, b in self.fbtns.items():
            on = name == self.filter.get()
            b.config(bg=P["ink"] if on else P["bg"], fg=P["bg"] if on else P["ink"])

    def _fill(self):
        q, st = self.search.get().strip().lower(), self.filter.get()
        keep = None
        try:  # liste yeniden çizilirken seçili satır kaybolmasın
            cur = self._selected()
            keep = (cur["song"], cur["section"], cur["duration"]) if cur else None
        except AttributeError:
            pass
        self.tree.delete(*self.tree.get_children())
        self.tree_items = {}
        n = {"Yeni": 0, "Kullanıldı": 0, "Favori": 0}
        for e in self.items:
            n[e["status"]] = n.get(e["status"], 0) + 1
            hay = " ".join((e["song"], e["section"], e["vibe"], e["project"], e["category"], e["status"])).lower()
            if (st != "Hepsi" and e["status"] != st) or (q and q not in hay):
                continue
            iid = self.tree.insert("", "end", values=(e["song"], e["section"], e["duration"], e["vibe"],
                                                      e["status"], e["project"]), tags=(e["status"],))
            self.tree_items[iid] = e
            if keep and (e["song"], e["section"], e["duration"]) == keep:
                self.tree.selection_set(iid)
                self.tree.see(iid)
        shown = len(self.tree.get_children())
        self.count_lbl.config(text=f"{shown}/{len(self.items)}  ·  yeni {n.get('Yeni', 0)}  ·  "
                                   f"kullanıldı {n.get('Kullanıldı', 0)}  ·  favori {n.get('Favori', 0)}")

    def _selected(self):
        sel = self.tree.selection()
        return self.tree_items.get(sel[0]) if sel else None

    def _on_select(self):
        e = self._selected()
        if not e:
            return
        self.sel_lbl.config(text=f"{e['song']}  ·  {e['section']}  ·  {e['duration']}  ·  {e['category']}")
        key = (e["song"], e["section"], e["duration"])
        if key != getattr(self, "_last_key", None):  # aynı satır yeniden seçilince yazılan proje metni silinmesin
            self.project.set(e["project"])
        self._last_key = key

    # ---------------------------------------------------------- eylemler
    def _update(self, e: dict, status=None, project=None):
        g = self.app.google
        if g is None:
            self.msg = "Google bağlı değil."
            self.msg_lbl.config(text=self.msg)
            return
        self.msg = "Tabloya yazılıyor…"
        self.msg_lbl.config(text=self.msg)

        def work():
            try:
                ok = g.update_crop(e["song"], e["section"], e["duration"], status=status, project=project)
                if ok:
                    if status is not None:
                        e["status"] = status
                    if project is not None:
                        e["project"] = project
                    self.q.put(("items", self.items))
                    self.q.put(("note", "Kaydedildi."))
                else:
                    self.q.put(("note", "Satır tabloda bulunamadı (taşınmış/silinmiş olabilir); Yenile'ye bas."))
            except Exception as ex:  # noqa: BLE001
                self.q.put(("err", str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def set_status(self, status: str):
        e = self._selected()
        if e:
            self._update(e, status=status)

    def save_project(self):
        e = self._selected()
        if not e:
            return
        proj = self.project.get().strip()
        # proje yazıldıysa ve hâlâ "Yeni" ise otomatik "Kullanıldı" yap
        self._update(e, status="Kullanıldı" if proj and e["status"] == "Yeni" else None, project=proj)

    def play_selected(self):
        e = self._selected()
        if not e:
            return
        pl = self.app.get_player()
        if pl is None:
            return
        if self.app.player_owner is self and pl.playing and self.playing_item is e:
            pl.pause()
            self.play_btn.config(text="▶ DİNLE")
            return
        wav, mp3 = find_local(e)
        path = wav or mp3
        if path is None:
            self.msg = "Yerel dosya bulunamadı (başka bilgisayarda eklenmiş olabilir). Tablodaki linkten dinleyebilirsin."
            self.msg_lbl.config(text=self.msg)
            return
        self.msg_lbl.config(text="Yükleniyor…")

        def work():
            try:
                from . import analysis
                pcm = analysis.decode(path, sr=44100, channels=2)
                self.q.put(("play", pl, pcm, e))
            except Exception as ex:  # noqa: BLE001
                self.q.put(("err", str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def _start_play(self, pl, pcm, e):
        pl.load(pcm, 44100)
        self.app.player_owner = self
        self.playing_item = e
        pl.play(0.0)
        self.play_btn.config(text="⏸ DURDUR")
        self.msg = f"Çalıyor: {e['song']} · {e['section']}"
        self.msg_lbl.config(text=self.msg)

    def reveal(self):
        e = self._selected()
        if not e:
            return
        wav, mp3 = find_local(e)
        p = wav or mp3
        if p is None:
            self.msg = "Yerel dosya bulunamadı."
            self.msg_lbl.config(text=self.msg)
            return
        subprocess.Popen(["explorer", "/select,", str(p)])

    def open_in_sheet(self):
        e = self._selected()
        st = self.app.state
        if not e or st is None:
            return
        d = st.data
        webbrowser.open(f"{d.get('sheet_url', '')}#gid={d.get('sheet_gid', 0)}&range=A{e['row']}")

    def close(self):
        if self.app.player_owner is self and self.app.player is not None:
            self.app.player.pause()
            self.app.player_owner = None
        if self in self.app.windows:
            self.app.windows.remove(self)
        self.app.library = None
        self.destroy()
