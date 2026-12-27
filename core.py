"""
Çekirdek hat: tahta görüntüsü -> taş dizilişi -> oyun takibi ->
Stockfish hamle analizi ve koçluk (eski kod mantığı korunmuştur).

gereksinimler: python-chess, standart json ve os modülleri.
aynı klasörde vision.py, engine_mgr.py, tactics_analyzer.py, tracker.py olması şart.
ayarları config.json dosyasından okuyor, dosya yoksa aşağıdaki DEFAULT_CONFIG ile devam ediyor.

NOT: chrome sekmeleri taratılacak bir kod düşünmüştük ama erken teslim edeceğiz diye burada bıraktık
NOT: tahtada başka taş olunca kalibre etmiyor, sunumda sıfır maçtan kalibre etmemiz lazım
NOT: DEFAULT_CONFIG ile config.json içindeki ONLY_MY_TURN ve SHOW_COACH_HUD değerleri farklı kalmış ama config.json eziyo diye dokunmadım
NOT: üstte win32inetcon diye bi import kalmış kullanılmıyo ama çalışıyo diye silmedim

B: tahtada başka taş olunca kalibre etmiyor, illa sıfır oyun açmak zorunda kalıyoruz
F: öyle olmak zorunda kanka, 12 taşın şekli hangisi ne olduğu başlangıç dizilişinden öğreniliyo
B: sunumda hoca ortadan açık tahtada dene derse ne yapacağız
F: templates/kullanici klasöründe bizim kalibre ettiğimiz şablonlar hazır duruyo zaten, tekrar kalibre etmeye gerek yok sadece site değişirse lazım
B: bi de _stable < 2 koymuşsun ya, hamle yapınca hafif bi gecikme yapıyo gibi
F: sakın silme onu, onu kaldırınca taş kayarken yarı yolda okuyup saçma sapan FEN çıkarıyo
B: 22:23 civarı loga baktım 10 kere arka arkaya Yeni oyun algılandı yazmış niye öyle olmuş
F: oyun bitiş ekranında pencere gidip gelmiş tahta sıfırlanmış, çok sorun yapmıyo diye kurcalamadım
B: bi de en üstte win32inetcon importu var ne işe yarıyo hoca sorarsa ne dicem
F: pycharm yanlışlıkla eklemiş onu ya, bi şeye bağlı değil ama çalışan kodu bozmayalım diye dokunmadım
B: bot maçında ben hamle yapınca bot salisede cevap veriyo benim hamle kaynıyodu onu hallettin mi
F: hallettim, tracker.last_step_moves iki hamle birden döndürüyosa önce seninkini depth 12'de ölçüp sonra rakibinkini analiz ediyo
B: chrome'da başka sekmeye geçince tahta gidiyo, sekmeleri tarayan bi kod ekleyelim demiştik noldu
F: baktım da windows arka sekmenin görüntüsünü vermiyo
"""
import json
import os
from dataclasses import dataclass, field
from typing import List, Optional

import chess
from win32inetcon import FLAGS_ERROR_UI_SERIALIZE_DIALOGS

import vision
from engine_mgr import MoveSuggestion
from tactics_analyzer import DeepMoveAnalysis
from tracker import GameTracker

DEFAULT_CONFIG = {
    "TARGET_WINDOW_KEYWORD": "Chrome",
    "STOCKFISH_PATH": "stockfish/stockfish.exe",
    "STOCKFISH_TIME_LIMIT": 0.18,
    "STOCKFISH_DEPTH_LIMIT": 16,
    "AUTO_DOWNLOAD_STOCKFISH": True,
    "MY_COLOR": "auto",          # "auto" | "both" | "w" | "b"
    "ONLY_MY_TURN": False,        # Sadece sıra bendeyken öner
    "SHOW_MOVE_BADGE": True,     # Oynanan taşın sağ üstünde hamle kalitesi rozeti
    "SHOW_COACH_HUD": False,      # Yan Panel HUD (Koç)
    "SCAN_INTERVAL_MS": 120,
    "MANUAL_BOARD_REL": None,
}


def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(path, cfg):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
    except OSError:
        pass


def resolve_templates_dir(base_dir):
    local_tpl = os.path.join(base_dir, "templates")
    if os.path.isdir(local_tpl) and any(
        os.path.isdir(os.path.join(local_tpl, d)) for d in os.listdir(local_tpl)
    ):
        return local_tpl
    parent_tpl = os.path.join(os.path.dirname(os.path.abspath(base_dir)), "templates")
    if os.path.isdir(parent_tpl) and any(
        os.path.isdir(os.path.join(parent_tpl, d)) for d in os.listdir(parent_tpl)
    ):
        return parent_tpl
    return local_tpl



# Koordinat dönüşümleri (ekran satır/sütun <-> satranç karesi)

def screen_to_square(r, c, ori):
    if ori == "w":
        return chess.square(c, 7 - r)
    return chess.square(7 - c, r)


def square_to_screen(sq, ori):
    f, rk = chess.square_file(sq), chess.square_rank(sq)
    if ori == "w":
        return 7 - rk, f
    return rk, 7 - f


def matrix_to_placement(matrix, ori):
    rows = matrix if ori == "w" else [[matrix[r][c] for c in range(7, -1, -1)] for r in range(7, -1, -1)]
    out = []
    for r in range(8):
        empty, s = 0, ""
        for c in range(8):
            v = rows[r][c]
            if v in (".", "?"):
                empty += 1
            else:
                if empty:
                    s += str(empty)
                    empty = 0
                s += v
        if empty:
            s += str(empty)
        out.append(s)
    return "/".join(out)


def detect_orientation(matrix, previous=None):
    """Alt yarıda hangi rengin taşları daha çoksa o renk 'altta' kabul edilir."""
    w_bottom = sum(1 for r in range(4, 8) for c in range(8) if matrix[r][c].isupper())
    w_top = sum(1 for r in range(0, 4) for c in range(8) if matrix[r][c].isupper())
    b_bottom = sum(1 for r in range(4, 8) for c in range(8) if matrix[r][c].islower())
    b_top = sum(1 for r in range(0, 4) for c in range(8) if matrix[r][c].islower())
    score = (w_bottom - w_top) - (b_bottom - b_top)
    if score > 0:
        return "w"
    if score < 0:
        return "b"
    return previous or "w"


# ----------------------------------------------------------------------
@dataclass
class Result:
    state: str = "idle"          # ok | settling | waiting | invalid | no_engine | opponent | over
    message: str = ""
    fen: str = ""
    orientation: str = "w"
    turn: Optional[bool] = None
    my_color: Optional[bool] = None
    both_sides: bool = False
    suggestions: List[MoveSuggestion] = field(default_factory=list)
    move_analysis: Optional[DeepMoveAnalysis] = None
    user_move_analysis: Optional[DeepMoveAnalysis] = None
    user_move_fresh: bool = False
    move_fresh: bool = False
    changed: bool = False
    unknown: int = 0
    mean_score: float = 1.0
    set_name: Optional[str] = None
    track: str = ""


class Pipeline:
    def __init__(self, cfg, base_dir, engine=None):
        self.cfg = cfg
        self.base_dir = base_dir
        self.recognizer = vision.Recognizer(resolve_templates_dir(base_dir))
        self.tracker = GameTracker()
        self.engine = engine
        self.orientation = None
        self._last_raw = None
        self._stable = 0
        self._accepted = None
        self._cache_key = None
        self._cache_val = None
        self._last_analyzed_move_key = None
        self.last_move_analysis: Optional[DeepMoveAnalysis] = None
        self.last_user_analysis: Optional[DeepMoveAnalysis] = None
        self.last_result = Result()
        self.notes = []
        self._force_reanalyze = False

    def reset(self):
        self.tracker.reset()
        self.orientation = None
        self._last_raw = None
        self._stable = 0
        self._accepted = None
        self._cache_key = None
        self._last_analyzed_move_key = None
        self.last_move_analysis = None
        self.last_user_analysis = None

    def flip_turn(self):
        self.tracker.flip_turn()
        self._accepted = None
        self._cache_key = None

    def rescan(self):
        self.recognizer._cache.clear()
        self._last_raw = None
        self._stable = 0
        self._accepted = None
        self._cache_key = None
        self._last_analyzed_move_key = None
        self._force_reanalyze = True

    def invalidate(self):
        self._accepted = None
        self._cache_key = None

    def calibrate(self, board_img):
        ok, msg = self.recognizer.calibrate(board_img)
        if ok:
            self.reset()
        return ok, msg

    def _color_mode(self):
        c = self.cfg.get("MY_COLOR", "auto")
        return c if c in ("auto", "both", "w", "b") else "auto"

    def process(self, board_img, now=None) -> Result:
        read = self.recognizer.read_board(board_img)
        matrix = [row[:] for row in read.matrix]
        unknown = [(r, c) for r in range(8) for c in range(8) if matrix[r][c] == "?"]

        mode = self._color_mode()
        both_sides = (mode == "both")
        fixed_color = mode if mode in ("w", "b") else None

        ori = fixed_color or detect_orientation(matrix, self.orientation)
        if self.orientation is None or fixed_color:
            self.orientation = ori
        else:
            ori = self.orientation
            if matrix_to_placement(matrix, "w") == chess.STARTING_BOARD_FEN:
                ori = self.orientation = "w"
            elif matrix_to_placement(matrix, "b") == chess.STARTING_BOARD_FEN:
                ori = self.orientation = "b"

        tb = self.tracker.board
        for r, c in unknown:
            prior = tb.piece_at(screen_to_square(r, c, ori)) if tb is not None else None
            matrix[r][c] = prior.symbol() if prior else "."

        res = Result(
            orientation=ori,
            both_sides=both_sides,
            unknown=len(unknown),
            mean_score=read.mean_score,
            set_name=read.set_name,
        )
        my_char = fixed_color or ori
        res.my_color = chess.WHITE if my_char == "w" else chess.BLACK

        placement = matrix_to_placement(matrix, ori)
        if placement == self._last_raw:
            self._stable += 1
        else:
            self._last_raw, self._stable = placement, 1
        if self._stable < 2:
            res.state, res.message = "settling", "Tahta okunuyor..."
            return res
        if placement == self._accepted and self.tracker.board is not None:
            lr = self.last_result
            lr.orientation, lr.unknown, lr.mean_score = res.orientation, res.unknown, res.mean_score
            lr.my_color = res.my_color
            lr.both_sides = both_sides
            lr.move_analysis = self.last_move_analysis
            lr.user_move_analysis = self.last_user_analysis
            lr.changed = False
            lr.move_fresh = False
            lr.user_move_fresh = False
            return lr

        board, track = self.tracker.update(placement, my_char, now)
        res.track = track
        if board is None:
            res.state = "waiting" if track == "wait" else "invalid"
            res.message = (
                "Hamle bekleniyor / taş sürükleniyor..."
                if track == "wait"
                else "Geçersiz konum okundu (tahta alanı ve kalibrasyonu kontrol edin)."
            )
            if track == "invalid":
                self._accepted = placement
            return res

        if track == "new_game":
            self.last_move_analysis = None
            self.last_user_analysis = None
            self._last_analyzed_move_key = None

        self._accepted = placement
        res.fen, res.turn, res.changed = board.fen(), board.turn, True

        # Yeni hamle(ler) oynandıysa Stockfish ile sınıflandır ve koç açıklaması üret
        if (track == "move" or self._force_reanalyze) and self.engine is not None:
            self._force_reanalyze = False
            steps = self.tracker.last_step_moves
            if not steps and self.tracker.last_board_before is not None and self.tracker.last_move is not None:
                steps = [(self.tracker.last_board_before, self.tracker.last_move)]

            eval_time = float(self.cfg.get("STOCKFISH_TIME_LIMIT", 0.18))
            eval_depth = int(self.cfg.get("STOCKFISH_DEPTH_LIMIT", 16))

            if both_sides and steps:
                if len(steps) >= 2 and steps[0][0].turn == res.my_color:
                    try:
                        u_prev = self.engine.evaluate_move(
                            steps[0][0], steps[0][1],
                            time_limit=min(0.12, eval_time),
                            depth=min(12, eval_depth),
                            is_user_move=True,
                        )
                        if u_prev is not None:
                            self.last_user_analysis = u_prev
                    except Exception:
                        pass

                b_bef, mv = steps[-1]
                m_key = (b_bef.board_fen(), mv.uci())
                if m_key != self._last_analyzed_move_key:
                    self._last_analyzed_move_key = m_key
                    is_u = (b_bef.turn == res.my_color)
                    try:
                        an = self.engine.evaluate_move(
                            b_bef, mv,
                            time_limit=eval_time,
                            depth=eval_depth,
                            is_user_move=is_u,
                        )
                        if an is not None:
                            self.last_move_analysis = an
                            res.move_fresh = True
                            if is_u:
                                self.last_user_analysis = an
                                res.user_move_fresh = True
                    except Exception:
                        pass
            else:
                user_steps = [(b_bef, mv) for (b_bef, mv) in steps if b_bef.turn == res.my_color]
                if user_steps:
                    b_bef, mv = user_steps[-1]
                    m_key = (b_bef.board_fen(), mv.uci())
                    if m_key != self._last_analyzed_move_key:
                        self._last_analyzed_move_key = m_key
                        try:
                            u_an = self.engine.evaluate_move(
                                b_bef, mv,
                                time_limit=eval_time,
                                depth=eval_depth,
                                is_user_move=True,
                            )
                            if u_an is not None:
                                self.last_user_analysis = u_an
                                self.last_move_analysis = u_an
                                res.user_move_fresh = True
                                res.move_fresh = True
                        except Exception:
                            pass

        res.user_move_analysis = self.last_user_analysis
        res.move_analysis = self.last_move_analysis
        return self._analyse(board, res)

    def _analyse(self, board, res):
        if board.is_game_over():
            res.state = "over"
            res.message = "Oyun bitti: " + (board.result(claim_draw=False) or "")
            self.last_result = res
            return res

        # "Sadece sıra bendeyken öner" (İkisi de seçili değilse uygulanır)
        if not res.both_sides and self.cfg.get("ONLY_MY_TURN", True) and board.turn != res.my_color:
            res.state, res.message = "opponent", "Rakibin sırası..."
            self.last_result = res
            return res

        if self.engine is None:
            res.state, res.message = "no_engine", "Stockfish bulunamadı."
            self.last_result = res
            return res

        key = (
            board.fen(),
            self.cfg.get("STOCKFISH_TIME_LIMIT", 0.18),
            self.cfg.get("STOCKFISH_DEPTH_LIMIT", 16),
        )
        if key == self._cache_key:
            sugg = self._cache_val
        else:
            sugg = self.engine.analyse(
                board,
                self.cfg.get("STOCKFISH_TIME_LIMIT", 0.18),
                self.cfg.get("STOCKFISH_DEPTH_LIMIT", 16),
                multipv=1,
            )
            self._cache_key, self._cache_val = key, sugg

        res.suggestions = sugg
        res.state = "ok"
        res.message = ""
        self.last_result = res
        return res
