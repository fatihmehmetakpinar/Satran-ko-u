"""
Oyun takipçisi: ekrandan okunan taş dizilişini yasal hamlelerle eşleştirerek gerçek bir
chess.Board tutar. Ayrıca son oynanan hamleyi, hamle öncesi tahtayı ve aynı tarama
adımında gerçekleşen çoklu hamleleri (ör. botun anında cevap vermesi) saklayarak
Chess.com tarzı "Hamleyi Analiz Et" ve Koç modülüne tam bağlam sağlar.

gereksinimler: python-chess ve standart time, typing modülleri.
başka hiçbir proje dosyasına bağımlı değil, tek başına da test edilebilir.

NOT: Taş oynatılırken analiz yapmaya çalışıyor düzeltilecek
F: +ms uzattım gereksiz fazla okuyordu
NOT: piyon terfi menüsü açılınca 1 saniye sonra resync yapıyo ona dokunmadık son hali bu

B: taş oynatılırken analiz yapmaya çalışıyo, fareyle taşı tutup düşünürken ekran wait'e düşüyo
F: config'deki tarama süresini (SCAN_INTERVAL_MS) 120ms'e çıkardım eskiden gereksiz çok sık okuyodu
B: taşı elimde 1 saniyeden uzun tutarsam SETTLE = 1.0 doluyo bu sefer eksik taşla resync yapıyo
F: evet o yüzden sunumda taşı sürükleyip bekletme, tıkla-tıkla oyna ya da hızlı bırak
B: _find_path(placement, 2) kısmı baya iyi çalışıyo ama, bota karşı oynarken 2 hamleyi tek seferde yakalıyo
F: derinliği 3 denedim bi ara ama orta oyunda tüm yasal hamlelerin küpü kastı, 2 tam kararında
B: analiz tahtasında geri tuşuna basınca ne oluyo
F: geri alma yasal hamle olmadığı için 1 saniye bekleyip _from_placement ile sıfırdan tahtayı senkronluyo
B: _infer_castling şahla kale yerindeyse rok hakkı var kabul ediyo, ya daha önce oynadılarsa
F: maçın başından beri açıksa zaten board.push() rok hakkını doğru tutuyo, o fonksiyon sadece ortadan açınca tahmin etmek için
"""
import time
from typing import List, Optional, Tuple

import chess

START_PLACEMENT = chess.STARTING_BOARD_FEN


class GameTracker:
    SETTLE = 1.0          # açıklanamayan değişiklik bu kadar sürerse tahta yeniden senkronlanır (sn)

    def __init__(self):
        self.board: Optional[chess.Board] = None
        self.last_board_before: Optional[chess.Board] = None
        self.last_move: Optional[chess.Move] = None
        self.last_step_moves: List[Tuple[chess.Board, chess.Move]] = []
        self._pending: Optional[str] = None
        self._pending_since: float = 0.0

    def reset(self):
        self.board = None
        self.last_board_before = None
        self.last_move = None
        self.last_step_moves = []
        self._pending = None
        self._pending_since = 0.0

    def update(self, placement: str, turn_hint: str, now: Optional[float] = None) -> Tuple[Optional[chess.Board], str]:
        """
        placement: FEN'in ilk alanı (beyaz altta normalize edilmiş taş dizilişi).
        turn_hint: 'w' / 'b' – bağlam kaybolursa sıranın kimde olduğuna dair tahmin.
        Döner: (board | None, durum) ; durum: same | move | new_game | resync | wait | invalid
        """
        now = time.monotonic() if now is None else now
        self.last_step_moves = []

        if self.board is not None and self.board.board_fen() == placement:
            self._pending = None
            return self.board, "same"

        if placement == START_PLACEMENT:
            self.board = chess.Board()
            self.last_board_before = None
            self.last_move = None
            self._pending = None
            return self.board, "new_game"

        if self.board is not None:
            path = self._find_path(placement, 2)
            if path:
                steps: List[Tuple[chess.Board, chess.Move]] = []
                for mv in path:
                    before = self.board.copy(stack=False)
                    steps.append((before, mv))
                    self.last_board_before = before
                    self.last_move = mv
                    self.board.push(mv)
                self.last_step_moves = steps
                self._pending = None
                return self.board, "move"
            if self._pending != placement:
                self._pending = placement
                self._pending_since = now
                return None, "wait"
            if now - self._pending_since < self.SETTLE:
                return None, "wait"

        b = self._from_placement(placement, turn_hint)
        if b is None:
            return None, "invalid"
        self.board = b
        self.last_board_before = None
        self.last_move = None
        self._pending = None
        return b, "resync"

    def flip_turn(self):
        if self.board is not None:
            self.board.turn = not self.board.turn
            self.board.ep_square = None

    def _find_path(self, placement: str, depth: int):
        frontier = [([], self.board.copy(stack=False))]
        for d in range(depth):
            nxt = []
            for path, bd in frontier:
                for mv in list(bd.legal_moves):
                    b2 = bd.copy(stack=False)
                    b2.push(mv)
                    if b2.board_fen() == placement:
                        return path + [mv]
                    if d + 1 < depth:
                        nxt.append((path + [mv], b2))
            frontier = nxt
        return None

    @staticmethod
    def _infer_castling(placement: str) -> str:
        try:
            bb = chess.BaseBoard(placement)
        except ValueError:
            return "-"
        rights = ""
        wk, bk = bb.piece_at(chess.E1), bb.piece_at(chess.E8)
        if wk == chess.Piece(chess.KING, chess.WHITE):
            if bb.piece_at(chess.H1) == chess.Piece(chess.ROOK, chess.WHITE):
                rights += "K"
            if bb.piece_at(chess.A1) == chess.Piece(chess.ROOK, chess.WHITE):
                rights += "Q"
        if bk == chess.Piece(chess.KING, chess.BLACK):
            if bb.piece_at(chess.H8) == chess.Piece(chess.ROOK, chess.BLACK):
                rights += "k"
            if bb.piece_at(chess.A8) == chess.Piece(chess.ROOK, chess.BLACK):
                rights += "q"
        return rights or "-"

    def _from_placement(self, placement: str, turn_hint: str) -> Optional[chess.Board]:
        castling = self._infer_castling(placement)
        other = "b" if turn_hint == "w" else "w"
        for turn in (turn_hint, other):
            try:
                b = chess.Board(f"{placement} {turn} {castling} - 0 1")
            except ValueError:
                return None
            if b.is_valid():
                return b
        return None
