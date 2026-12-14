# Sample Vault

[⬇ SampleVault-Setup.exe indir (Windows)](https://github.com/chefchef02/sample-vault/releases/latest/download/SampleVault-Setup.exe)
· [Gizlilik](https://chefchef02.github.io/sample-vault/privacy.html)

Kurulum: `.exe`'yi çalıştır → masaüstündeki Sample Vault simgesini aç → Google izin penceresinde hesabını seç.
Tablo ve Drive klasörleri senin hesabında otomatik oluşur; veriler başkasına karışmaz. Uygulama kendini günceller.
Kodla devam etmek (Codex / Antigravity / Claude Code) için `AGENTS.md` dosyasına bak.

`python run.py` → JSON yapıştır → indir, kes, kategorile, Drive'a yükle, Sheets'e işle.

## Özellikler
- **Kesim Stüdyosu:** linki yapıştır → *DİNLE & İŞARETLE*. Dalga formunu dinleyerek `I` (başlangıç) / `O` (bitiş) ile
  işaretle, `Enter` ile crop ekle. Sürükleyerek bölge seç, tekerlekle yakınlaştır, döngüyle dinle.
- **BPM ve ton:** her crop'ın tempo/tonu dosya adına ve tablodaki Vibe/Not alanına yazılır (`92 BPM · Am`, yaklaşık tahmin).
- **Kütüphane:** tüm crop'ları ara, çift tıkla dinle, Yeni/Kullanıldı/Favori durumunu ve **proje adını** uygulamadan değiştir.
- **Klavye Sampler:** *KLAVYE* düğmesi; chop'larını Ableton Simpler gibi bilgisayar klavyesinden çal. Stok dizilim yan yana
  `A S D F G H J K L Ş İ`, sonra üst ve alt sıra. *TUŞ DEĞİŞTİR* ile istediğin tuşu ata (kaydedilir); basılı tut / tek atış,
  tek ses / çok ses seçilebilir, `boşluk` hepsini susturur.
- **İstatistik sekmesi:** tabloda canlı özet, türe/ülkeye göre sayılar, en çok kullanılanlar, "bugünün sample'ı".

## Masaüstü uygulaması
Masaüstündeki **Sample Vault** simgesine çift tıkla (ya da `pythonw app.py`). Link + crop'ları yaz, **Başlat**.
`＋ Crop Ekle` ile aynı şarkıdan istediğin kadar crop ekle; şarkı bir kez iner, hepsi kesilir/yüklenir/tabloya işlenir.
`📁 Sample Klasörü` yerel arşivi, `📊 Online Liste` Google tablosunu açar. Zamanlar `3:43` ya da `3.43` (dk.sn) yazılabilir.
Simge: `assets/icon.ico`. Kısayol silinirse `Sample Vault.lnk`'yi `pythonw.exe app.py` hedefiyle yeniden oluştur.

## Kurulum (bir kez)

```powershell
pip install -r requirements.txt
winget install Gyan.FFmpeg      # sonra terminali yeniden aç
```

### Google (OAuth)
1. https://console.cloud.google.com → yeni proje.
2. **APIs & Services → Library**: *Google Drive API* ve *Google Sheets API*'yi etkinleştir.
3. **OAuth consent screen**: External, kendi e-postanı **Test users**'a ekle.
4. **Credentials → Create credentials → OAuth client ID → Desktop app**. JSON'u indir.
5. Dosyayı `credentials.json` adıyla bu klasöre **ya da** `~/.sample_vault/` içine koy.
6. İlk `python run.py`'da tarayıcı açılır, izin ver. Token `~/.sample_vault/token.json`'a kaydedilir.

İlk örnekte "Sample Vault" tablosu otomatik oluşturulur (link her işlem sonunda yazdırılır).
Google kurulmadıysa araç yalnızca yerel modda çalışır.

## Hızlı yol: sadece link
`python run.py` açıkken YouTube linkini yapıştır. Araç aralık (örn `0:00-0:24`), tür, bölüm adı, vibe ve ülkeyi sorar;
sanatçı/şarkı/yılı videodan tahmin eder ve Enter ile onaylatır (yıl çoğu zaman yükleme yılıdır, gerekirse düzelt).
JSON'a `url` koyup `artist/title/year`'ı boş bırakmak da aynı şekilde çalışır.

## JSON

```json
{
  "artist": "Mariah", "title": "We Are The Same", "year": 1980,
  "genre": "Jazz Fusion", "country": "Japan",
  "section": "Intro Strings", "start": "0:00", "end": "0:24",
  "vibe": "Sinematik yaylılar, karanlık",
  "url": ""
}
```
Liste (`[ {...}, {...} ]`) de yapıştırabilirsin; çok satırlı JSON da olur. Zaman: `"0:24"`, `"1:02.5"`, `83`.
`country` ve `url` isteğe bağlı: `url` boşsa yt-dlp "Sanatçı - Şarkı" diye arar (yanlış versiyon gelirse URL ver).

## Çıktı yapısı

```
~/Music/Sample_Vault/
├─ Jazz/Japan/Mabumi Yamaguchi Quartet - Breeze/
│    ├─ Chops/       Mabumi Yamaguchi Quartet - Breeze [Chop 03.43-04.12].wav   (24-bit WAV, Ableton için)
│    └─ Full_Track/  Mabumi Yamaguchi Quartet - Breeze (1976).webm   (kaynak, orijinal biçimiyle)
└─ .previews/Jazz/Japan/<şarkı>/….mp3                                          (gizli, 320 kbps)
```
Klasörler ana türe (Jazz, Pop, Rock, Funk & Soul, Electronic, Latin…), sonra ülkeye göre ayrılır. Yazdığın alt tür
("Jazz Fusion", "City Pop") tabloda aynen kalır, klasör ana türe düşer. Drive'da aynı hiyerarşi: `Sample_Vault/<Ana Tür>/<Ülke>/<Şarkı>/`.
Tabloda her şarkı tek satırdır; crop'lar altında katlanır (soldaki +/−).
Kök klasörü değiştirmek için `SAMPLE_VAULT_DIR` ortam değişkeni.

## Ses kalitesi hakkında (önemli)
YouTube WAV vermez; uygulama YouTube'un kendi sesini (genelde **Opus ~140 kbps, 48 kHz**) indirir. **Tam şarkı orijinal biçimiyle**
saklanır (WAV'a çevirmek kalite katmaz, boyutu ~17 kat büyütür); **chop'lar 24-bit WAV** olarak yazılır (Ableton için, kesim
sırasında ek kayıp binmesin diye). Yani chop'ların kalitesi **kaynağın** kalitesini aşamaz. Daha iyi sonuç için kendi
kayıpsız dosyanı **DOSYA SEÇ** ile aç. Kaynağın ne olduğu günlükte ve tablodaki şarkı satırının Vibe/Not alanında yazar.

## Notlar
- Aynı tam şarkı bir kez indirilir/yüklenir; sonraki chop'lar mevcut WAV'dan kesilir.
- Sheets: başlık sabit, şarkılar eklenme sırasıyla dizilir, her ana tür için sönük bir renk atanır, "Durum" açılır menüdür (Yeni / Kullanıldı / Favori). Tema: krem zemin, Space Mono, turuncu linkler.
- Yalnızca kendi hakkın olan/lisanslı materyalle kullan; indirme ve sample kullanımının hukuki sorumluluğu sana aittir.
