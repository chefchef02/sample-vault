"""PyInstaller giriş noktası. Paketle gelen kodu veya (daha yeniyse) indirilmiş güncellemeyi çalıştırır.
Kullanıcı kendi bilgisayarında hiçbir şey yapmaz: güncellemeler arka planda iner, bir sonraki açılışta devreye girer."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

if False:  # PyInstaller'ın bağımlılıkları pakete almasını sağlar (hiç çalışmaz)
    import ctypes, queue, threading, tkinter, tkinter.font, tkinter.messagebox  # noqa: E401,F401
    import google.auth.transport.requests, google.oauth2.credentials  # noqa: E401,F401
    import google_auth_oauthlib.flow, googleapiclient.discovery, googleapiclient.http  # noqa: E401,F401
    import yt_dlp  # noqa: F401
    import numpy, miniaudio  # noqa: E401,F401  (Kesim Stüdyosu / BPM analizi)
    import tkinter.filedialog  # noqa: F401  (DOSYA SEÇ)
    import tkinter.ttk, subprocess, webbrowser, hashlib, zipfile, urllib.request, urllib.parse  # noqa: E401,F401
    import wave, functools, tempfile, shutil, dataclasses, collections  # noqa: E401,F401

CONFIG_DIR = Path(os.environ.get("SAMPLE_VAULT_CONFIG", Path.home() / ".sample_vault"))
UPDATES = CONFIG_DIR / "updates"


def _vt(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def _version_of(code_dir: Path) -> str:
    try:
        return re.search(r'VERSION\s*=\s*"([^"]+)"', (code_dir / "samplevault" / "version.py").read_text("utf-8")).group(1)
    except Exception:
        return "0"


def main() -> None:
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "app_code"
    if not bundled.exists():  # geliştirme: kaynak klasör
        bundled = Path(__file__).resolve().parent
    code = bundled
    try:
        st = json.loads((UPDATES / "updater.json").read_text("utf-8"))
        cand = Path(st.get("app_path", ""))
        if cand.exists() and (cand / "app.py").exists() and _vt(_version_of(cand)) > _vt(_version_of(bundled)):
            code = cand
        yt = Path(st.get("ytdlp_path", ""))
        if yt.exists():
            sys.path.insert(0, str(yt))  # güncel yt-dlp, paketteki kopyanın önüne geçer
    except Exception:
        pass
    sys.path.insert(0, str(code))
    os.chdir(code)
    if "--selftest" in sys.argv:
        return selftest()
    import app  # noqa: E402
    app.main()


def selftest() -> None:
    """Paketin sağlam olduğunu kontrol eder (SV_SELFTEST_OUT dosyasına yazar). Geliştirici/CI içindir."""
    import tempfile
    import traceback
    out = Path(os.environ.get("SV_SELFTEST_OUT", Path(tempfile.gettempdir()) / "sv_selftest.txt"))
    lines: list[str] = []
    try:
        import app  # noqa: F401
        import miniaudio
        import numpy as np
        import yt_dlp
        import googleapiclient.discovery  # noqa: F401
        import google_auth_oauthlib.flow  # noqa: F401
        import samplevault.studio  # noqa: F401
        import samplevault.pads  # noqa: F401
        import tkinter.filedialog  # noqa: F401
        import samplevault.version as v
        from samplevault import analysis
        from samplevault.player import Player
        lines += [f"app={app.__file__}", f"version={v.VERSION}", f"numpy={np.__version__}",
                  f"miniaudio={miniaudio.__version__}", f"yt_dlp={yt_dlp.version.__version__}"]
        pl = Player()
        pl.load(np.zeros((4410, 2), dtype=np.int16), 44100)
        pl.close()
        lines.append("player=OK")
        t = np.arange(22050 * 12) / 22050
        y = (np.sin(2 * np.pi * 220 * t) * 3000).astype(np.int16)
        lines.append(f"analiz={analysis.detect_key(y)}")
        lines.append("OK")
    except Exception:  # noqa: BLE001
        lines.append("HATA\n" + traceback.format_exc())
    out.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
