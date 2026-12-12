"""
カメラの初期化と撮影
(functions/letter_recognition/yolov8n_test3_10_09_firstmodel/util.py をもとに、複数カメラに対応)
"""
import time

from libcamera import controls
from picamera2 import Picamera2

# 画像の大きさと、カメラが1秒に撮る枚数(None = カメラの初期設定のまま。毎秒約20枚)。
# 電源が弱いときは、小さく・少なくすると電力が減る(2026-12 に一時 (320, 240)・10 にしていた。
# 遠くの的や小さい文字は見落としやすくなる。FPS は認識の回数より多ければ足りる)
SIZE = (640, 480)
FPS = None
SETTLE_SEC = 2.0  # 起動後、自動露出・ホワイトバランスが落ち着くまで待つ時間
START_GAP_SEC = 1.0  # カメラを1台ずつ起動するときの間隔(同時に起動すると電力のピークが重なるため)
CAPTURE_TIMEOUT_SEC = 3.0  # これだけ待っても映像が届かなければ、カメラが止まったとみなす
# ピント合わせ(カメラモジュール3 = imx708 / imx708_wide のオートフォーカス)
#   "continuous": 常に自動で合わせ続ける(壁までの距離が変わっても合う)
#   数値: その距離[cm]に固定する(例: 20)。近い所はピントの合う範囲が狭く、20cm に固定すると 14cm や 33cm でぼける
#   None: 何もしない(カメラの初期状態は 1m 先に固定で、近くの的がぼける)
# 2026-12 に壁(約20cm)で比べた鮮明さ: 1m 固定 31、自動 1686、20cm 固定 1641、14cm 固定 329、33cm 固定 521
FOCUS = "continuous"


class CameraCaptureException(Exception):
    pass


def get_cam(camera_num: int) -> Picamera2:
    """camera_num 番のカメラを初期化して返す(撮影はまだ開始しない)。"""
    camera = Picamera2(camera_num)
    controls = {}
    if FPS is not None:
        frame_us = int(1_000_000 / FPS)
        controls["FrameDurationLimits"] = (frame_us, frame_us)
    camera.configure(camera.create_preview_configuration(
        main={"size": SIZE, "format": "RGB888"}, controls=controls))
    return camera


def focus_controls(camera: Picamera2) -> dict:
    """FOCUS に合わせたピントの設定。ピントを動かせないカメラなら空"""
    if FOCUS is None or "AfMode" not in camera.camera_controls:
        return {}
    if FOCUS == "continuous":
        return {"AfMode": controls.AfModeEnum.Continuous,
                "AfRange": controls.AfRangeEnum.Full,   # 近くから遠くまで探す
                "AfSpeed": controls.AfSpeedEnum.Fast}
    return {"AfMode": controls.AfModeEnum.Manual, "LensPosition": 100.0 / FOCUS}  # 単位は 1/m


def start_all(cameras: dict[str, Picamera2]):
    """全カメラを開始し、露出とホワイトバランスを固定する。
    リングの色認識は明るさの変化に弱いため、落ち着いたところで固定する
    (functions/cognitive_recognition の test.py と同じ扱い)。
    電力のピークが重ならないよう、START_GAP_SEC 秒ずつ空けて1台ずつ起動する。
    ピントは FOCUS に合わせる(自動のときは、待っている間に合う)。"""
    for i, cam in enumerate(cameras.values()):
        if i > 0:
            time.sleep(START_GAP_SEC)
        cam.start()
        focus = focus_controls(cam)
        if focus:
            cam.set_controls(focus)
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
