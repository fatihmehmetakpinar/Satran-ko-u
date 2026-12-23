r"""
Satranç Asistanı — Tahta okuma, hamle kalitesi rozeti ve Yan Panel HUD (Koç).
Çalıştırma: run.bat ya da python chess_overlay_bot.py

gereksinimler: python 3.10 veya üstü, windows 10 ya da 11.
bu dosya direkt gui.py dosyasını çağırıyor o yüzden requirements.txt içindeki
PyQt5, opencv-python, numpy, python-chess, requests, mss, pywin32 paketlerinin
hepsi kurulu olmalı. uğraşmamak için direkt run.bat açın kendi .venv kurup indiriyo.

notlar:
exeye falan çevirmeyeceğiz son hali bu, yazılım inşası projesini de erken teslim edeceğiz zaten
run.bat ile açıp göstermemiz yeterli oluyo.
iki kere üst üste açınca arkada iki stockfish açılıyo ona uğraşmadık, sunumda tek sefer tıklarız.

F: burayı kısa bıraktım sadece giriş dosyası olsun diye, bütün olay gui.run içinde dönüyo zaten
B: kanka bende ilk açtığımda No module named gui dedi çalışmadı
F: üst klasörden çalıştırmışsındır terminalde, sys.path.insert(0, BASE_DIR) koydum artık nereden açarsan aç görüyo
B: bi de labdaki pcde run.bat açılıp direkt kapandı noldu anlamadım
F: orda python path'e ekli değildir, run.bat içine nopython kontrolüyle pause ekledim hata verirse ekranda kalsın diye
B: kanka klasörü diğer pcye attım "Did not find executable at C:\Users\Can\...\python.exe" diye patladı
F: gmnsdjıkgnshıd .venv klasörünü de kopyalamışsın o yüzden, sanal ortam kendi içinde eski bilgisayarın kullanıcı yolunu tutuyo
B: run.bat kendi kurmuyo muydu niye kurmadı peki
F: klasörde .venv hazır durunca var sanıp atlıyo, .venv klasörünü komple silip run.bat'ı tekrar aç sıfırdan kuruyo
B: tamam sildim açtım şimdi paketleri çekiyo düzeldi, hocaya teslim ederken .venv'i silip verelim yoksa onun pcde de aynı hatayı yeriz
F: aynen iyi ki şimdi denk geldi, teslim klasörüne .venv koymayacağız not aldım
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)


def main():
    try:
        import gui
    except ImportError as e:
        print("Gerekli paketler eksik:", e)
        print("Kurulum için run.bat dosyasını çalıştırın ya da:  pip install -r requirements.txt")
        input("Kapatmak için Enter'a basın...")
        return 1
    return gui.run(BASE_DIR)


if __name__ == "__main__":
    sys.exit(main())