# Satranç Koçu (Satranç Asistanı)

Windows üzerinde çalışan, tarayıcıdaki satranç tahtasını görüntü işleme ile okuyup **Stockfish** motoru üzerinden gerçek zamanlı hamle kalitesi değerlendirmesi, taktik analizi ve koçluk (HUD) sunan PyQt5 tabanlı satranç asistanı uygulamasıdır.

## Özellikler

- **Gerçek Zamanlı Tahta Okuma (`vision.py`):** OpenCV tabanlı tahta algılama, otomatik veya elle tahta seçimi ve şablon (`templates/`) eşleştirme ile taş tanıma.
- **Oyun Takibi (`tracker.py`):** Okunan taş dizilişlerini yasal satranç hamleleriyle eşleştirerek oyun durumunu (`chess.Board`) ve çoklu hamle geçişlerini takip eder.
- **Stockfish Yönetimi (`engine_mgr.py`):** Stockfish motorunu otomatik doğrular; klasörde yoksa ve `AUTO_DOWNLOAD_STOCKFISH` etkinse işlemci uyumlu sürümü GitHub Releases üzerinden indirir.
- **Hamle Sınıflandırma & Taktik Koçluğu (`tactics_analyzer.py`):** Opening, Brilliant, Great, Best, Excellent, Good, Inaccuracy, Mistake, Blunder, Miss sınıflandırmaları ile çatal, açmaz, açarak hücum ve korumasız taş uyarıları üretir.
- **Açılış Kitabı (`opening_book.py`):** 150+ ECO açılış ve varyant hattını (transpozisyon destekli) Türkçe açıklamalarıyla tanır.
- **Şeffaf Katman ve Yan Panel HUD (`gui.py`, `winutil.py`):** Tıklama geçirgen (click-through) hamle rozetleri, öneri okları ve koçluk yan paneli.

## Gereksinimler

- **İşletim Sistemi:** Windows 10 (2004+) veya Windows 11
- **Python:** Python 3.10 veya üzeri (`PATH`'e eklenmiş)
- **Bağımlılıklar:** `requirements.txt` içinde tanımlıdır (`PyQt5`, `opencv-python`, `numpy`, `python-chess`, `requests`, `mss`, `pywin32`)

## Kurulum ve Çalıştırma

### 1. Otomatik Başlatma (Önerilen)

`run.bat` dosyasına çift tıklayın. İlk çalıştırmada:
1. `.venv` sanal ortamını otomatik oluşturur.
2. `requirements.txt` içindeki tüm paketleri kurar.
3. Uygulamayı başlatır (`chess_overlay_bot.py`).

> **Not:** `stockfish/` klasörü repoya dahil edilmemiştir. `config.json` içindeki `AUTO_DOWNLOAD_STOCKFISH: true` ayarı sayesinde uygulama ilk çalıştırmada internet bağlantısı ile işlemcinize uygun Stockfish sürümünü otomatik olarak `stockfish/` klasörüne indirir. İsterseniz kendi `stockfish.exe` dosyanızı manuel olarak `stockfish/stockfish.exe` konumuna da koyabilirsiniz.

### 2. Manuel Başlatma

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python chess_overlay_bot.py
```

## Proje Yapısı

```text
.
├── stockfish              # Satranç motoru (sizin kumanız lazım)
├── chess_overlay_bot.py   # Uygulama giriş noktası
├── gui.py                 # PyQt5 ana arayüzü, şeffaf ok/rozet katmanı ve Koç HUD
├── core.py                # Tahta görüntüsü -> takip -> analiz çekirdek hattı ve ayar yönetimi
├── vision.py              # OpenCV tahta tespiti ve taş tanıma
├── tracker.py             # Yasal hamle takibi ve tahta senkronizasyonu
├── engine_mgr.py          # Stockfish motor yönetimi, otomatik indirme ve MultiPV analiz
├── tactics_analyzer.py    # Hamle kalite sınıflandırması ve taktik/tehdit koçluğu
├── opening_book.py        # 150+ ECO açılış kitabı veritabanı
├── winutil.py             # Windows pencere yakalama (PrintWindow + mss) ve click-through yardımcıları
├── templates/             # Taş tanıma PNG şablonları (cburnett, kullanici, resim)
├── config.json            # Uygulama yapılandırma dosyası
├── requirements.txt       # Python bağımlılık listesi
├── run.bat                # Windows otomatik kurulum ve başlatma betiği
├── not.txt                # Kullanım ve sunum notları
├── bilinen buglar.txt     # Bilinen sorunlar listesi
└── uygulama.log           # Örnek çalışma günlüğü
```

## Yapılandırma (`config.json`)

| Anahtar | Açıklama |
| --- | --- |
| `TARGET_WINDOW_KEYWORD` | Takip edilecek tarayıcı pencere başlığı anahtar kelimesi (örn. `"Chrome"`) |
| `STOCKFISH_PATH` | Stockfish çalıştırılabilir dosya yolu (`"stockfish/stockfish.exe"`) |
| `STOCKFISH_TIME_LIMIT` | Hamle başına analiz süresi sınırı (saniye) |
| `STOCKFISH_DEPTH_LIMIT` | Maksimum analiz derinliği |
| `AUTO_DOWNLOAD_STOCKFISH` | Eksikse Stockfish'i otomatik indir (`true`/`false`) |
| `MY_COLOR` | Oyuncu rengi (`"auto"`, `"both"`, `"w"`, `"b"`) |
| `ONLY_MY_TURN` | Yalnızca kendi sıranızda hamle öner (`true`/`false`) |
| `SHOW_MOVE_BADGE` | Tahta üzerinde hamle kalitesi rozetini göster |
| `SHOW_COACH_HUD` | Yan panel Koç HUD ekranını göster |
| `SCAN_INTERVAL_MS` | Tahta tarama aralığı (milisaniye) |
| `MANUAL_BOARD_REL` | Elle seçilen tahta koordinatları (`null` ise otomatik) |

## Kullanım İpuçları ve Bilinen Sorunlar

- Kalibrasyon yapılacaksa tahta **başlangıç dizilişindeyken** ve fare imleci tahta dışındayken başlatılmalıdır (`templates/kullanici` hazır şablonları halihazırda eklidir).
- Detaylı kullanım notları için [`not.txt`](not.txt), bilinen sorunlar için [`bilinen buglar.txt`](bilinen%20buglar.txt) dosyasına bakabilirsiniz.
- ilagel olarak maç esnasında kulanmanız bizim sorunumuz değildir‼ biz bu uygulamayı maçlarınızı oynadıktan sonra analiz etmesi için tasarladık‼
