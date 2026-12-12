"""
文字(Ω Φ Ψ)の認識 ― YOLOv8n
(functions/letter_recognition/yolov8n_test3_10_09_firstmodel/main.py の検出部分を取り出したもの)
"""
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

# 学習済みモデル(functions/letter_recognition のものをそのまま使う)
MODEL_PATH = (Path(__file__).resolve().parent.parent
              / "functions" / "letter_recognition" / "yolov8n_test3_10_09_firstmodel" / "yolov8n.pt")
CONF_THRESHOLD = 0.75  # 信頼度の閾値
# YOLO に渡す画像の大きさ(長い辺のピクセル数。32 の倍数)。カメラの画像(640x480)をこの大きさに縮めて認識する。
# 小さいほど計算が軽く、電力も減るが、遠くの小さい文字を見落としやすくなる。
# 320 だと 640 の約 1/3 の時間で済む(2026-12 実測: 2コアで 73ms と 242ms)。
# モデルは 640 で学習したので、見落としが多ければ 416 や 480、元に戻すなら 640 にする
# (2026-12 に電源が弱かった間は 256 にしていた)
IMGSZ = 320

# 色の多い検出は文字ではないとして捨てる(リングの的を Φ などと見間違えないように)。
# 文字は白い紙に黒で印刷されているので、枠の中に鮮やかな色はほとんどない。的は赤・緑・青・黄のリングがある。
# 枠の中で、色の濃さ(Lab の a,b の中心からの距離)が COLOR_CHROMA_MIN より大きい画素の割合が
# MAX_COLOR_FRAC を超えたら捨てる。
# 2026-12 の画像で: 文字(逆さま・端で切れたものも)0%、的(全体・一部)50〜70%、的を Φ と見間違えた枠 50%
COLOR_CHROMA_MIN = 30
MAX_COLOR_FRAC = 0.15

# クラス名 → 送信する文字。ここにないクラス("False" など)は送らない
CLASS_TO_CODE = {
    "omega": "o",  # Ω
    "phi": "p",    # Φ
    "psi": "y",    # Ψ
}


class LetterRecognizer:
    def __init__(self, model_path=MODEL_PATH, conf=CONF_THRESHOLD, imgsz=IMGSZ):
        self.model = YOLO(str(model_path))
        self.conf = conf
        self.imgsz = imgsz
        self.rejected = []  # 直前の analyze() で捨てた検出 (クラス名, 信頼度, 理由)

    def warmup(self, shape=(480, 640, 3)):
        """黒い画像で1回認識しておく。最初の1回は準備のため重いので、
        カメラを動かす前に済ませて、電力のピークが重ならないようにする"""
        self.model(np.zeros(shape, np.uint8), conf=self.conf, imgsz=self.imgsz, verbose=False)

    def analyze(self, bgr, ignore=None):
        """BGR画像から文字を検出する。
        返り値: (送信する文字 or None, クラス名 or None, 信頼度, YOLOの結果)
        送信対象の検出が複数あるときは、信頼度が最も高いものを採用する。
        枠の中に色が多い検出(color_fraction が MAX_COLOR_FRAC を超える)は使わない。
        ignore に関数 (検出枠の中心 x, y) -> bool を渡すと、True になった検出も使わない
        (main.py が、リングの的の上の検出を捨てるのに使う)。
        捨てた検出は self.rejected に (クラス名, 信頼度, 理由) で入れる(ログ用)。"""
        result = self.model(bgr, conf=self.conf, imgsz=self.imgsz, verbose=False)[0]
        best = (None, None, 0.0)
        self.rejected = []
        for cls, conf, box in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist(),
                                  result.boxes.xyxy.tolist()):
            name = result.names[int(cls)]
            code = CLASS_TO_CODE.get(name)
            if code is None:
                continue
            frac = color_fraction(bgr, box)
            if frac > MAX_COLOR_FRAC:
                self.rejected.append((name, conf, f"色が多い {frac * 100:.0f}%"))
                continue
            x1, y1, x2, y2 = box
            if ignore is not None and ignore((x1 + x2) / 2, (y1 + y2) / 2):
                self.rejected.append((name, conf, "的の上"))
                continue
            if conf > best[2]:
                best = (code, name, conf)
        return (*best, result)


def color_fraction(bgr, box):
    """枠 (x1, y1, x2, y2) の中で、鮮やかな色(色の濃さ > COLOR_CHROMA_MIN)の画素の割合"""
    h, w = bgr.shape[:2]
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    crop = bgr[max(y1, 0):min(y2, h), max(x1, 0):min(x2, w)]
    if crop.size == 0:
        return 0.0
    crop = crop[::2, ::2]  # 間引いて計算を軽くする
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.int16)
    chroma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    return float((chroma > COLOR_CHROMA_MIN).mean())
