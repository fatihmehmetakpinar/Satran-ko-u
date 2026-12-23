"""
Windows 10/11 yardımcıları: pencere listesi, pencere görüntüsü alma (PrintWindow + mss yedekli),
DPI farkındalığı, tıklama geçirgenliği (click-through), ekran yakalamadan gizleme (WDA_EXCLUDEFROMCAPTURE)
sağlar.

gereksinimler: sadece Windows 10 (sürüm 2004 ve üstü) veya Windows 11.
pywin32 (win32gui, win32ui, win32con, win32process), mss ve numpy gerekli.
standart ctypes, os, sys, time kullanılıyo.

NOT: tahtayı otomatik bulması sağlanacak (chrome dışında direkt chess.com/lichess yakalama)
B: win11'de aktif değil halan
F: denedim bende çalışıyor eski sürümdür belki

B: win11'de aktif değil halan, pencereyi seçiyorum bazen siyah geliyo ya da oklar biraz kayıyo
F: denedim bende çalışıyor eski sürümdür belki, ya da sende chrome donanım hızlandırma açıktır
B: 22:20 logunda "Pencere doğrudan yakalanamadı — Ekran yakalama (mss) moduna geçildi" yazmış zaten
F: tamam işte PrintWindow chrome'u çekemeyince 2 denemeden sonra (_fail >= 2) otomatik mss'e düşüyo, yani aslında çalışıyo
B: mss ekrandan çekerken bizim üstüne çizdiğimiz rozetlerle oklar görüntüye girmiyo mu
F: başta giriyodu oklar deli gibi titriyodu, make_click_through içine SetWindowDisplayAffinity 0x00000011 koydum artık mss bizim katmanı görmüyo
B: eski windows 10'da o bayrak çalışmazsa noluyo
F: overlay_excluded False dönüyo, grab fonksiyonu görüntü almadan 50ms önce katmanı gizleyip geri açıyo o şekilde kurtarıyo
B: bi de laptopta ekran ölçeği %125'teyken rozet tahtanın sağına taşıyodu
F: set_dpi_aware()'i Qt başlamadan önce çağırmak gerekiyomuş, gui.run'ın en başına koyunca oturdu
B: hocaya erken teslim ederken senin laptopta mı açalım benimkinde mi
F: benimkinde açalım kanka stockfish de hazır win10'da sıkıntısız akıyo risk almayalım
"""
import ctypes
import os
import sys
import time

import numpy as np

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    try:
        import win32con
        import win32gui
        import win32process
        import win32ui
        HAVE_WIN32 = True
    except ImportError:
        HAVE_WIN32 = False
else:
    HAVE_WIN32 = False



# DPI

def set_dpi_aware():
    """Pencere koordinatlarının ekranın gerçek piksel değerleriyle verilmesini sağlar (Qt'den ÖNCE çağırın)."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)      # per-monitor DPI aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass



# Pencere işlemleri

def list_windows(min_w=300, min_h=300):
    """Görünür, başlıklı, yeterince büyük pencereleri [(hwnd, başlık)] olarak döndürür."""
    if not HAVE_WIN32:
        return []
    out = []
    my_pid = os.getpid()

    def cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd)
            if not title.strip():
                return True
            ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            if ex & win32con.WS_EX_TOOLWINDOW:
                return True
            l, t, r, b = win32gui.GetWindowRect(hwnd)
            if r - l < min_w or b - t < min_h:
                return True
            if win32process.GetWindowThreadProcessId(hwnd)[1] == my_pid:
                return True
            out.append((hwnd, title))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    return out


def find_window_by_keyword(keyword):
    kw = (keyword or "").lower()
    for hwnd, title in list_windows():
        if kw and kw in title.lower():
            return hwnd, title
    return None, None


def window_exists(hwnd):
    return bool(HAVE_WIN32 and hwnd and win32gui.IsWindow(hwnd))


def window_rect(hwnd):
    """(x, y, genişlik, yükseklik) — ekran pikselleri. Pencere yoksa None."""
    if not HAVE_WIN32 or not hwnd:
        return None
    try:
        l, t, r, b = win32gui.GetWindowRect(hwnd)
    except Exception:
        return None
    return l, t, r - l, b - t


def is_minimized(hwnd):
    return bool(HAVE_WIN32 and hwnd and win32gui.IsIconic(hwnd))


def make_click_through(hwnd):
    """Pencereyi fare tıklamalarına geçirgen yapar ve Win10 ekran yakalamadan (mss) gizler."""
    if not IS_WINDOWS or not hwnd:
        return False
    excluded = False
    try:
        gwl_exstyle = -20
        ws_ex_transparent = 0x00000020
        ws_ex_layered = 0x00080000
        ws_ex_noactivate = 0x08000000
        ws_ex_toolwindow = 0x00000080
        u = ctypes.windll.user32
        cur = u.GetWindowLongW(hwnd, gwl_exstyle)
        u.SetWindowLongW(
            hwnd,
            gwl_exstyle,
            cur | ws_ex_transparent | ws_ex_layered | ws_ex_noactivate | ws_ex_toolwindow,
        )
        # Windows 10 (Sürüm 2004 / Build 19041+): WDA_EXCLUDEFROMCAPTURE = 0x00000011
        # Bu sayede mss ekran görüntüsü alırken bizim çizdiğimiz okları görmez, oklar hiç titremez.
        if u.SetWindowDisplayAffinity(hwnd, 0x00000011):
            excluded = True
    except Exception:
        pass
    return excluded



# Görüntü alma

def _looks_blank(img):
    if img is None or img.size == 0:
        return True
    h, w = img.shape[:2]
    inner = img[min(h // 4, 100):max(h // 2, h - 40), w // 8:max(w // 4, w - w // 8)]
    if inner.size == 0:
        inner = img
    return float(inner.max()) < 6 or float(inner.std()) < 1.5


class WindowGrabber:
    """
    hwnd penceresinin görüntüsünü BGR numpy dizisi olarak verir.
    """

    def __init__(self, log=None):
        self.mode = "printwindow"        # printwindow | screen
        self._fail = 0
        self._sct = None
        self._log = log or (lambda m: None)
        self.overlay_excluded = False

    @staticmethod
    def _print_window(hwnd, w, h):
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        if not hwnd_dc:
            return None
        src_dc = mem_dc = bmp = None
        try:
            src_dc = win32ui.CreateDCFromHandle(hwnd_dc)
            mem_dc = src_dc.CreateCompatibleDC()
            bmp = win32ui.CreateBitmap()
            bmp.CreateCompatibleBitmap(src_dc, w, h)
            mem_dc.SelectObject(bmp)
            ok = ctypes.windll.user32.PrintWindow(hwnd, mem_dc.GetSafeHdc(), 2)
            if not ok:
                ok = ctypes.windll.user32.PrintWindow(hwnd, mem_dc.GetSafeHdc(), 0)
            if not ok:
                return None
            data = bmp.GetBitmapBits(True)
            arr = np.frombuffer(data, dtype=np.uint8)
            if arr.size != w * h * 4:
                return None
            return np.ascontiguousarray(arr.reshape(h, w, 4)[:, :, :3])
        finally:
            try:
                if bmp is not None:
                    win32gui.DeleteObject(bmp.GetHandle())
                if mem_dc is not None:
                    mem_dc.DeleteDC()
                if src_dc is not None:
                    src_dc.DeleteDC()
            finally:
                win32gui.ReleaseDC(hwnd, hwnd_dc)

    def _screen_grab(self, x, y, w, h):
        import mss
        if self._sct is None:
            self._sct = mss.mss()
        shot = np.array(self._sct.grab({"left": x, "top": y, "width": w, "height": h}))
        return np.ascontiguousarray(shot[:, :, :3])

    def switch_to_screen(self, reason=""):
        if self.mode != "screen":
            self.mode = "screen"
            msg = "Ekran yakalama (mss) moduna geçildi."
            if reason:
                msg = f"{reason} — {msg}"
            self._log(msg)

    def grab(self, hwnd, before_screen=None, after_screen=None):
        if not HAVE_WIN32:
            return None
        rect = window_rect(hwnd)
        if rect is None or rect[2] <= 0 or rect[3] <= 0 or is_minimized(hwnd):
            return None
        x, y, w, h = rect

        if self.mode == "printwindow":
            try:
                img = self._print_window(hwnd, w, h)
            except Exception:
                img = None
            if not _looks_blank(img):
                self._fail = 0
                return img, (x, y)
            self._fail += 1
            if self._fail >= 2:
                self.switch_to_screen("Pencere doğrudan yakalanamadı")
            else:
                return None

        need_hide = not self.overlay_excluded
        try:
            if need_hide and before_screen:
                before_screen()
                time.sleep(0.05)
            img = self._screen_grab(x, y, w, h)
        except Exception as e:
            self._log(f"Ekran yakalama hatası: {e}")
            img = None
        finally:
            if need_hide and after_screen:
                after_screen()
        if _looks_blank(img):
            return None
        return img, (x, y)

    def close(self):
        try:
            if self._sct is not None:
                self._sct.close()
        except Exception:
            pass
        self._sct = None
