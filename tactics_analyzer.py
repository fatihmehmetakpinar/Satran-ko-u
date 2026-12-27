"""
Chess.com Tarzı Derin Hamle Sınıflandırma ("Analiz Et" + Canlı Koçluk Modülü) ve
Düz Mantık Semantik Taktik / Tehdit / Koruma / Boşta Taş Asistanı.
Hem kendi hamlelerini hem de isteğe bağlı olarak rakibin (iki takımın da) hamlelerini yorumlar.

gereksinimler: python-chess ve aynı klasörde opening_book.py.
standart dataclasses ve typing modüllerini kullanıyo.

NOT: tricky eklenecek yeni gelmiş, matematiği hesaplanacak
F: matematikleri ayarlamadım tricky move okunmuyo ve rastgele her hamleye bunu diyor ayrı bir fonksiyon oluştur
B: semboller yerinden kayıyor tam ortalı değil
NOT: tricky açıklamasında "hamele" yazım hatası kalmış
NOT: bedava taş alınca (örneğin fxe5 ile vezir alınca) bazen brilliant veriyo, feda kontrolüne bakılması lazım

B: yeni bir rozet gelmiş chess.com'a o ne
F: tricky diye bir şey gelmiş kategori kısmına ekledim de matematiğini oturtamadım, oyuna 1.f3 başlıyorum tricky diyo
B: harbiden logda 21:58'de rakip e6 oynamış ona da "taşını boşta bıraktı tricky" yazmış gülmekten öldüm
F: eski if bloğunda delta_win üst sınırı koymamışım, missed_win'i bile ezip her şeye tricky basıyodu
B: ayrı fonksiyon oluştur dedin ya _has_tricky_tactical_hook yazdık bi de trap_gap >= 12 ekledik artık saçmalamıyo
F: ama engine_mgr'den win_after_opp_second None geldiği için şimdi de hiç tricky vermiyo haberin olsun
B: boşver yanlış yere her hamleye tricky demesinden iyidir, hocaya anlatırken sınıflandırma mantığı hazır motor kısmı genişletilebilir deriz
F: bi de geçen 22:56'da rakip benim boşta kalan veziri piyonla aldı (fxe5) program ona BRILLIANT verdi
B: o hamlede arkada başka bi taşı saldırı altında kalmıştır, _is_piece_sacrifice_or_left_en_prise onu feda sanmıştır
F: aynen ama projeyi erken verip aradan çıkaralım diyoruz, şimdi karıştırıp düzgün çalışan yerleri bozmayalım çoğu maçta çatal açmaz açarak hücum hepsi çalışıyo
B: semboller rozetin içinde hâlâ hafif kayık duruyo o nolcak
F: gui.py tarafında font boyutuyla oynamak lazım, çok göze batmıyo kalsın böyle
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import chess

import opening_book

PIECE_NAMES_TR = {
    chess.PAWN: "Piyon",
    chess.KNIGHT: "At",
    chess.BISHOP: "Fil",
    chess.ROOK: "Kale",
    chess.QUEEN: "Vezir",
    chess.KING: "Şah",
}

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 300,
    chess.BISHOP: 310,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 10000,
}

# Chess.com tarzı hamle sınıflandırma rozetleri ve renk kodları
MOVE_CATEGORIES: Dict[str, Dict[str, str]] = {
    "book": {
        "title": "OPENING MOVE (Açılış Hamlesi)",
        "short": "Opening",
        "symbol": "📖",
        "color": "#a88865",
        "bg": "#33281d",
        "desc": "Standart açılış teorisine uygun kitap hamlesi.",
    },
    "brilliant": {
        "title": "BRILLIANT (Parlak)",
        "short": "Brilliant",
        "symbol": "‼",
        "color": "#1baca6",
        "bg": "#0d3b39",
        "desc": "Parlak taş fedası veya derin taktiksel kazanç!",
    },
    "great": {
        "title": "GREAT MOVE (Harika)",
        "short": "Great",
        "symbol": "!",
        "color": "#5c8bb0",
        "bg": "#152b3d",
        "desc": "Konumu kurtaran veya tek üstünlük yolunu bulan kritik hamle.",
    },
    "best": {
        "title": "BEST MOVE (En İyi)",
        "short": "Best",
        "symbol": "★",
        "color": "#81b64c",
        "bg": "#1e3312",
        "desc": "Motorun 1 numaralı en güçlü tercihi.",
    },
    "excellent": {
        "title": "EXCELLENT (Mükemmel)",
        "short": "Excellent",
        "symbol": "👍",
        "color": "#96bc4b",
        "bg": "#213314",
        "desc": "En iyi hamleye çok yakın, üstünlüğü koruyan güçlü tercih.",
    },
    "good": {
        "title": "GOOD MOVE (İyi)",
        "short": "Good",
        "symbol": "✓",
        "color": "#96af8b",
        "bg": "#222b1f",
        "desc": "Sağlam ve oynanabilir alternatif.",
    },
    "tricky":{
        "title": "TRICKY (Yanıltıcı)",
        "short": "Tricky",
        "symbol": "‽",
        "color": "#9c8c8c",
        "bg": "#213314",
        "desc": "Rakibini kandırmak için oynanmış tehlikeli bir hamele yada bir hata.",
    },
    "missed_win": {
        "title": "MISS (Kaçırılan Kazanç)",
        "short": "Miss",
        "symbol": "⊘",
        "color": "#f0a010",
        "bg": "#3b2806",
        "desc": "Rakibin hatasını cezalandıran net kazanç fırsatı kaçırıldı.",
    },
    "inaccuracy": {
        "title": "INACCURACY (Pürüz)",
        "short": "Inaccuracy",
        "symbol": "⁈",
        "color": "#f7c631",
        "bg": "#3b300a",
        "desc": "Pozisyon üstünlüğünü zedeleyen hafif pürüz.",
    },
    "mistake": {
        "title": "MISTAKE (Hata)",
        "short": "Mistake",
        "symbol": "?",
        "color": "#e6912c",
        "bg": "#3b2200",
        "desc": "Önemli bir avantajı rakibe devreden ciddi hata.",
    },
    "blunder": {
        "title": "BLUNDER (Büyük Hata)",
        "short": "Blunder",
        "symbol": "⁇",
        "color": "#ca3431",
        "bg": "#3d0f0e",
        "desc": "Oyunu doğrudan kaybettiren veya taş hediye eden vahim hata!",
    },
}


def cp_to_win_percent(cp: Optional[int], mate: Optional[int] = None) -> float:
    """
    Standart Sigmoid Kazanma Olasılığı Formülü:
    W = 1 / (1 + 10^(-cp / 400)) * 100
    """
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    if cp is None:
        return 50.0
    return round(100.0 / (1.0 + 10.0 ** (-float(cp) / 400.0)), 2)


@dataclass
class DeepMoveAnalysis:
    move_uci: str = ""
    move_san: str = ""
    move_tr: str = ""
    from_sq: int = -1
    to_sq: int = -1
    mover_color: Optional[bool] = None       # True: Beyaz, False: Siyah
    is_user_move: bool = True                # Hamleyi yapan kullanıcı tarafı mı?
    mover_tag: str = ""                      # Örn: "⬜ Beyaz (Sen)" / "⬛ Siyah (Rakip)"
    is_played_move: bool = False             # Gerçekten oynanan bir hamle mi?
    category_key: str = "best"
    category_title: str = "BEST MOVE (En İyi)"
    badge_short: str = "Best"
    symbol: str = "★"
    badge_color: str = "#81b64c"
    badge_bg: str = "#1e3312"
    opening_name: str = ""
    win_before: float = 50.0
    win_after: float = 50.0
    delta_win: float = 0.0
    cp_before: Optional[int] = 0
    cp_after: Optional[int] = 0
    mate_before: Optional[int] = None
    mate_after: Optional[int] = None
    best_move_uci: str = ""
    best_move_san: str = ""
    best_move_tr: str = ""
    best_from_sq: int = -1
    best_to_sq: int = -1
    best_pv_san: List[str] = field(default_factory=list)
    opponent_reply_san: str = ""
    opponent_reply_tr: str = ""
    # Koçluk açıklamaları
    coach_why: str = ""                      # Hamlenin NEDEN iyi / NEDEN kötü olduğu
    coach_better_why: str = ""               # Daha iyi hamlenin neden üstün olduğu
    should_show_better_arrow: bool = False   # Tahtada otomatik daha iyi hamle oku gösterilsin mi?
    # Semantik taktik verileri
    threats_text: List[str] = field(default_factory=list)
    defended_text: List[str] = field(default_factory=list)
    hanging_text: List[str] = field(default_factory=list)
    motifs_text: List[str] = field(default_factory=list)
    natural_summary: str = ""
    speech_summary: str = ""
    # Overlay okları: [(from_sq, to_sq), ...]
    threat_arrows: List[Tuple[int, int]] = field(default_factory=list)
    defense_arrows: List[Tuple[int, int]] = field(default_factory=list)
    hanging_squares: List[int] = field(default_factory=list)


def _format_move_tr(board: chess.Board, move: chess.Move) -> str:
    piece = board.piece_at(move.from_square)
    piece_tr = PIECE_NAMES_TR.get(piece.piece_type, "Taş") if piece else "Taş"
    f_name = chess.square_name(move.from_square)
    t_name = chess.square_name(move.to_square)
    if board.is_castling(move):
        cast = "Kısa Rok" if board.is_kingside_castling(move) else "Uzun Rok"
        return f"{cast} ({f_name} → {t_name})"
    if board.is_capture(move):
        return f"{piece_tr} x{t_name} ({f_name} → {t_name})"
    return f"{piece_tr} {t_name} ({f_name} → {t_name})"


def _is_piece_sacrifice_or_left_en_prise(board_before: chess.Board, move: chess.Move) -> bool:
    """
    Oynanan hamlenin bilinçli bir taş fedası olup olmadığını veya kendi değerli taşımızı
    rakip saldırısı altında (boşta/az korunan) bırakıp bırakmadığını kontrol eder.
    """
    mover = board_before.turn
    enemy = not mover
    b_after = board_before.copy(stack=False)
    b_after.push(move)

    moved_piece = b_after.piece_at(move.to_square)
    if moved_piece and moved_piece.piece_type != chess.KING:
        my_val = PIECE_VALUES[moved_piece.piece_type]
        enemy_attackers = b_after.attackers(enemy, move.to_square)
        my_defenders = b_after.attackers(mover, move.to_square)
        if enemy_attackers:
            min_attacker_val = min(
                PIECE_VALUES[b_after.piece_at(sq).piece_type]
                for sq in enemy_attackers
                if b_after.piece_at(sq)
            )
            if min_attacker_val < my_val or not my_defenders:
                cap_piece = board_before.piece_at(move.to_square)
                cap_val = PIECE_VALUES[cap_piece.piece_type] if cap_piece else 0
                if my_val - cap_val >= 180:
                    return True

    for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        for sq in b_after.pieces(pt, mover):
            if sq == move.to_square:
                continue
            if b_after.is_attacked_by(enemy, sq) and not b_after.is_attacked_by(mover, sq):
                return True
    return False

def _has_tricky_tactical_hook(board_before: chess.Board, move: chess.Move) -> bool:
    """
    Sıradan zorunlu taş değişimlerini elemek için:
    - Taş fedası / boşta bırakma varsa, VEYA
    - Değerli bir taşımız (N/B/R/Q) rakip saldırısı altında bırakılıyorsa (ör. Na5'e karşı c4 fili), VEYA
    - Hamle alış değilse (sessiz tuzak hamlesi) True döner.
    """
    if _is_piece_sacrifice_or_left_en_prise(board_before, move):
        return True
    if not board_before.is_capture(move):
        return True

    mover = board_before.turn
    enemy = not mover
    b_after = board_before.copy(stack=False)
    b_after.push(move)

    for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        for sq in b_after.pieces(pt, mover):
            if sq == move.to_square:
                continue
            enemy_atks = b_after.attackers(enemy, sq)
            if enemy_atks:
                min_atk = min(
                    PIECE_VALUES[b_after.piece_at(a).piece_type]
                    for a in enemy_atks if b_after.piece_at(a)
                )
                if min_atk <= PIECE_VALUES[pt]:
                    return True
    return False


def analyze_tactics(board_before: chess.Board, move: chess.Move) -> Tuple[
    List[str], List[str], List[str], List[str], str, List[Tuple[int, int]], List[Tuple[int, int]], List[int]
]:
    """
    Düz mantık semantik taktik motoru:
    - Tehdit edilen karşı taşları ve kritik kareleri (çatal, açmaz, açarak saldırı) bulur.
    - Korunan kendi taşlarını saptar.
    - Hamle sonrası boşta (savunmasız) kalan taşları listeler.
    - Türkçe doğal dil özeti ve overlay için kırmızı/yeşil ok koordinatlarını üretir.
    """
    mover = board_before.turn
    enemy = not mover
    piece = board_before.piece_at(move.from_square)
    piece_tr = PIECE_NAMES_TR.get(piece.piece_type, "Taş") if piece else "Taş"
    from_name = chess.square_name(move.from_square)
    to_name = chess.square_name(move.to_square)

    b_after = board_before.copy(stack=False)
    b_after.push(move)

    threats_text: List[str] = []
    defended_text: List[str] = []
    hanging_text: List[str] = []
    motifs_text: List[str] = []
    threat_arrows: List[Tuple[int, int]] = []
    defense_arrows: List[Tuple[int, int]] = []
    hanging_squares: List[int] = []

    # 1. Doğrudan Tehditler
    direct_attacked_enemies = []
    for sq in b_after.attacks(move.to_square):
        target = b_after.piece_at(sq)
        if target and target.color == enemy:
            t_name = PIECE_NAMES_TR.get(target.piece_type, "Taş")
            sq_name = chess.square_name(sq)
            undefended = not b_after.is_attacked_by(enemy, sq)
            val_gain = PIECE_VALUES[target.piece_type] > PIECE_VALUES.get(piece.piece_type if piece else chess.PAWN, 100)
            if target.piece_type == chess.KING:
                threats_text.append(f"Karşı Şah ({sq_name}) — Doğrudan Şah Çekiş!")
                threat_arrows.append((move.to_square, sq))
                direct_attacked_enemies.append((sq, target))
            elif undefended or val_gain or target.piece_type != chess.PAWN:
                tag = " (korumasız!)" if undefended else ""
                threats_text.append(f"{t_name} ({sq_name} karesi){tag}")
                threat_arrows.append((move.to_square, sq))
                direct_attacked_enemies.append((sq, target))
            else:
                threats_text.append(f"{sq_name} piyonuna baskı")
                threat_arrows.append((move.to_square, sq))

    # 2. Çatal (Fork) Tespiti
    valuable_targets = [
        (sq, t) for sq, t in direct_attacked_enemies
        if PIECE_VALUES[t.piece_type] >= 300 or not b_after.is_attacked_by(enemy, sq)
    ]
    if len(valuable_targets) >= 2:
        names = " ve ".join(f"{PIECE_NAMES_TR[t.piece_type]} ({chess.square_name(sq)})" for sq, t in valuable_targets[:3])
        motifs_text.append(f"ÇATAL (Fork): {names} taşlarına çifte tehdit!")

    # 3. Açarak Hücum (Discovered Attack) Tespiti
    for my_sq in chess.SQUARES:
        if my_sq == move.to_square:
            continue
        my_p = b_after.piece_at(my_sq)
        if not my_p or my_p.color != mover or my_p.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        before_atks = board_before.attacks(my_sq)
        after_atks = b_after.attacks(my_sq)
        newly_atked = after_atks & ~before_atks
        for t_sq in newly_atked:
            t_p = b_after.piece_at(t_sq)
            if t_p and t_p.color == enemy and PIECE_VALUES[t_p.piece_type] >= 300:
                msg = f"AÇARAK HÜCUM: {chess.square_name(my_sq)}'deki {PIECE_NAMES_TR[my_p.piece_type]} → {PIECE_NAMES_TR[t_p.piece_type]} ({chess.square_name(t_sq)})"
                motifs_text.append(msg)
                threats_text.append(f"Açarak tehdit: {PIECE_NAMES_TR[t_p.piece_type]} ({chess.square_name(t_sq)})")
                threat_arrows.append((my_sq, t_sq))

    # 4. Açmaz (Pin) Tespiti
    for e_sq in chess.SQUARES:
        e_p = b_after.piece_at(e_sq)
        if e_p and e_p.color == enemy and e_p.piece_type != chess.KING:
            if b_after.is_pinned(enemy, e_sq) and not board_before.is_pinned(enemy, e_sq):
                motifs_text.append(f"AÇMAZ (Pin): {PIECE_NAMES_TR[e_p.piece_type]} ({chess.square_name(e_sq)}) şah önünde açmaza alındı!")

    # 5. Korunanlar
    for sq in b_after.attacks(move.to_square):
        friend = b_after.piece_at(sq)
        if friend and friend.color == mover and friend.piece_type != chess.KING:
            f_name = PIECE_NAMES_TR.get(friend.piece_type, "Taş")
            sq_name = chess.square_name(sq)
            under_enemy_fire = b_after.is_attacked_by(enemy, sq)
            tag = " (saldırı altındaki taşı koruyor)" if under_enemy_fire else ""
            defended_text.append(f"{f_name} ({sq_name}){tag}")
            defense_arrows.append((move.to_square, sq))

    # 6. Boşta Kalanlar
    for sq in chess.SQUARES:
        my_p = b_after.piece_at(sq)
        if not my_p or my_p.color != mover or my_p.piece_type == chess.KING:
            continue
        enemy_atks = b_after.attackers(enemy, sq)
        if not enemy_atks:
            continue
        my_defs = b_after.attackers(mover, sq)
        sq_name = chess.square_name(sq)
        p_name = PIECE_NAMES_TR[my_p.piece_type]
        if not my_defs:
            hanging_text.append(f"{sq_name} karesindeki {p_name} tamamen korumasız (boşta) kaldı!")
            hanging_squares.append(sq)
        else:
            min_atk = min(
                PIECE_VALUES[b_after.piece_at(a).piece_type]
                for a in enemy_atks if b_after.piece_at(a)
            )
            if min_atk < PIECE_VALUES[my_p.piece_type]:
                hanging_text.append(f"{sq_name} karesindeki {p_name} daha düşük değerli taşla alınabiliyor!")
                hanging_squares.append(sq)

    # 7. Doğal Dil Özeti
    clauses = []
    if board_before.is_castling(move):
        cast_type = "kısa rok" if board_before.is_kingside_castling(move) else "uzun rok"
        clauses.append(f"{cast_type} yaparak şahı güvenli bölgeye alıyor ve kaleyi oyuna sokuyor")
    elif board_before.is_capture(move):
        cap_p = board_before.piece_at(move.to_square)
        cap_name = PIECE_NAMES_TR.get(cap_p.piece_type, "piyon") if cap_p else "piyon"
        clauses.append(f"{to_name} karesindeki {cap_name.lower()} taşını ortadan kaldırıyor")

    if threats_text:
        t_clean = ", ".join(threats_text[:2])
        if "baskı" in t_clean.lower():
            clauses.append(f"{t_clean} kuruyor")
        else:
            clauses.append(f"{t_clean} üzerinde doğrudan baskı kuruyor")

    center_ctrl = [
        chess.square_name(sq)
        for sq in b_after.attacks(move.to_square)
        if sq in (chess.D4, chess.E4, chess.D5, chess.E5)
    ]
    if move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
        center_ctrl.insert(0, to_name)
    if center_ctrl:
        clauses.append(f"{' ve '.join(dict.fromkeys(center_ctrl))} merkez karelerini kontrol ediyor")

    if defended_text:
        d_clean = defended_text[0].split(" (")[0]
        clauses.append(f"{d_clean} savunmasını güçlendiriyor")

    if piece and piece.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) in (0, 7):
        kanat = "şah kanadı" if chess.square_file(move.from_square) >= 4 else "vezir kanadı"
        clauses.append(f"{kanat} gelişimini destekliyor")

    if motifs_text:
        clauses.append(motifs_text[0])

    if not clauses:
        clauses.append(f"{to_name} karesine yerleşerek pozisyonu sağlamlaştırıyor")

    natural_summary = f"{piece_tr} {to_name} ({from_name}→{to_name}) hamlesi " + ", ".join(clauses) + "."
    if hanging_text:
        natural_summary += f" Ancak {hanging_text[0]}"

    return (
        threats_text,
        defended_text,
        hanging_text,
        motifs_text,
        natural_summary,
        threat_arrows[:5],
        defense_arrows[:4],
        hanging_squares,
    )


def _phrase_pressure(text: str, prefix: str, suffix_no_baski: str, suffix_baski: str) -> str:
    if "baskı" in text.lower():
        return f"{prefix}{text}{suffix_baski}"
    return f"{prefix}{text}{suffix_no_baski}"


def _build_coach_explanation(
    board_before: chess.Board,
    move: chess.Move,
    best_move: Optional[chess.Move],
    cat_key: str,
    win_before: float,
    win_after: float,
    delta_win: float,
    mate_before: Optional[int],
    mate_after: Optional[int],
    opponent_reply: Optional[chess.Move],
    threats_text: List[str],
    defended_text: List[str],
    hanging_text: List[str],
    motifs_text: List[str],
    is_user_move: bool = True,
    opening_info: Optional[opening_book.OpeningInfo] = None,
) -> Tuple[str, str]:
    """
    Hamlenin NEDEN iyi veya NEDEN kötü olduğunu gerçek bir satranç koçu gibi Türkçe açıklar.
    is_user_move=True ise kullanıcıya (2. tekil), False ise rakibin hamlesi olarak (3. tekil) yorumlar.
    Döner: (coach_why, coach_better_why)
    """
    move_san = board_before.san(move)
    best_san = board_before.san(best_move) if (best_move and best_move in board_before.legal_moves) else ""
    b_after = board_before.copy(stack=False)
    b_after.push(move)

    mover = board_before.turn
    enemy = not mover
    color_tr = "Beyaz" if mover == chess.WHITE else "Siyah"
    piece = board_before.piece_at(move.from_square)
    piece_tr = PIECE_NAMES_TR.get(piece.piece_type, "Taş") if piece else "Taş"
    to_name = chess.square_name(move.to_square)

    why_parts: List[str] = []
    better_why = ""

    allowed_mate = (mate_after is not None and mate_after < 0) and not (mate_before is not None and mate_before < 0)
    missed_mate = (mate_before is not None and mate_before > 0) and not (mate_after is not None and mate_after > 0)


    # 0) AÇILIŞ HAMLESİ (OPENING / BOOK MOVE)

    if cat_key == "book" and opening_info is not None:
        op_full = f"{opening_info.name_tr} ({opening_info.eco})"
        if is_user_move:
            why_parts.append(f"{move_san}, {op_full} teorisine uygun standart bir açılış hamlesi!")
        else:
            why_parts.append(f"Rakip ({color_tr}), {op_full} teorisindeki standart {move_san} hamlesini oynadı.")
        why_parts.append(opening_info.idea_tr)
        if board_before.is_castling(move):
            why_parts.append("Şah güvenliği erken sağlanıp kale oyuna dahil ediliyor.")
        elif threats_text:
            why_parts.append(_phrase_pressure(threats_text[0], "Aynı zamanda ", " üzerinde erken baskı kuruyor.", " kuruyor."))
        return " ".join(why_parts), ""


    # A) KULLANICININ HAMLESİ (2. tekil şahıs koçluk dili)

    if is_user_move:
        if cat_key in ("brilliant", "great", "best", "excellent", "good","tricky"):
            if cat_key == "brilliant":
                why_parts.append(f"Harika bir taş fedası! {move_san} ile taşını cesurca feda ederek rakibin savunmasını parçaladın.")
            elif cat_key == "great":
                why_parts.append(f"Kritik anı mükemmel okudun! {move_san} bu konumda üstünlüğü koruyan veya kazandıran tek güçlü hamleydi.")
            elif cat_key == "best":
                why_parts.append(f"{move_san} motorun 1 numaralı tercihi; konumdaki en yüksek potansiyeli açığa çıkardın.")
            elif cat_key == "excellent":
                why_parts.append(f"{move_san} çok sağlam ve dengeli bir hamle; neredeyse en iyi hamle kadar güçlü.")
            elif cat_key == "good":
                why_parts.append(f"{move_san} oynanabilir, konumu bozmayan iyi bir hamle.")
            else:
                why_parts.append(f"{move_san} rakibi kandırmak için oynanmış olabilecek bir hamle seni zora sokabilecek bir hamle.")

            if board_before.is_castling(move):
                why_parts.append("Şahını güvenli bölgeye çekip kaleni oyuna dahil ettin.")
            elif board_before.is_capture(move):
                cap_p = board_before.piece_at(move.to_square)
                cap_n = PIECE_NAMES_TR.get(cap_p.piece_type, "taşı") if cap_p else "piyonu"
                why_parts.append(f"{to_name} karesindeki rakip {cap_n.lower()} taşını kârlı şekilde oyundan çıkardın.")
            if b_after.is_check():
                why_parts.append("Rakip şaha baskı kurarak tempolu bir üstünlük kazandın.")
            if motifs_text:
                why_parts.append(motifs_text[0])
            elif threats_text:
                why_parts.append(_phrase_pressure(threats_text[0], "Bu hamle ", " üzerinde doğrudan baskı yaratıyor.", " kuruyor."))
            elif defended_text:
                why_parts.append(f"Aynı zamanda {defended_text[0].lower()} savunmasıyla taş koordinasyonunu güçlendirdin.")
            else:
                if move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
                    why_parts.append(f"{piece_tr} {to_name} ile merkez hakimiyetini artırdın.")
                else:
                    why_parts.append("Taşlarını daha aktif karelere taşıyarak rakibin hareket alanını kısıtladın.")

            if best_move and best_move != move and cat_key in ("good", "excellent") and delta_win >= 1.5:
                b_threats, _, _, b_motifs, _, _, _, _ = analyze_tactics(board_before, best_move)
                if b_motifs:
                    better_why = f"{best_san} ile {b_motifs[0]} yakalamak biraz daha keskindi."
                elif b_threats:
                    better_why = _phrase_pressure(b_threats[0], f"{best_san} oynayarak ", " üzerinde daha fazla baskı kurabilirdin.", " kurabilirdin.")
                else:
                    better_why = f"{best_san} kazanma şansını %{win_before:.1f} seviyesinde tutan daha aktif bir seçenektir."
        else:
            if allowed_mate:
                why_parts.append(f"Kritik hata! {move_san} hamlesi rakibe {abs(mate_after)} hamlede zorunlu mat ağı verdi.")
            elif missed_mate:
                why_parts.append(f"Büyük fırsat kaçtı! {best_san} ile {mate_before} hamlede zorunlu mat varken {move_san} oynadın.")
            elif cat_key == "blunder":
                why_parts.append(f"Büyük hata (Blunder)! {move_san} kazanma şansını %{win_before:.1f}'den %{win_after:.1f}'e düşürdü (-%{delta_win:.1f}).")
            elif cat_key == "mistake":
                why_parts.append(f"Ciddi bir hata yaptın. {move_san} ile önemli bir avantajı rakibe devrettin (%{win_before:.1f} → %{win_after:.1f}).")
            elif cat_key == "missed_win":
                why_parts.append(f"Kazanç fırsatını kaçırdın! Rakibin hatasını cezalandırmak yerine {move_san} ile oyunu tekrar dengeye getirdin.")
            else:
                why_parts.append(f"Hafif bir pürüz ({move_san}): Konumundaki baskı biraz azaldı (-%{delta_win:.1f}).")

            if opponent_reply is not None and opponent_reply in b_after.legal_moves:
                rep_san = b_after.san(opponent_reply)
                rep_tr = _format_move_tr(b_after, opponent_reply)
                if b_after.is_capture(opponent_reply):
                    victim = b_after.piece_at(opponent_reply.to_square)
                    v_name = PIECE_NAMES_TR.get(victim.piece_type, "taşını") if victim else "taşını"
                    why_parts.append(
                        f"Rakip şimdi {rep_san} ({rep_tr}) ile {chess.square_name(opponent_reply.to_square)}'deki {v_name.lower()} taşını alıp materyal üstünlüğü kurabilir."
                    )
                elif b_after.gives_check(opponent_reply):
                    why_parts.append(f"Rakip {rep_san} ({rep_tr}) ile tempolu şah çekip inisiyatifi tamamen eline alabiliyor.")
                else:
                    why_parts.append(f"Bu hamle rakibe {rep_san} ({rep_tr}) ile çok güçlü bir karşı oyun şansı tanıdı.")

            if hanging_text:
                why_parts.append(f"Tahta uyarısı: {hanging_text[0]}")
            elif b_after.is_attacked_by(enemy, move.to_square) and not b_after.is_attacked_by(mover, move.to_square):
                why_parts.append(f"Oynadığın {piece_tr.lower()} {to_name} karesinde savunmasız kaldı.")

            if best_move is not None and best_move != move and best_move in board_before.legal_moves:
                b_threats, b_defs, _, b_motifs, _, _, _, _ = analyze_tactics(board_before, best_move)
                b_tr = _format_move_tr(board_before, best_move)
                if missed_mate:
                    better_why = f"{best_san} ({b_tr}) doğrudan mat ağına giden zorunlu kazanç hamlesiydi."
                elif board_before.is_capture(best_move):
                    cap_p = board_before.piece_at(best_move.to_square)
                    cap_n = PIECE_NAMES_TR.get(cap_p.piece_type, "taşı") if cap_p else "taşı"
                    better_why = f"{best_san} ({b_tr}) rakibin {cap_n.lower()} taşını alarak net üstünlük sağlıyordu."
                elif board_before.is_castling(best_move):
                    better_why = f"{best_san} ({b_tr}) şahını güvene alıp kaleyi devreye sokan en sağlam plandı."
                elif b_motifs:
                    better_why = f"{best_san} ({b_tr}) ile {b_motifs[0]} oluşturabilirdin."
                elif b_threats:
                    better_why = _phrase_pressure(
                        b_threats[0],
                        f"{best_san} ({b_tr}) hamlesi ",
                        " üzerinde baskı kurup rakibi savunmaya zorluyordu.",
                        " kurup rakibi savunmaya zorluyordu.",
                    )
                elif b_defs:
                    better_why = f"{best_san} ({b_tr}) savunmayı toparlayıp {b_defs[0].lower()} koruması sağlıyordu."
                else:
                    better_why = f"{best_san} ({b_tr}) taş koordinasyonunu koruyup kazanma şansını %{win_before:.1f} düzeyinde tutuyordu."


    # B) RAKİBİN HAMLESİ (İki Takım Modu — 3. tekil + sana fırsat önerisi)

    else:
        if cat_key in ("brilliant", "great", "best", "excellent", "good","tricky"):
            if cat_key == "brilliant":
                why_parts.append(f"Rakip ({color_tr}) parlak bir taş fedası yaptı! {move_san} ile savunmanı zorlayan çok keskin bir fikir buldu.")
            elif cat_key == "great":
                why_parts.append(f"Rakip ({color_tr}) kritik anı çok iyi oynadı! {move_san} konumdaki en keskin devam yoluydu.")
            elif cat_key == "best":
                why_parts.append(f"Rakip ({color_tr}) motorun 1 numaralı hamlesini ({move_san}) oynadı; konumunu en güçlü şekilde sürdürüyor.")
            elif cat_key == "excellent":
                why_parts.append(f"Rakip ({color_tr}) {move_san} ile sağlam ve dengeli bir hamle yaptı.")
            elif cat_key == "good":
                why_parts.append(f"Rakip ({color_tr}) {move_san} ile konumu bozmayan oynanabilir bir hamle seçti.")
            else:
                why_parts.append(f"Rakip ({color_tr}) taşını boşta bıraktı {move_san} ile seni kandırabilecek bir hamle buldu. ")

            if board_before.is_castling(move):
                why_parts.append("Şahını güvene alıp kaleyi oyuna soktu.")
            elif board_before.is_capture(move):
                cap_p = board_before.piece_at(move.to_square)
                cap_n = PIECE_NAMES_TR.get(cap_p.piece_type, "taşı") if cap_p else "piyonu"
                why_parts.append(f"{to_name} karesindeki {cap_n.lower()} taşını alarak tahtada sadeleşmeye gitti.")
            if b_after.is_check():
                why_parts.append("Şah çekerek tempo kazandı; dikkatli savunman gerekiyor.")
            if motifs_text:
                why_parts.append(f"Dikkat — {motifs_text[0]}")
            elif threats_text:
                why_parts.append(_phrase_pressure(threats_text[0], "Dikkat: Bu hamle ", " üzerinde doğrudan baskı kuruyor.", " kuruyor."))
            elif defended_text:
                why_parts.append(f"{defended_text[0]} savunmasını güçlendirerek taş uyumunu artırdı.")
            else:
                if move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
                    why_parts.append(f"{piece_tr} {to_name} ile merkez kontrolünü artırdı.")
                else:
                    why_parts.append("Taşlarını daha aktif karelere geliştirerek alan kazanmaya çalışıyor.")

            if best_move and best_move != move and cat_key in ("good", "excellent") and delta_win >= 1.5:
                better_why = f"{color_tr} için {best_san} oynamak biraz daha aktif bir seçenekti."
        else:
            if allowed_mate:
                why_parts.append(f"Rakip ({color_tr}) mat ağına düştü! {move_san} sana {abs(mate_after)} hamlede zorunlu mat fırsatı verdi!")
            elif missed_mate:
                why_parts.append(f"Rakip ({color_tr}) zorunlu matı kaçırdı! {best_san} yerine {move_san} oynayarak sana şans tanıdı.")
            elif cat_key == "blunder":
                why_parts.append(f"Rakip ({color_tr}) büyük hata yaptı (Blunder)! {move_san} kendi kazanma şansını %{win_before:.1f}'den %{win_after:.1f}'e düşürdü (-%{delta_win:.1f}).")
            elif cat_key == "mistake":
                why_parts.append(f"Rakip ({color_tr}) ciddi hata yaptı! {move_san} ile önemli bir avantajı sana devretti (%{win_before:.1f} → %{win_after:.1f}).")
            elif cat_key == "missed_win":
                why_parts.append(f"Rakip ({color_tr}) kazanç fırsatını kaçırdı! {move_san} ile oyunu tekrar dengeye getirdi.")
            else:
                why_parts.append(f"Rakip ({color_tr}) hafif bir pürüz yaptı ({move_san}): konumdaki baskısı zayıfladı (-%{delta_win:.1f}).")

            # Rakibin hatasını senin nasıl cezalandırabileceğini somut söyle!
            if opponent_reply is not None and opponent_reply in b_after.legal_moves:
                rep_san = b_after.san(opponent_reply)
                rep_tr = _format_move_tr(b_after, opponent_reply)
                if b_after.is_capture(opponent_reply):
                    victim = b_after.piece_at(opponent_reply.to_square)
                    v_name = PIECE_NAMES_TR.get(victim.piece_type, "taşı") if victim else "taşı"
                    why_parts.append(
                        f"Fırsat: Şimdi {rep_san} ({rep_tr}) oynayarak {chess.square_name(opponent_reply.to_square)}'deki {v_name.lower()} taşını alıp avantaj kazanabilirsin!"
                    )
                elif b_after.gives_check(opponent_reply):
                    why_parts.append(f"Fırsat: Şimdi {rep_san} ({rep_tr}) ile tempolu şah çekip inisiyatifi tamamen ele geçirebilirsin!")
                else:
                    why_parts.append(f"Fırsat: Bu hatayı {rep_san} ({rep_tr}) hamlesiyle güçlü şekilde cezalandırabilirsin!")

            if hanging_text:
                why_parts.append(f"Tahta fırsatı: {color_tr} tarafında {hanging_text[0]}")
            elif b_after.is_attacked_by(enemy, move.to_square) and not b_after.is_attacked_by(mover, move.to_square):
                why_parts.append(f"Rakibin {piece_tr.lower()} taşı {to_name} karesinde korumasız kaldı.")

            if best_move is not None and best_move != move and best_move in board_before.legal_moves:
                b_threats, b_defs, _, b_motifs, _, _, _, _ = analyze_tactics(board_before, best_move)
                b_tr = _format_move_tr(board_before, best_move)
                if missed_mate:
                    better_why = f"{color_tr} için {best_san} ({b_tr}) doğrudan mat ağına giden kazanç hamlesiydi."
                elif board_before.is_capture(best_move):
                    better_why = f"{color_tr} için {best_san} ({b_tr}) taş alarak üstünlük sağlayan daha doğru hamleydi."
                elif board_before.is_castling(best_move):
                    better_why = f"{color_tr} için {best_san} ({b_tr}) şahı güvene alan çok daha sağlam bir plandı."
                elif b_motifs:
                    better_why = f"{color_tr}, {best_san} ({b_tr}) ile {b_motifs[0]} tehdidi oluşturabilirdi."
                elif b_threats:
                    better_why = _phrase_pressure(
                        b_threats[0],
                        f"{color_tr} için {best_san} ({b_tr}) ",
                        " üzerinde çok daha güçlü baskı kuruyordu.",
                        " kurarak daha tehlikeli oluyordu.",
                    )
                elif b_defs:
                    better_why = f"{color_tr} için {best_san} ({b_tr}) {b_defs[0].lower()} savunmasını toparlıyordu."
                else:
                    better_why = f"{color_tr} için {best_san} ({b_tr}) konumunu %{win_before:.1f} düzeyinde koruyan daha sağlam bir tercihti."

    return " ".join(why_parts), better_why


def classify_and_explain_move(
    board_before: chess.Board,
    move: chess.Move,
    best_move: Optional[chess.Move],
    win_before: float,
    win_after: float,
    second_best_win: Optional[float] = None,
    cp_before: Optional[int] = None,
    cp_after: Optional[int] = None,
    mate_before: Optional[int] = None,
    mate_after: Optional[int] = None,
    best_pv_san: Optional[List[str]] = None,
    opponent_reply: Optional[chess.Move] = None,
    is_played_move: bool = True,
    is_user_move: bool = True,
    win_after_opp_second: Optional[float] = None,
) -> DeepMoveAnalysis:
    """
    Hamle öncesi ve sonrası kazanma olasılığı farkı (Delta W), mat durumu ve taktiksel fedalara göre
    Chess.com tarzı sınıflandırma + koçluk açıklaması üretir.
    """
    delta_win = round(max(0.0, win_before - win_after), 2)
    is_best = best_move is not None and move == best_move

    allowed_mate = (mate_after is not None and mate_after < 0) and not (mate_before is not None and mate_before < 0)
    missed_mate = (mate_before is not None and mate_before > 0) and not (mate_after is not None and mate_after > 0)

    # Açılış kitabı (Opening / Book Move) kontrolü
    opening_info = opening_book.lookup_opening(board_before, move) if is_played_move else None
    opening_max_loss = 6.5 if (opening_info and opening_info.is_gambit) else 4.5
    is_opening_book = (
        opening_info is not None
        and not allowed_mate
        and not missed_mate
        and delta_win <= opening_max_loss
    )
    # Rakip 1. cevabı bulamaz da 2. cevabı oynarsa senin kazanma şansındaki sıçrama
    trap_gap = (
        round(win_after_opp_second - win_after, 2)
        if win_after_opp_second is not None
        else 0.0
    )
    is_tricky_trap = (
            win_after_opp_second is not None
        and 5.5 < delta_win <= 22.0         
        and trap_gap >= 15.0                 
        and win_after_opp_second >= 65.0    
        and not allowed_mate                 
        and _has_tricky_tactical_hook(board_before, move)
    )

    if allowed_mate:
        cat_key = "blunder"
    elif is_opening_book:
        cat_key = "book"
    elif is_best or delta_win <= 1.2:
        if _is_piece_sacrifice_or_left_en_prise(board_before, move) and win_after >= 52.0:
            cat_key = "brilliant"
        elif second_best_win is not None and (win_after - second_best_win) >= 14.0 and win_after >= 45.0:
            cat_key = "great"
        elif is_best:
            cat_key = "best"
        else:
            cat_key = "excellent"
    elif missed_mate and delta_win >= 12.0:
        cat_key = "missed_win" if win_after >= 45.0 else "blunder"
    elif is_tricky_trap:
        cat_key = "tricky"
    elif delta_win <= 2.8:
        cat_key = "excellent"
    elif delta_win <= 5.5:
        cat_key = "good"
    elif is_tricky_trap:
        cat_key = "tricky"
    elif win_before >= 78.0 and 42.0 <= win_after <= 60.0:
        cat_key = "missed_win"
    elif delta_win <= 10.5:
        cat_key = "inaccuracy"
    elif delta_win <= 20.0:
        cat_key = "mistake"
    else:
        cat_key = "blunder"
    meta = MOVE_CATEGORIES[cat_key]
    (
        threats_text,
        defended_text,
        hanging_text,
        motifs_text,
        natural_summary,
        threat_arrows,
        defense_arrows,
        hanging_squares,
    ) = analyze_tactics(board_before, move)

    coach_why, coach_better_why = _build_coach_explanation(
        board_before=board_before,
        move=move,
        best_move=best_move,
        cat_key=cat_key,
        win_before=win_before,
        win_after=win_after,
        delta_win=delta_win,
        mate_before=mate_before,
        mate_after=mate_after,
        opponent_reply=opponent_reply,
        threats_text=threats_text,
        defended_text=defended_text,
        hanging_text=hanging_text,
        motifs_text=motifs_text,
        is_user_move=is_user_move,
        opening_info=opening_info if cat_key == "book" else None,
    )

    piece = board_before.piece_at(move.from_square)
    piece_tr = PIECE_NAMES_TR.get(piece.piece_type, "Taş") if piece else "Taş"
    color_tr = "Beyaz" if board_before.turn == chess.WHITE else "Siyah"
    icon = "⬜" if board_before.turn == chess.WHITE else "⬛"
    role = "Sen" if is_user_move else "Rakip"
    mover_tag = f"{icon} {color_tr} ({role})"

    move_san = board_before.san(move)

    best_san = ""
    best_tr = ""
    best_from_sq = -1
    best_to_sq = -1
    if best_move is not None and best_move in board_before.legal_moves:
        best_san = board_before.san(best_move)
        best_tr = _format_move_tr(board_before, best_move)
        best_from_sq = best_move.from_square
        best_to_sq = best_move.to_square

    b_after = board_before.copy(stack=False)
    b_after.push(move)
    opp_rep_san = ""
    opp_rep_tr = ""
    if opponent_reply is not None and opponent_reply in b_after.legal_moves:
        opp_rep_san = b_after.san(opponent_reply)
        opp_rep_tr = _format_move_tr(b_after, opponent_reply)

    should_show_better = (
        is_played_move
        and best_move is not None
        and best_move != move
        and cat_key in ("inaccuracy", "mistake", "blunder", "missed_win", "good","tricky")
        and delta_win >= 2.5
    )

    opening_name = f"{opening_info.name_tr} ({opening_info.eco})" if (cat_key == "book" and opening_info is not None) else ""
    speech_summary = f"{color_tr} açılış hamlesi. {coach_why}" if cat_key == "book" else f"{color_tr} {meta['short']}. {coach_why}"
    if should_show_better and best_san:
        speech_summary += f" Daha iyi hamle {best_san} idi."

    return DeepMoveAnalysis(
        move_uci=move.uci(),
        move_san=move_san,
        move_tr=f"{color_tr} {piece_tr}: {chess.square_name(move.from_square)} → {chess.square_name(move.to_square)}",
        from_sq=move.from_square,
        to_sq=move.to_square,
        mover_color=board_before.turn,
        is_user_move=is_user_move,
        mover_tag=mover_tag,
        is_played_move=is_played_move,
        category_key=cat_key,
        category_title=meta["title"],
        badge_short=meta["short"],
        symbol=meta["symbol"],
        badge_color=meta["color"],
        badge_bg=meta["bg"],
        opening_name=opening_name,
        win_before=win_before,
        win_after=win_after,
        delta_win=delta_win,
        cp_before=cp_before,
        cp_after=cp_after,
        mate_before=mate_before,
        mate_after=mate_after,
        best_move_uci=best_move.uci() if best_move else "",
        best_move_san=best_san,
        best_move_tr=best_tr,
        best_from_sq=best_from_sq,
        best_to_sq=best_to_sq,
        best_pv_san=list(best_pv_san or []),
        opponent_reply_san=opp_rep_san,
        opponent_reply_tr=opp_rep_tr,
        coach_why=coach_why,
        coach_better_why=coach_better_why,
        should_show_better_arrow=should_show_better,
        threats_text=threats_text,
        defended_text=defended_text,
        hanging_text=hanging_text,
        motifs_text=motifs_text,
        natural_summary=natural_summary,
        speech_summary=speech_summary,
        threat_arrows=threat_arrows,
        defense_arrows=defense_arrows,
        hanging_squares=hanging_squares,
    )
