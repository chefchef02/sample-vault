"""Otomatik güncelleme: GitHub Release'indeki küçük kod paketini (code.zip) ve yt-dlp'yi indirir.
İndirilenler bir sonraki açılışta launcher.py tarafından kullanılır; kullanıcı bir şey yapmaz."""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import config
from .version import VERSION

UA = {"User-Agent": "SampleVault-Updater", "Accept": "application/vnd.github+json"}
YTDLP_EVERY = 6 * 3600  # saniye
APP_EVERY = 10 * 60  # uygulama açıkken yeni sürüme bakma aralığı (GitHub sınırı: saatte 60 istek)
STATE = config.UPDATES_DIR / "updater.json"


def vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in "".join(c if c.isdigit() or c == "." else "" for c in v).split(".") if p.isdigit())


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


ALLOWED_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")


def _download(url: str, dst: Path, sha256: str | None = None) -> None:
    """Yalnızca GitHub'dan ve yalnızca SHA-256 özeti doğrulanabilen dosyaları indirir."""
    from urllib.parse import urlparse
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise RuntimeError("Güvenilmeyen indirme adresi, güncelleme iptal edildi.")
    if not sha256:
        raise RuntimeError("Dosya özeti (SHA-256) yok, güncelleme iptal edildi.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]}),
                                timeout=60) as r, open(dst, "wb") as f:
        while chunk := r.read(1 << 16):
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest() != sha256.lower().removeprefix("sha256:"):
        dst.unlink(missing_ok=True)
        raise RuntimeError("İndirilen dosyanın özeti uyuşmuyor, güncelleme iptal edildi.")


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    config.UPDATES_DIR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, indent=2), encoding="utf-8")


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    root = dest.resolve()
    for m in zf.infolist():
        target = (dest / m.filename).resolve()
        if root != target and root not in target.parents:
            raise RuntimeError("Güvensiz zip içeriği.")
    zf.extractall(dest)


def update_app(log: Callable[[str], None] = lambda _m: None) -> str | None:
    """Yeni sürüm varsa indirir ve etkinleştirir; yeni sürüm numarasını döner."""
    rel = _get_json(f"https://api.github.com/repos/{config.GITHUB_REPO}/releases/latest")
    tag = rel["tag_name"].lstrip("v")
    st = _load()
    current = max([VERSION, st.get("app_version", "0")], key=vtuple)
    if vtuple(tag) <= vtuple(current):
        return None
    asset = next((a for a in rel.get("assets", []) if a["name"] == "code.zip"), None)
    if not asset:
        return None
    log(f"Güncelleme indiriliyor: v{tag}…")
    tmp = config.UPDATES_DIR / f"code-{tag}.zip"
    _download(asset["browser_download_url"], tmp, asset.get("digest"))
    dest = config.UPDATES_DIR / "app" / tag
    shutil.rmtree(dest, ignore_errors=True)
    with zipfile.ZipFile(tmp) as zf:
        _safe_extract(zf, dest)
    tmp.unlink(missing_ok=True)
    if not (dest / "app.py").exists() or not (dest / "samplevault" / "version.py").exists():
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError("Güncelleme paketi eksik.")
    st.update(app_version=tag, app_path=str(dest))
    _save(st)
    # eski sürümleri temizle (son 2 kalsın)
    olds = sorted((p for p in (config.UPDATES_DIR / "app").iterdir() if p.is_dir()), key=lambda p: vtuple(p.name))
    for p in olds[:-2]:
        shutil.rmtree(p, ignore_errors=True)
    return tag


def update_ytdlp(log: Callable[[str], None] = lambda _m: None) -> str | None:
    """YouTube sık değiştiği için yt-dlp'nin son sürümünü (zipimport paketi) indirir."""
    rel = _get_json("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest")
    tag = rel["tag_name"]
    st = _load()
    if st.get("ytdlp_version") == tag and Path(st.get("ytdlp_path", "")).exists():
        return None
    asset = next((a for a in rel.get("assets", []) if a["name"] == "yt-dlp"), None)
    if not asset:
        return None
    log(f"yt-dlp güncelleniyor: {tag}…")
    dst = config.UPDATES_DIR / "ytdlp" / tag / "yt-dlp"
    _download(asset["browser_download_url"], dst, asset.get("digest"))
    st.update(ytdlp_version=tag, ytdlp_path=str(dst))
    _save(st)
    shutil.rmtree(config.UPDATES_DIR / "ytdlp" / "old", ignore_errors=True)
    for p in (config.UPDATES_DIR / "ytdlp").iterdir():
        if p.is_dir() and p.name != tag:
            shutil.rmtree(p, ignore_errors=True)
    return tag


def check(log: Callable[[str], None] = lambda _m: None) -> str | None:
    """Arka plan iş parçacığında çağrılır: açılışta ve açıkken belli aralıklarla. Uygulama her çağrıda,
    yt-dlp 6 saatte bir denetlenir. Uygulama güncellendiyse yeni sürümü döner (yeniden açılınca etkin)."""
    new_app = None
    try:
        new_app = update_app(log)
    except Exception as e:  # noqa: BLE001 - ağ yoksa sessizce geç
        log(f"(güncelleme kontrolü atlandı: {type(e).__name__})")
    if time.time() - _load().get("last_check", 0) >= YTDLP_EVERY:
        try:
            update_ytdlp(log)
        except Exception:  # noqa: BLE001
            pass
        st = _load()
        st["last_check"] = time.time()
        _save(st)
    return new_app
