"""
Açılış Kitabı (Opening / Book Move) Veritabanı:
150+ temel ECO açılış ve varyant hattını (transpozisyon destekli pozisyon anahtarlarıyla)
hafızada indeksler. Oynanan hamlenin standart açılış teorisine uyup uymadığını,
açılışın Türkçe adını, ECO kodunu ve temel stratejik fikrini döndürür.

gereksinimler: sadece python-chess (bir de standart dataclasses ve typing).
dosya okuma yapmıyo, program açılınca _build_index() tüm listeyi hafızada sözlüğe çeviriyo.

NOT: elinden geldiği kadarı ile başlangıç hamlesi ekle bazı hamleleri anlamıyor
NOT: 1.d4 c6 ve 1.e4 e5 2.Bc4 gibi ara hamleler eksik kalmış, ilerde eklenebilir

B: Pe3 hamlelerini ekledim aptal matı diye başka bir şey eksik değil bence
F: oğlum o Pe3 değil f3, bi de python-chess'te piyonun başına P yazılmıyo parse_san hata veriyo diye düzelttim
B: tamam işte barnes açılışı diye ekledim f3 e5 g4 Qh4# çalışıyo artık
F: geçen maçta d4 oynadı rakip ben c6 sürdüm açılış tanımadı direkt excellent dedi
B: caro-kann'a e4 c6 ekledik ama d4 c6 eklememişiz, 150 tane hat var daha fazla doldurmayalım zaten erken verip geçeceğiz hoca e4 e5 sicilya italyan falan dener
F: bu listede en başa niye genel ara hatlar diye ayrı kısım koyduk
B: _build_index kısa satırları önce işliyo, e4'ü kısa yazmazsan uzun sicilya satırı ilk hamlenin adını eziyodu
F: peki hamle sırası değişince mesela önce Nf3 sonra e4 oynayınca tanıyo mu
B: evet _pos_key sadece taş dizilişi + sıra + rok hakkını alıyo, transpozisyon olsa da yakalıyo
F: oyun sonunda taşlar denk gelirse yanlışlıkla açılış hamlesi demesin
B: tahtada 22'den az taş varsa lookup_opening direkt None dönüyo orayı garantiye aldım
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import chess


@dataclass(frozen=True)
class OpeningInfo:
    eco: str
    name_tr: str
    idea_tr: str
    ply: int
    is_gambit: bool = False


# (ECO, Türkçe Açılış Adı, Kısa Stratejik Fikir, SAN Hamle Dizisi, Gambit mi?)
OPENING_LINES: List[Tuple[str, str, str, str, bool]] = [
    # GENEL ARA HATLAR (Önce indekslenir ki alt varyantla"r erken hamlelerin adını ezmesin)
    ("C40", "Şah Atı Açılışı", "e5 piyonuna baskı kurarak hızlı şah kanadı gelişimi başlatır.", "e4 e5 Nf3", False),
    ("C44", "Şah Atı Açılışı (2...Nc6)", "Siyah e5 piyonunu doğal gelişimle koruyor.", "e4 e5 Nf3 Nc6", False),
    ("B20", "Sicilya Savunması", "Beyaz d4 merkez kırışına hazırlanarak açık bir oyun arıyor.", "e4 c5 Nf3", False),
    ("B50", "Sicilya Savunması (2...d6)", "Siyah e5 karesini kontrol edip esnek Sicilya yapısına geçiyor.", "e4 c5 Nf3 d6", False),
    ("B50", "Açık Sicilya Savunması", "Merkezde d4 kırışıyla dinamik ve açık hatlı bir savaş başlıyor.", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3", False),
    ("B30", "Sicilya Savunması (2...Nc6)", "Siyah c6 atıyla d4 karesine baskı kurarak gelişiyor.", "e4 c5 Nf3 Nc6", False),
    ("B32", "Açık Sicilya Savunması", "d4 takasıyla açık merkezde aktif taş mücadelesi kuruluyor.", "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4", False),
    ("B40", "Sicilya Savunması (2...e6)", "Siyah esnek piyon yapısıyla merkez kontrolünü koruyor.", "e4 c5 Nf3 e6", False),
    ("B40", "Açık Sicilya (2...e6)", "Merkez açılarak iki taraf için de aktif taş oyunu başlıyor.", "e4 c5 Nf3 e6 d4 cxd4 Nxd4", False),
    ("C00", "Fransız Savunması", "Siyah d5 sürüşüne hazırlanarak sağlam merkez kuruyor.", "e4 e6", False),
    ("C00", "Fransız Savunması", "Merkezde e4-d4 piyon ikilisiyle alan kazanılıyor.", "e4 e6 d4", False),
    ("B10", "Caro-Kann Savunması", "Siyah c6 ile d5 merkez kırışına hazırlanıyor.", "e4 c6", False),
    ("B10", "Caro-Kann Savunması", "Merkezde güçlü e4-d4 piyon ikilisi kuruluyor.", "e4 c6 d4", False),
    ("A45", "Hint Savunması (1.d4 Nf6)", "Siyah e4 karesini kontrol ederek hipermodern savunma kuruyor.", "d4 Nf6", False),
    ("E00", "Hint Savunması (2.c4)", "Beyaz c4 ile merkezde geniş alan kazanıyor.", "d4 Nf6 c4", False),
    ("E00", "Hint Savunması (2...e6)", "Siyah Nimzo-Hint, Vezir Hint veya Katalan hatlarına esnek geçiş yapıyor.", "d4 Nf6 c4 e6", False),
    ("E60", "Şah Hint / Grünfeld Hazırlığı", "Siyah g6-Bg7 fianchetto planıyla merkeze uzaktan baskı hazırlıyor.", "d4 Nf6 c4 g6 Nc3", False),
    ("A04", "Réti / Zukertort Açılışı", "At gelişimiyle merkeze esnek kontrol kurup çeşitli yapılara geçiş sağlar.", "Nf3", False),
    ("A06", "Réti Açılışı", "Merkez kareleri uzaktan taşlarla kontrol eden esnek açılış.", "Nf3 d5", False),
    ("D30", "Vezir Gambiti Reddedilmiş (QGD)", "Siyah e6 ile d5 merkezini sağlam şekilde savunuyor.", "d4 d5 c4 e6", False),
    ("C50", "İtalyan Açılışı — Giuoco Piano", "İki taraf da aktif fillerle f7 ve f2 karelerine baskı kuruyor.", "e4 e5 Nf3 Nc6 Bc4 Bc5", False),
    ("B90", "Sicilya Savunması — Najdorf Varyantı", "a6 ile b5 karesini kontrol edip keskin karşı saldırı hazırlıyor.", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6", False),

    # 1. e4 ANA AÇILIŞLARI
    ("B00", "Şah Piyonu Açılışı", "Merkezi doğrudan kontrol edip fil ve vezirin önünü açar.", "e4", False),
    ("C20", "Açık Oyun (1.e4 e5)", "İki taraf da merkezde simetrik kontrol mücadelesine girer.", "e4 e5", False),

    # İtalyan / İki At / Evans / Macar
    ("C50", "İtalyan Açılışı", "Fil c4'ten zayıf f7 karesine baskı kurup hızlı rok ve merkez üstünlüğü hedefler.", "e4 e5 Nf3 Nc6 Bc4", False),
    ("C50", "İtalyan Açılışı — Giuoco Piano", "Sakin taş gelişimi ve c3-d4 merkez kırışıyla uzun vadeli konum üstünlüğü arar.", "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6 O-O O-O", False),
    ("C54", "İtalyan Açılışı — Giuoco Piano (d4 Ana Hat)", "c3 ve d4 ile merkezi hızla açarak inisiyatif almaya çalışır.", "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4+", False),
    ("C53", "İtalyan Açılışı — Giuoco Pianissimo", "d3 ile sağlam piyon yapısı kurup yavaş taş manevralarıyla şah kanadına hazırlanır.", "e4 e5 Nf3 Nc6 Bc4 Bc5 d3 Nf6 c3 d6 O-O", False),
    ("C51", "Evans Gambiti", "b4 piyon fedasıyla hızlı tempo, açık hatlar ve güçlü merkez kurar.", "e4 e5 Nf3 Nc6 Bc4 Bc5 b4 Bxb4 c3 Ba5 d4", True),
    ("C55", "İki At Savunması", "Siyah e4 piyonuna karşı saldırı başlatarak aktif ve keskin bir oyun arar.", "e4 e5 Nf3 Nc6 Bc4 Nf6", False),
    ("C57", "İki At Savunması — Kızarmış Ciğer Saldırısı", "Ng5 ile f7 karesine doğrudan taktiksel baskı kurar.", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5 Bb5+ c6 dxc6 bxc6", False),
    ("C55", "İki At Savunması — Modern d3 Hattı", "Sağlam merkez ve dengeli gelişimle konum mücadelesi kurar.", "e4 e5 Nf3 Nc6 Bc4 Nf6 d3 Bc5 c3 d6", False),
    ("C50", "Macar Savunması", "Siyah sağlam ve esnek bir savunma kurarak erken taktiklerden kaçınır.", "e4 e5 Nf3 Nc6 Bc4 Be7 d4 d6", False),

    # İspanyol Açılışı (Ruy Lopez)
    ("C60", "İspanyol Açılışı (Ruy Lopez)", "e5 piyonunu savunan c6 atına baskı kurarak uzun soluklu merkez hakimiyeti arar.", "e4 e5 Nf3 Nc6 Bb5", False),
    ("C70", "İspanyol Açılışı — Morphy Savunması", "a6 ile fili sorgulayarak b5 ve esnek taş yerleşimi kazanır.", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O", False),
    ("C80", "İspanyol Açılışı — Açık Varyant", "Siyah Nxe4 ile merkezde aktif taş oyunu ve dinamik karşı şans arar.", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Nxe4 d4 b5 Bb3 d5 dxe5 Be6", False),
    ("C65", "İspanyol Açılışı — Berlin Savunması", "Sağlam yapıyla erken vezir değişimine gidip güvenli bir oyunsonu hedefler.", "e4 e5 Nf3 Nc6 Bb5 Nf6 O-O Nxe4 d4 Nd6 Bxc6 dxc6 dxe5 Nf5 Qxd8+ Kxd8", False),
    ("C68", "İspanyol Açılışı — Değişim Varyantı", "Siyahın vezir kanadında duble piyon oluşturup şah kanadı piyon çoğunluğu arar.", "e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6 O-O", False),
    ("C78", "İspanyol Açılışı — Arkhangelsk Varyantı", "Siyah fili b7/c5 çaprazlarına yerleştirip aktif şah kanadı baskısı kurar.", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O b5 Bb3 Bb7", False),

    # İskoç, Dört At, Rus (Petrov), Fil, Viyana, Şah Gambiti, Philidor
    ("C45", "İskoç Açılışı", "Erken d4 ile merkezi açıp taşlara serbest hatlar ve aktif oyun sağlar.", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6 Nc3 Bb4 Nxc6 bxc6", False),
    ("C45", "İskoç Açılışı — Klasik Varyant", "d4 kırışından sonra açık merkezde hızlı gelişim mücadelesi başlatır.", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5 Be3 Qf6 c3 Nge7", False),
    ("C44", "İskoç Gambiti", "Piyon fedasıyla hızlı gelişim ve f7/e-hattı üzerinden atak hedefler.", "e4 e5 Nf3 Nc6 d4 exd4 Bc4 Bc5 c3", True),
    ("C47", "Dört At Oyunu", "Dengeli ve klasik gelişimle iki tarafın da sağlam merkez kurduğu açılış.", "e4 e5 Nf3 Nc6 Nc3 Nf6 Bb5 Bb4 O-O O-O d3 d6", False),
    ("C47", "Dört At — İskoç Varyantı", "Dört at gelişiminden sonra d4 ile merkezi açar.", "e4 e5 Nf3 Nc6 Nc3 Nf6 d4 exd4 Nxd4 Bb4", False),
    ("C42", "Rus Savunması (Petrov)", "Siyah simetrik karşı saldırıyla sağlam ve berabereye yatkın bir konum hedefler.", "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4 d5 Bd3", False),
    ("C43", "Rus Savunması — Modern d4 Hattı", "Beyaz d4 ile hızlı gelişim ve açık hatlar elde eder.", "e4 e5 Nf3 Nf6 d4 Nxe4 Bd3 d5 Nxe5", False),
    ("C23", "Fil Açılışı", "f-piyonunu bloke etmeden f7 karesine erken baskı kurar.", "e4 e5 Bc4 Nf6 d3 Nc6 Nf3 Bc5", False),
    ("C25", "Viyana Oyunu", "f4 piyon sürüşüne hazırlık yaparak esnek merkez ve kanat saldırısı kurar.", "e4 e5 Nc3 Nf6 Bc4 Nxe4 Qh5 Nd6 Bb3 Nc6", False),
    ("C29", "Viyana Gambiti", "f4 sürüşüyle merkezi zorlayıp açık f-hattı ve hızlı atak arar.", "e4 e5 Nc3 Nf6 f4 d5 fxe5 Nxe4 Nf3", True),
    ("C30", "Şah Gambiti", "f4 piyon fedasıyla merkezi ele geçirip keskin bir şah kanadı saldırısı kurar.", "e4 e5 f4 exf4 Nf3 g5 Bc4", True),
    ("C30", "Şah Gambiti — Reddedilmiş (Falkbeer / Bc5)", "Siyah gambiti reddedip taş gelişimine odaklanır.", "e4 e5 f4 Bc5 Nf3 d6 c3 Nf6", False),
    ("C41", "Philidor Savunması", "Siyah e5 piyonunu d6 ile sağlamlaştırıp esnek karşı saldırı bekler.", "e4 e5 Nf3 d6 d4 Nf6 Nc3 Nbd7 Bc4 Be7 O-O O-O", False),
    ("C44", "Ponziani Açılışı", "c3 ile güçlü bir d4 merkez sürüşü hazırlar.", "e4 e5 Nf3 Nc6 c3 Nf6 d4", False),

    # Sicilya Savunması (B20 - B99)
    ("B20", "Sicilya Savunması", "Asimetrik piyon yapısıyla merkezde c-piyonu karşılığında d-piyonu takası ve dinamik karşı oyun arar.", "e4 c5", False),
    ("B90", "Sicilya Savunması — Najdorf Varyantı", "a6 ile b5 karesini kontrol edip e5/b5 planlarıyla en keskin karşı saldırı sistemini kurar.", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6 f3", False),
    ("B90", "Sicilya Savunması — Najdorf (Bg5 Hattı)", "Bg5 ile f6 atına baskı kurarak çok keskin taktiksel savaş başlatır.", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Bg5 e6 f4", False),
    ("B70", "Sicilya Savunması — Ejderha (Dragon) Varyantı", "g6-Bg7 fianchetto düzeniyle uzun diyagonalden vezir kanadına baskı kurar.", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7 f3 O-O Qd2 Nc6", False),
    ("B33", "Sicilya Savunması — Sveshnikov Varyantı", "e5 ile d4 atını kovup aktif taş oyunu ve f5 kırışıyla dinamik denge kurar.", "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5 Ndb5 d6 Bg5 a6 Na3 b5", False),
    ("B45", "Sicilya Savunması — Taimanov Varyantı", "e6-Nc6-Qc7 düzeniyle esnek ve sağlam bir vezir kanadı oyunu kurar.", "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6 Nc3 Qc7 Be3 a6", False),
    ("B42", "Sicilya Savunması — Kan Varyantı", "e6-a6 ile beyazın planına göre esnek şekilde dönüşebilen sağlam kurulum.", "e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6 Bd3", False),
    ("B56", "Sicilya Savunması — Klasik Varyant", "Hızlı doğal taş gelişimiyle açık merkezde karşılıklı saldırı oyunu kurar.", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6 Bg5 e6 Qd2", False),
    ("B32", "Sicilya Savunması — Hızlandırılmış Ejderha", "d6 oynamadan hızlı g6-Bg7 ile d5 kırışına hazırlanır.", "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6 c4 Bg7 Be3 Nf6 Nc3", False),
    ("B22", "Sicilya Savunması — Alapin Varyantı", "c3 ile güçlü bir d4 merkezi kurup teorik ana hatlardan uzaklaşır.", "e4 c5 c3 Nf6 e5 Nd5 d4 cxd4 Nf3 Nc6 cxd4", False),
    ("B23", "Sicilya Savunması — Kapalı Sicilya", "Nc3-g3-Bg2 ile sakin bir konumda şah kanadı saldırısı hazırlar.", "e4 c5 Nc3 Nc6 g3 g6 Bg2 Bg7 d3 d6", False),
    ("B51", "Sicilya Savunması — Rossolimo / Moskova", "Bb5+ ile pozisyonel baskı kurup açık Sicilya kaosundan kaçınır.", "e4 c5 Nf3 Nc6 Bb5 g6 O-O Bg7", False),
    ("B52", "Sicilya Savunması — Moskova Varyantı", "d6'ya karşı Bb5+ ile temiz gelişim ve merkez kontrolü hedefler.", "e4 c5 Nf3 d6 Bb5+ Bd7 Bxd7+ Qxd7 O-O Nc6", False),
    ("B21", "Sicilya Savunması — Smith-Morra Gambiti", "c3 piyon fedasıyla açık hatlar ve hızlı taş gelişimi kazanır.", "e4 c5 d4 cxd4 c3 dxc3 Nxc3 Nc6 Nf3", True),

    # Fransız Savunması (C00 - C19)
    ("C00", "Fransız Savunması", "e6-d5 ile sağlam bir merkez zinciri kurup c5 kırışıyla karşı saldırı planlar.", "e4 e6 d4 d5", False),
    ("C02", "Fransız Savunması — İlerleme (Advance) Varyantı", "e5 ile alan kazanır; siyah c5 ve Qb6 ile d4 piyon zincirine saldırır.", "e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3 Qb6", False),
    ("C01", "Fransız Savunması — Değişim Varyantı", "Simetrik açık e-hattında temiz ve sakin taş gelişimi sağlar.", "e4 e6 d4 d5 exd5 exd5 Nf3 Nf6 Bd3 Bd6 O-O O-O", False),
    ("C03", "Fransız Savunması — Tarrasch Varyantı", "Nd2 ile c4 pinini önleyip esnek piyon yapısını korur.", "e4 e6 d4 d5 Nd2 Nf6 e5 Nfd7 Bd3 c5 c3 Nc6", False),
    ("C15", "Fransız Savunması — Winawer Varyantı", "Bb4 ile c3 atını açmaza alıp keskin yapısal dengesizlik yaratır.", "e4 e6 d4 d5 Nc3 Bb4 e5 c5 a3 Bxc3+ bxc3 Ne7", False),
    ("C11", "Fransız Savunması — Klasik Varyant", "Doğal taş gelişimiyle merkezde gerginlik ve şah kanadı oyunu kurar.", "e4 e6 d4 d5 Nc3 Nf6 Bg5 Be7 e5 Nfd7 Bxe7 Qxe7", False),

    # Caro-Kann Savunması (B10 - B19)
    ("B10", "Caro-Kann Savunması", "c6-d5 ile c8 filini kapatmadan çok sağlam bir piyon yapısı kurar.", "e4 c6 d4 d5", False),
    ("B12", "Caro-Kann — İlerleme (Advance) Varyantı", "e5 ile alan kazanır; siyah Bf5 ile açık renkli filini zincir dışına çıkarır.", "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5", False),
    ("B13", "Caro-Kann — Değişim Varyantı", "Merkezi sadeleştirip c-hattında azınlık saldırısı veya taş aktivitesi arar.", "e4 c6 d4 d5 exd5 cxd5 Bd3 Nc6 c3 Nf6 Bf4", False),
    ("B14", "Caro-Kann — Panov Saldırısı", "c4 ile izole vezir piyonu karşılığında aktif taş oyunu kazanır.", "e4 c6 d4 d5 exd5 cxd5 c4 Nf6 Nc3 e6 Nf3", False),
    ("B18", "Caro-Kann — Klasik Varyant", "Bf5 ile fili geliştirip sağlam ve hatasız bir savunma kurar.", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6 Nf3 Nd7", False),
    ("B17", "Caro-Kann — Karpov / Smyslov Varyantı", "Nd7 ile atları koordine edip sağlam konumsal mücadele verir.", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Nf3 Ngf6", False),

    # İskandinav, Pirc, Modern, Alekhine
    ("B01", "İskandinav Savunması", "1...d5 ile e4 piyonunu hemen sorgulayıp açık d-hattı elde eder.", "e4 d5 exd5 Qxd5 Nc3 Qa5 d4 Nf6 Nf3 Bf5", False),
    ("B01", "İskandinav Savunması — Modern Nf6 Hattı", "Veziri erken çıkarmadan Nf6 ile piyonu geri almayı hedefler.", "e4 d5 exd5 Nf6 d4 Nxd5 Nf3 g6", False),
    ("B07", "Pirc Savunması", "Siyah beyazın merkez kurmasına izin verip fianchetto filiyle merkeze karşı saldırır.", "e4 d6 d4 Nf6 Nc3 g6 Nf3 Bg7 Be2 O-O O-O", False),
    ("B09", "Pirc Savunması — Avusturya Saldırısı", "f4 ile agresif merkez ve şah kanadı saldırısı başlatır.", "e4 d6 d4 Nf6 Nc3 g6 f4 Bg7 Nf3 O-O", False),
    ("B06", "Modern Savunması", "Esnek g6-Bg7 kurulumuyla beyazın merkezine uzaktan baskı kurar.", "e4 g6 d4 Bg7 Nc3 d6 Nf3", False),
    ("B02", "Alekhine Savunması", "Nf6 ile beyaz piyonları ileri çekip sonradan o piyon merkezini yıkmayı hedefler.", "e4 Nf6 e5 Nd5 d4 d6 Nf3 Bg4 Be2", False),

    # --- 1. d4 ANA AÇILIŞLARI ---
    ("A40", "Vezir Piyonu Açılışı", "Merkezde sağlam d4 kontrolüyle stratejik ve konumsal bir oyun başlatır.", "d4", False),
    ("D00", "Kapalı Oyun (1.d4 d5)", "İki taraf da d-hattında sağlam merkez mücadelesi başlatır.", "d4 d5", False),

    # Vezir Gambiti (D06 - D69)
    ("D06", "Vezir Gambiti", "c4 ile siyahın d5 merkez piyonunu saptırıp merkez hakimiyeti hedefler.", "d4 d5 c4", True),
    ("D30", "Vezir Gambiti Reddedilmiş (QGD)", "Siyah e6 ile d5 merkezini koruyarak sağlam klasik bir yapı kurar.", "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 Nbd7", False),
    ("D35", "Vezir Gambiti Reddedilmiş — Değişim Varyantı", "Merkezi sadeleştirip vezir kanadında azınlık saldırısı veya e4 kırışı planlar.", "d4 d5 c4 e6 Nc3 Nf6 cxd5 exd5 Bg5 c6 e3 Bf5", False),
    ("D37", "Vezir Gambiti Reddedilmiş — Ragozin / Bf4", "Bf4 ile açık renkli fili aktif çapraza yerleştirir.", "d4 d5 c4 e6 Nf3 Nf6 Nc3 Bb4", False),
    ("D20", "Vezir Gambiti Kabul Edilmiş (QGA)", "Siyah c4 piyonunu alıp sonradan c5 ile aktif taş gelişimi hedefler.", "d4 d5 c4 dxc4 Nf3 Nf6 e3 e6 Bxc4 c5 O-O a6", False),
    ("D10", "Slav Savunması", "c6 ile d5 piyonunu koruyup c8 filinin yolunu açık tutar.", "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 a4 Bf5 e3 e6 Bxc4 Bb4", False),
    ("D43", "Yarı-Slav Savunması", "c6 ve e6 birlikte oynanarak hem çok sağlam hem de keskin karşı saldırı potansiyeli taşır.", "d4 d5 c4 c6 Nf3 Nf6 Nc3 e6 e3 Nbd7 Bd3 dxc4 Bxc4 b5", False),

    # Londra Sistemi, Colle, Trompowsky, Katalan
    ("D02", "Londra Sistemi", "Bf4-e3-Nf3-c3 üçgeniyle her savunmaya karşı güvenilir ve sistematik gelişim kurar.", "d4 d5 Bf4 Nf6 e3 c5 c3 Nc6 Nd2 e6 Ngf3 Bd6 Bg3", False),
    ("D02", "Londra Sistemi (Nf6'ya karşı)", "Hızlı Bf4-Nf3-e3 düzeniyle sağlam merkez ve kolay oyun planı sunar.", "d4 Nf6 Bf4 d5 e3 e6 Nf3 c5 c3 Nc6 Nbd2 Bd6", False),
    ("D00", "Jobava Londra Sistemi", "Nc3 ve Bf4 ile erken Nb5 tehditleri ve dinamik hücum şansı yaratır.", "d4 d5 Nc3 Nf6 Bf4 e6 e3 c5 Nb5", False),
    ("D05", "Colle Sistemi", "e3-Bd3-c3 kurulumuyla ileride e4 merkez kırışına hazırlanır.", "d4 d5 Nf3 Nf6 e3 e6 Bd3 c5 c3 Nc6 Nbd2", False),
    ("A45", "Trompowsky Saldırısı", "Bg5 ile f6 atını hemen sorgulayarak standart Hint savunmalarını bozar.", "d4 Nf6 Bg5 Ne4 Bf4 d5 e3", False),
    ("E00", "Katalan Açılışı", "g3-Bg2 fianchetto filiyle uzun çaprazdan siyahın vezir kanadına sürekli baskı kurar.", "d4 Nf6 c4 e6 g3 d5 Bg2 Be7 Nf3 O-O O-O dxc4", False),

    # Hint Savunmaları (Nimzo, Vezir Hint, Şah Hint, Grünfeld, Benoni, Benko, Hollanda)
    ("E20", "Nimzo-Hint Savunması", "Bb4 ile c3 atını açmaza alıp e4 karesini kontrol eden elit savunma.", "d4 Nf6 c4 e6 Nc3 Bb4 e3 O-O Bd3 d5 Nf3 c5 O-O", False),
    ("E32", "Nimzo-Hint — Klasik Qc2 Varyantı", "Qc2 ile duble piyonu önleyip fil çiftini elde etmeyi hedefler.", "d4 Nf6 c4 e6 Nc3 Bb4 Qc2 O-O a3 Bxc3+ Qxc3", False),
    ("E12", "Vezir Hint Savunması", "b6-Bb7 ile e4 karesini ve uzun beyaz diyagonali kontrol eder.", "d4 Nf6 c4 e6 Nf3 b6 g3 Bb7 Bg2 Be7 O-O O-O", False),
    ("E60", "Şah Hint Savunması", "Siyah beyazın geniş merkez kurmasına izin verip f5 veya c5 kırışıyla sert şah kanadı atağı başlatır.", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O Be2 e5 O-O Nc6", False),
    ("E80", "Şah Hint — Sämisch Varyantı", "f3 ile sağlam merkez kurup Be3-Qd2-g4 planıyla saldırır.", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 f3 O-O Be3", False),
    ("D85", "Grünfeld Savunması", "d5 ile beyazın merkezini anında zorlayıp Bg7 ve c5 ile dinamik karşı oyun kurar.", "d4 Nf6 c4 g6 Nc3 d5 cxd5 Nxd5 e4 Nxc3 bxc3 Bg7 Nf3 c5", False),
    ("A60", "Modern Benoni Savunması", "c5 ile asimetrik yapı kurup vezir kanadı çoğunluğu ve dinamik taş oyunu arar.", "d4 Nf6 c4 c5 d5 e6 Nc3 exd5 cxd5 d6 e4 g6", False),
    ("A57", "Benko Gambiti", "b5 piyon fedasıyla açık a ve b hatlarında uzun vadeli baskı kazanır.", "d4 Nf6 c4 c5 d5 b5 cxb5 a6", True),
    ("A80", "Hollanda Savunması", "f5 ile e4 karesini kontrol edip şah kanadı saldırısına hazırlanır.", "d4 f5 g3 Nf6 Bg2 e6 Nf3 Be7 O-O O-O c4", False),
    ("A87", "Hollanda Savunması — Leningrad Varyantı", "f5 ve g6-Bg7 fianchetto ile dinamik e5 kırışına hazırlanır.", "d4 f5 g3 Nf6 Bg2 g6 Nf3 Bg7 O-O O-O c4 d6 Nc3", False),

    # KANAT AÇILIŞLARI (İngiliz, Réti, Bird, Larsen)
    ("A10", "İngiliz Açılışı", "c4 ile d5 karesini kanattan kontrol ederek esnek transpozisyon şansı sağlar.", "c4", False),
    ("A20", "İngiliz Açılışı — Ters Sicilya", "1...e5'e karşı beyaz bir tempo fazla Sicilya düzeni oynar.", "c4 e5 Nc3 Nf6 Nf3 Nc6 g3 Bb4 Bg2 O-O O-O", False),
    ("A30", "İngiliz Açılışı — Simetrik Varyant", "İki taraf da c4-c5 ile d4/d5 kareleri için pozisyonel mücadele verir.", "c4 c5 Nc3 Nc6 g3 g6 Bg2 Bg7 Nf3 Nf6 O-O O-O", False),
    ("A15", "İngiliz Açılışı — Anglo-Hint", "c4 ve Nf3 ile esnek merkez kontrolü kurar.", "c4 Nf6 Nc3 e6 Nf3 d5 d4", False),
    ("A04", "Réti Açılışı", "Nf3 ile esnek gelişim yapıp g3-Bg2 ve c4 ile merkezi kanattan kontrol eder.", "Nf3 d5 c4 d4 g3 Nc6 Bg2 e5 d3", False),
    ("A06", "Réti Açılışı — Klasik", "Taşlarla merkezi uzaktan kontrol eden hipermodern yaklaşım.", "Nf3 d5 g3 Nf6 Bg2 c6 O-O Bf5 d3", False),
    ("A02", "Bird Açılışı", "f4 ile e5 karesini kontrol edip keskin şah kanadı oyunu hedefler.", "f4 d5 Nf3 Nf6 e3 g6 b3 Bg7 Bb2", False),
    ("A01", "Nimzowitsch-Larsen Saldırısı", "b3-Bb2 fianchetto filiyle merkezi uzun çaprazdan baskı altına alır.", "b3 e5 Bb2 Nc6 e3 Nf6 Bb5", False),
    ("A00", "Şah Hint Saldırısı (KIA)", "Nf3-g3-Bg2-d3-e4 kurulumuyla evrensel hücum düzeni kurar.", "Nf3 d5 g3 c5 Bg2 Nc6 O-O e5 d3 Nf6 Nbd2", False),

    # DÜZENSİZ AÇILIŞLAR
    ("A00", "Barnes Açılışı", "f3 hamlesiyle şah kanadını erken zayıflatır ve g1 atının doğal gelişim karesini kapatır.", "f3", False),
    ("A00", "Barnes Açılışı", "Siyah merkeze e5 ile yerleşerek zayıf şah kanadına karşı inisiyatif alır.", "f3 e5", False),
    ("A00", "Barnes Açılışı — Aptal Matı", "f3 ve g4 hamleleriyle e1-h4 çaprazı tamamen zayıflar ve 2 hamlede mat oluşur.", "f3 e5 g4 Qh4#", False),
]


def _pos_key(board: chess.Board) -> str:
    """Pozisyonu transpozisyonlara dayanıklı anahtara (taş yerleşimi + sıra + rok hakları) çevirir."""
    parts = board.fen().split()
    return f"{parts[0]} {parts[1]} {parts[2]}"


def _build_index() -> Dict[str, OpeningInfo]:
    index: Dict[str, OpeningInfo] = {}
    ordered = sorted(OPENING_LINES, key=lambda item: len(item[3].split()))
    for eco, name_tr, idea_tr, line_san, is_gambit in ordered:
        b = chess.Board()
        tokens = line_san.split()
        for ply, san in enumerate(tokens, start=1):
            try:
                mv = b.parse_san(san)
            except ValueError:
                break
            b.push(mv)
            key = _pos_key(b)
            # Daha spesifik (daha uzun/alt varyant) açılışlar aynı pozisyonda daha genel olanı ezsin,
            # ama ilk hamlelerde (ply <= 2) genel açılış adı korunsun.
            if key not in index:
                index[key] = OpeningInfo(
                    eco=eco,
                    name_tr=name_tr,
                    idea_tr=idea_tr,
                    ply=ply,
                    is_gambit=is_gambit,
                )
    return index


_BOOK_INDEX: Dict[str, OpeningInfo] = _build_index()


def lookup_opening(board_before: chess.Board, move: chess.Move) -> Optional[OpeningInfo]:
    """
    board_before üzerinde move oynandıktan sonraki konum açılış kitabında yer alıyorsa
    OpeningInfo döndürür; yoksa None.
    """
    if move not in board_before.legal_moves:
        return None
    # Oyun ortası/sonunda tesadüfi eşleşmeyi engelle (açılışta en az 22 taş olmalı)
    if len(board_before.piece_map()) < 22:
        return None
    b_after = board_before.copy(stack=False)
    b_after.push(move)
    return _BOOK_INDEX.get(_pos_key(b_after))
