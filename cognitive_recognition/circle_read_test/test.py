#!/usr/bin/env python3
"""
多重円(5リング・各1cm・最大半径5cm)の色認識 ― 放射状サンプリング方式

処理の流れ
  1. 的の検出: 「白」ではない塊を楕円で近似し、外側に白い余白があるものを的とする
               (周囲に黒など他の色があっても、白い余白で的を区別する)
  2. 仮の中心: 楕円の中心を仮の中心とする
  3. 白基準補正: 的の外側の白い余白の色を使い、明るさ・ホワイトバランスを補正
  4. 放射状サンプリング: 仮の中心から N_RAYS 方向へ、「的の平面上で等間隔の角度」
               (= 傾いた楕円ではパラメトリック角が等間隔)で線を引き、
               各リングの内側(幅の30/50/70%位置)の色を読む
  5. 中心の微調整: 中心・大きさを少しずらし、各リング内の色のばらつきが
               最小になる位置を採用
  6. 判定: リングごとに、全サンプルの多数決で色を決定(信頼度も出力)

使い方
  カメラ(画面あり)   : python3 ring_recognizer.py
  カメラ(画面なし)   : python3 ring_recognizer.py --nogui
  静止画で試す        : python3 ring_recognizer.py --image test.png --save result.png
"""
import argparse
import sys
import time

import cv2
import numpy as np

# ---------------- 設定 ----------------
N_RINGS = 5
N_RAYS = 24                  # サンプリングする方向の数(的の平面上で 360/N_RAYS 度間隔)
RING_FRACS = (0.3, 0.5, 0.7)  # リング幅のどの位置で読むか(0=内側の縁, 1=外側の縁)
UNKNOWN_DIST = 45            # 基準色との距離(Lab)がこれ以上なら「不明」サンプル
MIN_CONF = 0.5               # リングの多数決の割合がこれ未満なら unknown
REFINE = True                # 中心・大きさの微調整を行う

# 白(余白)の判定: Labの明るさとクロマ(彩度)
WHITE_L_MIN = 110
WHITE_CHROMA_MAX = 18
WHITE_REF = 240              # 白基準補正後の白の値
# 的の外側の白い余白を調べる範囲(外周の何倍〜何倍か)
MARGIN_IN, MARGIN_OUT = 1.04, 1.15
MARGIN_MIN_FRAC = 0.5        # この範囲の何割以上が白なら「的」とみなすか
MIN_AREA = 1500              # 的とみなす最小面積[px]
MAX_ASPECT = 3.0             # 楕円の長軸/短軸の上限(傾きの限界)

# 基準色(RGB)。実物を撮影して値を合わせてください(白基準補正後の色)
PALETTE = {
    "green": (40, 150, 70),
    "red": (200, 40, 40),
    "black": (25, 25, 25),
    "yellow": (230, 210, 50),
    "cyan": (100, 200, 230),  # 水色
}
NAMES = list(PALETTE)
PAL_LAB = cv2.cvtColor(np.array([[PALETTE[n] for n in NAMES]], np.uint8),
                       cv2.COLOR_RGB2LAB)[0].astype(np.float32)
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
def white_mask(rgb):
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (3, 3), 0),
                       cv2.COLOR_RGB2LAB).astype(np.int16)
    chroma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    return ((lab[..., 0] > WHITE_L_MIN) & (chroma < WHITE_CHROMA_MAX)).astype(np.uint8)


def find_target(rgb):
    """的の外周楕円と、周囲の白の代表色を返す。見つからなければ None。"""
    H, W = rgb.shape[:2]
    wm = white_mask(rgb)
    mask = cv2.morphologyEx((1 - wm) * 255, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)

    best = None
    for c in contours:
        area = cv2.contourArea(c)
        if len(c) < 20 or area < MIN_AREA or area > 0.8 * H * W:
            continue
        ell = cv2.fitEllipse(c)
        (cx, cy), (w, h), ang = ell
        lo, hi = min(w, h), max(w, h)
        if lo <= 0 or hi / lo > MAX_ASPECT:
            continue
        ratio = area / (np.pi * w * h / 4)  # 輪郭が楕円にどれだけ一致するか
        if not 0.85 < ratio < 1.15:
            continue
        # 外側の白い余白の確認
        m_out = np.zeros((H, W), np.uint8)
        m_in = np.zeros((H, W), np.uint8)
        cv2.ellipse(m_out, ((cx, cy), (w * MARGIN_OUT, h * MARGIN_OUT), ang), 1, -1)
        cv2.ellipse(m_in, ((cx, cy), (w * MARGIN_IN, h * MARGIN_IN), ang), 1, -1)
        ann = (m_out > 0) & (m_in == 0)
        if ann.sum() < 50:
            continue
        frac = float(wm[ann].mean())
        if frac < MARGIN_MIN_FRAC:
            continue
        score = frac - abs(ratio - 1)
        if best is None or score > best[0]:
            white = np.median(rgb[ann & (wm > 0)], axis=0)
            best = (score, ell, white)
    return None if best is None else (best[1], best[2])


# ---------------- 4. 放射状サンプリング ----------------
_PHI = np.linspace(0, 2 * np.pi, N_RAYS, endpoint=False)
_S = (np.arange(N_RINGS)[:, None] + np.array(RING_FRACS)[None, :]) / N_RINGS  # (リング, 位置)


def sample_points(ell, dx=0.0, dy=0.0, scale=1.0):
    """各リングのサンプル点 (N_RINGS, 点数, 2)。
    的の平面上で等間隔な方向(パラメトリック角)に、リング幅の各位置を並べる。"""
    (cx, cy), (w, h), ang = ell
    a, b = w / 2 * scale, h / 2 * scale
    t = np.deg2rad(ang)
    xl = a * _S[:, :, None] * np.cos(_PHI)[None, None, :]
    yl = b * _S[:, :, None] * np.sin(_PHI)[None, None, :]
    X = cx + dx + np.cos(t) * xl - np.sin(t) * yl
    Y = cy + dy + np.sin(t) * xl + np.cos(t) * yl
    return np.stack([X.reshape(N_RINGS, -1), Y.reshape(N_RINGS, -1)], axis=-1)


def read_lab(lab_img, pts):
    H, W = lab_img.shape[:2]
    xs = np.clip(np.rint(pts[..., 0]).astype(int), 0, W - 1)
    ys = np.clip(np.rint(pts[..., 1]).astype(int), 0, H - 1)
    return lab_img[ys, xs]  # (N_RINGS, 点数, 3)


def spread(samples):
    """リング内の色のばらつき(小さいほど位置が合っている)"""
    med = np.median(samples, axis=1, keepdims=True)
    return float(np.abs(samples - med).sum(-1).mean())


# ---------------- 全体の解析 ----------------
def analyze(rgb, refine=REFINE):
    found = find_target(rgb)
    if found is None:
        return None
    ell, white = found

    # 3. 白基準補正(明るさとホワイトバランス)
    gain = WHITE_REF / np.maximum(white.astype(np.float32), 1.0)
    norm = np.clip(rgb.astype(np.float32) * gain, 0, 255).astype(np.uint8)
    lab = cv2.blur(cv2.cvtColor(norm, cv2.COLOR_RGB2LAB), (3, 3)).astype(np.float32)

    # 5. 中心・大きさの微調整
    best = (0.0, 0.0, 1.0)
    if refine:
        (cx, cy), (w, h), ang = ell
        step = max(1.0, 0.02 * max(w, h))
        best_cost = spread(read_lab(lab, sample_points(ell)))
        for sc in (1.0, 0.97, 1.03):
            for dy in (-2 * step, -step, 0, step, 2 * step):
                for dx in (-2 * step, -step, 0, step, 2 * step):
                    cost = spread(read_lab(lab, sample_points(ell, dx, dy, sc)))
                    if cost < best_cost - 1e-6:
                        best_cost, best = cost, (dx, dy, sc)
    dx, dy, sc = best
    pts = sample_points(ell, dx, dy, sc)
    samples = read_lab(lab, pts)

    # 6. 判定: 各サンプルを最寄りの基準色に分類し、リングごとに多数決
    d = np.linalg.norm(samples[:, :, None, :] - PAL_LAB[None, None, :, :], axis=-1)
    idx = d.argmin(-1)
    unk = d.min(-1) > UNKNOWN_DIST
    colors, confs = [], []
    for k in range(N_RINGS):
        votes = np.bincount(idx[k][~unk[k]], minlength=len(NAMES))
        conf = votes.max() / idx.shape[1]
        colors.append(NAMES[int(votes.argmax())] if conf >= MIN_CONF else "unknown")
        confs.append(round(float(conf), 2))
    total, code = ring_code(colors)
    return dict(colors=colors, conf=confs, total=total, code=code,
                pts=pts, idx=idx, unk=unk, ellipse=ell, shift=(dx, dy, sc))


def result_text(res):
    """表示用: 色の並び・総和・送信する文字"""
    total = "?" if res["total"] is None else res["total"]
    code = res["code"] or "-"
    return f"{'-'.join(x[:3] for x in res['colors'])}  sum={total}  send={code}"


def draw(bgr, res):
    """確認用の描画(BGR画像に直接描く)"""
    (cx, cy), (w, h), ang = res["ellipse"]
    dx, dy, sc = res["shift"]
    c = (cx + dx, cy + dy)
    for k in range(1, N_RINGS + 1):
        s = k / N_RINGS * sc
        cv2.ellipse(bgr, (c, (w * s, h * s), ang), (255, 0, 255), 1)
    for k in range(N_RINGS):
        for p, i, u in zip(res["pts"][k], res["idx"][k], res["unk"][k]):
            col = (128, 128, 128) if u else DRAW_BGR[NAMES[i]]
            cv2.circle(bgr, (int(round(p[0])), int(round(p[1]))), 2, (255, 255, 255), -1)
            cv2.circle(bgr, (int(round(p[0])), int(round(p[1]))), 1, col, -1)
    cv2.circle(bgr, (int(c[0]), int(c[1])), 3, (255, 0, 255), -1)
    text = result_text(res)
    cv2.putText(bgr, text, (8, 24),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(bgr, text, (8, 24),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1, cv2.LINE_AA)


# ---------------- 実行部 ----------------
def run_image(path, save):
    bgr = cv2.imread(path)
    if bgr is None:
        sys.exit(f"画像を読めません: {path}")
    res = analyze(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    if res is None:
        print("的が見つかりません")
    else:
        print(res["colors"], "信頼度", res["conf"],
              "総和", res["total"], "送信", res["code"])
        draw(bgr, res)
    if save:
        cv2.imwrite(save, bgr)
        print("保存しました:", save)


def run_camera(gui):
    from picamera2 import Picamera2  # カメラ使用時のみ読み込む
    picam2 = Picamera2()
    picam2.configure(picam2.create_preview_configuration(
        main={"format": "RGB888", "size": (640, 480)}))
    picam2.start()
    time.sleep(2)  # 自動露出・WBを落ち着かせる
    picam2.set_controls({"AeEnable": False, "AwbEnable": False})
    print("開始しました。ESC または Ctrl+C で終了します")
    n = 0
    try:
        while True:
            bgr = picam2.capture_array()  # "RGB888" の実際のメモリ並びは BGR
            res = analyze(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            if res is not None:
                print(res["colors"], res["conf"],
                      "総和", res["total"], "送信", res["code"])
                draw(bgr, res)
            elif n % 30 == 0:
                print("的が見つかりません")
            if gui:
                cv2.imshow("rings", bgr)
                if (cv2.waitKey(1) & 0xFF) == 27:
                    break
            else:
                if n % 30 == 0:
                    cv2.imwrite("last.jpg", bgr)  # 確認用
                time.sleep(0.03)
            n += 1
    except KeyboardInterrupt:
        pass
    finally:
        picam2.stop()
        cv2.destroyAllWindows()
        print("終了しました")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", help="静止画で試す(カメラを使わない)")
    ap.add_argument("--save", help="--image の結果画像の保存先")
    ap.add_argument("--nogui", action="store_true", help="画面表示なし(last.jpgを保存)")
    a = ap.parse_args()
    if a.image:
        run_image(a.image, a.save)
    else:
        run_camera(gui=not a.nogui)