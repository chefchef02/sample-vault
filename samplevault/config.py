"""Yollar ve sabitler."""
from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("SAMPLE_VAULT_CONFIG", Path.home() / ".sample_vault")).expanduser()
SETTINGS_FILE = CONFIG_DIR / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(**changes) -> None:
    data = load_settings()
    data.update(changes)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


_SET = load_settings()
# Öncelik: ortam değişkeni > settings.json ("vault_dir") > ~/Music/Sample_Vault
VAULT = Path(os.environ.get("SAMPLE_VAULT_DIR") or _SET.get("vault_dir")
             or Path.home() / "Music" / "Sample_Vault").expanduser()
CHOPS = VAULT / "Chops"
FULLS = VAULT / "Full_Tracks"
PREVIEWS = VAULT / ".previews"  # gizli: MP3 önizlemeler (Ableton'da görünmez)

STATE_FILE = CONFIG_DIR / "state.json"
TOKEN_FILE = CONFIG_DIR / "token.json"
APP_DIR = Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))  # PyInstaller paketinde gömülü dosyalar
UPDATES_DIR = CONFIG_DIR / "updates"
GITHUB_REPO = "chefchef02/sample-vault"  # güncellemeler buradaki Release'lerden gelir

DRIVE_ROOT = "Sample_Vault"
SHEET_TITLE = "Sample Vault"
SHEET_TAB = "Samples"
STATUSES = ["Yeni", "Kullanıldı", "Favori"]
HEADERS = [
    "Kategori 分類", "Sanatçı & Şarkı 曲", "Chop Bölümü 区間", "Süre 時間",
    "Vibe / Not 感", "Chop Dinle 再生", "Tam Şarkı 全曲", "Durum 状態", "Proje 案件",
]
STATS_TAB = "İstatistik 統計"
CACHE_DIR = Path(_SET.get("cache_dir") or CONFIG_DIR / "cache").expanduser()  # Stüdyo'nun indirdiği şarkılar (7 gün sonra silinir)


def credentials_file() -> Path | None:
    """OAuth istemci dosyası: paketle gömülü client.json, ya da geliştirici için credentials.json."""
    env = os.environ.get("SAMPLE_VAULT_CLIENT")
    for p in ([Path(env)] if env else []) + [BUNDLE_DIR / "client.json", CONFIG_DIR / "credentials.json",
                                              APP_DIR / "credentials.json"]:
        if p.exists():
            return p
    return None


def hide(path: Path) -> None:
    """Windows'ta klasöre 'gizli' özniteliği ekler (diğer sistemlerde nokta yeterli)."""
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)
        except Exception:
            pass
