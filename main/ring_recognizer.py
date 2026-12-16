"""
多重円(5リング・各1cm・最大半径5cm)の色認識 ― 放射状サンプリング方式
(functions/cognitive_recognition/circle_read_test/test.py から認識部分を取り出したもの)

処理の流れ
  1. 的の検出: 「白」ではない塊を楕円で近似し、外側に白い余白があるものを的とする
               (周囲に黒など他の色があっても、白い余白で的を区別する)
               塊が楕円の形でないときは、一部が隠れた扇形・半円の的として、輪郭の中の
               外周の弧だけに楕円を当てはめる(2026-12-16 追加。fit_arc)。色は見えている扇の部分だけで読む
  2. 仮の中心: 楕円の中心を仮の中心とする
  3. 白基準補正: 的の外側の白い余白の色を使い、明るさ・ホワイトバランスを補正
  4. 放射状サンプリング: 仮の中心から N_RAYS 方向へ、「的の平面上で等間隔の角度」
               (= 傾いた楕円ではパラメトリック角が等間隔)で線を引き、
               各リングの内側(幅の30/50/70%位置)の色を読む
  5. 中心の微調整: 中心・大きさを少しずらし、各リング内の色のばらつきが
               最小になる位置を採用
  6. 判定: リングごとに、全サンプルの多数決で色を決定(信頼度も出力)
  7. 送信する文字: 色の価値(黒赤黄緑青 = -2 -1 0 1 2)の総和が 2,1,0 なら h,s,u

使い方: main.py から analyze() / is_ring() / draw() を呼ぶ
閾値の調整: ring_tune.py で値を見ながら合わせる(仕様書の「リング認識の調整」を参照)
"""
import cv2
import numpy as np

# ---------------- 設定 ----------------
N_RINGS = 5
N_RAYS = 24                  # サンプリングする方向の数(的の平面上で 360/N_RAYS 度間隔)
RING_FRACS = (0.3, 0.5, 0.7)  # リング幅のどの位置で読むか(0=内側の縁, 1=外側の縁)
UNKNOWN_DIST = 45            # 基準色との距離(Lab)がこれ以上なら「不明」サンプル
MIN_CONF = 0.5               # リングの多数決の割合がこれ未満なら unknown
REFINE = True                # 中心・大きさの微調整を行う

# 色の判定で、明るさ(L)の差をどれだけ重く数えるか(1 = 色み a・b と同じ重さ)。
# 小さいほど、暗さや影で明るさが変わっても同じ色と判定しやすい。下げすぎると黒と灰色の区別が甘くなる
L_WEIGHT = 0.5

# 白(余白)の判定: Labの明るさ L とクロマ(彩度)。OpenCV の Lab は L も 0〜255
# 明るさの閾値は画面の明るさに合わせて変える(少し暗くなっても白い紙を白とみなせるように):
#   画面の明るい方から WHITE_L_PERCENTILE の位置の明るさ × WHITE_L_REL。
#   ただし WHITE_L_MIN〜WHITE_L_MAX の範囲に収める(明るい場所では WHITE_L_MAX で、以前と同じ)
WHITE_L_MIN = 40
WHITE_L_MAX = 110
WHITE_L_REL = 0.7
WHITE_L_PERCENTILE = 90      # 90 = 明るい方から1割の位置
# クロマの上限。暗いと色みも薄くなるので、明るさの閾値と同じ割合で下げる(明るい場所でこの値)
WHITE_CHROMA_MAX = 18
WHITE_REF = 240              # 白基準補正後の白の値
# 的の外側の白い余白を調べる範囲(外周の何倍〜何倍か)
MARGIN_IN, MARGIN_OUT = 1.04, 1.15
MARGIN_MIN_FRAC = 0.5        # この範囲の何割以上が白なら「的」とみなすか
MIN_AREA = 1500              # 的とみなす最小面積[px](640x480 の画像のとき。画像が小さければ面積の割合で縮める)
# 的とみなす最大面積(画面に対する割合)。的が近くて画面からはみ出していても、外側の白い余白が
# 少しでも写っていれば読めるよう大きめにする(2026-12-13 に 0.8 から変更)
MAX_AREA_FRAC = 0.95
# 的が近くて画面の端で切れているときの扱い(2026-12-13 追加)
#   画面の端に沿った輪郭は的の外周ではないので、楕円の当てはめに使わない(端から EDGE_PX 以内の点)。
#   画面の外になるサンプル点は使わず、リングごとに MIN_VISIBLE 以上の点が画面の中にあれば読む
EDGE_PX = 2
# リングごとに、使える点(画面の中で、隠れていない点)がこの割合以上あれば読む。
# 扇形の的も読めるよう 0.2 にした(2026-12-16 に 0.25 から変更)
MIN_VISIBLE = 0.2
MAX_ASPECT = 3.0             # 楕円の長軸/短軸の上限(傾きの限界)
FIT_RATIO_MIN, FIT_RATIO_MAX = 0.85, 1.15  # 輪郭の面積 / 当てはめた楕円の面積 の範囲(1 に近いほど楕円)
# 全体が見えている的とみなすには、輪郭が当てはめた楕円の外周の、この割合以上に沿っていること(2026-12-16 追加)。
# 半円(D の形)は面積の一致度が楕円に近くなることがあるので、これで見分けて扇形の的として読む
FULL_MIN_COVER = 0.8
# 一部が隠れて扇形・半円しか見えない的(2026-12-16 追加)
#   輪郭全体が楕円にならないとき、輪郭の中から外周の弧の部分だけを探して楕円を当てはめる。
#   色は、見えている扇の部分のサンプル点だけで読む(どの向きでも、中心から外へ5本のリングが並ぶので読める)
PARTIAL = True
ARC_MIN_COVER = 0.3          # 外周の弧が、一周の何割以上見えていれば的とみなすか(0.5 = 半円、0.3 = 約110度)
ARC_TOL = 0.03               # 弧の上の点とみなす、当てはめた楕円からのずれ(半径に対する割合。最低 ARC_TOL_PX)
ARC_TOL_PX = 2.0
FILL_MIN = 0.85              # 見えている扇の内側のうち、白でない部分の割合の下限(細い線の弧を的とみなさない)
ARC_BINS = 36                # 弧が一周の何割見えているかを数えるときの区切り(10度ずつ)
# 区切りの外周の長さ[px]に対する、外周の上にある輪郭の点の数の割合がこれ以上なら、その区切りは弧が見えている
# (輪郭の点は 1px ごと。斜めの所では長さ 1px あたり 0.7 個くらいになる)
ARC_DENSITY = 0.5

# リングとみなす条件(main.py は、リングとみなしたフレームでは文字を読まない)
RING_MIN_KNOWN = 3           # 5本中、色が読めたリングがこの本数以上で、しかも2色以上あること
# リング内の色のばらつき(spread)がこれ以下であること。本物の的はリングが1色に塗られているので小さい
# (2026-12 の試験: 本物の的 6.5〜15.5(暗くしたりノイズを足したりしても)、的でない物 28〜33)
RING_MAX_SPREAD = 22

# 基準色(RGB)。実物を撮影して値を合わせてください(白基準補正後の色)
PALETTE = {
    "green": (40, 150, 70),
    "red": (200, 40, 40),
    "black": (25, 25, 25),
    "yellow": (230, 210, 50),
    # 青。実物の的は濃い青だった(2026-12 に ring_tune.py で測定: 右 (0,124,219)、左 (0,101,216) の平均)。
    # 以前の (100,200,230)(明るい水色)では距離が 52〜73 になり、不明になっていた
    "cyan": (0, 112, 218),
}
NAMES = list(PALETTE)
PAL_LAB = cv2.cvtColor(np.array([[PALETTE[n] for n in NAMES]], np.uint8),
                       cv2.COLOR_RGB2LAB)[0].astype(np.float32)
_LAB_W = np.array([L_WEIGHT, 1.0, 1.0], np.float32)  # 色の距離の重み(L, a, b)
DRAW_BGR = {n: PALETTE[n][::-1] for n in NAMES}

# リングの色ごとの価値。全リングの総和で送信する文字が決まる
COLOR_VALUE = {
    "black": -2,
    "red": -1,
    "yellow": 0,
    "green": 1,
    "cyan": 2,   # 青(水色)
}
# 総和 → 送信する文字。これ以外の総和では何も送らない
SUM_TO_CODE = {2: "h", 1: "s", 0: "u"}


def ring_code(colors):
    """リングの色から (総和, 送信する文字) を返す。
    unknown のリングがあれば総和は None、送信対象外の総和なら文字は None。"""
    if any(c not in COLOR_VALUE for c in colors):
        return None, None
    total = sum(COLOR_VALUE[c] for c in colors)
    return total, SUM_TO_CODE.get(total)


# ---------------- 1. 的の検出 ----------------
def min_area(H, W):
    """この大きさの画像での、的とみなす最小面積[px](MIN_AREA は 640x480 のときの値)"""
    return MIN_AREA * (H * W) / (640 * 480)


def white_thresholds(L):
    """白とみなす明るさの下限とクロマの上限を、画面の明るさから決める(L は Lab の L)"""
    bright = float(np.percentile(L[::4, ::4], WHITE_L_PERCENTILE))  # 間引いて計算を軽くする
    l_thr = min(max(WHITE_L_REL * bright, WHITE_L_MIN), WHITE_L_MAX)
    return l_thr, WHITE_CHROMA_MAX * l_thr / WHITE_L_MAX


def white_mask(rgb):
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (3, 3), 0),
                       cv2.COLOR_RGB2LAB).astype(np.int16)
    l_thr, c_max = white_thresholds(lab[..., 0])
    chroma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    return ((lab[..., 0] > l_thr) & (chroma < c_max)).astype(np.uint8)


def ell_xy(ell, r, th):
    """楕円 ell の上で、中心からの割合 r(1 = 外周)・パラメトリック角 th の点 (x, y)。
    r と th は配列でもよい(同じ形にそろえて計算する)"""
    (cx, cy), (w, h), ang = ell
    t = np.deg2rad(ang)
    xl = w / 2 * r * np.cos(th)
    yl = h / 2 * r * np.sin(th)
    return cx + np.cos(t) * xl - np.sin(t) * yl, cy + np.sin(t) * xl + np.cos(t) * yl


def ell_polar(ell, x, y):
    """点 (x, y) の、楕円 ell に対する中心からの割合 r(1 = 外周)とパラメトリック角"""
    (cx, cy), (w, h), ang = ell
    t = np.deg2rad(ang)
    px, py = x - cx, y - cy
    u = (np.cos(t) * px + np.sin(t) * py) / (w / 2)
    v = (-np.sin(t) * px + np.cos(t) * py) / (h / 2)
    return np.hypot(u, v), np.arctan2(v, u)


def pick(img, x, y):
    """画像の点 (x, y) の値と、点が画面の中にあるか"""
    H, W = img.shape[:2]
    xi = np.rint(x).astype(int)
    yi = np.rint(y).astype(int)
    inside = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
    return img[np.clip(yi, 0, H - 1), np.clip(xi, 0, W - 1)], inside


def arc_bins(th):
    """角度 th が、一周を ARC_BINS に区切ったどこにあるか"""
    return (np.mod(th, 2 * np.pi) * (ARC_BINS / (2 * np.pi))).astype(int) % ARC_BINS


def arc_inliers(ell, x, y):
    """輪郭の点のうち、楕円 ell の外周の上にある点(弧の点)"""
    (_, _), (w, h), _ = ell
    r, th = ell_polar(ell, x, y)
    tol = max(ARC_TOL, ARC_TOL_PX / np.sqrt(w * h / 4))
    return np.abs(r - 1) < tol, th


def fit_arc(p, W, H):
    """輪郭の点 p(輪郭に沿った順)から、楕円の弧になっている部分を探して楕円を当てはめる。
    (楕円, 弧が一周の何割見えているか, 弧のある区切りの番号) を返す。見つからなければ None。
    輪郭の連続した一部分に楕円を当てはめてみて、輪郭の点がいちばん多く乗る(弧がいちばん長い)ものを選び、
    その弧の点だけで当てはめ直す(輪郭の直線の部分 = 扇の切り口や、隠している物の縁は使わない)"""
    p_all = p.astype(np.float32)
    p = p_all
    if len(p) > 360:  # 計算を軽くするため間引く
        p = p[np.linspace(0, len(p), 360, endpoint=False).astype(int)]
    n = len(p)
    x, y = p[:, 0], p[:, 1]
    best, best_n = None, 0
    for seg_len in (n // 6, n // 3):
        if seg_len < 10:
            continue
        for s in range(0, n, max(1, n // 12)):
            ell = cv2.fitEllipse(np.take(p, np.arange(s, s + seg_len), axis=0, mode="wrap"))
            (_, _), (w, h), _ = ell
            # 大きすぎる楕円は、直線(切り口や物の縁)に当てはまったもの
            if (not (np.isfinite(w) and np.isfinite(h)) or min(w, h) < 4
                    or max(w, h) > MAX_ASPECT * min(w, h) or max(w, h) > 2 * max(W, H)):
                continue
            n_in = int(arc_inliers(ell, x, y)[0].sum())
            if n_in > best_n:
                best, best_n = ell, n_in
    if best is None:
        return None
    ell = best
    for _ in range(2):  # 弧の点だけで当てはめ直す
        inl, _ = arc_inliers(ell, x, y)
        if inl.sum() < 10:
            break
        e = cv2.fitEllipse(p[inl])
        if not (np.isfinite(e[1][0]) and np.isfinite(e[1][1])) or min(e[1]) < 4:
            break
        ell = e
    # 弧が見えている区切り: 区切りの外周の長さの ARC_DENSITY 以上が、輪郭の点で埋まっている区切り
    # (角の丸い多角形などは、楕円の近くを通っても外周にぴったり沿わないので数えない)
    inl, th = arc_inliers(ell, p_all[:, 0], p_all[:, 1])
    cnt = np.bincount(arc_bins(th[inl]), minlength=ARC_BINS)
    ex, ey = ell_xy(ell, 1.0, np.arange(ARC_BINS + 1) * (2 * np.pi / ARC_BINS))
    bins = np.nonzero(cnt >= ARC_DENSITY * np.hypot(np.diff(ex), np.diff(ey)))[0]
    return ell, len(bins) / ARC_BINS, bins, p_all[inl]


def arc_turn(ell, bins):
    """弧に沿って向き(接線の方向)が一周の何割変わるか。円なら見えている割合と同じだが、
    細長い楕円の平らな脇腹(多角形の直線の辺に重なりやすい)ではほとんど変わらない"""
    (_, _), (w, h), _ = ell
    th = ((bins[:, None] + np.linspace(0, 1, 10, endpoint=False)[None, :]) * (2 * np.pi / ARC_BINS)).ravel()
    tangent = np.arctan2(h * np.cos(th), -w * np.sin(th))
    return len(np.unique(arc_bins(tangent))) / ARC_BINS


def fit_circle(p):
    """点 p に円を当てはめる(楕円の形で返す)。弧が短いと楕円の傾きや縦横比が決まらないので、円の方も試す"""
    x, y = p[:, 0].astype(np.float64), p[:, 1].astype(np.float64)
    A = np.stack([x, y, np.ones_like(x)], axis=1)
    (D, E, F), *_ = np.linalg.lstsq(A, -(x * x + y * y), rcond=None)
    cx, cy = -D / 2, -E / 2
    r2 = cx * cx + cy * cy - F
    if r2 <= 4:
        return None
    r = float(np.sqrt(r2))
    return (float(cx), float(cy)), (2 * r, 2 * r), 0.0


def on_ellipse(ell, p, W, H):
    """輪郭の点 p が、楕円 ell の外周にぐるりと沿っている割合(画面に写る外周の区切りのうち、
    輪郭の点が外周の上にある区切りの割合)。半円や扇形(D の形)に当てはめた楕円は面積が近くても
    外周に沿わないので、全体が見えている的と区別できる"""
    inl, th = arc_inliers(ell, p[:, 0].astype(np.float32), p[:, 1].astype(np.float32))
    bx, by = ell_xy(ell, 1.0, (np.arange(ARC_BINS) + 0.5) * (2 * np.pi / ARC_BINS))
    shown = (bx >= EDGE_PX) & (bx < W - EDGE_PX) & (by >= EDGE_PX) & (by < H - EDGE_PX)
    if not shown.any():
        return 0.0
    hit = np.zeros(ARC_BINS, bool)
    hit[arc_bins(th[inl])] = True
    return float((hit & shown).sum() / shown.sum())


def check_arc(ell, bins, wm, solid):
    """扇形の的の確かめ。見えている弧の向き(bins)について、
    扇の内側が白でないか(fill)と、弧のすぐ外側が白いか(margin)を、点を並べて調べる。
    (fill, margin, 外側の白い点の位置) を返す"""
    th = (bins[None, :] + np.linspace(0.1, 0.9, 3)[:, None]) * (2 * np.pi / ARC_BINS)
    r_in = np.linspace(0.15, 0.9, 6)[:, None, None]
    xi, yi = ell_xy(ell, r_in, th[None])
    val, on = pick(solid, xi, yi)
    fill = float((val[on] > 0).mean()) if on.any() else 0.0
    r_out = np.linspace(MARGIN_IN, MARGIN_OUT, 4)[:, None, None]
    xo, yo = ell_xy(ell, r_out, th[None])
    val, on = pick(wm, xo, yo)
    margin = float((val[on] > 0).mean()) if on.sum() >= 20 else 0.0
    return fill, margin, (xo[on & (val > 0)], yo[on & (val > 0)])


def find_target(rgb, debug=None):
    """的の外周楕円と、周囲の白の代表色と、扇形の的のときの情報(全体が見えていれば None)を返す。
    見つからなければ None。
    debug にリストを渡すと、候補ごとの値と、的とみなさなかった理由を入れる(ring_tune.py 用)。"""
    H, W = rgb.shape[:2]
    area_min = min_area(H, W)
    wm = white_mask(rgb)
    mask = cv2.morphologyEx((1 - wm) * 255, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # RETR_CCOMP: 白い部分の内側にある塊の輪郭も取る(親のない輪郭 = 塊の外周)。
    # RETR_EXTERNAL だと、白い紙の周りが暗い(モニターの縁、暗い壁など)とき、
    # 紙の上の的が「暗い塊の穴の中」になって探されなかった
    contours, hier = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is None:
        return None

    best = None
    for c, hc in zip(contours, hier[0]):
        if hc[3] != -1:  # 穴(白い部分)の輪郭は飛ばす
            continue
        area = cv2.contourArea(c)
        info = None if debug is None else {"area": area, "contour": c}
        reason = None
        shape_ng = False  # 楕円の形でない(扇形の的かもしれない)
        if len(c) < 20 or area < area_min:
            reason = f"小さい(面積 < {area_min:.0f}。MIN_AREA={MIN_AREA} は 640x480 のとき)"
        elif area > MAX_AREA_FRAC * H * W:
            reason = f"大きすぎる(画面の {MAX_AREA_FRAC:.0%} 以上)"
        if reason is None:
            # 画面の端で切れた的: 端に沿った輪郭は外周ではないので、楕円の当てはめに使わない
            p = c[:, 0, :]
            inner = ((p[:, 0] >= EDGE_PX) & (p[:, 0] < W - EDGE_PX)
                     & (p[:, 1] >= EDGE_PX) & (p[:, 1] < H - EDGE_PX))
            cut = not inner.all()
            if inner.sum() < 20:
                reason = "画面の端で切れすぎている"
        if reason is None:
            ell = cv2.fitEllipse(c[inner] if cut else c)
            (cx, cy), (w, h), ang = ell
            lo, hi = min(w, h), max(w, h)
            aspect = hi / lo if lo > 0 else float("inf")
            if not (0 <= cx < W and 0 <= cy < H):
                aspect = float("inf")  # 中心が画面の外の的は読めない
            # 輪郭が楕円にどれだけ一致するか。切れた的は、楕円の画面に写る部分の面積と比べる
            ell_area = np.pi * w * h / 4
            if cut and lo > 0 and np.isfinite(aspect):
                m = np.zeros((H, W), np.uint8)
                cv2.ellipse(m, ell, 1, -1)
                ell_area = float(m.sum())
            ratio = area / ell_area if ell_area > 0 else 0.0
            on_ell = 0.0
            if np.isfinite(aspect) and lo > 0:
                on_ell = on_ellipse(ell, p[inner], W, H)
            if info is not None:
                info.update(aspect=aspect, ratio=ratio, cut=cut, on_ell=on_ell)
            if aspect > MAX_ASPECT:
                reason = f"細長い(縦横比 > MAX_ASPECT={MAX_ASPECT})、または中心が画面の外"
            elif not FIT_RATIO_MIN < ratio < FIT_RATIO_MAX:
                reason = f"楕円の形でない(一致度が {FIT_RATIO_MIN}〜{FIT_RATIO_MAX} の外)"
            elif on_ell < FULL_MIN_COVER:
                reason = f"楕円の形でない(輪郭が楕円に沿っている割合 {on_ell:.2f} < FULL_MIN_COVER={FULL_MIN_COVER})"
            shape_ng = reason is not None
        part = None
        if PARTIAL and reason is not None and shape_ng:
            # 全体が楕円でないとき: 一部が隠れた扇形の的として調べる
            why, arc = None, fit_arc(p[inner], W, H)
            if arc is None:
                why = "弧が見つからない"
            else:
                a_ell, cover, bins, arc_pts = arc
                (acx, acy), (aw, ah), _ = a_ell
                turn = arc_turn(a_ell, bins)
                if info is not None:
                    info.update(cover=cover, turn=turn)
                if min(cover, turn) < ARC_MIN_COVER:
                    why = (f"弧が短い(一周の {cover:.0%}、向きの変化 {turn:.0%}。"
                           f"どちらかが ARC_MIN_COVER={ARC_MIN_COVER} 未満)")
                elif not (0 <= acx < W and 0 <= acy < H) or max(aw, ah) > MAX_ASPECT * min(aw, ah):
                    why = "細長い、または中心が画面の外"
                elif np.pi * aw * ah / 4 * cover < area_min:
                    why = f"見えている扇が小さい(面積 < {area_min:.0f})"
                else:
                    fill, a_margin, white_pts = check_arc(a_ell, bins, wm, mask)
                    if info is not None:
                        info["fill"] = fill
                    if fill < FILL_MIN:
                        why = f"扇の内側が埋まっていない({fill:.2f} < FILL_MIN={FILL_MIN})"
            if why is None:
                reason, ell, ratio = None, a_ell, 1.0
                circ = fit_circle(arc_pts)
                alts = [] if circ is None or not (0 <= circ[0][0] < W and 0 <= circ[0][1] < H) else [circ]
                part = {"contour": c, "cover": cover, "margin": a_margin, "white_pts": white_pts,
                        "alts": alts}
                if info is not None:
                    info["partial"] = True
            else:
                reason += f"。扇形としても読めない: {why}"
        if reason is None:
            # 外側の白い余白の確認(扇形の的は、見えている弧の外側だけで調べる)
            if part is not None:
                frac = part["margin"]
            else:
                m_out = np.zeros((H, W), np.uint8)
                m_in = np.zeros((H, W), np.uint8)
                cv2.ellipse(m_out, ((cx, cy), (w * MARGIN_OUT, h * MARGIN_OUT), ang), 1, -1)
                cv2.ellipse(m_in, ((cx, cy), (w * MARGIN_IN, h * MARGIN_IN), ang), 1, -1)
                ann = (m_out > 0) & (m_in == 0)
                frac = float(wm[ann].mean()) if ann.sum() >= 50 else 0.0
            if info is not None:
                info["margin"] = frac
            if frac < MARGIN_MIN_FRAC:
                reason = f"外側が白くない(白の割合 < MARGIN_MIN_FRAC={MARGIN_MIN_FRAC})"
        if reason is None:
            # 全体が見えている的を優先する(扇形の的の score は必ず 0 未満、全体の的は 0.35 以上)
            score = frac - abs(ratio - 1) if part is None else (frac + part["cover"]) / 2 - 1
            if info is not None:
                info["score"] = score
            if best is None or score > best[0]:
                if part is None:
                    white = np.median(rgb[ann & (wm > 0)], axis=0)
                else:
                    white = np.median(pick(rgb, *part["white_pts"])[0], axis=0)
                    part["wm"] = wm
                best = (score, ell, white, part)
        if info is not None:
            info["reason"] = reason
            debug.append(info)
    return None if best is None else best[1:]


# ---------------- 4. 放射状サンプリング ----------------
_PHI = np.linspace(0, 2 * np.pi, N_RAYS, endpoint=False)
_S = (np.arange(N_RINGS)[:, None] + np.array(RING_FRACS)[None, :]) / N_RINGS  # (リング, 位置)


def sample_points(ell, dx=0.0, dy=0.0, scale=1.0):
    """各リングのサンプル点 (N_RINGS, 点数, 2)。
    的の平面上で等間隔な方向(パラメトリック角)に、リング幅の各位置を並べる。"""
    (cx, cy), (w, h), ang = ell
    X, Y = ell_xy(((cx + dx, cy + dy), (w * scale, h * scale), ang),
                  _S[:, :, None], _PHI[None, None, :])  # (リング, 位置, 方向)
    return np.stack([X.reshape(N_RINGS, -1), Y.reshape(N_RINGS, -1)], axis=-1)


def visible_part(ell, part):
    """扇形の的で、使ってよい場所: (的の部分の画像, 方向ごとに使ってよいか)。
    的の部分 = 的の輪郭の内側で白でないところ(隠している白い物の上の点は使わない)。
    方向は、外周のすぐ外側が白くない向き(的を隠している物がある向き)を使わない。
    外側が画面の外の向きは使う(画面の端で切れた的と同じ扱い)"""
    wm = part["wm"]
    solid = np.zeros(wm.shape, np.uint8)
    cv2.drawContours(solid, [part["contour"]], -1, 1, -1)
    solid &= 1 - wm
    r_out = np.linspace(MARGIN_IN, MARGIN_OUT, 4)[:, None]
    val, on = pick(wm, *ell_xy(ell, r_out, _PHI[None, :]))
    n_on = on.sum(0)
    white = (val * on).sum(0) / np.maximum(n_on, 1)
    return solid, (n_on < 2) | (white >= 0.5)


def read_lab(lab_img, pts, use=None):
    """サンプル点の色 (N_RINGS, 点数, 3) と、点を使ってよいか (N_RINGS, 点数)。
    画面の外の点は端の色が入るので使わない。
    use(扇形の的のとき、visible_part() の結果)があれば、的の部分にあって隠れていない方向の点だけを使う"""
    val, vis = pick(lab_img, pts[..., 0], pts[..., 1])
    if use is not None:
        solid, ray_ok = use
        vis &= pick(solid, pts[..., 0], pts[..., 1])[0] > 0
        vis &= np.tile(ray_ok, len(RING_FRACS))[None, :]  # 点の並びは (位置, 方向)
    return val, vis


def spread(samples, vis):
    """リング内の色のばらつき(小さいほど位置が合っている)。画面の中の点だけで計算する"""
    if vis.all():
        med = np.median(samples, axis=1, keepdims=True)
        return float(np.abs(samples - med).sum(-1).mean())
    # 的が画面の端で切れている・扇形のとき: リングごとに使える点だけの中央値(まとめて計算する)
    n = vis.sum(1)
    if not n.any():
        return float("inf")
    srt = np.sort(np.where(vis[..., None], samples, np.inf), axis=1)
    lo = np.maximum((n - 1) // 2, 0)[:, None, None].repeat(samples.shape[2], 2)
    hi = np.maximum(n // 2, 0)[:, None, None].repeat(samples.shape[2], 2)
    med = (np.take_along_axis(srt, lo, 1) + np.take_along_axis(srt, hi, 1)) / 2
    dev = np.where(vis, np.abs(samples - np.where(np.isfinite(med), med, 0)).sum(-1), 0.0)
    return float(dev.sum() / n.sum())


# ---------------- 5. 中心・大きさの微調整 ----------------
def fit_position(lab, ell, use, refine=True):
    """中心・大きさを少しずつずらし、リング内の色のばらつきが最小になる位置を探す。
    (ばらつき, (dx, dy, 大きさの倍率)) を返す"""
    best = (0.0, 0.0, 1.0)
    best_cost = spread(*read_lab(lab, sample_points(ell), use))
    if refine:
        (cx, cy), (w, h), ang = ell
        step = max(1.0, 0.02 * max(w, h))
        for sc in (1.0, 0.97, 1.03):
            for dy in (-2 * step, -step, 0, step, 2 * step):
                for dx in (-2 * step, -step, 0, step, 2 * step):
                    cost = spread(*read_lab(lab, sample_points(ell, dx, dy, sc), use))
                    if cost < best_cost - 1e-6:
                        best_cost, best = cost, (dx, dy, sc)
    return best_cost, best


# ---------------- 全体の解析 ----------------
def analyze(rgb, refine=REFINE, debug=None):
    """的を探してリングの色を読む。的がなければ None。
    debug にリストを渡すと、的の候補ごとの値を入れる(ring_tune.py 用)。"""
    found = find_target(rgb, debug)
    if found is None:
        return None
    ell, white, part = found

    # 3. 白基準補正(明るさとホワイトバランス)
    gain = WHITE_REF / np.maximum(white.astype(np.float32), 1.0)
    norm = np.clip(rgb.astype(np.float32) * gain, 0, 255).astype(np.uint8)
    lab = cv2.blur(cv2.cvtColor(norm, cv2.COLOR_RGB2LAB), (3, 3)).astype(np.float32)

    # 5. 中心・大きさの微調整。扇形の的は、当てはめた楕円と円のうち、リング内の色がよくそろう方を使う
    #    (扇形の的は、見えている部分だけ読む)
    #    (計算を軽くするため、ずらさずに読んで色がよくそろった方だけ微調整する)
    use = None
    if part is not None:
        cands = [(e, visible_part(e, part)) for e in [ell] + part["alts"]]
        ell, use = min(cands, key=lambda c: spread(*read_lab(lab, sample_points(c[0]), c[1])))
    best_cost, (dx, dy, sc) = fit_position(lab, ell, use, refine)
    pts = sample_points(ell, dx, dy, sc)
    samples, vis = read_lab(lab, pts, use)

    # 6. 判定: 各サンプルを最寄りの基準色に分類し、リングごとに多数決
    #    (画面の外の点・隠れた点は数えない。使える点が MIN_VISIBLE 未満のリングは unknown)
    d = np.linalg.norm((samples[:, :, None, :] - PAL_LAB[None, None, :, :]) * _LAB_W, axis=-1)
    idx = d.argmin(-1)
    unk = (d.min(-1) > UNKNOWN_DIST) | ~vis
    n_pts = idx.shape[1]
    colors, confs = [], []
    for k in range(N_RINGS):
        votes = np.bincount(idx[k][~unk[k]], minlength=len(NAMES))
        n_vis = int(vis[k].sum())
        conf = votes.max() / n_vis if n_vis >= MIN_VISIBLE * n_pts else 0.0
        colors.append(NAMES[int(votes.argmax())] if conf >= MIN_CONF else "unknown")
        confs.append(round(float(conf), 2))
    total, code = ring_code(colors)
    # 調整用(ring_tune.py): リングごとの補正後の色(RGB の中央値)と、一番近い基準色までの距離(中央値)
    rgb_s = read_lab(norm, pts)[0]
    dmin = d.min(-1)
    ring_rgb = np.array([np.median(rgb_s[k][vis[k]], axis=0) if vis[k].any() else np.zeros(3)
                         for k in range(N_RINGS)])
    dist = np.array([np.median(dmin[k][vis[k]]) if vis[k].any() else np.inf
                     for k in range(N_RINGS)])
    unknown_frac = np.array([unk[k][vis[k]].mean() if vis[k].any() else 1.0
                             for k in range(N_RINGS)])
    return dict(colors=colors, conf=confs, total=total, code=code,
                pts=pts, idx=idx, unk=unk, vis=vis, ellipse=ell, shift=(dx, dy, sc),
                white=white, spread=best_cost, ring_rgb=ring_rgb, dist=dist,
                unknown_frac=unknown_frac,
                cover=1.0 if part is None else part["cover"])  # 外周の見えている割合(扇形の的は 1 未満)


def is_ring(res):
    """analyze() の結果がリング(多重円)らしいか。main.py は、リングらしいフレームでは文字を読まない
    (リングを文字と見間違えないように)。
    リング内の色のばらつきが RING_MAX_SPREAD 以下で、しかも
    送信できる結果(h/s/u)が出たとき、または RING_MIN_KNOWN 本以上の色が読めて2色以上あるとき。
    黒一色の塊(黒い物や文字を的と見間違えたもの)や、色がまだらな物はリングとみなさない。"""
    if res is None or res["spread"] > RING_MAX_SPREAD:
        return False
    known = [c for c in res["colors"] if c in COLOR_VALUE]
    if res["cover"] < 1 and len(set(known)) < 2:
        return False  # 扇形の的は、一色の物(黄色い物 = 総和 0 など)を的と見間違えないよう2色以上を条件にする
    if res["code"] is not None:
        return True
    return len(known) >= RING_MIN_KNOWN and len(set(known)) >= 2


# 文字の検出を捨てる範囲(main.py): 的とみなす条件と、的の外周の何倍までを的の範囲とするか
# 黒い文字(Φ など)は白い紙の上で的と同じ形に見つかることがあるので、黒以外の色のリングが
# TARGET_MIN_COLORS 本以上読めたときだけ「的」とみなす(本物の文字を捨てないように)
TARGET_MIN_COLORS = 2
TARGET_MARGIN = 1.1


def is_target(res):
    """analyze() の結果が、色の付いた的らしいか(黒以外の色のリングが TARGET_MIN_COLORS 本以上)。
    is_ring() より緩い条件で、的の一部しか読めないときも含む"""
    if res is None:
        return False
    colored = [c for c in res["colors"] if c in COLOR_VALUE and c != "black"]
    return len(colored) >= TARGET_MIN_COLORS


def in_target(res, x, y):
    """点 (x, y) が的の範囲(外周の TARGET_MARGIN 倍の楕円)の中にあるか"""
    (cx, cy), (w, h), ang = res["ellipse"]
    dx, dy, sc = res["shift"]
    a, b = w / 2 * sc * TARGET_MARGIN, h / 2 * sc * TARGET_MARGIN
    t = np.deg2rad(ang)
    px, py = x - (cx + dx), y - (cy + dy)
    u = np.cos(t) * px + np.sin(t) * py    # 楕円の軸に合わせて回す
    v = -np.sin(t) * px + np.cos(t) * py
    return (u / a) ** 2 + (v / b) ** 2 <= 1.0


def result_text(res):
    """表示用: 色の並び・総和・送信する文字"""
    total = "?" if res["total"] is None else res["total"]
    code = res["code"] or "-"
    return f"{'-'.join(x[:3] for x in res['colors'])}  sum={total}  send={code}"


def put_text(img, text, org, color, scale=0.6):
    """文字の後ろを黒く塗ってから書く(確認用の描画)。
    太い黒文字に細い文字を重ねる縁取りは、OpenCV 5(ラズパイ)では太さで文字の幅が変わってずれるため"""
    (w, h), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x, y = org
    cv2.rectangle(img, (x - 2, y - h - 3), (x + w + 2, y + base + 1), (0, 0, 0), -1)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def draw(bgr, res):
    """確認用の描画(BGR画像に直接描く)"""
    (cx, cy), (w, h), ang = res["ellipse"]
    dx, dy, sc = res["shift"]
    c = (cx + dx, cy + dy)
    for k in range(1, N_RINGS + 1):
        s = k / N_RINGS * sc
        cv2.ellipse(bgr, (c, (w * s, h * s), ang), (255, 0, 255), 1)
    for k in range(N_RINGS):
        for p, i, u, v in zip(res["pts"][k], res["idx"][k], res["unk"][k], res["vis"][k]):
            if not v:  # 画面の外・隠れた点は描かない
                continue
            col = (128, 128, 128) if u else DRAW_BGR[NAMES[i]]
            cv2.circle(bgr, (int(round(p[0])), int(round(p[1]))), 2, (255, 255, 255), -1)
            cv2.circle(bgr, (int(round(p[0])), int(round(p[1]))), 1, col, -1)
    cv2.circle(bgr, (int(c[0]), int(c[1])), 3, (255, 0, 255), -1)
    put_text(bgr, result_text(res), (8, 24), (0, 255, 255))
