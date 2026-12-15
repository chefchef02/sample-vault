# Sample Vault — AGENTS.md

Bu dosya Codex, Antigravity, Claude Code ve diğer kodlama ajanları için **tek doğruluk kaynağıdır**
(`CLAUDE.md` ve `GEMINI.md` buraya yönlendirir). Kullanıcı arayüzü ve kullanıcıya yazılan metinler **Türkçe**.

## Ne yapar
Müzik prodüksiyonu için sample arşivi aracı (Windows masaüstü uygulaması). YouTube linki + crop aralıkları girilir; araç:
yt-dlp ile indirir → ffmpeg ile milimetrik keser → tam şarkıyı **orijinal biçimiyle** saklar, chop'ları 24-bit WAV yazar → Drive'a MP3 yükler → Google Sheets'e
şarkı bazlı gruplu satır ekler. Her kullanıcı **kendi Google hesabıyla** girer; verisi kendi bilgisayarında/Drive'ında kalır.

## Yapı
```
app.py                  Tkinter arayüzü (8 tema, çoklu crop, güncelleme düğmesi). Giriş: main()
launcher.py             PyInstaller girişi: paketteki kodu ya da indirilmiş daha yeni kodu çalıştırır
samplevault/
  version.py            VERSION = "x.y.z"  (güncelleme karşılaştırması bununla yapılır)
  config.py             Yollar, sabitler, GITHUB_REPO, gömülü OAuth istemcisi (client.json) araması
  models.py             Sample, zaman ayrıştırma, ana-tür eşlemesi (broad_genre), yerel yollar
  media.py              yt-dlp, ffmpeg, video bilgisinden artist/title/yıl/tür/ülke tahmini
  pipeline.py           indir → kes → Drive → Sheets (arayüz ve CLI ortak kullanır)
  google_api.py         OAuth (yalnız drive.file), Drive klasörleri, Sheets tema/gruplama
  updater.py            GitHub Release'inden code.zip + güncel yt-dlp indirir (yalnız github.com + SHA-256 doğrulamalı)
  analysis.py           ffmpeg ile ses çözme, dalga formu zarfı, BPM ve ton tespiti (yalnız numpy; librosa yok)
  player.py             miniaudio ile bellekten çalma (konum, atlama, döngü); küçük tampon = konum duyulan sese yakın
  sampler.py            Klavye Sampler motoru: çok sesli miks, arşivdeki chop taraması, tuş atamaları (keys.json)
  pads.py               Klavye Sampler penceresi (chop'ları bilgisayar klavyesinden çalma)
  studio.py             Kesim Stüdyosu (dinleyerek işaretleme) ve Kütüphane pencereleri (tema değişince rebuild())
run.py                  Terminal (rich) arayüzü — yedek/test amaçlı
scripts/                package.py, build.ps1, release.ps1
installer.iss           Inno Setup betiği (SampleVault-Setup.exe)
docs/                   GitHub Pages: ana sayfa + gizlilik (Google OAuth için gerekli)
```

## Tablo yapısı (Google Sheets)
`Samples` sekmesi: A Kategori · B Şarkı · C Bölüm · D Süre · E Vibe/Not (+ "92 BPM · Am") · F Chop linki · G Tam şarkı ·
H Durum (Yeni/Kullanıldı/Favori) · I Proje. **J..M gizli yardımcı sütunlar**: J şarkı, K ana tür, L ülke, M chop URL —
istatistik sorguları ve kütüphane bunlara dayanır; her satırda (şarkı ve crop) dolu olmalı. `İstatistik 統計` sekmesi
canlı formüllerdir (QUERY/FILTER); veri yazmaz. Crop satırı kimliği = şarkı (J) + bölüm (C) + süre (D).
Kütüphane yazma işlemleri `Google.update_crop()` ile yapılır; Google istemcisi `lock` (RLock) ile iş parçacığı güvenlidir.

## Klasör düzeni (kullanıcının bilgisayarında)
`~/Music/Sample_Vault/<Ana Tür>/<Ülke>/<Sanatçı - Şarkı>/{Chops, Full_Track}` ; MP3 önizlemeler gizli `.previews/` altında
aynı hiyerarşiyle. Drive'da aynı hiyerarşi (`Sample_Vault/...`). Alt tür ("Jazz Fusion") yalnız tabloda görünür,
klasör `broad_genre()` ile ana türe düşer. Kullanıcı verisi: `~/.sample_vault/` (token.json, state.json, ui.json, keys.json, library.json, updates/).
Kütüphanenin asıl kaynağı tablodur; `library.json` son okunan listenin kopyasıdır (açılışta ve internet yokken gösterilir).

## Klavye Sampler
Tamamen yerel çalışır (Google gerekmez): `<...>/<Şarkı>/Chops/*.wav` taranır. Atamalar `keys.json` içinde şarkı klasörü +
chop dosya adı (BPM/ton etiketi hariç) ile tutulur; tuşlar Windows sanal tuş kodudur (klavye diline göre etiketlenir).

## Konum ayarları
Sample klasörü ve önbellek yeri `~/.sample_vault/settings.json` içindeki `vault_dir` ve `cache_dir` ile değişir
(`config.save_settings(...)`). Öncelik: `SAMPLE_VAULT_DIR` ortam değişkeni > settings.json > `~/Music/Sample_Vault`.
Kod yolları `config.VAULT` üzerinden kurulmalı; sürücü harfi yazma.

## Çalıştırma / test
```powershell
pip install -r requirements-dev.txt
python app.py                 # arayüz
python run.py                 # terminal arayüzü
```
- ffmpeg gerekir (`winget install Gyan.FFmpeg`; uygulama yoksa kendisi kurmayı dener).
- Google için proje köküne `credentials.json` (OAuth "Desktop app" istemcisi) koy. **Commit'leme.**
- Arayüz görüntüsü doğrulamak için `PIL.ImageGrab` ile pencere ekran görüntüsü alınabilir (pencereyi `-topmost` yap).

## Derleme ve yayın (otomatik güncelleme zinciri)
```powershell
# 1) samplevault/version.py içinde VERSION'ı artır (örn 1.0.1)
# 2) tek komut: derle + GitHub Release oluştur (code.zip + SampleVault-Setup.exe)
powershell -File scripts/release.ps1 -Notes "Ne değişti"
```
Kurulu uygulamalar her açılışta ve açıkken 10 dakikada bir `releases/latest` içindeki `code.zip`'i indirir. Açılışın ilk
dakikasında kullanıcı bir şeye başlamadıysa uygulama kendini yeniden başlatır; yoksa "YENİDEN BAŞLAT" düğmesi çıkar.
`launcher.py` yeni kodu kullanır. (`yt-dlp` 6 saatte bir denetlenir.) Yalnızca **saf Python kodu** bu yolla güncellenir. Yeni bir **bağımlılık** eklenirse
(`requirements.txt`) `SampleVault-Setup.exe` yeniden dağıtılmalıdır (kullanıcılar yeni kurulumu indirir).

## Uyumluluk kuralı (otomatik güncelleme)
Kurulu `.exe` içindeki Python ve kütüphaneler sabittir; yalnızca `app.py` + `samplevault/` güncellenir.
- **Yeni bağımlılık eklersen** (`requirements.txt`) kullanıcılar yeni `SampleVault-Setup.exe`'yi indirmelidir.
  Eski kurulumlar bozulmasın diye yeni bağımlılığı **tembel (fonksiyon içinde) içe aktar** ve `try/except` ile koru
  (`analysis`/`player` böyle kullanılır; yoksa uygulama "yeni kurulum gerekli" der).
- Paket sağlığı: `SampleVault.exe --selftest` (çıktı `SV_SELFTEST_OUT` ya da `%TEMP%\sv_selftest.txt`, son satır `OK`).
- İndirilen güncelleme paketteki kodun önüne geçer (test edildi); `yt-dlp` de aynı şekilde güncellenir.

- Yeni bir **standart kütüphane alt modülü** de (örn. `tkinter.filedialog`) eski `.exe`'de olmayabilir: `try/except ImportError`
  ile koru ve `launcher.py`'deki gizli içe aktarma listesine ekle.

## Ses kaynağı kuralı
YouTube sıkıştırılmış ses (Opus/AAC) verir. Ableton webm/opus/m4a'yı açamaz: `Full_Track/` içindeki her tam şarkı
`media.ensure_daw_format()` ile 320k MP3'e çevrilir (eski arşiv açılışta `convert_archive_fulls()` ile). Tam şarkıya her zaman `Sample.find_full()` ile eriş (uzantı değişken); `full_wav` diye bir yol yok. Chop'lar `cut_wav`
ile 24-bit WAV. Kaynak tanımı `media.describe_audio()`; şarkı satırının Vibe/Not alanına `source_note` yazılır.
Eski arşivlerde tam şarkı WAV olabilir; `find_full()` ikisini de bulur.

## Kurallar ve tuzaklar
- **Gizli dosyaları commit'leme:** `credentials.json`, `client.json`, `token.json` (bkz. `.gitignore`).
- Google kapsamı **yalnız** `drive.file` kalmalı (hassas kapsam eklenirse doğrulama/uyarı çıkar). Sheets API bununla çalışır.
- Tabloyu `en_US` yereliyle oluştur; `tr_TR`'de formüller (virgül ayracı) hata verir.
- Tablo yapısı: şarkı satırı (kategori, şarkı, "N crop", tam şarkı linki) + altında katlanabilir crop satırları
  (`addDimensionGroup`). Şarkı satırı `B` sütunu dolu olandır; crop satırlarında `B` boştur — bu kurala dayanılır.
- Bir hücreye `textFormat` yazmak `HYPERLINK` formülünün linkini siler (hücre tıklanmaz). Biçimlendirmeden sonra
  `Google._relink()` çağır.
- `yt-dlp` sık bozulur: güncel sürüm `updater.update_ytdlp()` ile indirilir, `launcher.py` onu `sys.path` başına koyar.
- Windows alt süreçleri `creationflags=CREATE_NO_WINDOW` ile açılır (pythonw/exe'de konsol penceresi çıkmasın).
- Tkinter arayüzünde renkler `P` sözlüğünden gelir; tema değişince arayüz yeniden kurulur (`set_theme`).
- Zaman girişi: `3:43`, `3.43` (dk.sn), `83` kabul edilir (`norm_time`, `parse_time`).
- Kullanıcıya özel veriye (kendi tablosu/Drive'ı) test için dokunma; geçici test satırlarını işin sonunda sil.
