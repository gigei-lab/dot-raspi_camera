"""
リング(色)認識と文字認識の結果を英小文字にして、UART で M5StampS3 へ送る

  リング: 色の価値の総和が 2,1,0 → h,s,u   (ring_recognizer.py)
  文字  : Ω,Φ,Ψ → o,p,y                     (letter_recognizer.py)

同じ文字を毎フレーム送り続けないように、STABLE_FRAMES フレーム続けて同じ結果が
出たら1回だけ送る。一度送った文字は、何も検出されない状態が RESET_FRAMES
フレーム続くまで(または別の文字が検出されるまで)送り直さない。

使い方
  python3 main.py              # 通常
  python3 main.py --stream     # ブラウザで映像確認 http://192.168.50.2:5000
  python3 main.py --nouart     # Stamp をつながずに試す(送信内容を表示するだけ)
"""
import argparse
import logging
import threading
import time

import cv2
import numpy as np

import camera
import ring_recognizer
from letter_recognizer import LetterRecognizer

logger = logging.getLogger("main")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    datefmt="%H:%M:%S")

# 使うカメラ: 名前 → Picamera2 のカメラ番号
# 今は右側のカメラ1台のみ。2台目をつないだら "left": 1 を追加する
# (2台のときの番号の割り当ては、実機で確認すること)
CAMERAS = {
    "right": 0,
}

STABLE_FRAMES = 3   # 同じ結果がこのフレーム数続いたら送信
RESET_FRAMES = 10   # 何も検出されない状態がこのフレーム数続いたら、同じ文字も再送できる
STREAM_PORT = 5000


class SendFilter:
    """1つの認識結果(カメラ × 認識の種類ごと)について、送るかどうかを決める"""

    def __init__(self):
        self.candidate = None
        self.count = 0
        self.miss = 0
        self.sent = None

    def update(self, code):
        """このフレームの結果 code(文字 or None)を入れ、送るべき文字があれば返す"""
        if code is None:
            self.candidate, self.count = None, 0
            self.miss += 1
            if self.miss >= RESET_FRAMES:
                self.sent = None
            return None
        self.miss = 0
        if code == self.candidate:
            self.count += 1
        else:
            self.candidate, self.count = code, 1
        if self.count >= STABLE_FRAMES and code != self.sent:
            self.sent = code
            return code
        return None


# ---------------- ブラウザ配信(--stream のときのみ) ----------------
latest_jpeg = None
jpeg_lock = threading.Lock()


def start_stream_server():
    from flask import Flask, Response

    app = Flask(__name__)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    @app.route("/")
    def index():
        return '<img src="/stream" style="max-width:100%">'

    def generate():
        while True:
            with jpeg_lock:
                jpeg = latest_jpeg
            if jpeg is not None:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            time.sleep(0.03)

    @app.route("/stream")
    def stream():
        return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")

    threading.Thread(target=lambda: app.run(host="0.0.0.0", port=STREAM_PORT, threaded=True),
                     daemon=True).start()
    logger.info(f"Stream: http://192.168.50.2:{STREAM_PORT}")


def annotate(side, letter_result, ring_res):
    """確認用の画像: YOLO の検出枠 + リングのサンプル点 + カメラ名"""
    img = letter_result.plot()
    if ring_res is not None:
        ring_recognizer.draw(img, ring_res)
    cv2.putText(img, side, (8, img.shape[0] - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    return img


# ---------------- メイン ----------------
def main():
    global latest_jpeg
    ap = argparse.ArgumentParser()
    ap.add_argument("--stream", action="store_true", help="ブラウザで映像を確認する")
    ap.add_argument("--nouart", action="store_true", help="UART を使わず、送信内容を表示するだけ")
    args = ap.parse_args()

    uart = None
    if not args.nouart:
        from uart import Uart
        uart = Uart()

    letter = LetterRecognizer()
    cams = {side: camera.get_cam(num) for side, num in CAMERAS.items()}
    filters = {(side, kind): SendFilter() for side in cams for kind in ("ring", "letter")}
    if args.stream:
        start_stream_server()

    camera.start_all(cams)
    logger.info("開始しました。Ctrl+C で終了します")
    try:
        while True:
            views = []
            for side, cam in cams.items():
                bgr = camera.shot(cam)

                # リング(色)の認識
                ring_res = ring_recognizer.analyze(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                ring_code = None if ring_res is None else ring_res["code"]

                # 文字の認識
                letter_code, letter_name, letter_conf, letter_result = letter.analyze(bgr)

                if ring_res is not None:
                    logger.info(f"[{side}] ring  : {ring_recognizer.result_text(ring_res)}")
                if letter_code is not None:
                    logger.info(f"[{side}] letter: {letter_name}[{letter_conf * 100:.1f}%]"
                                f" -> {letter_code}")

                # 送信
                for kind, code in (("ring", ring_code), ("letter", letter_code)):
                    ch = filters[(side, kind)].update(code)
                    if ch is not None:
                        logger.info(f"[{side}] 送信: '{ch}' ({kind})")
                        if uart is not None:
                            uart.send(ch)

                if args.stream:
                    views.append(annotate(side, letter_result, ring_res))

            if args.stream:
                ok, buf = cv2.imencode(".jpg", np.hstack(views))
                if ok:
                    with jpeg_lock:
                        latest_jpeg = buf.tobytes()
    except KeyboardInterrupt:
        pass
    finally:
        camera.stop_all(cams)
        if uart is not None:
            uart.close()
        logger.info("終了しました")


if __name__ == "__main__":
    main()
