"""
文字(Ω Φ Ψ)の認識 ― YOLOv8n
(functions/letter_recognition/yolov8n_test3_10_09_firstmodel/main.py の検出部分を取り出したもの)
"""
from pathlib import Path

from ultralytics import YOLO

# 学習済みモデル(functions/letter_recognition のものをそのまま使う)
MODEL_PATH = (Path(__file__).resolve().parent.parent
              / "functions" / "letter_recognition" / "yolov8n_test3_10_09_firstmodel" / "yolov8n.pt")
CONF_THRESHOLD = 0.75  # 信頼度の閾値

# クラス名 → 送信する文字。ここにないクラス("False" など)は送らない
CLASS_TO_CODE = {
    "omega": "o",  # Ω
    "phi": "p",    # Φ
    "psi": "y",    # Ψ
}


class LetterRecognizer:
    def __init__(self, model_path=MODEL_PATH, conf=CONF_THRESHOLD):
        self.model = YOLO(str(model_path))
        self.conf = conf

    def analyze(self, bgr):
        """BGR画像から文字を検出する。
        返り値: (送信する文字 or None, クラス名 or None, 信頼度, YOLOの結果)
        送信対象の検出が複数あるときは、信頼度が最も高いものを採用する。"""
        result = self.model(bgr, conf=self.conf, verbose=False)[0]
        best = (None, None, 0.0)
        for cls, conf in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist()):
            name = result.names[int(cls)]
            code = CLASS_TO_CODE.get(name)
            if code is not None and conf > best[2]:
                best = (code, name, conf)
        return (*best, result)
