"""
カメラの初期化と撮影
(functions/letter_recognition/yolov8n_test3_10_09_firstmodel/util.py をもとに、複数カメラに対応)
"""
import time

from picamera2 import Picamera2

SIZE = (640, 480)
SETTLE_SEC = 2.0  # 起動後、自動露出・ホワイトバランスが落ち着くまで待つ時間


class CameraCaptureException(Exception):
    pass


def get_cam(camera_num: int) -> Picamera2:
    """camera_num 番のカメラを初期化して返す(撮影はまだ開始しない)。"""
    camera = Picamera2(camera_num)
    camera.configure(camera.create_preview_configuration(
        main={"size": SIZE, "format": "RGB888"}))
    return camera


def start_all(cameras: dict[str, Picamera2]):
    """全カメラを開始し、露出とホワイトバランスを固定する。
    リングの色認識は明るさの変化に弱いため、落ち着いたところで固定する
    (functions/cognitive_recognition の test.py と同じ扱い)。"""
    for cam in cameras.values():
        cam.start()
    time.sleep(SETTLE_SEC)
    for cam in cameras.values():
        cam.set_controls({"AeEnable": False, "AwbEnable": False})


def stop_all(cameras: dict[str, Picamera2]):
    for cam in cameras.values():
        cam.stop()
        cam.close()


def shot(camera: Picamera2):
    """1フレーム取得する。"RGB888" の実際のメモリ並びは BGR。"""
    frame = camera.capture_array()
    if frame is None:
        raise CameraCaptureException("Failed to capture frame from camera")
    return frame
