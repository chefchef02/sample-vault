"""yt-dlp ile indirme, ffmpeg ile kesme/dönüştürme."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .models import AUDIO_EXTS, Sample


_NOWIN = 0x08000000 if os.name == "nt" else 0  # alt süreçler için konsol penceresi açma


def _add_winget_ffmpeg_to_path() -> None:
    """Kısayoldan açılan uygulama güncel PATH'i görmeyebilir; WinGet'teki ffmpeg'i bul."""
    if shutil.which("ffmpeg"):
        return
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return
    for exe in Path(base, "Microsoft", "WinGet", "Packages").glob("**/ffmpeg.exe"):
        os.environ["PATH"] = str(exe.parent) + os.pathsep + os.environ.get("PATH", "")
        return


def install_ffmpeg() -> None:
    """Windows'ta winget ile ffmpeg kurar (kullanıcı bir şey yapmaz)."""
    if not shutil.which("winget"):
        raise RuntimeError("winget bulunamadı; ffmpeg'i elle kur: https://ffmpeg.org/download.html")
    p = subprocess.run(
        ["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--silent",
         "--accept-source-agreements", "--accept-package-agreements"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NOWIN)
    if p.returncode != 0 and "already installed" not in (p.stdout + p.stderr).lower():
        raise RuntimeError((p.stdout or p.stderr).strip().splitlines()[-1] if (p.stdout or p.stderr) else "winget hatası")


def ensure_tools() -> None:
    _add_winget_ffmpeg_to_path()
    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing:
        raise RuntimeError(
            f"{', '.join(missing)} bulunamadı. Kurulum: 'winget install Gyan.FFmpeg' "
            "(sonra terminali yeniden aç)."
        )


def _run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=_NOWIN)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg hatası:\n" + "\n".join(p.stderr.strip().splitlines()[-6:]))


def probe_duration(path: Path) -> float:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, creationflags=_NOWIN,
    )
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


_GENRES = [  # özelden genele; ilk eşleşen kazanır
    "Jazz Fusion", "Contemporary Jazz", "Spiritual Jazz", "Free Jazz", "Modal Jazz", "Jazz Funk", "Acid Jazz",
    "Smooth Jazz", "Latin Jazz", "Jazz", "City Pop", "Italo Disco", "Disco", "Boogie", "Funk", "Soul",
    "Bossa Nova", "Samba", "MPB", "Psychedelic Rock", "Progressive Rock", "Krautrock", "New Wave", "Post-Punk",
    "Synth Pop", "Synthwave", "Ambient", "Library Music", "Soundtrack", "Lo-Fi", "Hip Hop", "R&B", "Reggae",
    "Dub", "Afrobeat", "Blues", "Gospel", "Folk", "Classical", "Techno", "House", "Electronic", "Rock", "Pop",
]
_COUNTRIES = {  # eşleşen sözcük(ler) -> ülke
    "Japan": ["japan", "japanese", "日本"], "Brazil": ["brazil", "brazilian", "brasil"],
    "Italy": ["italy", "italian", "italia"], "France": ["france", "french"], "Germany": ["germany", "german"],
    "United Kingdom": ["uk", "british", "england", "united kingdom"], "USA": ["usa", "american", "u.s.a"],
    "Turkey": ["turkey", "turkish", "türkiye"], "Spain": ["spain", "spanish"], "Nigeria": ["nigeria", "nigerian"],
    "Jamaica": ["jamaica", "jamaican"], "Korea": ["korea", "korean"], "Netherlands": ["netherlands", "dutch"],
    "Sweden": ["sweden", "swedish"], "Argentina": ["argentina", "argentinian"], "Mexico": ["mexico", "mexican"],
    "Russia": ["russia", "russian", "soviet"], "India": ["india", "indian"], "Greece": ["greece", "greek"],
}


def guess_genre_country(strong: str, weak: str = "") -> tuple[str, str]:
    """Başlık/etiketlerden (güçlü) ve açıklamadan (zayıf) tür ve ülke tahmini; bulamazsa boş döner."""
    import re

    def find_genre(text: str) -> str:
        low = text.lower()
        for g in _GENRES:
            if re.search(r"(?<![a-z])" + re.escape(g.lower()).replace(r"\ ", r"[\s\-]?") + r"(?![a-z])", low):
                return g
        return ""

    def find_country(text: str) -> str:
        low = text.lower()
        for name, words in _COUNTRIES.items():
            for w in words:
                if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low) or (not w.isascii() and w in low):
                    return name
        return ""

    return find_genre(strong) or find_genre(weak), find_country(strong) or find_country(weak)


NET = {"socket_timeout": 15, "retries": 2, "extractor_retries": 1, "fragment_retries": 2}


def _js_runtimes() -> dict[str, dict]:
    """yt-dlp'nin YouTube JS challenge çözebilmesi için kurulu JS çalışma ortamlarını bul."""
    runtimes: dict[str, dict] = {}
    for cmd, key in (("deno", "deno"), ("node", "node"), ("bun", "bun"), ("quickjs", "quickjs"), ("qjs", "quickjs")):
        path = shutil.which(cmd)
        if path and key not in runtimes:
            runtimes[key] = {"path": path}
    if "node" not in runtimes and os.name == "nt":
        prog = os.environ.get("ProgramFiles")
        if prog:
            cand = Path(prog) / "nodejs" / "node.exe"
            if cand.is_file():
                runtimes["node"] = {"path": str(cand)}
    return runtimes


def _ytdlp_opts(**extra) -> dict:
    """Ortak yt-dlp ayarları (JS runtime varsa etkinleştir)."""
    opts: dict = {"quiet": True, "no_warnings": True, "noprogress": True, **NET}
    runtimes = _js_runtimes()
    if runtimes:
        opts["js_runtimes"] = runtimes
        opts["remote_components"] = ["ejs:github"]
    opts.update(extra)
    return opts


def describe_audio(path: Path) -> str:
    """'Opus 48 kHz · kayıplı' / 'WAV 44.1 kHz 24-bit · kayıpsız' gibi kısa kaynak tanımı."""
    import json
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                              "stream=codec_name,sample_rate,bits_per_raw_sample,bits_per_sample,bit_rate:format=bit_rate",
                              "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", creationflags=_NOWIN).stdout
        j = json.loads(out)
        st, fm = (j.get("streams") or [{}])[0], j.get("format") or {}
    except Exception:  # noqa: BLE001
        return "bilinmiyor"
    codec = st.get("codec_name", "")
    names = {"opus": "Opus", "aac": "AAC", "mp3": "MP3", "vorbis": "Vorbis", "flac": "FLAC", "alac": "ALAC",
             "wmav2": "WMA"}
    name = "WAV" if codec.startswith("pcm_") else names.get(codec, codec.upper() or "?")
    lossless = codec.startswith("pcm_") or codec in ("flac", "alac")
    rate = f"{int(st.get('sample_rate') or 0) / 1000:g} kHz" if st.get("sample_rate") else ""
    bits = st.get("bits_per_raw_sample") or st.get("bits_per_sample")
    parts = [name, rate]
    if lossless and bits and str(bits) != "0":
        parts.append(f"{bits}-bit")
    elif not lossless:
        br = st.get("bit_rate") or fm.get("bit_rate")
        if br:
            parts.append(f"~{round(int(br) / 1000)} kbps")
    return " ".join(p for p in parts if p) + (" · kayıpsız" if lossless else " · kayıplı")


def clean_src(src: str) -> str:
    """Windows'un 'Yol olarak kopyala'sı tırnaklı verir; tırnakları ve boşlukları at."""
    return (src or "").strip().strip('"').strip("'").strip()


def is_local(src: str) -> bool:
    try:
        p = Path(clean_src(src))
        return p.is_file() and p.suffix.lower() in AUDIO_EXTS
    except (OSError, ValueError):
        return False


def explain(err: Exception | str) -> str:
    """yt-dlp'nin ham hatasını kullanıcıya anlaşılır söyle."""
    text = str(err)
    if "Sign in to confirm your age" in text or "age-restricted" in text.lower():
        return "Bu video yaş sınırı nedeniyle giriş gerektiriyor; sesi kendin indirip DOSYA SEÇ ile açabilirsin."
    if "Sign in to confirm" in text or "not a bot" in text:
        return ("YouTube bu bilgisayardan gelen istekleri şu an doğruluyor (bot kontrolü). Genellikle birkaç saat içinde "
                "geçer; o zamana kadar sesi kendin indirip DOSYA SEÇ ile açabilirsin.")
    if "HTTP Error 429" in text or "Too Many Requests" in text:
        return "YouTube çok fazla istek geldiği için geçici olarak yavaşlattı. Biraz bekleyip tekrar dene."
    if "Video unavailable" in text or "Private video" in text:
        return "Bu video kullanılamıyor (silinmiş, özel ya da bölgene kapalı)."
    if any(k in text for k in ("getaddrinfo failed", "timed out", "Unable to download webpage",
                               "NameResolutionError", "ConnectionError")):
        return "Ağ bağlantısı kurulamadı veya zaman aşımına uğradı. İnternet bağlantını kontrol edip tekrar dene."
    return text.replace("ERROR: ", "").splitlines()[0][:300] if text else "Bilinmeyen hata"


def local_meta(path_str: str) -> dict:
    """Yerel ses dosyasından (etiket ya da dosya adından) sanatçı/şarkı/yıl/süre."""
    import json
    import re
    p = Path(clean_src(path_str))
    tags, dur = {}, 0.0
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags",
                              "-of", "json", str(p)], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", creationflags=_NOWIN).stdout
        fmt = json.loads(out).get("format", {})
        dur = float(fmt.get("duration") or 0)
        tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    except Exception:  # noqa: BLE001
        pass
    artist, title = tags.get("artist", ""), tags.get("title", "")
    if not (artist and title):
        parts = re.split(r"\s+[-–—]\s+", p.stem, maxsplit=1)
        if len(parts) == 2:
            artist, title = artist or parts[0], title or parts[1]
        else:
            title = title or p.stem
    ym = re.search(r"(19[2-9]\d|20[0-2]\d)", str(tags.get("date") or tags.get("year") or "") + " " + p.stem)
    return {"artist": artist.strip(), "title": title.strip(), "year": int(ym.group(1)) if ym else 0,
            "duration": dur, "video_title": p.name, "genre": "", "country": "", "resolved_url": str(p)}


def resolve_url(url: str) -> tuple[str, str]:
    """Doğrudan indirilemeyen sayfaları (örn. Samplette) YouTube'da arayıp gerçek videoya çevirir.
    Dönüş: (kullanılacak url, kullanıcıya not). Diğer linkler olduğu gibi döner."""
    import html as _html
    import re
    import urllib.request
    from urllib.parse import urlparse

    if is_local(url):
        return clean_src(url), ""
    host = (urlparse(url).hostname or "").lower()
    if not host.endswith("samplette.io"):
        return url, ""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    page = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
    m = re.search(r"<title>(.*?)</title>", page, re.S)
    title = re.sub(r"\s*\(\d+\)\s*$", "", _html.unescape(m.group(1)).strip()) if m else ""
    if not title:
        raise RuntimeError("Samplette sayfasından şarkı adı okunamadı. Şarkının YouTube linkini yapıştır.")
    import yt_dlp
    opts = _ytdlp_opts(skip_download=True)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch1:{title}", download=False)
    e = next((x for x in (info or {}).get("entries", []) if x), None)
    if not e:
        raise RuntimeError(f"YouTube'da '{title}' bulunamadı. Şarkının YouTube linkini yapıştır.")
    note = (f"Samplette sayfası algılandı → YouTube'da arandı: “{e.get('title')}”. "
            "Yanlış versiyonsa doğru YouTube linkini yapıştır.")
    return e["webpage_url"], note


def fetch_meta(url: str) -> dict:
    """Videoyu indirmeden bilgilerini okur ve artist/title/year tahmini döner."""
    import re
    import yt_dlp

    if is_local(url):
        return local_meta(url)
    try:
        url, _note = resolve_url(url)
    except Exception:  # noqa: BLE001 - çözülemezse linkle devam et
        pass
    opts = _ytdlp_opts(noplaylist=True, skip_download=True)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info and "entries" in info:
        info = next((e for e in info["entries"] if e), None)
    if not info:
        raise RuntimeError("Video bilgisi alınamadı.")

    raw_title = info.get("track") or info.get("title") or ""
    artist = info.get("artist") or ""
    if isinstance(artist, list):
        artist = ", ".join(artist)
    title = info.get("track") or ""
    if not (artist and title):
        noise = re.compile(r"\s*[\(\[][^)\]]*(official|video|audio|lyrics?|remaster|hd|hq|visualizer)[^)\]]*[\)\]]",
                           re.I)
        t = noise.sub("", info.get("title") or "").strip()
        parts = re.split(r"\s+[-–—]\s+", t, maxsplit=1)
        if len(parts) == 2:
            artist, title = artist or parts[0], title or parts[1]
        else:
            artist = artist or re.sub(r"\s*-\s*Topic$", "", info.get("uploader") or "")
            title = title or t
    # Emoji/bayrak temizle; başlıktaki "... 1976 ..." gibi yıldan sonrasını (tür/ülke etiketi) at
    def tidy(s: str) -> str:
        s = re.sub(r"[^\w\s\-&'.,()!?/]", "", s, flags=re.UNICODE)
        return re.sub(r"\s+", " ", s).strip(" -–—")
    artist, title = tidy(artist), tidy(title)
    year = info.get("release_year") or 0
    m = re.search(r"\b(19[2-9]\d|20[0-2]\d)\b", info.get("title") or "")
    if not year and m:
        year = int(m.group(1))
    if m:
        title = tidy(re.split(r"\b(?:19[2-9]\d|20[0-2]\d)\b", title)[0]) or title
        title = tidy(re.sub(r"\b(JAPAN|Japanese)\b.*$", "", title, flags=re.I)) or title
    artist, title = artist.rstrip(" ([{-–—"), title.rstrip(" ([{-–—")  # yıl kesilince kalan açık parantez
    if not year and info.get("upload_date"):
        year = int(info["upload_date"][:4])
    strong = " ".join([info.get("title") or "", " ".join(info.get("tags") or [])])
    weak = (info.get("description") or "")[:800]
    genre, country = guess_genre_country(strong, weak)
    if not genre and info.get("genre"):
        genre = str(info["genre"]).split(",")[0].strip()
    return {"artist": artist.strip(), "title": title.strip() or raw_title,
            "year": int(year or 0), "duration": info.get("duration") or 0,
            "video_title": info.get("title") or "", "genre": genre, "country": country,
            "resolved_url": url}


def download(sample: Sample, workdir: Path) -> tuple[Path, str]:
    """URL varsa onu, yoksa 'Sanatçı - Şarkı' araması ile ilk sonucu indirir.
    Dönüş: (ham ses dosyası, bulunan video başlığı)."""
    import yt_dlp

    if sample.src_cache and Path(sample.src_cache).exists():
        import shutil as _sh
        dst = workdir / ("src" + Path(sample.src_cache).suffix)
        _sh.copy2(sample.src_cache, dst)
        return dst, "önbellekten (Kesim Stüdyosu)"
    query = sample.url or f"ytsearch1:{sample.artist} - {sample.title}"
    opts = _ytdlp_opts(
        format="bestaudio/best",
        outtmpl=str(workdir / "src.%(ext)s"),
        noplaylist=True,
    )
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=True)
        if info and "entries" in info:
            entries = [e for e in info["entries"] if e]
            if not entries:
                raise RuntimeError("yt-dlp arama sonucu bulamadı. JSON'a 'url' ekleyerek dene.")
            info = entries[0]
    files = sorted(workdir.glob("src.*"))
    if not files:
        raise RuntimeError("İndirilen dosya bulunamadı.")
    return files[0], (info or {}).get("title", "?")


def to_wav(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-c:a", "pcm_s24le", str(dst)])


DAW_SAFE = {".mp3"}  # tam şarkılar hep MP3 (Ableton'da sorunsuz açılır)


def is_real_mp3(path: Path) -> bool:
    """Uzantıya değil içeriğe bakar (webm'in adını .mp3 yapmak dosyayı MP3 yapmaz)."""
    if path.suffix.lower() != ".mp3":
        return False
    try:
        with open(path, "rb") as f:
            head = f.read(3)
    except OSError:
        return False
    return head == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)


def ensure_daw_format(path: Path) -> Path:
    """MP3 olmayan (ya da adı .mp3 olan sahte) dosyayı 320k MP3'e çevirir (aynı klasör, aynı ad);
    özgün dosyayı siler. Gerçek MP3 ise dokunmaz. Dönüş: son dosya yolu."""
    if is_real_mp3(path):
        return path
    dst = path.with_suffix(".mp3")
    tmp = path.with_name(path.stem + ".tmp.mp3")
    try:
        to_mp3(path, tmp)
        if dst == path:
            path.unlink()
        tmp.replace(dst)
    finally:
        if tmp.exists():
            tmp.unlink()
    if dst != path and path.exists():
        path.unlink()
    return dst


def tag_full_file(path: Path) -> Path:
    """Tam şarkının adının yanına tempo ve ton yazar: 'Şarkı (2015) · 84bpm E.mp3'.
    Analiz yoksa/başarısızsa dosyaya dokunmaz. Dönüş: son dosya yolu."""
    import re
    try:
        from . import analysis
        bpm, key = analysis.song_profile(path)
    except Exception:  # noqa: BLE001
        return path
    tag = " ".join(p for p in (f"{bpm}bpm" if bpm else "", key or "") if p)
    base = re.sub(r" · (?:\d+bpm)?(?: ?[A-G][#b]?m?)?$", "", path.stem)
    dst = path.with_name(f"{base} · {tag}{path.suffix}" if tag else f"{base}{path.suffix}")
    if dst == path or dst.exists():
        return path
    try:
        path.rename(dst)
    except OSError:
        return path
    return dst


def convert_archive_fulls() -> int:
    """Arşivdeki eski (webm/m4a...) tam şarkıları Ableton uyumlu MP3'e çevirir. Dönüş: çevrilen sayı."""
    from . import config
    n = 0
    if not config.VAULT.exists():
        return 0
    for d in config.VAULT.glob("*/*/*/Full_Track"):
        for p in list(d.iterdir()):
            if not (p.is_file() and p.suffix.lower() in AUDIO_EXTS):
                continue
            try:
                if not is_real_mp3(p):
                    p = ensure_daw_format(p)
                    n += 1
                tag_full_file(p)
            except Exception:  # noqa: BLE001 - bozuk dosya diğerlerini engellemesin
                pass
    return n


def cut_wav(src: Path, dst: Path, start: float, end: float) -> None:
    """Çıkış tarafında seek: örnek-hassas kesim (24-bit WAV)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    _run([
        "ffmpeg", "-y", "-v", "error", "-i", str(src),
        "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
        "-vn", "-c:a", "pcm_s24le", str(dst),
    ])


def to_mp3(src: Path, dst: Path, tags: dict[str, str] | None = None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    codec = ["-c:a", "copy"] if is_real_mp3(src) else ["-c:a", "libmp3lame", "-b:a", "320k"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", *codec]
    for k, v in (tags or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    _run(cmd + [str(dst)])


def download_to_cache(url: str, log=lambda _m: None) -> tuple[Path, dict]:
    """Kesim Stüdyosu için şarkıyı önbelleğe indirir (aynı video bir kez iner)."""
    import time

    import yt_dlp
    from . import config

    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    base = _ytdlp_opts(noplaylist=True)
    with yt_dlp.YoutubeDL({**base, "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
        if info and "entries" in info:
            info = next((e for e in info["entries"] if e), None)
    if not info:
        raise RuntimeError("Video bilgisi alınamadı.")
    vid = info["id"]
    hit = next((p for p in config.CACHE_DIR.glob(f"{vid}.*") if p.suffix not in (".part", ".ytdl")), None)
    if hit is None:
        log("Şarkı indiriliyor…")
        opts = {**base, "format": "bestaudio/best", "outtmpl": str(config.CACHE_DIR / "%(id)s.%(ext)s")}
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        hit = next((p for p in config.CACHE_DIR.glob(f"{vid}.*") if p.suffix not in (".part", ".ytdl")), None)
    if hit is None:
        raise RuntimeError("İndirilen ses dosyası önbellekte bulunamadı.")
    hit.touch()
    return hit, info


def cleanup_cache(days: int = 7) -> None:
    import time

    from . import config
    if not config.CACHE_DIR.exists():
        return
    limit = time.time() - days * 86400
    for p in config.CACHE_DIR.iterdir():
        try:
            if p.is_file() and p.stat().st_mtime < limit:
                p.unlink()
        except OSError:
            pass
