"""
カメラの初期化と撮影
(functions/letter_recognition/yolov8n_test3_10_09_firstmodel/util.py をもとに、複数カメラに対応)
"""
import time

from picamera2 import Picamera2

SIZE = (640, 480)
SETTLE_SEC = 2.0  # 起動後、自動露出・ホワイトバランスが落ち着くまで待つ時間
START_GAP_SEC = 1.0  # カメラを1台ずつ起動するときの間隔(同時に起動すると電力のピークが重なるため)
CAPTURE_TIMEOUT_SEC = 3.0  # これだけ待っても映像が届かなければ、カメラが止まったとみなす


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
    (functions/cognitive_recognition の test.py と同じ扱い)。
    電力のピークが重ならないよう、START_GAP_SEC 秒ずつ空けて1台ずつ起動する。"""
    for i, cam in enumerate(cameras.values()):
        if i > 0:
            time.sleep(START_GAP_SEC)
        cam.start()
    time.sleep(SETTLE_SEC)
    for cam in cameras.values():
        cam.set_controls({"AeEnable": False, "AwbEnable": False})


def stop_all(cameras: dict[str, Picamera2]):
    for cam in cameras.values():
        cam.stop()
        cam.close()


def shot(camera: Picamera2, name: str = ""):
    """1フレーム取得する。"RGB888" の実際のメモリ並びは BGR。
    CAPTURE_TIMEOUT_SEC 秒待っても届かなければ CameraCaptureException を出す
    (ケーブルの接触不良などで映像が止まると、待ち続けて固まってしまうため)。
    name はエラーの表示に使うだけ(例: "left")。"""
    try:
        frame = camera.capture_array(wait=CAPTURE_TIMEOUT_SEC)
    except TimeoutError:  # Python 3.11 以降は concurrent.futures.TimeoutError と同じもの
        raise CameraCaptureException(
            f"{name} のカメラから {CAPTURE_TIMEOUT_SEC:.0f} 秒以上映像が届きません"
            "(ケーブルの接続を確認してください)") from None
    if frame is None:
        raise CameraCaptureException(f"{name} のカメラから映像を取得できませんでした")
    return frame
