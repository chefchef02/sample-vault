"""Sample Vault — JSON yapıştır, gerisini araç halletsin.   Kullanım: python run.py"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from samplevault import config, media
from samplevault.models import Sample, clean, parse_payload

for _s in (sys.stdout, sys.stderr, sys.stdin):  # Türkçe/emoji karakterler için
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

console = Console()

EXAMPLE = """{
  "artist": "Mariah", "title": "We Are The Same", "year": 1980,
  "genre": "Jazz Fusion", "country": "Japan",
  "section": "Intro Strings", "start": "0:00", "end": "0:24",
  "vibe": "Sinematik yaylılar, karanlık",
  "url": ""
}"""


def banner(google_ok: bool) -> None:
    t = Table.grid(padding=(0, 2))
    t.add_row("[dim]Vault[/]", f"[cyan]{config.VAULT}[/]")
    t.add_row("[dim]Google[/]", "[green]bağlı[/]" if google_ok else "[yellow]kapalı (yalnızca yerel mod)[/]")
    t.add_row("[dim]Çıkış[/]", "q  veya  Ctrl+C")
    console.print(Panel(t, title="[bold]🎛  Sample Vault[/]", border_style="cyan", padding=(1, 2)))
    console.print("[bold]Hızlı yol:[/] sadece YouTube linkini yapıştır, gerisini sorarım.")
    console.print("[dim]Ya da JSON (tek nesne ya da liste; 'country' ve 'url' isteğe bağlı):[/]")
    console.print(Panel(EXAMPLE, border_style="grey37"))


def read_payload():
    """Tek satır ya da çok satırlı JSON'u okur; geçerli JSON olunca durur."""
    buf: list[str] = []
    while True:
        line = console.input("[bold cyan]Paste sample JSON & press Enter:[/] " if not buf else "[dim]…[/] ")
        if not buf and line.strip().lower() in {"q", "quit", "exit"}:
            return None
        line = line.lstrip("﻿")
        if not buf and line.strip().lower().startswith("http"):
            return ask_link(line.strip())
        buf.append(line)
        text = "\n".join(buf).strip()
        if not text:
            buf = []
            continue
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            if not line.strip():  # boş satır: vazgeç
                raise ValueError(f"Geçersiz JSON: {e}") from None


def ask_link(url: str) -> dict:
    """Sadece link yapıştırıldığında eksik bilgileri kısa sorularla alır."""
    console.print("[dim]Link algılandı. Birkaç kısa soru:[/]")
    span = Prompt.ask("  Aralık [dim](örn 0:00-0:24)[/]")
    if "-" not in span:
        raise ValueError("Aralığı 'başlangıç-bitiş' olarak yaz (örn 0:00-0:24).")
    start, end = (p.strip() for p in span.split("-", 1))
    return {
        "url": url, "start": start, "end": end,
        "genre": Prompt.ask("  Tür [dim](örn Jazz Fusion)[/]"),
        "section": Prompt.ask("  Bölüm adı", default="Chop"),
        "vibe": Prompt.ask("  Vibe / not [dim](boş geçilebilir)[/]", default=""),
        "country": Prompt.ask("  Ülke [dim](boş geçilebilir)[/]", default=""),
    }


def resolve(sample: Sample) -> None:
    """URL varsa sanatçı/şarkı/yılı videodan tahmin edip onaya sunar."""
    if not sample.url:
        return
    meta = step("Video bilgileri okunuyor", lambda: media.fetch_meta(sample.url))
    console.print(f"   [dim]{meta['video_title']}[/]")
    if meta["duration"] and sample.end > meta["duration"] + 0.05:
        raise ValueError(f"'end' ({sample.end:.1f}s) video süresini ({meta['duration']}s) aşıyor.")
    sample.artist = sample.artist or Prompt.ask("  Sanatçı", default=meta["artist"])
    sample.title = sample.title or Prompt.ask("  Şarkı", default=meta["title"])
    if not sample.year:
        sample.year = int(Prompt.ask("  Yıl", default=str(meta["year"] or "")))
    sample.artist, sample.title = clean(sample.artist), clean(sample.title)


def step(label: str, fn):
    with console.status(f"[cyan]{label}…[/]"):
        result = fn()
    console.print(f"[green]✔[/] {label}")
    return result


def process(sample: Sample, google, state) -> None:
    """Ortak işlem hattını (samplevault.pipeline) çalıştırır; günlük satırlarını panelde gösterir."""
    from samplevault.pipeline import run_samples

    console.print(Panel(
        f"[bold]{sample.track}[/] ({sample.year})\n"
        f"{sample.category}  ·  {sample.section}  ·  {sample.duration_text}",
        border_style="magenta"))

    def log(msg: str) -> None:
        console.print(f"[red]{msg}[/]" if msg.startswith("✘") else f"[green]{msg}[/]" if msg.startswith("✔")
                      else f"[dim]{msg}[/]")

    ok, errors = run_samples([sample], google, state, log)
    if errors:
        raise RuntimeError("; ".join(errors))
    suffix = f"\n[dim]{state.data.get('sheet_url', '')}[/]" if google and state else " (yalnızca yerel)"
    console.print(Panel(f"[bold green]Tamamlandı![/]{suffix}", border_style="green"))


def main() -> int:
    try:
        media.ensure_tools()
    except RuntimeError as e:
        console.print(Panel(str(e), title="Eksik araç", border_style="red"))
        return 1

    google = state = None
    if _google_available():
        try:
            from samplevault.google_api import Google, State
            state = State()
            with console.status("[cyan]Google'a bağlanılıyor…[/]"):
                google = Google(state)
        except Exception as e:
            console.print(f"[yellow]Google bağlantısı kurulamadı:[/] {e}")
            google = None
    banner(google is not None)

    while True:
        try:
            payload = read_payload()
            if payload is None:
                break
            samples = parse_payload(payload)
        except (KeyboardInterrupt, EOFError):
            break
        except ValueError as e:
            console.print(f"[red]✘ {e}[/]\n")
            continue
        for s in samples:
            try:
                resolve(s)
                process(s, google, state)
            except KeyboardInterrupt:
                console.print("[yellow]İptal edildi.[/]")
                break
            except Exception as e:
                console.print(Panel(f"{type(e).__name__}: {e}", title="Hata", border_style="red"))
        console.print()
    console.print("[dim]Görüşürüz 👋[/]")
    return 0


def _google_available() -> bool:
    try:
        from samplevault.google_api import Google
        return Google.available()
    except ImportError:
        console.print("[yellow]Google kütüphaneleri kurulu değil (pip install -r requirements.txt).[/]")
        return False


if __name__ == "__main__":
    sys.exit(main())
