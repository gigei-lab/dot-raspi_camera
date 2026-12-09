import logging
from logging import getLogger

from ultralytics import YOLO
from ultralytics.engine.results import Results

import util


logger = getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# YOLOモデル
model = YOLO("yolov8n.pt")

# カメラ
camera = util.get_cam()


try:
    while True:

        # カメラから画像を取得
        frame = util.shot(camera)

        # YOLOで物体検出
        results: list[Results] = model(
            frame,
            verbose=False
        )

        # 検出結果を簡略化
        summary = util.simplify_summary(
            results[0].summary()
        )

        if summary:
            logger.info(summary)

except KeyboardInterrupt:
    logger.warning("Exiting...")

finally:
    camera.stop()
    logger.warning("Camera stopped")