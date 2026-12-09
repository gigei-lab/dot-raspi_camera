import logging
import threading
import time
from logging import getLogger

import cv2
from flask import Flask, Response
from ultralytics import YOLO
from ultralytics.engine.results import Results

import util


logger = getLogger(__name__)
logging.basicConfig(level=logging.INFO)

CONF_THRESHOLD = 0.75  # 信頼度の閾値
PORT = 5000           # 配信ポート

# YOLOモデル
model = YOLO("yolov8n.pt")

# カメラ
camera = util.get_cam()

# 配信用の最新フレーム(JPEGバイト列)
latest_jpeg: bytes | None = None
lock = threading.Lock()


# ---------- ブラウザ配信用のWebサーバー ----------
app = Flask(__name__)
logging.getLogger("werkzeug").setLevel(logging.WARNING)  # アクセスログを抑える


@app.route("/")
def index():
    return '<img src="/stream" style="max-width:100%">'


def generate():
    """最新フレームをMJPEG形式で流し続ける。"""
    while True:
        with lock:
            jpeg = latest_jpeg

        if jpeg is not None:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            )
        time.sleep(0.01)


@app.route("/stream")
def stream():
    return Response(
        generate(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


# Webサーバーを別スレッドで起動
threading.Thread(
    target=lambda: app.run(host="0.0.0.0", port=PORT, threaded=True),
    daemon=True
).start()
logger.info(f"Stream: http://localhost:{PORT}")


# ---------- 検出ループ ----------
try:
    while True:

        # カメラから画像を取得
        frame = util.shot(camera)

        # YOLOで物体検出
        results: list[Results] = model(
            frame,
            conf=CONF_THRESHOLD,
            verbose=False
        )

        # 検出結果を簡略化してログ出力
        summary = util.simplify_summary(
            results[0].summary()
        )
        if summary:
            logger.info(summary)

        # 検出枠を描いた画像をJPEGにして、配信用に保存
        annotated = results[0].plot()
        ok, buffer = cv2.imencode(".jpg", annotated)
        if ok:
            with lock:
                latest_jpeg = buffer.tobytes()

except KeyboardInterrupt:
    logger.warning("Exiting...")

finally:
    camera.stop()
    logger.warning("Camera stopped")