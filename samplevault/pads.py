"""Klavye Sampler penceresi: chop'ları bilgisayar klavyesinden çal (Ableton Simpler'ın dilimleme modu gibi).
Renkler/yazı tipleri ana uygulamadan gelir; tema değişince `rebuild()` çağrılır."""
from __future__ import annotations

import ctypes
import queue
import sys
import threading
import tkinter as tk

from . import analysis, config, sampler

COLS = 4
_NAMED = {13: "ENTER", 33: "PGUP", 34: "PGDN", 35: "END", 36: "HOME", 37: "←", 38: "↑", 39: "→", 40: "↓",
          45: "INS"}


def key_name(code: int | None) -> str:
    """Tuş kodunun klavyede yazan karşılığı (Türkçe Q'da 186 = Ş, 222 = İ, 73 = ı/I)."""
    if not code:
        return "—"
    if code in _NAMED:
        return _NAMED[code]
    if 96 <= code <= 105:
        return f"NUM {code - 96}"
    if 112 <= code <= 123:
        return f"F{code - 111}"
    if sys.platform == "win32":
        u, buf = ctypes.windll.user32, ctypes.create_unicode_buffer(8)
        # ToUnicode: tuşun etkin klavyede yazdığı harf (4 = klavye durumunu değiştirme)
        if u.ToUnicode(code, u.MapVirtualKeyW(code, 0), (ctypes.c_ubyte * 256)(), buf, 8, 4) and buf[0] > " ":
            turkish = u.VkKeyScanW(ord("ı")) & 0xFFFF != 0xFFFF  # Türkçe klavyede i → İ, ı → I
            return "İ" if turkish and buf[0] == "i" else buf[0].upper()
    return chr(code) if code < 128 and chr(code).isalnum() else f"#{code}"


class Pads(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Klavye Sampler  鍵盤")
        self.geometry("1120x680+70+55")
        self.minsize(960, 520)
        try:
            self.iconbitmap(str(config.APP_DIR / "assets" / "icon.ico"))
        except tk.TclError:
            pass
        self.engine = sampler.Sampler()
        self.keymap = sampler.KeyMap()
        self.q: queue.Queue = queue.Queue()
        self.songs: list[dict] = []
        self.shown: list[dict] = []
        self.song: dict | None = None
        self.chops: list[tuple[str, object]] = []  # (kimlik, yol)
        self.pcm: dict = {}
        self.keys: dict = {}
        self.pads: dict = {}          # kimlik -> (kutu, etiketler, tuş etiketi)
        self.held: dict = {}          # basılı tuş kodu -> kimlik
        self.learning: str | None = None
        self.lit: frozenset = frozenset()
        self.msg = ""
        self.search = tk.StringVar()
        self._build()
        self.search.trace_add("write", lambda *_: self._fill_songs())
        self.bind("<KeyPress>", self._key_down)
        self.bind("<KeyRelease>", self._key_up)
        self.bind("<MouseWheel>", self._wheel)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(30, self._tick)
        try:
            self.engine.open()
        except Exception as e:  # noqa: BLE001
            self._say(f"Ses aygıtı açılamadı: {e}")
        self.refresh()
        self.focus_set()

    # ----------------------------------------------------------------- arayüz
    def _build(self):
        app, P = self.app, self.app.P
        self.configure(bg=P["bg"])
        for w in self.winfo_children():
            w.destroy()
        self.pads, self.lit = {}, frozenset()
        root = tk.Frame(self, bg=P["bg"])
        root.pack(fill="both", expand=True, padx=22, pady=16)
        head = tk.Frame(root, bg=P["bg"])
        head.pack(fill="x")
        tk.Label(head, text="03", bg=P["bg"], fg=P["accent"], font=app.FB).pack(side="left")
        tk.Label(head, text="  KLAVYE SAMPLER", bg=P["bg"], fg=P["ink"], font=app.FB).pack(side="left")
        tk.Label(head, text="  鍵盤サンプラー", bg=P["bg"], fg=P["muted"], font=app.F).pack(side="left")
        app.btn(head, "KAPAT ✕", self.close).pack(side="right")
        app.btn(head, "YENİLE", self.refresh).pack(side="right", padx=8)

        bar = tk.Frame(root, bg=P["bg"])
        bar.pack(fill="x", pady=(12, 10))
        self.gate_btn = app.btn(bar, "", lambda: self._toggle_option("gate"))
        self.gate_btn.pack(side="left")
        self.mono_btn = app.btn(bar, "", lambda: self._toggle_option("mono"))
        self.mono_btn.pack(side="left", padx=6)
        app.btn(bar, "■ SUSTUR  [boşluk]", self.stop_all).pack(side="left")
        app.btn(bar, "STOK TUŞLARA DÖN", self.reset_keys).pack(side="right")
        self._label_options()

        self.msg_lbl = tk.Label(root, text=self.msg, bg=P["bg"], fg=P["muted"], font=app.FS, anchor="w")
        self.msg_lbl.pack(side="bottom", fill="x", pady=(8, 0))

        body = tk.Frame(root, bg=P["bg"])
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=P["bg"])
        left.pack(side="left", fill="y", padx=(0, 14))
        tk.Label(left, text="ŞARKILAR  曲", bg=P["bg"], fg=P["muted"], font=app.FS, anchor="w").pack(fill="x")
        app.entry(left, 30, self.search).pack(fill="x", ipady=5, pady=(3, 6))
        self.listbox = tk.Listbox(left, width=30, bg=P["field"], fg=P["ink"], relief="flat", bd=0, font=app.F,
                                  highlightthickness=1, highlightbackground=P["line"], highlightcolor=P["ink"],
                                  selectbackground=P["accent"], selectforeground=P["accent_fg"],
                                  activestyle="none", exportselection=False)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._pick())

        right = tk.Frame(body, bg=P["bg"])
        right.pack(side="left", fill="both", expand=True)
        self.song_lbl = tk.Label(right, text="", bg=P["bg"], fg=P["ink"], font=app.FB, anchor="w")
        self.song_lbl.pack(fill="x", pady=(0, 6))
        self.cv = tk.Canvas(right, bg=P["bg"], highlightthickness=0)
        sb = tk.Scrollbar(right, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)
        self.grid_frame = tk.Frame(self.cv, bg=P["bg"])
        win = self.cv.create_window((0, 0), window=self.grid_frame, anchor="nw")
        self.grid_frame.bind("<Configure>", lambda _e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(win, width=e.width))
        self._fill_songs()
        self._draw_pads()

    def rebuild(self):
        self.learning = None
        self._build()

    def _say(self, text: str):
        self.msg = text
        self.msg_lbl.config(text=text)

    def _label_options(self):
        self.gate_btn.config(text="TETİK: BASILI TUT" if self.keymap.gate else "TETİK: TEK ATIŞ")
        self.mono_btn.config(text="TEK SES" if self.keymap.mono else "ÇOK SES")

    def _toggle_option(self, name: str):
        self.stop_all()
        self.keymap.set_option(name, not getattr(self.keymap, name))
        self._label_options()
        hint = {"gate": ("Tuş basılıyken çalar, bırakınca susar.", "Tuşa bir kez bas: chop sonuna kadar çalar."),
                "mono": ("Yeni tuş öncekini keser.", "Chop'lar üst üste çalar.")}[name]
        self._say(hint[0] if getattr(self.keymap, name) else hint[1])

    def _fill_songs(self):
        text = self.search.get().strip().lower()
        self.shown = [s for s in self.songs if text in s["name"].lower() or text in s["rel"].lower()]
        self.listbox.delete(0, "end")
        for i, s in enumerate(self.shown):
            self.listbox.insert("end", f" {s['name']}  ({len(s['chops'])})")
            if self.song and s["rel"] == self.song["rel"]:
                self.listbox.selection_set(i)
                self.listbox.see(i)

    def _draw_pads(self):
        app, P = self.app, self.app.P
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.pads, self.lit = {}, frozenset()
        self.song_lbl.config(text=self.song["name"] if self.song else "")
        if not self.chops:
            tk.Label(self.grid_frame, bg=P["bg"], fg=P["muted"], font=app.F, justify="left",
                     text="Henüz chop yok.\nAna pencereden bir şarkı kesince burada görünür.").grid(sticky="w")
            return
        for c in range(COLS):
            self.grid_frame.columnconfigure(c, weight=1, uniform="pad")
        for n, (cid, path) in enumerate(self.chops):
            section, detail = sampler.describe(path)
            box = tk.Frame(self.grid_frame, bg=P["field"], highlightthickness=1, highlightbackground=P["line"],
                           cursor="hand2")
            box.grid(row=n // COLS, column=n % COLS, sticky="nsew", padx=(0, 8), pady=(0, 8))
            key = tk.Label(box, bg=P["field"], fg=P["accent"], font=app.FT, anchor="w")
            key.pack(fill="x", padx=10, pady=(8, 0))
            name = tk.Label(box, text=section[:22], bg=P["field"], fg=P["ink"], font=app.FB, anchor="w")
            name.pack(fill="x", padx=10)
            info = tk.Label(box, text=detail, bg=P["field"], fg=P["muted"], font=app.FS, anchor="w")
            info.pack(fill="x", padx=10)
            change = app.btn(box, "TUŞ DEĞİŞTİR", lambda i=cid: self.learn(i))
            change.config(font=app.FS, padx=6, pady=3)
            change.pack(anchor="w", padx=10, pady=(6, 9))
            for w in (box, key, name, info):
                w.bind("<ButtonPress-1>", lambda _e, i=cid: (self.focus_set(), self._on(i)))
                w.bind("<ButtonRelease-1>", lambda _e, i=cid: self.engine.note_off(i))
            self.pads[cid] = (box, (key, name, info), key)
        self._label_keys()

    def _label_keys(self):
        for cid, (_box, _labels, key) in self.pads.items():
            key.config(text="TUŞA BAS…" if cid == self.learning else key_name(self.keys.get(cid)))

    def _paint(self, cid: str, on: bool):
        P = self.app.P
        box, labels, key = self.pads[cid]
        bg = P["accent"] if on else P["field"]
        box.config(bg=bg)
        for w in labels:
            fg = P["accent_fg"] if on else P["accent"] if w is key else P["ink"] if w is labels[1] else P["muted"]
            w.config(bg=bg, fg=fg)

    # ------------------------------------------------------------------- veri
    def refresh(self):
        self._say("Arşiv taranıyor…")

        def work():
            try:
                self.q.put(("songs", sampler.scan_songs()))
            except OSError as e:
                self.q.put(("msg", f"Arşiv okunamadı: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _pick(self):
        sel = self.listbox.curselection()
        if sel and (self.song is None or self.shown[sel[0]]["rel"] != self.song["rel"]):
            self.load_song(self.shown[sel[0]])
        self.focus_set()  # yazı kutusunda kalmasın: tuşlar pad'leri çalsın

    def load_song(self, song: dict):
        self.stop_all()
        self.song, self.learning, self.pcm = song, None, {}
        self.chops, seen = [], set()
        for path in song["chops"]:
            cid = sampler.chop_id(path)
            if cid in seen:  # aynı aralık farklı analiz etiketiyle iki kez kesilmişse ikisi de ayrı pad olsun
                cid = path.name
            seen.add(cid)
            self.chops.append((cid, path))
        self.keys = self.keymap.keys(song["rel"], [c for c, _ in self.chops])
        self._draw_pads()
        self.cv.yview_moveto(0)
        self._say("Chop'lar yükleniyor…")
        chops, pcm = list(self.chops), self.pcm

        def work():
            failed = 0
            for cid, path in chops:
                if pcm is not self.pcm:  # başka şarkıya geçildi
                    return
                try:
                    pcm[cid] = analysis.decode(path, sr=sampler.RATE, channels=2)
                except Exception:  # noqa: BLE001
                    failed += 1
            self.q.put(("loaded", pcm, failed))
        threading.Thread(target=work, daemon=True).start()

    # --------------------------------------------------------------- çalma
    def _on(self, cid: str):
        data = self.pcm.get(cid)
        if data is not None and len(data):
            self.engine.note_on(cid, data, gate=self.keymap.gate, mono=self.keymap.mono)

    def stop_all(self):
        self.held.clear()
        self.engine.stop_all()

    def learn(self, cid: str):
        self.stop_all()
        self.learning = None if self.learning == cid else cid
        self._label_keys()
        self._say("Atamak istediğin tuşa bas  ·  Esc: vazgeç  ·  Delete: tuşu kaldır" if self.learning else "")
        self.focus_set()

    def reset_keys(self):
        if not self.song:
            return
        self.stop_all()
        self.learning = None
        self.keymap.reset(self.song["rel"])
        self.keys = self.keymap.keys(self.song["rel"], [c for c, _ in self.chops])
        self._label_keys()
        self._say("Bu şarkının tuşları stok dizilime döndü.")

    def _finish_learn(self, code: int):
        cid, ids = self.learning, [c for c, _ in self.chops]
        if code == 27:  # Esc
            text = ""
        elif code in (8, 46):  # Backspace / Delete
            self.keymap.assign(self.song["rel"], cid, None, ids)
            text = "Tuş kaldırıldı."
        elif code in sampler.RESERVED_KEYS:
            self._say("Bu tuş atanamaz; başka bir tuşa bas  ·  Esc: vazgeç")
            return
        else:
            other = self.keymap.assign(self.song["rel"], cid, code, ids)
            text = f"{key_name(code)} atandı ve kaydedildi." + ("  Diğer pad ile tuşlar yer değiştirdi." if other else "")
        self.learning = None
        self.keys = self.keymap.keys(self.song["rel"], ids)
        self._label_keys()
        self._say(text)

    def _key_down(self, e):
        if isinstance(e.widget, tk.Entry) or e.state & 0x20004:  # arama kutusu, Ctrl/Alt kısayolları
            return None
        code = e.keycode
        if self.learning:
            self.held[code] = None  # tuş basılı kalırsa yeni atanan pad'i hemen çalmasın
            self._finish_learn(code)
            return "break"
        if code in (27, 32):
            self.stop_all()
            return "break"
        if code in self.held:  # Windows basılı tuşu tekrar tekrar yollar
            return "break"
        cid = next((i for i, k in self.keys.items() if k == code), None)
        if cid is None:
            return None
        self.held[code] = cid
        self._on(cid)
        return "break"

    def _key_up(self, e):
        cid = self.held.pop(e.keycode, None)
        if cid:
            self.engine.note_off(cid)

    def _wheel(self, e):
        if e.widget is not self.listbox and self.grid_frame.winfo_reqheight() > self.cv.winfo_height():
            self.cv.yview_scroll(int(-e.delta / 120), "units")
        return "break"  # ana penceredeki crop listesi de kaymasın

    def _tick(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                kind, *a = self.q.get_nowait()
                if kind == "msg":
                    self._say(a[0])
                elif kind == "songs":
                    self.songs = a[0]
                    cur = next((s for s in self.songs if self.song and s["rel"] == self.song["rel"]), None)
                    target = cur or (self.songs[0] if self.songs else None)
                    if target:
                        self.load_song(target)
                    else:
                        self.song, self.chops, self.keys = None, [], {}
                        self._draw_pads()
                        self._say(f"Arşivde chop bulunamadı: {config.VAULT}")
                    self._fill_songs()
                elif kind == "loaded" and a[0] is self.pcm:
                    self._say(f"{a[1]} chop açılamadı." if a[1] else
                              "Hazır — tuşlara bas ya da pad'e tıkla. Tuşunu değiştirmek için TUŞ DEĞİŞTİR.")
        except queue.Empty:
            pass
        if self.held:  # pencere odağı giderse bırakma olayı gelmez; ses takılı kalmasın
            try:
                focus = self.focus_get()
            except KeyError:
                focus = None
            if focus is None or focus.winfo_toplevel() is not self:
                for cid in self.held.values():
                    if cid:
                        self.engine.note_off(cid)
                self.held.clear()
        active = self.engine.active & self.pads.keys()
        for cid in active ^ self.lit:
            if cid in self.pads:
                self._paint(cid, cid in active)
        self.lit = frozenset(active)
        self.after(30, self._tick)

    def close(self):
        self.engine.close()
        if self in self.app.windows:
            self.app.windows.remove(self)
        self.app.pads = None
        self.destroy()
