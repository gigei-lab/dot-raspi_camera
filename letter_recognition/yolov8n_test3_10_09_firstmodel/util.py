from picamera2 import Picamera2


class CameraCaptureException(Exception):
    pass


def get_cam() -> Picamera2:
    """
    Raspberry Pi Camera Module 3を初期化して返す。
    """

    camera = Picamera2()

    config = camera.create_preview_configuration(
        main={
            "size": (640, 480),
            "format": "RGB888"
        }
    )

    camera.configure(config)
    camera.start()

    return camera


def shot(camera: Picamera2):
    """
    カメラから1フレーム取得する。
    """

    frame = camera.capture_array()

    if frame is None:
        raise CameraCaptureException(
            "Failed to capture frame from camera"
        )

    return frame


def simplify_summary(summaries: list) -> str:
    """
    YOLOの検出結果を文字列に変換する。

    例:
    person[92.3%], chair[81.5%]
    """

    sorted_summaries = sorted(
        summaries,
        key=lambda x: x["confidence"],
        reverse=True
    )

    simplified_summaries = [
        f'{summary["name"]}'
        f'[{round(summary["confidence"] * 100, 1)}%]'
        for summary in sorted_summaries
    ]

    return ", ".join(simplified_summaries)