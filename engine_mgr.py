"""
Stockfish Yönetimi
Motoru bulma, doğrulama, indirme, MultiPV analiz ve Chess.com tarzı hamle sınıflandırma / koçluk.

gereksinimler: python-chess, requests, standart io, os, shutil, subprocess, zipfile, ctypes.
stockfish klasörünün içinde çalışan bir stockfish exe dosyası olması lazım.
bulamazsa ve AUTO_DOWNLOAD_STOCKFISH true ise github releases üzerinden kendi indirmeye çalışıyo (internet lazım).
tactics_analyzer.py dosyasını çağırıyo.

NOT: Stockfish'i buluyor ama ismi farklı bulamadığında indirme ve benzer isim taraması yaptırılacak
NOT: engine başka pcde çalışmıyor hatasına bakıldı, işlemci komut seti uyuşmazlığı (avx2 vs) olabiliyo
NOT: evaluate_move içinde post_suggs multipv=1 ile çağrılıyo, tricky hamle için multipv=2 yapılıp 2. cevap da gönderilebilir ama şimdilik dokunmadık
NOT: MoveSuggestion içindeki human_prob, hybrid_score alanları eski maia denemesinden kalma, şu an boş duruyo

B: engine başka pcde çalışmıyor hatayı bulamadım, senin attığın klasörü kopyaladım açılmadı
F: benim stockfish klasöründe stockfish-windows-x86-64-universal.exe var, senin öteki pcde işlemci eski mi
B: eski biraz evet, avx2 desteklemiyosa direkt patlıyomuş galiba, loga da doğru düzgün yazmadı
F: _cpu_has ile avx2 (40) ve sse4.1 (37) kontrolü koydum ama o sadece indirirken çalışıyo, klasörde hazır bozuk exe varsa önce onu deniyo
B: haa o zaman başka pcde çalıştırırken stockfish klasörünü boş bırakıp internetle açsak kendi uyumlu olanı indirir mi
F: aynen AUTO_DOWNLOAD_STOCKFISH açıksa githubdan indirip test ediyo, açılmazsa bi alt varyanta geçiyo
B: yurt interneti gidikken açtım logda 15 satır github api name resolution error basmış
F: internet yokken 3 linki de tek tek deniyo ondan uzuyo, sunumda telefondan internet paylaşırız zaten stockfish hazır inik duruyo
B: bi ara tahta yanlış okununca 9 piyon 3 vezir çıktı stockfish komple kilitlenmişti
F: _is_stockfish_safe fonksiyonunu o yüzden yazdım, imkansız taş sayısı varsa motora hiç yollamıyo çökme bitti
B: kanka bu arada tactics_analyzer'daki tricky hamle hiç tutmuyo fark ettin mi
F: ya onu ben de yeni gördüm, evaluate_move içinde rakibin sadece 1. cevabını (multipv=1) alıyoruz, 2. cevabı hiç yollamamışız
B: uğraşalım mı onunla yoksa erken mi verelim
F: valla her şey düzgün çalışıyo şimdi burayı değiştirip başka yeri patlatmayalım, erken verip kurtulalım diyorum
"""
import io
import os
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import chess
import chess.engine

import tactics_analyzer
from tactics_analyzer import DeepMoveAnalysis, PIECE_NAMES_TR, cp_to_win_percent

RELEASE_API = "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest"
RELEASE_DL = "https://github.com/official-stockfish/Stockfish/releases/latest/download/{}"


@dataclass
class MoveSuggestion:
    rank: int
    uci: str
    san: str
    from_sq: int
    to_sq: int
    win: float                  # Stockfish kazanma yüzdesi (0-100)
    cp: Optional[int]           # centipawn (mat ise None)
    mate: Optional[int]         # mat sayısı (yoksa None)
    depth: int = 0
    piece_tr: str = "Taş"       # Piyon, At, Fil, Kale, Vezir, Şah
    color_tr: str = "Beyaz"     # Beyaz / Siyah
    captured_tr: str = ""       # Alınan taş adı (varsa)
    is_castling: str = ""       # "Kısa Rok" / "Uzun Rok" / ""
    promotion_tr: str = ""      # Terfi edilen taş adı (varsa)
    gives_check: bool = False   # Şah çekiyor mu
    pv_san: List[str] = field(default_factory=list)   # Önerilen devam yolu (SAN)
    # GPU Sinir Ağı ( Maia / LCZero) verileri
    human_prob: float = 0.0     # İnsan oynama olasılığı (%0-100)
    positional_score: float = 0.0
    style_tag: str = "Pozisyonel"
    hybrid_score: float = 0.0
    # Semantik taktik ve tehdit/koruma verileri
    natural_summary: str = ""
    threats_text: List[str] = field(default_factory=list)
    defended_text: List[str] = field(default_factory=list)
    hanging_text: List[str] = field(default_factory=list)
    threat_arrows: List[Tuple[int, int]] = field(default_factory=list)
    defense_arrows: List[Tuple[int, int]] = field(default_factory=list)
    hanging_squares: List[int] = field(default_factory=list)

    @property
    def from_name(self) -> str:
        return chess.square_name(self.from_sq)

    @property
    def to_name(self) -> str:
        return chess.square_name(self.to_sq)

    def score_text(self) -> str:
        if self.mate is not None:
            return f"M{self.mate}"
        return f"{(self.cp or 0) / 100.0:+.2f}"

    def short_tr(self) -> str:
        if self.is_castling:
            return f"{self.is_castling} ({self.from_name} → {self.to_name})"
        act = f"x{self.to_name}" if self.captured_tr else f"→ {self.to_name}"
        chk = "+" if self.gives_check else ""
        return f"{self.piece_tr}: {self.from_name} {act}{chk}"

    def turkish_text(self) -> str:
        if self.is_castling:
            return f"{self.color_tr} {self.is_castling} ({self.from_name} → {self.to_name})"
        detail = []
        if self.captured_tr:
            detail.append(f"{self.to_name}'deki {self.captured_tr} taşını al")
        if self.promotion_tr:
            detail.append(f"{self.promotion_tr} terfisi")
        if self.gives_check:
            detail.append("Şah çek!")
        extra = f" ({', '.join(detail)})" if detail else ""
        return f"{self.color_tr} {self.piece_tr}: {self.from_name} → {self.to_name}{extra}"

    def speech_text(self) -> str:
        if self.is_castling:
            return f"{self.is_castling} yapın. Başarı oranı yüzde {int(round(self.win))}."
        action = f"{self.to_name} karesindeki {self.captured_tr} taşını alın" if self.captured_tr else f"{self.to_name} karesine oynayın"
        chk = ", şah çekin" if self.gives_check else ""
        return f"{self.color_tr} {self.piece_tr}, {self.from_name} karesinden {action}{chk}. Başarı yüzde {int(round(self.win))}."


def _describe_move(board: chess.Board, mv: chess.Move):
    piece = board.piece_at(mv.from_square)
    piece_tr = PIECE_NAMES_TR.get(piece.piece_type, "Taş") if piece else "Taş"
    color_tr = "Beyaz" if board.turn == chess.WHITE else "Siyah"

    is_castling = ""
    if board.is_castling(mv):
        is_castling = "Kısa Rok" if board.is_kingside_castling(mv) else "Uzun Rok"

    captured_tr = ""
    if board.is_capture(mv):
        if board.is_en_passant(mv):
            captured_tr = "Piyon"
        else:
            cap_p = board.piece_at(mv.to_square)
            captured_tr = PIECE_NAMES_TR.get(cap_p.piece_type, "Taş") if cap_p else "Taş"

    promotion_tr = PIECE_NAMES_TR.get(mv.promotion, "") if mv.promotion else ""
    gives_check = board.gives_check(mv)
    return piece_tr, color_tr, captured_tr, is_castling, promotion_tr, gives_check


def _pv_to_san(board: chess.Board, pv: List[chess.Move], max_len: int = 4) -> List[str]:
    out = []
    tmp = board.copy(stack=False)
    for m in pv[:max_len]:
        if m in tmp.legal_moves:
            out.append(tmp.san(m))
            tmp.push(m)
        else:
            break
    return out



# Motoru bulma / indirme

def candidate_stockfish_paths(configured_path, base_dir):
    cands = []
    roots = [base_dir, os.path.dirname(os.path.abspath(base_dir))]
    for root in roots:
        sf_dir = os.path.join(root, "stockfish")
        if os.path.isdir(sf_dir):
            for name in sorted(os.listdir(sf_dir)):
                if name.lower().endswith(".exe") or name.lower() == "stockfish":
                    p = os.path.join(sf_dir, name)
                    if p not in cands:
                        cands.append(p)
    if configured_path:
        if os.path.isabs(configured_path):
            if configured_path not in cands:
                cands.insert(0, configured_path)
        else:
            for root in reversed(roots):
                p = os.path.join(root, configured_path)
                if p not in cands:
                    cands.insert(0, p)
    which_sf = shutil.which("stockfish")
    if which_sf and which_sf not in cands:
        cands.append(which_sf)
    return [c for c in cands if c and os.path.isfile(c)]


def find_stockfish(configured_path, base_dir):
    cands = candidate_stockfish_paths(configured_path, base_dir)
    return cands[0] if cands else None


def _cpu_has(feature_id):
    if os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(feature_id))
    except Exception:
        return False


def preferred_assets():
    order = []
    if _cpu_has(40):        # AVX2
        order += ["stockfish-windows-x86-64-avx2.zip"]
    if _cpu_has(37):        # SSE4.1
        order += ["stockfish-windows-x86-64-sse41-popcnt.zip"]
    order += [
        "stockfish-windows-x86-64-avx2.zip",
        "stockfish-windows-x86-64-sse41-popcnt.zip",
        "stockfish-windows-x86-64.zip",
    ]
    seen, out = set(), []
    for n in order:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def download_stockfish(dest_dir, log=print):
    import requests
    os.makedirs(dest_dir, exist_ok=True)
    names = preferred_assets()
    urls = []
    try:
        r = requests.get(RELEASE_API, timeout=15, headers={"Accept": "application/vnd.github+json"})
        r.raise_for_status()
        assets = {a["name"]: a["browser_download_url"] for a in r.json().get("assets", [])}
        for n in names:
            if n in assets:
                urls.append((n, assets[n]))
        if not urls:
            wins = {n: u for n, u in assets.items()
                    if "windows" in n and n.endswith(".zip") and "x86-64" in n}
            for token in ("avx2", "sse41-popcnt", "modern", "ssse3", "sse2"):
                for n, u in wins.items():
                    if token in n and (n, u) not in urls:
                        urls.append((n, u))
            for n, u in wins.items():
                if n.endswith("x86-64.zip") and (n, u) not in urls:
                    urls.append((n, u))
    except Exception as e:
        log(f"GitHub API'ye ulaşılamadı ({e}); doğrudan bağlantı deneniyor.")
    if not urls:
        urls = [(n, RELEASE_DL.format(n)) for n in names]

    last_err = None
    for name, url in urls:
        try:
            log(f"Stockfish indiriliyor: {name} ...")
            with requests.get(url, stream=True, timeout=30) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("Content-Length", 0))
                buf = io.BytesIO()
                done, last_pct = 0, -10
                for chunk in resp.iter_content(chunk_size=1 << 20):
                    buf.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = int(done * 100 / total)
                        if pct - last_pct >= 10:
                            last_pct = pct
                            log(f"  %{pct}")
            with zipfile.ZipFile(buf) as zf:
                exes = [n for n in zf.namelist() if n.lower().endswith(".exe")]
                if not exes:
                    raise RuntimeError("zip içinde .exe bulunamadı")
                target = os.path.join(dest_dir, "stockfish.exe")
                with zf.open(exes[0]) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            test_eng = StockfishEngine(target)
            test_eng.start()
            test_eng.stop()
            log(f"Stockfish hazır ve doğrulandı: {target}")
            return target
        except Exception as e:
            last_err = e
            log(f"  {name} çalıştırılamadı, sıradaki varyant deneniyor: {e}")
    raise RuntimeError(f"Stockfish indirilemedi: {last_err}")



# Motor Sarmalayıcı

class StockfishEngine:
    def __init__(self, path):
        self.path = path
        self.engine = None
        self.name = ""

    @staticmethod
    def _is_stockfish_safe(board: chess.Board) -> bool:
        """Stockfish'i çökertebilecek imkansız taş sayılarını filtreler."""
        if not board.is_valid():
            return False
        for color in (chess.WHITE, chess.BLACK):
            pawns = len(board.pieces(chess.PAWN, color))
            queens = len(board.pieces(chess.QUEEN, color))
            rooks = len(board.pieces(chess.ROOK, color))
            bishops = len(board.pieces(chess.BISHOP, color))
            knights = len(board.pieces(chess.KNIGHT, color))
            if pawns > 8:
                return False
            promoted = (
                max(0, queens - 1)
                + max(0, rooks - 2)
                + max(0, bishops - 2)
                + max(0, knights - 2)
            )
            if promoted > (8 - pawns):
                return False
        return True

    def start(self):
        self.stop()
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        work_dir = os.path.dirname(os.path.abspath(self.path))
        if os.path.isdir(work_dir):
            kwargs["cwd"] = work_dir
        self.engine = chess.engine.SimpleEngine.popen_uci(self.path, **kwargs)
        self.name = self.engine.id.get("name", "Stockfish")
        self.engine.analyse(chess.Board(), chess.engine.Limit(depth=1))

    def stop(self):
        if self.engine is not None:
            try:
                self.engine.quit()
            except Exception:
                try:
                    self.engine.close()
                except Exception:
                    pass
            self.engine = None

    def analyse(self, board: chess.Board, time_limit=0.18, depth=16, multipv=3) -> List[MoveSuggestion]:
        if board.is_game_over() or not self._is_stockfish_safe(board):
            return []
        if self.engine is None:
            try:
                self.start()
            except Exception:
                return []
        limit = chess.engine.Limit(time=float(time_limit), depth=int(depth))
        try:
            infos = self.engine.analyse(board, limit, multipv=int(multipv))
        except (chess.engine.EngineTerminatedError, chess.engine.EngineError, OSError):
            self.engine = None
            try:
                self.start()
                infos = self.engine.analyse(board, limit, multipv=int(multipv))
            except Exception:
                self.engine = None
                return []
        if isinstance(infos, dict):
            infos = [infos]
        out = []
        for idx, info in enumerate(infos):
            pv = info.get("pv") or []
            if not pv or "score" not in info:
                continue
            mv = pv[0]
            score = info["score"].pov(board.turn)
            if score.is_mate():
                m = score.mate()
                win = cp_to_win_percent(None, m)
                cp, mate = None, m
            else:
                cp = score.score()
                win = cp_to_win_percent(cp, None)
                mate = None
            piece_tr, color_tr, captured_tr, is_castling, promotion_tr, gives_check = _describe_move(board, mv)
            (
                threats_text,
                defended_text,
                hanging_text,
                motifs_text,
                natural_summary,
                threat_arrows,
                defense_arrows,
                hanging_squares,
            ) = tactics_analyzer.analyze_tactics(board, mv)
            out.append(
                MoveSuggestion(
                    rank=idx,
                    uci=mv.uci(),
                    san=board.san(mv),
                    from_sq=mv.from_square,
                    to_sq=mv.to_square,
                    win=win,
                    cp=cp,
                    mate=mate,
                    depth=int(info.get("depth", 0)),
                    piece_tr=piece_tr,
                    color_tr=color_tr,
                    captured_tr=captured_tr,
                    is_castling=is_castling,
                    promotion_tr=promotion_tr,
                    gives_check=gives_check,
                    pv_san=_pv_to_san(board, pv, max_len=4),
                    natural_summary=natural_summary,
                    threats_text=threats_text,
                    defended_text=defended_text,
                    hanging_text=hanging_text,
                    threat_arrows=threat_arrows,
                    defense_arrows=defense_arrows,
                    hanging_squares=hanging_squares,
                )
            )
        return out

    def evaluate_move(
        self,
        board_before: chess.Board,
        move: chess.Move,
        time_limit: float = 0.20,
        depth: int = 16,
        is_user_move: bool = True,
    ) -> Optional[DeepMoveAnalysis]:
        """
        Chess.com tarzı "Hamleyi Analiz Et" & Koçluk motoru:
        Hamle öncesi en iyi 2 varyantı ve hamle sonrası rakibin en iyi cevabını analiz ederek
        Delta W farkını hesaplar, neden iyi/kötü olduğunu açıklar ve daha iyi hamleyi döndürür.
        """
        if not self._is_stockfish_safe(board_before) or move not in board_before.legal_moves:
            return None

        pre_suggs = self.analyse(board_before, time_limit=time_limit, depth=depth, multipv=2)
        if not pre_suggs:
            return None

        best_sugg = pre_suggs[0]
        best_move = chess.Move.from_uci(best_sugg.uci)
        win_before = best_sugg.win
        cp_before = best_sugg.cp
        mate_before = best_sugg.mate
        best_pv_san = list(best_sugg.pv_san)
        second_best_win = pre_suggs[1].win if len(pre_suggs) > 1 else None

        opponent_reply: Optional[chess.Move] = None
        mate_after: Optional[int] = None
        win_after_opp_second: Optional[float] = None

        if move == best_move:
            win_after = best_sugg.win
            cp_after = best_sugg.cp
            mate_after = best_sugg.mate
        else:
            b_after = board_before.copy(stack=False)
            b_after.push(move)
            if b_after.is_checkmate():
                win_after = 100.0
                cp_after = 10000
                mate_after = 0
            elif b_after.is_game_over():
                win_after = 50.0
                cp_after = 0
                mate_after = None
            else:
                post_suggs = self.analyse(b_after, time_limit=time_limit, depth=max(10, depth - 2), multipv=2)
                if post_suggs:
                    opp_best = post_suggs[0]
                    win_after = round(100.0 - opp_best.win, 2)
                    cp_after = -opp_best.cp if opp_best.cp is not None else None
                    mate_after = -opp_best.mate if opp_best.mate is not None else None
                    
                    # Rakip 2. en iyi hamleyi oynarsa hamleyi yapanın kazanma yüzdesi
                    
                    if len(post_suggs) > 1:
                        win_after_opp_second = round(100.0 - post_suggs[1].win, 2)
                    try:
                        rep = chess.Move.from_uci(opp_best.uci)
                        if rep in b_after.legal_moves:
                            opponent_reply = rep
                    except ValueError:
                        opponent_reply = None
                else:
                    win_after = win_before
                    cp_after = cp_before
                    mate_after = mate_before

        return tactics_analyzer.classify_and_explain_move(
            board_before=board_before,
            move=move,
            best_move=best_move,
            win_before=win_before,
            win_after=win_after,
            second_best_win=second_best_win,
            cp_before=cp_before,
            cp_after=cp_after,
            mate_before=mate_before,
            mate_after=mate_after,
            best_pv_san=best_pv_san,
            opponent_reply=opponent_reply,
            is_played_move=True,
            is_user_move=is_user_move,
            win_after_opp_second=win_after_opp_second,
        )
