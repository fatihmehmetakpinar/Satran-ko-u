"""
Qt Arayüzü ve Şeffaf Katmanlar (PyQt5 — Eski kod mantığı korunmuştur):
- Pencere ve Tahta Kalibrasyonu (elle seç, otomatik bul, başlangıçta kalibre et)
- Rengim (Otomatik / İkisi de / Beyaz / Siyah), Sadece sıra bendeyken öner, Sırayı çevir, Oyunu sıfırla
- Hamle kalitesi rozeti (Sağ üstte Chess.com rozeti: Opening, Brilliant, Great, Best, Good, Mistake, Blunder...)
- Yan Panel HUD (Koç: neden iyi/kötü analizi, daha iyi hamle ve sıradaki öneri)
- Log (günlük kutusu ve uygulama.log)

gereksinimler: PyQt5>=5.15, numpy. proje içi core.py, engine_mgr.py, vision.py, winutil.py.
şeffaf katmanlar (ArrowOverlay ve CoachHud) windows üzerinde winutil.make_click_through ile tıklama geçirgen yapılıyo.

F: her kodun bir açıklamasını yazdır ve gui biraz daha kutu ekle çok sade olmuş
F: yan panel koçu logosunu yap (şu an kep emojisi duruyo)
F: elle tahta seçtirme düzgün çalışmıyor butonda bir şey bozuk bnce
NOT: rozet içindeki semboller font yüzünden tam ortalı durmuyo, _draw_book_icon gibi elle çizmek gerekiyo ama şimdilik böyle bıraktık

F: arayüz çok sade kaldı ya, hoca görünce iki buton koymuşsunuz demesin, derinlik falan seçen bi kutu daha eklesek mi
B: kanka şimdi yeni kutu eklersek worker tarafında config değişince tekrar patlayabilir, zaten 3 grup kutusu plus log var fena durmuyo
F: yan panel koçtaki kep emojisini değiştirelim bari çok hazır duruyo
B: bi ikon çizmeye çalıştım qpainter ile yamuk oldu, erken teslim edeceğiz zaten şimdilik emoji kalsın rapor ekran görüntülerini de aldık
F: elle tahta seçtirme butonunda bi bozukluk var bnce, basıyorum bazen ekran kararmıyo bazen de seçtiğim yer kayıyo
B: start_manual_select içinde ana pencereyi gizleyip 350ms sonra RegionSelector açıyoruz ya, Qt.Tool yüzünden bazen odak başka yere kaçıyo
F: bi de 776x770 seçmişim logda 752'ye çekmiş kendi kafasına göre
B: o refine_selection fonksiyonu tahta çizgisine oturtmaya çalışıyo, skoru 3'ten büyükse kendi düzeltiyo
F: geçen akşam en iyi hamle rozeti için 5 farklı yıldız denemişsin logda hepsi çıkmış
B: sorma ya segoe ui fontunda kimisi kutu çıktı kimisi dairenin altına düştü en son normal yıldızda bıraktım
F: ama kitap ikonu (_draw_book_icon) güzel oldu baya, keşke hepsini öyle çizseydik
B: kanka gui sürekli git gel yapıyor önce tahta sonra gui gözüküyor
F: ilk başta ana threaddeydi her hamlede pencere donuyodu sürekli açılıp kapanıyordu titriyordu hallediyom
"""
import copy
import math
import os
import queue
import sys
import time
import traceback

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import QPointF, QRect, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF

import core
import engine_mgr
import vision
import winutil

APP_TITLE = "Satranç Asistanı"
STATUS_COLORS = {"ok": "#1b9e4b", "warn": "#d98200", "err": "#d02020", "info": "#666666"}



# Arka Plan Analiz İş Parçacığı (Eski AnalysisWorker mantığı)

class AnalysisWorker(QThread):
    log = pyqtSignal(str)
    status = pyqtSignal(str, str)
    set_info = pyqtSignal(str)
    board_rect = pyqtSignal(int, int, int, int)
    board_lost = pyqtSignal()
    result = pyqtSignal(object)
    calibrated = pyqtSignal(bool, str)
    manual_changed = pyqtSignal(object)
    overlay_visible = pyqtSignal(bool)

    def __init__(self, cfg, base_dir, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.base_dir = base_dir
        self.hwnd = None
        self.active = False
        self.overlay_excluded = False
        self._running = True
        self._cmds = queue.Queue()
        self._manual = self._parse_rel(cfg.get("MANUAL_BOARD_REL"))
        self._manual_refine = self._manual is not None
        self._auto = None
        self._last_find = 0.0
        self._last_abs = None
        self._last_key = None
        self._last_status = None
        self._lost = True
        self._calib_req = False
        self._engine = None
        self._pipe = None
        self._pw_miss = 0

    def command(self, name, *args):
        self._cmds.put((name, args))

    def stop(self):
        self._running = False
        self.wait(6000)

    @staticmethod
    def _parse_rel(v):
        try:
            if v and len(v) == 4:
                x, y, w, h = [int(a) for a in v]
                if w > 40 and h > 40:
                    return (x, y, w, h)
        except (TypeError, ValueError):
            pass
        return None

    def run(self):
        try:
            self._loop()
        except Exception:
            self.log.emit("Analiz iş parçacığı hata ile durdu:\n" + traceback.format_exc())
            self.status.emit("Beklenmeyen hata oluştu; günlüğe bakın", "err")

    def _start_engine(self):
        cfg = self.cfg
        cands = engine_mgr.candidate_stockfish_paths(cfg.get("STOCKFISH_PATH"), self.base_dir)
        for path in cands:
            eng = engine_mgr.StockfishEngine(path)
            try:
                eng.start()
                self.log.emit(f"Motor hazır: {eng.name} — {path}")
                return eng
            except Exception as e:
                self.log.emit(f"Stockfish adayı çalıştırılamadı ({path}): {e}")

        if cfg.get("AUTO_DOWNLOAD_STOCKFISH", True):
            self.status.emit("Uyumlu Stockfish indiriliyor (bir kereye mahsus, ~40 MB)...", "warn")
            try:
                path = engine_mgr.download_stockfish(os.path.join(self.base_dir, "stockfish"), self.log.emit)
                eng = engine_mgr.StockfishEngine(path)
                eng.start()
                self.log.emit(f"Motor hazır: {eng.name} — {path}")
                return eng
            except Exception as e:
                self.log.emit(f"Stockfish indirilemedi: {e}")

        self.log.emit("Stockfish bulunamadı. stockfish.exe dosyasını 'stockfish' klasörüne koyun.")
        return None

    def _set_text(self):
        rec = self._pipe.recognizer
        if not rec.sets:
            return "Şablon yok (Kalibre Et gerekli)"
        names = ", ".join(sorted(rec.sets))
        return f"Setler: {names} | aktif: {rec.active or 'otomatik'}"

    def _loop(self):
        self._engine = self._start_engine()
        self._pipe = core.Pipeline(self.cfg, self.base_dir, self._engine)
        self.set_info.emit(self._set_text())
        grabber = winutil.WindowGrabber(log=self.log.emit)
        try:
            while self._running:
                self._handle_cmds(grabber)
                grabber.overlay_excluded = self.overlay_excluded
                if not self.active or not self.hwnd:
                    self.msleep(120)
                    continue
                if not winutil.window_exists(self.hwnd):
                    self._lose("Hedef pencere kapandı; listeden yeniden seçin", "warn")
                    self.msleep(400)
                    continue
                frame = grabber.grab(
                    self.hwnd,
                    before_screen=lambda: self.overlay_visible.emit(False),
                    after_screen=lambda: self.overlay_visible.emit(True),
                )
                if frame is None:
                    self._lose("Pencere görüntüsü alınamıyor (küçültülmüş olabilir)", "warn")
                    self.msleep(300)
                    continue
                img, (wx, wy) = frame
                loc = self._locate(img)
                if loc is None:
                    self._lose("Tahta bekleniyor (oyun sonu ekranı açık olabilir veya elle seçin)...", "info")
                    self.msleep(300)
                    continue
                bx, by, bw, bh = loc
                absr = (wx + bx, wy + by, bw, bh)
                if absr != self._last_abs or self._lost:
                    self._last_abs = absr
                    self.board_rect.emit(*absr)
                self._lost = False
                crop = np.ascontiguousarray(img[by:by + bh, bx:bx + bw])

                if self._calib_req:
                    self._calib_req = False
                    ok, msg = self._pipe.calibrate(crop)
                    self._last_key = None
                    self.set_info.emit(self._set_text())
                    self.calibrated.emit(ok, msg)

                res = self._pipe.process(crop)
                while self._pipe.notes:
                    self.log.emit(self._pipe.notes.pop(0))
                self._publish(res)
                self.msleep(max(30, int(self.cfg.get("SCAN_INTERVAL_MS", 120))))
        finally:
            grabber.close()
            if self._engine is not None:
                self._engine.stop()

    def _handle_cmds(self, grabber=None):
        while True:
            try:
                name, args = self._cmds.get_nowait()
            except queue.Empty:
                return
            pipe = self._pipe
            if name == "calibrate":
                self._calib_req = True
            elif name == "reset":
                pipe.reset()
                self._last_key = None
            elif name == "flip_turn":
                pipe.flip_turn()
                self._last_key = None
            elif name == "invalidate":
                pipe.invalidate()
                self._last_key = None
	    elif name == "rescan":
    		pipe.rescan()
    		self._last_key = None
            elif name == "manual":
                self._manual = self._parse_rel(args[0])
                self._manual_refine = self._manual is not None
                self._auto = None
                pipe.reset()
                self._last_key = None
            elif name == "auto":
                self._manual = None
                self._auto = None
                self.manual_changed.emit(None)
                pipe.reset()
                self._last_key = None
            elif name == "window_changed":
                self._auto = None
                self._pw_miss = 0
                if grabber is not None:
                    grabber.mode = "printwindow"
                pipe.reset()
                self._last_key = None
                self._lost = True

    def _locate(self, img):
        H, W = img.shape[:2]
        if self._manual is not None:
            x, y, w, h = self._manual
            s = min(w, h)
            if self._manual_refine:
                self._manual_refine = False
                r, sc = vision.refine_selection(img, (x, y, s, s))
                if sc >= 3.0:
                    self._manual = r
                    x, y, w, h = r
                    s = min(w, h)
                    self.manual_changed.emit([int(v) for v in r])
                    self.log.emit(f"Elle seçilen tahta hizalandı: x={x}, y={y}, boyut={s} (skor {sc:.1f})")
                else:
                    self._manual = (x, y, s, s)
                    self.log.emit(f"Elle seçilen tahta doğrudan kullanılıyor: x={x}, y={y}, boyut={s}")
            if x >= 0 and y >= 0 and x + s <= W and y + s <= H and s > 40:
                return x, y, s, s

        if self._auto is not None:
            x, y, w, h = self._auto
            if x >= 0 and y >= 0 and x + w <= W and y + h <= H:
                if vision.board_still_valid(img[y:y + h, x:x + w], min_score=1.8):
                    self._pw_miss = 0
                    return self._auto
                self._pw_miss = getattr(self, "_pw_miss", 0) + 1
                if self._pw_miss < 25:
                    return self._auto
            self._auto = None
            self._pw_miss = 0

        now = time.monotonic()
        if now - self._last_find < 1.0:
            return None
        self._last_find = now
        found = vision.find_board(img)
        if found:
            self._auto = found[0]
            self._pw_miss = 0
            self.log.emit(f"Tahta bulundu: x={found[0][0]}, y={found[0][1]}, boyut={found[0][2]}")
            return self._auto
        return None

    def _lose(self, text, level):
        if not self._lost:
            self._lost = True
            self.board_lost.emit()
            self._last_key = None
        self._set_status(text, level)

    def _set_status(self, text, level):
        if (text, level) != self._last_status:
            self._last_status = (text, level)
            self.status.emit(text, level)

    def _publish(self, res):
        ma_key = (res.move_analysis.move_uci, res.move_analysis.category_key, res.move_analysis.is_played_move, res.move_analysis.is_user_move) if res.move_analysis else None
        uma_key = (res.user_move_analysis.move_uci, res.user_move_analysis.category_key) if res.user_move_analysis else None
        key = (res.state, res.fen, res.orientation, res.turn, res.my_color, res.both_sides,
               tuple(s.uci for s in res.suggestions), ma_key, uma_key, res.user_move_fresh, res.move_fresh)
        if res.state != "settling" and key != self._last_key:
            self._last_key = key
            self.result.emit(copy.copy(res))
        if res.state == "ok":
            who = "Beyaz" if res.turn else "Siyah"
            active_ma = res.move_analysis if res.both_sides else res.user_move_analysis
            if active_ma is not None and active_ma.is_played_move:
                self._set_status(f"Çalışıyor (Sıra: {who}) — {active_ma.mover_tag} {active_ma.symbol} {active_ma.badge_short} ({active_ma.move_san})", "ok")
            else:
                self._set_status(f"Çalışıyor — sıra: {who}", "ok")
        elif res.state == "opponent":
            self._set_status("Rakibin sırası bekleniyor...", "info")
        elif res.state == "waiting":
            self._set_status("Hamle bekleniyor / taş sürükleniyor...", "info")
        elif res.state in ("invalid", "over", "no_engine"):
            msg = res.message or ("Stockfish yok: motor başlatılamadı" if res.state == "no_engine" else "")
            self._set_status(msg, "err" if res.state == "no_engine" else "warn")



# Şeffaf Tahta Katmanı (Yalnızca Sağ Üst Hamle Rozeti + Koç Daha İyi Hamle Oku)

class ArrowOverlay(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.badge_analysis = None
        self.better_move_analysis = None
        self.orientation = "w"
        self.show_move_badge = True
        self.show_better_arrow = True
        self.excluded_from_capture = False
        self.setWindowFlags(
            Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool |
            Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.excluded_from_capture = winutil.make_click_through(int(self.winId()))

    def showEvent(self, event):
        super().showEvent(event)
        self.excluded_from_capture = winutil.make_click_through(int(self.winId()))

    def set_board(self, x, y, w, h):
        self.setGeometry(x, y, w, h)
        self.update()

    def set_data(self, badge_analysis, better_move_analysis, orientation, show_move_badge=True, show_better_arrow=True):
        self.badge_analysis = badge_analysis
        self.better_move_analysis = better_move_analysis
        self.orientation = orientation
        self.show_move_badge = bool(show_move_badge)
        self.show_better_arrow = bool(show_better_arrow)
        self.update()

    def has_anything_to_draw(self) -> bool:
        if self.show_move_badge and self.badge_analysis and self.badge_analysis.is_played_move and self.badge_analysis.to_sq >= 0:
            return True
        if self.show_better_arrow and self.better_move_analysis and self.better_move_analysis.should_show_better_arrow and self.better_move_analysis.best_from_sq >= 0:
            return True
        return False

    def _draw_arrow(self, painter, sq_from, sq_to, sq_w, sq_h, color, width, head_factor):
        fr, fc = core.square_to_screen(sq_from, self.orientation)
        tr, tc = core.square_to_screen(sq_to, self.orientation)
        p1 = QPointF((fc + 0.5) * sq_w, (fr + 0.5) * sq_h)
        p2 = QPointF((tc + 0.5) * sq_w, (tr + 0.5) * sq_h)

        painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawLine(p1, p2)

        angle = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
        head = sq_w * head_factor
        hp1 = QPointF(p2.x() - head * math.cos(angle - math.pi / 6), p2.y() - head * math.sin(angle - math.pi / 6))
        hp2 = QPointF(p2.x() - head * math.cos(angle + math.pi / 6), p2.y() - head * math.sin(angle + math.pi / 6))
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(QPolygonF([p2, hp1, hp2]))

    @staticmethod
    def _draw_book_icon(painter, cx, cy, radius):
        w_half = radius * 0.56
        h_half = radius * 0.42
        spine_dip = radius * 0.12

        left_page = QPolygonF([
            QPointF(cx - w_half, cy - h_half),
            QPointF(cx - radius * 0.04, cy - h_half + spine_dip),
            QPointF(cx - radius * 0.04, cy + h_half + spine_dip * 0.4),
            QPointF(cx - w_half, cy + h_half - spine_dip * 0.4),
        ])
        right_page = QPolygonF([
            QPointF(cx + radius * 0.04, cy - h_half + spine_dip),
            QPointF(cx + w_half, cy - h_half),
            QPointF(cx + w_half, cy + h_half - spine_dip * 0.4),
            QPointF(cx + radius * 0.04, cy + h_half + spine_dip * 0.4),
        ])
        painter.setPen(QPen(QColor("#FFFFFF"), 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.drawPolygon(left_page)
        painter.drawPolygon(right_page)
        painter.setPen(QPen(QColor("#8C6D4E"), 1.3))
        painter.drawLine(QPointF(cx, cy - h_half + spine_dip), QPointF(cx, cy + h_half + spine_dip * 0.4))

    def _draw_chesscom_badge(self, painter, ma, sq_w, sq_h, w, h):
        if ma is None or not ma.is_played_move or ma.to_sq < 0:
            return
        r, c = core.square_to_screen(ma.to_sq, self.orientation)
        sq_x = c * sq_w
        sq_y = r * sq_h

        accent = QColor(ma.badge_color)
        fill_col = QColor(accent)
        fill_col.setAlpha(45)
        sq_rect = QRectF(sq_x + 1.5, sq_y + 1.5, sq_w - 3.0, sq_h - 3.0)
        painter.fillRect(sq_rect, fill_col)
        border_col = QColor(accent)
        border_col.setAlpha(200)
        painter.setPen(QPen(border_col, 2.2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(sq_rect, 4, 4)

        radius = max(11.0, min(sq_w, sq_h) * 0.21)
        cx = max(radius + 2.0, min(w - radius - 2.0, sq_x + sq_w - radius * 0.72))
        cy = max(radius + 2.0, min(h - radius - 2.0, sq_y + radius * 0.72))

        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 130)))
        painter.drawEllipse(QRectF(cx - radius + 1.5, cy - radius + 2.0, radius * 2, radius * 2))

        painter.setPen(QPen(QColor(15, 18, 24, 240), 2.0))
        painter.setBrush(QBrush(accent))
        painter.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))

        if ma.category_key == "book":
            self._draw_book_icon(painter, cx, cy, radius)
        else:
            sym_size = max(8, int(radius * (0.82 if len(ma.symbol) >= 2 else 0.96)))
            painter.setFont(QFont("Segoe UI", sym_size, QFont.Bold))
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), Qt.AlignCenter, ma.symbol)

        short_lbl = getattr(ma, "badge_short", "") or ma.category_key.capitalize()
        if sq_w >= 54 and short_lbl:
            painter.setFont(QFont("Segoe UI", max(7, int(sq_w * 0.105)), QFont.Bold))
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(short_lbl) + 10
            th = fm.height() + 3
            tx = max(2.0, min(w - tw - 2.0, sq_x + sq_w - tw - 2.0))
            ty = min(h - th - 2.0, cy + radius + 2.0)
            tag_rect = QRectF(tx, ty, tw, th)
            painter.setBrush(QBrush(QColor(14, 17, 23, 220)))
            painter.setPen(QPen(accent, 1.2))
            painter.drawRoundedRect(tag_rect, 4, 4)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(tag_rect, Qt.AlignCenter, short_lbl)

    def _draw_coach_better_arrow(self, painter, ma, sq_w, sq_h, w, h):
        if ma is None or not ma.should_show_better_arrow:
            return
        if ma.best_from_sq < 0 or ma.best_to_sq < 0:
            return

        coach_color = QColor(0, 212, 255, 225)
        fr, fc = core.square_to_screen(ma.best_from_sq, self.orientation)
        tr, tc = core.square_to_screen(ma.best_to_sq, self.orientation)
        f_rect = QRectF(fc * sq_w + 3, fr * sq_h + 3, sq_w - 6, sq_h - 6)
        painter.setPen(QPen(coach_color, 2.2, Qt.DashLine))
        painter.setBrush(QBrush(QColor(0, 212, 255, 38)))
        painter.drawRoundedRect(f_rect, 6, 6)

        self._draw_arrow(painter, ma.best_from_sq, ma.best_to_sq, sq_w, sq_h, coach_color, 5.5, 0.26)

        star_r = max(9.0, min(sq_w, sq_h) * 0.16)
        sx = max(star_r + 2.0, min(w - star_r - 2.0, tc * sq_w + star_r * 0.9))
        sy = max(star_r + 2.0, min(h - star_r - 2.0, tr * sq_h + star_r * 0.9))
        painter.setPen(QPen(QColor(12, 16, 22, 235), 1.6))
        painter.setBrush(QBrush(QColor(0, 195, 235, 235)))
        painter.drawEllipse(QRectF(sx - star_r, sy - star_r, star_r * 2, star_r * 2))
        painter.setFont(QFont("Segoe UI", max(8, int(star_r * 0.95)), QFont.Bold))
        painter.setPen(QColor("#0B1118"))
        painter.drawText(QRectF(sx - star_r, sy - star_r, star_r * 2, star_r * 2), Qt.AlignCenter, "★")

    def paintEvent(self, event):
        if not self.has_anything_to_draw():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        sq_w = w / 8.0
        sq_h = h / 8.0

        if self.show_better_arrow and self.better_move_analysis is not None:
            self._draw_coach_better_arrow(painter, self.better_move_analysis, sq_w, sq_h, w, h)

        if self.show_move_badge and self.badge_analysis is not None:
            self._draw_chesscom_badge(painter, self.badge_analysis, sq_w, sq_h, w, h)



# Yan Panel HUD (Koç)

class CoachHud(QtWidgets.QWidget):
    WIDTH = 340

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool |
            Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedWidth(self.WIDTH)
        self._build_ui()
        winutil.make_click_through(int(self.winId()))

    def showEvent(self, event):
        super().showEvent(event)
        winutil.make_click_through(int(self.winId()))

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.card = QtWidgets.QFrame()
        self.card.setObjectName("coachCard")
        self.card.setStyleSheet("""
            QFrame#coachCard {
                background-color: rgba(15, 18, 24, 238);
                border: 1.5px solid rgba(0, 212, 255, 145);
                border-radius: 10px;
                color: #E6EDF3;
                font-family: 'Segoe UI';
            }
        """)
        lay = QtWidgets.QVBoxLayout(self.card)
        lay.setContentsMargins(13, 11, 13, 12)
        lay.setSpacing(8)

        hdr = QtWidgets.QHBoxLayout()
        hdr.setSpacing(9)

        self.lbl_symbol = QtWidgets.QLabel("🎓")
        self.lbl_symbol.setFixedSize(34, 34)
        self.lbl_symbol.setAlignment(Qt.AlignCenter)
        self.lbl_symbol.setStyleSheet(
            "background-color: #1f2937; color: #FFFFFF; font-size: 15px; font-weight: bold; "
            "border-radius: 17px; border: 1.5px solid rgba(255,255,255,40);"
        )

        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(1)
        self.lbl_cat = QtWidgets.QLabel("YAN PANEL HUD — KOÇ")
        self.lbl_cat.setStyleSheet("font-size: 12px; font-weight: 800; color: #7CEBFF; border: none;")
        self.lbl_move = QtWidgets.QLabel("Hamle bekleniyor...")
        self.lbl_move.setStyleSheet("font-size: 11px; color: #9CA3AF; border: none;")
        title_col.addWidget(self.lbl_cat)
        title_col.addWidget(self.lbl_move)

        self.lbl_eval = QtWidgets.QLabel("—")
        self.lbl_eval.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_eval.setStyleSheet("font-size: 11px; font-weight: 700; color: #D1D5DB; border: none;")

        hdr.addWidget(self.lbl_symbol)
        hdr.addLayout(title_col, 1)
        hdr.addWidget(self.lbl_eval)
        lay.addLayout(hdr)

        sep = QtWidgets.QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: rgba(255, 255, 255, 22); border: none;")
        lay.addWidget(sep)

        self.lbl_why_hdr = QtWidgets.QLabel("📌 Koç Hazır")
        self.lbl_why_hdr.setStyleSheet("font-size: 11px; font-weight: 700; color: #93C5FD; border: none;")
        lay.addWidget(self.lbl_why_hdr)

        self.lbl_why = QtWidgets.QLabel(
            "Bir hamle yaptığında neden iyi veya neden kötü olduğunu burada analiz edip sana koçluk yapacağım."
        )
        self.lbl_why.setWordWrap(True)
        self.lbl_why.setStyleSheet("font-size: 11.5px; color: #E5E7EB; border: none;")
        lay.addWidget(self.lbl_why)

        self.better_box = QtWidgets.QFrame()
        self.better_box.setStyleSheet("""
            QFrame {
                background-color: rgba(0, 212, 255, 24);
                border: 1px solid rgba(0, 212, 255, 115);
                border-radius: 7px;
            }
        """)
        b_lay = QtWidgets.QVBoxLayout(self.better_box)
        b_lay.setContentsMargins(9, 7, 9, 7)
        b_lay.setSpacing(4)

        self.lbl_better_move = QtWidgets.QLabel("💡 Daha İyi Hamle: —")
        self.lbl_better_move.setWordWrap(True)
        self.lbl_better_move.setStyleSheet("font-size: 11.5px; font-weight: 800; color: #7CEBFF; border: none;")

        self.lbl_better_why = QtWidgets.QLabel("")
        self.lbl_better_why.setWordWrap(True)
        self.lbl_better_why.setStyleSheet("font-size: 11px; color: #D8F5FF; border: none;")

        self.lbl_better_pv = QtWidgets.QLabel("")
        self.lbl_better_pv.setWordWrap(True)
        self.lbl_better_pv.setStyleSheet("font-size: 10.5px; font-family: Consolas; color: #99E9F2; border: none;")

        b_lay.addWidget(self.lbl_better_move)
        b_lay.addWidget(self.lbl_better_why)
        b_lay.addWidget(self.lbl_better_pv)
        self.better_box.hide()
        lay.addWidget(self.better_box)

        # Sıradaki hamle önerisi ("Sadece sıra bendeyken öner" ayarına uyar)
        self.lbl_turn_hint = QtWidgets.QLabel("")
        self.lbl_turn_hint.setWordWrap(True)
        self.lbl_turn_hint.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #86EFAC; "
            "background-color: rgba(27, 158, 75, 28); border: 1px solid rgba(27, 158, 75, 95); "
            "border-radius: 6px; padding: 5px 8px;"
        )
        self.lbl_turn_hint.hide()
        lay.addWidget(self.lbl_turn_hint)

        root.addWidget(self.card)
        self.adjustSize()

    def _set_turn_hint(self, top_sugg):
        if top_sugg is not None:
            self.lbl_turn_hint.setText(f"▶ Sıradaki Öneri: {top_sugg.short_tr()} ({top_sugg.san})  |  Şans: %{top_sugg.win:.0f}")
            self.lbl_turn_hint.show()
        else:
            self.lbl_turn_hint.hide()

    def set_waiting(self, top_sugg=None):
        self.card.setStyleSheet("""
            QFrame#coachCard {
                background-color: rgba(15, 18, 24, 238);
                border: 1.5px solid rgba(0, 212, 255, 145);
                border-radius: 10px;
                color: #E6EDF3;
                font-family: 'Segoe UI';
            }
        """)
        self.lbl_symbol.setText("🎓")
        self.lbl_symbol.setStyleSheet(
            "background-color: #1f2937; color: #FFFFFF; font-size: 15px; font-weight: bold; "
            "border-radius: 17px; border: 1.5px solid rgba(255,255,255,40);"
        )
        self.lbl_cat.setText("YAN PANEL HUD — KOÇ")
        self.lbl_cat.setStyleSheet("font-size: 12px; font-weight: 800; color: #7CEBFF; border: none;")
        self.lbl_move.setText("Hamle bekleniyor...")
        self.lbl_eval.setText("—")
        self.lbl_why_hdr.setText("📌 Koç Hazır")
        self.lbl_why_hdr.setStyleSheet("font-size: 11px; font-weight: 700; color: #93C5FD; border: none;")
        self.lbl_why.setText("Bir hamle yaptığında neden iyi veya neden kötü olduğunu analiz edip daha iyi hamleyi tahtada göstereceğim.")
        self.better_box.hide()
        self._set_turn_hint(top_sugg)
        self.adjustSize()

    def set_analysis(self, ma, top_sugg=None):
        if ma is None:
            self.set_waiting(top_sugg)
            return

        accent = ma.badge_color
        self.card.setStyleSheet(f"""
            QFrame#coachCard {{
                background-color: rgba(15, 18, 24, 240);
                border: 1.6px solid {accent};
                border-radius: 10px;
                color: #E6EDF3;
                font-family: 'Segoe UI';
            }}
        """)

        self.lbl_symbol.setText(ma.symbol)
        self.lbl_symbol.setStyleSheet(
            f"background-color: {accent}; color: #FFFFFF; font-size: 15px; font-weight: bold; "
            f"border-radius: 17px; border: 1.5px solid rgba(255,255,255,55);"
        )

        mover_tag = getattr(ma, "mover_tag", "")
        is_u = getattr(ma, "is_user_move", True)
        self.lbl_cat.setText(f"{mover_tag} • {ma.badge_short.upper()}" if mover_tag else ma.category_title)
        self.lbl_cat.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {accent}; border: none;")
        self.lbl_move.setText(f"{ma.move_tr} ({ma.move_san})")

        delta_sign = f"-{ma.delta_win:.1f}%" if ma.delta_win > 0.1 else "±0%"
        self.lbl_eval.setText(f"%{ma.win_before:.0f} → %{ma.win_after:.0f}\n({delta_sign})")

        is_book = (ma.category_key == "book")
        is_bad = ma.category_key in ("inaccuracy", "mistake", "blunder", "missed_win")
        if is_book:
            op_name = getattr(ma, "opening_name", "")
            why_hdr_txt = f"📖 Açılış Teorisi — {op_name}" if op_name else "📖 Açılış Hamlesi (Opening)"
            why_hdr_col = "#E3C7A3"
        elif is_u:
            why_hdr_txt = "⚠️ Neden Kötü Bir Hamle?" if is_bad else "✅ Neden İyi Bir Hamle?"
            why_hdr_col = "#FCA5A5" if is_bad else "#86EFAC"
        else:
            why_hdr_txt = "⚠️ Rakip Neden Hata Yaptı?" if is_bad else "✅ Rakip Neden İyi Oynadı?"
            why_hdr_col = "#FCA5A5" if is_bad else "#86EFAC"

        self.lbl_why_hdr.setText(why_hdr_txt)
        self.lbl_why_hdr.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {why_hdr_col}; border: none;")
        self.lbl_why.setText(ma.coach_why or ma.natural_summary)

        has_better = bool(ma.best_move_san and ma.best_move_san != ma.move_san and (is_bad or ma.delta_win >= 1.5) and not is_book)
        if has_better:
            better_prefix = "💡 Daha İyi Hamle:" if is_u else "💡 Rakip İçin Daha İyi:"
            self.lbl_better_move.setText(f"{better_prefix} {ma.best_move_tr or ma.best_move_san}  ({ma.best_move_san})")
            if ma.coach_better_why:
                self.lbl_better_why.setText(ma.coach_better_why)
                self.lbl_better_why.show()
            else:
                self.lbl_better_why.hide()
            if ma.best_pv_san:
                self.lbl_better_pv.setText("Devam: " + "  ".join(ma.best_pv_san))
                self.lbl_better_pv.show()
            else:
                self.lbl_better_pv.hide()
            self.better_box.show()
        else:
            self.better_box.hide()

        self._set_turn_hint(top_sugg)
        self.adjustSize()

    def place_near(self, bx, by, bw, bh):
        screen = QtGui.QGuiApplication.screenAt(QtCore.QPoint(bx + bw // 2, by + bh // 2))
        if screen is None:
            screen = QtGui.QGuiApplication.primaryScreen()
        g = screen.geometry()
        self.adjustSize()
        my_h = self.height()

        right_x = bx + bw + 10
        left_x = bx - 10 - self.WIDTH
        if right_x + self.WIDTH <= g.right():
            x = right_x
        elif left_x >= g.left():
            x = left_x
        else:
            x = max(g.left() + 8, g.right() - self.WIDTH - 8)
        y = max(g.top() + 4, min(by, g.bottom() - my_h - 4))
        self.move(int(x), int(y))



# Elle Tahta Seçme Katmanı (Eski RegionSelector birebir)

class RegionSelector(QtWidgets.QWidget):
    selected = pyqtSignal(QRect)
    cancelled = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.CrossCursor)
        geom = QRect()
        for s in QtGui.QGuiApplication.screens():
            geom = geom.united(s.geometry())
        self.setGeometry(geom)
        self._origin = None
        self._cur = None
        self._done = False

    def start(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _rect(self):
        if self._origin is None or self._cur is None:
            return QRect()
        return QRect(self._origin, self._cur).normalized()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        r = self._rect()
        if not r.isNull():
            p.fillRect(r, QColor(255, 255, 255, 25))
            p.setPen(QPen(QColor(0, 255, 135), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r)
        p.setPen(QColor(255, 255, 255))
        p.setFont(QFont("Segoe UI", 14, QFont.Bold))
        p.drawText(QPointF(30, 50), "Satranç tahtasının etrafını sürükleyerek seçin  (Esc: iptal)")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._origin = e.pos()
            self._cur = e.pos()
            self.update()

    def mouseMoveEvent(self, e):
        if self._origin is not None:
            self._cur = e.pos()
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._origin is None:
            return
        r = self._rect()
        self._done = True
        self.close()
        if r.width() > 60 and r.height() > 60:
            self.selected.emit(r.translated(self.geometry().topLeft()))
        else:
            self.cancelled.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._done = True
            self.close()
            self.cancelled.emit()

    def closeEvent(self, e):
        if not self._done:
            self._done = True
            self.cancelled.emit()
        e.accept()


# ======================================================================
# Ana Kontrol Paneli (Sadece İstenen Özellikler)
# ======================================================================
class ControlWindow(QtWidgets.QWidget):
    def __init__(self, cfg, base_dir, cfg_path):
        super().__init__()
        self.cfg = cfg
        self.base_dir = base_dir
        self.cfg_path = cfg_path
        self.log_path = os.path.join(base_dir, "uygulama.log")
        self._capture_hidden = False
        self._board_known = False
        self._running = False
        self._selector = None
        self._selecting = False
        self._last_result = None
        self._last_analysis = None
        self._last_user_analysis = None

        self.overlay = ArrowOverlay()
        self.coach_hud = CoachHud()
        self.worker = AnalysisWorker(cfg, base_dir)
        self.worker.overlay_excluded = self.overlay.excluded_from_capture

        self._build_ui()
        self._connect_worker()
        self.refresh_windows(select_keyword=True)
        self.worker.start()

    def _build_ui(self):
        self.setWindowTitle(APP_TITLE)
        self.setMinimumWidth(500)
        root = QtWidgets.QVBoxLayout(self)

        # --- 1. PENCERE VE TAHTA KALİBRASYONU
        g_win = QtWidgets.QGroupBox("1) Pencere ve Tahta Kalibrasyonu")
        lay_win = QtWidgets.QGridLayout(g_win)
        self.cmb_windows = QtWidgets.QComboBox()
        self.cmb_windows.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLength)
        self.cmb_windows.setMinimumContentsLength(26)
        self.cmb_windows.currentIndexChanged.connect(self.on_window_changed)
        btn_ref = QtWidgets.QPushButton("Yenile")
        btn_ref.clicked.connect(lambda: self.refresh_windows(False))
        lay_win.addWidget(self.cmb_windows, 0, 0, 1, 2)
        lay_win.addWidget(btn_ref, 0, 2)

        b_manual = QtWidgets.QPushButton("Tahtayı elle seç…")
        b_manual.clicked.connect(self.start_manual_select)
        b_auto = QtWidgets.QPushButton("Otomatik bul")
        b_auto.clicked.connect(self.use_auto_board)
        b_cal = QtWidgets.QPushButton("Kalibre et (başlangıçta)")
        b_cal.clicked.connect(self.start_calibration)
        lay_win.addWidget(b_manual, 1, 0)
        lay_win.addWidget(b_auto, 1, 1)
        lay_win.addWidget(b_cal, 1, 2)

	b_rescan = QtWidgets.QPushButton("Tekrar tara")
	b_rescan.clicked.connect(self.rescan_board)
	lay_win.addWidget(b_rescan, 2, 2)

	self.lbl_board = QtWidgets.QLabel("Tahta: otomatik")
	self.lbl_sets = QtWidgets.QLabel("")
	self.lbl_sets.setStyleSheet("color:#666")
	lay_win.addWidget(self.lbl_board, 3, 0, 1, 2)
	lay_win.addWidget(self.lbl_sets, 3, 2)

        self.lbl_board = QtWidgets.QLabel("Tahta: otomatik")
        self.lbl_sets = QtWidgets.QLabel("")
        self.lbl_sets.setStyleSheet("color:#666")
        lay_win.addWidget(self.lbl_board, 2, 0, 1, 2)
        lay_win.addWidget(self.lbl_sets, 2, 2)
        root.addWidget(g_win)

        # --- 2. OYUN AYARLARI (Rengim, Sadece sıra bendeyken öner, Sırayı çevir, Oyunu sıfırla)
        g_game = QtWidgets.QGroupBox("2) Oyun Ayarları")
        form = QtWidgets.QGridLayout(g_game)

        self.cmb_color = QtWidgets.QComboBox()
        for text, val in (
            ("Otomatik (alttaki)", "auto"),
            ("İkisi de (Beyaz + Siyah)", "both"),
            ("Beyaz", "w"),
            ("Siyah", "b"),
        ):
            self.cmb_color.addItem(text, val)
        self.cmb_color.setCurrentIndex(max(0, self.cmb_color.findData(self.cfg.get("MY_COLOR", "auto"))))
        self.cmb_color.currentIndexChanged.connect(self.on_game_setting_changed)

        self.chk_turn = QtWidgets.QCheckBox("Sadece sıra bendeyken öner")
        self.chk_turn.setChecked(bool(self.cfg.get("ONLY_MY_TURN", True)))
        self.chk_turn.toggled.connect(self.on_turn_setting_changed)

        b_flip = QtWidgets.QPushButton("Sırayı çevir")
        b_flip.clicked.connect(lambda: self.worker.command("flip_turn"))
        b_reset = QtWidgets.QPushButton("Oyunu sıfırla")
        b_reset.clicked.connect(lambda: self.worker.command("reset"))

        form.addWidget(QtWidgets.QLabel("Rengim:"), 0, 0)
        form.addWidget(self.cmb_color, 0, 1)
        form.addWidget(self.chk_turn, 0, 2)
        form.addWidget(b_flip, 1, 1)
        form.addWidget(b_reset, 1, 2)
        root.addWidget(g_game)

        # --- 3. GÖRÜNÜM (Hamle kalitesi rozeti ve Yan Panel HUD)
        g_view = QtWidgets.QGroupBox("3) Görünüm")
        row = QtWidgets.QHBoxLayout(g_view)

        self.chk_move_badge = QtWidgets.QCheckBox("Hamle kalitesi rozeti")
        self.chk_move_badge.setChecked(bool(self.cfg.get("SHOW_MOVE_BADGE", True)))
        self.chk_move_badge.toggled.connect(self.on_view_changed)

        self.chk_coach_hud = QtWidgets.QCheckBox("Yan Panel HUD")
        self.chk_coach_hud.setChecked(bool(self.cfg.get("SHOW_COACH_HUD", True)))
        self.chk_coach_hud.toggled.connect(self.on_view_changed)

        row.addWidget(self.chk_move_badge)
        row.addWidget(self.chk_coach_hud)
        row.addStretch(1)
        root.addWidget(g_view)

        # --- 4. BAŞLAT / DURDUR, DURUM VE LOG
        self.btn_run = QtWidgets.QPushButton("▶  Başlat")
        self.btn_run.setMinimumHeight(40)
        self.btn_run.setStyleSheet("font-weight:bold; font-size:14px;")
        self.btn_run.clicked.connect(self.toggle_run)
        root.addWidget(self.btn_run)

        self.lbl_status = QtWidgets.QLabel("Hazır. Pencereyi seçip Başlat'a basın.")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet(f"color:{STATUS_COLORS['info']}; font-weight:bold;")
        root.addWidget(self.lbl_status)

        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(500)
        self.txt_log.setMinimumHeight(110)
        root.addWidget(self.txt_log)

        self._refresh_board_label()
        self._sync_turn_checkbox()

    def _connect_worker(self):
        w = self.worker
        w.log.connect(self.on_log)
        w.status.connect(self.on_status)
        w.set_info.connect(self.lbl_sets.setText)
        w.board_rect.connect(self.on_board_rect)
        w.board_lost.connect(self.on_board_lost)
        w.result.connect(self.on_result)
        w.calibrated.connect(self.on_calibrated)
        w.manual_changed.connect(self.on_manual_changed)
        w.overlay_visible.connect(self.on_capture_visibility)

    def save_cfg(self):
        core.save_config(self.cfg_path, self.cfg)

    def on_log(self, text):
        line = f"[{time.strftime('%H:%M:%S')}] {text}"
        self.txt_log.appendPlainText(line)
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def on_status(self, text, level):
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(f"color:{STATUS_COLORS.get(level, '#666')}; font-weight:bold;")

    def refresh_windows(self, select_keyword=False):
        current = self.cmb_windows.currentData()
        wins = winutil.list_windows()
        self.cmb_windows.blockSignals(True)
        self.cmb_windows.clear()
        for hwnd, title in wins:
            self.cmb_windows.addItem(title if len(title) <= 80 else title[:77] + "...", hwnd)
        sel = -1
        if select_keyword:
            kw = str(self.cfg.get("TARGET_WINDOW_KEYWORD", "")).lower()
            for i, (_, title) in enumerate(wins):
                if kw and kw in title.lower():
                    sel = i
                    break
        elif current is not None:
            sel = self.cmb_windows.findData(current)
        if sel < 0 and wins:
            sel = 0
        if sel >= 0:
            self.cmb_windows.setCurrentIndex(sel)
        self.cmb_windows.blockSignals(False)
        if not wins:
            self.on_status("Pencere bulunamadı (Windows ve pywin32 gerekli).", "warn")
        self.on_window_changed()

    def on_window_changed(self, *_):
        hwnd = self.cmb_windows.currentData()
        self.worker.hwnd = int(hwnd) if hwnd else None
        self.worker.command("window_changed")

    def _refresh_board_label(self):
        rel = self.cfg.get("MANUAL_BOARD_REL")
        if rel:
            self.lbl_board.setText(f"Tahta: elle seçildi ({rel[2]}×{rel[3]} px)")
        else:
            self.lbl_board.setText("Tahta: otomatik bulunacak")

    def _sync_turn_checkbox(self):
        is_both = (self.cmb_color.currentData() == "both")
        self.chk_turn.setEnabled(not is_both)

    def start_manual_select(self):
        if not self.cmb_windows.currentData():
            QtWidgets.QMessageBox.information(self, APP_TITLE, "Önce yukarıdan bir pencere seçin.")
            return
        self._selecting = True
        self.hide()
        self.overlay.hide()
        self.coach_hud.hide()
        QTimer.singleShot(350, self._open_selector)

    def _open_selector(self):
        self._selector = RegionSelector()
        self._selector.selected.connect(self.on_region_selected)
        self._selector.cancelled.connect(self.on_region_cancelled)
        self._selector.start()

    def on_region_cancelled(self):
        self._selecting = False
        self.show()
        self._update_visibility()

    def on_region_selected(self, rect):
        self._selecting = False
        self.show()
        wr = winutil.window_rect(self.worker.hwnd)
        if wr is None:
            return
        rel = [rect.x() - wr[0], rect.y() - wr[1], rect.width(), rect.height()]
        self.worker.command("manual", rel)
        self.on_log(f"Tahta bölgesi seçildi: {rect.width()}×{rect.height()} px")
        self._update_visibility()

    def use_auto_board(self):
        self.cfg["MANUAL_BOARD_REL"] = None
        self.save_cfg()
        self._refresh_board_label()
        self.worker.command("auto")

    def on_manual_changed(self, rel):
        self.cfg["MANUAL_BOARD_REL"] = rel
        self.save_cfg()
        self._refresh_board_label()

    def start_calibration(self):
        if not self._running:
            QtWidgets.QMessageBox.information(self, APP_TITLE, "Önce Başlat'a basıp tahtanın bulunmasını bekleyin.")
            return
        ans = QtWidgets.QMessageBox.question(
            self, "Kalibrasyon",
            "Tahtadaki taşlar şu an BAŞLANGIÇ dizilişinde mi?\n\n"
            "(Yeni bir oyun ya da analiz tahtası açın; taşlar henüz oynanmamış olsun.)\n"
            "Sitenizin taş görünümü bu ekrandan öğrenilir.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if ans == QtWidgets.QMessageBox.Yes:
            self.worker.command("calibrate")
	
    def rescan_board(self):
   	 if not self._running:
        	QtWidgets.QMessageBox.information(self, APP_TITLE, "Önce Başlat'a basın.")
        	return
    	self.worker.command("rescan")
   	 self.on_log("Tahta ve son hamle tekrar taranıyor...")
	```[cite: 1]	

    def on_calibrated(self, ok, msg):
        self.on_log(msg)
        if ok:
            QtWidgets.QMessageBox.information(self, "Kalibrasyon", msg)
        else:
            QtWidgets.QMessageBox.warning(self, "Kalibrasyon", msg)

    def on_game_setting_changed(self, *_):
        self.cfg["MY_COLOR"] = self.cmb_color.currentData() or "auto"
        self.save_cfg()
        self._sync_turn_checkbox()
        self.worker.command("reset")

    def on_turn_setting_changed(self, *_):
        self.cfg["ONLY_MY_TURN"] = bool(self.chk_turn.isChecked())
        self.save_cfg()
        self.worker.command("invalidate")

    def on_view_changed(self, *_):
        self.cfg["SHOW_MOVE_BADGE"] = bool(self.chk_move_badge.isChecked())
        self.cfg["SHOW_COACH_HUD"] = bool(self.chk_coach_hud.isChecked())
        self.save_cfg()
        self._refresh_overlay()
        self._update_visibility()
        self._reposition_hud()

    def toggle_run(self):
        if not self._running:
            if not self.worker.hwnd:
                QtWidgets.QMessageBox.information(self, APP_TITLE, "Önce satranç oynadığınız pencereyi seçin.")
                return
            self._running = True
            self.worker.active = True
            self.worker.command("window_changed")
            self.btn_run.setText("⏸  Durdur")
            self.on_status("Tahta aranıyor...", "info")
        else:
            self._running = False
            self.worker.active = False
            self.btn_run.setText("▶  Başlat")
            self.on_status("Durduruldu.", "info")
            self.overlay.set_data(None, None, "w", False, False)
            self._board_known = False
        self._update_visibility()

    def on_board_rect(self, x, y, w, h):
        self._board_known = True
        self.overlay.set_board(x, y, w, h)
        self.worker.overlay_excluded = self.overlay.excluded_from_capture
        self._update_visibility()
        self._reposition_hud()

    def on_board_lost(self):
        self._board_known = False
        self.overlay.set_data(None, None, "w", False, False)
        self._update_visibility()

    def on_capture_visibility(self, visible):
        self._capture_hidden = not visible
        self._update_visibility()

    def _reposition_hud(self):
        g = self.overlay.geometry()
        if g.width() <= 0 or g.height() <= 0:
            return
        self.coach_hud.place_near(g.x(), g.y(), g.width(), g.height())

    def _active_analysis(self):
        if self.cmb_color.currentData() == "both":
            if self._last_analysis is not None and self._last_analysis.is_played_move:
                return self._last_analysis
            return self._last_user_analysis or self._last_analysis
        return self._last_user_analysis

    def _refresh_overlay(self):
        res = self._last_result
        ori = res.orientation if res is not None else "w"
        top_sugg = res.suggestions[0] if (res is not None and res.state == "ok" and res.suggestions) else None

        active_ma = self._active_analysis()
        badge_ma = active_ma if (active_ma is not None and active_ma.is_played_move) else None
        better_ma = badge_ma if (self.chk_coach_hud.isChecked() and badge_ma and badge_ma.should_show_better_arrow) else None

        self.overlay.set_data(
            badge_analysis=badge_ma,
            better_move_analysis=better_ma,
            orientation=ori,
            show_move_badge=self.chk_move_badge.isChecked(),
            show_better_arrow=(better_ma is not None),
        )
        self.coach_hud.set_analysis(badge_ma, top_sugg=top_sugg)
        self._reposition_hud()

    def on_result(self, res):
        self._last_result = res
        if res.track == "new_game":
            self._last_analysis = None
            self._last_user_analysis = None
            self.on_log("Yeni oyun algılandı.")

        if res.move_analysis is not None:
            self._last_analysis = res.move_analysis
        if res.user_move_analysis is not None:
            self._last_user_analysis = res.user_move_analysis

        is_both = (self.cmb_color.currentData() == "both")
        active_ma = self._active_analysis()
        is_fresh = res.move_fresh if is_both else res.user_move_fresh

        if is_fresh and active_ma is not None:
            tag = getattr(active_ma, "mover_tag", "")
            self.on_log(
                f"HAMLE [{tag}]: {active_ma.symbol} {active_ma.category_title} "
                f"({active_ma.move_san}) — {active_ma.coach_why}"
            )

        self._refresh_overlay()
        self._update_visibility()

    def _update_visibility(self):
        base_show = self._running and self._board_known and not self._selecting
        any_overlay_feature = self.chk_move_badge.isChecked() or self.chk_coach_hud.isChecked()
        want_overlay = base_show and not self._capture_hidden and any_overlay_feature
        want_coach = base_show and self.chk_coach_hud.isChecked()

        if want_overlay != self.overlay.isVisible():
            self.overlay.setVisible(want_overlay)
            self.worker.overlay_excluded = self.overlay.excluded_from_capture
        if want_coach != self.coach_hud.isVisible():
            self.coach_hud.setVisible(want_coach)
        if want_coach:
            self._reposition_hud()

    def closeEvent(self, e):
        try:
            self.worker.stop()
        finally:
            self.overlay.close()
            self.coach_hud.close()
            e.accept()
            QtWidgets.QApplication.quit()


# ======================================================================
def run(base_dir):
    winutil.set_dpi_aware()
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "0")
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")
    QtCore.QCoreApplication.setAttribute(Qt.AA_DisableHighDpiScaling, True)

    cfg_path = os.path.join(base_dir, "config.json")
    cfg = core.load_config(cfg_path)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")

    def excepthook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        try:
            with open(os.path.join(base_dir, "uygulama.log"), "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] HATA:\n{text}\n")
        except OSError:
            pass
        sys.stderr.write(text)

    sys.excepthook = excepthook

    win = ControlWindow(cfg, base_dir, cfg_path)
    win.show()
    return app.exec_()
