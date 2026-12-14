"""Güncelleme paketi (code.zip) ve PyInstaller için app_code klasörünü hazırlar.
Kullanım: python scripts/package.py   ->  build/app_code/ ve dist/code.zip"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "build" / "app_code"
OUT = ROOT / "dist" / "code.zip"
INCLUDE = ["app.py", "samplevault", "assets/icon.png", "assets/logo.png", "assets/icon.ico"]


def main() -> None:
    shutil.rmtree(STAGE, ignore_errors=True)
    for rel in INCLUDE:
        src = ROOT / rel
        dst = STAGE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(src, dst)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(STAGE.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(STAGE).as_posix())
    print(f"code.zip hazır: {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
