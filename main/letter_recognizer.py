"""
文字(Ω Φ Ψ)の認識 ― YOLOv8n
(functions/letter_recognition/yolov8n_test3_10_09_firstmodel/main.py の検出部分を取り出したもの)
"""
from pathlib import Path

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
# 2026-12: 電源が弱いため、さらに 256 に下げた(カメラの画像も 320x240 にしたので、それより大きくしても意味がない)
IMGSZ = 256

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

    def warmup(self, shape=(480, 640, 3)):
        """黒い画像で1回認識しておく。最初の1回は準備のため重いので、
        カメラを動かす前に済ませて、電力のピークが重ならないようにする"""
        self.model(np.zeros(shape, np.uint8), conf=self.conf, imgsz=self.imgsz, verbose=False)

    def analyze(self, bgr):
        """BGR画像から文字を検出する。
        返り値: (送信する文字 or None, クラス名 or None, 信頼度, YOLOの結果)
        送信対象の検出が複数あるときは、信頼度が最も高いものを採用する。"""
        result = self.model(bgr, conf=self.conf, imgsz=self.imgsz, verbose=False)[0]
        best = (None, None, 0.0)
        for cls, conf in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist()):
            name = result.names[int(cls)]
            code = CLASS_TO_CODE.get(name)
            if code is not None and conf > best[2]:
                best = (code, name, conf)
        return (*best, result)
