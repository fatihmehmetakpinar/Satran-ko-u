"""
Görüntü işleme: tahtayı bulma ve taşları tanıma (Türkçe dosya yolu ve farklı taş ölçekleriyle tam uyumlu).

gereksinimler: opencv-python (cv2) ve numpy. standart glob, hashlib, os.
templates klasörünün altında en az bir setin 12 tane şeffaf arka planlı png şablonu
(wP, wN, wB, wR, wQ, wK, bP, bN, bB, bR, bQ, bK) olması gerekiyor.

NOT: kalibrasyon sırasında fare tahtanın üstünde kalırsa "1 fazla dolu kare" hatası veriyo
NOT: find_board bazen sayfadaki küçük analiz tahtasını (347px) seçebiliyo, büyük tahta önceliği eklemedik
NOT: draw_debug fonksiyonu var ama gui'de butonu yok, sadece test ederken elle çağırıp baktık

B: kanka projeyi Masaüstüne attım şablonların hiçbiri yüklenmedi yarım saat uğraştım
F: opencv'nin cv2.imread'i windows'ta türkçe karakter (ü, ş, ğ) görünce None dönüyo, imread_unicode yazdım onun yerine
B: np.fromfile ile okuyunca direkt düzeldi aferim
F: kalibre et deyince geçen 4 kere "0 dolu kare eksik, 1 fazla" hatası verdi bende de oldu mu sende
B: oldu tabi 21:57 logunda duruyo, meğer fare imlecim tahtanın ortasında kalmış program onu taş sanmış
F: EMPTY_AREA 0.065 olduğu için fare ya da yeşil hamle noktası büyükse dolu sayıyo, kalibre ederken fareyi kenara çekmek lazım
B: lichess'te atları (Knight) hep yanlış okuyodu onu nasıl çözdüydün
F: bazı sitelerde at sola değil sağa bakıyo, _load_set içinde at şablonunun cv2.flip ile aynalanmış halini de ekledim
B: bi de 22:27'de tahta 752px giderken bi anda 347px diye başka bi kare bulmuş
F: sayfada başka küçük kare/tahta varsa canny kenar bulucu ona da skor veriyo, öyle olunca elle seç ya da sayfayı büyüt
B: _info içindeki blake2b cache olayı yap, sabit kareleri tekrar ramde dönüyo cpu ya bini yo yük baya
F: _info içindeki blake2b cache olayı ok 6000 karede bir sıfırlanıyo ram de şişmiyo
"""
import glob
import hashlib
import os

import cv2
import numpy as np

NORM = 48
PAD = 3
FG_THRESH = 28
EMPTY_AREA = 0.065
MARKER_AREA = 0.14
MIN_MATCH = 0.46
USER_SET = "kullanici"
SET_BIAS = {USER_SET: 0.04, "resim": -0.08}

LABELS = ["wP", "wN", "wB", "wR", "wQ", "wK", "bP", "bN", "bB", "bR", "bQ", "bK"]
TYPES = ["P", "N", "B", "R", "Q", "K"]

_ONES = np.ones((NORM, NORM), np.float32)


def imread_unicode(path, flags=cv2.IMREAD_COLOR):
    """Windows'ta Türkçe karakterli (Masaüstü vb.) dosya yollarını sorunsuz okur."""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, flags)
    except Exception:
        return None


def imwrite_unicode(path, img):
    """Windows'ta Türkçe karakterli dosya yollarına PNG/JPG kaydeder."""
    try:
        ext = os.path.splitext(path)[1] or ".png"
        ok, buf = cv2.imencode(ext, img)
        if not ok:
            return False
        buf.tofile(path)
        return True
    except Exception:
        return False


def _ring_bg(sq):
    n = sq.shape[0]
    t = max(2, n // 16)
    parts = [
        sq[:t].reshape(-1, 3), sq[-t:].reshape(-1, 3),
        sq[t:-t, :t].reshape(-1, 3), sq[t:-t, -t:].reshape(-1, 3),
    ]
    return np.median(np.concatenate(parts, axis=0), axis=0)


def silhouette(sq, thresh=FG_THRESH):
    """sq: NxNx3 uint8 (BGR). Döner: (siluet uint8 0/1, zemin rengi)."""
    bg = _ring_bg(sq)
    blur = cv2.GaussianBlur(sq, (3, 3), 0)
    dist = np.abs(blur.astype(np.int16) - bg.astype(np.int16)).max(axis=2)
    fg = dist > thresh
    bgm = (~fg).astype(np.uint8)
    _, lab = cv2.connectedComponents(bgm, connectivity=4)
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    border = border[border != 0]
    outside = np.isin(lab, border) & (bgm == 1)
    sil = (~outside).astype(np.uint8)

    n2, lab2, stats, _ = cv2.connectedComponentsWithStats(sil, connectivity=8)
    n = sq.shape[0]
    drop = []
    for i in range(1, n2):
        x, y, w, h, a = stats[i]
        touches = x == 0 or y == 0 or x + w >= n or y + h >= n
        if touches and (min(w, h) < 0.12 * n or a < 0.22 * w * h):
            drop.append(i)
    if drop:
        sil = (sil.astype(bool) & ~np.isin(lab2, drop)).astype(np.uint8)
        n2, lab2, stats, _ = cv2.connectedComponentsWithStats(sil, connectivity=8)
    if n2 > 2:
        areas = stats[1:, cv2.CC_STAT_AREA]
        keep = [i + 1 for i, a in enumerate(areas) if a >= 0.15 * areas.max()]
        sil = np.isin(lab2, keep).astype(np.uint8)
    return sil, bg


def _bbox_normalize(mask, size=NORM):
    """Silüeti sınırlayıcı kutusuna göre kırpıp en-boy oranını koruyarak standart boyuta ölçekler."""
    ys, xs = np.where(mask > 0.5)
    if len(ys) == 0:
        return np.zeros((size, size), np.float32), 0.0
    y0, y1 = ys.min(), ys.max() + 1
    x0, x1 = xs.min(), xs.max() + 1
    crop = mask[y0:y1, x0:x1].astype(np.float32)
    h, w = crop.shape
    target = size - 4
    scale = target / float(max(h, w))
    nh = max(1, int(round(h * scale)))
    nw = max(1, int(round(w * scale)))
    resized = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.zeros((size, size), np.float32)
    oy = (size - nh) // 2
    ox = (size - nw) // 2
    canvas[oy:oy + nh, ox:ox + nw] = (resized > 0.5).astype(np.float32)
    return canvas, h / float(mask.shape[0])


def fill_brightness(sq, sil):
    n = sq.shape[0]
    it = max(2, n // 16)
    er = cv2.erode(sil, np.ones((3, 3), np.uint8), iterations=it)
    m = er.astype(bool)
    if m.sum() < 15:
        m = sil.astype(bool)
    if m.sum() == 0:
        return 128.0
    gray = cv2.cvtColor(sq, cv2.COLOR_BGR2GRAY)
    return float(np.median(gray[m]))


def split_squares(board_img, size=NORM):
    h, w = board_img.shape[:2]
    out = []
    for r in range(8):
        y1, y2 = int(round(r * h / 8.0)), int(round((r + 1) * h / 8.0))
        for c in range(8):
            x1, x2 = int(round(c * w / 8.0)), int(round((c + 1) * w / 8.0))
            crop = board_img[y1:y2, x1:x2]
            out.append(cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA))
    return out


class TemplateSet:
    def __init__(self, name):
        self.name = name
        self.masks = {}
        self.norm_masks = {}
        self.rel_h = {}
        self.bright = {}
        self.thr = 128.0

    def complete(self):
        return all(l in self.masks for l in LABELS)

    def finish(self):
        w = [self.bright[l] for l in LABELS if l.startswith("w") and l in self.bright]
        b = [self.bright[l] for l in LABELS if l.startswith("b") and l in self.bright]
        if w and b:
            self.thr = (float(np.mean(w)) + float(np.mean(b))) / 2.0
        king_h = max(self.rel_h.get("wK", 0.8), self.rel_h.get("bK", 0.8), 0.5)
        for k in list(self.rel_h.keys()):
            self.rel_h[k] /= king_h


def _load_set(directory):
    ts = TemplateSet(os.path.basename(os.path.normpath(directory)))
    for lab in LABELS:
        path = os.path.join(directory, lab + ".png")
        if not os.path.exists(path):
            continue
        img = imread_unicode(path, cv2.IMREAD_UNCHANGED)
        if img is None or img.ndim != 3 or img.shape[2] != 4:
            continue
        img = cv2.resize(img, (NORM, NORM), interpolation=cv2.INTER_AREA)
        alpha = (img[:, :, 3] > 127).astype(np.uint8)
        if alpha.sum() < 30:
            continue
        fmask = alpha.astype(np.float32)
        ts.masks[lab] = fmask
        nm, rh = _bbox_normalize(fmask)
        ts.norm_masks[lab] = nm
        ts.rel_h[lab] = rh
        if lab[1] == "N":
            ts.norm_masks[lab + "_flip"] = cv2.flip(nm, 1)
            ts.rel_h[lab + "_flip"] = rh
        ts.bright[lab] = fill_brightness(np.ascontiguousarray(img[:, :, :3]), alpha)
    ts.finish()
    return ts if ts.complete() else None


class SquareInfo:
    __slots__ = ("sil", "norm_sil", "h_ratio", "area", "bright", "scores")

    def __init__(self, sil, norm_sil, h_ratio, area, bright):
        self.sil = sil
        self.norm_sil = norm_sil
        self.h_ratio = h_ratio
        self.area = area
        self.bright = bright
        self.scores = {}


class BoardRead:
    def __init__(self):
        self.matrix = [["." for _ in range(8)] for _ in range(8)]
        self.conf = [[1.0] * 8 for _ in range(8)]
        self.unknown = []
        self.mean_score = 1.0
        self.set_name = None


class Recognizer:
    def __init__(self, templates_dir):
        self.templates_dir = templates_dir
        self.sets = {}
        self.active = None
        self._cache = {}
        self._poor = 0
        self.reload()

    def reload(self):
        self.sets = {}
        self._cache = {}
        if os.path.isdir(self.templates_dir):
            for d in sorted(glob.glob(os.path.join(self.templates_dir, "*"))):
                if os.path.isdir(d):
                    ts = _load_set(d)
                    if ts is not None:
                        self.sets[ts.name] = ts
        if USER_SET in self.sets:
            self.active = USER_SET
        elif self.active not in self.sets:
            self.active = None
        self._poor = 0

    def _info(self, sq):
        key = hashlib.blake2b(sq.tobytes(), digest_size=8).digest()
        info = self._cache.get(key)
        if info is None:
            sil, _ = silhouette(sq)
            area = float(sil.mean())
            if area >= EMPTY_AREA:
                bright = fill_brightness(sq, sil)
                norm_sil, h_ratio = _bbox_normalize(sil)
            else:
                bright = 128.0
                norm_sil = np.zeros((NORM, NORM), np.float32)
                h_ratio = 0.0
            info = SquareInfo(sil, norm_sil, h_ratio, area, bright)
            if len(self._cache) > 6000:
                self._cache.clear()
            self._cache[key] = info
        return key, info

    @staticmethod
    def _match(info, ts, max_board_h=0.85):
        padded = cv2.copyMakeBorder(info.sil.astype(np.float32), PAD, PAD, PAD, PAD,
                                    cv2.BORDER_CONSTANT, value=0)
        win = cv2.matchTemplate(padded, _ONES, cv2.TM_CCORR)
        res = {}
        rel_sh = info.h_ratio / max(max_board_h, 0.45)
        for lab, t in ts.masks.items():
            inter = cv2.matchTemplate(padded, t, cv2.TM_CCORR)
            raw_iou = float((inter / (win + float(t.sum()) - inter + 1e-6)).max())

            tnm = ts.norm_masks[lab]
            n_inter = float((info.norm_sil * tnm).sum())
            n_union = float(info.norm_sil.sum() + tnm.sum() - n_inter + 1e-6)
            norm_iou = n_inter / n_union - 0.45 * abs(rel_sh - ts.rel_h[lab])

            if lab + "_flip" in ts.norm_masks:
                tnm_f = ts.norm_masks[lab + "_flip"]
                nf_inter = float((info.norm_sil * tnm_f).sum())
                nf_union = float(info.norm_sil.sum() + tnm_f.sum() - nf_inter + 1e-6)
                norm_iou = max(norm_iou, nf_inter / nf_union - 0.45 * abs(rel_sh - ts.rel_h[lab]))

            res[lab] = max(raw_iou, 0.92 * norm_iou)
        return res

    def _scores_for(self, info, ts, max_board_h):
        return self._match(info, ts, max_board_h)

    def _choose_set(self, infos, max_board_h):
        best_name, best_val = None, -1.0
        pieces = [i for i in infos if i.area >= EMPTY_AREA]
        if not pieces:
            return self.active
        for name, ts in self.sets.items():
            vals = [max(self._scores_for(i, ts, max_board_h).values()) for i in pieces]
            m = float(np.mean(vals)) + SET_BIAS.get(name, 0.0)
            if m > best_val:
                best_name, best_val = name, m
        return best_name

    def read_board(self, board_img):
        res = BoardRead()
        squares = split_squares(board_img)
        infos = [self._info(sq)[1] for sq in squares]

        if not self.sets:
            res.unknown = [(i // 8, i % 8) for i, inf in enumerate(infos) if inf.area >= EMPTY_AREA]
            res.mean_score = 0.0
            return res

        occ_h = [inf.h_ratio for inf in infos if inf.area >= EMPTY_AREA]
        max_board_h = float(np.percentile(occ_h, 92)) if occ_h else 0.85

        if self.active is None or self._poor >= 2:
            self.active = self._choose_set(infos, max_board_h)
            self._poor = 0
        ts = self.sets[self.active]

        scores = []
        for idx, info in enumerate(infos):
            r, c = idx // 8, idx % 8
            if info.area < EMPTY_AREA:
                continue
            sc = self._scores_for(info, ts, max_board_h)
            best_lab = max(sc, key=sc.get)
            best = sc[best_lab]
            if best < MIN_MATCH:
                if info.area < MARKER_AREA:
                    continue
                res.matrix[r][c] = "?"
                res.conf[r][c] = best
                res.unknown.append((r, c))
                scores.append(best)
                continue
            ptype = best_lab[1]
            is_white = info.bright >= ts.thr
            res.matrix[r][c] = ptype.upper() if is_white else ptype.lower()
            res.conf[r][c] = best
            scores.append(best)

        res.mean_score = float(np.mean(scores)) if scores else 1.0
        res.set_name = self.active
        if scores and res.mean_score < 0.62:
            self._poor += 1
        else:
            self._poor = 0
        return res

    @staticmethod
    def _start_layout(white_bottom):
        back = ["R", "N", "B", "Q", "K", "B", "N", "R"]
        if white_bottom:
            rows = {7: back, 6: ["P"] * 8, 1: ["p"] * 8, 0: [x.lower() for x in back]}
        else:
            flipped = list(reversed(back))
            rows = {0: flipped, 1: ["P"] * 8, 6: ["p"] * 8, 7: [x.lower() for x in flipped]}
        return rows

    def calibrate(self, board_img):
        n = 96
        squares = split_squares(board_img, n)
        sils, brights = [], []
        for sq in squares:
            sil, _ = silhouette(sq)
            area = float(sil.mean())
            sils.append((sil, area))
            brights.append(fill_brightness(sq, sil) if area >= EMPTY_AREA else None)

        occupied = {(i // 8, i % 8) for i, (_, a) in enumerate(sils) if a >= EMPTY_AREA}
        expect = {(r, c) for r in (0, 1, 6, 7) for c in range(8)}
        if occupied != expect:
            miss = len(expect - occupied)
            extra = len(occupied - expect)
            return False, (f"Başlangıç konumu bulunamadı ({miss} dolu kare eksik, {extra} fazla). "
                           "Yeni bir oyun/analiz tahtası açıp taşlar başlangıç dizilişindeyken tekrar deneyin; "
                           "tahta alanının doğru seçildiğinden de emin olun.")

        top = [brights[r * 8 + c] for r in (0, 1) for c in range(8)]
        bottom = [brights[r * 8 + c] for r in (6, 7) for c in range(8)]
        if abs(np.median(top) - np.median(bottom)) < 35:
            return False, "Beyaz ve siyah taşlar ayırt edilemedi (parlaklık farkı çok düşük)."
        white_bottom = np.median(bottom) > np.median(top)
        layout = self._start_layout(white_bottom)

        thr = (np.median(top) + np.median(bottom)) / 2.0
        for r, row in layout.items():
            for c, ch in enumerate(row):
                b = brights[r * 8 + c]
                if (ch.isupper()) != (b >= thr):
                    return False, "Taş renkleri başlangıç dizilişiyle uyuşmuyor; tahta farklı bir konumda olabilir."

        samples = {lab: [] for lab in LABELS}
        for r, row in layout.items():
            for c, ch in enumerate(row):
                lab = ("w" if ch.isupper() else "b") + ch.upper()
                samples[lab].append((squares[r * 8 + c], sils[r * 8 + c][0]))

        out_dir = os.path.join(self.templates_dir, USER_SET)
        os.makedirs(out_dir, exist_ok=True)
        for lab, items in samples.items():
            alpha = np.mean([s.astype(np.float32) for _, s in items], axis=0)
            mask = (alpha >= 0.5).astype(np.uint8)
            rgb = np.zeros((n, n, 3), np.float32)
            wsum = np.zeros((n, n, 1), np.float32)
            for sq, s in items:
                w = s[:, :, None].astype(np.float32)
                rgb += sq.astype(np.float32) * w
                wsum += w
            rgb = (rgb / np.maximum(wsum, 1.0)).astype(np.uint8)
            rgba = np.dstack([rgb, mask * 255]).astype(np.uint8)
            imwrite_unicode(os.path.join(out_dir, lab + ".png"), rgba)
        self.reload()
        self.active = USER_SET if USER_SET in self.sets else self.active
        return True, ("Kalibrasyon tamamlandı: 12 taş şablonu kaydedildi "
                      f"({'beyaz altta' if white_bottom else 'siyah altta'}).")


_PAR = (np.add.outer(np.arange(8), np.arange(8)) % 2).astype(bool)
_PU = np.array([0.04, 0.80, 0.04, 0.80])
_PV = np.array([0.04, 0.04, 0.80, 0.80])


def checker_score(integral, shape, x, y, s):
    h, w = shape[:2]
    if s < 80 or x < 0 or y < 0 or x + s > w or y + s > h:
        return -1.0
    cs = s / 8.0
    p = max(1, int(round(0.16 * cs)))
    cc, rr = np.meshgrid(np.arange(8), np.arange(8))
    x1 = np.rint(x + (cc[..., None] + _PU) * cs).astype(np.int64)
    y1 = np.rint(y + (rr[..., None] + _PV) * cs).astype(np.int64)
    x2, y2 = x1 + p, y1 + p
    if x2.max() > w or y2.max() > h:
        return -1.0
    tot = integral[y2, x2] - integral[y1, x2] - integral[y2, x1] + integral[y1, x1]
    means = tot / float(p * p)
    cells = np.median(means, axis=2)
    a, b = cells[~_PAR], cells[_PAR]
    ma, mb = np.median(a, axis=0), np.median(b, axis=0)
    dist = float(np.abs(ma - mb).max())
    if dist < 18:
        return 0.0
    da = np.abs(a - ma).max(axis=1)
    db = np.abs(b - mb).max(axis=1)
    dev_a, dev_b = float(np.median(da)), float(np.median(db))
    thr = max(25.0, 0.5 * dist)
    frac = (float((da > thr).sum()) + float((db > thr).sum())) / 64.0
    pen = max(0.0, 1.0 - 4.0 * max(0.0, frac - 0.07))
    return dist / (dev_a + dev_b + 8.0) * pen


def _refine(integral, shape, x, y, s, steps=(8, 4, 2, 1)):
    best = checker_score(integral, shape, x, y, s)
    bx, by, bs = x, y, s
    for st in steps:
        improved = True
        while improved:
            improved = False
            for dx in (-st, 0, st):
                for dy in (-st, 0, st):
                    for ds in (-st, 0, st):
                        if dx == dy == ds == 0:
                            continue
                        v = checker_score(integral, shape, bx + dx, by + dy, bs + ds)
                        if v > best + 1e-6:
                            best, bx, by, bs = v, bx + dx, by + dy, bs + ds
                            improved = True
    return best, bx, by, bs


def snap_grid(img, x, y, s, search=10):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    H, W = gray.shape
    x, y, s = int(round(x)), int(round(y)), int(round(s))
    m = search + 3
    ax0, ay0 = max(0, x - m), max(0, y - m)
    ax1, ay1 = min(W, x + s + m), min(H, y + s + m)
    if ax1 - ax0 < s // 2 or ay1 - ay0 < s // 2:
        return x, y, s
    roi = gray[ay0:ay1, ax0:ax1]
    inset = max(3, s // 40)
    r0, r1 = max(0, y - ay0 + inset), min(roi.shape[0], y - ay0 + s - inset)
    c0, c1 = max(0, x - ax0 + inset), min(roi.shape[1], x - ax0 + s - inset)
    if r1 - r0 < 8 or c1 - c0 < 8:
        return x, y, s
    gx = np.abs(np.diff(roi[r0:r1, :], axis=1)).sum(axis=0)
    gy = np.abs(np.diff(roi[:, c0:c1], axis=0)).sum(axis=1)
    k = np.array([0.5, 1.0, 0.5], np.float32)
    gx = np.convolve(gx, k, mode="same")
    gy = np.convolve(gy, k, mode="same")

    def edge_sum(g, start, size, origin):
        tot = 0.0
        for j in range(9):
            idx = int(round(start + j * size / 8.0)) - 1 - origin
            if idx < 0 or idx >= len(g):
                return -1.0
            tot += g[idx]
        return tot

    best = None
    for ds in range(-search, search + 1):
        size = s + ds
        bx = max(((edge_sum(gx, x + dx, size, ax0), x + dx) for dx in range(-search, search + 1)))
        by = max(((edge_sum(gy, y + dy, size, ay0), y + dy) for dy in range(-search, search + 1)))
        tot = bx[0] + by[0]
        score = tot - 1e-3 * (abs(ds) + abs(bx[1] - x) + abs(by[1] - y))
        if best is None or score > best[0]:
            best = (score, bx[1], by[1], size)
    return best[1], best[2], best[3]


def _lattice_candidates(holes):
    cands = []
    if len(holes) < 8:
        return cands
    sizes = np.array([w for (_, _, w, _) in holes], dtype=np.float32)
    seen = set()
    for base in sorted(set(int(round(v / 3.0)) * 3 for v in sizes)):
        grp = [hh for hh in holes if abs(hh[2] - base) <= 4]
        if len(grp) < 8 or base in seen:
            continue
        seen.add(base)
        cx = np.array([x + w / 2.0 for (x, y, w, h) in grp])
        cy = np.array([y + h / 2.0 for (x, y, w, h) in grp])
        xs = np.unique(np.round(cx / 2.0) * 2.0)
        if len(xs) < 2:
            continue
        diffs = np.diff(xs)
        diffs = diffs[diffs > base * 0.6]
        if len(diffs) == 0:
            continue
        s = float(np.median(diffs[diffs < base * 1.6])) if np.any(diffs < base * 1.6) else float(base)
        if s < 14:
            continue
        ox = float(np.median(np.mod(cx - s / 2.0, s)))
        oy = float(np.median(np.mod(cy - s / 2.0, s)))
        ki = np.round((cx - s / 2.0 - ox) / s).astype(int)
        kj = np.round((cy - s / 2.0 - oy) / s).astype(int)
        occ = set(zip(ki.tolist(), kj.tolist()))
        best, best_cnt = None, 0
        for i0 in range(ki.min(), ki.max() + 1):
            for j0 in range(kj.min(), kj.max() + 1):
                cnt = sum(1 for a in range(8) for b in range(8) if (i0 + a, j0 + b) in occ)
                if cnt > best_cnt:
                    best, best_cnt = (i0, j0), cnt
        if best is not None and best_cnt >= 8:
            cands.append((ox + best[0] * s, oy + best[1] * s, 8.0 * s))
    return cands


def find_board(img, min_size=160):
    h, w = img.shape[:2]
    if h < min_size or w < min_size:
        return None
    gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    integral = cv2.integral(img).astype(np.float64)
    cands = []
    for lo, hi in ((40, 120), (12, 36)):
        edges = cv2.Canny(gray, lo, hi)
        edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
        cnts, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        holes = []
        for cnt in cnts:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bw < 10 or bh < 10:
                continue
            asp = bw / float(bh)
            if 0.90 <= asp <= 1.10 and min_size <= min(bw, bh) <= min(w, h):
                s = float(min(bw, bh))
                cands.append((float(x), float(y), s))
                if bw > bh:
                    cands.append((float(x + bw - bh), float(y), s))
                elif bh > bw:
                    cands.append((float(x), float(y + bh - bw), s))
            if 0.85 <= asp <= 1.18 and bw <= min(w, h) / 4.0:
                holes.append((x, y, bw, bh))
        cands.extend(_lattice_candidates(holes))

    uniq, seen = [], set()
    for x, y, s in cands:
        key = (int(x // 6), int(y // 6), int(s // 6))
        if key not in seen:
            seen.add(key)
            uniq.append((x, y, s))
    scored = []
    for x, y, s in uniq:
        sc = checker_score(integral, img.shape, x, y, s)
        if sc > 1.5:
            scored.append((sc, x, y, s))
    scored.sort(reverse=True)
    best = None
    for sc, x, y, s in scored[:8]:
        v, bx, by, bs = _refine(integral, img.shape, x, y, s, steps=(8, 4, 2, 1))
        if best is None or v > best[0] * 1.02 or (v > best[0] * 0.98 and bs > best[3]):
            best = (v, bx, by, bs)
    if best is None or best[0] < 3.0:
        return None
    v, x, y, s = best
    x, y, s = snap_grid(img, x, y, s, search=10)
    return (int(x), int(y), int(s), int(s)), float(v)


def refine_selection(img, rect, margin=40):
    x, y, w, h = rect
    s = float(min(w, h))
    integral = cv2.integral(img).astype(np.float64)
    v, bx, by, bs = _refine(integral, img.shape, float(x), float(y), s, steps=(8, 4, 2, 1))
    if v >= 3.0 and abs(bs - s) < margin * 2:
        gx, gy, gs = snap_grid(img, bx, by, bs, search=10)
        return (int(gx), int(gy), int(gs), int(gs)), float(v)
    return (int(x), int(y), int(s), int(s)), float(v)


def board_still_valid(img, min_score=2.5):
    h, w = img.shape[:2]
    integral = cv2.integral(img).astype(np.float64)
    return checker_score(integral, img.shape, 0.0, 0.0, float(min(h, w))) >= min_score


def draw_debug(board_img, read):
    img = board_img.copy()
    h, w = img.shape[:2]
    for i in range(1, 8):
        cv2.line(img, (int(i * w / 8), 0), (int(i * w / 8), h), (0, 0, 255), 1)
        cv2.line(img, (0, int(i * h / 8)), (w, int(i * h / 8)), (0, 0, 255), 1)
    for r in range(8):
        for c in range(8):
            ch = read.matrix[r][c]
            if ch != ".":
                col = (0, 160, 0) if ch != "?" else (0, 0, 255)
                cv2.putText(img, ch, (int(c * w / 8) + 4, int((r + 1) * h / 8) - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, max(0.5, w / 800.0), col, 2, cv2.LINE_AA)
    return img
