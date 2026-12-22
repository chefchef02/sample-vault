"""Sample Vault — masaüstü uygulaması.  Çift tıkla aç: link + crop'ları yaz, Başlat.
Tasarım: Teenage Engineering tarzı krem zemin + mono font, küçük Japon dokunuşları."""
from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _load_updated_ytdlp() -> None:
    """Doğrudan app.py açıldığında da daha yeni indirilmiş yt-dlp varsa onu kullan."""
    try:
        from importlib import metadata as _meta
        cfg = Path(os.environ.get("SAMPLE_VAULT_CONFIG", Path.home() / ".sample_vault"))
        st = json.loads((cfg / "updates" / "updater.json").read_text(encoding="utf-8"))
        yt_path = Path(st.get("ytdlp_path", ""))
        yt_ver = st.get("ytdlp_version", "")
        if not (yt_path.exists() and yt_ver) or str(yt_path) in sys.path:
            return
        vt = lambda s: tuple(int(x) for x in re.findall(r"\d+", s))
        try:
            inst_ver = _meta.version("yt-dlp")
        except Exception:
            inst_ver = "0"
        if vt(yt_ver) > vt(inst_ver):
            sys.path.insert(0, str(yt_path))
    except Exception:
        pass


_load_updated_ytdlp()

from samplevault import config, media, updater  # noqa: E402
from samplevault.version import VERSION  # noqa: E402
from samplevault.models import Sample, broad_genre, clean, folder_name  # noqa: E402
from samplevault.pipeline import run_samples  # noqa: E402

# ---- Temalar ---------------------------------------------------------------
def _t(name, jp, dark, bg, field, ink, muted, line, accent, accent_h, accent_fg, ok, err):
    return dict(name=name, jp=jp, dark=dark, bg=bg, field=field, ink=ink, muted=muted, line=line,
                accent=accent, accent_h=accent_h, accent_fg=accent_fg, ok=ok, err=err)


THEMES = {
    "krem": _t("KREM", "紙", False, "#E9E4D6", "#F4F0E5", "#1C1C1A", "#7A7565", "#C9C2AE", "#E0480F", "#B93A0A", "#FFF8EE", "#2E7D4F", "#B3261E"),
    "sakura": _t("SAKURA", "桜", False, "#F1E3E3", "#F9F0F0", "#2B1D22", "#8A7076", "#DDC6C9", "#D6456B", "#AD3555", "#FFF5F7", "#2E7D4F", "#B3261E"),
    "matcha": _t("MATCHA", "抹茶", False, "#E2E6D3", "#EEF1E2", "#1F2A1D", "#6F7A63", "#C3CBB0", "#3F7D4E", "#2F6340", "#F4FAF0", "#2E7D4F", "#B3261E"),
    "sora": _t("SORA", "空", False, "#DCE5EB", "#EAF0F4", "#14202B", "#62768A", "#BBC9D4", "#2F6FDB", "#2455AE", "#F2F7FF", "#2E7D4F", "#B3261E"),
    "gece": _t("GECE", "夜", True, "#161614", "#212120", "#ECE8DC", "#8C8776", "#3A3935", "#FF5A1F", "#D94810", "#FFF1E8", "#6FCF97", "#FF7A70"),
    "tokyo": _t("TOKYO", "東京", True, "#0E0B1C", "#181430", "#EDE7FF", "#8A80B3", "#2E2757", "#FF2E88", "#D01E6C", "#FFF0F7", "#5EEAD4", "#FF8A8A"),
    "sumi": _t("SUMI", "墨", True, "#0F1A1F", "#17262D", "#DDEBEC", "#7E9A9E", "#263A41", "#3CC8B4", "#2EA391", "#06221D", "#6FE3B5", "#FF8A80"),
    "kohaku": _t("KOHAKU", "琥珀", True, "#1B1612", "#261F19", "#F1E6D3", "#A08F77", "#3E342A", "#F2A33A", "#D18A28", "#2A1A05", "#A5D6A7", "#FF8A65"),
}
DEFAULT_THEME = "krem"
UI_FILE = config.CONFIG_DIR / "ui.json"
MAXROWS = 6
P: dict = dict(THEMES[DEFAULT_THEME])  # etkin palet (tema değişince yerinde güncellenir)


def load_theme() -> str:
    try:
        name = json.loads(UI_FILE.read_text(encoding="utf-8")).get("theme")
        return name if name in THEMES else DEFAULT_THEME
    except (OSError, ValueError):
        return DEFAULT_THEME


def save_theme(name: str) -> None:
    try:
        config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        UI_FILE.write_text(json.dumps({"theme": name}), encoding="utf-8")
    except OSError:
        pass


def pick_font() -> str:
    have = set(tkfont.families())
    for name in ("Cascadia Mono", "Consolas", "Lucida Console", "Courier New"):
        if name in have:
            return name
    return "Courier New"


def norm_time(text: str) -> str:
    """'3.43' -> '3:43' (dakika.saniye); diğer biçimler olduğu gibi kalır."""
    t = text.strip()
    m = re.fullmatch(r"(\d+)\.(\d{2})", t)
    if m and int(m.group(2)) < 60:
        return f"{m.group(1)}:{m.group(2)}"
    return t


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.theme_key = load_theme()
        P.update(THEMES[self.theme_key])
        self.title("Sample Vault  サンプル・ヴォルト")
        self.geometry("960x820")
        self.minsize(860, 680)
        self.configure(bg=P["bg"])
        try:
            self.iconbitmap(str(HERE / "assets" / "icon.ico"))
        except tk.TclError:
            pass

        mono = pick_font()
        self.F = (mono, 10)
        self.FB = (mono, 10, "bold")
        self.FS = (mono, 8)
        self.FT = (mono, 17, "bold")
        self.FBIG = (mono, 12, "bold")

        self.q: queue.Queue = queue.Queue()
        self.google = self.state = None
        self.busy = False
        self.ready = threading.Event()
        self.rows: list[CropRow] = []
        self.log_lines: list[tuple[str, str | None]] = []
        self.conn_text, self.status_text = "google …", "hazır  ·  Ctrl+Enter"
        self.update_ready = ""
        self.opened_at = time.monotonic()
        self.player = None            # ses çalar (miniaudio) — ilk kullanımda oluşturulur
        self.player_owner = None      # çaları şu an hangi pencere kullanıyor
        self.resolved: dict[str, str] = {}    # girilen link -> gerçek (YouTube) link
        self.src_cache: dict[str, str] = {}   # link -> Kesim Stüdyosu'nun indirdiği dosya
        self.windows: list = []       # açık Stüdyo/Kütüphane pencereleri (tema değişince yenilenir)
        self.studio = self.library = self.pads = None
        self.P = P
        self.last_fetched = ""
        self._debounce = None
        self.v = {k: tk.StringVar() for k in ("url", "artist", "title", "year", "genre", "country")}

        self._build()
        self.add_row()
        self.after(50, self._titlebar)
        self.v["url"].trace_add("write", self._url_changed)
        for k in ("genre", "country"):
            self.v[k].trace_add("write", lambda *_: self._update_target())
        self._update_target()
        self.after(100, self._pump)
        self.bind("<Control-Return>", lambda _e: self.start())
        threading.Thread(target=self._init_backend, daemon=True).start()

    # ------------------------------------------------------------- widgets
    def btn(self, parent, text, cmd, primary=False, **kw):
        bg, fg = (P["accent"], P["accent_fg"]) if primary else (P["bg"], P["ink"])
        hov_bg, hov_fg = (P["accent_h"], P["accent_fg"]) if primary else (P["ink"], P["bg"])
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=hov_bg,
                      activeforeground=hov_fg, relief="flat", bd=0, padx=14, pady=7, font=self.FB,
                      cursor="hand2", highlightthickness=1, highlightbackground=P["ink"],
                      highlightcolor=P["ink"], **kw)
        b.bind("<Enter>", lambda _e: b.config(bg=hov_bg, fg=hov_fg) if str(b["state"]) != "disabled" else None)
        b.bind("<Leave>", lambda _e: b.config(bg=bg, fg=fg) if str(b["state"]) != "disabled" else None)
        return b

    def entry(self, parent, width=12, var=None):
        return tk.Entry(parent, width=width, textvariable=var, bg=P["field"], fg=P["ink"], insertbackground=P["ink"],
                        relief="flat", bd=0, highlightthickness=1, highlightbackground=P["line"],
                        highlightcolor=P["ink"], font=self.F, selectbackground=P["accent"], selectforeground=P["accent_fg"])

    def rule(self, parent, color=P["ink"], pady=(0, 0)):
        tk.Frame(parent, bg=color, height=1).pack(fill="x", pady=pady)

    def section(self, parent, num, text, jp):
        f = tk.Frame(parent, bg=P["bg"])
        f.pack(fill="x", pady=(16, 6))
        tk.Label(f, text=num, bg=P["bg"], fg=P["accent"], font=self.FB).pack(side="left")
        tk.Label(f, text=f"  {text}", bg=P["bg"], fg=P["ink"], font=self.FB).pack(side="left")
        tk.Label(f, text=f"  {jp}", bg=P["bg"], fg=P["muted"], font=self.F).pack(side="left")
        return f

    def small(self, parent, text, **kw):
        return tk.Label(parent, text=text, bg=P["bg"], fg=P["muted"], font=self.FS, **kw)

    # ------------------------------------------------------------------ UI
    def _build(self):
        pad = 26
        root = tk.Frame(self, bg=P["bg"])
        root.pack(fill="both", expand=True, padx=pad, pady=(20, 18))

        # Başlık
        head = tk.Frame(root, bg=P["bg"])
        head.pack(fill="x")
        try:
            self.logo = tk.PhotoImage(file=str(HERE / "assets" / "logo.png"))
            box = tk.Frame(head, bg=P["ink"], padx=1, pady=1)
            box.pack(side="left", padx=(0, 14))
            tk.Label(box, image=self.logo, bg=P["bg"], bd=0).pack()
        except tk.TclError:
            pass
        titles = tk.Frame(head, bg=P["bg"])
        titles.pack(side="left")
        tk.Label(titles, text="SAMPLE VAULT", bg=P["bg"], fg=P["ink"], font=self.FT).pack(anchor="w")
        tk.Label(titles, text="サンプル・ヴォルト  ·  音源庫", bg=P["bg"], fg=P["muted"], font=self.F).pack(anchor="w")
        rcol = tk.Frame(head, bg=P["bg"])
        rcol.pack(side="right")
        sw = tk.Frame(rcol, bg=P["bg"])
        sw.pack(anchor="e", pady=(0, 8))
        self._swatches(sw)
        row2 = tk.Frame(rcol, bg=P["bg"])
        row2.pack(anchor="e")
        stat = tk.Frame(row2, bg=P["bg"])
        stat.pack(side="left", padx=(0, 18))
        dot = tk.Canvas(stat, width=12, height=12, bg=P["bg"], highlightthickness=0)
        dot.create_oval(1, 1, 11, 11, fill=P["accent"], outline="")  # 日の丸
        dot.pack(side="left", padx=(0, 6))
        self.conn = tk.Label(stat, text=self.conn_text, bg=P["bg"],
                             fg=P["ok"] if "bağlı" in self.conn_text else P["muted"], font=self.F)
        self.conn.pack(side="left")
        self.conn.bind("<Button-1>", lambda _e: self.reconnect())
        self.conn.config(cursor="hand2")
        self.btn(row2, "KLAVYE", self.open_pads).pack(side="left", padx=(0, 8))
        self.btn(row2, "KÜTÜPHANE", self.open_library).pack(side="left", padx=(0, 8))
        self.btn(row2, "KLASÖR ↗", self.open_folder).pack(side="left", padx=(0, 8))
        self.btn(row2, "LİSTE ↗", self.open_sheet).pack(side="left")
        self.rule(root, pady=(16, 0))

        # 01 Link
        self.section(root, "01", "LİNK / DOSYA", "リンク")
        urlrow = tk.Frame(root, bg=P["bg"])
        urlrow.pack(fill="x")
        self.entry(urlrow, 60, self.v["url"]).pack(side="left", fill="x", expand=True, ipady=7)
        self.btn(urlrow, "DOSYA SEÇ", self.pick_file).pack(side="left", padx=(8, 0))
        self.btn(urlrow, "BİLGİ GETİR", self.fetch_meta).pack(side="left", padx=(8, 0))
        self.btn(urlrow, "DİNLE & İŞARETLE ▶", self.open_studio, primary=True).pack(side="left", padx=(8, 0))

        # 02 Bilgi
        self.section(root, "02", "BİLGİ", "情報")
        info = tk.Frame(root, bg=P["bg"])
        info.pack(fill="x")
        fields = [("SANATÇI  アーティスト", "artist", 22), ("ŞARKI  曲名", "title", 24), ("YIL  年", "year", 6),
                  ("TÜR  ジャンル", "genre", 18), ("ÜLKE  国", "country", 12)]
        for i, (txt, key, w) in enumerate(fields):
            self.small(info, txt).grid(row=0, column=i, sticky="w", padx=(0 if i == 0 else 8, 0))
            self.entry(info, w, self.v[key]).grid(row=1, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0),
                                                  pady=(3, 0), ipady=6)
            info.columnconfigure(i, weight=1 if i in (0, 1, 3) else 0)
        self.target = tk.Label(root, text="", bg=P["bg"], fg=P["muted"], font=self.FS, anchor="w")
        self.target.pack(fill="x", pady=(6, 0))
        self.small(root, "Boş bırakırsan sanatçı, şarkı, yıl, tür ve ülke videodan otomatik doldurulur.",
                   anchor="w").pack(fill="x")

        # 03 Crop'lar
        top = self.section(root, "03", "CROP'LAR", "切り取り")
        self.btn(top, "＋ CROP EKLE  追加", self.add_row, primary=True).pack(side="right")
        hdr = tk.Frame(root, bg=P["bg"])
        hdr.pack(fill="x")
        setup_cols(hdr)
        for col, text in ((0, "BAŞLA  開始"), (2, "BİTİŞ  終了"), (3, "BÖLÜM ADI  区間"), (4, "VİBE / NOT  感")):
            tk.Label(hdr, text=text, bg=P["bg"], fg=P["muted"], font=self.FS, anchor="w").grid(row=0, column=col, sticky="w")
        wrap = tk.Frame(root, bg=P["bg"])
        wrap.pack(fill="x", pady=(3, 0))
        self.canvas = tk.Canvas(wrap, bg=P["bg"], highlightthickness=0, height=46)
        self.sb = tk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side="left", fill="x", expand=True)
        self.rows_frame = tk.Frame(self.canvas, bg=P["bg"])
        self.win = self.canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.rows_frame.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))

        def _on_wheel(e):
            if len(self.rows) <= MAXROWS:
                return
            w = e.widget
            while w is not None:
                if w is self.canvas or w is self.rows_frame:
                    self.canvas.yview_scroll(int(-e.delta / 120), "units")
                    return
                w = getattr(w, "master", None)

        self.bind("<MouseWheel>", _on_wheel)

        # Başlat
        bar = tk.Frame(root, bg=P["bg"])
        bar.pack(fill="x", pady=(16, 0))
        self.go = self.btn(bar, "BAŞLAT ▶  開始", self.start, primary=True)
        self.go.config(font=self.FBIG, padx=28, pady=10)
        self.go.pack(side="left")
        self.status = tk.Label(bar, text=self.status_text, bg=P["bg"], fg=P["muted"], font=self.F)
        self.status.pack(side="left", padx=16)
        self.upd_btn = self.btn(bar, "", self.restart, primary=True)
        if self.update_ready:
            self.upd_btn.config(text=f"GÜNCELLEME v{self.update_ready}  ·  YENİDEN BAŞLAT")
            self.upd_btn.pack(side="right")
        tk.Label(bar, text=f"v{VERSION}", bg=P["bg"], fg=P["muted"], font=self.FS).pack(side="right", padx=(0, 10))

        # 04 Kayıt
        self.section(root, "04", "KAYIT", "記録")
        self.log = tk.Text(root, height=9, bg=P["field"], fg=P["ink"], relief="flat", bd=0, font=self.F, wrap="word",
                           state="disabled", padx=12, pady=10, highlightthickness=1, highlightbackground=P["line"])
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("ok", foreground=P["ok"])
        self.log.tag_config("err", foreground=P["err"])
        self.log.tag_config("dim", foreground=P["muted"])

    # --------------------------------------------------------------- temalar
    def _swatches(self, parent):
        for key, th in THEMES.items():
            c = tk.Canvas(parent, width=24, height=24, bg=P["bg"], highlightthickness=0, cursor="hand2")
            sel = key == self.theme_key
            c.create_rectangle(2, 2, 22, 22, fill=th["bg"], outline=P["accent"] if sel else th["line"],
                               width=2 if sel else 1)
            c.create_oval(8, 8, 16, 16, fill=th["accent"], outline="")
            c.bind("<Button-1>", lambda _e, k=key: self.set_theme(k))
            c.pack(side="left", padx=2)
        t = THEMES[self.theme_key]
        tk.Label(parent, text=f"  {t['name']} {t['jp']}", bg=P["bg"], fg=P["muted"], font=self.FS).pack(side="left")

    def set_theme(self, key):
        if key == self.theme_key:
            return
        self.theme_key = key
        P.update(THEMES[key])
        save_theme(key)
        saved = [r.values() for r in self.rows]
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.rows = []
        self.configure(bg=P["bg"])
        self._build()
        for vals in saved or [("", "", "", "")]:
            row = self.add_row()
            for var, val in zip((row.start, row.end, row.section, row.vibe), vals):
                var.set(val)
        for text, tag in self.log_lines:
            self.write(text, tag, _store=False)
        if self.busy:
            self.go.config(state="disabled", text="ÇALIŞIYOR …")
        self._update_target()
        self._titlebar()
        for w in list(self.windows):
            try:
                w.rebuild()
            except tk.TclError:
                self.windows.remove(w)

    def _titlebar(self):
        """Windows 11: başlık çubuğunu temaya uydur (koyu mod + renk)."""
        if sys.platform != "win32":
            return
        try:
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            dwm = ctypes.windll.dwmapi

            def put(attr, value):
                v = ctypes.c_int(value)
                dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

            def colorref(hex_color):  # 0x00BBGGRR
                h = hex_color.lstrip("#")
                return int(h[4:6] + h[2:4] + h[0:2], 16)

            put(20, 1 if P["dark"] else 0)
            put(35, colorref(P["bg"]))
            put(36, colorref(P["ink"]))
        except Exception:
            pass

    # ------------------------------------------------------------ crop rows
    def add_row(self):
        row = CropRow(self.rows_frame, self, self.remove_row)
        row.pack(fill="x", pady=2)
        self.rows.append(row)
        self._resize_rows()
        self.update_idletasks()
        self.canvas.yview_moveto(1.0)
        return row

    def remove_row(self, row):
        if len(self.rows) == 1:
            for var in (row.start, row.end, row.section, row.vibe):
                var.set("")
            return
        self.rows.remove(row)
        row.destroy()
        self._resize_rows()

    def _resize_rows(self):
        n = len(self.rows)
        self.canvas.config(height=min(n, MAXROWS) * 42 + 4)
        if n > MAXROWS:
            self.sb.pack(side="right", fill="y")
        else:
            self.sb.pack_forget()

    # --------------------------------------------------------------- helpers
    def _update_target(self):
        genre, country = self.v["genre"].get().strip(), self.v["country"].get().strip()
        if genre:
            self.target.config(text=f"→ klasör:  {folder_name(broad_genre(genre))} / {folder_name(country) or 'Diger'} / <şarkı>")
        else:
            self.target.config(text="→ klasör:  <ana tür> / <ülke> / <şarkı>")

    def write(self, text, tag=None, _store=True):
        if _store:
            self.log_lines = (self.log_lines + [(text, tag)])[-300:]
        self.log.config(state="normal")
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.config(state="disabled")

    def _pump(self):
        try:
            while True:
                kind, *rest = self.q.get_nowait()
                if kind == "log":
                    msg = rest[0]
                    self.write(msg, "ok" if msg.startswith(("✔", "🎉")) else "err" if msg.startswith("✘")
                               else "dim" if msg.endswith("…") else None)
                elif kind == "conn":
                    self.set_conn(rest[0])
                elif kind == "meta":
                    src_url, resolved_url, data = rest
                    self.resolved[src_url] = resolved_url
                    if media.clean_src(self.v["url"].get()) == src_url:
                        for k, val in data.items():
                            if val and not self.v[k].get().strip():
                                self.v[k].set(val)
                        self.set_status("bilgiler getirildi")
                elif kind == "meta_err":
                    src_url, msg = rest
                    self.write(f"✘ Bilgi alınamadı: {msg}", "err")
                    if self.last_fetched == src_url:
                        self.last_fetched = ""
                    if media.clean_src(self.v["url"].get()) == src_url:
                        self.set_status("bilgi alınamadı")
                elif kind == "update":
                    self.update_ready = rest[0]
                    self.upd_btn.config(text=f"GÜNCELLEME v{rest[0]}  ·  YENİDEN BAŞLAT")
                    self.upd_btn.pack(side="right")
                    self.write(f"✔ Yeni sürüm hazır: v{rest[0]}. Yeniden başlatınca devreye girer.", "ok")
                    if self._can_auto_restart():
                        self.restart()
                elif kind == "done":
                    self._finish(*rest)
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def _can_auto_restart(self) -> bool:
        """Yalnız kurulu uygulama, açılışın ilk dakikasında ve kullanıcı henüz bir şeye başlamadıysa."""
        return (getattr(sys, "frozen", False) and time.monotonic() - self.opened_at < 60 and not self.busy
                and not self.windows and not any(v.get().strip() for v in self.v.values())
                and not any(any(r.values()) for r in self.rows))

    def set_status(self, text):
        self.status_text = text
        self.status.config(text=text)

    def set_conn(self, text):
        self.conn_text = text
        self.conn.config(text=text, fg=P["ok"] if "bağlı" in text and "değil" not in text else P["accent"])

    def say(self, msg):  # thread'lerden güvenli log
        self.q.put(("log", msg))

    # ------------------------------------------------------ Stüdyo / Kütüphane
    def get_player(self):
        if self.player is None:
            try:
                from samplevault.player import Player
                self.player = Player()
            except Exception:  # noqa: BLE001
                messagebox.showinfo("Ses motoru yok", "Bu özellik için Sample Vault'un güncel kurulum dosyası gerekli "
                                    "(sesi çalan bileşen bu sürümde yok).\n\nİndir: "
                                    "https://chefchef02.github.io/sample-vault/")
                return None
        return self.player

    def open_studio(self):
        url = media.clean_src(self.v["url"].get())
        if not (url.startswith("http") or media.is_local(url)):
            messagebox.showwarning("Link", "Önce YouTube linkini yapıştır ya da DOSYA SEÇ ile bir ses dosyası aç.")
            return
        if self.studio is not None and self.studio.winfo_exists():
            self.studio.lift()
            return
        if self.get_player() is None:
            return
        from samplevault.studio import Studio
        self.studio = Studio(self, url)
        self.windows.append(self.studio)

    def open_pads(self):
        if self.pads is not None and self.pads.winfo_exists():
            self.pads.lift()
            self.pads.focus_set()
            return
        try:  # eski kurulumlarda numpy/miniaudio olmayabilir
            import miniaudio  # noqa: F401
            from samplevault.pads import Pads
        except ImportError:
            messagebox.showinfo("Ses motoru yok", "Bu özellik için Sample Vault'un güncel kurulum dosyası gerekli "
                                "(sesi çalan bileşen bu sürümde yok).\n\nİndir: "
                                "https://chefchef02.github.io/sample-vault/")
            return
        if self.player is not None:
            self.player.pause()
        self.pads = Pads(self)
        self.windows.append(self.pads)

    def open_library(self):
        if self.library is not None and self.library.winfo_exists():
            self.library.lift()
            return
        from samplevault.studio import Library
        self.library = Library(self)
        self.windows.append(self.library)

    def add_crop_values(self, start: str, end: str):
        row = next((r for r in self.rows if not r.start.get().strip() and not r.end.get().strip()), None)
        if row is None:
            row = self.add_row()
        row.start.set(start)
        row.end.set(end)

    def crop_ranges(self):
        from samplevault.models import parse_time
        out = []
        for r in self.rows:
            try:
                a, b = parse_time(norm_time(r.start.get())), parse_time(norm_time(r.end.get()))
                if b > a:
                    out.append((a, b))
            except ValueError:
                pass
        return out

    def pick_file(self):
        try:
            from tkinter import filedialog
        except ImportError:  # v1.1.0 ve öncesi kurulumlarda bu bileşen paketlenmemiş
            messagebox.showinfo("Dosya seç", "Bu kurulumda dosya seçme penceresi yok.\n\n"
                                "Dosyaya Shift + sağ tık → 'Yol olarak kopyala', sonra LİNK / DOSYA kutusuna yapıştır.\n\n"
                                "Pencere için güncel kurulum dosyasını indirebilirsin: "
                                "https://chefchef02.github.io/sample-vault/")
            return
        exts = " ".join("*" + e for e in sorted(media.AUDIO_EXTS))
        path = filedialog.askopenfilename(title="Ses dosyası seç", parent=self,
                                          filetypes=[("Ses dosyaları", exts), ("Tüm dosyalar", "*.*")])
        if path:
            self.last_fetched = ""
            self.v["url"].set(path.replace("/", "\\"))

    def open_folder(self):
        config.VAULT.mkdir(parents=True, exist_ok=True)
        os.startfile(str(config.VAULT))

    def open_sheet(self):
        from samplevault.google_api import State
        url = State().data.get("sheet_url")
        if url:
            webbrowser.open(url)
        else:
            messagebox.showinfo("Liste", "Henüz bir tablo yok. İlk crop eklenince oluşur.")

    # ---------------------------------------------------------------- backend
    def _init_backend(self):
        try:
            media.cleanup_cache()
        except Exception:  # noqa: BLE001
            pass
        try:  # eski arşivdeki webm/m4a tam şarkıları MP3'e çevir (Ableton uyumlu)
            media.convert_archive_fulls()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._connect()
        finally:
            self.ready.set()
        log = self.say
        while True:  # güncelleme: açılışta hemen, sonra açık kaldıkça (ağ yoksa sessizce geçer)
            try:
                new = updater.check(log)
                if new:
                    self.q.put(("update", new))
            except Exception:  # noqa: BLE001
                pass
            log = lambda _m: None  # noqa: E731  tekrar denemeleri kayda yazılmasın
            time.sleep(updater.APP_EVERY)

    def reconnect(self):
        if "bağlı" in self.conn_text and "değil" not in self.conn_text or self.busy:
            return
        self.set_conn("google: bağlanıyor…")
        threading.Thread(target=self._connect, daemon=True).start()

    def restart(self):
        import subprocess
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(HERE / "app.py")]
        subprocess.Popen(cmd, cwd=str(HERE))
        self.destroy()
        os._exit(0)

    def _connect(self):
        try:
            media.ensure_tools()
        except RuntimeError:
            self.q.put(("conn", "ffmpeg kuruluyor…"))
            self.say("ffmpeg bulunamadı; otomatik kuruluyor (birkaç dakika sürebilir)…")
            try:
                media.install_ffmpeg()
                media.ensure_tools()
                self.say("✔ ffmpeg kuruldu")
            except Exception as e:  # noqa: BLE001
                self.q.put(("conn", "ffmpeg eksik"))
                self.say(f"✘ ffmpeg kurulamadı: {e}")
                return
        try:
            from samplevault.google_api import Google, State
            if not Google.available():
                self.q.put(("conn", "google kapalı (yerel)"))
                return
            if not Google.signed_in():
                self.q.put(("conn", "google: tarayıcıda izin ver…"))
                self.say("Tarayıcıda Google izin penceresi açıldı. Hesabını seçip izin ver.")
            self.state = State()
            self.google = Google(self.state)
            self.q.put(("conn", "google bağlı"))
        except Exception as e:  # noqa: BLE001
            self.google = None
            self.q.put(("conn", "google bağlı değil · tıkla"))
            self.say(f"✘ Google bağlantısı kurulamadı: {e}")

    def _url_changed(self, *_):
        if self._debounce:
            self.after_cancel(self._debounce)
        url = media.clean_src(self.v["url"].get())
        if (url.startswith("http") or media.is_local(url)) and url != self.last_fetched:
            self._debounce = self.after(700, self.fetch_meta)

    def fetch_meta(self):
        url = media.clean_src(self.v["url"].get())
        if not (url.startswith("http") or media.is_local(url)):
            messagebox.showwarning("Link", "Önce YouTube linkini yapıştır ya da DOSYA SEÇ ile bir ses dosyası aç.")
            return
        if url == self.last_fetched and self.v["artist"].get():
            return
        self.last_fetched = url
        self.set_status("video bilgileri okunuyor…")

        def work():
            try:
                m = media.fetch_meta(url)
                self.q.put(("meta", url, m.get("resolved_url") or url,
                            {"artist": m["artist"], "title": m["title"], "year": str(m["year"] or ""),
                             "genre": m["genre"], "country": m["country"]}))
            except Exception as e:  # noqa: BLE001
                self.q.put(("meta_err", url, media.explain(e)))
        threading.Thread(target=work, daemon=True).start()

    def start(self):
        if self.busy:
            return
        url = media.clean_src(self.v["url"].get())
        if not (url.startswith("http") or media.is_local(url)):
            messagebox.showwarning("Link", "YouTube linkini yapıştır ya da DOSYA SEÇ ile bir ses dosyası aç.")
            return
        genre = self.v["genre"].get().strip()
        if re.match(r"(?i)https?:|www\.", genre):
            messagebox.showwarning("Tür", "Tür alanına link yazılmış. Linki üstteki LİNK kutusuna yapıştır.")
            return
        crops = [r.values() for r in self.rows if r.values()[0] or r.values()[1]]
        if not crops:
            messagebox.showwarning("Crop", "En az bir crop için başlangıç ve bitiş yaz.")
            return
        if not self.ready.is_set():
            messagebox.showinfo("Bekle", "Bağlantılar kuruluyor, birkaç saniye sonra tekrar dene.")
            return

        meta = {k: self.v[k].get().strip() for k in ("artist", "title", "year", "genre", "country")}
        self.busy = True
        self.go.config(state="disabled", text="ÇALIŞIYOR …")
        self.set_status("işleniyor…")
        threading.Thread(target=self._work, args=(url, meta, crops), daemon=True).start()

    def _work(self, url, meta, crops):
        ok, errors = 0, []
        try:
            src_url = self.resolved.get(url) or media.resolve_url(url)[0]
            self.resolved[url] = src_url
            if not all(meta[k] for k in ("artist", "title", "year", "genre")):
                self.say("Video bilgileri okunuyor…")
                m = media.fetch_meta(src_url)
                for k in ("artist", "title", "genre", "country"):
                    meta[k] = meta[k] or m[k]
                meta["year"] = meta["year"] or str(m["year"] or "")
                self.say(f"→ {meta['artist']} - {meta['title']} ({meta['year']})  ·  {meta['genre'] or '?'}  ·  {meta['country'] or '?'}")
                self.q.put(("meta", url, src_url, {k: meta[k] for k in ("artist", "title", "year", "genre", "country")}))
            if not meta["genre"]:
                raise ValueError("Tür bulunamadı; TÜR kutusuna elle yaz (örn Jazz, Pop, Rock).")
            samples = []
            for i, (s, e, section, vibe) in enumerate(crops, 1):
                samples.append(Sample.from_dict({
                    "url": src_url, "artist": clean(meta["artist"]), "title": clean(meta["title"]),
                    "year": meta["year"], "genre": meta["genre"], "country": meta["country"],
                    "src_cache": self.src_cache.get(url, "") or (url if media.is_local(url) else ""),
                    "start": norm_time(s), "end": norm_time(e),
                    "section": section or f"Chop {i}", "vibe": vibe,
                }))
            if not samples[0].resolved:
                raise ValueError("Sanatçı, şarkı ve yıl belirlenemedi; elle doldur.")
            ok, errors = run_samples(samples, self.google, self.state, self.say)
        except Exception as e:  # noqa: BLE001
            errors.append(media.explain(e))
            self.say(f"✘ {media.explain(e)}")
        self.q.put(("done", ok, errors))

    def _finish(self, ok, errors):
        self.busy = False
        self.go.config(state="normal", text="BAŞLAT ▶  開始")
        if errors:
            self.set_status(f"{ok} tamam, {len(errors)} hata")
            self.write(f"bitti: {ok} başarılı, {len(errors)} hatalı.", "err")
        else:
            self.set_status("tamamlandı!")
            self.write("🎉 Tamamlandı! Sıradaki şarkı için formu temizledim.", "ok")
            self.last_fetched = ""
            for k in self.v:
                self.v[k].set("")
            for r in list(self.rows):
                self.remove_row(r)


COLS = (88, 22, 88, 210, 0, 30)  # piksel; 0 = esneyen sütun


def setup_cols(frame):
    for i, w in enumerate(COLS):
        frame.columnconfigure(i, minsize=w, weight=1 if w == 0 else 0)


class CropRow(tk.Frame):
    def __init__(self, master, app: App, on_remove):
        super().__init__(master, bg=P["bg"])
        setup_cols(self)
        self.start, self.end = tk.StringVar(), tk.StringVar()
        self.section, self.vibe = tk.StringVar(), tk.StringVar()
        app.entry(self, 1, self.start).grid(row=0, column=0, sticky="ew", ipady=6)
        tk.Label(self, text="→", bg=P["bg"], fg=P["muted"], font=app.F).grid(row=0, column=1)
        app.entry(self, 1, self.end).grid(row=0, column=2, sticky="ew", ipady=6)
        app.entry(self, 1, self.section).grid(row=0, column=3, sticky="ew", padx=(8, 0), ipady=6)
        app.entry(self, 1, self.vibe).grid(row=0, column=4, sticky="ew", padx=(8, 0), ipady=6)
        tk.Button(self, text="✕", command=lambda: on_remove(self), bg=P["bg"], fg=P["muted"], relief="flat", bd=0,
                  activebackground=P["bg"], activeforeground=P["accent"], cursor="hand2", font=app.FB
                  ).grid(row=0, column=5)

    def values(self):
        return (self.start.get().strip(), self.end.get().strip(),
                self.section.get().strip(), self.vibe.get().strip())


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SampleVault.App")
        except Exception:
            pass
    if sys.stdout is None:  # pythonw'de konsol yok; yt-dlp vb. yazmaya çalışırsa patlamasın
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    App().mainloop()


if __name__ == "__main__":
    main()
